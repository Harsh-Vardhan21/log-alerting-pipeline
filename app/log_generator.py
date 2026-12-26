"""Pretends to be a running application: sends one log to Kafka every two seconds."""
import time

from kafka_client import LOGS_TOPIC, make_log, make_producer, send


def run():
    producer = make_producer()
    print(f"Sending logs to the '{LOGS_TOPIC}' topic")
    while True:
        event = make_log()
        send(producer, LOGS_TOPIC, event)
        print(f"{event['level']}: {event['message']}")
        time.sleep(2)


if __name__ == "__main__":
    run()
