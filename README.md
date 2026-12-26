# Log alerting pipeline

Watch application logs flow through Kafka, get picked up by consumers and raise alerts, live in the browser.

## How it works

```
generator ──> Kafka "logs" topic ──> consumer(s) ──> Kafka "alerts" topic ──> API ──> dashboard
                 (4 partitions)          │                                              ▲
                                         └── metrics ──> Prometheus ──> Grafana ────────┘
```

| Service | Job |
|---|---|
| `generator` | Pretends to be an app and sends one log every two seconds |
| `kafka` | Holds logs until a consumer reads them |
| `consumer` | Finds errors, raises alerts and counts what it does |
| `api` | Sends logs for the buttons, streams live data, holds the email switch |
| `dashboard` | The web page |
| `prometheus` | Collects metrics every five seconds |
| `grafana` | Charts, plus an alert for more than five errors in a minute |

## Run it

You need Docker.

```bash
docker compose up --build -d
```

| Page | Address |
|---|---|
| Dashboard | http://localhost:3000 |
| Grafana (user `admin`, password `admin`) | http://localhost:3001 |
| Prometheus | http://localhost:9090 |

Stop it with `docker compose down`.

## Demos

**Raise an alert.** Click **Trigger error** and follow it across the page. Click it six times in a minute and the Grafana alert fires.

**Build up consumer lag.** Click **Flood logs**. One consumer handles about 50 logs a second, so logs pile up in Kafka. Then add a second consumer and watch the lag fall twice as fast:

```bash
docker compose up -d --no-recreate --scale consumer=2
```

**Crash the consumer.** Logs wait in Kafka and nothing is lost:

```bash
docker compose stop consumer
docker compose start consumer
```

**Send an email.** Copy `.env.example` to `.env`, fill in a spare Gmail account with an App Password, run `docker compose up -d` and turn on the switch. It is off by default and sends at most one email a minute.

## Design choices

- **Four partitions.** Kafka gives each partition to one consumer in a group, so up to four can share the work.
- **Offsets are stored after a log is handled.** A crash can repeat a log but never skip one.
- **The API holds the email cooldown,** so two consumers never send duplicate emails.
- **Dashboards and alert rules live in `monitoring/`.** Grafana loads them on start, so nothing is set up by hand.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests
```

## Author

**Harsh Vardhan** · [GitHub](https://github.com/Harsh-Vardhan21) · [LinkedIn](https://www.linkedin.com/in/harsh-vardhan-71957a217)
