"""The terminal of a step that is done closes by itself; one Anis still needs stays."""

import asyncio
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import pytest
from test_bulk import checklist, new_hub
from test_bulk import state as state  # fixtures: `review: sprint`, steps 201-203
from test_sprint_branch import repo as repo

from hubd import bulk, daemon, step_report
from hubd.daemon import Hub
from hubd.runners.claude import ClaudeCodeRunner


@pytest.fixture(autouse=True)
def soon(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daemon, "CLOSE_AFTER", 0.0)


async def end(hub: Hub, step_id: str) -> str:
    session = hub.entry("demo", step_id).step.runs[-1].session
    await hub.run_stopped(session, step_id)
    await asyncio.gather(*hub.closing)
    return session


def test_a_bulk_step_that_is_done_closes(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def main() -> None:
        await hub.bulk("demo", 2)
        while not (repo / "sprint" / "progress" / "201.md").exists():
            await asyncio.sleep(0)  # the fake run writes it unticked first
        checklist(repo, "201")
        assert hub.runner.closed == [await end(hub, "201")]
        assert hub.bulk_status("demo")["running"] == "202"

    asyncio.run(main())


def test_one_that_stopped_stays_open(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def main() -> None:
        await hub.bulk("demo", 1)
        bulk.decisions(repo, "201").write_text("STOPPED: danger\n")
        await end(hub, "201")
        assert hub.bulk_status("demo")["stopped"] and hub.runner.closed == []

    asyncio.run(main())


def test_finish_closes_only_an_idle_claude(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def main() -> None:
        for step_id, works in (("201", True), ("202", False)):
            await hub.start("demo", step_id)
            session = hub.entry("demo", step_id).step.runs[-1].session
            (hub.working.add if works else hub.working.discard)(session)
            await hub.finish("demo", step_id)
            await asyncio.gather(*hub.closing)
            assert hub.runner.closed == ([] if works else [session])

    asyncio.run(main())


def test_what_a_closed_claude_left_ends_too(vault: Path, repo: Path, state: Path) -> None:
    """Anis closed the terminal himself. After `/clear` Claude still runs: he goes on there."""
    hub = new_hub(vault, state)

    async def main() -> None:
        for step_id, runs in (("201", True), ("202", False)):
            await hub.start("demo", step_id)
            session = hub.entry("demo", step_id).step.runs[-1].session
            if not runs:
                hub.runner.ended.add(session)
            await hub.run_ended(session, step_id)
            await asyncio.gather(*hub.closing)
            assert hub.runner.closed == ([] if runs else [session])

    asyncio.run(main())


def test_a_step_that_is_done_closes_when_hubd_stops(
    vault: Path, repo: Path, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "CLOSE_AFTER", 60.0)
    hub = new_hub(vault, state)

    async def main() -> None:
        await hub.start("demo", "201")
        session = hub.entry("demo", "201").step.runs[-1].session
        hub.working.discard(session)
        await hub.finish("demo", "201")
        await asyncio.sleep(0)
        await hub.close()
        assert hub.runner.closed == [session]

    asyncio.run(main())


def test_only_the_claude_of_that_session_ends() -> None:
    mine, other = str(uuid4()), str(uuid4())

    def start(name: str, session: str) -> subprocess.Popen:
        # argv[0] and the session are what `close` reads; bash keeps them while it sleeps
        argv = [name, "-c", "read -t 20 <> <(:)", "x", "--session-id", session]
        return subprocess.Popen(argv, executable="/usr/bin/bash")

    runs = [start("claude", mine), start("claude", other), start("foot", mine)]
    try:
        time.sleep(0.2)
        ClaudeCodeRunner([], "").close(mine)
        assert runs[0].wait(5) == -15
        assert [r.poll() for r in runs[1:]] == [None, None]
    finally:
        for r in runs:
            r.kill()


def test_the_media_of_a_report(tmp_path: Path) -> None:
    where = tmp_path / "report"
    where.mkdir()
    (tmp_path / "out.png").write_text("")
    for name in ("1.png", "demo.MP4", "report.md"):
        (where / name).write_text("")
    (where / "dir.png").mkdir()
    (where / "out.png").symlink_to(tmp_path / "out.png")
    (where / "in.png").symlink_to(where / "1.png")
    assert sorted(step_report.media_names(where)) == ["1.png", "demo.MP4", "in.png"]
    assert step_report.media_names(tmp_path / "none") == []
