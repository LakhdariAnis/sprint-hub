"""Step dependencies (1112): what blocks a step, and what `start`, a bulk run and a lane do then."""

import asyncio
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import needs
from fastapi.testclient import TestClient
from test_bulk import checklist, commit, stop
from test_bulk import new_hub as bulk_hub
from test_bulk import state as state  # `review: sprint`, 201-203 of sprint 2 todo
from test_sprint_branch import STEPS, git
from test_sprint_branch import repo as repo

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import DayPlan
from hubd.states import InvalidTransition


def field(vault: Path, step_id: str, old: str, new: str) -> None:
    path = vault / STEPS / f"{step_id}.md"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))


def blocked(hub: Hub, step_id: str) -> tuple[list[str], str | None]:
    step = hub.step_json(hub.entry("demo", step_id))
    return step["blocked_by"], step["blocked_why"]


def test_no_needs_is_not_blocked(vault: Path, repo: Path, state: Path) -> None:
    assert blocked(bulk_hub(vault), "201") == ([], None)


def test_met_by_merge_not_by_checked(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    assert blocked(hub, "202") == (["201"], "needs 201 (todo)")
    asyncio.run(hub.start("demo", "201"))
    assert blocked(hub, "202") == (["201"], "needs 201 (doing)")
    commit(repo, hub, "201")
    asyncio.run(hub.finish("demo", "201"))
    assert blocked(hub, "202") == ([], None)


def test_checked_but_not_merged_still_blocks(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    commit(repo, hub, "201", "same.txt", "one\n")
    git(repo, "switch", "-q", "sprint/2")
    (repo / "same.txt").write_text("two\n")
    git(repo, "add", "same.txt")
    git(repo, "commit", "-q", "-m", "in the way")
    git(repo, "switch", "-q", "main")
    asyncio.run(hub.finish("demo", "201"))  # done, its merge is a conflict
    asyncio.run(hub.checked("demo", "201"))
    why = "needs 201 (done, not merged into sprint/2)"
    assert blocked(hub, "202") == (["201"], why)

    git(repo, "switch", "-q", "sprint/2")  # merged by hand: it is in
    git(repo, "merge", "-q", "-X", "ours", "--no-edit", "step/201-a")
    git(repo, "switch", "-q", "main")
    assert blocked(hub, "202") == ([], None)


def test_nothing_to_merge_counts(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.finish("demo", "201"))
    assert hub.entry("demo", "201").step.sprint_note == "nothing to merge"
    assert blocked(hub, "202") == ([], None)


def test_a_done_step_of_anis_has_nothing_to_merge(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    field(vault, "201", "by: claude", "by: me")
    field(vault, "201", "branch: step/201-a\n", "")
    field(vault, "201", "state: todo", "state: done")
    assert blocked(bulk_hub(vault), "202") == ([], None)


def next_sprint(vault: Path, repo: Path) -> Hub:
    """201 of sprint 2 is done and merged, not approved; 202, now of sprint 3, needs it."""
    needs(vault, "202", "201")
    field(vault, "202", "branch:", "sprint: 3\nbranch:")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    assert blocked(hub, "202") == (["201"], "needs 201 (doing)")
    commit(repo, hub, "201")
    asyncio.run(hub.finish("demo", "201"))
    return hub


def test_the_next_sprint_starts_on_a_done_one(vault: Path, repo: Path, state: Path) -> None:
    hub = next_sprint(vault, repo)
    assert blocked(hub, "202") == ([], None)
    assert asyncio.run(hub.bulk("demo", 1, 3))["queued"] == ["202"]
    assert git(repo, "show", "step/202-b:201.txt") == "201"  # it has the work it needs
    assert hub.entry("demo", "201").step.state == "done"  # Anis still approves it


def test_a_sprint_without_the_work_still_waits(vault: Path, repo: Path, state: Path) -> None:
    why = (["201"], "needs 201 (done, not approved)")
    hub = next_sprint(vault, repo)
    git(repo, "branch", "sprint/3", "main")  # made before 201 was done
    assert blocked(hub, "202") == why
    git(repo, "branch", "-D", "sprint/3")
    field(vault, "202", "sprint: 3", "sprint: 4")
    project = vault / "projects" / "demo" / "project.md"
    project.write_text(project.read_text().replace("merge:", "parallel: [4]\nmerge:"))
    hub = bulk_hub(vault)
    assert blocked(hub, "202") == why  # a parallel sprint starts from main
    field(vault, "201", "state: done", "state: approved")
    assert blocked(bulk_hub(vault), "202") == ([], None)


def test_another_sprint_with_no_code_counts(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    field(vault, "202", "branch:", "sprint: 3\nbranch:")
    field(vault, "201", "state: todo", "state: done\nsprint_note: nothing to merge")
    assert blocked(bulk_hub(vault), "202") == ([], None)


def test_review_step_needs_approve(vault: Path, repo: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    git(repo, "branch", "step/201-a")
    asyncio.run(hub.finish("demo", "201"))
    asyncio.run(hub.checked("demo", "201"))
    assert blocked(hub, "202") == (["201"], "needs 201 (done, not approved)")
    asyncio.run(hub.approve("demo", "201"))
    assert blocked(hub, "202") == ([], None)


def test_missing_id_and_circles_say_so(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "201", "203, 999")
    needs(vault, "202", "201")
    needs(vault, "203", "202")
    needs(vault, "x1", "x1")
    hub = bulk_hub(vault)
    assert blocked(hub, "201") == (
        ["203", "999"],
        "201, 203, 202 need each other; needs 999, which does not exist",
    )
    assert blocked(hub, "202") == (["201"], "202, 201, 203 need each other")
    assert blocked(hub, "x1") == (["x1"], "needs itself")


def test_a_step_behind_a_circle_is_not_in_it(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "201", "202")
    needs(vault, "202", "201")
    needs(vault, "203", "202")
    assert blocked(bulk_hub(vault), "203") == (["202"], "needs 202 (todo)")


def test_a_need_that_moves_sends_the_steps_behind_it(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    with hub.subscribe() as events:
        asyncio.run(hub.finish("demo", "201"))
        got = [events.get_nowait() for _ in range(events.qsize())]
    sent = [(e["step"], e["blocked_by"]) for e in got if e["type"] == "step"]
    assert sent == [("201", []), ("202", [])]


def test_api_shows_blocked_by(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    with TestClient(create_app(bulk_hub(vault))) as client:
        got = {s["step"]: s["blocked_by"] for s in client.get("/projects/demo/steps").json()}
        assert client.get("/steps/demo/202").json()["blocked_why"] == "needs 201 (todo)"
    assert got["201"] == [] and got["202"] == ["201"]
    assert "blocked" not in (vault / STEPS / "202.md").read_text()  # computed, never stored


@pytest.mark.parametrize(
    ("ids", "why"),
    [
        ("201", "needs 201 (todo)"),
        ("999", "needs 999, which does not exist"),
        ("202", "needs itself"),
    ],
)
def test_start_refuses_a_blocked_step(
    vault: Path, repo: Path, state: Path, ids: str, why: str
) -> None:
    needs(vault, "202", ids)
    hub = bulk_hub(vault)
    before = (vault / STEPS / "202.md").read_text()
    with pytest.raises(InvalidTransition, match=re.escape(f"step 202: {why}")):
        asyncio.run(hub.start("demo", "202"))
    assert (vault / STEPS / "202.md").read_text() == before and hub.runner.started == []


def test_start_works_once_the_need_is_in(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.finish("demo", "201"))
    asyncio.run(hub.start("demo", "202"))
    assert hub.entry("demo", "202").step.state == "doing"


def test_a_bulk_queue_takes_a_step_after_its_need(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    needs(vault, "203", "201, 202")
    hub = bulk_hub(vault)
    answer = asyncio.run(hub.bulk("demo", 3))
    assert answer == {"queued": ["201", "202", "203"], "ended_by": None, "sprint": 2}
    for step_id in ("201", "202", "203"):
        assert hub.bulk_status("demo")["running"] == step_id
        checklist(repo, step_id)
        stop(hub, step_id)
    assert hub.bulk_status("demo")["stopped"] is None
    assert hub.entry("demo", "203").step.state == "done"


@pytest.mark.parametrize(
    ("ids", "why"),
    [
        ("203", "needs 203 (todo)"),  # in the sprint, but after it in the queue
        ("999", "needs 999, which does not exist"),
        ("201, 103", "needs 103 (done, not approved)"),
    ],
)
def test_a_bulk_queue_is_cut_short_at_a_blocked_step(
    vault: Path, repo: Path, state: Path, ids: str, why: str
) -> None:
    needs(vault, "202", ids)
    hub = bulk_hub(vault)
    answer = asyncio.run(hub.bulk("demo", 3))
    assert answer["queued"] == ["201"]
    assert answer["ended_by"] == {"step": "202", "reason": why}


def cut_off(hub: Hub, step_id: str) -> None:
    session = hub.entry("demo", step_id).step.runs[-1].session
    hub.runner.errors[session] = "unknown"
    asyncio.run(hub.run_ended(session, step_id))


def test_a_step_cut_off_is_retried_before_the_ones_that_need_it(
    vault: Path, repo: Path, state: Path
) -> None:
    needs(vault, "203", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    cut_off(hub, "201")
    assert hub.bulk_status("demo")["queue"] == ["202", "201", "203"]


def test_a_need_skipped_stops_the_bulk_run_there(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.bulk("demo", 2))
    for _ in range(2):
        cut_off(hub, "201")
        asyncio.run(hub.check_bulk(datetime.now() + timedelta(minutes=6)))
    assert hub.bulk_status("demo")["stopped"] == {
        "step": "202",
        "reason": "step 202: needs 201 (doing)",
    }


def close_sprint_1(vault: Path) -> None:
    """Sprint 2 is then the day's work."""
    for step_id in ("102", "103", "104"):
        path = vault / STEPS / f"{step_id}.md"
        path.write_text(re.sub("state: \\w+", "state: approved", path.read_text(), count=1))


def test_candidates_say_where_a_run_stops(vault: Path, repo: Path, state: Path) -> None:
    close_sprint_1(vault)
    needs(vault, "202", "201")  # queued first, so merged by then
    needs(vault, "203", "999")
    found = bulk_hub(vault).day_candidates(date(2026, 12, 16))
    [demo] = [c for c in found if c["project"] == "demo"]
    blocked = {s["step"]: s["blocked"] for s in demo["steps"]}
    assert blocked == {"201": None, "202": None, "203": "needs 999, which does not exist"}


def test_now_says_what_the_step_of_a_lane_needs(vault: Path, repo: Path, state: Path) -> None:
    close_sprint_1(vault)
    needs(vault, "201", "999")
    hub = bulk_hub(vault)
    today = hub.now().date()
    lane = {"project": "demo", "mode": "with-me", "goal": "202"}
    asyncio.run(hub.save_day(DayPlan(date=today, shifts={"day": "10-19"}, projects=[lane])))
    [demo] = hub.now_view()["lanes"]
    current = demo["current"]
    assert (current["step"], current["needs"]) == ("201", "needs 999, which does not exist")
