"""A permission question of a step run: its hook asks hubd, and Anis answers on the phone (1510)."""

import json
import threading
import time
from pathlib import Path

import pytest
from test_api_chats import until
from test_phone import by, written
from test_phone_chat_taps import DONE, App
from test_phone_chat_taps import app as app  # the fixture
from test_phone_format import is_question
from test_phone_permission import answer
from test_phone_taps import OVER

from hubd import permits
from hubd.model import State

SESSION, STEP = "3f2a…c91", "102"  # `doing` in the fixture
LS = {"command": "ls -l", "description": "List the files"}


class Hook(threading.Thread):
    """What `hubd.hook` does beside a prompt in the terminal: ask until there is an answer."""

    def __init__(self, app: App, request: str = "a" * 12, given: dict = LS, **more: object):
        super().__init__(daemon=True)
        self.app, self.killed, self.end = app, False, None
        body = {"session_id": SESSION, "step": STEP, "request": request, "tool": "Bash"}
        self.body = body | {"input": given, "folder": "/repo"} | more
        self.start()

    def run(self) -> None:
        while not self.killed:
            got = self.app.client.post("/runs/permission", json=self.body).json()
            if not got["wait"]:
                self.end = got
                return
            time.sleep(0.02)

    def ended(self) -> dict:
        until(lambda: self.end)
        return self.end

    def kill(self) -> None:
        self.killed = True
        self.join()


@pytest.fixture(autouse=True)
def hooks_end(app: App):
    """No thread asks a hubd that is closed."""
    yield
    for t in threading.enumerate():
        if isinstance(t, Hook):
            t.kill()


def session(app: App, *blocks: dict, message: str = "m1") -> None:
    """Claude's own file, one line for each part of a message."""
    path = app.sessions / "-repo" / f"{SESSION}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    at = "2026-12-24T10:00:00Z"
    with path.open("a") as f:
        for block in blocks:
            said = {"role": "assistant", "id": message, "content": [block]}
            f.write(json.dumps({"type": "assistant", "timestamp": at, "message": said}) + "\n")


def text(words: str) -> dict:
    return {"type": "text", "text": words}


def use(given: dict = LS) -> dict:
    return {"type": "tool_use", "id": "t", "name": "Bash", "input": given}


def asks(app: App) -> list[dict]:
    path = app.vault / "phone" / "chats" / "demo" / f"{STEP}.json"
    until(path.exists)
    got = json.loads(path.read_text())["asks"]
    for ask in got:
        is_question(ask)
    return got


def one(app: App) -> dict:
    until(lambda: len(asks(app)) == 1)
    [ask] = asks(app)
    return ask


def run(app: App) -> str | None:
    return by(written(app.hub)["steps"], step=STEP)["run"]


def test_the_question_is_in_the_chat_of_the_step(app: App) -> None:
    session(app, text("I look what is there."), use())
    Hook(app)
    until(lambda: asks(app) and asks(app)[0]["why"])
    ask = one(app)
    assert json.loads(ask["call"]) == {"tool": "Bash", "input": LS, "folder": "/repo"}
    assert (ask["chat"], ask["request"], ask["wide"]) == (SESSION, "a" * 12, False)
    assert ask["why"] == "I look what is there."
    until(lambda: run(app) == "asks")
    needs = [n for n in written(app.hub)["needs"] if n["kind"] == "permission"]
    assert [(n["project"], n["step"]) for n in needs] == [("demo", STEP)]


@pytest.mark.parametrize("word", ["allow", "deny", "chat"])
def test_an_answer_from_the_phone(app: App, word: str) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    assert answer(app, ask, word) == DONE
    message = permits.DENIED if word == "deny" else None  # `chat` is not offered: once
    given = "deny" if word == "deny" else "allow"
    assert hook.ended() == {"wait": False, "answer": given, "message": message}
    until(lambda: asks(app) == [])
    until(lambda: run(app) == "running")
    assert answer(app, ask, "allow") == ("refused", OVER)


def test_no_answer_is_never_an_answer(app: App) -> None:
    hook = Hook(app)
    until(lambda: app.hub.permits.asked)
    app.hub.clock = lambda: time.monotonic() + 24 * 3600
    time.sleep(0.2)
    assert hook.end is None and hook.is_alive()


def test_the_terminal_was_first(app: App) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    # Claude ran its tools: `PostToolBatch`
    said = {"session_id": SESSION, "step": STEP, "working": True}
    app.client.post("/runs/messages", json=said)
    assert hook.ended()["answer"] is None
    assert answer(app, ask, "allow") == ("refused", OVER)
    until(lambda: asks(app) == [] and run(app) == "running")


@pytest.mark.parametrize("kind", ["turn", "idle"])
def test_the_turn_ended(app: App, kind: str) -> None:
    hook = Hook(app)
    until(lambda: SESSION in app.hub.asking)
    app.client.post("/runs/waiting", json={"session_id": SESSION, "step": STEP, "kind": kind})
    assert hook.ended()["answer"] is None
    assert SESSION not in app.hub.asking


def test_the_hook_sees_that_the_terminal_was_first(app: App) -> None:
    hook = Hook(app)
    until(lambda: SESSION in app.hub.asking)
    app.client.post("/runs/permission", json={"session_id": SESSION, "step": STEP, "over": True})
    assert hook.ended()["answer"] is None
    assert SESSION not in app.hub.asking


def test_the_next_question_ends_the_one_before(app: App) -> None:
    session(app, use())
    first = Hook(app)
    ask = one(app)
    Hook(app, "b" * 12, {"command": "rm -r build"})
    assert first.ended()["answer"] is None
    until(lambda: one(app)["request"] == "b" * 12)
    assert answer(app, ask, "allow") == ("refused", OVER)


def test_another_command_than_the_phone_showed(app: App) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    call = json.dumps(json.loads(ask["call"]) | {"input": {"command": "rm -r build"}})
    result, why = answer(app, ask | {"call": call}, "allow")
    assert result == "refused" and "something else" in why
    assert hook.end is None


def test_a_request_that_changes_is_another_question(app: App) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    hook.kill()
    changed = Hook(app, given={"command": "rm -r build"})
    until(lambda: "rm -r" in one(app)["call"])
    result, why = answer(app, ask, "allow")
    assert result == "refused" and "something else" in why
    assert changed.end is None


def test_hubd_restarts_while_it_waits(app: App) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    hook.kill()  # the test's threads cannot outlive the client
    app.restart()
    until(lambda: asks(app) == [])
    assert answer(app, ask, "allow") == ("refused", OVER)
    again = Hook(app)  # the real one asks on, with the same request
    assert one(app) == ask
    assert answer(app, ask, "allow") == DONE
    assert again.ended()["answer"] == "allow"


def test_claude_ends_while_it_waits(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permits, "GONE", 0.3)
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    hook.kill()  # SIGTERM, also when the terminal says no
    until(lambda: asks(app) == [])
    assert answer(app, ask, "allow") == ("refused", OVER)
    until(lambda: SESSION not in app.hub.asking)  # `message_loop` looks


def test_an_answer_that_no_hook_takes(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    hook.kill()
    monkeypatch.setattr(permits, "GONE", 0.5)  # it still counts as there
    app.hub.permits.asked[ask["request"]].seen = app.hub.clock()
    assert answer(app, ask, "allow") == ("refused", OVER)
    assert Hook(app).ended()["answer"] is None  # it comes back too late


def test_a_subagent_asks_beside_claude(app: App) -> None:
    session(app, text("Both."), use())
    main = Hook(app)
    until(lambda: app.hub.permits.asked)
    sub = Hook(app, "b" * 12, agent="agent-1")
    until(lambda: len(asks(app)) == 2)
    until(lambda: asks(app)[0]["why"])
    assert [a["why"] for a in asks(app)] == ["Both.", None]  # a subagent's words are not here
    said = {"session_id": SESSION, "step": STEP}
    app.client.post("/runs/messages", json=said | {"working": True})
    assert main.ended()["answer"] is None
    assert SESSION in app.hub.asking and sub.end is None  # that one still waits
    assert answer(app, one(app), "deny") == DONE
    assert sub.ended()["answer"] == "deny"


def test_too_long_for_the_phone(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permits, "PHONE_MAX", 100)
    session(app, use())
    hook = Hook(app)
    ask = one(app)
    assert ask["laptop"] and ask["call"] is None
    shown = permits.call("Bash", LS, Path("/repo"))
    assert "too long" in answer(app, ask | {"call": shown}, "allow")[1]
    assert hook.end is None


def test_only_the_last_run_of_a_step_that_is_open(app: App) -> None:
    body = {"session_id": "nobody", "step": STEP, "request": "a", "tool": "Bash"}
    assert app.client.post("/runs/permission", json=body).status_code == 404
    app.hub.entry("demo", STEP).step.state = State.approved
    assert Hook(app).ended()["answer"] is None
    assert app.hub.permits.asked == {}
