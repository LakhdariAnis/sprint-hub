"""The screen share with a fake (1610, 1701): how it goes on, for what, and how it goes off."""

import asyncio
import subprocess
from pathlib import Path

import pytest

from hubd import step_report
from hubd.daemon import Hub, NotFound
from hubd.screen import KEEP, KEEPS, FakeShare, Screen, seal, unseal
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


def open_(screen: Screen, app: str) -> None:
    asyncio.run(screen.open(app, KEY))


@pytest.mark.parametrize("app", ["files", "browser", "terminal", "obsidian.desktop"])
def test_an_app_without_a_step(screen: Screen, app: str) -> None:
    open_(screen, app)
    [look] = screen.share.looks
    assert (look.show, look.address, look.folder) == ("apart", None, None)
    assert "That closes the apps on it" in look.text
    assert screen.share.opened == [app]
    view = screen.view()
    assert (view["project"], view["step"], view["app"], view["show"]) == (None, None, app, "apart")
    assert unseal(KEY, screen.for_phone()["secret"])["password"] == screen.share.passwords[0]


@pytest.mark.parametrize("app", ["", "gone.desktop", "Obsidian", "/usr/bin/foot", "files; ls"])
def test_an_id_that_is_not_on_the_list(screen: Screen, app: str) -> None:
    with pytest.raises(InvalidTransition, match="does not have this app"):
        open_(screen, app)
    assert screen.view() is None and screen.share.looks == []


def test_a_second_app_opens_on_the_same_screen(screen: Screen, clock: Clock) -> None:
    open_(screen, "files")
    first = screen.for_phone()
    clock.at += 60
    open_(screen, "terminal")
    assert screen.share.opened == ["files", "terminal"] and len(screen.share.looks) == 1
    assert screen.for_phone() == first | {"app": "terminal"}  # not a minute longer


def test_an_app_beside_a_step(screen: Screen) -> None:
    on(screen)
    open_(screen, "files")
    assert len(screen.share.looks) == 1
    assert (screen.view()["step"], screen.view()["app"]) == ("104", "files")


def test_from_apart_to_whole_and_back(screen: Screen) -> None:
    open_(screen, "files")
    first = screen.share.said
    asyncio.run(screen.whole(KEY))
    asyncio.run(screen.whole(KEY))  # tapped twice
    assert [x.show for x in screen.share.looks] == ["apart", "whole"]
    assert (screen.view()["show"], screen.view()["app"]) == ("whole", None)
    assert "closes the apps" not in screen.share.looks[1].text
    first(None)  # the end of the first says nothing about the second
    assert screen.view()
    open_(screen, "browser")
    assert [x.show for x in screen.share.looks] == ["apart", "whole", "apart"]
    assert len(set(screen.share.passwords)) == 3 and screen.share.opened == ["browser"]


def test_a_step_does_not_close_the_apps(screen: Screen) -> None:
    open_(screen, "files")
    with pytest.raises(InvalidTransition, match="shared already, without a step"):
        on(screen)
    assert screen.view()["app"] == "files"


def test_an_app_that_runs_on_the_laptop_ends_nothing(screen: Screen) -> None:
    screen.share.busy = {"zed.desktop"}
    asyncio.run(screen.whole(KEY))
    with pytest.raises(InvalidTransition, match="Zed is open on the laptop"):
        open_(screen, "zed.desktop")
    assert screen.view()["show"] == "whole"


def test_an_app_that_shows_nothing(screen: Screen) -> None:
    screen.share.empty = {"zed.desktop"}
    with pytest.raises(InvalidTransition, match="Zed opened no window"):
        open_(screen, "zed.desktop")
    assert screen.view() is None and not screen.share.running  # an empty screen is no use
    open_(screen, "files")
    with pytest.raises(InvalidTransition):
        open_(screen, "zed.desktop")
    assert screen.view()["app"] == "files"


def test_an_app_with_one_window_is_tapped_again(screen: Screen) -> None:
    open_(screen, "zed.desktop")
    screen.share.empty = {"zed.desktop"}  # nothing new comes: it is there
    open_(screen, "zed.desktop")
    assert screen.view()["app"] == "zed.desktop"


def test_turning_it_off_does_not_wait_for_an_app(screen: Screen) -> None:
    async def go() -> None:
        opening = asyncio.Event()

        async def slow(app: object) -> None:
            opening.set()
            await asyncio.sleep(30)

        screen.share.open = slow
        task = asyncio.create_task(screen.open("files", KEY))
        await opening.wait()
        await asyncio.wait_for(screen.turn_off("Anis is done"), 1)
        task.cancel()

    asyncio.run(go())
    assert screen.view() is None and not screen.share.running


def test_it_ends_by_itself_while_an_app_is_checked(screen: Screen) -> None:
    async def ends(app: object) -> None:
        screen.share.said(None)

    open_(screen, "files")
    screen.share.check = ends
    open_(screen, "terminal")  # so on a new one
    assert len(screen.share.looks) == 2 and screen.view()["app"] == "terminal"


CHROMIUM = "--user-data-dir=P/{0} --no-first-run --ozone-platform=wayland"


@pytest.mark.parametrize(
    ("argv", "runs"),
    [
        ("uwsm-app -- edit --new a", "edit --new a"),
        ("uwsm app -- edit", "edit"),
        ("systemd-run --user --quiet --unit=x uwsm-app -- edit -v", "edit -v"),
        ("systemd-run --user edit", "edit"),
        ("chromium --app=x", f"chromium {CHROMIUM.format('chromium')}"),
        (
            "uwsm-app -- R/google-chrome-stable",
            f"google-chrome-stable {CHROMIUM.format('google-chrome')}",
        ),
        ("uwsm-app -- R/zen-bin a", "zen-bin --profile P/zen a"),
        ("xdg-open https://a/?b", f"chromium {CHROMIUM.format('chromium')}"),
        ("xdg-open R", "xdg-open R"),
        ("browser", f"chromium {CHROMIUM.format('chromium')}"),
    ],
)
def test_what_starts_on_the_separate_screen(tmp_path: Path, argv: str, runs: str) -> None:
    """The programs hubd puts before the real ones there: nothing goes to the laptop's desktop."""
    real, keep = tmp_path / "real", tmp_path / "keep"
    real.mkdir()
    keep.mkdir()
    for name in ("edit", *KEEPS):
        (real / name).write_text('#!/bin/sh\necho "${0##*/}" "$@"\n')
        (real / name).chmod(0o755)
    (real / "browser").unlink()  # that one is only hubd's
    for name in KEEPS:
        (keep / name).write_text(KEEP)
        (keep / name).chmod(0o755)
    env = {"PATH": f"{keep}:{real}:/usr/bin", "PHONE_BROWSER": str(tmp_path / "P")}
    words = [w.replace("R", str(real)) if w[0] == "R" else w for w in argv.split()]
    out = subprocess.run(words, env=env, capture_output=True, text=True, check=True).stdout
    out = out.replace(str(tmp_path / "P"), "P").replace(str(real), "R").strip()
    assert out.startswith(runs) and ("--user-data-dir" in runs or out == runs)
    assert out.endswith("https://a/?b") == ("https" in argv)
