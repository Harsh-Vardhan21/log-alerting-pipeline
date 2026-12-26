import pytest

import log_monitor
from kafka_client import make_log

LEVELS = {"ERROR", "CRITICAL"}


def run(level, email="off"):
    published = []
    alert = log_monitor.handle(make_log(level), LEVELS, published.append, email=lambda e: email)
    return alert, published


@pytest.mark.parametrize("level", ["ERROR", "CRITICAL"])
def test_errors_raise_an_alert(level):
    alert, published = run(level)
    assert published == [alert]
    assert alert["level"] == level


@pytest.mark.parametrize("level", ["INFO", "WARNING"])
def test_normal_logs_do_not(level):
    assert run(level) == (None, [])


def test_alert_is_kept_when_email_is_off():
    alert, published = run("ERROR", email="off")
    assert published and alert["email"] == "off"


def test_no_email_unless_the_api_allows_it():
    def deliver(_):
        raise AssertionError("must not send")

    for answer in ("off", "not_configured", "cooldown"):
        assert log_monitor.email_alert({}, ask=lambda: answer, deliver=deliver) == answer


def test_mail_failure_does_not_crash_the_consumer():
    def deliver(_):
        raise OSError("smtp down")

    assert log_monitor.email_alert({}, ask=lambda: "allowed", deliver=deliver) == "failed"


def test_no_email_when_the_api_is_down(monkeypatch):
    monkeypatch.setattr(log_monitor, "API_URL", "http://127.0.0.1:1")
    assert log_monitor.ask_to_email() == "off"
