"""The taps of 0.10.0 (1502): start, stop, chats, a project, pictures. hubd checks their format and
says that it cannot do them yet."""

import json
import re
from datetime import datetime, timedelta

import pytest
import test_phone_inbox
from test_phone_inbox import ID, Phone, send, write

from hubd import phone_inbox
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
}
each = pytest.mark.parametrize("action", NEW)


def parse(action: str, **change: object) -> phone_inbox.Tap:
    made = {"version": 1, "id": ID, "made_at": "2026-12-22T14:32:05+01:00", "action": action}
    return phone_inbox.parse(ID, json.dumps(made | NEW[action] | change))


@each
def test_valid_but_not_yet(app: Phone, action: str) -> None:
    before = {p: p.read_bytes() for p in app.hub.vault.rglob("*.md")}
    now = app.hub.now().astimezone().isoformat()
    assert send(app, action, **NEW[action], made_at=now) == ("refused", NOT_YET)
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


@each
def test_the_same_tap_twice_is_looked_at_once(app: Phone, action: str, monkeypatch) -> None:
    calls, act = [], app.writer.inbox._act

    async def counted(tap: phone_inbox.Tap) -> None:
        calls.append(tap.id)
        await act(tap)

    monkeypatch.setattr(app.writer.inbox, "_act", counted)
    made = {"version": 1, "id": ID, "made_at": datetime.now().astimezone().isoformat()}
    write(app.folder, made | {"action": action} | NEW[action])
    app.hub.tapped = True
    text = (app.folder / f"{ID}.json").read_text()
    app.tick()
    ack = app.ack(ID)
    assert ack == ("refused", NOT_YET)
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
    if action in ("message", "chat_message"):  # arrives, however late
        phone_inbox.in_time(tap, late)
    else:
        with pytest.raises(Refused, match="older than 30 minutes"):
            phone_inbox.in_time(tap, late)


def test_the_laptop_slept(app: Phone) -> None:
    made = (app.hub.now().astimezone() - timedelta(hours=3)).isoformat()
    result, why = send(app, "start_step", **NEW["start_step"], made_at=made)
    assert result == "refused" and "older than 30 minutes" in why
