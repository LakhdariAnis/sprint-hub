"""`phone/chats/` as hubd writes it. The format itself: `test_phone_format.py`."""

import asyncio
import json
import os
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import test_transcript_said
from fastapi.testclient import TestClient
from test_phone import Clock, by, wait, written
from test_phone import hub as hub  # the fixture
from test_phone_format import is_moment
from test_transcript_said import claude, me, result, tool

from hubd import phone_chats
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.messages import for_claude
from hubd.model import State
from hubd.settings import Current, Settings

LAST = {"301": "b", "302": "d"}  # step -> the session of its last run, in `test_phone.FILES`


@pytest.fixture
def sessions(tmp_path: Path) -> Path:
    folder = tmp_path / "claude"
    (folder / "-repo").mkdir(parents=True)
    return folder


@pytest.fixture
def clock(hub: Hub, sessions: Path) -> Clock:
    clock = Clock(hub)
    clock.writer.chats = phone_chats.ChatFiles(hub, sessions)
    return clock


def say(sessions: Path, session: str, text: str, folder: str = "-repo") -> Path:
    path = sessions / folder / f"{session}.jsonl"
    path.parent.mkdir(exist_ok=True)
    with path.open("a") as f:
        f.write(text)
    return path


def file(hub: Hub, step: str, project: str = "notes") -> Path:
    return hub.vault / "phone" / "chats" / project / f"{step}.json"


def chat(hub: Hub, step: str) -> dict:
    return json.loads(file(hub, step).read_text())


def texts(hub: Hub, step: str) -> list[str]:
    return [m["text"] for m in chat(hub, step)["messages"]]


def test_the_file_has_the_format_of_the_example(clock: Clock, hub: Hub, sessions: Path) -> None:
    example = Path(__file__).parent / "fixtures/phone/chats/notes/301.json"
    say(sessions, "d", me("Go") + tool("Bash", command="ls") + result("x") + claude("Done, ü."))
    clock.run(1)
    got, want = chat(hub, "302"), json.loads(example.read_text())
    assert got.keys() == want.keys()
    assert got["messages"][0].keys() == want["messages"][0].keys()
    assert (got["version"], got["project"], got["step"]) == (1, "notes", "302")
    assert (got["readable"], got["cut"]) == (True, False)
    assert is_moment(got["written_at"])
    assert [(m["from"], m["text"]) for m in got["messages"]] == [
        ("me", "Go"),
        ("work", "1 command"),
        ("claude", "Done, ü."),
    ]


def test_the_state_points_at_it(clock: Clock, hub: Hub, sessions: Path) -> None:
    clock.run(10)
    hub.entry("notes", "302").step.runs[-1].session = "new"
    say(sessions, "d", claude("Hi"))
    clock.run(10)
    steps = written(hub)["steps"]
    assert by(steps, step="302")["chat"] == "phone/chats/notes/302.json"
    assert by(steps, step="303")["chat"] is None  # no run


def test_which_steps_have_one(clock: Clock, hub: Hub, sessions: Path) -> None:
    for session in "abcdj":
        say(sessions, session, claude(f"chat {session}"))
    clock.run(1)
    found = sorted((hub.vault / "phone" / "chats").rglob("*"))
    # not the internship's; a project gets its folder before its first chat
    empty = [p.name for p in found if p.is_dir() and not any(p.iterdir())]
    assert [p.name for p in found if p.name not in empty] == ["notes", "301.json", "302.json"]
    assert set(empty) == {
        p for p, s in hub.index.projects.items() if not s.archived and s.type != "internship"
    } - {"notes"}
    assert {s: texts(hub, s) for s in LAST} == {"301": ["chat b"], "302": ["chat d"]}


def test_it_goes_when_the_step_is_approved(clock: Clock, hub: Hub, sessions: Path) -> None:
    for session in LAST.values():
        say(sessions, session, claude("Hi"))
    clock.run(10)
    hub.entry("notes", "301").step.state = State.approved
    clock.run(5)
    assert not file(hub, "301").exists()
    assert file(hub, "302").exists()
    hub.entry("notes", "302").step.state = State.approved
    clock.run(10)
    # Syncthing does not watch a folder that was removed and made again: it stays (1305).
    folder = hub.vault / "phone" / "chats" / "notes"
    assert folder.is_dir() and list(folder.iterdir()) == []
    assert not [s for s in written(hub)["steps"] if s["chat"]]


def test_a_growing_file_is_written_every_5_seconds_at_most(
    clock: Clock, hub: Hub, sessions: Path
) -> None:
    writes: list[float] = []
    write = clock.writer.chats._write
    clock.writer.chats._write = lambda *a: (writes.append(clock.t), write(*a))
    hub.entry("notes", "301").step.state = State.approved
    for n in range(20):
        say(sessions, "d", claude(f"line {n}"))
        clock.run(1)
    assert len(writes) == 4
    assert min(b - a for a, b in zip(writes, writes[1:], strict=False)) >= 5
    clock.run(5)
    assert texts(hub, "302")[-1] == "line 19"
    writes.clear()
    say(sessions, "d", result("nothing to show"))
    clock.run(20)
    assert writes == []


def test_a_restarted_hubd_does_not_write_the_same_again(
    clock: Clock, hub: Hub, sessions: Path
) -> None:
    say(sessions, "d", claude("Hi"))
    clock.run(1)
    before = file(hub, "302").stat().st_ino
    again = Clock(hub)
    again.writer.chats = phone_chats.ChatFiles(hub, sessions)
    again.run(1)
    assert file(hub, "302").stat().st_ino == before
    say(sessions, "d", claude("More"))
    again.run(5)
    assert texts(hub, "302") == ["Hi", "More"]


def test_a_missing_or_unknown_file_is_not_readable(clock: Clock, hub: Hub, sessions: Path) -> None:
    say(sessions, "d", '{"kind":"a new shape"}\nnot json\n')
    clock.run(1)
    for step in LAST:
        got = chat(hub, step)
        assert (got["readable"], got["cut"], got["messages"]) == (False, False, [])
    assert chat(hub, "301")["why"] == phone_chats.NO_FILE
    assert chat(hub, "302")["why"] == phone_chats.UNKNOWN
    say(sessions, "b", claude("There"))
    clock.run(5)
    assert texts(hub, "301") == ["There"]
    assert chat(hub, "301")["why"] is None


def test_a_chat_that_waits_for_the_account_says_so_at_once(
    clock: Clock, hub: Hub, sessions: Path
) -> None:
    entry = hub.entry("notes", "302")
    entry.step.state, entry.run_gone = State.doing, False
    entry.step.runs[-1].started = hub.now()
    lacks = {"trust": "personal account: does not trust it", "hooks": "personal account: no hook"}
    hub.runner.lacks = {"hooks": lacks["hooks"]}
    asyncio.run(hub.check_accounts())
    clock.run(1)
    assert not file(hub, "302").exists()  # without hooks Claude starts: its file may still come
    hub.runner.lacks = lacks
    asyncio.run(hub.check_accounts())
    clock.run(10)
    got = chat(hub, "302")
    assert (got["readable"], got["why"]) == (False, lacks["trust"])
    need = by(written(hub)["needs"], kind="account", step="302")
    assert (need["project"], need["text"]) == ("notes", ". ".join(lacks.values()))
    hub.runner.lacks = {}  # Anis said yes, Claude goes on
    asyncio.run(hub.check_accounts())
    say(sessions, "d", claude("Hi"))
    clock.run(10)
    assert (chat(hub, "302")["why"], texts(hub, "302")) == (None, ["Hi"])
    assert not [n for n in written(hub)["needs"] if n["kind"] == "account"]


def test_a_run_that_just_started_has_no_file_yet(clock: Clock, hub: Hub, sessions: Path) -> None:
    run = hub.entry("notes", "302").step.runs[-1]
    run.started = hub.now()
    clock.run(1)
    assert not file(hub, "302").exists()
    say(sessions, "d", claude("Hi"))
    clock.run(5)
    assert texts(hub, "302") == ["Hi"]


def test_a_file_hubd_may_not_read_does_not_stop_the_others(
    clock: Clock, hub: Hub, sessions: Path
) -> None:
    say(sessions, "b", claude("Hi"))
    (sessions / "-repo" / "d.jsonl").mkdir()
    clock.run(1)
    assert not chat(hub, "302")["readable"]
    assert chat(hub, "302")["why"] == phone_chats.NOT_READ
    assert texts(hub, "301") == ["Hi"]


def test_a_resumed_chat_goes_on_also_in_another_folder(
    clock: Clock, hub: Hub, sessions: Path
) -> None:
    old = say(sessions, "d", claude("One"))
    clock.run(1)
    step = hub.entry("notes", "302").step
    step.runs = [*step.runs, step.runs[-1].model_copy()]  # reopened: the same session
    say(sessions, "d", me("Go on") + claude("Two"))
    clock.run(5)
    assert texts(hub, "302") == ["One", "Go on", "Two"]
    os.utime(old, (1, 1))
    say(sessions, "d", claude("One") + claude("Three"), folder="-tree")
    clock.run(5)
    assert texts(hub, "302") == ["One", "Three"]
    step.runs = [*step.runs, step.runs[-1].model_copy(update={"session": "e"})]  # a new chat
    say(sessions, "e", claude("New"))
    clock.run(5)
    assert texts(hub, "302") == ["New"]


def test_50_messages_and_100_kb(clock: Clock, hub: Hub, sessions: Path) -> None:
    say(sessions, "d", "".join(claude(f"{n}") for n in range(60)))
    say(sessions, "b", "".join(claude(f"{n} " + "ü" * 9_000) for n in range(20)))
    clock.run(1)
    assert texts(hub, "302") == [str(n) for n in range(10, 60)]
    assert chat(hub, "302")["cut"]
    assert 80_000 < file(hub, "301").stat().st_size <= 100_000
    assert [t.split()[0] for t in texts(hub, "301")] == ["15", "16", "17", "18", "19"]
    assert chat(hub, "301")["cut"]


def test_half_an_emoji_is_written(clock: Clock, hub: Hub, sessions: Path) -> None:
    say(sessions, "d", claude("half").replace("half", "half \\ud83d"))
    clock.run(1)
    assert texts(hub, "302") == ["half ?"]


def test_links_and_odd_ids_never_lead_out_of_the_folder(
    clock: Clock, hub: Hub, sessions: Path, tmp_path: Path
) -> None:
    say(sessions, "d", claude("Hi"))
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "a.json").write_text("{}")
    chats = hub.vault / "phone" / "chats"
    chats.mkdir(parents=True)
    (chats / "notes").symlink_to(mine)
    clock.run(5)
    assert [p.name for p in mine.iterdir()] == ["a.json"]
    (chats / "notes").unlink()
    hub.entry("notes", "302").step.step = "../../302"
    clock.run(5)
    assert not (hub.vault / "302.json").exists()


def test_an_error_is_logged_once_and_written_later(
    clock: Clock, hub: Hub, sessions: Path, caplog: pytest.LogCaptureFixture
) -> None:
    say(sessions, "d", claude("Hi"))
    write, clock.writer.chats._write = clock.writer.chats._write, lambda *_: 1 / 0
    clock.run(20)
    assert len(caplog.records) == 1
    assert written(hub)  # the state file goes on
    clock.writer.chats._write = write
    clock.run(5)
    assert texts(hub, "302") == ["Hi"]


def test_no_sessions_folder_given_no_chats(hub: Hub) -> None:
    Clock(hub).run(10)  # as demo and tests: they never read Claude's real files
    assert not (hub.vault / "phone" / "chats").exists()


def slowest(client: TestClient, until: Callable[[], bool]) -> float:
    """The longest `/now` took, asked again and again until `until`."""
    worst, end = 0.0, time.monotonic() + 30
    while not until():
        assert time.monotonic() < end
        begin = time.perf_counter()
        assert client.get("/now").status_code == 200
        worst = max(worst, time.perf_counter() - begin)
    return worst


def test_a_50_mb_session_file_does_not_slow_now(
    hub: Hub, sessions: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn = claude("Working on it. " * 20) + tool("Write", file_path="a", content="x\n" * 20_000)
    turn += result("y" * 200_000)
    say(sessions, "d", turn * (50_000_000 // len(turn) + 1) + claude("The end"))
    monkeypatch.setattr(phone_chats, "EVERY", 0.2)
    app = create_app(hub, current=Current(Settings(phone=True)), sessions=sessions)
    with TestClient(app) as client:
        # the first read of all of it, then a line at a time
        worst = slowest(client, lambda: file(hub, "302").exists())
        assert texts(hub, "302")[-1] == "The end"
        say(sessions, "d", claude("One more"))
        worst = max(worst, slowest(client, lambda: texts(hub, "302")[-1] == "One more"))
    print(f"slowest /now: {worst * 1000:.0f} ms")
    assert worst < 0.5


def test_hubd_writes_them_only_with_the_setting(hub: Hub, sessions: Path) -> None:
    say(sessions, "d", claude("Hi"))
    with TestClient(create_app(hub, sessions=sessions)):
        time.sleep(0.2)
    assert not file(hub, "302").exists()
    with TestClient(create_app(hub, current=Current(Settings(phone=True)), sessions=sessions)):
        wait(file(hub, "302").exists)


def got(hub: Hub, message_id: str, text: str, at: str, session: str = "d") -> None:
    hub.messages[message_id] = {
        "id": message_id,
        "project": "notes",
        "step": "302",
        "text": text,
        "at": at,
        "state": "got",
        "reason": None,
        "session": session,
        "ended": at,
        "reply": None,
    }


def test_a_message_through_hubd_is_there_once(clock: Clock, hub: Hub, sessions: Path) -> None:
    """Claude's file has it in another shape for each way it went: hubd's own list is used."""
    moment = datetime.fromisoformat(test_transcript_said.AT).astimezone().replace(tzinfo=None)
    tap = "20261222T133110Z-c4d5e6f7"
    got(hub, tap, "Use dates", (moment - timedelta(seconds=2)).isoformat())
    got(hub, "feed", "From the laptop", moment.isoformat())
    got(hub, "old", "To another chat", moment.isoformat(), session="c")
    say(sessions, "d", me(for_claude(["Use dates"])) + claude("Done."))
    clock.run(1)
    messages = chat(hub, "302")["messages"]
    assert [(m["from"], m["text"], m["action"]) for m in messages] == [
        ("me", "Use dates", tap),
        ("claude", "Done.", None),
        ("me", "From the laptop", None),
    ]
    say(sessions, "d", claude("x") * phone_chats.KEEP)
    clock.run(6)
    assert chat(hub, "302")["cut"] and len(chat(hub, "302")["messages"]) == phone_chats.KEEP
    assert "Use dates" not in texts(hub, "302")  # older than what is left
