import shutil
from pathlib import Path

from hubd.daemon import Hub
from hubd.model import Review
from hubd.vault import load_vault, parse_body


def test_verdict_hours_line_is_read() -> None:
    _, review = parse_body("## Review\nverdict: approve\nhours: 0.5  # own time\ncomment:\n")
    assert review == Review(verdict="approve", hours=0.5)


def test_verdict_sync_conflict_copy_is_not_a_step(vault: Path, hub: Hub) -> None:
    steps = vault / "projects" / "demo" / "steps"
    copy = steps / "103.sync-conflict-20261116-120000-ABC.md"
    shutil.copy(steps / "103.md", copy)
    assert [e.path for e in load_vault(vault).steps].count(copy) == 0
    assert not hub._watchable(None, str(copy))
    assert not hub._watchable(None, str(vault / ".obsidian" / "workspace.md"))
    assert not hub._watchable(None, str(vault / ".trash" / "103.md"))
    assert hub._watchable(None, str(steps / "103.md"))
