import asyncio
from pathlib import Path

import pytest
from conftest import Recorder

from hubd.daemon import Hub, NotFound
from hubd.model import State
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition
from hubd.vault import _load_step


def test_start_ticks_then_done_saved(vault: Path, hub: Hub, notifier: Recorder) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "104.md"

    async def main() -> None:
        step = await hub.start("demo", "104")  # 104 is in `changes`
        assert step.state == State.doing
        saved = _load_step(step_file)
        assert saved.state == State.doing
        session = saved.runs[-1].session
        # `changes` resumes the last run's chat: same session, same model.
        assert (saved.runs[-1].model, session) == ("haiku", "9c3d…e12")
        await hub.runner.tasks[session]
        assert hub.entry("demo", "104").step.state == State.done

    asyncio.run(main())
    assert _load_step(step_file).state == State.done
    progress = vault / "demo-repo" / "sprint" / "progress" / "104.md"
    assert progress.read_text() == "# Step 104\n- [x] Find the bug\n- [x] Fix it\n"
    assert notifier.sent == [
        ("Run ended", "demo 104 Write the docs: review it, or o reopens the chat")
    ]


def test_invalid_starts(hub: Hub) -> None:
    async def main() -> None:
        with pytest.raises(InvalidTransition, match="no 'start' from 'done'"):
            await hub.start("demo", "103")
        with pytest.raises(InvalidTransition, match="manual step, tick its tasks"):
            await hub.start("demo", "101")
        with pytest.raises(NotFound):
            await hub.start("demo", "999")

    asyncio.run(main())


def test_run_ended_checks_the_session(hub: Hub) -> None:
    async def main() -> None:
        with pytest.raises(NotFound):
            await hub.run_ended("unknown", "102")
        with pytest.raises(NotFound):
            await hub.run_ended("3f2a…c91", "103")  # session of 102, wrong step
        done = await hub.run_ended("3f2a…c91", "102")  # 102 is `doing` in the fixture
        assert done.state == State.done

    asyncio.run(main())


def test_runner_failure_restores_the_file(vault: Path) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "104.md"
    before = step_file.read_bytes()

    class Broken(FakeRunner):
        async def start(self, *args: object) -> None:
            raise OSError("no terminal")

        resume = start

    async def main() -> None:
        hub = Hub(vault, lambda ended: Broken(ended), Recorder())
        with pytest.raises(OSError):
            await hub.start("demo", "104")
        assert hub.entry("demo", "104").step.state == State.changes

    asyncio.run(main())
    assert step_file.read_bytes() == before


def test_tick_manual_step(vault: Path, hub: Hub) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "101.md"  # `by: me`, 3 tasks, todo
    before = step_file.read_text()

    async def tick(n: int) -> tuple[str, list[str]]:
        entry = await hub.tick("demo", "101", n)
        return entry.step.state, [t.state.name for t in entry.tasks]

    async def main() -> None:
        assert await tick(1) == ("doing", ["todo", "done", "todo"])
        assert await tick(1) == ("doing", ["todo", "todo", "todo"])  # untick: stays doing
        await tick(0)
        await tick(1)
        assert await tick(2) == ("done", ["done", "done", "done"])
        assert await tick(2) == ("doing", ["done", "done", "todo"])  # untick a done step
        assert await tick(2) == ("done", ["done", "done", "done"])

    asyncio.run(main())
    # Only the state line and the three marks changed.
    expected = before.replace("state: todo", "state: done").replace("- [ ]", "- [x]")
    assert step_file.read_text() == expected
    assert _load_step(step_file).state == State.done


def test_invalid_ticks(vault: Path, hub: Hub) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "101.md"

    async def main() -> None:
        with pytest.raises(InvalidTransition, match="by: claude"):
            await hub.tick("demo", "102", 0)
        with pytest.raises(NotFound, match="no task 3"):
            await hub.tick("demo", "101", 3)
        for n in range(3):
            await hub.tick("demo", "101", n)
        await hub.approve("demo", "101")  # no branch: nothing to merge
        before = step_file.read_bytes()
        with pytest.raises(InvalidTransition, match="no 'tick' from 'approved'"):
            await hub.tick("demo", "101", 0)
        assert step_file.read_bytes() == before

    asyncio.run(main())


def test_a_run_cut_off_by_an_api_error_stays_doing(hub: Hub, notifier: Recorder) -> None:
    async def main() -> None:
        hub.runner.errors["3f2a…c91"] = "rate_limit"  # 102 is `doing` in the fixture
        step = await hub.run_ended("3f2a…c91", "102")
        assert step.state == State.doing
        assert step.runs[-1].minutes is not None
        assert hub.entry("demo", "102").run_gone  # so o reopens it
        hub.runner.ended.add("3f2a…c91")
        assert (await hub.reopen("demo", "102")).state == State.doing

    asyncio.run(main())
    assert notifier.sent[0] == (
        "Run cut off",
        "demo 102: claude claude hit its usage limit: wait, or A picks another login; "
        "then o reopens the chat, or R resets the step",
    )


def test_reset_sends_a_stuck_step_back_to_todo(vault: Path, hub: Hub) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "103.md"

    async def main() -> None:
        hub.runner.ended.add("7b1e…a04")  # 103's terminal is closed
        before = len(hub.entry("demo", "103").step.runs)
        step = await hub.reset("demo", "103")  # 103 is `done` in the fixture
        assert step.state == State.todo
        assert len(step.runs) == before  # the run lines stay
        with pytest.raises(InvalidTransition, match="no 'reset' from 'todo'"):
            await hub.reset("demo", "103")
        with pytest.raises(InvalidTransition, match="still open"):
            await hub.reset("demo", "102")

    asyncio.run(main())
    assert _load_step(step_file).state == State.todo


def test_mark_done_sends_outside_work_to_review(vault: Path, hub: Hub) -> None:
    step_file = vault / "projects" / "demo" / "steps" / "104.md"

    async def main() -> None:
        step = await hub.mark_done("demo", "104")  # 104 is in `changes`
        assert step.state == State.done
        assert step.runs == hub.entry("demo", "104").step.runs  # no run line added
        with pytest.raises(InvalidTransition, match="no 'mark_done' from 'done'"):
            await hub.mark_done("demo", "104")
        with pytest.raises(InvalidTransition, match="manual step"):
            await hub.mark_done("demo", "101")

    asyncio.run(main())
    assert _load_step(step_file).state == State.done
