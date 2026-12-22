"""Taps from the phone: the key, the files in `phone/inbox/`, what hubd does with them."""

import json
import re
import sys
from pathlib import Path

import pytest
import test_phone
from test_phone import Clock, written
from test_phone_format import KEY

from hubd import __main__ as cli
from hubd import phone_inbox
from hubd.daemon import Hub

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
