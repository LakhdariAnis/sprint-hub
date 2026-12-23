import asyncio
from datetime import date, datetime
from pathlib import Path

import pytest
from conftest import Recorder, needs
from fastapi.testclient import TestClient
from test_bulk import add_step, checklist, run, stop
from test_sprint_branch import STEPS, make_hub, step_file
from test_sprint_branch import repo as repo  # its fixture: steps 201, 202 (sprint 2) and x1

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import DayPlan
from hubd.runners.fake import FakeRunner
from hubd.vault import parse_questions

DAY = date(2026, 12, 15)
SIDE = Path("projects") / "side"


@pytest.fixture
def state(vault: Path, repo: Path) -> Path:
    """`demo` (review: sprint) has 201-203 open in sprint 2, its sprint 1 gone; `side` (review:
    step, same repo) has 401 and 402 open in sprint 4."""
    for step_id in ("101", "102", "103", "104", "105"):
        (vault / STEPS / f"{step_id}.md").unlink()
    add_step(vault, repo, "203")
    make_hub(vault, "sprint")
    (vault / SIDE / "steps").mkdir(parents=True)
    (vault / SIDE / "project.md").write_text(
        "---\nname: side\nrepo: demo-repo\nmodel: sonnet\nmerge: manual\n---\n"
    )
    for step_id in ("401", "402"):
        (vault / SIDE / "steps" / f"{step_id}.md").write_text(
            step_file(step_id, f"step/{step_id}-s")
        )
        (repo / "sprint" / f"{step_id}-s.md").write_text(f"# Step {step_id}\n\n## Tasks\n- Do it\n")
    return vault / "state" / "bulk.json"


def new_hub(vault: Path, state: Path | None = None, hour: int = 11) -> Hub:
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=60), Recorder(), state=state)
    hub.now = lambda: datetime(2026, 12, 15, hour)
    return hub


def plan(hub: Hub, goal: str = "203", **extra: object) -> None:
    lanes = [
        {"project": "demo", "mode": "alone", "goal": goal},
        {"project": "side", "mode": "with-me", "goal": "402"},
    ]
    day = DayPlan.model_validate({"date": DAY, "projects": lanes} | extra)
    asyncio.run(hub.save_day(day))


def lanes(hub: Hub) -> dict[str, dict]:
    return {lane.pop("project"): lane for lane in hub.day_status()["lanes"]}


def test_start_fills_alone_to_the_goal_and_starts_with_me(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    plan(hub, goal="202")
    with hub.subscribe() as events:
        answer = asyncio.run(hub.start_day(DAY))
        assert {"type": "day", "date": "2026-12-15"} in [
            events.get_nowait() for _ in range(events.qsize())
        ]
    assert answer["started"] == ["demo", "side"]
    assert hub.bulk_status("demo") | {"stopped": None} == {
        "queue": ["202"],
        "running": "201",
        "sprint": 2,
        "stopped": None,
        "waiting": None,
        "parallel": {},
    }
    assert hub.entry("side", "401").step.state == "doing"
    assert hub.entry("side", "402").step.state == "todo"
    assert hub.entry("demo", "203").step.state == "todo"  # after the goal
    [(demo, _), (side, _)] = hub.runner.started
    assert demo in hub.runner.bulk and side not in hub.runner.bulk  # with me: a normal run
    assert lanes(hub) == {
        "demo": {"lane": "A", "mode": "alone", "goal": "202", "state": "running"}
        | {"step": "201", "queue": ["202"]},
        "side": {"lane": "B", "mode": "with-me", "goal": "402", "state": "running", "step": "401"},
    }
    assert hub.notifier.sent == [("Day started", "Day started: 2 lanes")]
    again = new_hub(vault, state)  # kept across a restart
    assert lanes(again)["side"]["state"] == "running"


def test_a_second_start_changes_nothing(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    before = (hub.bulk_status("demo"), len(hub.runner.started), len(hub.notifier.sent))
    answer = asyncio.run(hub.start_day(DAY))
    assert answer["started"] == []
    assert (hub.bulk_status("demo"), len(hub.runner.started), len(hub.notifier.sent)) == before
    checklist(repo, "201")  # the lane goes on by itself; start again still adds nothing
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    asyncio.run(hub.start_day(DAY))
    assert hub.bulk_status("demo")["queue"] == ["203"]


def test_bulk_no_stops_an_alone_lane_as_needs_you(vault: Path, repo: Path, state: Path) -> None:
    spec = repo / "sprint" / "202-b.md"
    spec.write_text(spec.read_text() + "\nBulk: no — Anis places the code\n")
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert hub.bulk_status("demo")["queue"] == []
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    assert hub.entry("demo", "202").step.state == "todo"
    assert lanes(hub)["demo"]["state"] == "needs you"
    assert lanes(hub)["demo"]["reason"] == "Anis places the code"
    assert lanes(hub)["demo"]["step"] == "202"
    assert not any(title == "Bulk done" for title, _ in hub.notifier.sent)


def test_start_refused_on_another_date_or_a_day_off(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, shifts={})
    with TestClient(create_app(hub)) as client:
        r = client.post("/days/2026-12-16/start")
        assert (r.status_code, r.json()["detail"]) == (
            409,
            "2026-12-16 is not today: only today's plan starts",
        )
        r = client.post(f"/days/{DAY}/start")
        assert (r.status_code, r.json()["detail"]) == (409, "2026-12-15 is a day off")
    assert hub.runner.started == []


def at(hub: Hub, day: int, hour: int, minute: int = 0) -> None:
    hub.now = lambda: datetime(2026, 12, day, hour, minute)


def test_outside_the_shifts_nothing_starts_until_one_opens(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state, hour=8)
    plan(hub, shifts={"day": "10-19"})
    answer = asyncio.run(hub.start_day(DAY))
    assert (answer["next_shift"], answer["wait"]) == (
        "2026-12-15T10:00",
        "the next shift opens at 10:00",
    )
    assert hub.runner.started == []
    assert hub.notifier.sent == [
        ("Day started", "Day started: 2 lanes; the next shift opens at 10:00")
    ]
    assert {p: lane["state"] for p, lane in lanes(hub).items()} == {
        "demo": "outside shift",
        "side": "outside shift",
    }
    asyncio.run(hub.check_bulk())  # still 08:00
    assert hub.runner.started == []
    at(hub, 15, 10)
    asyncio.run(hub.check_bulk())
    assert hub.bulk_status("demo")["running"] == "201"
    assert hub.entry("side", "401").step.state == "doing"
    at(hub, 15, 19)  # a run already going is never stopped; the next one waits
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    assert hub.bulk_status("demo") | {"stopped": None} == {
        "queue": ["202", "203"],
        "running": None,
        "sprint": 2,
        "stopped": None,
        "waiting": None,
        "parallel": {},
    }
    asyncio.run(hub.check_bulk())
    assert hub.entry("demo", "202").step.state == "todo"


def test_a_night_shift_runs_past_midnight(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state, hour=20)
    plan(hub, shifts={"night": "22-01"})
    assert asyncio.run(hub.start_day(DAY))["wait"] == "the next shift opens at 22:00"
    at(hub, 15, 22)
    asyncio.run(hub.check_bulk())
    assert hub.bulk_status("demo")["running"] == "201"
    at(hub, 16, 0, 30)  # the next date, still the night shift of the 15th
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    assert hub.bulk_status("demo")["running"] == "202"
    at(hub, 16, 1)
    checklist(repo, "202")
    asyncio.run(hub.run_stopped(run(hub, "202"), "202"))
    asyncio.run(hub.check_bulk())
    assert hub.bulk_status("demo")["queue"] == ["203"]
    assert hub.bulk_status("demo")["running"] is None


def test_all_shifts_past_says_none_is_left(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state, hour=20)
    plan(hub, shifts={"day": "8-10"})
    with TestClient(create_app(hub)) as client:
        body = client.post(f"/days/{DAY}/start").json()
    assert (body["next_shift"], body["wait"]) == (None, "no shift left today")
    assert hub.runner.started == []


def test_stop_empties_every_queue_and_ends_the_day(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state, hour=8)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    at(hub, 15, 10)
    asyncio.run(hub.check_bulk())
    with TestClient(create_app(hub)) as client:
        assert client.post("/days/2026-12-16/stop").status_code == 409
        body = client.post(f"/days/{DAY}/stop").json()
    assert {x["project"]: x["state"] for x in body["lanes"]} == {
        "demo": "stopped",
        "side": "stopped",
    }
    assert hub.bulk_status("demo")["queue"] == [] and hub.bulk_status("demo")["running"] == "201"
    assert hub.entry("side", "401").step.state == "doing"  # running steps go on
    assert hub.notifier.sent[-1] == ("Day done", "Day done: 2 stopped")
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    asyncio.run(hub.check_bulk())
    assert hub.entry("demo", "202").step.state == "todo"
    assert [t for t, _ in hub.notifier.sent].count("Day done") == 1
    asyncio.run(hub.start_day(DAY))  # a stopped lane starts again
    assert hub.bulk_status("demo")["running"] == "202"


def test_pause_stops_one_lane_and_start_goes_on(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    with TestClient(create_app(hub)) as client:
        assert client.post(f"/days/{DAY}/lanes/nope/pause").status_code == 409
        body = client.post(f"/days/{DAY}/lanes/demo/pause").json()
    got = {x["project"]: x for x in body["lanes"]}
    assert got["demo"]["state"] == "stopped" and got["demo"]["reason"] == "paused"
    assert got["side"]["state"] != "stopped"
    assert hub.bulk_status("demo")["queue"] == [] and hub.bulk_status("demo")["running"] == "201"
    asyncio.run(hub.start_day(DAY))  # resume: only the paused lane is refilled
    assert lanes(hub)["demo"]["state"] != "stopped"
    [last] = hub.last_bulks("demo")  # one run, for the phone
    assert (last["state"], last["steps"], last["step"]) == ("running", ["201", "202", "203"], "201")
    asyncio.run(hub.check_bulk())  # the run going on keeps its start, for the cap


def test_day_done_once_every_lane_is_at_its_goal(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, goal="201")
    asyncio.run(hub.start_day(DAY))
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    assert lanes(hub)["demo"]["state"] == "at goal"
    assert hub.notifier.sent[-1][0] != "Day done"  # side still runs
    for step_id in ("401", "402"):
        asyncio.run(hub.finish("side", step_id))
        assert lanes(hub)["side"]["state"] == "waits"
        asyncio.run(hub.checked("side", step_id))
    assert lanes(hub)["side"]["state"] == "at goal"
    assert hub.notifier.sent[-1] == ("Day done", "Day done: 2 at goal")


def test_a_by_me_step_in_a_with_me_lane_waits_for_anis(
    vault: Path, repo: Path, state: Path
) -> None:
    path = vault / SIDE / "steps" / "401.md"
    path.write_text(path.read_text().replace("by: claude", "by: me"))
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert hub.entry("side", "401").step.state == "todo"
    assert lanes(hub)["side"] | {"lane": None} == {
        "lane": None,
        "mode": "with-me",
        "goal": "402",
        "state": "needs you",
        "step": "401",
        "reason": "by: me, Anis ticks it",
    }


def test_checked_starts_the_next_with_me_step(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    assert lanes(hub)["side"] | {"lane": None} == {
        "lane": None,
        "mode": "with-me",
        "goal": "402",
        "state": "waits",
        "step": "401",
    }
    assert hub.entry("side", "402").step.state == "todo"  # nothing starts before checked
    with TestClient(create_app(hub)) as client, hub.subscribe() as events:
        r = client.post("/steps/side/401/checked")
        kinds = [events.get_nowait()["type"] for _ in range(events.qsize())]
    assert r.status_code == 200 and r.json()["checked"] == "2026-12-15T11:00:00"
    assert "step" in kinds and "day" in kinds
    assert hub.entry("side", "401").step.state == "done"  # checked is not approve
    assert hub.entry("side", "402").step.state == "doing"
    assert lanes(hub)["side"]["state"] == "running"
    assert lanes(hub)["side"]["step"] == "402"


def test_checked_refused_unless_done(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    with TestClient(create_app(hub)) as client:
        r = client.post("/steps/side/402/checked")
    assert (r.status_code, r.json()["detail"]) == (
        409,
        "step 402 is todo: only a done step is checked",
    )
    assert hub.entry("side", "402").step.checked is None


def test_checked_outside_the_shift_waits_for_it(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, shifts={"day": "10-19"})
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    at(hub, 15, 20)
    asyncio.run(hub.checked("side", "401"))
    assert hub.entry("side", "402").step.state == "todo"
    assert lanes(hub)["side"]["step"] == "402"
    at(hub, 16, 10)  # the plan of the 15th has no shift on the 16th
    asyncio.run(hub.check_bulk())
    assert hub.entry("side", "402").step.state == "todo"


def test_changes_then_done_waits_for_checked_again(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    asyncio.run(hub.request_changes("side", "401", "name the test better"))
    assert lanes(hub)["side"]["state"] == "idle"
    asyncio.run(hub.start("side", "401"))  # the rerun, as before
    assert lanes(hub)["side"]["state"] == "running"
    asyncio.run(hub.finish("side", "401"))
    assert lanes(hub)["side"]["state"] == "waits"
    asyncio.run(hub.checked("side", "401"))
    assert hub.entry("side", "402").step.state == "doing"


def test_done_outside_hubd_waits_for_checked(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state, hour=8)
    plan(hub, shifts={"day": "10-19"})
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.mark_done("side", "401"))  # `D` while the lane waits for its shift
    at(hub, 15, 10)
    asyncio.run(hub.check_bulk())
    assert lanes(hub)["side"]["state"] == "waits"
    asyncio.run(hub.checked("side", "401"))
    assert hub.entry("side", "402").step.state == "doing"


def test_today_lists_each_lane_state(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, goal="201")

    def states() -> dict[str, tuple]:
        with TestClient(create_app(hub)) as client:
            body = client.get(f"/days/{DAY}").json()
        return {x["project"]: (x["lane"], x["state"]) for x in body["projects"]}

    assert states() == {"demo": ("A", "idle"), "side": ("B", "idle")}  # not started
    asyncio.run(hub.start_day(DAY))
    assert states() == {"demo": ("A", "running"), "side": ("B", "running")}
    session = hub.entry("side", "401").step.runs[-1].session
    with hub.subscribe() as events:
        hub.run_waiting(session, "401", "permission", notify=False)
        assert events.get_nowait() == {"type": "day", "date": "2026-12-15"}
    assert states()["side"] == ("B", "asks")
    hub.run_waiting(session, "401", "turn", notify=False)  # Claude went on
    assert states()["side"] == ("B", "running")
    questions = repo / "sprint" / "questions"
    questions.mkdir(parents=True, exist_ok=True)
    (questions / "201.md").write_text("# Step 201\n- [ ] Which name?\n")
    hub.entry("demo", "201").questions = parse_questions((questions / "201.md").read_text())
    assert states()["demo"] == ("A", "asks")
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    asyncio.run(hub.finish("side", "401"))
    assert states() == {"demo": ("A", "at goal"), "side": ("B", "waits")}
    asyncio.run(hub.checked("side", "401"))
    at(hub, 15, 20)  # 402 runs on after the shift ends
    assert states()["side"] == ("B", "running")
    asyncio.run(hub.stop_day(DAY))
    with TestClient(create_app(hub)) as client:
        side = client.get(f"/days/{DAY}").json()["projects"][1]
    assert (side["state"], side["reason"]) == ("stopped", "the day was stopped")


def test_unchecked_refused_once_the_next_step_started(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    with TestClient(create_app(hub)) as client:
        assert client.delete("/steps/side/401/checked").status_code == 409  # not checked yet
        client.post("/steps/side/401/checked")
        r = client.delete("/steps/side/401/checked")
    assert (r.status_code, r.json()["detail"]) == (
        409,
        "step 401: 402 has started, too late to undo",
    )
    assert hub.entry("side", "401").step.checked


def test_unchecked_before_the_next_step_starts(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, shifts={"day": "10-19"})
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    at(hub, 15, 20)  # outside the shift: 402 waits, nothing has started
    asyncio.run(hub.checked("side", "401"))
    with TestClient(create_app(hub)) as client:
        r = client.delete("/steps/side/401/checked")
    assert r.status_code == 200 and r.json()["checked"] is None
    assert "checked:" not in hub.entry("side", "401").path.read_text()
    assert lanes(hub)["side"] | {"lane": None} == {
        "lane": None,
        "mode": "with-me",
        "goal": "402",
        "state": "waits",
        "step": "401",
    }


def test_an_alone_lane_is_cut_short_like_a_bulk_run(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    needs(vault, "203", "999")
    hub = new_hub(vault)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert hub.bulk_status("demo")["queue"] == ["202"]
    demo = hub.now_view()["lanes"][0]
    assert [n["how"] for n in demo["next"]] == ["auto", "needs 999"]
    for step_id in ("201", "202"):
        checklist(repo, step_id)
        stop(hub, step_id)
    assert lanes(hub)["demo"] == {
        "lane": "A",
        "mode": "alone",
        "goal": "203",
        "state": "needs you",
        "step": "203",
        "reason": "needs 999, which does not exist",
    }


def test_a_paused_alone_lane_counts_its_running_step(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = new_hub(vault)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.pause_lane(DAY, "demo"))
    asyncio.run(hub.start_day(DAY))
    assert hub.bulk_status("demo")["running"] == "201"
    assert hub.bulk_status("demo")["queue"] == ["202", "203"]


def test_a_with_me_lane_waits_for_a_need(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "402", "401", project="side")  # review: step, so 401 must be approved
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.finish("side", "401"))
    asyncio.run(hub.checked("side", "401"))
    side = lanes(hub)["side"]
    assert (side["state"], side["step"]) == ("idle", "402")
    assert side["reason"] == "needs 401 (done, not approved)"
    assert hub.now_view()["lanes"][1]["reason"] == side["reason"]
    asyncio.run(hub.check_bulk())
    assert lanes(hub)["side"] == side and hub.entry("side", "402").step.state == "todo"

    path = vault / SIDE / "steps" / "401.md"
    path.write_text(path.read_text().replace("state: done", "state: approved"))
    asyncio.run(hub.reload(path))
    asyncio.run(hub.check_bulk())
    assert hub.entry("side", "402").step.state == "doing"
    assert lanes(hub)["side"]["state"] == "running"


def test_a_with_me_lane_that_waits_for_a_need_can_be_paused(
    vault: Path, repo: Path, state: Path
) -> None:
    needs(vault, "401", "999", project="side")
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert lanes(hub)["side"]["reason"] == "needs 999, which does not exist"
    asyncio.run(hub.pause_lane(DAY, "side"))
    assert lanes(hub)["side"]["reason"] == "paused"
