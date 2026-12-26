"""The API behind the dashboard: puts logs into Kafka and streams what happens back out."""
import asyncio
import json
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Literal

from confluent_kafka import Consumer, KafkaException, TopicPartition
from confluent_kafka.admin import AdminClient
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from pydantic import BaseModel, Field

from alert import email_configured
from kafka_client import (
    ALERTS_TOPIC, BOOTSTRAP, GROUP_ID, LOGS_TOPIC, ensure_topics, load_config,
    make_log, make_producer, now, send,
)

LAG = Gauge("kafka_consumer_lag", "Logs waiting to be read", ["partition"])
MEMBERS = Gauge("kafka_consumer_members", "Consumers sharing the logs topic")


class EmailSwitch:
    """The on/off switch and cooldown. Always starts off."""

    def __init__(self, cooldown, clock=time.monotonic):
        self.enabled = False
        self.cooldown = cooldown
        self.clock = clock
        self.last_sent = None
        self.lock = threading.Lock()

    def set(self, enabled):
        with self.lock:
            self.enabled = enabled
            self.last_sent = None  # switching on lets the next error email at once

    def claim(self):
        with self.lock:
            if not self.enabled:
                return "off"
            if not email_configured():
                return "not_configured"
            if self.last_sent is not None and self.clock() - self.last_sent < self.cooldown:
                return "cooldown"
            self.last_sent = self.clock()
            return "allowed"


class Feed:
    """Keeps the newest events. Each browser asks for what it has not seen yet."""

    def __init__(self, size):
        self.items = deque(maxlen=size)
        self.seq = 0
        self.lock = threading.Lock()

    def add(self, event):
        with self.lock:
            self.seq += 1
            self.items.append((self.seq, event))

    def since(self, seq):
        with self.lock:
            return self.seq, [e for s, e in self.items if s > seq]


config = load_config()
switch = EmailSwitch(config["email_cooldown_seconds"])
logs_feed = Feed(80)
alerts_feed = Feed(60)
status = {"ready": False, "total": 0, "processed": 0, "lag": 0, "alerts": 0,
          "partitions": [], "consumers": []}
grafana = {"firing": False, "title": "", "since": None}
stopping = threading.Event()
producer = None


def tail(topic, partitions, feed):
    """Keep following a topic. A brand new topic can take a moment to become readable."""
    while not stopping.is_set():
        try:
            follow(topic, partitions, feed)
        except KafkaException as e:
            print(f"Can't follow '{topic}' yet, trying again: {e}")
            stopping.wait(1)


def follow(topic, partitions, feed):
    """Read a topic without joining the consumer group, so it never takes work from it."""
    consumer = Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": f"api-tail-{topic}",
                         "enable.auto.commit": False})
    try:
        start = []
        for p in range(partitions):
            low, high = consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10)
            start.append(TopicPartition(topic, p, max(low, high - feed.items.maxlen // partitions)))
        consumer.assign(start)
        while not stopping.is_set():
            msg = consumer.poll(0.5)
            if msg is None or msg.error():
                continue
            try:
                feed.add(json.loads(msg.value()))
            except ValueError:
                pass
    finally:
        consumer.close()


def group_members(admin):
    try:
        future = admin.describe_consumer_groups([GROUP_ID], request_timeout=5)[GROUP_ID]
        members = future.result().members
    except KafkaException:  # the group doesn't exist until the first consumer joins
        return []
    return sorted(
        (
            {
                "id": m.client_id,
                "partitions": sorted(tp.partition for tp in m.assignment.topic_partitions)
                if m.assignment else [],
            }
            for m in members
        ),
        key=lambda m: (m["partitions"] or [99], m["id"]),
    )


def read_status(consumer, admin, partitions):
    tps = [TopicPartition(LOGS_TOPIC, p) for p in range(partitions)]
    rows = []
    for tp in consumer.committed(tps, timeout=5):
        low, high = consumer.get_watermark_offsets(TopicPartition(LOGS_TOPIC, tp.partition), timeout=5)
        done = tp.offset if tp.offset >= 0 else low
        rows.append({"id": tp.partition, "total": high, "processed": done, "lag": max(high - done, 0)})
        LAG.labels(tp.partition).set(rows[-1]["lag"])
    _, alerts = consumer.get_watermark_offsets(TopicPartition(ALERTS_TOPIC, 0), timeout=5)
    members = group_members(admin)
    MEMBERS.set(len(members))
    return {
        "ready": True,
        "total": sum(r["total"] for r in rows),
        "processed": sum(r["processed"] for r in rows),
        "lag": sum(r["lag"] for r in rows),
        "alerts": alerts,
        "partitions": rows,
        "consumers": members,
    }


def watch_status(partitions):
    # Uses the consumers' group id only to read their progress. It never subscribes,
    # so it is not counted as a consumer.
    consumer = Consumer({"bootstrap.servers": BOOTSTRAP, "group.id": GROUP_ID,
                         "enable.auto.commit": False})
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})
    while not stopping.is_set():
        try:
            status.update(read_status(consumer, admin, partitions))
        except KafkaException as e:
            status["ready"] = False
            print(f"Can't read Kafka status: {e}")
        stopping.wait(1)
    consumer.close()


@asynccontextmanager
async def lifespan(_):
    global producer
    partitions = config["log_partitions"]
    await asyncio.to_thread(ensure_topics, partitions)
    producer = make_producer()
    for target, args in (
        (tail, (LOGS_TOPIC, partitions, logs_feed)),
        (tail, (ALERTS_TOPIC, 1, alerts_feed)),
        (watch_status, (partitions,)),
    ):
        threading.Thread(target=target, args=args, daemon=True).start()
    yield
    stopping.set()
    producer.flush(5)


app = FastAPI(title="Log alerting API", lifespan=lifespan)


class Trigger(BaseModel):
    level: Literal["INFO", "WARNING", "ERROR", "CRITICAL"] = "ERROR"


class Flood(BaseModel):
    count: int = Field(3000, ge=1, le=20000)


class Switch(BaseModel):
    enabled: bool


@app.get("/health")
def health():
    return {"status": "healthy", "kafka": status["ready"]}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/trigger")
def trigger(body: Trigger):
    event = make_log(body.level, source="you")
    send(producer, LOGS_TOPIC, event)
    return event


@app.post("/flood")
def flood(body: Flood):
    for _ in range(body.count):
        send(producer, LOGS_TOPIC, make_log(source="flood", weights=(65, 25, 8, 2)))
    producer.flush(10)
    return {"sent": body.count}


@app.post("/email")
def set_email(body: Switch):
    switch.set(body.enabled)
    return {"enabled": switch.enabled, "configured": email_configured()}


@app.post("/email/claim")
def claim_email():
    return {"result": switch.claim()}


@app.post("/grafana-webhook")
async def grafana_webhook(request: Request):
    body = await request.json()
    firing = body.get("status") == "firing"
    names = [a.get("labels", {}).get("alertname", "") for a in body.get("alerts", [])]
    grafana.update(firing=firing, title=names[0] if names else "Grafana alert",
                   since=now() if firing else None)
    return {"ok": True}


def snapshot():
    return {**status, "grafana": grafana,
            "email": {"enabled": switch.enabled, "configured": email_configured()}}


@app.get("/events")
async def events(request: Request):
    async def stream():
        log_seq = alert_seq = 0
        while not stopping.is_set() and not await request.is_disconnected():
            log_seq, logs = logs_feed.since(log_seq)
            alert_seq, alerts = alerts_feed.since(alert_seq)
            yield f"data: {json.dumps({'logs': logs, 'alerts': alerts, 'status': snapshot()})}\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
