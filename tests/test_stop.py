"""Anis stops a step or a bulk run, and lets it go on (1504)."""

import asyncio
import os
import subprocess
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_bulk import checklist, new_hub
from test_bulk import state as state  # fixtures: `review: sprint`, steps 201-203 of sprint 2
from test_sprint_branch import repo as repo

from hubd import daemon, fence, room
from hubd.api import create_app
from hubd.daemon import BY_YOU, Hub
from hubd.model import DayPlan, DayProject, Run, State, Step
from hubd.runners.claude import ClaudeCodeRunner
from hubd.states import InvalidTransition

PROBLEM = fence.problem  # the real one: conftest turns it off for every test


@pytest.fixture
def hub(vault: Path, repo: Path, state: Path) -> Hub:
    """Its runs go on for minutes."""
    return new_hub(vault, state)


def session(hub: Hub, step_id: str) -> str:
    return hub.entry("demo", step_id).step.runs[-1].session


def is_stopped(hub: Hub, step_id: str) -> bool:
    entry = hub.entry("demo", step_id)
    return entry.step.state == State.doing and entry.run_gone


async def refused(call: object, why: str) -> None:
    with pytest.raises(InvalidTransition, match=why):
        await call


def test_stop_ends_claude_and_keeps_the_step(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        (repo / "half.py").write_text("x = 1\n")
        await hub.stop("demo", "201")
        assert is_stopped(hub, "201")
        assert hub.runner.closed == [session(hub, "201")]
        assert hub.entry("demo", "201").step.runs[-1].minutes == 0
        assert (repo / "half.py").read_text() == "x = 1\n"
        await refused(hub.stop("demo", "201"), "stopped already")

    asyncio.run(main())
    assert is_stopped(new_hub(hub.vault), "201") is False  # the fake's chats run after a restart


def test_what_the_stopped_claude_still_says_is_no_end(hub: Hub) -> None:
    """Its `SessionEnd` comes while it ends, or after that."""

    async def main() -> None:
        await hub.start("demo", "201")
        close, late = hub.runner.close, []

        def ends(session_id: str) -> None:
            close(session_id)
            loop.call_soon_threadsafe(
                lambda: late.append(asyncio.create_task(hub.run_ended(session_id, "201")))
            )

        loop = asyncio.get_running_loop()
        hub.runner.close = ends
        await hub.stop("demo", "201")
        await asyncio.gather(*late)
        assert late and is_stopped(hub, "201")
        await hub.run_ended(session(hub, "201"), "201")
        assert await hub.run_stopped(session(hub, "201"), "201") is False
        assert is_stopped(hub, "201")

    asyncio.run(main())


def test_nothing_to_stop(hub: Hub) -> None:
    async def main() -> None:
        await refused(hub.stop("demo", "201"), "step 201 does not run, it is todo")
        await hub.start("demo", "201")
        await hub.finish("demo", "201")  # it just ended
        await refused(hub.stop("demo", "201"), "step 201 does not run, it is done")
        assert hub.runner.closed == []

    asyncio.run(main())


def test_two_stops_at_once_are_one(hub: Hub) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        first = asyncio.create_task(hub.stop("demo", "201"))
        await asyncio.sleep(0)
        await refused(hub.stop("demo", "201"), "stopping already")
        await first
        assert is_stopped(hub, "201")

    asyncio.run(main())


def test_a_claude_that_does_not_end_still_runs(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daemon, "HALT", 0.3)

    async def main() -> None:
        await hub.start("demo", "201")
        hub.runner.close = lambda _: None
        await refused(hub.stop("demo", "201"), "Claude did not end")
        assert not hub.entry("demo", "201").run_gone and hub.halted == set()
        await hub.run_ended(session(hub, "201"), "201")  # its end counts again
        assert hub.entry("demo", "201").step.state == State.done

    asyncio.run(main())


def test_a_terminal_that_still_opens_is_stopped_too(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "CLOSED", 5.0)

    async def main() -> None:
        await hub.start("demo", "201")
        looks = iter([False, False, True, False])  # the process comes a moment later
        hub.runner.left = lambda _: next(looks)
        await hub.stop("demo", "201")
        assert hub.runner.closed == [session(hub, "201")]
        assert next(looks, None) is None

    asyncio.run(main())


def test_an_old_run_that_is_gone_needs_no_wait(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daemon, "STARTING", timedelta(0))

    async def main() -> None:
        await hub.start("demo", "201")
        hub.runner.ended.add(session(hub, "201"))  # its end never reached hubd
        await asyncio.wait_for(hub.stop("demo", "201"), 1)
        assert is_stopped(hub, "201") and hub.runner.closed == []

    asyncio.run(main())


def test_a_message_that_waited_does_not_start_it_again(hub: Hub) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        old = await hub.message("demo", "201", "one more thing")
        await hub.stop("demo", "201")
        assert (old["state"], "stopped before Claude got it" in old["reason"]) == ("refused", True)
        await hub.deliver()
        assert is_stopped(hub, "201") and hub.runner.resumed == []

    asyncio.run(main())


def test_stop_in_the_web_app(hub: Hub) -> None:
    with TestClient(create_app(hub)) as client:
        assert client.post("/steps/demo/201/stop").status_code == 409
        client.post("/steps/demo/201/start")
        assert client.post("/steps/demo/201/stop").json()["state"] == "doing"
        assert client.get("/steps/demo/201").json()["run_gone"] is True
        assert client.post("/steps/demo/999/stop").status_code == 404


def test_a_step_stopped_in_a_bulk_run_stops_the_run(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await hub.bulk("demo", 3)
        sent = len(hub.notifier.sent)
        await hub.stop("demo", "201")
        assert is_stopped(hub, "201")
        status = hub.bulk_status("demo")
        assert (status["running"], status["queue"]) == (None, [])
        assert status["stopped"] == {"step": "201", "reason": BY_YOU}
        [run] = hub.last_bulks("demo")
        assert (run["state"], run["steps"]) == ("stopped", ["201", "202", "203"])
        checklist(repo, "201")
        await hub.check_bulk(datetime.now() + timedelta(hours=9))
        assert is_stopped(hub, "201") and len(hub.runner.started) == 1  # nothing goes on
        assert len(hub.notifier.sent) == sent  # he knows it

    asyncio.run(main())


# It goes on


def test_a_stopped_step_goes_on_in_the_same_chat(hub: Hub) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        chat = session(hub, "201")
        await hub.stop("demo", "201")
        step = await hub.start("demo", "201")
        assert [r.session for r in step.runs] == [chat, chat]
        [(resumed, prompt)] = hub.runner.resumed
        assert resumed == chat and prompt.startswith("sprint-hub: this run was stopped")
        assert not hub.entry("demo", "201").run_gone and len(hub.runner.started) == 1
        await refused(hub.start("demo", "201"), "no 'start' from 'doing'")  # it runs
        await hub.stop("demo", "201")  # and again
        await hub.start("demo", "201")
        await hub.run_ended(chat, "201")  # now its end counts
        assert hub.entry("demo", "201").step.state == State.done

    asyncio.run(main())


def test_go_on_that_fails_leaves_it_stopped(hub: Hub) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        await hub.stop("demo", "201")
        before = hub.entry("demo", "201").path.read_bytes()

        async def no_terminal(*_: object) -> None:
            raise InvalidTransition("terminal did not launch")

        hub.runner.resume = no_terminal
        await refused(hub.start("demo", "201"), "terminal did not launch")
        assert is_stopped(hub, "201")
        assert hub.entry("demo", "201").path.read_bytes() == before

    asyncio.run(main())


def test_a_chat_that_is_still_open_is_not_opened_twice(hub: Hub) -> None:
    """Cut off by an API error: the step is `gone`, its terminal is not."""

    async def main() -> None:
        await hub.start("demo", "201")
        hub.entry("demo", "201").run_gone = True
        await refused(hub.start("demo", "201"), "the chat is still open")

    asyncio.run(main())


def test_a_message_after_the_stop_goes_on_too(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daemon, "CLOSED", 0.0)
    hub.entry("demo", "102").step.state = State.todo  # the fixture's own run, in the same folder

    async def main() -> None:
        await hub.start("demo", "201")
        await hub.stop("demo", "201")
        await hub.message("demo", "201", "use the other table")
        await hub.deliver()  # two looks: the process has to be gone for a moment
        await hub.deliver()
        [(chat, prompt)] = hub.runner.resumed
        assert chat == session(hub, "201") and "use the other table" in prompt
        assert not hub.entry("demo", "201").run_gone
        await hub.run_ended(chat, "201")
        assert hub.entry("demo", "201").step.state == State.done

    asyncio.run(main())


# A bulk run


async def starts(hub: Hub, *steps: str) -> dict:
    return await hub.bulk("demo", sprint=2, steps=steps)


async def ends(hub: Hub, repo: Path, step_id: str) -> None:
    """Its Claude is done with the whole step."""
    await asyncio.sleep(0.05)  # the fake writes its checklist unticked first
    checklist(repo, step_id)
    await hub.run_stopped(session(hub, step_id), step_id)


def queue(hub: Hub) -> tuple[str | None, list[str], str | None]:
    q = hub.bulk_status("demo")
    return q["running"], q["queue"], (q["stopped"] or {}).get("step")


def test_only_the_steps_he_ticked_run_in_order(hub: Hub) -> None:
    async def main() -> None:
        assert (await starts(hub, "203", "201"))["queued"] == ["201", "203"]
        assert queue(hub) == ("201", ["203"], None)

    asyncio.run(main())


def test_all_of_the_steps_or_none(hub: Hub, vault: Path, repo: Path) -> None:
    spec = repo / "sprint" / "203-s.md"
    spec.write_text(spec.read_text() + "\nBulk: no — discussion\n")
    hub.entry("demo", "202").step.needs = ["203"]

    async def main() -> None:
        await refused(starts(hub, "201", "203"), "step 203: discussion")
        await refused(starts(hub, "201", "202"), "step 202: needs 203")
        await refused(starts(hub, "201", "x1"), "step x1 is not in sprint 2")
        with pytest.raises(daemon.NotFound):
            await starts(hub, "201", "999")
        await refused(hub.bulk("demo", sprint=1, steps=["103"]), "step 103 cannot start, it is do")
        hub.runner.refusal = lambda *_: "claude not on PATH"
        await refused(starts(hub, "201"), "claude not on PATH")
        assert hub.bulks == {} and hub.runner.started == [] and hub.notifier.sent == []

    asyncio.run(main())


def test_stop_after_the_step_that_runs(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await starts(hub, "201", "202", "203")
        await hub.bulk_stop("demo", 2)
        assert queue(hub) == ("201", [], "202") and hub.runner.closed == []
        [run] = hub.last_bulks("demo")
        assert (run["state"], run["steps"]) == ("stopped", ["201", "202", "203"])
        await refused(hub.bulk_stop("demo", 2), "step 201 is the last one of the run")
        await ends(hub, repo, "201")
        assert hub.entry("demo", "201").step.state == State.done
        assert queue(hub) == (None, [], "202") and len(hub.runner.started) == 1
        assert not [t for t, _ in hub.notifier.sent if t.startswith("Bulk")]  # not "Bulk done"
        assert [n for n in hub.now_view()["needs"] if n["kind"] == "stopped"] == []
        await refused(hub.bulk_stop("demo", 2), "has no bulk run going")
        await starts(hub, "202", "203")
        assert queue(hub) == ("202", ["203"], None)

    asyncio.run(main())


def test_started_again_while_the_last_step_finishes(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await starts(hub, "201", "202", "203")
        await hub.bulk_stop("demo", 2)
        await starts(hub, "203")
        assert queue(hub) == ("201", ["203"], None) and len(hub.runner.started) == 1
        await ends(hub, repo, "201")
        assert queue(hub) == ("203", [], None)

    asyncio.run(main())


def test_stop_with_the_step_and_all_goes_on(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await starts(hub, "201", "202")
        chat = session(hub, "201")
        await hub.bulk_stop("demo", 2, now=True)
        assert is_stopped(hub, "201") and queue(hub) == (None, [], "201")
        assert hub.last_bulks("demo")[0]["steps"] == ["201", "202"]
        await starts(hub, "201", "202")
        assert queue(hub) == ("201", ["202"], None)
        assert [s for s, _ in hub.runner.resumed] == [chat] and chat in hub.runner.bulk
        assert "This run is a bulk run" in hub.runner.rules[chat]
        await ends(hub, repo, "201")
        assert queue(hub) == ("202", [], None)

    asyncio.run(main())


def test_stop_when_the_step_just_ended(hub: Hub) -> None:
    """The next one must not start, and the tap is not refused."""

    async def main() -> None:
        await starts(hub, "201", "202")
        close = hub._halt

        async def ended(run: object) -> bool:
            hub.halted.clear()
            await hub.finish("demo", "201")
            return await close(run)

        hub._halt = ended
        await hub.bulk_stop("demo", 2, now=True)
        assert hub.entry("demo", "201").step.state == State.done
        assert hub.entry("demo", "202").step.state == State.todo
        assert queue(hub)[:2] == (None, [])

    asyncio.run(main())


def test_stop_a_run_that_waits(hub: Hub) -> None:
    async def main() -> None:
        hub._hold = lambda *_: ("ram", "waiting for RAM")
        await starts(hub, "201", "202")
        assert hub.bulk_status("demo")["waiting"]
        await hub.bulk_stop("demo", 2, now=True)
        assert queue(hub) == (None, [], "201") and not hub.bulk_status("demo")["waiting"]
        await hub.check_bulk()
        assert hub.runner.started == []

    asyncio.run(main())


def test_a_stopped_queue_says_why_its_last_step_failed(hub: Hub) -> None:
    async def main() -> None:
        await starts(hub, "201", "202")
        await hub.bulk_stop("demo", 2)
        hub.runner.errors[session(hub, "201")] = "overloaded"  # else it waits and tries again
        await hub.run_ended(session(hub, "201"), "201")
        assert queue(hub) == (None, [], "201") and is_stopped(hub, "201")
        assert "retry_at" not in hub.bulks["demo"]
        assert hub.last_bulks("demo")[0]["steps"] == ["201", "202"]

    asyncio.run(main())


def test_a_stopped_lane_of_the_day_starts_again(hub: Hub) -> None:
    lane = DayProject(project="demo", mode="alone", goal="202")
    today = hub.now().date()
    hub.now = lambda: datetime.combine(today, time(10))  # in a shift
    hub.index.days[today] = DayPlan(date=today, projects=[lane])
    for step_id in ("102", "103", "104"):  # the fixture's sprint 1
        hub.entry("demo", step_id).step.state = State.approved

    async def main() -> None:
        await hub.start_day(today)
        assert queue(hub) == ("201", ["202"], None)
        await hub.bulk_stop("demo", 2, now=True)
        assert hub.lane_state("demo")["state"] == "stopped"
        await hub.start_day(today)
        assert queue(hub) == ("201", ["202"], None) and len(hub.runner.resumed) == 1

    asyncio.run(main())


# For real: a stand-in for `claude` in `hubtest.slice`, no window


def test_nothing_of_the_run_is_left(
    hub: Hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also not a program that left Claude's session and does not listen to a stop."""
    monkeypatch.setattr(fence, "problem", PROBLEM)
    monkeypatch.setattr(fence, "RUN", {**fence.RUN, "TimeoutStopSec": "1"})
    if why := PROBLEM():
        pytest.skip(f"no user systemd that keeps a RAM limit: {why}")
    (tmp_path / "bin").mkdir()
    claude = tmp_path / "bin" / "claude"
    claude.write_text(
        "#!/bin/bash\nsetsid bash -c 'trap \"\" TERM HUP; while :; do sleep 0.2; done' &\n"
        "sleep 60 &\nwait\n"
    )
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", f"{claude.parent}:{os.environ['PATH']}")
    runner = hub.runner = ClaudeCodeRunner(["sh", "-c", '"$@"; :', "x"], "http://127.0.0.1:1")
    chat = str(uuid4())
    step = Step(step="201", title="x", state="todo")

    def pids() -> list[str]:
        found = [(s / "cgroup.procs").read_text().split() for s in room.scopes(chat)]
        return [p for one in found for p in one]

    async def main() -> None:
        await runner.start(step, chat, "opus", tmp_path, "go", project="demo")
        while len(before := pids()) < 4:  # claude, both its children, and what one of them runs
            await asyncio.sleep(0.05)
        assert await hub._halt(Run(started=datetime.now(), model="opus", session=chat))
        assert not runner.left(chat)
        assert [p for p in before if Path(f"/proc/{p}").exists()] == []

    try:
        asyncio.run(asyncio.wait_for(main(), 20))
    finally:
        runner.close(chat)
        subprocess.run(["systemctl", "--user", "stop", "hubtest.slice"], capture_output=True)
