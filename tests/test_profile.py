"""Away and Laptop (1405): how much the runs may take, by who is at the PC. The two projects of
`test_wait_for_room`, a made-up PC and a made-up person at it."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_bulk import checklist
from test_sprint_branch import repo as repo
from test_turns import ends, later, spec
from test_wait_for_room import NOON, Pc, check, doing, lane, session, start_day, waits
from test_wait_for_room import state as state  # `demo` 201-203 and `other` 401-402, all big

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.idle import FakeIdle
from hubd.runners.fake import FakeRunner
from hubd.settings import Settings
from hubd.states import InvalidTransition

BIG = "waiting for Away: needs 6 GB, on Laptop the runs may take 4.5 GB"


def new_hub(vault: Path, state: Path | None = None, pc: Pc | None = None) -> Hub:
    """On Laptop: Auto, and somebody is there."""
    shares: list[str] = []
    hub = Hub(
        vault,
        lambda ended: FakeRunner(ended, delay=60),
        Recorder(),
        state=state,
        ram=pc or Pc(),
        idle=FakeIdle(),
        weigh=lambda profile: shares.append(profile) or True,
    )
    hub.now = lambda: NOON
    hub.shares = shares
    return hub


def play(hub: Hub, then: Callable[[FakeIdle], Awaitable[None]]) -> None:
    """With hubd's own loops, which look at once when something changed."""

    async def go() -> None:
        end = asyncio.Event()
        loops = [asyncio.create_task(x(end)) for x in (hub.profile_loop, hub.bulk_loop)]
        await asyncio.sleep(0.01)
        try:
            await then(hub.idle)
        finally:
            end.set()
            await asyncio.wait_for(asyncio.gather(*loops), 5)

    asyncio.run(go())


async def until(true: Callable[[], object]) -> None:
    async def wait() -> None:
        while not true():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(wait(), 5)


def test_auto_follows_the_person_at_the_pc(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def then(me: FakeIdle) -> None:
        assert hub.profile_view() == {"choice": "auto", "now": "laptop", "gb": 4.5}
        me.quiet(9)
        assert hub.profile() == "laptop"
        me.quiet(10)
        assert hub.profile_view() == {"choice": "auto", "now": "away", "gb": 9}
        me.touch()
        assert hub.profile() == "laptop"
        me.lock(True)
        assert hub.profile() == "away"
        me.touch()  # the password is not in yet
        assert hub.profile() == "away"
        me.lock(False)
        assert hub.profile() == "laptop"

    play(hub, then)


def test_an_error_on_the_way_to_the_screens_does_not_end_the_watch(
    vault: Path, repo: Path, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = new_hub(vault, state)

    def broken(event: dict) -> None:
        raise OSError("a file is gone")

    async def then(me: FakeIdle) -> None:
        with monkeypatch.context() as m:
            m.setattr(hub, "emit", broken)
            me.quiet(10)
        await until(lambda: hub.shares[-1] == "away")
        me.touch()
        await until(lambda: hub.shares[-1] == "laptop")

    play(hub, then)


def test_a_choice_stands_whoever_is_there_and_over_a_restart(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)

    async def forced(me: FakeIdle) -> None:
        hub.choose("away")
        me.touch()
        assert hub.profile() == "away"
        hub.choose("laptop")
        me.lock(True)
        assert hub.profile() == "laptop"

    play(hub, forced)
    again = new_hub(vault, state)
    assert again.profile_view() == {"choice": "laptop", "now": "laptop", "gb": 4.5}
    again.choose("away")
    assert new_hub(vault, state).profile() == "away"
    again.choose("auto")
    assert new_hub(vault, state).profile_view()["choice"] == "auto"


@pytest.mark.parametrize("text", ["", "[]", '{"choice": "night"}', '{"choice": "away", "at": 7}'])
def test_a_broken_file_does_not_stop_hubd(vault: Path, state: Path, text: str) -> None:
    state.parent.mkdir(exist_ok=True)
    state.with_name("profile.json").write_text(text)
    hub = new_hub(vault, state)
    assert hub.choice == ("away" if "away" in text else "auto")
    hub.choose("laptop")
    assert json.loads(state.with_name("profile.json").read_text())["choice"] == "laptop"


def test_a_later_choice_stands_against_an_older_tap(vault: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    noon = NOON.astimezone()
    hub.choose("laptop")
    with pytest.raises(InvalidTransition) as refused:
        hub.choose("away", noon - timedelta(minutes=5))
    assert refused.value.reason == "Laptop was chosen after this tap"
    assert hub.choice == "laptop"
    hub.choose("away", noon + timedelta(minutes=50))  # its clock is ahead
    hub.choose("auto")  # not held up by it
    assert hub.choice == "auto"


def test_nobody_tells_who_is_there(vault: Path, repo: Path, state: Path) -> None:
    hub = Hub(vault, lambda ended: FakeRunner(ended), Recorder(), ram=Pc())
    assert hub.profile() == "laptop"


def test_on_laptop_a_medium_and_a_small_one_run_and_a_big_one_waits(
    vault: Path, repo: Path, state: Path
) -> None:
    spec(vault, "201", "Size: medium")
    spec(vault, "401", "Size: small")
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 2))
    asyncio.run(hub.bulk("other", 2))
    assert doing(hub) == ["201", "401"]
    ends(hub, vault, "201")
    assert waits(hub, "demo") == f"202: {BIG}"
    waiting = hub.bulk_status("demo")["waiting"]
    assert waiting["for"] == "away" and "ram_since" not in waiting  # it is not in the turn
    assert hub.bulk_status("demo")["stopped"] is None
    assert hub.notifier.sent == []


def test_what_waited_starts_at_once_when_he_leaves(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)

    async def then(me: FakeIdle) -> None:
        await hub.bulk("demo", 1)
        assert waits(hub, "demo") == f"201: {BIG}"
        me.quiet(10)
        await until(lambda: doing(hub) == ["201"])

    play(hub, then)


def test_he_comes_back_during_a_big_step(vault: Path, repo: Path, state: Path) -> None:
    spec(vault, "401", "Size: small")
    pc = Pc()
    hub = new_hub(vault, state, pc)

    async def then(me: FakeIdle) -> None:
        me.lock(True)
        await hub.bulk("demo", 2)
        assert doing(hub) == ["201"]
        run = session(hub, "demo", "201")
        await until(lambda: hub.shares[-1:] == ["away"])
        me.lock(False)
        await until(lambda: hub.shares[-1] == "laptop")
        assert doing(hub) == ["201"] and hub.runner.running(run)  # it goes on
        await hub.bulk("other", 1)
        assert waits(hub, "other") == (
            "401: waiting for RAM: needs 1.5 GB, the runs may take 0 GB more"
        )
        # A step Anis starts himself: no limit of what runs goes down, the big one has 9 GB.
        await hub.start("other", "402")
        assert hub.runner.ram[session(hub, "other", "402")] == (9, 9)
        assert hub.runner.ram[run] == (9, 9)
        await hub.finish("other", "402")
        checklist(repo, "201")
        await hub.run_stopped(run, "201")  # 202 is big too: its queue waits, the small one goes
        await until(lambda: doing(hub) == ["401"])
        assert waits(hub, "demo") == f"202: {BIG}"
        me.lock(True)
        await until(lambda: hub.shares[-1] == "away")
        await until(lambda: doing(hub) == ["202", "401"])

    play(hub, then)
    assert hub.shares == ["laptop", "away", "laptop", "away"]


def test_all_runs_together_keep_the_limit_of_away(vault: Path, repo: Path, state: Path) -> None:
    """A start on Laptop sets it again: under what runs already, the kernel would stop programs."""
    spec(vault, "201", "Size: small")
    hub = new_hub(vault, state)
    hub.limits = Settings(runs_ram_gb=12, laptop_ram_gb=3)
    assert hub.profile_view()["gb"] == 3
    asyncio.run(hub.start("demo", "201"))
    assert hub.runner.ram[session(hub, "demo", "201")] == (2.25, 12)


def test_a_big_step_holds_nobody_up_while_he_is_there(vault: Path, repo: Path, state: Path) -> None:
    """Neither with its turn (30 minutes without RAM) nor with its word, also not before hubd
    looked at it again."""
    spec(vault, "201", "Size: big", "Uses: emulator")
    spec(vault, "401", "Size: small", "Uses: emulator")
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    hub.gone = True
    asyncio.run(hub.bulk("demo", 1))
    later(hub, 40)
    pc.free = 100
    hub.gone = False
    asyncio.run(hub.bulk("other", 1))
    assert doing(hub) == ["401"]
    check(hub)
    assert waits(hub, "demo") == f"201: {BIG}"
    since = hub.bulk_status("demo")["waiting"]["ram_since"]
    hub.gone = True
    check(hub)
    assert waits(hub, "demo") == "201: waiting for the emulator, 401 has it"
    assert hub.bulk_status("demo")["waiting"]["ram_since"] == since  # its turn is not lost


def test_a_lane_of_the_day_waits_for_away_too(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    start_day(hub, ("demo", "with-me", "202"))
    assert (lane(hub, "demo")["state"], lane(hub, "demo")["reason"]) == ("idle", BIG)
    hub.gone = True
    check(hub)
    assert doing(hub) == ["201"]


def test_the_api_and_the_screens(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    with TestClient(create_app(hub)) as client, hub.subscribe() as events:
        laptop = {"choice": "auto", "now": "laptop", "gb": 4.5}
        assert client.get("/profile").json() == laptop == client.get("/now").json()["profile"]
        assert client.put("/profile", json={"choice": "away"}).json() == {
            "choice": "away",
            "now": "away",
            "gb": 9,
        }
        said = [events.get_nowait() for _ in range(events.qsize())]
        assert {"type": "profile", "choice": "away", "now": "away", "gb": 9} in said
        assert "now" in [e["type"] for e in said]  # the Now screen asks again
        assert client.get("/now").json()["profile"]["now"] == "away"

        client.put("/profile", json={"choice": "away"})
        assert events.empty()  # no news
        for bad in ({"choice": "night"}, {"choice": None}, {}):
            assert client.put("/profile", json=bad).status_code == 422
        assert client.get("/profile").json()["choice"] == "away"

        client.put("/settings", json={"runs_ram_gb": 10})  # the number of the profile now
        assert events.get_nowait() == {"type": "profile", "choice": "away", "now": "away", "gb": 10}
    assert new_hub(vault, state).choice == "away"


def test_more_ram_in_the_settings_is_used_at_once(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    with TestClient(create_app(hub)) as client:
        client.post("/projects/demo/bulk", json={"count": 1})
        assert waits(hub, "demo") == f"201: {BIG}"
        client.put("/settings", json={"laptop_ram_gb": 6})
        client.portal.call(until, lambda: doing(hub) == ["201"])


def test_the_cpu_share_is_tried_again(
    vault: Path, repo: Path, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub, tries = new_hub(vault, state), []
    hub.weigh = lambda profile: tries.append(profile) or len(tries) > 1

    async def then(_: FakeIdle) -> None:
        await until(lambda: tries == ["laptop"])
        hub.turned.set()  # a minute later
        await until(lambda: tries == ["laptop"] * 2)
        hub.turned.set()
        await asyncio.sleep(0.05)
        assert tries == ["laptop"] * 2

    play(hub, then)
