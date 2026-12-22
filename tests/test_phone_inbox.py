"""Taps from the phone: the key, the files in `phone/inbox/`, what hubd does with them."""

import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import test_phone
from test_phone import Clock, written
from test_phone_format import BAD, INBOX, KEY

from hubd import __main__ as cli
from hubd import phone_inbox
from hubd.daemon import Hub
from hubd.phone_inbox import Dropped, Refused

phone_hub = test_phone.hub


def test_pair_makes_a_key_only_anis_can_read(tmp_path: Path) -> None:
    path = tmp_path / "config" / "phone.key"
    code = phone_inbox.pair(path)
    assert re.fullmatch(r"([0-9A-HJKMNP-TV-Z]{4}-){4}[0-9A-HJKMNP-TV-Z]{4}", code)
    assert phone_inbox.load_key(path) == code.replace("-", "")
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    assert phone_inbox.pair(path) != code  # again: a new key, and a loose mode does not stay
    assert path.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["phone.key"]


@pytest.mark.parametrize("text", [None, "", "short", "I" * 20, "\n".join("AB")])
def test_no_usable_key_file_is_no_key(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / "phone.key"
    if text is not None:
        path.write_text(text)
    assert phone_inbox.load_key(path) is None
    assert phone_inbox.key_check(None) is None


def test_key_check_and_signature_are_those_of_the_format() -> None:
    assert phone_inbox.key_check(KEY["key"]) == KEY["key_check"]


def test_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    path = tmp_path / "phone.key"
    monkeypatch.setattr(phone_inbox.pair, "__defaults__", (path,))
    monkeypatch.setattr(sys, "argv", ["hubd", "phone", "pair"])
    with pytest.raises(SystemExit) as exit_:
        cli.main()
    assert exit_.value.code == 0
    code = re.search(r"\S{4}(-\S{4}){4}", capsys.readouterr().out)[0]
    assert phone_inbox.load_key(path) == code.replace("-", "")
    monkeypatch.setattr(sys, "argv", ["hubd", "phone"])
    with pytest.raises(SystemExit) as exit_:
        cli.main()
    assert exit_.value.code == 2


def test_pairing_shows_in_the_state_at_once(phone_hub: Hub, tmp_path: Path) -> None:
    key = tmp_path / "phone.key"
    clock = Clock(phone_hub)
    clock.writer.key = key
    clock.run(20)
    assert written(phone_hub)["key_check"] is None
    code = phone_inbox.pair(key)
    clock.run(6)
    check = phone_inbox.key_check(code.replace("-", ""))
    assert written(phone_hub)["key_check"] == check
    assert code not in json.dumps(written(phone_hub))


# One file: what is dropped, what is refused

ID = "20261222T133205Z-5b0c77e1"
TAP = {
    "version": 1,
    "id": ID,
    "made_at": "2026-12-22T14:32:05+01:00",
    "action": "checked",
    "project": "demo",
    "step": "103",
    "done_at": None,
}


def write(folder: Path, payload: str | dict, name: str = ID, key: str = KEY["key"]) -> Path:
    """A tap as the app writes it, signed with `key`."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps({"payload": text, "sig": phone_inbox.sign(key, text)}))
    return path


def test_the_examples_of_the_format() -> None:
    for path in INBOX:
        tap_id, payload = phone_inbox.signed(path, KEY["key"])
        assert tap_id == path.stem
        if json.loads(payload)["action"] in phone_inbox.ACTIONS:
            assert phone_inbox.parse(path.stem, payload).id == path.stem
        else:  # 1212 and 1214
            with pytest.raises(Refused, match="does not know the action"):
                phone_inbox.parse(path.stem, payload)
    with pytest.raises(Dropped, match="wrong signature"):
        phone_inbox.signed(BAD[0], KEY["key"])


def test_dropped_link_folder_and_big_file(tmp_path: Path) -> None:
    good = write(tmp_path / "elsewhere", TAP)
    link = tmp_path / f"{ID}.json"
    link.symlink_to(good)
    folder = tmp_path / "folder.json"
    folder.mkdir()
    for path in (link, folder):
        with pytest.raises(Dropped, match="not a normal file"):
            phone_inbox.signed(path, KEY["key"])
    room = phone_inbox.MAX_BYTES - good.stat().st_size
    good.write_text(good.read_text() + " " * room)
    assert phone_inbox.signed(good, KEY["key"])[0] == ID  # 32 KB is still fine
    good.write_text(good.read_text() + " ")
    with pytest.raises(Dropped, match="over 32 KB"):
        phone_inbox.signed(good, KEY["key"])


def test_dropped_without_the_right_key(tmp_path: Path) -> None:
    path = write(tmp_path, TAP)
    for key, why in ((None, "no phone is paired"), ("0" * 20, "wrong signature")):
        with pytest.raises(Dropped, match=why):
            phone_inbox.signed(path, key)
    file = json.loads(path.read_text())
    path.write_text(json.dumps(file | {"payload": file["payload"].replace("103", "104")}))
    with pytest.raises(Dropped, match="wrong signature"):
        phone_inbox.signed(path, KEY["key"])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[]",
        "3",
        "null",
        "{}",
        "[" * 30000,
        '{"payload": "{}"}',
        '{"payload": {}, "sig": "aa"}',
        '{"payload": "{}", "sig": 3}',
        '{"payload": "{}", "sig": "\u00e9"}',
        '{"payload": "\\ud800", "sig": "aa"}',
        b"\xff\xfe\xff",
    ],
)
def test_dropped_not_a_tap(tmp_path: Path, text: str | bytes) -> None:
    path = tmp_path / f"{ID}.json"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    with pytest.raises(Dropped):
        phone_inbox.signed(path, KEY["key"])


def test_dropped_a_third_field(tmp_path: Path) -> None:
    path = write(tmp_path, TAP)
    path.write_text(json.dumps(json.loads(path.read_text()) | {"more": 1}))
    with pytest.raises(Dropped):
        phone_inbox.signed(path, KEY["key"])


@pytest.mark.parametrize("payload", ["{", "[]", "3", "[" * 9000, {}, {"id": 3}, {"id": "../../x"}])
def test_dropped_signed_but_no_id_to_answer(tmp_path: Path, payload: str | dict) -> None:
    with pytest.raises(Dropped, match="no usable id"):
        phone_inbox.signed(write(tmp_path, payload), KEY["key"])


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"version": 2}, "the app is newer than hubd"),
        ({"version": 0}, "does not know this version"),
        ({"version": True}, "does not know this version"),
        ({"id": "20261222T133205Z-00000000"}, "name is not its id"),
        ({"action": "push"}, "does not know the action 'push'"),
        ({"action": ["checked"]}, "does not know the action"),
        ({"step": None}, "`step` has a wrong value"),
        ({"step": 103}, "`step` has a wrong value"),
        ({"done_at": "2026-12-22T14:32:05"}, "`done_at` has a wrong value"),  # no offset
        ({"force": True}, "`force` is not known"),
        ({"action": "changes"}, "`comment` is missing"),
        ({"action": "approve_sprint"}, "`step` is not known"),
    ],
)
def test_refused(change: dict, why: str) -> None:
    with pytest.raises(Refused, match=re.escape(why)):
        phone_inbox.parse(ID, json.dumps(TAP | change))


def test_refused_too_old_or_from_the_future() -> None:
    tap = phone_inbox.parse(ID, json.dumps(TAP))
    made = datetime(2026, 12, 22, 13, 32, 5, tzinfo=UTC)
    phone_inbox.in_time(tap, made + timedelta(days=7))
    phone_inbox.in_time(tap, made - timedelta(hours=1))
    with pytest.raises(Refused, match="older than 7 days"):
        phone_inbox.in_time(tap, made + timedelta(days=7, seconds=1))
    with pytest.raises(Refused, match="future"):
        phone_inbox.in_time(tap, made - timedelta(hours=1, seconds=1))
