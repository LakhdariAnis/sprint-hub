"""A permission question of Claude in a chat's file, and Anis's answer from the phone (1510)."""

import hashlib
import json

import pytest
from test_api_chats import until
from test_phone_chat_taps import DONE, App
from test_phone_chat_taps import app as app  # the fixture
from test_phone_format import is_free_chat
from test_phone_free_chats import file
from test_phone_taps import OVER

from hubd import permits
from hubd.chats import Chat
from hubd.phone_chats import questions


def asks(app: App, chat: Chat) -> list[dict]:
    got = file(app, chat.id)
    is_free_chat(got)
    return got["asks"]


def asking(app: App, text: str = "run ls -l", **where: object) -> tuple[Chat, dict]:
    """A chat whose Claude waits, and its question as the phone has it."""
    chat = app.new(text, **where or {"place": "personal"})
    until(lambda: asks(app, chat))
    [ask] = asks(app, chat)
    return chat, ask


def answer(app: App, ask: dict, word: str, **change: str) -> tuple[str, str | None]:
    """As the app does: the hash is made from the text it showed."""
    shown = hashlib.sha256((ask["call"] or "").encode()).hexdigest()
    fields = {"chat": ask["chat"], "request": ask["request"], "hash": shown, "answer": word}
    return app.tap("permission", **fields | change)


def answers(chat: Chat) -> list[str]:
    events = [e for t in chat.turns for e in t["events"]]
    return [e["answer"] for e in events if e["kind"] == "permission_answer"]


def test_the_question_is_in_the_file_whole(app: App) -> None:
    command = "printf '%s\\n' \"é → ü\" && ls -l"
    chat, ask = asking(app, f"run {command}", project="demo")
    call = json.loads(ask["call"])
    assert (call["tool"], call["input"]["command"]) == ("Bash", command)
    assert call["folder"] == str(app.hub.repo("demo"))
    assert (ask["chat"], ask["wide"], ask["laptop"]) == (chat.id, True, None)


@pytest.mark.parametrize("word", ["allow", "deny", "chat"])
def test_an_answer_from_the_phone(app: App, word: str) -> None:
    chat, ask = asking(app)
    assert answer(app, ask, word) == DONE
    until(lambda: not chat.busy)
    assert answers(chat) == [word]
    until(lambda: asks(app, chat) == [])
    assert chat.allowed == ({"Bash"} if word == "chat" else set())
    assert answer(app, ask, "allow") == ("refused", OVER)  # a second tap
    assert answers(chat) == [word]


def test_the_laptop_answered_first(app: App) -> None:
    chat, ask = asking(app)
    app.client.post(f"/chats/{chat.id}/permission/{ask['request']}", json={"answer": "deny"})
    assert answer(app, ask, "allow") == ("refused", OVER)
    until(lambda: not chat.busy)
    assert answers(chat) == ["deny"]


def test_another_command_than_the_phone_showed(app: App) -> None:
    chat, ask = asking(app)
    call = json.loads(ask["call"])
    call["input"]["command"] = "rm -r build"
    result, why = answer(app, ask | {"call": json.dumps(call)}, "allow")
    assert result == "refused" and "something else" in why
    assert chat.asking and answers(chat) == []  # it still waits


def test_hubd_stops_while_it_waits(app: App) -> None:
    chat, ask = asking(app)
    app.restart()
    until(lambda: asks(app, chat) == [])
    assert answer(app, ask, "allow") == ("refused", OVER)


def test_the_chat_is_stopped_while_it_waits(app: App) -> None:
    chat, ask = asking(app)
    assert app.tap("stop_chat", chat=chat.id) == DONE
    assert answer(app, ask, "allow") == ("refused", OVER)
    until(lambda: asks(app, chat) == [])
    assert "allow" not in answers(chat)


def test_nobody_answers(app: App) -> None:
    app.chats.ask_wait = 0.4
    chat, ask = asking(app)
    until(lambda: not chat.busy)
    assert answers(chat) == ["timeout"]  # Claude gets a no
    assert answer(app, ask, "allow") == ("refused", OVER)


def test_too_long_for_the_phone(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permits, "PHONE_MAX", 1000)
    command = "echo " + "x" * 1000
    chat, ask = asking(app, f"run {command}")
    assert (ask["call"], ask["hash"], ask["wide"]) == (None, None, False)
    assert ask["laptop"].startswith(f"Bash in {chat.cwd}: too long for the phone")
    seen = permits.call("Bash", {"command": command}, chat.cwd)
    result, why = answer(app, ask | {"call": seen}, "allow")
    assert result == "refused" and "too long" in why
    assert chat.asking


def test_why_is_what_claude_wrote_right_before_it(app: App) -> None:
    chat, _ = asking(app)
    events = chat.turns[-1]["events"]
    tool = {"kind": "tool", "tool_id": "t", "name": "Bash", "line": "ls", "input": {}}

    def why(*before: dict) -> str | None:
        events[:] = [*before, tool]
        return questions(chat)[0]["why"]

    text = {"kind": "text", "text": "I look what is there.\n"}
    done = {"kind": "tool_result", "tool_id": "t", "text": "", "error": False}
    assert why(text) == "I look what is there."
    assert why(text, tool, done) is None  # that was about another tool
    assert why() is None
    assert why({"kind": "text", "text": "x" * 700}) == "x" * 599 + "…"
