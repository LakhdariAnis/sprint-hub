"""How much of each Claude account is used (1601). Claude is a script here, never the real one.

The answers in `fixtures/claude-usage` are real ones (2.1.354, 2026-12-24), without their long text.
"""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient

from hubd import phone, session, usage
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.fake import FakeRunner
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
        ((ANSWERS / "none.jsonl").read_text(), "could not get it"),
        (report([]), "could not get it"),
        (report([{"kind": "session"}]), "does not know"),
        (report("odd"), "does not know"),
        (report([], "Showing last-known usage"), "could not get new ones"),
        ('{"type":"assistant","message":{}}\n', "no Pro or Max"),
        ("Invalid API key\n", "no Pro or Max"),
        ("", "no Pro or Max"),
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
    assert view["why"] == "started again"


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


@pytest.fixture
def hub(vault: Path, notifier: Recorder) -> Hub:
    path = vault / "projects" / "demo" / "project.md"
    path.write_text(path.read_text().replace("---\n", "---\naccount: personal\n", 1))
    fake = FakeUsage({"claude": limits(), "personal": limits(84, 96)})
    session.use({"personal": "~/.claude-personal"}, vault)
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=0), notifier, limits_of=fake)
    hub.now = lambda: NOW.replace(tzinfo=None)
    return hub


def shown(hub: Hub) -> dict[str, tuple]:
    def percent(limit: dict | None) -> int | None:
        return limit and limit["percent"]

    return {
        a["account"]: (percent(a["five_hour"]), percent(a["week"]), a["why"])
        for a in hub.usage_view()
    }


def test_two_accounts(hub: Hub) -> None:
    assert shown(hub) == {
        "claude": (None, None, "not read yet"),
        "personal": (None, None, "not read yet"),
    }
    with hub.subscribe() as events:
        asyncio.run(hub.read_usage())
        assert shown(hub) == {"claude": (62, 38, None), "personal": (84, 96, None)}
        sent = [events.get_nowait() for _ in range(events.qsize())]
    assert sent[-1] == {"type": "usage", "accounts": hub.usage_view()}
    assert phone.state(hub)["usage"] == hub.usage_view()
    assert TestClient(create_app(hub)).get("/usage").json() == hub.usage_view()


def test_a_look_that_fails_keeps_the_old_number_and_its_age(hub: Hub) -> None:
    asyncio.run(hub.read_usage())
    at = hub.usage_view()[0]["at"]
    hub.limits_of = FakeUsage({"personal": limits(85, 96)})
    hub.now = lambda: (NOW + usage.EVERY).replace(tzinfo=None)
    asyncio.run(hub.read_usage())
    why = "Claude could not get it"
    assert shown(hub) == {"claude": (62, 38, why), "personal": (85, 96, None)}
    assert [a["at"] == at for a in hub.usage_view()] == [True, False]


def test_only_what_is_due_is_asked(hub: Hub) -> None:
    asked = []

    async def ask(account: str) -> usage.Limits:
        asked.append(account)
        return limits()

    hub.limits_of = ask
    asyncio.run(hub.read_usage())
    asyncio.run(hub.read_usage())
    assert asked == ["claude", "personal"]
    hub.now = lambda: (NOW + HOUR).replace(tzinfo=None)  # the 5 hour limit starts again
    assert shown(hub)["claude"] == (None, 38, "started again")
    asyncio.run(hub.read_usage())
    assert asked == ["claude", "personal"] * 2


def test_hubd_ends_in_the_middle_of_a_look(hub: Hub) -> None:
    ended = []

    async def hang(account: str) -> usage.Limits:
        try:
            await asyncio.sleep(60)
        finally:
            ended.append(account)
        return {}

    async def go() -> None:
        stop = asyncio.Event()
        loop = asyncio.create_task(hub.usage_loop(stop))
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(loop, 1)

    hub.limits_of = hang
    asyncio.run(go())
    assert ended == ["claude"]


def test_the_accounts_are_those_of_the_projects(hub: Hub, vault: Path) -> None:
    def used() -> list[str]:
        return [a["account"] for a in hub.usage_view() if a["used"]]

    session.use({"personal": "~/p", "backup": "~/b"}, vault)
    assert used() == ["claude", "personal"]  # not `backup`: no project uses it
    assert list(shown(hub)) == ["claude", "personal", "backup"]
    other = next(p for name, p in hub.index.projects.items() if name != "demo")
    other.account = "backup"
    assert used() == ["claude", "personal", "backup"]
    other.archived = True
    assert used() == ["claude", "personal"]


def test_a_login_is_seen_and_its_usage_read(hub: Hub) -> None:
    hub.runner.lacks = {"login": "personal account: not logged in"}
    asked = []

    async def ask(account: str) -> usage.Limits:
        asked.append(account)
        return limits()

    hub.limits_of = ask

    async def look() -> None:
        hub.logins.clear()
        await hub.check_logins()
        await hub.read_usage()

    with hub.subscribe() as events:
        asyncio.run(look())
        assert asked == []  # Claude is not started for an account with no login
        assert shown(hub)["personal"] == (None, None, "not logged in")
        assert [a["login"] for a in hub.usage_view()] == [False, False]
        before = events.qsize()
        asyncio.run(look())
        assert events.qsize() == before  # nothing changed, nothing is said
        hub.runner.lacks = {}
        asyncio.run(hub.check_logins())
        assert hub.short.is_set()  # it wakes `usage_loop`
        assert events.qsize() == before + 1
    asyncio.run(look())
    assert asked == ["claude", "personal"]
    assert [a["login"] for a in hub.usage_view()] == [True, True]
