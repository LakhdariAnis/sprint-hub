"""The taps of 0.10.0 (1502): start, stop, chats, a project, pictures. hubd checks their format, and
says of some that it cannot do them yet."""

import asyncio
import json
import re
from datetime import datetime, timedelta

import pytest
import test_phone_inbox
from test_phone_inbox import ID, Phone, send, write

from hubd import permits, phone_inbox
from hubd.api import create_app
from hubd.chats import Chat
from hubd.phone_inbox import NOT_YET, Refused

app = test_phone_inbox.app

PICTURE = {"name": f"{'0a' * 16}.jpg", "size": 81234, "sha256": "ab" * 32}
CHAT = "7d3f1c52-0b1e-4a57-9c1d-2f6f0e6a9b10"
SAID = {"text": "Look at this", "pictures": [PICTURE]}
NEW = {
    "start_step": {"project": "demo", "step": "101"},
    "start_bulk": {"project": "demo", "sprint": 1, "steps": ["101", "102"]},
    "stop_step": {"project": "demo", "step": "104"},
    "stop_bulk": {"project": "demo", "sprint": 1, "running": "finish"},
    "stop_chat": {"chat": CHAT},
    "chat_message": {"chat": CHAT, **SAID},
    "new_chat": {"project": "demo", "place": None, "model": None, "effort": None, **SAID},
    "new_project": {"name": "Été 2027", "kind": "personal", **SAID},
    "message": {"project": "demo", "step": "104", **SAID},
    "permission": {"chat": CHAT, "request": "0" * 12, "hash": "ab" * 32, "answer": "allow"},
}
OVER = "this question does not wait any more"
each = pytest.mark.parametrize("action", NEW)
# Since 1504 and 1507: test_phone_starts.py, test_phone_chat_taps.py
WORKS = ("start_step", "start_bulk", "stop_step", "stop_bulk", "stop_chat")
later = pytest.mark.parametrize("action", [a for a in NEW if a not in WORKS])


def says(action: str) -> str:
    return OVER if action == "permission" else NOT_YET  # no question waits


def parse(action: str, **change: object) -> phone_inbox.Tap:
    made = {"version": 1, "id": ID, "made_at": "2026-12-22T14:32:05+01:00", "action": action}
    return phone_inbox.parse(ID, json.dumps(made | NEW[action] | change))


@later
def test_valid_but_not_yet(app: Phone, action: str) -> None:
    before = {p: p.read_bytes() for p in app.hub.vault.rglob("*.md")}
    now = app.hub.now().astimezone().isoformat()
    assert send(app, action, **NEW[action], made_at=now) == ("refused", says(action))
    assert app.hub.messages == {} and app.hub.runner.started == []
    assert {p: p.read_bytes() for p in app.hub.vault.rglob("*.md")} == before


@each
def test_unknown_or_missing_field(action: str) -> None:
    with pytest.raises(Refused, match="`force` is not known"):
        parse(action, force=True)
    for field in NEW[action].keys() - {"pictures"}:
        fields = {k: v for k, v in NEW[action].items() if k != field}
        made = {"version": 1, "id": ID, "made_at": "2026-12-22T14:32:05+01:00", "action": action}
        with pytest.raises(Refused, match=f"`{field}` is missing"):
            phone_inbox.parse(ID, json.dumps(made | fields))


@each
def test_wrong_signature_is_dropped(app: Phone, action: str) -> None:
    now = datetime.now().astimezone().isoformat()
    tap = {"version": 1, "id": ID, "made_at": now, "action": action}
    write(app.folder, tap | NEW[action], key="0" * 20)
    app.hub.tapped = True
    app.tick()
    assert app.waiting() == [] and test_phone_inbox.written(app.hub)["acks"] == {}


@later
def test_the_same_tap_twice_is_looked_at_once(app: Phone, action: str, monkeypatch) -> None:
    calls, in_time = [], phone_inbox.in_time

    def counted(tap: phone_inbox.Tap, now: datetime) -> None:
        calls.append(tap.id)
        in_time(tap, now)

    monkeypatch.setattr(phone_inbox, "in_time", counted)
    made = {"version": 1, "id": ID, "made_at": datetime.now().astimezone().isoformat()}
    write(app.folder, made | {"action": action} | NEW[action])
    app.hub.tapped = True
    text = (app.folder / f"{ID}.json").read_text()
    app.tick()
    ack = app.ack(ID)
    assert ack == ("refused", says(action))
    (app.folder / f"{ID}.json").write_text(text)  # Syncthing brings it back
    app.hub.tapped = True
    app.tick()
    assert (calls, app.ack(ID), app.waiting()) == ([ID], ack, [])


@pytest.mark.parametrize(
    ("action", "change", "why"),
    [
        ("start_step", {"model": "opus"}, "`model` is not known"),  # the step file decides
        ("start_step", {"effort": "max"}, "`effort` is not known"),
        ("start_bulk", {"steps": []}, "`steps` has a wrong value"),
        ("start_bulk", {"steps": ["101", "101"]}, "a step is named twice"),
        ("stop_bulk", {"running": "kill"}, "`running` has a wrong value"),
        ("chat_message", {"text": " ", "pictures": []}, "write something first"),
        ("chat_message", {"text": "x" * 8001}, "`text` has a wrong value"),
        ("new_chat", {"project": None}, "a project or a place"),
        ("new_chat", {"place": "personal"}, "a project or a place"),
        ("new_chat", {"model": "gpt"}, "`model` has a wrong value"),
        ("new_chat", {"effort": "huge"}, "`effort` has a wrong value"),
        ("new_project", {"name": ""}, "`name` has a wrong value"),
        ("new_project", {"name": " x"}, "`name` has a wrong value"),
        ("new_project", {"name": "../x"}, "`name` has a wrong value"),
        ("new_project", {"name": "a/b"}, "`name` has a wrong value"),
        ("new_project", {"name": "a\\b"}, "`name` has a wrong value"),
        ("new_project", {"name": "a\nb"}, "`name` has a wrong value"),
        ("new_project", {"name": "x" * 61}, "`name` has a wrong value"),
        ("new_project", {"kind": "home"}, "`kind` has a wrong value"),
        ("message", {"pictures": [PICTURE] * 5}, "`pictures` has a wrong value"),
        ("message", {"pictures": None}, "`pictures` has a wrong value"),
    ],
)
def test_refused_with_a_reason(action: str, change: dict, why: str) -> None:
    with pytest.raises(Refused, match=re.escape(why)):
        parse(action, **change)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"name": "../../.bashrc"}, "`pictures.0.name` has a wrong value"),
        ({"name": f"{'0a' * 16}.svg"}, "`pictures.0.name` has a wrong value"),
        ({"size": 0}, "`pictures.0.size` has a wrong value"),
        ({"size": 3 * 1024 * 1024 + 1}, "`pictures.0.size` has a wrong value"),
        ({"size": "9"}, "`pictures.0.size` has a wrong value"),
        ({"sha256": "AB" * 32}, "`pictures.0.sha256` has a wrong value"),
        ({"path": "x"}, "`pictures.0.path` is not known"),
    ],
)
def test_a_picture_is_named_exactly(change: dict, why: str) -> None:
    with pytest.raises(Refused, match=re.escape(why)):
        parse("message", pictures=[PICTURE | change])


def test_a_picture_can_go_without_words() -> None:
    assert parse("chat_message", text="").pictures[0].size == 81234
    assert parse("new_chat", project=None, place="personal", model="opus", effort="high")


def test_a_message_of_0_9_0_has_no_pictures(app: Phone) -> None:
    fields = {k: v for k, v in NEW["message"].items() if k != "pictures"}
    made = {"version": 1, "id": ID, "made_at": "2026-12-22T14:32:05+01:00", "action": "message"}
    assert phone_inbox.parse(ID, json.dumps(made | fields)).pictures == []


@each
def test_a_start_a_stop_and_something_new_count_for_30_minutes(action: str) -> None:
    tap = parse(action)
    phone_inbox.in_time(tap, tap.made_at + timedelta(minutes=30))
    late = tap.made_at + timedelta(minutes=30, seconds=1)
    if action in ("message", "chat_message", "permission"):  # arrives, however late
        phone_inbox.in_time(tap, late)
    else:
        with pytest.raises(Refused, match="older than 30 minutes"):
            phone_inbox.in_time(tap, late)
    with pytest.raises(Refused, match="older than 7 days"):
        phone_inbox.in_time(tap, tap.made_at + timedelta(days=7, seconds=1))


def test_the_laptop_slept(app: Phone) -> None:
    made = (app.hub.now().astimezone() - timedelta(hours=3)).isoformat()
    result, why = send(app, "start_step", **NEW["start_step"], made_at=made)
    assert result == "refused" and "older than 30 minutes" in why


# Permission answers


REQUEST = {"command": "rm -r build && echo \u202e\u00e9"}


def answer_with(app: Phone, more: dict, answered: bool = False) -> tuple:
    """Claude asks for `REQUEST` in one of two chats, and the phone answers with `more`."""
    chats = create_app(app.hub).state.chats
    app.writer.inbox.chats = chats
    folder = app.hub.vault
    for name in (CHAT, "other"):
        chats.chats[name] = Chat(name, "demo", "opus", "high", folder)

    async def run() -> tuple:
        ask = asyncio.create_task(chats.ask(CHAT, "Bash", REQUEST))
        await asyncio.sleep(0)
        [request] = chats.chats[CHAT].asking
        if answered:
            chats.answer(CHAT, request, "deny")
        seen = permits.call_hash(permits.call("Bash", REQUEST, folder))
        fields = {"chat": CHAT, "request": request, "hash": seen, "answer": "allow"} | more
        now = datetime.now().astimezone().isoformat()
        made = {"version": 1, "id": ID, "made_at": now, "action": "permission"}
        write(app.folder, made | fields)
        app.hub.tapped = True
        await app.writer.tick()
        await asyncio.sleep(0.01)
        waits = not ask.done()
        if waits and not answered:
            chats.answer(CHAT, request, "deny")
        await ask
        return *app.ack(ID), waits

    return asyncio.run(run())


@pytest.mark.parametrize("answer", ["allow", "chat", "deny"])
def test_a_permission_answer_that_fits(app: Phone, answer: str) -> None:
    assert answer_with(app, {"answer": answer}) == ("done", None, False)  # Claude goes on


def test_a_permission_answer_for_another_command(app: Phone) -> None:
    for shown in (
        permits.call("Bash", {"command": "ls"}, app.hub.vault),
        permits.call("Bash", REQUEST, app.hub.vault / "build"),  # the same in another folder
        permits.call("Bash", REQUEST | {"run_in_background": True}, app.hub.vault),
    ):
        app.writer.inbox.done = {}  # one id for all
        result, why, waits = answer_with(app, {"hash": permits.call_hash(shown)})
        assert (result, waits) == ("refused", True) and "something else" in why


@pytest.mark.parametrize("more", [{"chat": "other"}, {"chat": "gone"}, {"request": "0" * 12}])
def test_a_permission_answer_for_another_chat_or_question(app: Phone, more: dict) -> None:
    assert answer_with(app, more) == ("refused", OVER, True)


def test_a_permission_answer_for_a_question_that_is_over(app: Phone) -> None:
    result, why, _ = answer_with(app, {}, answered=True)
    assert (result, why) == ("refused", OVER)


def test_a_permission_answer_has_no_other_words() -> None:
    for change in ({"answer": "always"}, {"hash": "ab"}, {"hash": None}):
        with pytest.raises(Refused, match="has a wrong value"):
            parse("permission", **change)
