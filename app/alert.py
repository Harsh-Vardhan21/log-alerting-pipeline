"""Sends one alert email through Gmail."""
import os
import smtplib
from email.mime.text import MIMEText


def email_configured():
    return all(os.environ.get(k) for k in ("ALERT_EMAIL", "ALERT_PASSWORD", "RECEIVER_EMAIL"))


def send_email(event):
    sender = os.environ["ALERT_EMAIL"]
    receiver = os.environ["RECEIVER_EMAIL"]

    msg = MIMEText(
        f"{event['level']}: {event['message']}\n"
        f"Time: {event['time']}\n\n"
        "Open the dashboard to see what else is happening."
    )
    msg["From"] = sender
    msg["To"] = receiver
    msg["Subject"] = f"[LOG ALERT] {event['level']}: {event['message']}"

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
        server.starttls()
        server.login(sender, os.environ["ALERT_PASSWORD"])
        server.send_message(msg)
