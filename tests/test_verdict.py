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


def test_verdict_approve_by_file_merges_with_hours(hub: Hub, repo: Path) -> None:
    path = write_review(hub, "103", "verdict: approve\nhours: 0.25\ncomment:\n")
    step = _load_step(path)
    assert (step.state, step.own_hours) == (State.approved, 0.25)
    assert git(repo, "log", "-1", "--format=%s").startswith("Merge branch 'step/103-ui'")
    progress = (repo / "sprint" / "PROGRESS.md").read_text()
    assert "Time:" in progress and "Anis not recorded" not in progress


def test_verdict_approve_without_hours_is_not_recorded(hub: Hub, repo: Path) -> None:
    path = write_review(hub, "103", "verdict: approve\ncomment:\n")
    assert _load_step(path).own_hours is None
    assert "Anis not recorded" in (repo / "sprint" / "PROGRESS.md").read_text()


def test_verdict_changes_by_file_moves_back_and_starts_no_run(hub: Hub) -> None:
    path = write_review(hub, "103", "verdict: changes\ncomment: rename the button\n")
    entry = hub.entry("demo", "103")
    assert entry.step.state == State.changes == _load_step(path).state
    assert entry.step.review == Review(verdict="changes", comment="rename the button")
    assert hub.runner.started == [] and hub.runner.resumed == []


def test_verdict_on_a_todo_step_is_ignored(hub: Hub, notifier: Recorder) -> None:
    path = write_review(hub, "101", "verdict: approve\ncomment:\n")
    assert _load_step(path).state == State.todo
    assert notifier.sent == [("Verdict ignored", "demo 101: the step is todo, not in review")]


def test_verdict_hubd_wrote_does_not_loop(hub: Hub, notifier: Recorder) -> None:
    asyncio.run(hub.request_changes("demo", "103", "from the hub"))
    path = hub.entry("demo", "103").path
    asyncio.run(hub.reload(path))  # the watch sees hubd's own write
    assert hub.entry("demo", "103").step.state == State.changes
    assert notifier.sent == []


def test_verdict_written_twice_acts_once(hub: Hub, repo: Path, notifier: Recorder) -> None:
    path = write_review(hub, "103", "verdict: approve\ncomment:\n")
    head = git(repo, "rev-parse", "HEAD")
    asyncio.run(hub.reload(path))  # Syncthing writes the file again
    assert git(repo, "rev-parse", "HEAD") == head
    assert hub.entry("demo", "103").step.state == State.approved
    assert notifier.sent == []


def test_verdict_conflict_clears_the_verdict(hub: Hub, repo: Path, notifier: Recorder) -> None:
    (repo / "ui.txt").write_text("other\n")
    git(repo, "add", "ui.txt")
    git(repo, "commit", "-q", "-m", "clash")
    path = write_review(hub, "103", "verdict: approve\ncomment:\n")
    assert "## Review\nverdict:  # conflict\ncomment:\n" in path.read_text()
    assert _load_step(path).state == State.done
    assert _load_step(path).review == Review()
    assert notifier.sent == [("Merge conflict", "demo 103: ui.txt")]
    asyncio.run(hub.reload(path))  # hubd's own clear: nothing acts
    assert notifier.sent == [("Merge conflict", "demo 103: ui.txt")]
    path.write_text(path.read_text().replace("verdict:  # conflict", "verdict: approve"))
    asyncio.run(hub.reload(path))  # Anis approves again: a new try
    assert notifier.sent[-1] == ("Merge conflict", "demo 103: ui.txt")
    assert len(notifier.sent) == 2


def test_verdict_read_by_a_full_reload_still_acts(hub: Hub) -> None:
    # Syncthing brings project.md and the step file in one batch: project.md reloads all first.
    path = hub.vault / "projects" / "demo" / "steps" / "103.md"
    text = path.read_text()
    review = "verdict: changes\ncomment: from the phone\n"
    path.write_text(text.replace("verdict:\ncomment:\n", review))
    asyncio.run(hub.reload(hub.vault / "projects" / "demo" / "project.md"))
    asyncio.run(hub.reload(path))  # finds nothing new in the file
    assert hub.entry("demo", "103").step.state == State.changes == _load_step(path).state
