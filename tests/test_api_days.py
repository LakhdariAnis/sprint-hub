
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
