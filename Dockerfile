FROM python:3.12-slim

WORKDIR /app

# Requirements first, so code changes don't reinstall every package
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ .
COPY config.yaml .

RUN useradd --no-create-home appuser
USER appuser

ENV PYTHONUNBUFFERED=1

# One image, three jobs: docker-compose.yml picks which one each container runs
CMD ["python", "log_monitor.py"]
