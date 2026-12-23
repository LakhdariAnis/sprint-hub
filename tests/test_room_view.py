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


def test_bulk_sizes_say_what_runs_alone_or_waits(vault: Path) -> None:
    spec = vault / "demo-repo" / "sprint" / "101-scaffold.md"
    spec.write_text("# Step 101\n")  # there before hubd reads the vault
    hub = Hub(vault, FakeRunner, NullNotifier())
    for size, note in (("small", ""), ("medium", ""), ("big", "waits for Away")):
        spec.write_text(f"# Step 101\n\nSize: {size}\n")
        assert hub.bulk_sizes("demo")["101"]["note"] == note  # Laptop: 4.5 GB
    hub.choice = "away"
    assert hub.bulk_sizes("demo")["101"] == {"size": "big", "gb": 6.0, "note": ""}
    hub.limits.runs_ram_gb = 6
    assert hub.bulk_sizes("demo")["101"]["note"] == "runs alone"
