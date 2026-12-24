"""What a project's Claude account lacks (1305), with made-up Claude homes. Never the real ones."""

import asyncio
import json
import subprocess
import time
from pathlib import Path

import pytest
from conftest import Recorder

from hubd import accounts, install, session
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.claude import ClaudeCodeRunner
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition

DAY = 86_400_000  # ms


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude-personal").mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(session, "CONFIG_DIRS", {"personal": home / ".claude-personal"})
    for key in accounts.KEYS:
        monkeypatch.delenv(key, raising=False)
    return home


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "work" / "robot"
    (repo / "src").mkdir(parents=True)
    git(repo, "init", "-q")
    return repo


def git(repo: Path, *args: str) -> None:
    who = ("-c", "user.name=t", "-c", "user.email=t@t")
    subprocess.run(["git", "-C", repo, *who, *args], check=True, capture_output=True)


def write(path: Path, data: object) -> None:
    path.write_text(data if isinstance(data, str) else json.dumps(data))


def login(config: Path, ends: float = 5) -> None:
    ms = time.time() * 1000 + ends * DAY
    oauth = {"accessToken": "x", "refreshToken": "x", "refreshTokenExpiresAt": ms}
    write(config / ".credentials.json", {"claudeAiOauth": oauth})


def trust(state: Path, *folders: Path, yes: bool = True) -> None:
    write(state, {"projects": {str(f): {"hasTrustDialogAccepted": yes} for f in folders}})


def fine(home: Path, repo: Path, account: str = "personal") -> Path:
    """An account with nothing missing; its folder."""
    config = home / (".claude" if account == "claude" else ".claude-personal")
    login(config)
    trust((home if account == "claude" else config) / ".claude.json", repo)
    write(config / "settings.json", install.with_hook({}))
    return config


@pytest.mark.parametrize("account", ["claude", "personal"])
def test_all_fine(home: Path, repo: Path, account: str) -> None:
    fine(home, repo, account)
    assert accounts.missing(account, repo) == {}
    other = {"claude": "personal", "personal": "claude"}[account]
    assert set(accounts.missing(other, repo)) == {"login", "trust", "hooks"}  # each its own


def test_no_login(home: Path, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = fine(home, repo)
    file = config / ".credentials.json"

    def lacks() -> set[str]:
        return set(accounts.missing("personal", repo))

    file.unlink()
    assert lacks() == {"login"}
    text = accounts.missing("personal", repo)["login"]
    assert text.startswith("personal account: not logged in")
    assert "run CLAUDE_CONFIG_DIR=~/.claude-personal claude, then /login" in text
    write(file, {"mcpOAuth": {}})  # after /logout only other logins are left
    assert lacks() == {"login"}
    login(config, ends=-1)
    assert lacks() == {"login"}
    write(file, '{"claudeAiOauth": {"acc')  # half written: no alarm
    assert lacks() == set()
    file.unlink()
    write(config / "settings.json", install.with_hook({"env": {accounts.KEYS[0]: "k"}}))
    assert lacks() == set()
    write(config / "settings.json", install.with_hook({}))
    monkeypatch.setenv(accounts.KEYS[2], "t")
    assert lacks() == set()


def test_no_trust(home: Path, repo: Path, tmp_path: Path) -> None:
    config = fine(home, repo)
    state = config / ".claude.json"
    trust(state, repo, yes=False)
    found = accounts.missing("personal", repo / "src")
    assert set(found) == {"trust"}
    assert f"personal account: does not trust the folder {repo} yet" in found["trust"]
    trust(state, repo.parent)  # a repository needs its own yes
    assert set(accounts.missing("personal", repo)) == {"trust"}
    plain = tmp_path / "work" / "notes"
    plain.mkdir()
    assert accounts.missing("personal", plain) == {}  # no repository: the folder above counts
    state.unlink()
    assert set(accounts.missing("personal", repo)) == {"trust"}
    write(state, "not json")
    assert accounts.missing("personal", repo) == {}


def test_a_worktree_has_the_trust_of_its_repo(home: Path, repo: Path, tmp_path: Path) -> None:
    config = fine(home, repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "x")
    tree = tmp_path / "trees" / "sprint-3"
    git(repo, "worktree", "add", "-q", str(tree))
    assert accounts.missing("personal", tree) == {}
    trust(config / ".claude.json", tree)
    assert set(accounts.missing("personal", tree)) == {"trust"}


def test_no_hooks(home: Path, repo: Path) -> None:
    config = fine(home, repo)
    write(config / "settings.json", {})
    found = accounts.missing("personal", repo)
    assert set(found) == {"hooks"}
    assert found["hooks"].startswith("personal account: ")
    assert "run hubd install-hook" in found["hooks"]


def test_the_hooks_of_before_1510_are_enough_for_a_run(home: Path, repo: Path) -> None:
    config = fine(home, repo)
    old = install.with_hook({})
    for event in install.OPTIONAL:
        del old["hooks"][event]
    write(config / "settings.json", old)
    assert accounts.missing("personal", repo) == {}


def test_nothing_of_claude_is_changed(home: Path, repo: Path) -> None:
    fine(home, repo)
    trust(home / ".claude.json", repo, yes=False)

    def files() -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}

    before = files()
    accounts.missing("personal", repo)
    accounts.missing("claude", repo)
    assert files() == before


def test_a_chat_that_started_needs_no_trust(home: Path, repo: Path) -> None:
    config = fine(home, repo)
    trust(config / ".claude.json")
    runner = ClaudeCodeRunner(["term"], "http://hub")
    assert set(runner.missing(repo, "personal", "s1")) == {"trust"}
    (config / "projects" / "-robot").mkdir(parents=True)
    (config / "projects" / "-robot" / "s1.jsonl").touch()
    assert runner.missing(repo, "personal", "s1") == {}
    assert set(runner.missing(repo, "personal", None)) == {"trust"}


# In hubd: the line in "needs".

TRUST = {"trust": "personal account: does not trust it"}


def lines(hub: Hub) -> list[tuple[str, str, str]]:
    needs = hub.now_view()["needs"]
    return [(n["project"], n["step"], n["why"]) for n in needs if n["kind"] == "account"]


def test_a_run_that_waits_has_a_line_until_it_is_solved(hub: Hub) -> None:
    async def go() -> None:
        hub.runner.lacks = TRUST
        hub.runner.delay = 60
        for e in hub.index.steps:
            e.run_gone = True  # the runs of the fixture vault
        await hub.start("demo", "104")
        assert lines(hub) == [("demo", "104", TRUST["trust"])]  # it starts: Claude asks there
        assert hub.entry("demo", "104").step.state == State.doing
        await hub.check_accounts()
        version = hub.now_version
        await hub.check_accounts()
        assert hub.now_version == version  # nothing new: the page does not load again
        hub.runner.lacks = {}
        await hub.check_accounts()
        assert lines(hub) == [] and hub.now_version > version
        await hub.close()

    asyncio.run(go())


def test_a_refused_start_has_a_line_too(vault: Path, notifier: Recorder) -> None:
    class NoHook(FakeRunner):
        def refusal(self, *_: object, **__: object) -> str | None:
            return self.lacks.get("hooks")

    hub = Hub(vault, lambda ended: NoHook(ended, delay=0), notifier)
    for e in hub.index.steps:
        e.run_gone = True

    async def go() -> None:
        hub.runner.lacks = {"hooks": "personal account: no hook"}
        with pytest.raises(InvalidTransition, match="no hook"):
            await hub.start("demo", "104")
        assert hub.entry("demo", "104").step.state != State.doing
        assert lines(hub) == [("demo", "104", "personal account: no hook")]
        hub.runner.lacks = {}
        await hub.check_accounts()
        assert lines(hub) == [] and hub.asked == set()

    asyncio.run(go())


def test_the_next_step_of_a_queue_is_looked_at_before_it_runs(hub: Hub) -> None:
    for e in hub.index.steps:
        e.run_gone = True
    hub.bulks["demo"] = {"sprint": 1, "queue": ["104"], "running": None}
    hub.runner.lacks = TRUST
    asyncio.run(hub.check_accounts())
    assert lines(hub) == [("demo", "104", TRUST["trust"])]
    # One line is enough when a run of the project says the same already.
    doing = next(e for e in hub.index.steps if e.step.state == State.doing)
    assert doing.project == "demo"
    doing.run_gone = False
    asyncio.run(hub.check_accounts())
    assert lines(hub) == [("demo", doing.step.step, TRUST["trust"])]


def test_an_odd_file_of_claude_stops_nothing(
    hub: Hub, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(hub.runner, "missing", lambda *_: 1 / 0)
    asyncio.run(hub.check_accounts())
    asyncio.run(hub.check_accounts())
    assert len(caplog.records) == 1 and lines(hub) == []
