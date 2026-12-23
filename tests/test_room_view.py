from datetime import datetime
from pathlib import Path

from hubd import room
from hubd.daemon import Hub
from hubd.notify import NullNotifier
from hubd.runners.fake import FakeRunner


def test_now_tells_the_room_and_what_waits(vault: Path) -> None:
    hub = Hub(vault, FakeRunner, NullNotifier(), ram=lambda _: room.Ram(3.14))
    hub.now = lambda: datetime(2026, 10, 19, 10)
    hub.bulks["demo"] = {"queue": ["103"], "waiting": {"step": "103", "reason": "waiting for RAM"}}
    hub.bulks["gone"] = {"queue": ["1"], "waiting": {"step": "1", "reason": "x"}}
    view = hub.now_view()
    assert view["room"]["free"] == 3.1
    assert view["room"]["waiting"] == [
        {"project": "demo", "step": "103", "reason": "waiting for RAM"}
    ]
    hub.bulks["demo"]["stopped"] = {"step": "103", "reason": "no"}
    assert hub.now_view()["room"]["waiting"] == []
