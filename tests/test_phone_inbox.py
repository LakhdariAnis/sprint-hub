"""Taps from the phone: the key, the files in `phone/inbox/`, what hubd does with them."""

import asyncio
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import test_approve
import test_approve_sprint
import test_phone
from conftest import Recorder
from fastapi.testclient import TestClient
from test_approve import git
from test_phone import Clock, wait, written
from test_phone_format import BAD, INBOX, KEY

from hubd import __main__ as cli
from hubd import daemon, phone, phone_inbox
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import DayPlan, DayProject, State
from hubd.phone import Writer
from hubd.phone_inbox import Dropped, Refused
from hubd.runners.fake import FakeRunner
from hubd.settings import Current, Settings
from hubd.vault import load_day

phone_hub = test_phone.hub
step_repo = test_approve.repo
repo = test_approve_sprint.repo
sprint_hub = test_approve_sprint.sprint_hub
merged = test_approve_sprint.merged
remote = test_approve_sprint.remote


def test_pair_makes_a_key_only_anis_can_read(tmp_path: Path) -> None:
    path = tmp_path / "config" / "phone.key"
    code = phone_inbox.pair(path)
    assert re.fullmatch(r"([0-9A-HJKMNP-TV-Z]{4}-){4}[0-9A-HJKMNP-TV-Z]{4}", code)
    assert phone_inbox.load_key(path) == code.replace("-", "")
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    assert phone_inbox.pair(path) != code  # again: a new key, and a loose mode does not stay
    assert path.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["phone.key"]


@pytest.mark.parametrize("text", [None, "", "short", "I" * 20, "\n".join("AB")])
def test_no_usable_key_file_is_no_key(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / "phone.key"
    if text is not None:
        path.write_text(text)
    assert phone_inbox.load_key(path) is None
    assert phone_inbox.key_check(None) is None


def test_key_check_and_signature_are_those_of_the_format() -> None:
    assert phone_inbox.key_check(KEY["key"]) == KEY["key_check"]


def test_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    path = tmp_path / "phone.key"
    monkeypatch.setattr(phone_inbox.pair, "__defaults__", (path,))
    monkeypatch.setattr(sys, "argv", ["hubd", "phone", "pair"])
    with pytest.raises(SystemExit) as exit_:
        cli.main()
    assert exit_.value.code == 0
    code = re.search(r"\S{4}(-\S{4}){4}", capsys.readouterr().out)[0]
    assert phone_inbox.load_key(path) == code.replace("-", "")
    monkeypatch.setattr(sys, "argv", ["hubd", "phone"])
    with pytest.raises(SystemExit) as exit_:
        cli.main()
    assert exit_.value.code == 2


def test_pairing_shows_in_the_state_at_once(phone_hub: Hub, tmp_path: Path) -> None:
    key = tmp_path / "phone.key"
    clock = Clock(phone_hub)
    clock.writer.key = key
    clock.run(20)
    assert written(phone_hub)["key_check"] is None
    code = phone_inbox.pair(key)
    clock.run(6)
    check = phone_inbox.key_check(code.replace("-", ""))
    assert written(phone_hub)["key_check"] == check
    assert code not in json.dumps(written(phone_hub))


# One file: what is dropped, what is refused

ID = "20261222T133205Z-5b0c77e1"
TAP = {
    "version": 1,
    "id": ID,
    "made_at": "2026-12-22T14:32:05+01:00",
    "action": "checked",
    "project": "demo",
    "step": "103",
    "done_at": None,
}


def write(folder: Path, payload: str | dict, name: str = ID, key: str = KEY["key"]) -> Path:
    """A tap as the app writes it, signed with `key`."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps({"payload": text, "sig": phone_inbox.sign(key, text)}))
    return path


def test_the_examples_of_the_format() -> None:
    for path in INBOX:
        tap_id, payload = phone_inbox.signed(path, KEY["key"])
        assert tap_id == path.stem
        assert phone_inbox.parse(path.stem, payload).id == path.stem
    with pytest.raises(Dropped, match="wrong signature"):
        phone_inbox.signed(BAD[0], KEY["key"])


def test_dropped_link_folder_and_big_file(tmp_path: Path) -> None:
    good = write(tmp_path / "elsewhere", TAP)
    link = tmp_path / f"{ID}.json"
    link.symlink_to(good)
    folder = tmp_path / "folder.json"
    folder.mkdir()
    for path in (link, folder):
        with pytest.raises(Dropped, match="not a normal file"):
            phone_inbox.signed(path, KEY["key"])
    room = phone_inbox.MAX_BYTES - good.stat().st_size
    good.write_text(good.read_text() + " " * room)
    assert phone_inbox.signed(good, KEY["key"])[0] == ID  # 32 KB is still fine
    good.write_text(good.read_text() + " ")
    with pytest.raises(Dropped, match="over 32 KB"):
        phone_inbox.signed(good, KEY["key"])


def test_dropped_without_the_right_key(tmp_path: Path) -> None:
    path = write(tmp_path, TAP)
    for key, why in ((None, "no phone is paired"), ("0" * 20, "wrong signature")):
        with pytest.raises(Dropped, match=why):
            phone_inbox.signed(path, key)
    file = json.loads(path.read_text())
    path.write_text(json.dumps(file | {"payload": file["payload"].replace("103", "104")}))
    with pytest.raises(Dropped, match="wrong signature"):
        phone_inbox.signed(path, KEY["key"])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[]",
        "3",
        "null",
        "{}",
        "[" * 30000,
        '{"payload": "{}"}',
        '{"payload": {}, "sig": "aa"}',
        '{"payload": "{}", "sig": 3}',
        '{"payload": "{}", "sig": "\u00e9"}',
        '{"payload": "\\ud800", "sig": "aa"}',
        b"\xff\xfe\xff",
    ],
)
def test_dropped_not_a_tap(tmp_path: Path, text: str | bytes) -> None:
    path = tmp_path / f"{ID}.json"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    with pytest.raises(Dropped):
        phone_inbox.signed(path, KEY["key"])


def test_dropped_a_third_field(tmp_path: Path) -> None:
    path = write(tmp_path, TAP)
    path.write_text(json.dumps(json.loads(path.read_text()) | {"more": 1}))
    with pytest.raises(Dropped):
        phone_inbox.signed(path, KEY["key"])


@pytest.mark.parametrize("payload", ["{", "[]", "3", "[" * 9000, {}, {"id": 3}, {"id": "../../x"}])
def test_dropped_signed_but_no_id_to_answer(tmp_path: Path, payload: str | dict) -> None:
    with pytest.raises(Dropped, match="no usable id"):
        phone_inbox.signed(write(tmp_path, payload), KEY["key"])


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"version": 2}, "the app is newer than hubd"),
        ({"version": 0}, "does not know this version"),
        ({"version": True}, "does not know this version"),
        ({"id": "20261222T133205Z-00000000"}, "name is not its id"),
        ({"action": "push"}, "does not know the action 'push'"),
        ({"action": ["checked"]}, "does not know the action"),
        ({"step": None}, "`step` has a wrong value"),
        ({"step": 103}, "`step` has a wrong value"),
        ({"done_at": "2026-12-22T14:32:05"}, "`done_at` has a wrong value"),  # no offset
        ({"force": True}, "`force` is not known"),
        ({"action": "changes"}, "`comment` is missing"),
        ({"action": "approve_sprint"}, "`step` is not known"),
    ],
)
def test_refused(change: dict, why: str) -> None:
    with pytest.raises(Refused, match=re.escape(why)):
        phone_inbox.parse(ID, json.dumps(TAP | change))


def test_refused_too_old_or_from_the_future() -> None:
    tap = phone_inbox.parse(ID, json.dumps(TAP))
    made = datetime(2026, 12, 22, 13, 32, 5, tzinfo=UTC)
    phone_inbox.in_time(tap, made + timedelta(days=7))
    phone_inbox.in_time(tap, made - timedelta(hours=1))
    with pytest.raises(Refused, match="older than 7 days"):
        phone_inbox.in_time(tap, made + timedelta(days=7, seconds=1))
    with pytest.raises(Refused, match="future"):
        phone_inbox.in_time(tap, made - timedelta(hours=1, seconds=1))


# What hubd does with them


class Killed(BaseException):
    """hubd is gone in the middle of a tap."""


class Phone:
    """The laptop's side as `hubd serve` runs it, and an app that taps on what it sees."""

    def __init__(self, hub: Hub, tmp_path: Path):
        self.folder, self.ids = hub.vault / "phone" / "inbox", tmp_path / "state" / "phone.json"
        self.key, self.n = tmp_path / "phone.key", 0
        self.key.write_text(KEY["key"])
        self.serve(hub)

    def serve(self, hub: Hub) -> None:
        self.hub = hub
        self.writer = Writer(hub, lambda: True, self.key, self.ids)

    def restart(self) -> None:
        """A new hubd on the same files."""
        self.serve(Hub(self.hub.vault, lambda ended: FakeRunner(ended, delay=0), Recorder()))

    def tick(self) -> None:
        asyncio.run(self.writer.tick())

    def done_at(self, step: str) -> str | None:
        return phone.done_at(self.hub, self.hub.entry("demo", step))

    def tap(self, action: str, step: str | None = None, **more: object) -> str:
        """Write a tap for project demo; `done_at` is what the state shows now."""
        self.n += 1
        now = datetime.now().astimezone()
        tap_id = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{self.n:08x}"
        tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": action}
        tap |= {"project": "demo"}
        if step:
            tap |= {"step": step}
            if action not in ("message", "stop_step"):
                tap |= {"done_at": self.done_at(step)}
        write(self.folder, tap | more, tap_id)
        self.hub.tapped = True  # what the watcher does
        return tap_id

    def ack(self, tap_id: str) -> tuple[str, str | None]:
        ack = written(self.hub)["acks"][tap_id]
        return ack["result"], ack["reason"]

    def waiting(self) -> list[str]:
        return [p.name for p in self.folder.iterdir()]


@pytest.fixture
def app(hub: Hub, tmp_path: Path) -> Phone:
    """The fixture vault: demo 103 is done, 104 is not."""
    return Phone(hub, tmp_path)


def state_of(phone_: Phone, step: str) -> State:
    return phone_.hub.entry("demo", step).step.state


def test_checked(app: Phone) -> None:
    tap = app.tap("checked", "103")
    app.tick()
    assert app.hub.entry("demo", "103").step.checked is not None
    assert app.ack(tap) == ("done", None)
    assert app.waiting() == []


def test_checked_starts_the_next_step_of_the_lane_as_in_the_web_app(app: Phone) -> None:
    calls = []

    async def go(project: str) -> None:
        calls.append(project)

    app.hub._lane_go = go
    today = app.hub.now().date()
    lane = {"mode": "with-me", "goal": "104", "stopped": None, "at": "103", "next": None}
    app.hub.day_run = {"date": today.isoformat(), "lanes": {"demo": lane}}
    app.hub.index.days[today] = DayPlan(
        date=today, projects=[DayProject(project="demo", mode="with-me", goal="104")]
    )
    app.tap("checked", "103")
    app.tick()
    app.hub.tapped = True
    app.tick()
    assert calls == ["demo"]


def is_checked(app: Phone, *steps: str) -> list[bool]:
    return [app.hub.entry("demo", s).step.checked is not None for s in steps]


def test_checked_steps_checks_them_all_once(sprint_app: Phone) -> None:
    app = sprint_app
    seen = {s: app.done_at(s) for s in STEPS}
    calls = counted(app, "checked_steps")
    tap = app.tap("checked_steps", steps=seen)
    text = (app.folder / f"{tap}.json").read_text()
    app.tick()
    assert app.ack(tap) == ("done", None)
    assert all(is_checked(app, *STEPS))
    asyncio.run(app.hub.unchecked("demo", STEPS[0]))
    (app.folder / f"{tap}.json").write_text(text)  # the same tap twice
    app.hub.tapped = True
    app.tick()
    assert (len(calls), app.waiting(), is_checked(app, STEPS[0])) == (1, [], [False])


@pytest.mark.parametrize("again", ["ran", "runs"])
def test_checked_steps_with_one_that_ran_again_checks_none(sprint_app: Phone, again: str) -> None:
    app = sprint_app
    tap = app.tap("checked_steps", steps={s: app.done_at(s) for s in STEPS})
    step = app.hub.entry("demo", STEPS[-1]).step
    if again == "ran":
        step.runs[-1].minutes = (step.runs[-1].minutes or 0) + 30
    else:
        step.state = State.doing
    app.tick()
    result, why = app.ack(tap)
    assert result == "refused"
    assert why.startswith(f"{STEPS[-1]} changed since, nothing is checked")
    assert not any(is_checked(app, *STEPS))


def test_checked_steps_refused_or_dropped(sprint_app: Phone) -> None:
    app = sprint_app
    seen = {s: app.done_at(s) for s in STEPS}
    for steps, why in (({}, "no step is named"), (seen | {"999": None}, "no step demo/999")):
        tap = app.tap("checked_steps", steps=steps)
        app.writer.at = -100
        app.tick()
        assert app.ack(tap) == ("refused", why)
    forged = app.tap("checked_steps", steps=seen)
    path = app.folder / f"{forged}.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"sig": "0" * 64}))
    app.tick()
    assert app.waiting() == [] and forged not in written(app.hub)["acks"]
    assert not any(is_checked(app, *STEPS))


def test_checked_steps_killed_between_two_steps(sprint_app: Phone, monkeypatch) -> None:
    app = sprint_app
    tap = app.tap("checked_steps", steps={s: app.done_at(s) for s in STEPS})
    real, saved = daemon.save_step, []

    def save(path: Path, step: object) -> None:
        if saved:
            raise Killed
        saved.append(path)
        real(path, step)

    monkeypatch.setattr(daemon, "save_step", save)
    with pytest.raises(Killed):
        app.tick()
    monkeypatch.setattr(daemon, "save_step", real)
    app.restart()
    app.tick()
    assert app.ack(tap) == ("done", None)
    assert all(is_checked(app, *STEPS))


def test_changes(app: Phone) -> None:
    tap = app.tap("changes", "103", comment="Too wide.\nOne column.")
    app.tick()
    step = app.hub.entry("demo", "103").step
    assert (step.state, step.review.comment) == (State.changes, "Too wide. One column.")
    assert app.ack(tap) == ("done", None)


def test_approve_step_merges(app: Phone, step_repo: Path) -> None:
    tap = app.tap("approve_step", "103")
    app.tick()
    assert app.ack(tap) == ("done", None)
    assert state_of(app, "103") == State.approved
    assert git(step_repo, "log", "-1", "--format=%s").startswith("Merge branch 'step/103-ui'")


def test_the_hubs_refusals_are_the_answer(app: Phone, step_repo: Path) -> None:
    for tap, why in (
        (app.tap("checked", "104"), "only a done step is checked"),
        (app.tap("changes", "103", comment=" \n"), "write what should change"),
        (app.tap("approve_step", "104"), "no 'approve' from"),
        (app.tap("checked", project="gone", step="103", done_at=None), "no step gone/103"),
    ):
        app.hub.tapped = True
        app.tick()
        result, reason = app.ack(tap)
        assert result == "refused"
        assert why in reason
    assert app.waiting() == []
    assert state_of(app, "103") == State.done


def test_a_conflict_is_refused_and_nothing_is_merged(app: Phone, step_repo: Path) -> None:
    (step_repo / "ui.txt").write_text("other\n")
    git(step_repo, "add", ".")
    git(step_repo, "commit", "-q", "-m", "other")
    before = git(step_repo, "rev-parse", "main")
    tap = app.tap("approve_step", "103")
    app.tick()
    assert app.ack(tap)[0] == "refused"
    assert "conflict in ui.txt" in app.ack(tap)[1]
    assert git(step_repo, "rev-parse", "main") == before


def test_a_result_he_has_not_seen_is_refused(app: Phone, caplog) -> None:
    taps = [
        app.tap("checked", "103", done_at="2020-01-01T10:00:00+01:00"),
        app.tap("changes", "103", comment="x", done_at="2020-01-01T10:00:00+01:00"),
        app.tap("approve_step", "103", done_at="2020-01-01T10:00:00+01:00"),
    ]
    app.tick()
    for tap in taps:
        assert app.ack(tap) == ("refused", "step 103 ran again since: look at its new result first")
        assert f"{tap} refused step 103 ran again" in caplog.text
    assert state_of(app, "103") == State.done


def test_the_same_moment_in_another_zone_is_the_same(app: Phone) -> None:
    app.hub.entry("demo", "103").step.runs[-1].minutes = 20
    shown = datetime.fromisoformat(app.done_at("103"))
    tap = app.tap("checked", "103", done_at=shown.astimezone(UTC).isoformat())
    app.tick()
    assert app.ack(tap) == ("done", None)


@pytest.fixture
def sprint_app(merged: Hub, remote: Path, tmp_path: Path) -> Phone:
    return Phone(merged, tmp_path)


STEPS = ("201", "202", "203")


def test_approve_sprint_merges_and_never_pushes(
    sprint_app: Phone, repo: Path, remote: Path
) -> None:
    pushed = git(remote, "rev-parse", "main")
    seen = {s: sprint_app.done_at(s) for s in STEPS}
    tap = sprint_app.tap("approve_sprint", sprint=2, steps=seen)
    sprint_app.tick()
    assert sprint_app.ack(tap) == ("done", None)
    assert [state_of(sprint_app, s) for s in STEPS] == [State.approved] * 3
    assert git(repo, "rev-parse", "main^2") == git(repo, "rev-parse", "sprint/2")
    assert git(remote, "rev-parse", "main") == pushed


def test_approve_sprint_refused_when_it_is_not_what_he_saw(sprint_app: Phone, repo: Path) -> None:
    before = git(repo, "rev-parse", "main")
    seen = {s: sprint_app.done_at(s) for s in STEPS}
    less = {s: seen[s] for s in STEPS[:2]}
    old = seen | {"202": "2020-01-01T10:00:00+01:00"}
    for steps, which in ((less, "203"), (old, "202"), (seen | {"204": None}, "204"), ({}, "201")):
        tap = sprint_app.tap("approve_sprint", sprint=2, steps=steps)
        sprint_app.tick()
        assert sprint_app.ack(tap)[0] == "refused"
        assert f"look at {which}" in sprint_app.ack(tap)[1]
    # a step of a sprint is not approved alone, and an unfinished one stops it
    tap = sprint_app.tap("approve_step", "202")
    sprint_app.tick()
    assert "approve the sprint" in sprint_app.ack(tap)[1]
    asyncio.run(sprint_app.hub.request_changes("demo", "202", "x"))
    now = {s: sprint_app.done_at(s) for s in STEPS}
    tap = sprint_app.tap("approve_sprint", sprint=2, steps=now)
    sprint_app.tick()
    assert "step 202 is changes" in sprint_app.ack(tap)[1]
    assert git(repo, "rev-parse", "main") == before


# Once and only once


def counted(app: Phone, name: str) -> list[tuple]:
    calls, real = [], getattr(app.hub, name)

    async def method(*args: object, **more: object) -> object:
        calls.append(args)
        return await real(*args, **more)

    setattr(app.hub, name, method)
    return calls


def test_the_same_file_again_does_nothing(app: Phone) -> None:
    calls = counted(app, "checked")
    tap = app.tap("checked", "103")
    text = (app.folder / f"{tap}.json").read_text()
    (app.folder / "20200101T000000Z-00000000.json").write_text(text)  # a copy, read first
    app.tick()
    result = app.ack(tap)
    assert len(calls) == 0 and result[0] == "refused"  # its name is not its id: nothing is done

    tap = app.tap("checked", "103")
    text = (app.folder / f"{tap}.json").read_text()
    app.tick()
    assert app.ack(tap) == ("done", None)
    ack = written(app.hub)["acks"][tap]
    asyncio.run(app.hub.unchecked("demo", "103"))
    for restart in (False, True):  # Syncthing brings it back
        if restart:
            app.restart()
        (app.folder / f"{tap}.json").write_text(text)
        app.hub.tapped = True
        app.tick()
        assert app.waiting() == []
        assert app.hub.entry("demo", "103").step.checked is None
        assert written(app.hub)["acks"][tap] == ack
    assert len(calls) == 1


def test_two_files_at_once_in_the_order_of_the_taps(app: Phone, step_repo: Path) -> None:
    first = app.tap("checked", "103")
    second = app.tap("approve_step", "103")
    app.tick()
    assert (app.ack(first), app.ack(second)) == (("done", None), ("done", None))
    assert state_of(app, "103") == State.approved
    assert app.waiting() == []


def test_one_that_fails_does_not_stop_the_next(app: Phone, caplog) -> None:
    async def broken(*_: object) -> None:
        raise OSError("disk full")

    app.hub.request_changes = broken
    first, second = app.tap("changes", "103", comment="x"), app.tap("checked", "103")
    app.tick()
    assert app.ack(first)[0] == "refused" and "disk full" in app.ack(first)[1]
    assert app.ack(second) == ("done", None)


@pytest.mark.parametrize("when", ["before", "after", "acked"])
@pytest.mark.parametrize("action", ["checked", "changes", "approve_step"])
def test_hubd_killed_in_the_middle(
    app: Phone, step_repo: Path, action: str, when: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Killed before the action, after it, or with the ack kept and the file still there."""
    more = {"comment": "Too wide"} if action == "changes" else {}
    tap = app.tap(action, "103", **more)
    real = phone_inbox.Inbox._act

    async def act(inbox: phone_inbox.Inbox, what: phone_inbox.Tap, found: list) -> None:
        if when != "before":
            await real(inbox, what, found)
        raise Killed

    if when == "acked":
        monkeypatch.setattr(app.writer, "_write", lambda _: (_ for _ in ()).throw(Killed))
    else:
        monkeypatch.setattr(phone_inbox.Inbox, "_act", act)
    with pytest.raises(Killed):
        app.tick()
    assert app.waiting() == [f"{tap}.json"]
    monkeypatch.setattr(phone_inbox.Inbox, "_act", real)
    app.restart()
    name = {"changes": "request_changes", "approve_step": "approve"}.get(action, action)
    calls = counted(app, name)
    app.tick()
    assert app.ack(tap) == ("done", None)
    assert app.waiting() == []
    assert len(calls) == (1 if when == "before" else 0)
    merges = git(step_repo, "rev-list", "--count", "--merges", "main")
    assert merges == ("1" if action == "approve_step" else "0")


def test_killed_after_a_sprint_was_approved(
    sprint_app: Phone, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = sprint_app
    tap = app.tap("approve_sprint", sprint=2, steps={s: app.done_at(s) for s in STEPS})
    real = phone_inbox.Inbox._act

    async def act(inbox: phone_inbox.Inbox, what: phone_inbox.Tap, found: list) -> None:
        await real(inbox, what, found)
        raise Killed

    monkeypatch.setattr(phone_inbox.Inbox, "_act", act)
    with pytest.raises(Killed):
        app.tick()
    main = git(repo, "rev-parse", "main")
    app.restart()
    app.tick()
    assert app.ack(tap) == ("done", None)
    assert git(repo, "rev-parse", "main") == main


def test_the_file_stays_until_its_ack_is_written(app: Phone, monkeypatch, caplog) -> None:
    clock = Clock(app.hub)
    clock.writer = app.writer
    calls = counted(app, "checked")
    good = app.writer._write
    monkeypatch.setattr(app.writer, "_write", lambda _: 1 / 0)
    tap = app.tap("checked", "103")
    clock.run(12)
    assert app.waiting() == [f"{tap}.json"]
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1
    monkeypatch.setattr(app.writer, "_write", good)
    clock.run(6)
    assert app.ack(tap) == ("done", None)
    assert app.waiting() == []
    assert len(calls) == 1


def test_dropped_files_go_with_no_ack_and_the_rest_is_not_touched(app: Phone, caplog) -> None:
    outside = app.hub.vault / "outside.json"
    outside.write_text("mine")
    good = app.tap("checked", "103")
    (app.folder / "a.json").symlink_to(outside)
    (app.folder / "b.json").mkdir()
    (app.folder / "b.json" / "x").write_text("x")
    write(app.folder, TAP | {"step": "SECRET"}, "c", key="1" * 20)
    kept = ["d.json.tmp", f"{good}.sync-conflict-20261222-1.json", ".syncthing.e.json"]
    for name in kept:
        (app.folder / name).write_text("x")
    app.tick()
    assert sorted(app.waiting()) == sorted(kept)
    assert outside.read_text() == "mine"
    assert list(written(app.hub)["acks"]) == [good]
    assert len([r for r in caplog.records if "dropped" in r.message]) == 3
    assert "SECRET" not in caplog.text and KEY["key"] not in caplog.text


def test_a_link_in_place_of_the_folder_is_left_alone(app: Phone, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / "mine.json").write_text("{}")
    app.folder.parent.mkdir()
    app.folder.symlink_to(other)
    app.tick()
    assert (other / "mine.json").exists()


def test_without_a_key_nothing_is_done(app: Phone) -> None:
    app.key.unlink()
    app.tap("checked", "103")
    app.tick()
    assert app.hub.entry("demo", "103").step.checked is None
    assert (written(app.hub)["acks"], app.waiting()) == ({}, [])


def test_a_broken_list_of_ids_does_nothing_but_the_state_goes_on(app: Phone, caplog) -> None:
    app.ids.parent.mkdir()
    app.ids.write_text("{")
    tap = app.tap("checked", "103")
    app.tick()
    assert app.hub.entry("demo", "103").step.checked is None
    assert app.waiting() == [f"{tap}.json"]
    assert written(app.hub)["acks"] == {}
    assert "inbox was not read" in caplog.text


def test_ids_are_kept_longer_than_a_tap_is_valid(app: Phone) -> None:
    old = app.tap("checked", "103")
    app.tick()
    begin = datetime.now()
    for days, acks, kept in (
        (6, True, True),
        (8, False, True),
        (29, False, True),
        (31, False, False),
    ):
        app.hub.now = lambda d=days: begin + timedelta(days=d)
        app.tap("checked", "103")  # any tap: the list is tidied when one is added
        app.tick()
        assert (old in written(app.hub)["acks"]) is acks
        assert (old in json.loads(app.ids.read_text())) is kept


# In a running hubd


def test_the_watcher_sees_only_taps(hub: Hub) -> None:
    inbox = hub.vault / "phone" / "inbox"
    for name in ("", f"{ID}.json"):
        assert hub._watchable(None, str(inbox / name))
    for name in (f"{ID}.json.tmp", f"{ID}.sync-conflict-1.json", "a.md", "deeper/a.json"):
        assert not hub._watchable(None, str(inbox / name))
    assert not hub._watchable(None, str(hub.vault / "phone" / "chats" / "demo" / "103.json"))


def served(app: Phone, on: bool = True) -> TestClient:
    app.hub.bulk_path = app.ids.with_name("bulk.json")
    current = Current(Settings(phone=on))
    return TestClient(create_app(app.hub, current=current, phone_key=app.key))


def test_hubd_reads_what_came_while_it_was_down_and_what_comes_now(app: Phone) -> None:
    before = app.tap("checked", "103")
    app.hub.tapped = True  # as a new Hub has it
    with served(app):
        wait(lambda: app.waiting() == [])
        assert app.ack(before) == ("done", None)
        time.sleep(1.5)  # the watcher is on by now
        app.folder.rmdir()
        now = app.tap("changes", "103", comment="Wider")
        app.hub.tapped = False  # the watcher's work, not the test's
        wait(lambda: now in written(app.hub)["acks"])
        assert app.ack(now) == ("done", None)
        text = app.tap("checked", "103")
        app.hub.tapped = False
        wait(lambda: text in written(app.hub)["acks"])
        assert app.ack(text)[0] == "refused"
        wait(lambda: app.waiting() == [])
    assert set(json.loads(app.ids.read_text())) == {before, now, text}


def test_off_leaves_the_inbox_alone(app: Phone) -> None:
    app.tap("checked", "103")
    with served(app, on=False):
        time.sleep(1.5)
    assert len(app.waiting()) == 1
    assert app.hub.entry("demo", "103").step.checked is None


# Answers, deadlines and the plan (1212), in the vault of `test_phone.py`


@pytest.fixture
def notes(phone_hub: Hub, tmp_path: Path) -> Phone:
    return Phone(phone_hub, tmp_path)


def send(notes: Phone, action: str, **fields: object) -> tuple[str, str | None]:
    """A tap made on the fixture's day, and its ack. Not `Phone.tap`: these carry no `done_at`."""
    notes.n += 1
    now = test_phone.NOW.astimezone()
    tap_id = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{notes.n:08x}"
    tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": action}
    write(notes.folder, tap | fields, tap_id)
    notes.hub.tapped = True
    notes.writer.at = -100  # written at once
    notes.tick()
    assert notes.waiting() == []
    return notes.ack(tap_id)


ASKED = "Should the search ignore case?"


def answer(notes: Phone, text: str, question: str = ASKED) -> tuple[str, str | None]:
    return send(notes, "answer", project="notes", step="302", question=question, answer=text)


def test_answer(notes: Phone) -> None:
    path = notes.hub.vault / test_phone.REPO / "questions" / "302.md"
    before = path.read_text()
    assert answer(notes, "`yes` → but\n\nnot for é,\r\nsee `a|b`") == ("done", None)
    line = f"- [x] {ASKED} → `yes` → but not for é, see `a|b`"
    assert path.read_text() == before.replace(f"- [ ] {ASKED}", line)
    questions = notes.hub.entry("notes", "302").questions
    assert [q.answered for q in questions] == [True, True]
    assert written(notes.hub)["questions"] == []


def test_an_answered_question_is_never_changed(notes: Phone) -> None:
    path = notes.hub.vault / test_phone.REPO / "questions" / "302.md"
    before = path.read_text()
    result, why = answer(notes, "yes", question="Regex?")
    assert (result, why) == ("refused", "this question is answered already")
    assert answer(notes, "yes", question="Gone?")[1].startswith("this question is not there")
    assert answer(notes, " \n ") == ("refused", "the answer is empty")
    assert send(notes, "answer", project="notes", step="999", question="x", answer="y")[0] == (
        "refused"
    )
    assert send(notes, "answer", project="notes", step="303", question="x", answer="y") == (
        "refused",
        "step 303 has no questions file",
    )
    assert path.read_text() == before


def test_a_question_with_an_arrow(notes: Phone) -> None:
    path = notes.hub.vault / test_phone.REPO / "questions" / "302.md"
    question = "Rename `a` → `b`?"
    path.write_bytes(f"# Step 302\r\n- [ ] {question}\r\n- [ ] Two?\r\n".encode())
    asyncio.run(notes.hub.reload(path))
    assert written_questions(notes) == [question, "Two?"]
    assert answer(notes, "yes", question=question) == ("done", None)
    assert path.read_bytes() == (f"# Step 302\r\n- [x] {question} → yes\r\n- [ ] Two?\r\n".encode())
    assert answer(notes, "no", question=question)[1] == "this question is answered already"


def written_questions(notes: Phone) -> list[str]:
    return [q.text for q in notes.hub.entry("notes", "302").questions]


def fails_after(notes: Phone, monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    """The method does its work and then fails: hubd looks if the thing happened."""
    real = getattr(notes.hub, method)

    async def broken(*args: object, **kwargs: object) -> None:
        await real(*args, **kwargs)
        raise RuntimeError("after the write")

    monkeypatch.setattr(notes.hub, method, broken)


def test_an_answer_that_is_written_is_done(notes: Phone, monkeypatch) -> None:
    fails_after(notes, monkeypatch, "answer_question")
    assert answer(notes, "no,\nnever") == ("done", None)


def ticks(notes: Phone, day: str, text: str) -> tuple[str, str | None]:
    return send(notes, "deadline", date=day, text=text)


def test_deadline(notes: Phone) -> None:
    path = notes.hub.vault / "deadlines.md"
    path.write_bytes(
        b"# D\r\n- [ ] 2026-12-20 TP `a` \xe2\x86\x92 b #school [[notes/302]]\r\n"
        b"- 2026-12-25 Bare\r\n"
    )
    asyncio.run(notes.hub.reload(path))
    assert ticks(notes, "2026-12-20", "TP `a` → b") == ("done", None)
    assert ticks(notes, "2026-12-25", "Bare") == ("done", None)
    assert path.read_bytes() == (
        b"# D\r\n- [x] 2026-12-20 TP `a` \xe2\x86\x92 b #school [[notes/302]]\r\n"
        b"- [x] 2026-12-25 Bare\r\n"
    )
    assert not any(d["tick"] for d in written(notes.hub)["deadlines"])
    assert ticks(notes, "2026-12-25", "Bare") == ("refused", "this deadline is ticked already")


@pytest.mark.parametrize(
    "day,text",
    [("2026-12-21", "TP report"), ("2026-12-20", "TP report!"), ("2026-12-23", "Search")],
)
def test_a_deadline_that_changed_is_refused(notes: Phone, day: str, text: str) -> None:
    """The last one is a step's `due:`: not a line of the file."""
    path = notes.hub.vault / "deadlines.md"
    before = path.read_bytes()
    result, why = ticks(notes, day, text)
    assert result == "refused" and "not in deadlines.md" in why
    assert path.read_bytes() == before


def test_a_ticked_line_that_is_written_is_done(notes: Phone, monkeypatch) -> None:
    fails_after(notes, monkeypatch, "tick_deadline")
    assert ticks(notes, "2026-12-20", "TP report") == ("done", None)


def test_a_date_that_is_none_is_refused(notes: Phone) -> None:
    assert ticks(notes, "soon", "TP report") == ("refused", "`date` has a wrong value")


TODAY, TOMORROW = "2026-12-22", "2026-12-23"


def plans(
    notes: Phone,
    day: str = TODAY,
    goal: str | None = "303",
    mode: str = "alone",
    project: str = "notes",
) -> tuple[str, str | None]:
    return send(notes, "plan", date=day, project=project, mode=mode, goal=goal)


def lanes(notes: Phone, day: str) -> list[tuple[str, str, str]]:
    plan = load_day(notes.hub.vault / "days" / f"{day}.md")
    return [(x.project, x.mode, x.goal) for x in plan.projects]


def test_plan_changes_one_lane_in_its_place(notes: Phone) -> None:
    path = notes.hub.vault / "days" / f"{TODAY}.md"
    path.write_text(path.read_text() + "my `notes` → stay\n")
    notes.hub.day_run = {"date": TODAY, "lanes": {}}  # started: saved as the web app does
    assert plans(notes) == ("done", None)
    assert lanes(notes, TODAY) == [("jobs", "with-me", "101"), ("notes", "alone", "303")]
    assert "my `notes` → stay" in path.read_text()


def test_plan_tomorrow_the_last_tap_wins(notes: Phone) -> None:
    assert plans(notes, TOMORROW, "302", "with-me") == ("done", None)
    assert plans(notes, TOMORROW) == ("done", None)
    assert lanes(notes, TOMORROW) == [("notes", "alone", "303")]
    assert written(notes.hub)["plan"][1]["lanes"][0]["goal"] == "303"


def test_an_older_plan_that_comes_later_changes_nothing(notes: Phone) -> None:
    now = test_phone.NOW.astimezone(UTC)
    ids = [f"{now - timedelta(seconds=n):%Y%m%dT%H%M%SZ}-0000000a" for n in (9, 5)]
    for tap_id, goal in ((ids[1], "303"), (ids[0], "302")):  # the newer one first
        tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": "plan"}
        tap |= {"date": TOMORROW, "project": "notes", "mode": "alone", "goal": goal}
        write(notes.folder, tap, tap_id)
        notes.hub.tapped, notes.writer.at = True, -100
        notes.tick()
        assert notes.ack(tap_id) == ("done", None)
    assert lanes(notes, TOMORROW) == [("notes", "alone", "303")]
    assert all(set(a) == {"result", "reason", "at"} for a in written(notes.hub)["acks"].values())


def test_plan_takes_a_project_out_and_adds_it_again(notes: Phone) -> None:
    path = notes.hub.vault / "days" / f"{TODAY}.md"
    path.write_text(path.read_text() + "my `notes` → stay\n")
    assert plans(notes, project="jobs", goal=None) == ("done", None)
    assert lanes(notes, TODAY) == [("notes", "with-me", "302")]
    assert plans(notes, project="jobs", goal=None) == ("done", None)  # out already: fine
    assert plans(notes, goal=None) == ("done", None)
    assert lanes(notes, TODAY) == written(notes.hub)["plan"][0]["lanes"] == []
    assert "my `notes` → stay" in path.read_text()
    assert plans(notes) == ("done", None)
    assert lanes(notes, TODAY) == [("notes", "alone", "303")]


def test_plan_takes_nothing_out_of_a_day_not_planned(notes: Phone) -> None:
    assert plans(notes, TOMORROW, goal=None) == ("done", None)
    assert not (notes.hub.vault / "days" / f"{TOMORROW}.md").exists()


def test_an_older_add_does_not_undo_a_take_out(notes: Phone) -> None:
    now = test_phone.NOW.astimezone(UTC)
    ids = [f"{now - timedelta(seconds=n):%Y%m%dT%H%M%SZ}-0000000a" for n in (9, 5)]
    for tap_id, goal in ((ids[1], None), (ids[0], "303")):  # the newer one first
        tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": "plan"}
        tap |= {"date": TODAY, "project": "notes", "mode": "alone", "goal": goal}
        write(notes.folder, tap, tap_id)
        notes.hub.tapped, notes.writer.at = True, -100
        notes.tick()
        assert notes.ack(tap_id) == ("done", None)
    assert [x[0] for x in lanes(notes, TODAY)] == ["jobs"]


def test_plan_leaves_out_a_lane_that_cannot_be_saved(notes: Phone) -> None:
    """300 is approved: the whole day would be refused with it."""
    notes.hub.index.days[date.fromisoformat(TODAY)] = DayPlan(
        date=TODAY, projects=[DayProject(project="notes", mode="alone", goal="300")]
    )
    assert plans(notes, project="jobs", goal="101", mode="with-me") == ("done", None)
    assert lanes(notes, TODAY) == [("jobs", "with-me", "101")]


@pytest.mark.parametrize(
    "change,why",
    [
        ({"day": "2026-12-21"}, "not today or tomorrow"),
        ({"day": "2026-12-24"}, "not today or tomorrow"),
        ({"goal": "300"}, "a goal is todo"),
        ({"goal": "999"}, "no step 999"),
        ({"goal": ""}, "has no step"),  # only `null` takes it out
        ({"goal": "401"}, "parallel sprint"),
        ({"project": "nope"}, "no project nope"),
        ({"mode": "later"}, "`mode` has a wrong value"),
    ],
)
def test_plan_refused(notes: Phone, change: dict, why: str) -> None:
    path = notes.hub.vault / "days" / f"{TODAY}.md"
    before = path.read_text()
    result, reason = plans(notes, **change)
    assert result == "refused" and why in reason
    assert path.read_text() == before


def test_plan_leaves_a_broken_day_file_alone(notes: Phone) -> None:
    path = notes.hub.vault / "days" / f"{TODAY}.md"
    path.write_text("---\nprojects: [\n---\n")
    asyncio.run(notes.hub.reload(path))
    assert "is broken" in plans(notes)[1]
    assert path.read_text() == "---\nprojects: [\n---\n"


def test_a_plan_that_is_saved_is_done(notes: Phone, monkeypatch) -> None:
    fails_after(notes, monkeypatch, "plan_lane")
    assert plans(notes) == ("done", None)
    assert plans(notes, goal=None) == ("done", None)


# Messages to a step chat (1214); how Claude gets them: `test_step_messages.py`


def later(notes: Phone, tap_id: str) -> tuple[str, str | None]:
    notes.writer.at = -100
    notes.hub.changes += 1
    notes.tick()
    notes.writer.at = -100
    notes.tick()
    return notes.ack(tap_id)


def test_a_message_waits_until_claude_got_it(notes: Phone) -> None:
    hub = notes.hub
    text = "Skip the export.\nEt les accents : é 👍"
    assert send(notes, "message", project="notes", step="302", text=text) == ("waiting", None)
    [(tap_id, message)] = hub.messages.items()
    assert message["text"] == text
    hub.asking.add("d")
    asyncio.run(hub.deliver())
    assert later(notes, tap_id) == ("waiting", "Claude waits for a permission on the laptop")
    hub.asking.clear()
    assert hub.hook_took("d", "302", [tap_id])
    assert later(notes, tap_id) == ("done", None)


def test_a_message_refused_at_once_and_later(notes: Phone) -> None:
    hub = notes.hub
    result, why = send(notes, "message", project="notes", step="303", text="hi")
    assert (result, why) == ("refused", "step 303: no chat yet, start the step first")
    result, why = send(notes, "message", project="notes", step="300", text="hi")
    assert result == "refused" and "manual step" in why
    result, why = send(notes, "message", project="notes", step="302", text=" ")
    assert result == "refused" and "write something" in why
    assert send(notes, "message", project="notes", step="302", text="hi") == ("waiting", None)
    tap_id = next(iter(hub.messages))
    hub.entry("notes", "302").step.state = State.approved
    asyncio.run(hub.deliver())
    assert later(notes, tap_id) == ("refused", "step 302: approved before Claude got it")


def test_a_message_begun_when_hubd_stopped_is_there_once(
    notes: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = phone_inbox.Inbox._act

    async def act(inbox: phone_inbox.Inbox, what: phone_inbox.Tap, found: list) -> None:
        await real(inbox, what, found)
        raise KeyboardInterrupt

    monkeypatch.setattr(phone_inbox.Inbox, "_act", act)
    with pytest.raises(KeyboardInterrupt):
        send(notes, "message", project="notes", step="302", text="hi")
    monkeypatch.setattr(phone_inbox.Inbox, "_act", real)
    [tap_id] = notes.hub.messages
    notes.hub.tapped = True
    assert later(notes, tap_id) == ("waiting", None)
    assert len(notes.hub.messages) == 1


def sets(notes: Phone, choice: object, ago: timedelta = timedelta()) -> tuple[str, str | None]:
    made = test_phone.NOW.astimezone() - ago
    return send(notes, "profile", choice=choice, made_at=made.isoformat())


def test_profile(notes: Phone) -> None:
    assert sets(notes, "away") == ("done", None)
    assert notes.hub.profile_view()["choice"] == "away"
    assert written(notes.hub)["profile"] == {"choice": "away", "now": "away"}  # with its ack
    assert sets(notes, "auto") == ("done", None)
    assert written(notes.hub)["profile"] == {"choice": "auto", "now": "laptop"}


@pytest.mark.parametrize("choice", ["night", "Away", "", None, 1, ["away"]])
def test_profile_an_unknown_word_is_refused(notes: Phone, choice: object) -> None:
    assert sets(notes, choice) == ("refused", "`choice` has a wrong value")
    assert notes.hub.choice == "auto"


def test_profile_an_old_tap_is_refused(notes: Phone) -> None:
    assert sets(notes, "away", timedelta(days=8)) == ("refused", "older than 7 days")
    notes.hub.choose("laptop")  # on the laptop, while the phone had no network
    why = "Laptop was chosen after this tap"
    assert sets(notes, "away", timedelta(hours=9)) == ("refused", why)
    assert notes.hub.choice == "laptop"


def test_profile_with_a_wrong_signature_is_dropped(notes: Phone) -> None:
    tap = {"version": 1, "id": ID, "made_at": test_phone.NOW.astimezone().isoformat()}
    write(notes.folder, tap | {"action": "profile", "choice": "away"}, key="0" * 20)
    notes.hub.tapped = True
    notes.tick()
    assert notes.waiting() == [] and ID not in written(notes.hub)["acks"]
    assert notes.hub.choice == "auto"


@pytest.mark.parametrize("when", ["before", "after"])
def test_profile_killed_in_the_middle(notes: Phone, monkeypatch, when: str) -> None:
    choose = notes.hub.choose

    def killed(*args: object) -> None:
        if when == "after":
            choose(*args)
        raise Killed

    monkeypatch.setattr(notes.hub, "choose", killed)
    with pytest.raises(Killed):
        sets(notes, "away")
    [name] = notes.waiting()
    notes.restart()
    notes.hub.now = lambda: test_phone.NOW
    notes.hub.tapped = True
    notes.tick()
    assert notes.ack(name.removesuffix(".json")) == ("done", None)
    assert notes.hub.choice == "away"
