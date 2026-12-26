"""The consumer: reads logs from Kafka, raises alerts for errors and counts what it does.

Run several copies and Kafka splits the partitions between them.
"""
import json
import os
import signal
import socket
import sys
import time
import urllib.request

from confluent_kafka import Consumer, KafkaException
from prometheus_client import Counter, start_http_server

from alert import send_email
from kafka_client import (
    ALERTS_TOPIC, BOOTSTRAP, GROUP_ID, LOGS_TOPIC, load_config, make_producer, now, send,
)

API_URL = os.environ.get("API_URL", "http://localhost:8000")
METRICS_PORT = 8001

PROCESSED = Counter("logs_processed_total", "Logs read from Kafka", ["level"])
ERRORS = Counter("errors_found_total", "Logs that counted as errors")
EMAILS = Counter("alert_emails_total", "Alert emails by result", ["result"])


def ask_to_email():
    """Ask the API if an email may go out now.

    The API holds the on/off switch and the cooldown, so several consumers never
    send duplicate emails. If the API can't be reached, no email is sent.
    """
    try:
        req = urllib.request.Request(f"{API_URL}/email/claim", method="POST")
        with urllib.request.urlopen(req, timeout=2) as res:
            return json.load(res)["result"]
    except (OSError, ValueError, KeyError):
        return "off"


def email_alert(event, ask=ask_to_email, deliver=send_email):
    """Return what happened to the email: off, not_configured, cooldown, sent or failed."""
    answer = ask()
    if answer != "allowed":
        return answer
    try:
        deliver(event)
        result = "sent"
    except Exception as e:  # a mail problem must never stop log processing
        print(f"Email failed: {e}")
        result = "failed"
    EMAILS.labels(result).inc()
    return result


def handle(event, alert_levels, publish, email=email_alert):
    """Process one log, and publish an alert if it is an error."""
    PROCESSED.labels(event["level"]).inc()
    if event["level"] not in alert_levels:
        return
    ERRORS.inc()
    publish({**event, "time": now(), "email": email(event)})


def run():
    config = load_config()
    levels = set(config["alert_levels"])
    delay = config["process_delay_ms"] / 1000

    start_http_server(METRICS_PORT)
    producer = make_producer()
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP,
        "group.id": GROUP_ID,
        "client.id": socket.gethostname(),
        "auto.offset.reset": "earliest",
        "auto.commit.interval.ms": 1000,
        # Mark a log as done only after handling it, so a crash never skips one
        "enable.auto.offset.store": False,
    })
    consumer.subscribe(
        [LOGS_TOPIC],
        on_assign=lambda c, parts: print(f"Reading partitions {[p.partition for p in parts]}"),
    )

    def publish(alert):
        send(producer, ALERTS_TOPIC, alert)
        producer.flush(10)  # the alert must be in Kafka before its log is marked as done
        print(f"ALERT {alert['level']}: {alert['message']} (email: {alert['email']})")

    # "docker stop" sends SIGTERM. Turn it into a normal exit, so the finally block runs.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())

    print("Consumer started")
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"Kafka error: {msg.error()}")
                continue
            try:
                handle(json.loads(msg.value()), levels, publish)
            except (ValueError, KeyError, TypeError) as e:
                print(f"Skipping a log that can't be read: {e}")
            time.sleep(delay)
            try:
                consumer.store_offsets(msg)
            except KafkaException as e:  # the partition just moved to another consumer
                print(f"Offset not stored: {e}")
    finally:
        consumer.close()
        print("Consumer stopped")


if __name__ == "__main__":
    run()
