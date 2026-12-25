"""The taps that open, answer and stop a chat without a step (1507), in a hubd that serves."""

import asyncio
import shutil
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_api_chats import until
from test_phone import written
from test_phone_format import KEY
from test_phone_inbox import Killed, write

from hubd import chatlog, daemon, phone, phone_chats
from hubd.api import create_app
from hubd.chats import Chat, Chats
from hubd.daemon import Hub
from hubd.phone_inbox import Inbox, chat_id
from hubd.runners.fake import FakeChat, FakeRunner
from hubd.settings import Current, Settings
from hubd.states import InvalidTransition

DONE = ("done", None)
NEW = {"project": None, "place": None, "model": None, "effort": None, "pictures": []}


class App:
    """The phone, and a hubd that serves until `close`. `delay`: seconds between Claude's words."""

    def __init__(self, vault: Path, tmp_path: Path) -> None:
        self.vault, self.tmp, self.n = vault, tmp_path, 0
        self.key, self.sessions = tmp_path / "phone.key", tmp_path / "claude"
        self.key.write_text(KEY["key"])
        self.settings = Settings(phone=True, places={"personal": str(vault / "general")})
        (vault / "general").mkdir(exist_ok=True)
        self.serve()

    def serve(self) -> None:
        state = self.tmp / "state" / "bulk.json"
        self.hub = Hub(self.vault, lambda ended: FakeRunner(ended), Recorder(), state=state)
        self.client = TestClient(
            create_app(
                self.hub,
                current=Current(self.settings),
                chat=lambda on: FakeChat(on, delay=0.01, sessions=self.sessions),
                phone_key=self.key,
                sessions=self.sessions,
            )
        )
        self.client.__enter__()
        until((self.vault / "phone" / "state.json").exists)
        self.chats: Chats = self.client.app.state.chats  # type: ignore[attr-defined]

    def close(self) -> None:
        self.client.__exit__(None, None, None)

    def restart(self) -> None:
        self.close()
        self.serve()

    def put(self, action: str, ago: float = 0, **fields: object) -> str:
        """The app writes a tap made `ago` minutes ago."""
        self.n += 1
        now = datetime.now().astimezone() - timedelta(minutes=ago)
        tap_id = f"20261224T100000Z-{self.n:08x}"
        tap = {"version": 1, "id": tap_id, "made_at": now.isoformat(), "action": action}
        self.arrives(tap_id, write(self.tmp / "app", tap | fields, tap_id).read_text())
        return tap_id

    def arrives(self, tap_id: str, text: str) -> Path:
        """Renamed into the inbox, as the app and Syncthing do: hubd never reads half a file."""
        (self.vault / "phone" / "inbox").mkdir(parents=True, exist_ok=True)
        path = self.vault / "phone" / "inbox" / f"{tap_id}.json"
        path.with_suffix(".tmp").write_text(text)
        path.with_suffix(".tmp").rename(path)
        self.hub.tapped = True
        return path

    def ack(self, tap_id: str) -> tuple[str, str | None]:
        until(lambda: tap_id in written(self.hub)["acks"])
        ack = written(self.hub)["acks"][tap_id]
        return ack["result"], ack["reason"]

    def tap(self, action: str, **fields: object) -> tuple[str, str | None]:
        return self.ack(self.put(action, **fields))

    def new(self, text: str, **where: object) -> Chat:
        """A new chat, opened with a tap."""
        tap_id = self.put("new_chat", **NEW | where | {"text": text})
        assert self.ack(tap_id) == DONE
        return self.chats.get(chat_id(tap_id))

    def say(self, chat: Chat, text: str) -> tuple[str, str | None]:
        return self.tap("chat_message", chat=chat.id, text=text, pictures=[])


@pytest.fixture
def app(vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[App]:
    monkeypatch.setattr(phone, "TICK", 0.01)
    monkeypatch.setattr(phone, "EVERY", 0.05)
    monkeypatch.setattr(phone_chats, "EVERY", 0.05)
    app = App(vault, tmp_path)
    yield app
    app.close()


def said(chat: Chat) -> list[str]:
    return [t["text"] for t in chat.turns]


def test_open_answer_stop_close_and_open_again(app: App) -> None:
    chat = app.new("What is left?", project="demo")
    assert (chat.project, chat.place, chat.cwd) == ("demo", None, app.hub.repo("demo"))
    assert (chat.model, chat.effort) == ("sonnet", "medium")
    assert "README" in chat.system or "sprint" in chat.system  # told as one opened on the PC
    until(lambda: not chat.busy)
    assert app.say(chat, "stall it") == DONE
    until(lambda: chat.turns[-1]["events"])
    assert app.tap("stop_chat", chat=chat.id) == DONE
    assert chat.turns[-1]["events"][-1]["kind"] == "stopped" and not app.chats.live(chat.id)
    assert app.tap("stop_chat", chat=chat.id) == ("refused", "Claude does not run in this chat")
    app.client.patch(f"/chats/{chat.id}", json={"open": False})  # `x` on the PC
    assert app.say(chat, "Go on") == DONE
    until(lambda: not chat.busy)
    assert said(chat) == ["What is left?", "stall it", "Go on"]
    [listed] = app.client.get("/chats").json()  # the PC's list
    assert (listed["id"], listed["title"], listed["open"]) == (chat.id, "What is left?", True)


def test_a_page_that_shows_the_chat_is_told_of_the_message(app: App) -> None:
    chat = app.new("Hi", place="personal")
    until(lambda: not chat.busy)
    events: list[dict] = []
    emit = app.chats.emit
    app.chats.emit = lambda e: (events.append(e), emit(e))
    app.client.post(f"/chats/{chat.id}/message", json={"text": "From the page"})
    until(lambda: not chat.busy)
    assert "sent" not in [e.get("kind") for e in events]  # that page has it already
    events.clear()
    assert app.say(chat, "From the phone") == DONE
    until(lambda: not chat.busy)
    of_chat = [e for e in events if e["type"] == "chat"]
    assert of_chat[0] == {"type": "chat", "id": chat.id, "kind": "sent", "text": "From the phone"}
    assert of_chat[1]["kind"] == "text"


def test_a_chat_in_a_general_folder(app: App) -> None:
    chat = app.new("run ls", place="personal", model="opus", effort="high")
    assert (chat.project, chat.cwd) == (None, app.vault / "general")
    assert (chat.model, chat.effort) == ("opus", "high")
    until(lambda: chat.asking)  # a command asks
    assert app.tap("stop_chat", chat=chat.id) == DONE
    app.restart()
    assert app.say(chat, "And now?") == DONE
    again = app.chats.get(chat.id)
    assert (again.cwd, again.place, again.scratch) == (chat.cwd, "personal", False)


def test_the_model_of_a_chat_is_changed(app: App) -> None:
    chat = app.new("stall", place="personal")
    change = {"chat": chat.id, "model": "opus", "effort": "high"}
    assert app.tap("chat_model", **change)[0] == "refused"  # Claude answers
    assert app.tap("stop_chat", chat=chat.id) == DONE
    assert app.tap("chat_model", **change) == DONE
    assert (chat.model, chat.effort) == ("opus", "high")
    app.restart()
    assert app.chats.get(chat.id).model == "opus"


def test_where_no_chat_can_be_opened(app: App) -> None:
    for name, lines in {
        "jobs": "type: internship\npath: general",
        "old": "repo: demo-repo\narchived: true",
        "gone": "repo: gone-repo",
        "bare": "",
    }.items():
        path = app.vault / "projects" / name / "project.md"
        path.parent.mkdir()
        path.write_text(f"---\nname: {name}\nmodel: sonnet\nmerge: manual\n{lines}\n---\n")
    app.restart()
    for where, why in (
        ({"project": "nope"}, "no project nope"),
        ({"project": "jobs"}, "the chats of jobs stay on the laptop"),
        ({"project": "old"}, "project old is archived"),
        ({"project": "gone"}, "project gone has no repo on the laptop"),
        ({"project": "bare"}, "project bare has no repo on the laptop"),
        ({"place": "work"}, "no place work: the places are in hub.toml on the laptop"),
        ({"place": "../general"}, "no place ../general: the places are in"),
    ):
        result, said = app.tap("new_chat", **NEW | where | {"text": "Hi"})
        assert result == "refused" and said.startswith(why)
    chat = app.new("Hi", place="personal")
    shutil.rmtree(app.vault / "general")
    why = "the folder of personal is not on the laptop any more"
    assert app.tap("new_chat", **NEW | {"place": "personal", "text": "Hi"}) == ("refused", why)
    why = "the folder of this chat is not on the laptop any more"
    assert app.say(chat, "Still there?") == ("refused", why)
    assert list(app.chats.chats) == [chat.id]


def test_a_chat_of_the_internship_project_takes_nothing_from_the_phone(app: App) -> None:
    chat = app.new("Hi", project="demo")
    project = app.vault / "projects" / "demo" / "project.md"
    project.write_text(project.read_text().replace("---\n", "---\ntype: internship\n", 1))
    until(lambda: app.hub.index.projects["demo"].type == "internship")
    for action, fields in (
        ("chat_message", {"text": "Hello", "pictures": []}),
        ("stop_chat", {}),
    ):
        result, why = app.tap(action, chat=chat.id, **fields)
        assert result == "refused" and "stay on the laptop" in why
    assert app.tap("stop_chat", chat="nope") == ("refused", "no chat nope")
    assert said(chat) == ["Hi"]


def test_the_same_tap_twice_makes_one_chat(app: App) -> None:
    tap_id = app.put("new_chat", **NEW | {"project": "demo", "text": "Once"})
    text = (app.tmp / "app" / f"{tap_id}.json").read_text()
    assert app.ack(tap_id) == DONE
    file = app.arrives(tap_id, text)  # Syncthing brings it back
    until(lambda: not file.exists())
    app.restart()
    app.arrives(tap_id, text)
    until(lambda: not file.exists())
    [entry] = chatlog.load(chatlog.path_of(app.vault, "demo"))
    assert entry.id == chat_id(tap_id)


def test_a_late_message_arrives_and_a_late_chat_does_not(app: App) -> None:
    chat = app.new("Hi", place="personal")
    late = {"chat": chat.id, "text": "Late", "pictures": []}
    assert app.ack(app.put("chat_message", ago=300, **late)) == DONE
    assert said(chat) == ["Hi", "Late"]
    for action, fields in (
        ("new_chat", NEW | {"place": "personal", "text": "Late"}),
        ("stop_chat", {"chat": chat.id}),
    ):
        result, why = app.ack(app.put(action, ago=31, **fields))
        assert result == "refused" and "older than 30 minutes" in why


def test_a_fourth_chat_takes_the_place_of_an_idle_one(app: App) -> None:
    """On the PC he stops one himself. From the phone he cannot see which to stop."""
    first, *others = [app.new(f"Chat {n}", place="personal") for n in range(3)]
    for chat in (first, *others):
        until(lambda chat=chat: not chat.busy)
    fourth = app.new("stall", place="personal")
    assert not app.chats.live(first.id) and app.chats.live(fourth.id)
    for chat in others:
        assert app.say(chat, "stall") == DONE
    # All three work: the fourth opens all the same.
    assert app.say(first, "Me too") == DONE
    assert said(first) == ["Chat 0", "Me too"] and len(app.chats.runner.chats) == 4


def test_claude_that_does_not_start_is_refused(app: App, monkeypatch) -> None:
    async def fails(chat_id: str, *_: object) -> None:
        await app.chats.on_event(chat_id, {"type": "error", "message": "claude did not start"})

    monkeypatch.setattr(app.chats.runner, "open", fails)
    result, why = app.tap("new_chat", **NEW | {"place": "personal", "text": "Hi"})
    assert result == "refused" and why.startswith("Claude did not start")


@pytest.mark.parametrize("sent", [False, True])
def test_hubd_is_killed_in_the_middle(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: bool
) -> None:
    """Before the message went to Claude it is done again, after that it is not."""
    (vault / "general").mkdir()
    places = {"personal": str(vault / "general")}
    now = datetime.now().astimezone().isoformat()
    for n, action, fields in (
        (1, "new_chat", NEW | {"place": "personal"}),
        (2, "chat_message", {"chat": chat_id("20261224T100000Z-00000001"), "pictures": []}),
    ):
        tap_id = f"20261224T100000Z-{n:08x}"
        tap = {"version": 1, "id": tap_id, "made_at": now, "action": action, "text": f"Say {n}"}
        file = write(vault / "phone" / "inbox", tap | fields, tap_id)
        got: list[str] = []

        class Claude(FakeChat):
            dies = True

            async def send(self, chat_id: str, text: str, got: list[str] = got) -> None:
                if self.dies and not sent:
                    raise Killed
                got.append(text)
                if self.dies:
                    raise Killed

        def hubd(claude: type[FakeChat] = Claude) -> Inbox:
            hub = Hub(vault, lambda ended: FakeRunner(ended), Recorder())
            hub.limits = Settings(places=places)
            chats = Chats(claude, hub.emit, vault, hub.context)
            chats.restore({}, places)
            return Inbox(hub, tmp_path / "phone.json", lambda _: None, chats)

        with monkeypatch.context() as m:
            if not sent:  # killed before the chat was saved, which is right before it is sent
                m.setattr(Chats, "_save", lambda *_: (_ for _ in ()).throw(Killed))
            with pytest.raises(Killed):
                asyncio.run(hubd().read(KEY["key"]))
        monkeypatch.setattr(Claude, "dies", False)
        inbox = hubd()
        assert asyncio.run(inbox.read(KEY["key"])) == [file]
        assert inbox.acks()[tap_id]["result"] == "done"
        assert got == [f"Say {n}"]
        file.unlink()
        time.sleep(1.1)  # hubd looks at the second a chat was last written to


PROJECT = {"kind": "personal", "pictures": []}


def test_a_new_project(app: App) -> None:
    (app.vault / "home" / "Projects" / "old").mkdir(parents=True)
    tap = {**PROJECT, "name": "Été 2027 ", "text": "It plans a trip."}
    tap_id = app.put("new_project", **tap)
    assert app.ack(tap_id) == DONE
    chat, repo = app.chats.get(chat_id(tap_id)), app.vault / "home" / "Projects" / "ete-2027"
    assert (chat.project, chat.cwd, chat.model, chat.effort) == (
        "ete-2027", repo, "sonnet", "medium",
    )  # fmt: skip
    assert "made this project just now" in chat.system
    until(lambda: not chat.busy)
    assert said(chat) == ["It plans a trip."] and chat.turns[0]["events"]
    until(lambda: written(app.hub)["chats"] and written(app.hub)["chats"][0]["file"])
    state = written(app.hub)
    [project] = [p for p in state["projects"] if p["id"] == "ete-2027"]
    assert (project["name"], project["new_chat"]) == ("Été 2027", True)
    [listed] = state["chats"]
    assert (listed["project"], listed["action"]) == ("ete-2027", tap_id)
    assert app.say(chat, "Start with the map.") == DONE
    before = sorted(repo.parent.rglob("*"))
    for name in ("ete 2027", "Old", "Demo"):
        result, why = app.tap("new_project", **PROJECT, name=name, text="Again")
        assert result == "refused" and why.startswith("there is already a ")
    result, why = app.tap("new_project", **PROJECT, name="../x", text="Out")
    assert (result, why) == ("refused", "`name` has a wrong value")
    assert sorted(repo.parent.rglob("*")) == before


@pytest.mark.parametrize(
    ("breaks", "why"),
    [
        (
            "git",
            "git init: no space. Made: the folder ~/Work/trip."
            " Not made: its git, the project in Sprint Hub, the chat.",
        ),
        (
            "claude",
            "Claude did not start: the chat on the laptop says why."
            " Made: the folder ~/Work/trip, its git, the project in Sprint Hub, the chat."
            " Write to Claude on the project's page.",
        ),
    ],
)
def test_a_new_project_that_fails_after_its_folder(
    app: App, monkeypatch: pytest.MonkeyPatch, breaks: str, why: str
) -> None:
    def no_git(*_: object) -> str:
        raise InvalidTransition("git init: no space")

    async def no_claude(chat_id: str, *_: object) -> None:
        await app.chats.on_event(chat_id, {"type": "error", "message": "claude did not start"})

    if breaks == "git":
        monkeypatch.setattr(daemon, "_git", no_git)
    else:
        monkeypatch.setattr(app.chats.runner, "open", no_claude)
    tap = {"name": "Trip", "kind": "work", "text": "It plans.", "pictures": []}
    assert app.tap("new_project", **tap) == ("refused", why)
    assert (app.vault / "home" / "Work" / "trip").is_dir()
    assert app.tap("new_project", **tap)[1].startswith("there is already a ")


def test_hubd_is_killed_while_it_makes_a_project(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tap_id = "20261224T100000Z-00000001"
    now = datetime.now().astimezone().isoformat()
    tap = {"version": 1, "id": tap_id, "made_at": now, "action": "new_project", "name": "Trip"}
    write(vault / "phone" / "inbox", tap | PROJECT | {"text": "It plans."}, tap_id)

    def hubd() -> Inbox:
        hub = Hub(vault, lambda ended: FakeRunner(ended), Recorder())
        chats = Chats(FakeChat, hub.emit, vault, hub.context)
        chats.restore({p: hub.repo(p) for p in hub.index.projects}, {})
        return Inbox(hub, tmp_path / "phone.json", lambda _: None, chats)

    with monkeypatch.context() as m:
        m.setattr(Chats, "open", lambda *_, **__: (_ for _ in ()).throw(Killed))
        with pytest.raises(Killed):
            asyncio.run(hubd().read(KEY["key"]))
    inbox = hubd()
    asyncio.run(inbox.read(KEY["key"]))
    assert inbox.acks()[tap_id]["reason"] == (
        "hubd stopped in the middle. Made: the folder ~/Projects/trip, its git, the project in"
        " Sprint Hub. Not made: the chat. Write to Claude on the project's page."
    )


def test_a_new_chat_in_a_folder_of_the_pc(
    app: App, tmp_path_factory: pytest.TempPathFactory
) -> None:
    home = tmp_path_factory.mktemp("me")  # beside the vault, not in it
    (home / "Work" / "website").mkdir(parents=True)
    (home / ".ssh").mkdir()
    app.hub.home = home
    result, said = app.tap("new_chat", **NEW | {"folder": "~/.ssh", "text": "Hi"})
    assert result == "refused" and "keys or settings" in said
    tap = app.put("new_chat", **NEW | {"folder": "~/Work/website", "text": "Hi"})
    assert app.ack(tap) == DONE
    [chat] = app.chats.chats.values()
    assert (chat.project, chat.place, chat.folder) == (None, None, str(home / "Work" / "website"))
    until(lambda: written(app.hub)["folders"] == ["~/Work/website"])
    assert written(app.hub)["chats"][0]["folder"] == "~/Work/website"
