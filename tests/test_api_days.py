import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub

DAY = "2026-12-15"
LANE = {"project": "demo", "mode": "with-me", "goal": "104"}


def test_no_file_is_the_default_day(hub: Hub) -> None:
    body = TestClient(create_app(hub)).get(f"/days/{DAY}").json()
    assert body == {
        "date": DAY,
        "shifts": {"day": "10-19", "night": "22-01"},
        "projects": [],
        "own_time": {},
        "warn": None,
    }


def test_put_saves_and_emits_day(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    with hub.subscribe() as queue:
        r = client.put(f"/days/{DAY}", json={"shifts": {"night": "22-01"}, "projects": [LANE]})
        assert r.status_code == 200, r.text
        assert queue.get_nowait() == {"type": "day", "date": DAY}
    [lane] = r.json()["projects"]
    assert [s["step"] for s in lane["steps"]] == ["101", "102", "104"]
    assert (hub.vault / "days" / f"{DAY}.md").is_file()
    assert client.get(f"/days/{DAY}").json() == r.json()
    next_day = client.get("/days/2026-12-16/candidates").json()
    [demo] = [c for c in next_day if c["project"] == "demo"]
    assert (demo["sprint"], demo["mode"], demo["goal"]) == (1, "with-me", "104")


def test_put_refuses_with_the_reason(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    r = client.put(f"/days/{DAY}", json={"projects": [LANE | {"goal": "105"}]})
    assert (r.status_code, r.json()["detail"]) == (
        409,
        "demo 105 is approved: a goal is todo, changes, doing or done today",
    )
    r = client.put(f"/days/{DAY}", json={"projects": [LANE | {"mode": "vibe"}]})
    assert r.status_code == 422 and r.json()["detail"].startswith("projects.0.mode:")
    assert not (hub.vault / "days").exists()


def test_a_day_file_edited_on_disk_emits_day(hub: Hub) -> None:
    path = hub.vault / "days" / f"{DAY}.md"
    path.parent.mkdir()

    async def main() -> list[dict]:
        with hub.subscribe() as queue:
            path.write_text("---\nprojects: [{project: demo, mode: alone, goal: 102}]\n---\n")
            await hub.reload(path)
            await hub.reload(path)  # same content again: no second event
            path.write_text("---\nprojects: [oops\n---\n")
            await hub.reload(path)
            return [queue.get_nowait() for _ in range(queue.qsize())]

    assert asyncio.run(main()) == [{"type": "day", "date": DAY}] * 2
    body = TestClient(create_app(hub)).get(f"/days/{DAY}").json()
    assert body["projects"] == [] and "bad YAML" in body["error"]


def test_a_removed_day_file_emits_day(hub: Hub, vault: Path) -> None:
    path = hub.vault / "days" / f"{DAY}.md"
    path.parent.mkdir()
    path.write_text("---\nshifts: {}\n---\n")

    async def main() -> list[dict]:
        await hub.reload(path)
        with hub.subscribe() as queue:
            path.unlink()
            await hub.reload(path)
            return [queue.get_nowait() for _ in range(queue.qsize())]

    assert asyncio.run(main()) == [{"type": "day", "date": DAY}]
    assert hub.index.days == {}


def test_strip_lists_the_lanes_and_what_ran_by_hand(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    client.put(f"/days/{DAY}", json={"projects": [LANE]})
    [row] = client.get(f"/days/{DAY}/strip").json()
    assert row == {
        "project": "demo",
        "name": "demo",
        "letter": "A",
        "done": 0,
        "planned": 3,
        "own": None,
    }
    # 105 ran on 2026-10-13 and was never in a plan: it shows, without a letter.
    [ran] = client.get("/days/2026-10-13/strip").json()
    assert (ran["project"], ran["letter"], ran["done"], ran["planned"]) == ("demo", None, 1, 1)


def test_own_time_is_saved_at_once_and_keeps_the_plan(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    client.put(f"/days/{DAY}", json={"projects": [LANE]})
    with hub.subscribe() as queue:
        r = client.put(f"/days/{DAY}/own-time", json={"project": "demo", "hours": 0.5})
        assert queue.get_nowait() == {"type": "day", "date": DAY}
    assert r.status_code == 200 and r.json()[0]["own"] == 0.5
    day = client.get(f"/days/{DAY}").json()
    assert day["own_time"] == {"demo": 0.5} and [p["goal"] for p in day["projects"]] == ["104"]
    assert "own_time" in (hub.vault / "days" / f"{DAY}.md").read_text()


def test_own_time_refuses_what_is_not_a_pill_or_a_project(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    r = client.put(f"/days/{DAY}/own-time", json={"project": "demo", "hours": 0.7})
    assert r.status_code == 422 and "own time is one of" in r.json()["detail"]
    r = client.put(f"/days/{DAY}/own-time", json={"project": "nope", "hours": 1})
    assert r.status_code == 404
    assert not (hub.vault / "days").exists()
