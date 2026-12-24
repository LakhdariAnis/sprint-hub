"""What takes the PC, on the phone (1602): in `state.json`, and live while its page is open."""

import asyncio
import json
from datetime import UTC, timedelta
from pathlib import Path

import pytest
import test_phone
from test_phone import NOW, change, written
from test_phone_format import KEY, are_resources, has_every_field
from test_phone_inbox import write

from hubd import phone, resources
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.phone import Writer
from hubd.resources import MINUTE, PHONE, FakePc

hub = test_phone.hub  # `notes` 302 runs, `jobs` is the internship project


class Phone:
    """hubd and the usage page of the app, on a clock the test moves; the fake PC is measured as
    often as the loop would."""

    def __init__(self, hub: Hub, tmp_path: Path):
        self.hub, self.t, self.looks = hub, 1000.0, []
        hub.clock = lambda: self.t
        hub.now = lambda: NOW + timedelta(seconds=self.t - 1000)
        entries = hub.index.steps
        self.fake = FakePc(lambda: [e.step.runs[-1].session for e in entries if e.step.runs])
        app = create_app(hub, pc=self.fake)
        self.monitor = app.state.monitor
        key = tmp_path / "phone.key"
        key.write_text(KEY["key"])
        self.writer = Writer(hub, lambda: True, key, None, None, None, None, self.monitor)
        self.live = hub.vault / "phone" / "resources.json"
        self.state = hub.vault / "phone" / "state.json"
        self.wrote: dict[Path, list[float]] = {self.live: [], self.state: []}
        self.measured = -1000.0

    def run(self, seconds: int) -> None:
        async def ticks() -> None:
            for _ in range(seconds):
                self.t += 1
                before = self.stamps()
                await self.writer.tick()
                for path, stamp in self.stamps().items():
                    if stamp != before[path]:
                        self.wrote[path].append(self.t)
                if self.t - self.measured >= self.monitor.every():
                    await self.monitor.measure()
                    self.measured = self.t

        asyncio.run(ticks())

    def stamps(self) -> dict[Path, int | None]:
        return {p: p.stat().st_ino if p.is_file() else None for p in self.wrote}

    def open(self, ago: float = 0) -> str:
        at = (self.hub.now() - timedelta(seconds=ago)).astimezone()
        tap_id = f"{at.astimezone(UTC):%Y%m%dT%H%M%SZ}-00000001"
        tap = {"version": 1, "id": tap_id, "made_at": at.isoformat(), "action": "usage_open"}
        write(self.hub.vault / "phone" / "inbox", tap, tap_id)
        self.hub.tapped = True
        return tap_id


@pytest.fixture
def app(hub: Hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Phone:
    monkeypatch.setattr(resources, "GAP", 0)
    app = Phone(hub, tmp_path)
    app.run(100)
    for times in app.wrote.values():
        times.clear()
    return app


def test_the_state_has_the_numbers_and_when_they_were_read(app: Phone) -> None:
    change(app.hub, "Another title")
    app.run(5)
    state = written(app.hub)
    has_every_field(state)
    assert state["resources"]["at"] == app.monitor.view["at"]
    notes, jobs = (
        next(p for p in state["resources"]["projects"] if p["project"] == name)
        for name in ("notes", "jobs")
    )
    assert "302" in [i["id"] for i in notes["items"]]
    assert jobs["ram"] and jobs["items"] == []  # its steps can name companies
    assert "Secret" not in app.state.read_text()


def test_new_numbers_write_no_state(app: Phone) -> None:
    app.monitor.look(resources.LAPTOP)  # new ones every 2 seconds
    app.run(25)
    assert app.fake.looks > 10
    assert app.wrote == {app.state: [], app.live: []}
    app.run(300)  # but with no change it is still written every 5 minutes
    assert len(app.wrote[app.state]) == 1


def test_live_numbers_while_the_page_is_open(app: Phone) -> None:
    app.open()
    opened = app.t
    app.run(60)
    app.open()
    app.run(300)
    times = app.wrote[app.live]
    assert times[0] - opened <= 3
    assert all(9 <= b - a <= 12 for a, b in zip(times, times[1:], strict=False))
    # The second word came after a minute and counts for two.
    assert 170 <= times[-1] - opened <= 185
    assert app.monitor.every() == MINUTE
    live = json.loads(app.live.read_text())
    assert live["version"] == 1
    are_resources(live["resources"])
    assert "Secret" not in app.live.read_text()


def test_the_word_of_the_page_leaves_nothing_behind(app: Phone) -> None:
    tap = app.open()
    app.run(20)
    assert app.monitor.open(PHONE)
    assert app.wrote[app.state] == []  # no ack: it would write the state every minute
    assert list((app.hub.vault / "phone" / "inbox").iterdir()) == []
    assert tap not in (app.writer.inbox.done or {})


@pytest.mark.parametrize("ago", [120, 3600, -7200])
def test_an_old_word_opens_nothing(app: Phone, ago: float) -> None:
    app.open(ago)
    app.run(20)
    assert not app.monitor.open(PHONE)
    assert app.wrote[app.live] == []
    assert list((app.hub.vault / "phone" / "inbox").iterdir()) == []


def test_only_a_signed_word_counts(app: Phone) -> None:
    tap = app.open()
    path = app.hub.vault / "phone" / "inbox" / f"{tap}.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"sig": "0" * 64}))
    app.run(5)
    assert not app.monitor.open(PHONE)
    assert not path.exists()


def test_numbers_that_are_not_new_are_not_written(app: Phone) -> None:
    app.open()
    app.run(12)
    app.measured = float("inf")  # hubd cannot measure any more
    app.wrote[app.live].clear()
    app.run(60)
    assert len(app.wrote[app.live]) <= 1


def test_without_numbers(hub: Hub) -> None:
    assert phone.state(hub)["resources"] is None
