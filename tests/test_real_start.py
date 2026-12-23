"""Refused starts of the real runner: a fake spawn, a small vault, real files."""

import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient

from hubd import fence, install, room
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners import claude
from hubd.runners.claude import ClaudeCodeRunner
from hubd.settings import Settings
from hubd.states import InvalidTransition

URL = "http://127.0.0.1:8765"
POPEN = subprocess.Popen
PROBLEM = fence.problem  # the real one: conftest turns it off for every test


class Launched:
    def __init__(self, code: int | None = None):
        self.code = code

    def poll(self) -> int | None:
        return self.code


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Vault project `try` with todo steps 901 and 902; spec and command in the repo."""
    repo = tmp_path / "repo"
    for step in ("901", "902"):
        folder = tmp_path / "projects" / "try" / "steps"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{step}.md").write_text(
            f"---\nstep: {step}\ntitle: Note\nstate: todo\nby: claude\n---\n\n"
            "## Runs\n\n## Review\nverdict:\ncomment:\n"
        )
        for path, text in (
            (f"sprint/{step}-note.md", f"# Step {step} — Note\n"),
            (f".claude/commands/sprint-{step}.md", "---\nmodel: haiku\n---\nGo\n"),
        ):
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
    (tmp_path / "projects" / "try" / "project.md").write_text(
        f"---\nname: try\nrepo: {repo}\nmodel: sonnet\nmerge: manual\n---\n"
    )
    return repo


@pytest.fixture
def spawned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[list[str]]:
    """`claude` on PATH, a Popen that only records its argv."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text("#!/bin/sh\n")
    (bin_dir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(claude, "GRACE", 0)
    calls: list[list[str]] = []

    def popen(argv: list[str], **_: object) -> Launched:
        calls.append(argv)
        return Launched()

    monkeypatch.setattr(subprocess, "Popen", popen)
    # `claude --help` would run through the faked Popen: say the flag is there.
    monkeypatch.setattr(ClaudeCodeRunner, "has_remote_control", lambda _: True)
    return calls


@pytest.fixture
def hub(tmp_path: Path, repo: Path, spawned: list[list[str]]) -> Hub:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(install.with_hook({})))
    runner = ClaudeCodeRunner(["term", "{cwd}"], URL, settings)
    return Hub(tmp_path, lambda _: runner, Recorder())


def step_file(hub: Hub, step: str = "901") -> Path:
    return hub.vault / "projects" / "try" / "steps" / f"{step}.md"


def refused(hub: Hub, match: str, spawned: list[list[str]], *, spawns: int = 0) -> None:
    """Start 901: refused with `match`, step file and index as they were."""
    before = step_file(hub).read_bytes()
    with pytest.raises(InvalidTransition, match=match):
        asyncio.run(hub.start("try", "901"))
    assert step_file(hub).read_bytes() == before
    assert hub.entry("try", "901").step.state == State.todo
    assert hub.entry("try", "901").step.runs == []
    assert len(spawned) == spawns


def test_good_start_opens_the_terminal(hub: Hub, repo: Path, spawned: list[list[str]]) -> None:
    step = asyncio.run(hub.start("try", "901"))
    assert step.state == State.doing
    [argv] = spawned
    assert argv[:3] == ["term", str(repo), "claude"]
    assert argv[-1] == "/sprint-901"
    assert "--remote-control" not in argv  # off unless the project or step asks
    assert argv[-3] == "--append-system-prompt" and "/reports/901/report.md" in argv[-2]
    assert "state: doing" in step_file(hub).read_text()


def test_the_fence_knows_the_run_and_its_size(
    hub: Hub, spawned: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fence, "prefix", lambda *run: ["fence", *run])
    step = asyncio.run(hub.start("try", "901"))
    asyncio.run(hub.run_ended(step.runs[-1].session, "901"))
    spec = hub.entry("try", "901").spec
    spec.write_text(spec.read_text() + "\nSize: small\n")
    hub.limits = Settings(runs_ram_gb=12)
    asyncio.run(hub.reopen("try", "901"))
    run = ["fence", "try", "901", step.runs[-1].session]
    # No `Size:` line is medium. The budget lowers no limit under what a big run may take.
    assert [argv[2:8] for argv in spawned] == [
        [*run, (4.5, 9), "claude"],
        [*run, (2.25, 12), "claude"],
    ]
    assert room.together(4.5) == 9


@pytest.mark.parametrize("systemd_run", [None, "#!/bin/sh\necho 'no bus' >&2\nexit 1\n"])
def test_a_run_starts_without_a_fence_when_systemd_gives_none(
    hub: Hub,
    spawned: list[list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    systemd_run: str | None,
) -> None:
    if systemd_run:
        (tmp_path / "bin" / "systemd-run").write_text(systemd_run)
        (tmp_path / "bin" / "systemd-run").chmod(0o755)
    monkeypatch.setattr(subprocess, "Popen", POPEN)  # the refusal is a real one
    monkeypatch.setattr(ClaudeCodeRunner, "_spawn", spawn := AsyncMock())
    monkeypatch.setattr(fence, "problem", PROBLEM)
    step = asyncio.run(hub.start("try", "901"))
    assert step.state == State.doing
    assert spawn.await_args.args[0][2] == "claude"  # right after the terminal: as before


def test_remote_control_true_names_the_run(hub: Hub, spawned: list[list[str]]) -> None:
    path = step_file(hub)
    path.write_text(path.read_text().replace("\n---\n", "\nremote_control: true\n---\n", 1))
    asyncio.run(hub.reload(path))
    asyncio.run(hub.start("try", "901"))
    [argv] = spawned
    assert argv[-5:-3] == ["--remote-control", "try 901"]  # the name the phone lists


def test_no_command_file(hub: Hub, repo: Path, spawned: list[list[str]]) -> None:
    (repo / ".claude/commands/sprint-901.md").unlink()
    refused(hub, "sprint-901.md", spawned)


def test_claude_not_on_path(
    hub: Hub, spawned: list[list[str]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    refused(hub, "claude not on PATH", spawned)


def test_hook_missing(hub: Hub, tmp_path: Path, spawned: list[list[str]]) -> None:
    (tmp_path / "settings.json").write_text("{}")
    refused(hub, "hook missing: run hubd install-hook", spawned)


def test_terminal_not_found(
    hub: Hub, spawned: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def popen(*_: object, **__: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "term")

    monkeypatch.setattr(subprocess, "Popen", popen)
    refused(hub, "terminal did not launch.*term", spawned)


def test_terminal_exits_with_an_error(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: Launched(2))
    refused(hub, "terminal term exited with code 2", [])


def test_terminal_handing_off_to_a_running_instance_is_fine(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: Launched(0))
    assert asyncio.run(hub.start("try", "901")).state == State.doing


def test_another_run_in_the_same_repo(hub: Hub, spawned: list[list[str]]) -> None:
    asyncio.run(hub.start("try", "902"))
    refused(
        hub, "step 902 is running in this folder: .* mark the sprint parallel", spawned, spawns=1
    )


def test_a_manual_step_in_doing_is_not_a_run(hub: Hub) -> None:
    hub.entry("try", "902").step.state = State.doing
    hub.entry("try", "902").step.by = "me"
    assert asyncio.run(hub.start("try", "901")).state == State.doing


def test_model_from_the_command_when_the_step_has_none(hub: Hub, spawned: list[list[str]]) -> None:
    assert asyncio.run(hub.start("try", "901")).runs[-1].model == "haiku"
    assert spawned[0][spawned[0].index("--model") + 1] == "haiku"


def test_the_vault_step_model_wins_over_the_command(hub: Hub, spawned: list[list[str]]) -> None:
    path = step_file(hub)
    path.write_text(path.read_text().replace("by: claude", "by: claude\nmodel: opus"))
    runner = hub.runner
    hub = Hub(hub.vault, lambda _: runner, Recorder())
    assert asyncio.run(hub.start("try", "901")).runs[-1].model == "opus"
    assert spawned[0][spawned[0].index("--model") + 1] == "opus"
    assert hub.command_model(hub.entry("try", "901")) == "haiku"


def test_project_model_when_neither_has_one(hub: Hub, repo: Path) -> None:
    (repo / ".claude/commands/sprint-901.md").write_text("---\ndescription: x\n---\nGo\n")
    assert asyncio.run(hub.start("try", "901")).runs[-1].model == "sonnet"


def test_missing_branch_comes_from_the_spec_and_is_saved(hub: Hub) -> None:
    assert asyncio.run(hub.start("try", "901")).branch == "step/901-note"
    assert "branch: step/901-note" in step_file(hub).read_text()


def test_existing_branch_is_kept(hub: Hub) -> None:
    path = step_file(hub)
    path.write_text(path.read_text().replace("by: claude", "by: claude\nbranch: step/901-old"))
    runner = hub.runner
    hub = Hub(hub.vault, lambda _: runner, Recorder())
    assert asyncio.run(hub.start("try", "901")).branch == "step/901-old"


def test_refused_start_does_not_save_the_branch(hub: Hub, repo: Path, spawned: list) -> None:
    (repo / ".claude/commands/sprint-901.md").unlink()
    refused(hub, "sprint-901.md", spawned)
    assert hub.entry("try", "901").step.branch is None


def test_step_api_serves_the_command_model(hub: Hub) -> None:
    body = TestClient(create_app(hub)).get("/steps/try/901").json()
    assert body["command_model"] == "haiku"
