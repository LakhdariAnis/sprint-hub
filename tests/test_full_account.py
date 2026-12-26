"""An account is full: which others can go on with the chat or the step (1706)."""

import json
from datetime import datetime, timedelta

import pytest
from test_api_chats import until
from test_moves import DONE, GONE, App
from test_moves import app as app  # the fixture

from hubd import daemon
from hubd.runners.chat import Parser
from hubd.runners.fake import FakeRunner
from hubd.usage import Limit


def used(percent: float, hours: float = 1) -> dict:
    return {"five_hour": Limit(percent, datetime.now().astimezone() + timedelta(hours=hours))}


def look(app: App, **percent: float) -> None:
    app.limits.clear()
    app.limits.update({k: used(v) for k, v in percent.items()})
    for known in app.hub.usage.values():
        known.looked = None
    app.c.portal.call(app.hub.read_usage)


def test_those_with_room_first(app: App) -> None:
    look(app, claude=96, personal=60, backup=20)
    assert app.hub.when_full("claude") == {"account": "claude", "go_on": ["backup", "personal"]}
    assert app.hub.when_full("personal") is None
    look(app, claude=96, personal=60)  # no number of backup: it can be full
    assert app.hub.when_full("claude")["go_on"] == ["backup", "personal"]  # its last numbers
    app.hub.usage.pop("backup")
    assert app.hub.when_full("claude")["go_on"] == ["personal", "backup"]
    look(app, claude=96, personal=95, backup=100)
    assert app.hub.when_full("claude") == {"account": "claude", "go_on": []}


def test_not_one_without_a_login(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(cwd, account, session_id):
        return {"login": "none"} if account == "personal" else {"trust": "not yet"}

    monkeypatch.setattr(app.hub.runner, "missing", missing)
    app.hub.logins.clear()
    assert app.hub.when_full("claude", said=True)["go_on"] == ["backup"]


def test_the_others_are_asked_only_when_one_is_full(app: App) -> None:
    look(app, claude=50, personal=60, backup=20)
    assert "backup" not in app.hub.usage
    look(app, claude=95, personal=60, backup=20)
    assert {"claude", "personal", "backup"} <= app.hub.usage.keys()


def test_a_chat_that_hears_it_says_so_until_it_goes_on(app: App) -> None:
    app.limits.update(claude=used(80), personal=used(60), backup=used(10))
    chat = app.chat("hello")
    assert app.idle(chat)["full"] is None
    app.say(chat, "limit")
    until(lambda: app.c.get(f"/chats/{chat}").json()["full"] is not None)
    until(lambda: "backup" in app.hub.usage)  # looked at right away, not in a minute
    assert app.idle(chat)["full"] == {"account": "claude", "go_on": ["backup", "personal"]}
    assert app.idle(chat)["account"] == "claude"  # hubd never switches by itself
    app.moved("backup", chat=chat)
    assert app.idle(chat)["full"] is None
    app.say(chat, "limit")
    until(lambda: app.c.get(f"/chats/{chat}").json()["full"] is not None)
    app.say(chat, "again")
    until(lambda: app.idle(chat)["full"] is None)


def test_a_step_that_was_cut_off(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    app.limits.update(claude=used(80), personal=used(60), backup=used(10))
    app.hub.runner.ended.discard(GONE)
    app.hub.entry("demo", "102").run_gone = False
    app.hub.runner.errors[GONE] = "rate_limit"
    app.c.post("/runs/ended", json={"session_id": GONE, "step": "102"})
    until(lambda: "backup" in app.hub.usage)
    want = {"account": "claude", "go_on": ["backup", "personal"]}
    assert app.step("102")["full"] == want
    assert app.step("103")["full"] is None and app.step("105")["full"] is None
    assert "or go on with " in app.hub.notifier.sent[-1][1]
    app.hub.runner.ended.add(GONE)

    monkeypatch.setattr(FakeRunner, "api_error", lambda _, s: "rate_limit" if s == GONE else None)
    monkeypatch.setattr(FakeRunner, "running", lambda *_: False)  # as the next hubd finds it
    app.restart()
    until(lambda: "backup" in app.hub.usage)
    assert app.step("102")["full"] == want
    app.moved("backup", project="demo", step="102")
    assert app.step("102")["full"] is None


def test_steps_with_a_chat_say_it_too_when_the_numbers_do(app: App) -> None:
    look(app, claude=99, personal=60, backup=10)
    assert app.step("103")["full"]["go_on"] == ["backup", "personal"]
    assert app.step("101")["full"] is None  # by hand
    app.moved("backup", chat=DONE)
    assert app.step("103")["full"] is None


def test_claudes_own_words() -> None:
    parser = Parser()
    said = {"content": [{"type": "text", "text": "You've hit your session limit"}]}
    out = parser.events(json.dumps({"type": "assistant", "message": said, "error": "rate_limit"}))
    end = {"type": "result", "subtype": "success", "is_error": True, "result": "You've hit it"}
    out += parser.events(json.dumps(end))
    assert out[0] == {"type": "error", "message": "You've hit it", "code": "rate_limit"}
    assert "code" not in parser.events(json.dumps(end))[0]  # only of its own turn


def test_the_login_is_not_read_for_each_step(app: App, monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(app.hub.runner, "missing", lambda c, a, s: asked.append(a) or {})
    app.hub.logins.clear()
    app.hub.clock = lambda: 100.0
    for _ in range(5):
        app.hub.when_full("claude", said=True)
    assert sorted(asked) == ["backup", "personal"]
    app.hub.clock = lambda: 100.0 + daemon.ACCOUNT_EVERY
    app.hub.when_full("claude", said=True)
    assert len(asked) == 4
