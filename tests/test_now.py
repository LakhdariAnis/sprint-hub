import asyncio
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_bulk import checklist, run
from test_day_start import DAY, new_hub, plan
from test_day_start import repo as repo  # its fixtures: demo 201-203 alone, side 401-402 with me
from test_day_start import state as state

from hubd.api import create_app
from hubd.daemon import Hub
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
