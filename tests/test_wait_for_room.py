"""Bulk steps wait until there is room (1402): the queues of two projects, and a made-up PC."""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_bulk import add_step, checklist, stop
from test_sprint_branch import STEPS, git, make_hub, step_file
from test_sprint_branch import repo as repo  # its fixture: steps 201, 202 (sprint 2) and x1

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import DayPlan, Run
from hubd.room import Ram
from hubd.runners.fake import FakeRunner
from hubd.settings import Settings
from hubd.states import InvalidTransition
from hubd.vault import save_step

NOON = datetime(2026, 12, 15, 12)


class Pc:
    """`room.read` with made-up numbers: `free` GB available, `used` GB per session."""

    def __init__(self, free: float | None = 100) -> None:
        self.free = free
        self.used: dict[str, float] = {}
        self.peak: dict[str, float] = {}
        self.stopped: dict[str, float] = {}

    def __call__(self, sessions: list[str]) -> Ram:
        def of(known: dict[str, float]) -> dict[str, float]:
            return {s: known[s] for s in sessions if s in known}

        return Ram(self.free, of(self.used), of(self.peak), of(self.stopped))


def size(vault: Path, step_id: str, word: str) -> None:
    folder = "other-repo" if step_id.startswith("4") else "demo-repo"
    [spec] = (vault / folder / "sprint").glob(f"{step_id}-*.md")
    spec.write_text(spec.read_text() + f"\nSize: {word}\n")


@pytest.fixture
def state(vault: Path, repo: Path) -> Path:
    """`demo` has 201-203 (sprint 2) and `other`, with a repo of its own, 401 and 402 (sprint 4).
    All are big: the budget of 9 GB has room for one."""
    for step_id in ("101", "102", "103", "104", "105"):
        (vault / STEPS / f"{step_id}.md").unlink()
    add_step(vault, repo, "203")
    make_hub(vault, "sprint")
    other = vault / "other-repo"
    (other / "sprint" / "progress").mkdir(parents=True)
    steps = vault / "projects" / "other" / "steps"
    steps.mkdir(parents=True)
    (steps.parent / "project.md").write_text(
        "---\nname: other\nrepo: other-repo\nmodel: sonnet\nreview: sprint\nmerge: manual\n---\n"
    )
    git(other, "init", "-q", "-b", "main")
    git(other, "config", "user.name", "test")
    git(other, "config", "user.email", "test@hubd.invalid")
    git(other, "commit", "-q", "--allow-empty", "-m", "start")
    for step_id in ("401", "402"):
        (steps / f"{step_id}.md").write_text(step_file(step_id, f"step/{step_id}-s"))
        (other / "sprint" / f"{step_id}-s.md").write_text(f"# Step {step_id}\n\n## Tasks\n- Do\n")
    for step_id in ("201", "202", "203", "401", "402"):
        size(vault, step_id, "big")
    return vault / "state" / "bulk.json"


def new_hub(vault: Path, state: Path | None = None, pc: Pc | None = None) -> Hub:
    hub = Hub(
        vault, lambda ended: FakeRunner(ended, delay=60), Recorder(), state=state, ram=pc or Pc()
    )
    hub.now = lambda: NOON
    hub.choice = "away"  # the budget of 9 GB; the profiles: `test_profile.py`
    return hub


def doing(hub: Hub) -> list[str]:
    return sorted(e.step.step for e in hub.index.steps if e.step.state == "doing")


def waits(hub: Hub, project: str) -> str | None:
    """`<step>: <reason>`"""
    w = hub.bulk_status(project)["waiting"]
    return f"{w['step']}: {w['reason']}" if w else None


def check(hub: Hub) -> None:
    asyncio.run(hub.check_bulk())


def session(hub: Hub, project: str, step_id: str) -> str:
    return hub.entry(project, step_id).step.runs[-1].session


FULL = "waiting for RAM: needs 6 GB, the runs may take 3 GB more"


def test_two_projects_start_in_the_same_minute(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def both() -> list[dict]:
        return await asyncio.gather(hub.bulk("demo", 2), hub.bulk("other", 2))

    answers = asyncio.run(both())
    assert [a["queued"] for a in answers] == [["201", "202"], ["401", "402"]]  # none is refused
    assert doing(hub) == ["201"]
    status = hub.bulk_status("other")
    assert (status["queue"], status["running"], status["stopped"]) == (["401", "402"], None, None)
    noon = "2026-12-15T12:00:00"
    assert status["waiting"] == {
        "step": "401",
        "reason": FULL,
        "since": noon,
        "for": "ram",
        "ram_since": noon,
    }
    assert hub.notifier.sent == []  # it is no stop
    with pytest.raises(InvalidTransition, match="has a bulk run going"):
        asyncio.run(hub.bulk("other", 1))

    checklist(repo, "201")
    asyncio.run(hub.bulk_cancel("demo"))
    assert stop(hub, "201")  # `demo` is done
    check(hub)
    assert doing(hub) == ["401"]
    assert hub.bulk_status("other")["queue"] == ["402"] and waits(hub, "other") is None


def test_the_same_free_ram_is_not_taken_twice(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state, Pc(free=9))
    hub.limits = Settings(runs_ram_gb=100)
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.bulk("other", 1))  # 201 took nothing yet: the PC still says 9 GB
    assert doing(hub) == ["201"]
    assert waits(hub, "other") == "401: waiting for RAM: needs 6 GB, 1 GB free for it"


def test_a_step_that_starts_and_is_not_doing_yet_counts(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)

    async def slow_setup() -> None:
        go = asyncio.Event()

        async def look() -> None:
            await go.wait()

        hub.check_accounts = look
        first = asyncio.create_task(hub.start("demo", "201"))
        await asyncio.sleep(0)
        assert doing(hub) == []
        await hub.bulk("other", 1)
        assert waits(hub, "other") == f"401: {FULL}"
        go.set()
        await first

    asyncio.run(slow_setup())
    assert doing(hub) == ["201"] and hub.starting == set()


def test_at_once_when_a_run_ends(vault: Path, repo: Path, state: Path) -> None:
    """`bulk_loop` does not wait for its minute."""
    hub = new_hub(vault, state)

    async def main() -> None:
        await hub.bulk("demo", 1)
        await hub.bulk("other", 1)
        end = asyncio.Event()
        loop = asyncio.create_task(hub.bulk_loop(end))
        await asyncio.sleep(0.05)
        assert doing(hub) == ["201"]
        checklist(repo, "201")
        await hub.finish("demo", "201")
        for _ in range(100):
            if doing(hub) == ["401"]:
                break
            await asyncio.sleep(0.05)
        end.set()
        await asyncio.wait_for(loop, 5)  # nor does it hold hubd up when it stops

    asyncio.run(main())
    assert doing(hub) == ["401"]


def test_the_cap_counts_from_the_start(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 1))
    since = hub.bulk_status("demo")["waiting"]["since"]
    hub.now = lambda: NOON + timedelta(hours=9)
    pc.free = 2
    check(hub)
    assert hub.bulk_status("demo")["waiting"]["since"] == since  # the first try, not this one
    pc.free = 100
    check(hub)
    assert doing(hub) == ["201"]
    hub.now = lambda: NOON + timedelta(hours=12, minutes=59)
    check(hub)
    assert doing(hub) == ["201"] and hub.bulk_status("demo")["stopped"] is None


def test_a_restart_changes_nothing(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 2))
    before = hub.bulk_status("demo")
    assert before["waiting"]["step"] == "201"
    assert json.loads(state.read_text())["demo"]["waiting"] == before["waiting"]
    again = new_hub(vault, state, pc)
    again.now = lambda: NOON + timedelta(minutes=5)
    check(again)
    assert again.bulk_status("demo") == before
    pc.free = 100
    check(again)
    assert doing(again) == ["201"] and again.bulk_status("demo")["queue"] == ["202"]


def test_emptied_while_it_waits(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    with TestClient(create_app(hub)) as client:
        assert client.post("/projects/demo/bulk", json={"count": 2}).status_code == 200
        with hub.subscribe() as events:
            r = client.delete("/projects/demo/bulk").json()
            event = events.get_nowait()
        assert (r["queue"], r["waiting"], r["stopped"]) == ([], None, None)
        assert (event["type"], event["waiting"]) == ("bulk", None)
    pc.free = 100
    check(hub)
    assert doing(hub) == [] and "waiting" not in json.loads(state.read_text())["demo"]


def test_the_event_says_who_waits_and_only_when_it_is_news(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state, Pc(free=1))
    with hub.subscribe() as events:
        asyncio.run(hub.bulk("demo", 1))
        said = [e for e in (events.get_nowait() for _ in range(events.qsize()))]
        assert [e["waiting"]["step"] for e in said if e["type"] == "bulk"] == ["201"]
        check(hub)
        assert events.empty()


def test_a_step_that_can_never_fit_stops_its_queue(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    hub.limits = Settings(runs_ram_gb=4.5)
    why = "needs 6 GB, all runs together may take 4.5 GB (Settings)"
    with pytest.raises(InvalidTransition) as refused:
        asyncio.run(hub.bulk("demo", 2))
    assert refused.value.reason == why
    assert hub.bulk_status("demo")["stopped"] == {"step": "201", "reason": why}
    assert hub.notifier.sent == [("Bulk stopped: demo", f"Bulk stopped at 201: {why}")]
    assert doing(hub) == [] and hub.entry("demo", "201").step.state == "todo"


def test_ram_that_cannot_be_read_holds_nothing_up(
    vault: Path, repo: Path, state: Path, caplog: pytest.LogCaptureFixture
) -> None:
    hub = new_hub(vault, state, Pc(free=None))
    with caplog.at_level(logging.WARNING):
        asyncio.run(hub.bulk("demo", 1))
        asyncio.run(hub.bulk("other", 1))
    assert doing(hub) == ["201", "401"]
    assert [r.message for r in caplog.records] == [
        "free RAM cannot be read: steps start without waiting for room"
    ]


def test_a_step_started_by_hand_starts_at_once_and_counts(
    vault: Path, repo: Path, state: Path
) -> None:
    pc = Pc(free=0.5)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.start("other", "401"))  # over the budget, and no RAM: Anis says so
    assert doing(hub) == ["201", "401"]
    pc.free = 100
    for project, step_id in (("demo", "201"), ("other", "401")):
        asyncio.run(hub.finish(project, step_id))
    asyncio.run(hub.start("demo", "202"))
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other") == f"402: {FULL}"
    asyncio.run(hub.finish("demo", "202"))
    check(hub)
    assert doing(hub) == ["402"]


def test_a_run_counts_with_what_it_really_uses(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc()
    hub = new_hub(vault, state, pc)
    (vault / "other-repo" / "sprint" / "401-s.md").write_text("Size: medium\n")
    asyncio.run(hub.start("demo", "201"))
    pc.used[session(hub, "demo", "201")] = 6.5
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other") == (
        "401: waiting for RAM: needs 3 GB, the runs may take 2.5 GB more"
    )
    pc.used.clear()
    check(hub)
    assert doing(hub) == ["201", "401"]


def test_a_run_whose_terminal_is_gone_does_not_count(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.bulk("other", 1))
    hub.runner.running = lambda s: False
    check(hub)
    assert doing(hub) == ["201"]  # just started: maybe no process yet
    entry = hub.entry("demo", "201")
    entry.step.runs[-1].started -= timedelta(minutes=5)
    check(hub)
    assert doing(hub) == ["201", "401"]


def test_the_waiting_step_done_by_hand(vault: Path, repo: Path, state: Path) -> None:
    """Anis starts it himself instead of waiting: the queue goes on after it."""
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 2))
    asyncio.run(hub.start("demo", "201"))
    pc.free = 100
    check(hub)
    assert waits(hub, "demo") == "201: 201 was started by hand and is not done yet"
    asyncio.run(hub.finish("demo", "201"))
    check(hub)
    assert doing(hub) == ["202"] and hub.bulk_status("demo")["queue"] == []
    checklist(repo, "202")
    assert stop(hub, "202")
    assert hub.notifier.sent[-1] == ("Bulk done", "Bulk done: 2 steps of demo, review sprint 2")


def test_another_step_of_the_folder_started_by_hand(vault: Path, repo: Path, state: Path) -> None:
    """The real runner refuses a second run in a folder: that would stop the queue."""
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.start("demo", "203"))
    pc.free = 100
    check(hub)
    assert waits(hub, "demo") == "201: waiting for step 203: it runs in the same folder"
    asyncio.run(hub.finish("demo", "203"))
    check(hub)
    assert doing(hub) == ["201"]


LANE = ("project", "mode", "goal")


def start_day(hub: Hub, *lanes: tuple[str, str, str]) -> None:
    """Lanes `(project, mode, goal)`, in the default shifts of the 15th."""
    day = {"date": NOON.date(), "projects": [dict(zip(LANE, x, strict=True)) for x in lanes]}
    hub.now = lambda: NOON.replace(hour=11)
    asyncio.run(hub.save_day(DayPlan.model_validate(day)))
    asyncio.run(hub.start_day(NOON.date()))


def lane(hub: Hub, project: str) -> dict:
    return next(x for x in hub.day_status()["lanes"] if x["project"] == project)


def test_the_lanes_of_the_day_wait_too(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    start_day(hub, ("demo", "with-me", "202"), ("other", "alone", "402"))
    assert doing(hub) == []
    why = "waiting for RAM: needs 6 GB, 0 GB free for it"
    for project, step_id in (("demo", "201"), ("other", "401")):
        x = lane(hub, project)
        assert (x["state"], x["step"], x["reason"]) == ("idle", step_id, why)
    hub = new_hub(vault, state, pc)  # kept across a restart
    hub.now = lambda: NOON.replace(hour=11)
    assert lane(hub, "demo")["reason"] == why
    pc.free = 100
    check(hub)
    assert doing(hub) == ["401"]  # room for one: the queues look first
    assert lane(hub, "demo")["reason"] == FULL
    asyncio.run(hub.finish("other", "401"))  # its checklist is not done: that lane stops
    check(hub)
    assert doing(hub) == ["201"]
    assert lane(hub, "demo")["state"] == "running" and "reason" not in lane(hub, "demo")


def test_a_lane_outside_its_shift_waits_for_the_shift(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    start_day(hub, ("demo", "with-me", "202"), ("other", "alone", "402"))
    hub.now = lambda: NOON.replace(hour=5)
    pc.free = 100
    check(hub)
    assert doing(hub) == []  # there is room, but no shift
    for project in ("demo", "other"):
        assert lane(hub, project)["state"] == "outside shift"
        assert "reason" not in lane(hub, project)
    pc.free = 1
    check(hub)
    assert lane(hub, "other")["state"] == "outside shift"
    hub.now = lambda: NOON.replace(hour=11)
    check(hub)
    assert lane(hub, "other")["reason"] == lane(hub, "demo")["reason"]
    assert waits(hub, "other") == "401: waiting for RAM: needs 6 GB, 0 GB free for it"
    pc.free = 100
    check(hub)
    assert doing(hub) == ["401"]


def test_a_lane_step_that_can_never_fit_stops_the_lane(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    hub.limits = Settings(runs_ram_gb=4.5)
    start_day(hub, ("demo", "with-me", "202"), ("other", "alone", "402"))
    for project in ("demo", "other"):
        x = lane(hub, project)
        assert x["state"] == "stopped" and x["reason"].startswith("needs 6 GB, all runs together")


def test_the_with_me_step_started_by_hand_while_it_waits(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state, Pc(free=1))
    start_day(hub, ("demo", "with-me", "202"))
    asyncio.run(hub.start("demo", "201"))
    check(hub)
    assert (lane(hub, "demo")["state"], lane(hub, "demo")["step"]) == ("running", "201")
    assert "reason" not in lane(hub, "demo")


def test_a_paused_lane_waits_no_more(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    start_day(hub, ("other", "alone", "402"))
    asyncio.run(hub.pause_lane(NOON.date(), "other"))
    pc.free = 100
    check(hub)
    assert doing(hub) == [] and waits(hub, "other") is None
    asyncio.run(hub.start_day(NOON.date()))
    assert doing(hub) == ["401"]


def ran(hub: Hub, step_id: str):
    return hub.entry("demo", step_id).step.runs[-1]


def test_the_peak_is_kept_each_minute_and_a_stop_told_once(
    vault: Path, repo: Path, state: Path
) -> None:
    pc = Pc()
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 1))
    check(hub)
    assert ran(hub, "201").peak is None  # no fence: nothing, not 0

    run_of = session(hub, "demo", "201")
    pc.peak[run_of], pc.stopped[run_of] = 4.5, 4.5
    check(hub)
    check(hub)
    assert (ran(hub, "201").peak, ran(hub, "201").stopped) == (4.5, 4.5)
    said = "201 went over 4.5 GB, a program in it was stopped"
    assert hub.notifier.sent == [("RAM limit: demo", said)]  # once
    assert hub.entry("demo", "201").step.state == "doing"  # the run goes on

    # The scope is gone before the last read: the value of the minute before stays.
    pc.peak.clear()
    pc.stopped.clear()
    checklist(repo, "201")
    assert stop(hub, "201")
    assert (ran(hub, "201").peak, ran(hub, "201").stopped) == (4.5, 4.5)
    assert new_hub(vault, state).entry("demo", "201").step.runs[-1].peak == 4.5  # in the file


def test_the_end_of_a_run_reads_the_peak_once_more(vault: Path, repo: Path, state: Path) -> None:
    pc = Pc()
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("demo", 1))
    pc.peak[session(hub, "demo", "201")] = 1.25
    checklist(repo, "201")
    assert stop(hub, "201")
    assert ran(hub, "201").peak == 1.25


def test_a_size_is_learned_from_the_steps_of_its_kind(vault: Path, repo: Path, state: Path) -> None:
    for step_id, peaks in (("204", [1.7]), ("205", [2.0, 0.2]), ("206", [1.6]), ("207", [5.0])):
        add_step(vault, repo, step_id)
        size(vault, step_id, "big" if step_id != "207" else "medium")
        found = new_hub(vault, state).entry("demo", step_id)
        found.step.runs = [
            Run(started=NOON + timedelta(hours=i), model="sonnet", session=f"{step_id}-{i}", peak=p)
            for i, p in enumerate(peaks)
        ]
        save_step(found.path, found.step)
    hub = new_hub(vault, state)
    entry = hub.entry("demo", "201")
    assert hub._size(entry) == 2  # 205's highest, not its last; 207 is another kind
    assert hub._ram(entry)[0] == 9  # learned low: its limit stays that of its line
    assert hub._size(hub.entry("other", "401")) == 6  # another project
    asyncio.run(hub.start("demo", "201"))
    entry.step.runs[-1].peak = 5.5
    assert hub._size(entry) == 2  # it goes on: its peak says nothing yet


def test_a_run_that_settled_leaves_the_rest_of_its_size(
    vault: Path, repo: Path, state: Path
) -> None:
    pc = Pc()
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.start("demo", "201"))
    pc.used[session(hub, "demo", "201")] = 0.5
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other") == f"401: {FULL}"  # just started: all of its size
    hub.entry("demo", "201").step.runs[-1].started -= timedelta(minutes=11)
    check(hub)
    assert doing(hub) == ["201", "401"]
