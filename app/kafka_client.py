"""Kafka settings and small helpers shared by the generator, consumer and API."""
import json
import os
import random
import time
import uuid
from datetime import datetime, timezone

import yaml
from confluent_kafka import KafkaError, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
LOGS_TOPIC = "logs"
ALERTS_TOPIC = "alerts"
GROUP_ID = "log-consumers"

MESSAGES = {
    "INFO": [
        "User login successful",
        "Health check passed",
        "Request processed successfully",
        "Service started",
    ],
    "WARNING": [
        "High memory usage detected",
        "Slow response time observed",
        "Retry attempt for failed request",
    ],
    "ERROR": [
        "Database connection failed",
        "Failed to process request",
        "Authentication error for user",
        "Timeout while connecting to service",
    ],
    "CRITICAL": [
        "Service is down",
        "Disk space critically low",
        "Unhandled exception occurred",
    ],
}


def load_config(path=None):
    path = path or os.environ.get("CONFIG_PATH", "config.yaml")
    with open(path) as f:
        return yaml.safe_load(f)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def make_log(level=None, source="app", weights=(75, 20, 4, 1)):
    """Build one fake log. Pass a level, or let the weights pick one."""
    level = level or random.choices(list(MESSAGES), weights=weights)[0]
    return {
        "id": uuid.uuid4().hex[:12],
        "time": now(),
        "level": level,
        "message": random.choice(MESSAGES[level]),
        "source": source,
    }


def make_producer():
    return Producer({"bootstrap.servers": BOOTSTRAP, "linger.ms": 5})


def send(producer, topic, event):
    """Queue one event. The random id is the key, so logs spread over all partitions."""
    producer.produce(topic, key=event["id"], value=json.dumps(event))
    producer.poll(0)


def ensure_topics(partitions):
    """Create the topics if they are missing, waiting for Kafka if it is still starting."""
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})
    retention = {"retention.ms": str(60 * 60 * 1000)}
    topics = [
        NewTopic(LOGS_TOPIC, partitions, 1, config=retention),
        NewTopic(ALERTS_TOPIC, 1, 1, config=retention),
    ]
    for attempt in range(30):
        try:
            for future in admin.create_topics(topics).values():
                try:
                    future.result()
                except KafkaException as e:
                    if e.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                        raise
            return
        except KafkaException as e:
            print(f"Kafka is not ready yet ({e}). Retrying...")
            time.sleep(2)
    raise RuntimeError("Could not reach Kafka")
