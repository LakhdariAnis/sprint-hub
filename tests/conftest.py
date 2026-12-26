import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from hubd import fence, session
from hubd.daemon import Hub
from hubd.runners.fake import FakeRunner

FIXTURE = Path(__file__).parent / "fixtures" / "vault"


class Recorder:
    """A Notifier that keeps what it was asked to show."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.clicks: list[Callable[[], None] | None] = []

    def notify(self, title: str, body: str, on_click: Callable[[], None] | None = None) -> None:
        self.sent.append((title, body))
        self.clicks.append(on_click)


def needs(vault: Path, step_id: str, ids: str, project: str = "demo") -> None:
    """Give the step `needs: [<ids>]`, before the hub reads the vault."""
    path = vault / "projects" / project / "steps" / f"{step_id}.md"
    path.write_text(path.read_text().replace("by: claude", f"by: claude\nneeds: [{ids}]", 1))


@pytest.fixture(autouse=True)
def no_fence(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests start no systemd scope, and never one next to Anis's real runs."""
    monkeypatch.setattr(fence, "SLICE", "hubtest.slice")
    monkeypatch.setattr(fence, "CHATS", "hubtest.slice")
    monkeypatch.setattr(fence, "problem", lambda: "off in tests")


@pytest.fixture(autouse=True)
def same_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A list of accounts that a test sets ends with it."""
    monkeypatch.setattr(session, "CONFIG_DIRS", dict(session.CONFIG_DIRS))


@pytest.fixture(autouse=True)
def demo_without_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """The demo's step that waits for room is off, but where a test turns it on."""
    monkeypatch.setenv("HUBD_DEMO_ROOM", "0")


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    """A copy of the fixture vault, plus a spec for step 104 so it can run."""
    shutil.copytree(FIXTURE, tmp_path, dirs_exist_ok=True)
    (tmp_path / "demo-repo" / "sprint" / "104-retry.md").write_text(
        "# Step 104 — Retry\n\n## Tasks\n- Find the bug\n- Fix it\n"
    )
    return tmp_path


@pytest.fixture
def notifier() -> Recorder:
    return Recorder()


@pytest.fixture
def hub(vault: Path, notifier: Recorder) -> Hub:
    return Hub(vault, lambda ended: FakeRunner(ended, delay=0), notifier)
