"""The taps that start and stop steps and bulk runs (1504)."""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_bulk import new_hub
from test_bulk import state as state  # fixtures: `review: sprint`, steps 201-203 of sprint 2
from test_phone_inbox import Killed, Phone, write
from test_sprint_branch import repo as repo
from test_stop import is_stopped, queue, session

from hubd import phone, phone_inbox, room
from hubd.model import State


@pytest.fixture
def app(vault: Path, repo: Path, state: Path, tmp_path: Path) -> Phone:
    """Its runs go on for minutes."""
    return Phone(new_hub(vault, state), tmp_path)


class Taps:
    n = 0


def put(app: Phone, action: str, ago: float = 0, **fields: object) -> str:
    """The app writes a tap made `ago` minutes ago."""
    Taps.n += 1
    now = datetime.now().astimezone() - timedelta(minutes=ago)
    tap_id = f"20261224T100000Z-{Taps.n:08x}"
    tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": action}
    write(app.folder, tap | {"project": "demo"} | fields, tap_id)
    app.hub.tapped, app.writer.at = True, -100
    return tap_id


def tap(app: Phone, action: str, **fields: object) -> tuple[str, str | None]:
    tap_id = put(app, action, **fields)
    app.tick()
    assert app.waiting() == []
    return app.ack(tap_id)


DONE = ("done", None)


def test_start_stop_and_go_on(app: Phone) -> None:
    assert tap(app, "start_step", step="201") == DONE
    chat = session(app.hub, "201")
    assert app.hub.entry("demo", "201").step.runs[-1].model == "sonnet"  # the step file's
    assert chat not in app.hub.runner.bulk
    assert tap(app, "stop_step", step="201") == DONE
    assert is_stopped(app.hub, "201")
    assert tap(app, "start_step", step="201") == DONE
    assert [s for s, _ in app.hub.runner.resumed] == [chat]
    assert not is_stopped(app.hub, "201")


def test_done_from_the_phone(app: Phone) -> None:
    """A run whose chat stays open, one that was stopped, and a step that never ran."""

    def state(step: str) -> str:
        return app.hub.entry("demo", step).step.state

    assert tap(app, "start_step", step="201") == DONE
    assert tap(app, "done_step", step="201", state="doing") == DONE
    assert state("201") == "done"
    assert tap(app, "start_step", step="203") == DONE
    assert tap(app, "stop_step", step="203") == DONE
    assert tap(app, "done_step", step="203", state="doing") == DONE
    assert state("203") == "done"
    assert tap(app, "done_step", step="202", state="todo") == DONE
    assert state("202") == "done" and app.hub.entry("demo", "202").step.runs == []


def test_a_bulk_run_starts_and_stops(app: Phone) -> None:
    assert tap(app, "start_bulk", sprint=2, steps=["201", "202", "203"]) == DONE
    assert queue(app.hub) == ("201", ["202", "203"], None)
    assert tap(app, "stop_bulk", sprint=2, running="finish") == DONE
    assert queue(app.hub) == ("201", [], "202")
    assert tap(app, "stop_bulk", sprint=2, running="stop") == DONE  # now the step too
    assert queue(app.hub) == (None, [], "201") and is_stopped(app.hub, "201")
    assert tap(app, "start_bulk", sprint=2, steps=["201", "203"]) == DONE
    assert queue(app.hub) == ("201", ["203"], None)


@pytest.mark.parametrize(
    ("action", "fields", "why"),
    [
        ("start_step", {"step": "102"}, "no 'start' from 'doing'"),
        ("start_step", {"step": "999"}, "no step demo/999"),
        ("start_step", {"step": "202"}, "step 202: needs 203 (todo)"),
        ("stop_step", {"step": "201"}, "step 201 does not run, it is todo"),
        ("done_step", {"step": "201", "state": "doing"}, "the step is todo now, not doing"),
        ("done_step", {"step": "102", "state": "todo"}, "the step is doing now, not todo"),
        ("done_step", {"step": "999", "state": "todo"}, "no step demo/999"),
        ("start_bulk", {"sprint": 2, "steps": ["201", "202"]}, "step 202: needs 203 (todo)"),
        ("start_bulk", {"sprint": 3, "steps": ["201"]}, "step 201 is not in sprint 3"),
        ("start_bulk", {"sprint": 2, "steps": ["201"], "project": "x"}, "no project x"),
        ("stop_bulk", {"sprint": 2, "running": "stop"}, "sprint 2 has no bulk run going"),
        ("stop_bulk", {"sprint": 2, "running": "stop", "project": "x"}, "has no bulk run going"),
    ],
)
def test_what_hubd_refuses(app: Phone, action: str, fields: dict, why: str) -> None:
    app.hub.entry("demo", "202").step.needs = ["203"]
    result, said = tap(app, action, **fields)
    assert result == "refused" and why in said
    assert app.hub.runner.started == [] and app.hub.runner.closed == [] and app.hub.bulks == {}


def test_a_step_of_anis_is_refused(app: Phone) -> None:
    app.hub.entry("demo", "201").step.by = "me"
    for action in ("start_step", "stop_step"):
        result, why = tap(app, action, step="201")
        assert result == "refused" and "manual step" in why
    result, why = tap(app, "done_step", step="201", state="todo")
    assert result == "refused" and "manual step" in why


@pytest.mark.parametrize(
    ("action", "fields"),
    [
        ("start_step", {"step": "201"}),
        ("start_bulk", {"sprint": 2, "steps": ["201", "202"]}),
        ("stop_step", {"step": "201"}),
        ("stop_bulk", {"sprint": 2, "running": "stop"}),
    ],
)
def test_the_same_tap_twice_happens_once(app: Phone, action: str, fields: dict) -> None:
    """Syncthing brings the file back after he tapped the other way."""
    if action.startswith("stop"):
        tap(app, "start_bulk", sprint=2, steps=["201", "202"])
    tap_id = put(app, action, **fields)
    path = app.folder / f"{tap_id}.json"
    text = path.read_text()
    app.tick()
    assert app.ack(tap_id) == DONE
    if action.startswith("stop"):
        tap(app, "start_step", step="201")
    else:
        tap(app, "stop_step", step="201")
    was = is_stopped(app.hub, "201"), queue(app.hub), len(app.hub.runner.resumed)
    path.write_text(text)
    app.hub.tapped, app.writer.at = True, -100
    app.tick()
    assert app.ack(tap_id) == DONE and app.waiting() == []
    now = is_stopped(app.hub, "201"), queue(app.hub), len(app.hub.runner.resumed)
    assert now == was


def test_a_stop_when_it_just_ended(app: Phone) -> None:
    tap(app, "start_step", step="201")
    asyncio.run(app.hub.finish("demo", "201"))
    assert tap(app, "stop_step", step="201") == ("refused", "step 201 does not run, it is done")
    assert app.hub.entry("demo", "201").step.state == State.done


def test_an_old_tap_starts_and_stops_nothing(app: Phone) -> None:
    result, why = tap(app, "start_step", step="201", ago=31)
    assert result == "refused" and "older than 30 minutes" in why
    tap(app, "start_step", step="201")
    assert tap(app, "stop_step", step="201", ago=31)[0] == "refused"
    assert len(app.hub.runner.started) == 1 and not is_stopped(app.hub, "201")


def test_only_the_bulk_run_waits_for_ram(app: Phone) -> None:
    app.hub.ram = room.FakeRam(1.0)
    assert tap(app, "start_bulk", sprint=2, steps=["201", "202"]) == DONE
    assert app.hub.runner.started == []
    assert "waiting for RAM" in app.hub.bulk_status("demo")["waiting"]["reason"]
    tap(app, "stop_bulk", sprint=2, running="finish")
    assert tap(app, "start_step", step="201") == DONE  # he started it himself
    assert len(app.hub.runner.started) == 1


@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("action", ["start_step", "start_bulk", "stop_step", "stop_bulk"])
def test_hubd_killed_in_the_middle(
    app: Phone, state: Path, action: str, when: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fields: dict = {
        "start_step": {"step": "201"},
        "start_bulk": {"sprint": 2, "steps": ["201", "202"]},
        "stop_step": {"step": "201"},
        "stop_bulk": {"sprint": 2, "running": "stop"},
    }[action]
    if action.startswith("stop"):
        tap(app, "start_bulk", sprint=2, steps=["201", "202"])
    tap_id, real = put(app, action, **fields), phone_inbox.Inbox._act

    async def act(inbox: phone_inbox.Inbox, what: phone_inbox.Tap, found: list) -> None:
        if when == "after":
            await real(inbox, what, found)
        raise Killed

    monkeypatch.setattr(phone_inbox.Inbox, "_act", act)
    with pytest.raises(Killed):
        app.tick()
    monkeypatch.setattr(phone_inbox.Inbox, "_act", real)
    app.serve(new_hub(app.hub.vault, state))
    app.hub.runner.running = lambda session_id: session_id not in app.hub.runner.ended
    if action.startswith("stop") and when == "after":
        app.hub.entry("demo", "201").run_gone = True  # the real runner finds no process
    app.tick()
    assert app.ack(tap_id) == DONE and app.waiting() == []
    assert len(app.hub.runner.started) == (action.startswith("start") and when == "before")
    assert is_stopped(app.hub, "201") == action.startswith("stop")
    if action != "start_step":
        assert queue(app.hub)[0] == (None if action.startswith("stop") else "201")


def test_an_inbox_nobody_signed_starts_nothing(app: Phone) -> None:
    tap_id = put(app, "start_step", step="201")
    path = app.folder / f"{tap_id}.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"sig": "0" * 64}))
    app.tick()
    assert app.waiting() == [] and app.hub.runner.started == []
    assert phone.state(app.hub)["acks"] == {}
