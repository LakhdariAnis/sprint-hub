"""The screen share from the phone (1610): `screen_on`, `screen_off`, and what `state.json` says."""

from datetime import UTC, datetime, timedelta

import pytest
import test_phone_inbox
from fastapi.testclient import TestClient
from test_phone_format import KEY, has_every_field
from test_phone_inbox import Phone, write, written
from test_screen import names

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.phone import Writer
from hubd.screen import FakeShare, Screen, unseal

app = test_phone_inbox.app
STEP = {"project": "demo", "step": "104", "show": "apart"}
OLD = "not made in the last 5 minutes, by the clock of the laptop: tap again"


@pytest.fixture
def phone(app: Phone) -> Phone:
    names(app.hub, "104", "http://127.0.0.1:5173/")
    serve(app)
    return app


def serve(app: Phone) -> None:
    app.screen = Screen(app.hub, FakeShare())
    app.writer = Writer(app.hub, lambda: True, app.key, app.ids, screen=app.screen)


def tap(phone: Phone, action: str, age: float = 0, **fields: object) -> tuple[str, str | None]:
    """`age`: seconds ago."""
    phone.n += 1
    now = datetime.now().astimezone()
    tap_id = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{phone.n:08x}"
    made = (now - timedelta(seconds=age)).isoformat()
    if action == "screen_on" and not {"app", "show"} & {*fields}:
        fields = {"project": "demo", "step": "104", "show": "apart"} | fields
    write(
        phone.folder,
        {"version": 1, "id": tap_id, "made_at": made, "action": action} | fields,
        tap_id,
    )
    phone.hub.tapped = True
    phone.tick()
    return phone.ack(tap_id)


def test_on_and_off(phone: Phone) -> None:
    assert tap(phone, "screen_on") == ("done", None)
    assert phone.screen.view()["step"] == "104"
    assert tap(phone, "screen_off") == ("done", None)
    assert phone.screen.view() is None and not phone.screen.share.running
    assert tap(phone, "screen_off") == ("done", None)  # nothing is on


@pytest.mark.parametrize(("age", "fine"), [(290, True), (310, False), (-290, True), (-310, False)])
def test_a_tap_counts_for_5_minutes(phone: Phone, age: float, fine: bool) -> None:
    assert tap(phone, "screen_on", age) == (("done", None) if fine else ("refused", OLD))
    assert bool(phone.screen.view()) == fine


def test_an_old_off_still_turns_it_off(phone: Phone) -> None:
    tap(phone, "screen_on")
    assert tap(phone, "screen_off", age=3600) == ("done", None)
    assert phone.screen.view() is None


def test_two_taps(phone: Phone) -> None:
    names(phone.hub, "103", "make run")
    assert tap(phone, "screen_on") == tap(phone, "screen_on") == ("done", None)
    assert len(phone.screen.share.looks) == 1
    why = "the screen is shared already, for step 104"
    assert tap(phone, "screen_on", step="103") == ("refused", why)


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        (STEP | {"show": "window"}, "`show` has a wrong value"),
        ({"address": "http://127.0.0.1/"}, "`address` is not known"),  # only the report names it
        ({"step": "101"}, "the report of step 101 names nothing to test"),
    ],
)
def test_refused(phone: Phone, fields: dict, why: str) -> None:
    assert tap(phone, "screen_on", **fields) == ("refused", why)
    assert phone.screen.view() is None


def test_an_app_and_the_whole_screen(phone: Phone) -> None:
    assert tap(phone, "screen_on", app="files") == ("done", None)
    assert tap(phone, "screen_on", app="obsidian.desktop") == ("done", None)
    assert phone.screen.share.opened == ["files", "obsidian.desktop"]
    state = written(phone.hub)
    has_every_field(state)
    screen = state["screen"]
    assert (screen["step"], screen["app"], screen["show"]) == (None, "obsidian.desktop", "apart")
    assert {"id": "obsidian.desktop", "name": "Obsidian"} in state["apps"]
    assert tap(phone, "screen_on", show="whole") == ("done", None)
    screen = written(phone.hub)["screen"]
    assert (screen["step"], screen["app"], screen["show"]) == (None, None, "whole")
    assert tap(phone, "screen_off") == ("done", None)
    assert not phone.screen.share.running


ONE = "`screen_on` names a step, an app or the whole screen, one of the three"


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"app": "gone.desktop"}, "the laptop does not have this app"),
        ({"app": "/usr/bin/foot"}, "the laptop does not have this app"),
        ({"app": ""}, "the laptop does not have this app"),
        ({"app": ["files", "-x"]}, "`app` has a wrong value"),
        ({"app": "files", "args": "-x"}, "`args` is not known"),
        ({"app": "files", "show": "whole"}, ONE),
        (STEP | {"app": "files"}, ONE),
        ({"show": "apart"}, ONE),
        ({"show": "whole", "step": "104"}, ONE),
        ({"show": "whole", "project": "demo"}, ONE),
    ],
)
def test_an_app_is_refused(phone: Phone, fields: dict, why: str) -> None:
    assert tap(phone, "screen_on", **fields) == ("refused", why)
    assert phone.screen.view() is None and phone.screen.share.looks == []


def test_an_app_counts_for_5_minutes_too(phone: Phone) -> None:
    assert tap(phone, "screen_on", age=310, app="files") == ("refused", OLD)


def test_the_list_of_apps_changes_only_with_the_apps(phone: Phone) -> None:
    first = written_after_a_tick(phone)["apps"]
    tap(phone, "screen_on", app="files")
    assert written(phone.hub)["apps"] == first
    phone.screen.share.apps = lambda: []
    tap(phone, "screen_off")
    assert written(phone.hub)["apps"] == []


def test_no_tailscale_is_said_on_the_phone(phone: Phone) -> None:
    phone.screen.share.refuse = "Tailscale does not run on the laptop"
    assert tap(phone, "screen_on") == ("refused", "Tailscale does not run on the laptop")


def test_a_wrong_signature_turns_nothing_on(phone: Phone) -> None:
    now = datetime.now().astimezone()
    made = {"version": 1, "id": test_phone_inbox.ID, "made_at": now.isoformat()}
    what = {"action": "screen_on", "project": "demo", "step": "104", "show": "whole"}
    write(phone.folder, made | what, key="0" * 20)
    phone.hub.tapped = True
    phone.tick()
    assert phone.waiting() == [] and phone.screen.view() is None


def test_the_same_tap_never_turns_it_on_twice(phone: Phone) -> None:
    """Syncthing, or another app on the phone, brings the file back: also after hubd restarted."""
    tap(phone, "screen_on")
    tap(phone, "screen_off")
    first = next(k for k in written(phone.hub)["acks"])
    now = datetime.now().astimezone().isoformat()
    what = {"action": "screen_on", "project": "demo", "step": "104", "show": "apart"}
    for _ in range(2):
        write(phone.folder, {"version": 1, "id": first, "made_at": now} | what, first)
        phone.hub.tapped = True
        phone.tick()
        assert phone.screen.view() is None and phone.waiting() == []
        phone.restart()
        serve(phone)


def test_the_state_says_it_with_the_password_for_this_phone_only(phone: Phone) -> None:
    assert written_after_a_tick(phone)["screen"] is None
    tap(phone, "screen_on")
    state = written(phone.hub)
    has_every_field(state)
    [password] = phone.screen.share.passwords
    screen = unseal(KEY["key"], state["screen"]["secret"])
    assert (screen["password"], screen["until"]) == (password, state["screen"]["until"])
    left = datetime.fromisoformat(state["screen"]["until"]) - datetime.now().astimezone()
    assert timedelta(minutes=29) < left <= timedelta(minutes=30)
    for path in phone.hub.vault.rglob("*"):  # nowhere in plain text: all of it is synced
        assert not path.is_file() or password.encode() not in path.read_bytes()
    tap(phone, "screen_off")
    assert written(phone.hub)["screen"] is None


def test_the_state_names_what_there_is_to_test(phone: Phone) -> None:
    names(phone.hub, "103", "`make run`")
    steps = {s["step"]: s["test"] for s in written_after_a_tick(phone)["steps"]}
    assert steps["104"] == {"text": "http://127.0.0.1:5173/", "opens": True}
    assert steps["103"] == {"text": "make run", "opens": False}
    assert steps["101"] is None


def written_after_a_tick(phone: Phone) -> dict:
    phone.tick()
    return written(phone.hub)


def test_off_when_hubd_stops(hub: Hub) -> None:
    names(hub, "104", "http://127.0.0.1:5173/")
    share = FakeShare()
    app = create_app(hub, share=share)
    with TestClient(app) as client:
        client.portal.call(app.state.screen.turn_on, "demo", "104", "apart", KEY["key"])
        assert share.running
    assert not share.running
