import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import Recorder

from hubd.daemon import Hub
from hubd.model import Review, State
from hubd.vault import _load_step, load_vault, parse_body


def test_verdict_hours_line_is_read() -> None:
    _, review = parse_body("## Review\nverdict: approve\nhours: 0.5  # own time\ncomment:\n")
    assert review == Review(verdict="approve", hours=0.5)


def test_verdict_sync_conflict_copy_is_not_a_step(vault: Path, hub: Hub) -> None:
    steps = vault / "projects" / "demo" / "steps"
    copy = steps / "103.sync-conflict-20261116-120000-ABC.md"
    shutil.copy(steps / "103.md", copy)
    assert [e.path for e in load_vault(vault).steps].count(copy) == 0
    assert hub._watchable(None, str(copy))  # watched so Today recounts, never loaded
    asyncio.run(hub.reload(copy))
    assert [e.path for e in hub.index.steps].count(copy) == 0
    assert not hub._watchable(None, str(vault / ".obsidian" / "workspace.md"))
    assert not hub._watchable(None, str(vault / ".trash" / "103.md"))
    assert hub._watchable(None, str(steps / "103.md"))


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(vault: Path) -> Path:
    """The demo repo on main, with branch step/103-ui; 103 is `done`, in review."""
    repo = vault / "demo-repo"
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@hubd.invalid")
    (repo / "notes.txt").write_text("main\n")
    git(repo, "add", "notes.txt")
    git(repo, "commit", "-q", "-m", "start")
    git(repo, "checkout", "-q", "-b", "step/103-ui")
    (repo / "ui.txt").write_text("ui\n")
    git(repo, "add", "ui.txt")
    git(repo, "commit", "-q", "-m", "ui")
    git(repo, "checkout", "-q", "main")
    return repo


def write_review(hub: Hub, step_id: str, review: str) -> Path:
    """Anis's editor saves the step file with this `## Review` body; hubd sees the change."""
    path = hub.vault / "projects" / "demo" / "steps" / f"{step_id}.md"
    text = path.read_text()
    start = text.index("## Review\n") + len("## Review\n")
    end = text.find("\n## ", start)
    path.write_text(text[:start] + review + (text[end:] if end != -1 else ""))
    asyncio.run(hub.reload(path))
    return path


def ignored(caplog: pytest.LogCaptureFixture) -> int:
    return sum("in the step file is ignored" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    ("step", "review"),
    [
        ("103", "verdict: approve\nhours: 0.25\ncomment:\n"),
        ("103", "verdict: changes\ncomment: rename the button\n"),
        ("101", "verdict: approve\ncomment:\n"),  # a todo step
    ],
)
def test_verdict_in_a_file_changes_nothing(
    hub: Hub, repo: Path, notifier: Recorder, caplog, step: str, review: str
) -> None:
    """Any app on the phone can write it: only the PC app and the signed taps count (1502)."""
    was, head = hub.entry("demo", step).step.state, git(repo, "rev-parse", "main")
    path = write_review(hub, step, review)
    text = path.read_text()
    asyncio.run(hub.reload(path))  # Syncthing writes the file again
    asyncio.run(hub.reload(hub.vault / "projects" / "demo" / "project.md"))  # reads all again
    assert hub.entry("demo", step).step.state == was == _load_step(path).state
    assert git(repo, "rev-parse", "main") == head
    assert path.read_text() == text
    assert (hub.runner.started, hub.runner.resumed, notifier.sent) == ([], [], [])
    assert ignored(caplog) == 1  # said once


def test_verdict_read_by_a_full_reload_is_ignored_too(hub: Hub, caplog) -> None:
    # Syncthing brings project.md and the step file in one batch: project.md reloads all first.
    path = hub.vault / "projects" / "demo" / "steps" / "103.md"
    review = "verdict: changes\ncomment: from the phone\n"
    path.write_text(path.read_text().replace("verdict:\ncomment:\n", review))
    asyncio.run(hub.reload(hub.vault / "projects" / "demo" / "project.md"))
    asyncio.run(hub.reload(path))
    assert hub.entry("demo", "103").step.state == State.done == _load_step(path).state
    assert ignored(caplog) == 1


def test_verdict_hubd_wrote_is_not_in_the_log(hub: Hub, notifier: Recorder, caplog) -> None:
    asyncio.run(hub.request_changes("demo", "103", "from the hub"))
    asyncio.run(hub.reload(hub.entry("demo", "103").path))  # the watch sees hubd's own write
    assert hub.entry("demo", "103").step.state == State.changes
    assert (notifier.sent, ignored(caplog)) == ([], 0)
