"""The screen share with a fake (1610): how it goes on, and every way it goes off."""

import asyncio

import pytest

from hubd import step_report
from hubd.daemon import Hub, NotFound
from hubd.screen import FakeShare, Screen, seal, unseal
from hubd.states import InvalidTransition

KEY = "DEM0DEM0DEM0DEM0DEM0"


def names(hub: Hub, step: str, test: str) -> None:
    """The step's report names something to test."""
    where = step_report.folder(hub.vault, "demo", step)
    where.mkdir(parents=True, exist_ok=True)
    (where / "report.md").write_text(f"# {step}\n\n## What changed\n- A page\n\nTest: {test}\n")


class Clock:
    def __init__(self, hub: Hub):
        self.at = 1000.0
        hub.clock = lambda: self.at


@pytest.fixture
def screen(hub: Hub) -> Screen:
    names(hub, "104", "http://127.0.0.1:5173/")
    names(hub, "103", "`uv run hubd --demo`")
    return Screen(hub, FakeShare())


@pytest.fixture
def clock(hub: Hub) -> Clock:
    return Clock(hub)


def on(screen: Screen, step: str = "104", show: str = "apart") -> None:
    asyncio.run(screen.turn_on("demo", step, show, KEY))


def test_on_with_what_the_report_names(screen: Screen) -> None:
    on(screen)
    [look] = screen.share.looks
    assert (look.show, look.address) == ("apart", "http://127.0.0.1:5173/")
    view = screen.view()
    assert (view["project"], view["step"], view["show"]) == ("demo", "104", "apart")
    assert "password" not in str(view) and "secret" not in view
    sealed = unseal(KEY, screen.for_phone()["secret"])
    assert sealed == {
        "host": "100.64.0.1",
        "port": 5900,
        "user": "sprint-hub",
        "password": screen.share.passwords[0],
        "until": view["until"],
    }


def test_a_command_is_never_given_to_run(screen: Screen) -> None:
    on(screen, "103", "whole")
    assert screen.share.looks[0].address is None
    assert "hubd --demo" not in str(screen.share.looks[0])


def test_each_time_a_new_password(screen: Screen) -> None:
    for _ in range(2):
        on(screen)
        asyncio.run(screen.turn_off("done"))
    first, second = screen.share.passwords
    assert first != second and len(first) == 32


def test_two_taps(screen: Screen) -> None:
    on(screen)
    before = screen.for_phone()
    on(screen)  # the same again: he goes on with the one that is there
    assert screen.for_phone() == before and len(screen.share.looks) == 1
    for other in (("103", "apart"), ("104", "whole")):
        with pytest.raises(InvalidTransition, match="shared already, for step 104"):
            on(screen, *other)
    assert len(screen.share.looks) == 1


def test_two_at_the_same_moment(screen: Screen) -> None:
    async def both() -> None:
        await asyncio.gather(*(screen.turn_on("demo", "104", "apart", KEY) for _ in range(2)))

    asyncio.run(both())
    assert len(screen.share.looks) == 1


def test_refused(screen: Screen, hub: Hub) -> None:
    with pytest.raises(InvalidTransition, match="names nothing to test"):
        on(screen, "101")
    with pytest.raises(NotFound):
        on(screen, "999")
    screen.share.refuse = "Tailscale does not run on the laptop"
    with pytest.raises(InvalidTransition, match="Tailscale does not run"):
        on(screen)
    assert screen.view() is None and screen.for_phone() is None


def test_done(screen: Screen) -> None:
    on(screen)
    asyncio.run(screen.turn_off("Anis is done"))
    assert screen.view() is None and not screen.share.running
    asyncio.run(screen.turn_off("again"))  # nothing to do


def test_off_after_30_minutes_also_with_a_viewer(screen: Screen, clock: Clock) -> None:
    on(screen)
    screen.share.said(1)
    clock.at += 30 * 60 - 1
    asyncio.run(screen.tick())
    assert screen.view()
    clock.at += 1
    asyncio.run(screen.tick())
    assert screen.view() is None and not screen.share.running


def test_off_2_minutes_after_the_viewer_left(screen: Screen, clock: Clock) -> None:
    on(screen)
    clock.at += 600  # nobody came yet: that is not leaving
    asyncio.run(screen.tick())
    screen.share.said(1)
    screen.share.said(0)
    clock.at += 119
    asyncio.run(screen.tick())
    assert screen.view()
    screen.share.said(1)  # back in time
    clock.at += 119
    asyncio.run(screen.tick())
    screen.share.said(0)
    clock.at += 119
    asyncio.run(screen.tick())
    assert screen.view()
    clock.at += 1
    asyncio.run(screen.tick())
    assert screen.view() is None and not screen.share.running


def test_off_when_it_ended_by_itself(screen: Screen) -> None:
    """Asleep, turned off on the popup, or wayvnc fell over."""
    on(screen)
    first = screen.share.said
    first(None)
    assert screen.view() is None
    on(screen)
    first(None)  # late, from the one before
    assert screen.view()


def test_a_share_that_does_not_stop_is_shown_and_tried_again(screen: Screen, clock: Clock) -> None:
    on(screen)
    stop, screen.share.stop = screen.share.stop, None
    with pytest.raises(TypeError):
        asyncio.run(screen.turn_off("Anis is done"))
    assert screen.view()
    screen.share.stop = stop
    asyncio.run(screen.tick())
    assert screen.view() is None and not screen.share.running


def test_only_the_paired_phone_reads_the_password() -> None:
    what = {"host": "100.64.0.1", "password": "x"}
    secret = seal(KEY, what)
    assert unseal(KEY, secret) == what and secret != seal(KEY, what)
    assert unseal("0" * 20, secret) is None
    changed = secret[:20] + ("A" if secret[20] != "A" else "B") + secret[21:]
    assert unseal(KEY, changed) is None and unseal(KEY, "no") is None
