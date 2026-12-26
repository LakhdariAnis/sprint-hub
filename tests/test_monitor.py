"""When hubd measures the PC (1602), and what the screens get. The numbers: `test_resources.py`."""

import asyncio
import logging
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from hubd import fence, resources
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.demo import demo_app
from hubd.resources import LAPTOP, MINUTE, PHONE, FakePc, Monitor, Process, Sample, Taken

NOW = datetime(2026, 12, 24, 15, 0)
RUN = "550e8400-e29b-41d4-a716-446655440000"


class Clock:
    def __init__(self, hub: Hub) -> None:
        self.passed = 0.0
        hub.clock = lambda: 1000 + self.passed
        hub.now = lambda: NOW + timedelta(seconds=self.passed)


@pytest.fixture
def clock(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> Clock:
    monkeypatch.setattr(resources, "GAP", 0)
    return Clock(hub)


def monitor(hub: Hub, read: resources.Read | None) -> Monitor:
    return create_app(hub, pc=read).state.monitor


def pc(busy: float, total: float, *scopes: Taken) -> Sample:
    numbers = {"ram": 8.0, "ram_total": 16.0, "heat": 64, "fan": None}
    return Sample(busy, total, numbers, {str(i): s for i, s in enumerate(scopes)})


def test_two_projects_a_chat_and_the_rest(hub: Hub, clock: Clock) -> None:
    hub._on = lambda: [hub.entry("demo", "104")]  # without the fixture's own run

    async def go() -> dict:
        await hub.start("demo", "104")
        await asyncio.gather(*hub.runner.tasks.values())  # its events would be counted below
        run = fence.short(hub.entry("demo", "104").step.runs[-1].session)
        app = create_app(hub, pc=lambda: samples.pop(0))
        chat = await app.state.chats.open("notes", hub.vault, "haiku", "low", None)
        chat.title = "Tags or links?"
        free = await app.state.chats.open(None, hub.vault, "haiku", "low", None)
        left = Taken("ffffffff", 3, 0)  # of a session hubd does not know
        samples = [
            pc(0, 0, Taken(run, 2, 0), Taken(chat.id[:8], 0.5, 0), left),
            pc(
                8,
                16,
                Taken(run, 2.25, 4, {7: Process("node", 1, 3)}),
                Taken(chat.id[:8], 0.5, 0.8),
                left,
            ),
        ]
        with hub.subscribe() as events:
            before = hub.changes
            await app.state.monitor.measure()
            assert hub.changes == before  # the phone's `state.json` is not built again for it
            sent = [events.get_nowait() for _ in range(events.qsize())]
        view = app.state.monitor.view
        assert sent == [{"type": "resources", **view}]
        assert TestClient(app).get("/resources").json() == view
        assert app.state.monitor.every() == LAPTOP  # asking is looking
        assert view["at"] == NOW.astimezone().isoformat()
        assert view["pc"] == {"cpu": 50, "ram": 8, "ram_total": 16, "heat": 64, "fan": None}
        nothing = {"ram": None, "cpu": None, "programs": []}
        titles = [(p["project"], p["items"][0].pop("title")) for p in view["projects"]]
        assert titles == [
            ("demo", hub.entry("demo", "104").step.title),
            ("notes", "Tags or links?"),
            (None, "New chat"),
        ]
        programs = [{"name": "node", "ram": 1, "cpu": 18.8}]
        assert view["projects"] == [
            {
                "project": "demo",
                "ram": 2.25,
                "cpu": 25,
                "items": [
                    {"kind": "step", "id": "104", "ram": 2.25, "cpu": 25, "programs": programs}
                ],
            },
            {
                "project": "notes",
                "ram": 0.5,
                "cpu": 5,
                "items": [{"kind": "chat", "id": chat.id, "ram": 0.5, "cpu": 5, "programs": []}],
            },
            # It runs without a scope: not known, never 0.
            {
                "project": None,
                "ram": None,
                "cpu": None,
                "items": [{"kind": "chat", "id": free.id, **nothing}],
            },
        ]
        return view

    view = asyncio.run(go())
    assert view["other"] == {"ram": 5.25, "cpu": 20}
    assert 2.25 + 0.5 + view["other"]["ram"] == view["pc"]["ram"]  # the sum is the PC
    assert 25 + 5 + view["other"]["cpu"] == view["pc"]["cpu"]


def test_what_a_step_that_ended_left_open(hub: Hub, clock: Clock) -> None:
    async def go() -> None:
        await hub.start("demo", "104")
        entry = hub.entry("demo", "104")
        session = entry.step.runs[-1].session
        m = monitor(hub, FakePc(lambda: [session]))
        m.hub._on = list  # nothing runs any more
        await m.measure()
        (project,) = m.view["projects"]
        assert (project["project"], project["items"][0]["id"]) == ("demo", "104")
        assert project["items"][0]["title"] == entry.step.title

    asyncio.run(go())


def test_a_claude_that_writes_for_a_project_counts_there(hub: Hub, clock: Clock) -> None:
    m = Monitor(hub, create_app(hub).state.chats, FakePc(lambda: [RUN]))
    m.jobs = lambda: {RUN: ("demo", "explainer")}
    asyncio.run(m.measure())
    (project,) = m.view["projects"]
    item = project["items"][0]
    assert (project["project"], item["kind"], item["title"]) == ("demo", "job", "explainer")
    assert [p["name"] for p in item["programs"]] == ["python", "claude", "node"]


def test_how_often(hub: Hub, clock: Clock) -> None:
    m = monitor(hub, None)
    assert m.every() == MINUTE
    m.look(PHONE)
    assert (m.every(), m.called.is_set()) == (PHONE, True)
    m.called.clear()
    m.look(LAPTOP)
    assert (m.every(), m.called.is_set()) == (LAPTOP, True)
    m.called.clear()
    m.look(LAPTOP)
    assert not m.called.is_set()  # it is measured already
    clock.passed = 30
    assert m.every() == PHONE  # the page of the PC did not ask again
    clock.passed = 119
    assert m.open(PHONE)
    clock.passed = 120
    assert (m.open(PHONE), m.every()) == (False, MINUTE)


def test_the_loop_follows_who_looks(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resources, "GAP", 0)
    monkeypatch.setattr(resources, "LAPTOP", 0.02)
    monkeypatch.setitem(resources.OPEN, 0.02, 0.2)

    async def go() -> list[int]:
        fake, stop = FakePc(list), asyncio.Event()
        m = monitor(hub, fake)
        loop = asyncio.create_task(m.loop(stop))
        await asyncio.sleep(0.1)
        seen = [fake.looks]  # one measurement is two samples
        m.look(0.02)
        await asyncio.sleep(0.15)
        seen.append(fake.looks)
        await asyncio.sleep(0.25)  # nobody asked again
        seen.append(fake.looks)
        await asyncio.sleep(0.15)
        seen.append(fake.looks)
        stop.set()
        await asyncio.wait_for(loop, 1)
        return seen

    first, open_, closed, later = asyncio.run(go())
    assert first == 2
    assert open_ >= 5
    assert later == closed


def test_the_lines_have_a_point_a_minute_for_half_an_hour(hub: Hub, clock: Clock) -> None:
    async def go() -> None:
        fake = FakePc(list)
        m = monitor(hub, fake)
        for _ in range(5):  # somebody looks: more numbers, no more points
            await m.measure()
            clock.passed += LAPTOP
        assert m.view["line"] == {"cpu": [19], "ram": [5.4], "heat": [64], "fan": [3800]}
        for _ in range(40):
            clock.passed += MINUTE
            await m.measure()
        assert {len(points) for points in m.view["line"].values()} == {30}
        clock.passed += 3 * 3600  # the laptop slept
        await m.measure()
        assert len(m.view["line"]["heat"]) == 1

    asyncio.run(go())


def test_the_cpu_of_a_point_is_of_the_whole_minute(hub: Hub, clock: Clock) -> None:
    samples = [pc(0, 0), pc(1, 2), pc(400, 478), pc(400, 482)]

    async def go() -> dict:
        m = monitor(hub, lambda: samples.pop(0))
        await m.measure()
        clock.passed = MINUTE
        await m.measure()  # the sample before is a minute old: a new one, and one right after it
        return m.view

    view = asyncio.run(go())
    assert view["pc"]["cpu"] == 0  # now
    assert view["line"]["cpu"] == [50, 83.1]  # 399 of 480 seconds


def test_an_error_is_logged_once_and_hubd_goes_on(
    hub: Hub, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(resources, "LAPTOP", 0.02)
    monkeypatch.setitem(resources.OPEN, 0.02, 9)
    asked = []

    def broken() -> Sample:
        asked.append(1)
        raise ValueError("odd")

    async def go() -> None:
        stop, m = asyncio.Event(), monitor(hub, broken)
        m.until[0.02] = float("inf")
        loop = asyncio.create_task(m.loop(stop))
        await asyncio.sleep(0.2)
        stop.set()
        await loop

    with caplog.at_level(logging.ERROR):
        asyncio.run(go())
    assert len(asked) > 2
    assert len(caplog.records) == 1


def test_nothing_measured_is_null(hub: Hub) -> None:
    assert TestClient(create_app(hub)).get("/resources").json() is None


def test_the_demo_has_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resources, "GAP", 0.01)
    monkeypatch.setenv("HUBD_DEMO_ROOM", "1")
    with TestClient(demo_app()) as client:
        for _ in range(50):
            view = client.get("/resources").json()
            if view and view["projects"]:
                break
            client.portal.call(asyncio.sleep, 0.05)
    assert view["pc"]["heat"] == 64
    items = {(p["project"], i["id"]): i for p in view["projects"] for i in p["items"]}
    assert {("demo", "102"), ("notes", "302")} <= set(items)
    assert items["notes", "302"]["programs"][0]["name"] == "python"
