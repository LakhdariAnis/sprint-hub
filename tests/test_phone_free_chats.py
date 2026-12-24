"""The chats without a step in the phone's files (1507): `state.json` and `phone/free-chats/`."""

import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from test_api_chats import until
from test_phone import by, written
from test_phone_chat_taps import DONE, NEW, App
from test_phone_chat_taps import app as app  # the fixture
from test_phone_format import fits_together, has_every_field, is_free_chat
from test_transcript_said import claude, me

from hubd import phone, phone_chats
from hubd.chats import Chat
from hubd.phone_inbox import chat_id
from hubd.runners.fake import REPLY

FOLDER = Path("phone") / "free-chats"


def files(app: App) -> list[str]:
    return sorted(p.stem for p in (app.vault / FOLDER).glob("*.json"))


def file(app: App, chat: str) -> dict:
    path = app.vault / FOLDER / f"{chat}.json"
    until(path.exists)
    return json.loads(path.read_text())


def messages(app: App, chat: str) -> list[tuple[str, str, str | None]]:
    return [(m["from"], m["text"], m["action"]) for m in file(app, chat)["messages"]]


def listed(app: App, chat: str) -> dict | None:
    return next((c for c in written(app.hub)["chats"] if c["chat"] == chat), None)


def test_a_new_chat_becomes_the_real_one(app: App) -> None:
    assert (app.vault / FOLDER).is_dir()  # before the first chat: Syncthing watches it
    tap = app.put("new_chat", **NEW | {"project": "demo", "text": "What is left?"})
    assert app.ack(tap) == DONE
    chat = chat_id(tap)
    until(lambda: listed(app, chat) and listed(app, chat)["file"])
    until(lambda: len(messages(app, chat)) == 2)
    assert messages(app, chat) == [
        ("me", "What is left?", tap),
        ("claude", "".join(REPLY), None),
    ]
    is_free_chat(file(app, chat))
    until(lambda: listed(app, chat)["run"] is None)
    got = listed(app, chat)
    assert (got["project"], got["place"], got["title"]) == ("demo", None, "What is left?")
    assert (got["model"], got["effort"], got["open"]) == ("sonnet", "medium", True)
    assert (got["action"], got["error"], got["file"]) == (tap, None, str(FOLDER / f"{chat}.json"))
    state = written(app.hub)
    has_every_field(state)
    fits_together(state)
    assert state["places"] == ["personal"]
    assert {p["id"]: p["new_chat"] for p in state["projects"]}["demo"]


def test_what_he_wrote_on_the_pc_and_on_the_phone(app: App) -> None:
    chat = app.new("Hi", place="personal")
    until(lambda: not chat.busy)
    app.client.post(f"/chats/{chat.id}/message", json={"text": "yes"})
    until(lambda: not chat.busy)
    time.sleep(1.1)  # moments are in seconds
    tap = app.put("chat_message", chat=chat.id, text="stall", pictures=[])
    until(lambda: listed(app, chat.id)["run"] == "running")
    again = app.put("chat_message", chat=chat.id, text="yes", pictures=[])
    assert app.ack(again) == DONE

    def mine() -> list[tuple]:
        return [m[1:] for m in messages(app, chat.id) if m[0] == "me"]

    until(lambda: len(mine()) == 4)
    # The last one waits for its turn: Claude's own file does not have it yet.
    assert mine()[1:] == [("yes", None), ("stall", tap), ("yes", again)]
    app.tap("stop_chat", chat=chat.id)
    until(lambda: listed(app, chat.id)["run"] is None)
    app.restart()
    until(lambda: listed(app, chat.id))
    assert mine()[1:] == [("yes", None), ("stall", tap), ("yes", again)]


def test_a_command_that_waits_for_him(app: App) -> None:
    chat = app.new("run ls", place="personal")
    until(lambda: listed(app, chat.id)["run"] == "asks")


def test_claude_that_does_not_start_says_why_at_once(app: App, monkeypatch) -> None:
    chat = app.new("Hi", place="personal")
    until(lambda: not chat.busy)
    session = app.sessions / "-fake" / f"{chat.id}.jsonl"
    session.unlink()
    chat.turns[-1]["events"].append({"kind": "error", "message": "not logged in " * 50})
    app.hub.emit({"type": "chat"})
    until(lambda: not file(app, chat.id)["readable"])
    got = file(app, chat.id)
    is_free_chat(got)
    assert got["why"].startswith("not logged in") and len(got["why"]) == 300
    until(lambda: listed(app, chat.id)["error"] == got["why"])


def saved(app: App, n: int, days: float = 0, **more: object) -> Chat:
    """A chat in the vault's list, with 10 KB in Claude's file, last used `days` ago."""
    at = datetime.now() - timedelta(days=days, minutes=n)
    chat = Chat(f"{n:08x}-0000-4000-8000-000000000000", None, "opus", "medium", app.vault)
    chat.title, chat.saved, chat.stamp, chat.created = f"Chat {n} " + "ü" * 90, True, at, at
    for name, value in more.items():
        setattr(chat, name, value)
    app.chats.chats[chat.id] = chat
    path = app.sessions / "-fake" / f"{chat.id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((me("Go") + claude("ü" * 5_000)) * 40)
    return chat


def test_which_chats_the_phone_gets(app: App) -> None:
    there = [saved(app, 1), saved(app, 2, open=False), saved(app, 3, days=60)]
    there.append(saved(app, 4, project="demo"))
    saved(app, 5, days=8, open=False)
    saved(app, 6, saved=False)  # nothing was sent in it
    saved(app, 7, project="gone")
    app.hub.emit({"type": "chats"})
    until(lambda: len(files(app)) == 4)
    assert files(app) == sorted(c.id for c in there)
    until(lambda: len(written(app.hub)["chats"]) == 4)
    order = [there[n].id for n in (0, 1, 3, 2)]
    assert [c["chat"] for c in written(app.hub)["chats"]] == order
    there[1].stamp -= timedelta(days=8)
    until(lambda: len(files(app)) == 3)
    until(lambda: listed(app, there[1].id) is None)


def test_internship_chats_stay_off_the_phone(app: App) -> None:
    project = app.vault / "projects" / "demo" / "project.md"
    chat = app.new("Hi", project="demo")
    file(app, chat.id)
    project.write_text(project.read_text().replace("---\n", "---\ntype: internship\n", 1))
    until(lambda: files(app) == [] and listed(app, chat.id) is None)
    # `projects` can be from just before the change: the next write has it.
    until(lambda: not by(written(app.hub)["projects"], id="demo")["new_chat"])


def test_30_chats_stay_under_the_limits(app: App) -> None:
    for n in range(30):
        saved(app, n)
    app.hub.emit({"type": "chats"})
    until(lambda: len(files(app)) == phone_chats.MOST)
    until(lambda: sum(bool(c["file"]) for c in written(app.hub)["chats"]) == phone_chats.MOST)
    chats = written(app.hub)["chats"]
    assert [int(c["chat"][:8], 16) for c in chats] == list(range(20))  # the last used ones
    assert all(len(c["title"]) <= 80 for c in chats)
    sizes = [p.stat().st_size for p in (app.vault / FOLDER).glob("*.json")]
    assert 80_000 < min(sizes) and max(sizes) <= phone_chats.MAX_BYTES
    assert (app.vault / "phone" / "state.json").stat().st_size < phone.LIMIT
    share = len(json.dumps(chats, ensure_ascii=False).encode())
    assert share < 12_000


def test_a_full_state_file_leaves_out_the_oldest_chats(app: App, monkeypatch) -> None:
    for n in range(10):
        saved(app, n)
    app.hub.emit({"type": "chats"})
    until(lambda: sum(bool(c["file"]) for c in written(app.hub)["chats"]) == 10)
    path = app.vault / "phone" / "state.json"
    monkeypatch.setattr(phone, "LIMIT", path.stat().st_size - 1000)
    app.hub.entry("demo", "104").step.title = "Changed"
    app.hub.emit({"type": "reload"})
    until(lambda: path.stat().st_size < phone.LIMIT)
    left = written(app.hub)["chats"]
    assert [int(c["chat"][:8], 16) for c in left] == list(range(len(left)))
    assert 4 <= len(left) < 10


def test_a_link_in_its_place_is_not_followed(app: App, tmp_path: Path) -> None:
    app.close()
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "a.json").write_text("{}")
    (app.vault / FOLDER).rmdir()
    (app.vault / FOLDER).symlink_to(mine)
    app.serve()
    chat = app.new("Hi", place="personal")
    until(lambda: listed(app, chat.id))
    until(lambda: not chat.busy)
    assert [p.name for p in mine.iterdir()] == ["a.json"]
