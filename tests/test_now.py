import asyncio
import shutil
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_bulk import checklist, run
from test_day_start import DAY, at, new_hub, plan
from test_day_start import repo as repo  # its fixtures: demo 201-203 alone, side 401-402 with me
from test_day_start import state as state

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.internship import FIXTURE
from hubd.model import DayPlan


def now(hub: Hub) -> dict:
    with TestClient(create_app(hub)) as client:
        return client.get("/now").json()


def lane(hub: Hub, letter: str) -> dict:
    return next(x for x in now(hub)["lanes"] if x["lane"] == letter)


def nexts(lane: dict) -> list[tuple[str, str]]:
    return [(x["step"], x["how"]) for x in lane["next"]]


def test_no_plan_today_no_lane_no_start(vault: Path, repo: Path, state: Path) -> None:
    body = now(new_hub(vault, state))
    assert body["lanes"] == [] and body["start"] is False
    assert body["steps"] == {"done": 0, "planned": 0, "items": []}
    assert body["day"] == {
        "date": "2026-12-15",
        "started": False,
        "shift": "day",
        "ends": "19:00",
        "left": 480,
        "next_shift": "22:00",
        "shifts": [["10:00", "19:00"], ["22:00", "01:00"]],
    }


def test_a_day_not_started_lists_its_lanes_to_start(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    body = now(hub)
    assert body["start"] is True and body["day"]["started"] is False
    a, b = body["lanes"]
    assert (a["lane"], a["project"], a["mode"], a["state"], a["goal"]) == (
        "A",
        "demo",
        "alone",
        "idle",
        "203",
    )
    assert a["current"]["step"] == "201" and nexts(a) == [("202", "auto"), ("203", "auto")]
    assert (b["lane"], b["mode"], b["current"]["step"]) == ("B", "with-me", "401")
    assert nexts(b) == [("402", "after 401")]
    assert body["steps"]["planned"] == 5 and body["steps"]["done"] == 0
    assert [(s["lane"], s["step"]) for s in body["steps"]["items"]] == [
        ("A", "201"),
        ("A", "202"),
        ("A", "203"),
        ("B", "401"),
        ("B", "402"),
    ]


class Clock(datetime):
    """The wall clock runs keep, moved by the test."""

    at = datetime(2026, 12, 15, 11)

    @classmethod
    def now(cls, tz: object = None) -> "Clock":  # type: ignore[override]
        return cls.fromisoformat(cls.at.isoformat())


def test_lanes_running_waiting_and_their_next_labels(
    vault: Path, repo: Path, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Clock.at = datetime(2026, 12, 15, 11)
    monkeypatch.setattr("hubd.daemon.datetime", Clock)
    spec = repo / "sprint" / "203-s.md"
    spec.write_text(spec.read_text() + "\nBulk: no — Anis places the code\n")
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    body = now(hub)
    assert body["start"] is False and body["day"]["started"] is True
    a, b = body["lanes"]
    assert (a["state"], a["current"]["step"], a["current"]["state"]) == ("running", "201", "doing")
    assert nexts(a) == [("202", "auto"), ("203", "needs you")]
    assert a["current"]["minutes"] == 0 and a["current"]["median"] == 13
    assert a["current"]["tasks"] == [0, 0]
    Clock.at = datetime(2026, 12, 15, 11, 14)
    checklist(repo, "201", mark="~")
    hub._reload_tasks(repo / "sprint" / "progress" / "201.md")
    a = lane(hub, "A")
    assert a["current"]["minutes"] == 14 and a["current"]["tasks"] == [1, 2]
    assert (b["state"], nexts(b)) == ("running", [("402", "after 401")])
    asyncio.run(hub.finish("side", "401"))
    b = lane(hub, "B")
    assert (b["state"], b["current"]["step"]) == ("waits", "401")
    assert nexts(b) == [("402", "after you check")]
    body = now(hub)
    assert body["steps"]["done"] == 1
    assert {s["step"]: s["state"] for s in body["steps"]["items"]}["401"] == "done"
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    a = lane(hub, "A")
    assert (a["state"], a["current"]["step"], nexts(a)) == (
        "running",
        "202",
        [("203", "needs you")],
    )


def test_a_stopped_lane_can_start_again(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    asyncio.run(hub.stop_day(DAY))
    body = now(hub)
    assert [x["state"] for x in body["lanes"]] == ["stopped", "stopped"]
    assert body["start"] is True


def test_a_lane_added_after_the_start_can_start(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    day = DayPlan.model_validate(
        {"date": DAY, "projects": [{"project": "demo", "mode": "alone", "goal": "203"}]}
    )
    asyncio.run(hub.save_day(day))
    asyncio.run(hub.start_day(DAY))
    assert now(hub)["start"] is False
    plan(hub)  # side joins the day
    assert now(hub)["start"] is True
    asyncio.run(hub.start_day(DAY))
    body = now(hub)
    assert body["start"] is False and lane(hub, "B")["state"] == "running"


def test_a_plan_made_new_after_the_start_starts_again(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    day = DayPlan.model_validate(
        {"date": DAY, "projects": [{"project": "side", "mode": "with-me", "goal": "402"}]}
    )
    asyncio.run(hub.save_day(day))
    asyncio.run(hub.start_day(DAY))
    demo = [{"project": "demo", "mode": "alone", "goal": "203"}]
    asyncio.run(hub.save_day(DayPlan.model_validate({"date": DAY, "projects": demo})))
    body = now(hub)
    assert (body["day"]["started"], body["start"], body["strip"]) == (False, True, [])
    asyncio.run(hub.start_day(DAY))
    assert now(hub)["day"]["started"] is True


def test_a_day_off_does_not_start(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub, shifts={})
    body = now(hub)
    assert body["start"] is False and body["day"]["shift"] is None


def test_past_midnight_the_night_shift_is_still_its_day(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state, hour=23)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    hub.now = lambda: datetime(2026, 12, 16, 0, 30)
    asyncio.run(hub.save_day(DayPlan(date=DAY.replace(day=16))))
    day = now(hub)["day"]
    assert (day["date"], day["shift"], day["ends"], day["left"]) == (
        "2026-12-15",
        "night",
        "01:00",
        30,
    )


def needs(hub: Hub) -> list[tuple]:
    return [(x["kind"], x["lane"], x["step"], x["since"][11:16]) for x in now(hub)["needs"]]


def ask(repo: Path, step_id: str, mark: str = " ") -> None:
    questions = repo / "sprint" / "questions"
    questions.mkdir(parents=True, exist_ok=True)
    (questions / f"{step_id}.md").write_text(f"# Step {step_id}\n- [{mark}] Which name?\n")


def test_each_need_appears_oldest_first_and_leaves_when_done(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert needs(hub) == []
    at(hub, 15, 11, 5)
    asyncio.run(hub.finish("side", "401"))
    assert needs(hub) == [("check", "B", "401", "11:05")]
    at(hub, 15, 11, 10)
    ask(repo, "201")
    hub._reload_tasks(repo / "sprint" / "questions" / "201.md")
    assert needs(hub)[1] == ("question", "A", "201", "11:10")
    at(hub, 15, 11, 20)
    session = run(hub, "201")
    hub.run_waiting(session, "201", "permission", notify=False)
    body = now(hub)
    assert [(x["kind"], x["lane"], x["step"], x["since"][11:16]) for x in body["needs"]] == [
        ("check", "B", "401", "11:05"),
        ("question", "A", "201", "11:10"),
        ("permission", "A", "201", "11:20"),
    ]
    question = body["needs"][1]
    assert (question["project"], question["why"], question["action"]) == (
        "demo",
        "Which name?",
        "answer",
    )
    assert body["needs"][0]["title"] == "Step 401" and body["needs"][0]["action"] == "check"
    ask(repo, "201", "x")  # answered
    hub._reload_tasks(repo / "sprint" / "questions" / "201.md")
    hub.run_waiting(session, "201", "turn", notify=False)  # Claude went on: no prompt open
    asyncio.run(hub.checked("side", "401"))
    assert needs(hub) == []


def test_bulk_no_and_a_stopped_lane_need_anis(vault: Path, repo: Path, state: Path) -> None:
    spec = repo / "sprint" / "202-b.md"
    spec.write_text(spec.read_text() + "\nBulk: no — Anis places the code\n")
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    [item] = now(hub)["needs"]
    assert (item["kind"], item["lane"], item["step"], item["why"], item["action"]) == (
        "needs you",
        "A",
        "202",
        "Anis places the code",
        "open",
    )
    at(hub, 15, 12)
    asyncio.run(hub.stop_day(DAY))
    body = now(hub)
    assert [(x["kind"], x["lane"], x["why"]) for x in body["needs"]] == [
        ("needs you", "A", "Anis places the code"),  # at the head: it waited longest
        ("stopped", "B", "the day was stopped"),
    ]
    assert body["needs"][1]["action"] == "start"
    asyncio.run(hub.start_day(DAY))  # B starts again; A still waits for Anis
    assert [x["kind"] for x in now(hub)["needs"]] == ["needs you"]


def test_the_strip_spans_who_anis_worked_on(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    with TestClient(create_app(hub)) as client:
        assert client.post("/steps/side/401/looked").status_code == 200
        assert now(hub)["strip"] == []  # the day is not started: no lane to mark
        client.portal.call(hub.start_day, DAY)  # the app's loop, not a second one
        at(hub, 15, 11, 5)
        client.post("/steps/side/401/looked")
        at(hub, 15, 11, 15)
        client.post("/steps/demo/201/looked")
        at(hub, 15, 11, 25)
        client.post("/steps/demo/201/looked")  # still on A: one span
        at(hub, 15, 13)  # A ends 30 min after its last look
        client.portal.call(hub.finish, "side", "401")
        client.portal.call(hub.checked, "side", "401")
        at(hub, 15, 13, 10)  # B lasts until now
        assert client.post("/steps/side/nope/looked").status_code == 404
    assert now(hub)["strip"] == [
        {"lane": "B", "project": "side", "from": "11:05", "to": "11:15"},
        {"lane": "A", "project": "demo", "from": "11:15", "to": "11:55"},
        {"lane": "B", "project": "side", "from": "13:00", "to": "13:10"},
    ]
    assert now(new_hub(vault, state, hour=14))["strip"][-1]["to"] == "13:30"  # kept in day.json
    assert now(hub)["day"]["shifts"] == [["10:00", "19:00"], ["22:00", "01:00"]]


def test_now_event_carries_a_version_and_dates_needs_at_once(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    version = now(hub)["version"]
    with hub.subscribe() as events:
        at(hub, 15, 11, 5)
        asyncio.run(hub.finish("side", "401"))
        at(hub, 15, 11, 30)  # no one asked for /now in between: the event dated it
        seen = [events.get_nowait() for _ in range(events.qsize())]
    versions = [e["version"] for e in seen if e["type"] == "now"]
    assert versions and versions == sorted(versions) and versions[0] > version
    body = now(hub)
    assert body["version"] == versions[-1]
    assert [(x["kind"], x["since"][11:16]) for x in body["needs"]] == [("check", "11:05")]


def test_a_prompt_on_a_step_run_by_hand_is_live_too(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.start("demo", "201"))  # no day plan: a run by hand
    with hub.subscribe() as events:
        hub.run_waiting(run(hub, "201"), "201", "permission", notify=False)
        assert events.get_nowait()["type"] == "now"
    [item] = now(hub)["needs"]
    assert (item["kind"], item["lane"], item["step"]) == ("permission", None, "201")


def test_a_step_run_by_hand_is_the_lane_step_before_the_start(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start("demo", "202"))
    a = lane(hub, "A")
    assert (a["current"]["step"], nexts(a)) == ("202", [("201", "auto"), ("203", "auto")])
    asyncio.run(hub.start("side", "402"))
    b = lane(hub, "B")
    assert (b["current"]["step"], nexts(b)) == ("402", [("401", "after 402")])


def test_a_by_me_step_ticked_and_checked_counts_done_today(
    vault: Path, repo: Path, state: Path
) -> None:
    path = vault / "projects" / "side" / "steps" / "401.md"
    text = path.read_text().replace("by: claude", "by: me")
    path.write_text(text + "\n## Tasks\n- [ ] Do it\n")
    hub = new_hub(vault, state)
    plan(hub)
    asyncio.run(hub.start_day(DAY))
    assert [(x["kind"], x["step"]) for x in now(hub)["needs"]] == [("needs you", "401")]
    asyncio.run(hub.tick("side", "401", 0))
    body = now(hub)
    assert [(x["kind"], x["step"]) for x in body["needs"]] == [("check", "401")]
    assert body["steps"]["planned"] == 5  # done, not checked: still a square
    asyncio.run(hub.checked("side", "401"))
    steps = now(hub)["steps"]
    assert steps["done"] == 1 and steps["planned"] == 5
    assert ("B", "401", "done", True) in [
        (s["lane"], s["step"], s["state"], s["checked"]) for s in steps["items"]
    ]


def test_mails_waiting_are_the_at_item_of_needs(vault: Path, repo: Path, state: Path) -> None:
    assert now(new_hub(vault, state))["mail"] is None  # no internship project
    (vault / "projects" / "internship").mkdir()
    (vault / "projects" / "internship" / "project.md").write_text(
        "---\nname: Internship\npath: internship\nmodel: sonnet\nmerge: manual\n"
        "type: internship\n---\n"
    )
    shutil.copytree(FIXTURE, vault / "internship")
    hub = new_hub(vault, state)
    plan(hub)
    body = now(hub)
    mail = body["mail"]
    assert mail["project"] == "internship" and mail["folder"] == "to-check"
    assert mail["why"] == f"{mail['check']} to check, {mail['send']} to send" + (
        f", {mail['reply']} reply" if mail["reply"] == 1 else f", {mail['reply']} replies"
    ) * bool(mail["reply"])
    assert mail["send"] and mail["command"].startswith("python3 ") and "--send" in mail["command"]
    item = next(n for n in body["needs"] if n["kind"] == "mail")
    assert (item["lane"], item["action"], item["step"], item["why"]) == (
        "@",
        "open",
        None,
        mail["why"],
    )
    assert [x["lane"] for x in body["lanes"]] == ["A", "B"]  # no lane of its own, no shift time
    assert body["strip"] == []
    # to-check empty: Enter goes on to the next folder that waits
    for f in (vault / "internship" / "outreach" / "to-check").rglob("*.md"):
        f.unlink()
    assert now(hub)["mail"]["folder"] == "to-send"
