import pytest

from api import EmailSwitch, Feed


@pytest.fixture
def configured(monkeypatch):
    for key in ("ALERT_EMAIL", "ALERT_PASSWORD", "RECEIVER_EMAIL"):
        monkeypatch.setenv(key, "x")


def test_email_starts_off(configured):
    assert EmailSwitch(60).claim() == "off"


def test_email_needs_credentials(monkeypatch):
    monkeypatch.delenv("ALERT_EMAIL", raising=False)
    switch = EmailSwitch(60)
    switch.set(True)
    assert switch.claim() == "not_configured"


def test_only_one_email_per_cooldown(configured):
    clock = [0]
    switch = EmailSwitch(60, clock=lambda: clock[0])
    switch.set(True)
    assert switch.claim() == "allowed"
    assert switch.claim() == "cooldown"
    clock[0] = 61
    assert switch.claim() == "allowed"


def test_feed_returns_only_new_events_and_drops_old_ones():
    feed = Feed(3)
    for i in range(5):
        feed.add(i)
    seq, items = feed.since(0)
    assert items == [2, 3, 4]
    assert feed.since(seq) == (seq, [])
