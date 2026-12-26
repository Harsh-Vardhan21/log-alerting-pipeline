"""The consumer: reads logs from Kafka, raises alerts for errors and counts what it does.

Run several copies and Kafka splits the partitions between them.
"""
import json
import os
import signal
import socket
import time
import urllib.request

from confluent_kafka import Consumer
from prometheus_client import Counter, start_http_server

from alert import send_email
from kafka_client import (
    ALERTS_TOPIC, BOOTSTRAP, GROUP_ID, LOGS_TOPIC, load_config, make_producer, now, send,
)

API_URL = os.environ.get("API_URL", "http://localhost:8000")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "8001"))

PROCESSED = Counter("logs_processed_total", "Logs read from Kafka", ["level"])
ERRORS = Counter("errors_found_total", "Logs that counted as errors")
ALERTS = Counter("alerts_raised_total", "Alerts sent to the alerts topic")
EMAILS = Counter("alert_emails_total", "Alert emails by result", ["result"])


def is_error(event, alert_levels):
    return event.get("level") in alert_levels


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
    """Process one log. Returns the alert it raised, or None."""
    PROCESSED.labels(event.get("level", "UNKNOWN")).inc()
    if not is_error(event, alert_levels):
        return None

    ERRORS.inc()
    alert = {**event, "logTime": event.get("time"), "time": now(), "email": email(event)}
    publish(alert)
    ALERTS.inc()
    return alert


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

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    print("Consumer started")
    try:
        while running:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"Kafka error: {msg.error()}")
                continue
            try:
                event = json.loads(msg.value())
                alert = handle(event, levels, lambda a: send(producer, ALERTS_TOPIC, a))
                if alert:
                    print(f"ALERT {alert['level']}: {alert['message']} (email: {alert['email']})")
            except (ValueError, AttributeError) as e:
                print(f"Skipping a log that can't be read: {e}")
            time.sleep(delay)
            try:
                consumer.store_offsets(msg)
            except Exception as e:  # the partition just moved to another consumer
                print(f"Offset not stored: {e}")
    finally:
        producer.flush(5)
        consumer.close()
        print("Consumer stopped")


if __name__ == "__main__":
    run()
