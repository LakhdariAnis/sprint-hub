"""How much of each Claude account is used (1601). Claude is a script here, never the real one.

The answers in `fixtures/claude-usage` are real ones (2.1.354, 2026-12-24), without their long text.
"""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hubd import session, usage
from hubd.usage import Account, FakeUsage, Limit, Unknown

ANSWERS = Path(__file__).parent / "fixtures" / "claude-usage"
NOW = datetime(2026, 12, 24, 15, 0).astimezone()
HOUR = timedelta(hours=1)


def limits(five: float = 62, week: float = 38) -> usage.Limits:
    return {"five_hour": Limit(five, NOW + HOUR), "week": Limit(week, NOW + 72 * HOUR)}


def test_the_answer_of_claude() -> None:
    found = usage.parse((ANSWERS / "limits.jsonl").read_text())
    assert (found["five_hour"].percent, found["week"].percent) == (44, 24)
    assert found["five_hour"].resets_at == datetime.fromisoformat("2026-12-24T16:40:00+00:00")


def report(rows: object, text: str = "") -> str:
    limits = {"rate_limits": {"limits": rows}}
    return json.dumps({"type": "assistant", "message": {"content": text}, "usage_report": limits})


@pytest.mark.parametrize(
    ("out", "why"),
    [
        ((ANSWERS / "none.jsonl").read_text(), "could not get the limits"),
        (report([]), "could not get the limits"),
        (report([{"kind": "session"}]), "does not know"),
        (report("odd"), "does not know"),
        (report([], "Showing last-known usage"), "could not get new numbers"),
        ('{"type":"assistant","message":{}}\n', "gave no limits"),
        ("Invalid API key\n", "gave no limits"),
        ("", "gave no limits"),
    ],
)
def test_no_number_says_why(out: str, why: str) -> None:
    with pytest.raises(Unknown, match=why):
        usage.parse(out)


def test_a_limit_hubd_does_not_know_is_left_out() -> None:
    rows = [{"kind": k, "percent": 5, "resets_at": None} for k in ("weekly_scoped", "session")]
    assert usage.parse(report(rows)) == {"five_hour": Limit(5, None)}


def test_each_account_is_asked_with_its_own_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session, "CONFIG_DIRS", {"personal": tmp_path / "own"})
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/of/another/account")
    monkeypatch.setenv("HUB_RUN", "1601")  # its hooks would report to this run
    claude = tmp_path / "claude"
    log = tmp_path / "log"
    claude.write_text(
        f'#!/bin/sh\necho "$1 $2 [$CLAUDE_CONFIG_DIR] [$HUB_RUN]" >> {log}\n'
        f"cat {ANSWERS / 'limits.jsonl'}\n"
    )
    claude.chmod(0o755)
    for account in ("claude", "personal"):
        assert asyncio.run(usage.read(account, str(claude)))["week"].percent == 24
    assert log.read_text() == f"-p /usage [] []\n-p /usage [{tmp_path / 'own'}] []\n"


def test_claude_that_is_not_there_or_hangs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(Unknown, match="did not start"):
        asyncio.run(usage.read("claude", str(tmp_path / "none")))
    slow = tmp_path / "claude"
    slow.write_text("#!/bin/sh\nexec sleep 30\n")
    slow.chmod(0o755)
    monkeypatch.setattr(usage, "TIMEOUT", 0.1)
    with pytest.raises(Unknown, match="did not answer"):
        asyncio.run(usage.read("claude", str(slow)))


def test_the_view_has_the_age_and_the_colour() -> None:
    account = Account(limits(five=79.6, week=95), at=NOW - HOUR, why=None)
    view = account.view("claude", NOW)
    assert view["five_hour"]["percent"] == 80 and view["five_hour"]["level"] == "warn"
    assert view["week"]["level"] == "full" and view["why"] is None
    assert view["at"] == (NOW - HOUR).isoformat(timespec="seconds")
    assert view["five_hour"]["resets_at"] == (NOW + HOUR).isoformat(timespec="seconds")
    account.limits = limits(five=79.4)
    assert account.view("claude", NOW)["five_hour"]["level"] == "ok"


def test_no_number_is_null_and_never_0() -> None:
    view = Account().view("backup", NOW)
    assert view == {
        "account": "backup",
        "five_hour": None,
        "week": None,
        "at": None,
        "why": "not read yet",
    }


def test_a_limit_that_started_again_is_not_known() -> None:
    account = Account(limits(), at=NOW, why=None, looked=NOW)
    later = NOW + HOUR
    view = account.view("claude", later)
    assert view["five_hour"] is None and view["week"]["percent"] == 38
    assert view["why"] == "started again, not read since"


def test_when_an_account_is_looked_at_again() -> None:
    account = Account(limits(), looked=NOW)
    assert Account().due(NOW)
    assert not account.due(NOW + usage.EVERY / 2)
    assert account.due(NOW + usage.EVERY)
    assert account.due(NOW - HOUR)  # the clock was put back
    account.limits["five_hour"].resets_at = NOW + usage.EVERY / 4
    assert account.due(NOW + usage.EVERY / 2)  # it started again meanwhile
    account.looked = NOW + usage.EVERY / 2
    assert not account.due(NOW + usage.EVERY / 2)  # once


def test_the_fake() -> None:
    fake = FakeUsage({"claude": limits()})
    assert asyncio.run(fake("claude"))["week"].percent == 38
    with pytest.raises(Unknown):
        asyncio.run(fake("backup"))
