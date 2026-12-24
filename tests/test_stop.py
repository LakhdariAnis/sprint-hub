"""Anis stops a step or a bulk run, and lets it go on (1504)."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_bulk import checklist, new_hub
from test_bulk import state as state  # fixtures: `review: sprint`, steps 201-203 of sprint 2
from test_sprint_branch import repo as repo

from hubd import daemon
from hubd.api import create_app
from hubd.daemon import BY_YOU, Hub
from hubd.model import State
from hubd.states import InvalidTransition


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
