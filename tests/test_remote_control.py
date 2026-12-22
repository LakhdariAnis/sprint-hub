import asyncio
from pathlib import Path

import pytest
from conftest import Recorder

from hubd.daemon import Hub, remote_control
from hubd.model import Project, State, Step
from hubd.runners.fake import FakeRunner


class Remote(FakeRunner):
    """Keeps the `remote` of each launch; `has_flag` says whether claude lists the flag."""

    has_flag = True

    def __init__(self, *args: object, **kw: object) -> None:
        super().__init__(*args, **kw)
        self.remotes: list[str | None] = []

    def has_remote_control(self) -> bool:
        return self.has_flag

    async def start(self, *args: object, **kw: object) -> None:
        self.remotes.append(args[7] if len(args) > 7 else None)
        await super().start(*args, **kw)

    async def resume(self, *args: object, **kw: object) -> None:
        self.remotes.append(args[6] if len(args) > 6 else None)
        await super().resume(*args, **kw)


def hub_with(vault: Path, notifier: Recorder, has_flag: bool = True) -> Hub:
    def make(ended: object) -> Remote:
        runner = Remote(ended, delay=0)
        runner.has_flag = has_flag
        return runner

    return Hub(vault, make, notifier)


def set_field(path: Path, line: str) -> None:
    text = path.read_text()
    path.write_text(text.replace("\n---\n", f"\n{line}\n---\n", 1))


def project(rc: bool) -> Project:
    return Project(name="p", model="sonnet", merge="manual", remote_control=rc)


@pytest.mark.parametrize(
    ("proj", "step", "want"),
    [
        (True, None, "on"),
        (False, None, "off (project)"),
        (True, False, "off (step)"),
        (False, True, "on"),  # the step wins over the project
        (False, False, "off (step)"),
    ],
)
def test_state(proj: bool, step: bool | None, want: str) -> None:
    s = Step(step="1", title="t", state="todo", remote_control=step)
    assert remote_control(project(proj), s) == want


def test_off_without_a_setting(vault: Path, notifier: Recorder) -> None:
    async def main() -> list[str | None]:
        hub = hub_with(vault, notifier)
        await hub.start("demo", "104")
        return hub.runner.remotes

    assert asyncio.run(main()) == [None]


def test_start_and_resume_carry_the_name(vault: Path, notifier: Recorder) -> None:
    set_field(vault / "projects" / "demo" / "project.md", "remote_control: true")

    async def main(fresh: bool) -> Remote:
        hub = hub_with(vault, notifier)
        await hub.start("demo", "104", fresh=fresh)
        return hub.runner

    step = vault / "projects" / "demo" / "steps" / "104.md"
    before = step.read_bytes()
    resumed = asyncio.run(main(False))  # `changes` with a comment: the last chat resumes
    assert (resumed.remotes, len(resumed.resumed)) == (["demo 104"], 1)
    step.write_bytes(before)  # `changes` again
    started = asyncio.run(main(True))
    assert (started.remotes, len(started.started)) == (["demo 104"], 1)


def test_off_by_project_and_step_overrides(vault: Path, notifier: Recorder) -> None:
    set_field(vault / "projects" / "demo" / "project.md", "remote_control: false")

    async def run() -> list[str | None]:
        hub = hub_with(vault, notifier)
        await hub.start("demo", "104")
        return hub.runner.remotes

    step = vault / "projects" / "demo" / "steps" / "104.md"
    before = step.read_bytes()
    assert asyncio.run(run()) == [None]
    step.write_bytes(before)
    set_field(step, "remote_control: true")
    assert asyncio.run(run()) == ["demo 104"]


def test_off_by_step(vault: Path, notifier: Recorder) -> None:
    set_field(vault / "projects" / "demo" / "steps" / "104.md", "remote_control: false")

    async def run() -> list[str | None]:
        hub = hub_with(vault, notifier)
        await hub.start("demo", "104")
        return hub.runner.remotes

    assert asyncio.run(run()) == [None]


def test_missing_flag_starts_without_it_and_says_so_once(vault: Path, notifier: Recorder) -> None:
    set_field(vault / "projects" / "demo" / "project.md", "remote_control: true")

    async def main() -> list[str | None]:
        hub = hub_with(vault, notifier, has_flag=False)
        await hub.start("demo", "104")
        hub.entry("demo", "104").step.state = State.changes  # as if it came back for changes
        await hub.start("demo", "104", fresh=True)
        return hub.runner.remotes

    assert asyncio.run(main()) == [None, None]
    assert [t for t, _ in notifier.sent].count("Remote Control off") == 1
