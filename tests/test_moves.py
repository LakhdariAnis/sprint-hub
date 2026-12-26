"""hubd moves any chat to another Claude account (1706), with the fake runner and no `claude`."""

import asyncio
import shutil
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_api_chats import until

from hubd import chatlog, files, moves
from hubd.api import create_app
from hubd.carry import FakeFiles, Found
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.fake import FakeChat, FakeRunner
from hubd.settings import Current, Settings
from hubd.transcript import read_claude
from hubd.usage import FakeUsage, Limit
from hubd.vault import _load_step

NEW = {"model": "haiku", "effort": "low"}
DONE, GONE, CHANGES = "7b1e…a04", "3f2a…c91", "9c3d…e12"  # the sessions of 103, 102 and 104
TERMINAL = "0b1e5b7e-5b0c-4d57-9a54-1a5c8a2f0001"


class App:
    """A hubd that serves, until `close`; `kill` leaves its files as a power cut would."""

    def __init__(self, vault: Path, tmp_path: Path) -> None:
        self.vault, self.tmp = vault, tmp_path
        self.home = tmp_path.with_name(f"{tmp_path.name}-home")  # not in the vault
        self.home.mkdir()
        self.sessions, self.limits = tmp_path / "claude" / "projects", {}
        (vault / "demo-repo" / "sprint" / "103-ui.md").write_text(
            "# Step 103\n\n## Tasks\n- Show it\n"
        )
        self.files = FakeFiles(sessions=self.sessions)
        self.serve()

    def serve(self) -> None:
        self.events: list[dict] = []
        self.hub = Hub(
            self.vault,
            lambda ended: FakeRunner(ended, delay=0),
            Recorder(),
            state=self.tmp / "state" / "bulk.json",
            limits_of=FakeUsage(self.limits),
            home=self.home,
        )
        self.hub.runner.ended.update({DONE, GONE, CHANGES})
        for e in self.hub.index.steps:
            e.run_gone = e.step.state == State.doing
        emit = self.hub.emit
        self.hub.emit = lambda e: (self.events.append(e), emit(e))
        app = create_app(
            self.hub,
            current=Current(Settings()),
            chat=lambda on: FakeChat(on, delay=0.01, sessions=self.sessions),
            transcript=lambda i: read_claude(i, self.sessions),
            sessions=self.sessions,
            carrier=self.files,
        )
        self.chats, self.moves = app.state.chats, app.state.moves
        self.c = TestClient(app)
        self.c.__enter__()

    def close(self) -> None:
        self.c.__exit__(None, None, None)

    def restart(self) -> None:
        self.close()
        self.serve()

    def chat(self, said: str = "hi", **more: object) -> str:
        chat = self.c.post("/chats", json=NEW | more).json()["id"]
        self.say(chat, said)
        return chat

    def say(self, chat: str, text: str) -> None:
        assert self.c.post(f"/chats/{chat}/message", json={"text": text}).json() == {"ok": True}

    def idle(self, chat: str) -> dict:
        until(lambda: not self.c.get(f"/chats/{chat}").json()["busy"])
        return self.c.get(f"/chats/{chat}").json()

    def move(self, account: str, **what: str) -> dict:
        """Asked on the loop of hubd, as a route does."""
        return self.c.portal.call(lambda: self.moves.ask(account, **what))

    def over(self, move: dict) -> dict:
        until(lambda: self.moves.all[move["id"]]["ended"] is not None)
        return self.moves.all[move["id"]]

    def moved(self, account: str, **what: str) -> str:
        move = self.over(self.move(account, **what))
        assert (move["state"], move["reason"]) == ("done", None)
        return move["new"]

    def no(self, account: str, **what: str) -> str:
        with pytest.raises(Exception) as refused:
            self.move(account, **what)
        return str(refused.value)

    def step(self, step: str) -> dict:
        return self.c.get(f"/steps/demo/{step}").json()

    def saved(self, step: str):
        return _load_step(self.vault / "projects" / "demo" / "steps" / f"{step}.md")


@pytest.fixture
def app(vault: Path, tmp_path: Path) -> Iterator[App]:
    app = App(vault, tmp_path)
    yield app
    app.close()


def test_a_chat_is_the_same_one_in_the_other_account(app: App) -> None:
    old = app.chat("the word is kiwi", project="demo")
    app.idle(old)
    app.c.patch(f"/chats/{old}", json={"title": "Fruit"})
    where = files.of_chat(app.vault, old)
    where.mkdir(parents=True)
    (where / "report.md").write_text("# Fruit\n")
    new = app.moved("personal", chat=old)
    assert app.files.carried == [(old, new, "personal", "haiku")]

    [row] = app.c.get("/chats").json()
    assert (row["id"], row["title"], row["account"]) == (new, "Fruit", "personal")
    [entry] = chatlog.load(chatlog.path_of(app.vault, "demo"))
    assert (entry.id, entry.was, entry.account) == (new, old, "personal")
    assert app.hub.index.projects["demo"].account == "claude"
    assert app.c.get(f"/chats/{new}/report").json()["text"] == "# Fruit\n"
    assert not where.exists()
    kinds = [e["kind"] for e in app.events if e["type"] == "chat" and e["id"] == old]
    assert kinds[-1] == "moved"

    app.say(old, "which word?")  # a page, or a tap, that still has the old id
    chat = app.idle(new)
    assert [t["text"] for t in chat["turns"]] == ["the word is kiwi", "which word?"]
    assert app.chats.runner.accounts[-1] == "personal"
    assert app.chats.runner.opened[-1][0] == new

    app.restart()
    chat = app.c.get(f"/chats/{old}").json()
    assert (chat["id"], chat["account"], chat["move"]) == (new, "personal", None)
    assert [t["text"] for t in chat["turns"]] == ["the word is kiwi", "which word?"]
    again = app.moved("claude", chat=old)  # and back, with the first id
    assert (
        app.c.get(f"/chats/{old}").json()["id"] == again == app.c.get(f"/chats/{new}").json()["id"]
    )
    assert len(app.c.get("/chats").json()) == 1


def test_it_waits_for_the_answer_and_a_message_waits_for_the_move(app: App) -> None:
    app.files.delay = 0.2
    old = app.chat("stall please")
    move = app.move("personal", chat=old)
    assert (move["state"], move["reason"]) == (
        "waiting", "Claude is answering: it moves right after that",
    )  # fmt: skip
    assert app.c.get(f"/chats/{old}").json()["move"] == {
        "to": "personal", "state": "waiting", "reason": move["reason"],
    }  # fmt: skip
    until(lambda: app.moves.all[move["id"]]["state"] == "moving")
    assert "moving already" in app.no("backup", chat=old)
    app.say(old, "and now?")
    assert app.moves.all[move["id"]]["state"] == "done"
    chat = app.idle(old)
    assert chat["id"] == move["new"]
    assert [t["text"] for t in chat["turns"]] == ["stall please", "and now?"]
    assert all(t["events"][-1]["kind"] == "turn_end" for t in chat["turns"])
    assert app.chats.runner.accounts == ["claude", "personal"]


def test_another_choice_while_it_waits(app: App) -> None:
    old = app.chat("stall please")
    first = app.move("personal", chat=old)
    app.moved("backup", chat=old)
    assert app.moves.all[first["id"]]["reason"] == "you chose backup instead"
    assert [c[2] for c in app.files.carried] == ["backup"]


def test_a_failed_move_changes_nothing(app: App) -> None:
    old = app.chat()
    app.idle(old)
    app.files.fails = "personal cannot go on with it: Prompt is too long"
    move = app.over(app.move("personal", chat=old))
    assert (move["state"], move["reason"]) == ("refused", app.files.fails)
    chat = app.c.get(f"/chats/{old}").json()
    assert (chat["id"], chat["account"]) == (old, "claude")
    assert chat["move"] == {"to": "personal", "state": "refused", "reason": app.files.fails}
    app.say(old, "go on")
    assert len(app.idle(old)["turns"]) == 2
    app.hub.now = lambda: datetime.now() + timedelta(hours=2)
    assert app.c.get(f"/chats/{old}").json()["move"] is None


def test_the_vault_cannot_be_written(app: App, monkeypatch) -> None:
    old = app.chat()
    app.idle(old)
    monkeypatch.setattr(chatlog, "save", lambda *_: (_ for _ in ()).throw(OSError("disk full")))
    move = app.over(app.move("personal", chat=old))
    assert "disk full" in move["reason"]
    assert len(app.files.undone) == 1  # the new chat is gone again
    assert app.chats.chats[old].account == "claude"


def test_refused_before_anything_happens(app: App) -> None:
    chat = app.chat()
    app.idle(chat)
    app.limits["backup"] = {"week": Limit(96, datetime.now().astimezone() + timedelta(hours=1))}
    app.c.portal.call(lambda: app.hub.read_limits("backup"))
    assert "backup is full: its weekly limit is used up until" in app.no("backup", chat=chat)
    assert app.no("claude", chat=chat) == "it is in claude already"
    assert app.no("nobody", chat=chat) == "there is no account nobody"
    app.hub.runner.lacks = {"login": "personal account: not logged in"}
    assert app.no("personal", chat=chat) == "personal account: not logged in"
    assert app.no("personal", project="demo", step="103") == "personal account: not logged in"
    app.hub.runner.lacks = {}
    app.files.opened.add(DONE)
    assert "open in a terminal" in app.no("personal", project="demo", step="103")
    for unknown in ("../../x", TERMINAL):
        assert app.no("personal", chat=unknown) == f"no chat {unknown}"
    assert app.moves.all == {} and app.files.carried == []


def test_full_is_asked_again_right_before(app: App) -> None:
    """The last numbers can be minutes old, and nobody reads those of an account not in use."""
    chat = app.chat()
    app.idle(chat)
    app.limits["personal"] = {"five_hour": Limit(100, None)}
    move = app.over(app.move("personal", chat=chat))
    assert move["reason"] == "personal is full: its 5 hour limit is used up"
    assert app.files.carried == []


def test_a_chat_with_nothing_said_only_changes_its_account(app: App) -> None:
    chat = app.c.post("/chats", json=NEW).json()["id"]
    assert app.moved("personal", chat=chat) is None  # it kept its id
    app.say(chat, "hi")
    assert app.chats.runner.accounts == ["claude", "personal"]
    assert app.files.carried == []


@pytest.mark.parametrize(("step", "session"), [("102", GONE), ("103", DONE), ("104", CHANGES)])
def test_a_step(app: App, step: str, session: str) -> None:
    before = app.saved(step)
    app.hub.messages["m"] = {"session": session, "state": "got", "project": "demo", "step": step}
    new = app.moved("personal", project="demo", step=step)
    after = app.saved(step)
    assert [r.session for r in after.runs] == [
        new if r.session == session else r.session for r in before.runs
    ]
    assert (after.state, after.account) == (before.state, "personal")
    assert app.step(step)["account"] == "personal"
    assert app.hub.messages["m"]["session"] == new
    assert app.hub.index.projects["demo"].account == "claude"
    app.hub.runner.ended.add(new)
    for other in app.hub.index.steps:  # one folder, one run
        if other.step.step != step and other.step.state == State.doing:
            other.step = other.step.model_copy(update={"state": State.done})
    app.hub.messages.clear()
    if step == "103":
        app.c.post(f"/steps/demo/{step}/reopen")
    else:
        app.c.post(f"/steps/demo/{step}/start")
    assert app.hub.runner.accounts[new] == "personal"


def test_a_step_that_runs_or_never_ran(app: App) -> None:
    app.hub.runner.ended.discard(DONE)
    assert "open in a terminal: close it first" in app.no("personal", project="demo", step="103")
    app.hub.runner.ended.discard(GONE)
    app.hub.entry("demo", "102").run_gone = False
    assert "runs in a terminal: stop it first" in app.no("personal", project="demo", step="102")
    assert "manual step" in app.no("personal", project="demo", step="101")
    assert "approved" in app.no("personal", project="demo", step="105")


def test_a_step_does_not_start_while_it_moves(app: App) -> None:
    app.files.delay = 0.3
    move = app.move("personal", chat=DONE)  # by the id of its chat
    assert (move["project"], move["step"]) == ("demo", "103")
    until(lambda: app.moves.all[move["id"]]["state"] == "moving")
    why = app.c.post("/steps/demo/103/reopen").json()["detail"]
    assert why == "step 103: its chat is moving to another account, try again after that"
    app.c.post("/steps/demo/103/message", json={"text": "one more thing"})
    entry = app.hub.entry("demo", "103")
    assert app.hub._message_waits(entry) == "its chat is moving to another account"
    assert app.step("103")["move"]["state"] == "moving"
    assert app.over(move)["state"] == "done"
    assert app.step("103")["messages"][0]["text"] == "one more thing"
    assert not app.hub.moving


def test_the_project_changed_and_the_chat_is_there_already(app: App) -> None:
    """Its file says so: nothing to carry, only the step has to know."""
    app.files.chats[DONE] = Found("claude", Path("x"))
    app.c.patch("/projects/demo", json={"account": "personal"})
    assert app.moved("claude", project="demo", step="103") is None
    assert app.step("103")["account"] == "claude" and app.files.carried == []


def test_a_chat_from_a_terminal(app: App) -> None:
    folder = app.home / "labs"
    folder.mkdir()
    app.files.chats[TERMINAL] = Found("claude", Path("x"), folder, "Labs", "claude-opus-5-6")
    app.files.opened.add(TERMINAL)
    assert app.no("personal", chat=TERMINAL) == "it is open in a terminal: close it there first"
    app.files.opened.clear()
    move = app.over(app.move("personal", chat=TERMINAL))
    new = move["new"]
    assert app.files.carried == [(TERMINAL, new, "personal", "claude-opus-5-6")]
    assert move["command"].endswith(f".claude-personal claude --resume {new}")
    [row] = app.c.get("/chats").json()
    want = {
        "id": new,
        "title": "Labs",
        "model": "opus",
        "folder": str(folder),
        "account": "personal",
    }
    assert want.items() <= row.items()
    app.say(TERMINAL, "go on")
    assert app.idle(new)["id"] == new


def test_a_chat_from_a_terminal_where_no_chat_of_the_app_runs(app: App) -> None:
    app.files.chats[TERMINAL] = Found("personal", Path("x"), app.home)
    move = app.over(app.move("claude", chat=TERMINAL))
    assert move["command"] == f"claude --resume {move['new']}"
    assert app.c.get("/chats").json() == []


def test_hubd_stops_while_a_chat_moves(app: App) -> None:
    old = app.chat()
    app.idle(old)
    app.files.delay = 30
    move = app.move("personal", chat=old)
    until(lambda: app.moves.all[move["id"]]["state"] == "moving")
    app.close()
    assert app.moves.all[move["id"]]["state"] == "waiting"
    app.files.delay = 0
    app.serve()
    assert app.over(move)["state"] == "done"
    assert app.c.get(f"/chats/{old}").json()["account"] == "personal"


@pytest.mark.parametrize("named", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("what", ["chat", "step"])
def test_hubd_killed_before_or_after_the_vault_knows(
    app: App, named: bool, what: str, monkeypatch
) -> None:
    """Killed: nothing that comes after that line runs, the files say how far it came."""
    if what == "chat":
        old = app.chat()
        app.idle(old)
        asked, where = {"chat": old}, files.of_chat(app.vault, old)
        where.mkdir(parents=True)
        (where / "a.pdf").write_text("x")
    else:
        old, asked = DONE, {"project": "demo", "step": "103"}
        app.hub.messages["m"] = {"session": old, "state": "got", "project": "demo", "step": "103"}
        app.hub._messages_changed(None)
    state = app.tmp / "state" / "moves.json"
    kept = app.tmp / "kept"

    def copy() -> None:
        shutil.copy(state, kept)

    if named:
        name = "take_files" if what == "chat" else "_follow"
        on = app.chats if what == "chat" else app.moves
        monkeypatch.setattr(on, name, lambda *_: (copy(), asyncio.current_task().cancel()))
    else:
        carry = app.files.carry

        async def cut(*args) -> None:
            await carry(*args)
            copy()
            asyncio.current_task().cancel()
            await asyncio.sleep(1)

        monkeypatch.setattr(app.files, "carry", cut)
    move = app.move("personal", **asked)
    until(kept.exists)
    app.close()
    monkeypatch.undo()
    app.files.undone.clear()
    shutil.copy(kept, state)
    app.serve()
    assert app.over(move)["state"] == "done"
    now = app.moves.all[move["id"]]
    assert len(app.files.carried) == (1 if named else 2)
    assert len(app.files.undone) == (0 if named else 1)
    if what == "chat":
        assert app.c.get(f"/chats/{old}").json()["id"] == now["new"]
        assert (files.of_chat(app.vault, now["new"]) / "a.pdf").exists()
        assert len(app.c.get("/chats").json()) == 1
    else:
        assert app.saved("103").runs[-1].session == now["new"]
        assert app.hub.messages["m"]["session"] == now["new"]


def test_old_refusals_go_and_moves_stay(app: App) -> None:
    chat = app.chat()
    app.idle(chat)
    app.files.fails = "no"
    app.over(app.move("personal", chat=chat))
    app.files.fails = None
    app.hub.now = lambda: datetime.now() + moves.KEEP + timedelta(days=1)
    app.moved("personal", chat=chat)
    app.hub.now = lambda: datetime.now() + 3 * moves.KEEP
    app.moved("claude", chat=chat)
    assert [m["state"] for m in app.moves.all.values()] == ["done", "done"]


def test_the_routes(app: App) -> None:
    old = app.chat()
    app.idle(old)
    answer = app.c.post(f"/chats/{old}/move", json={"account": "personal"})
    assert answer.status_code == 202 and "undo" not in answer.json()
    move = app.over(answer.json())
    assert app.c.get(f"/moves/{move['id']}").json()["new"] == app.idle(old)["id"]
    again = app.c.post(f"/chats/{old}/move", json={"account": "personal"})
    assert (again.status_code, again.json()["detail"]) == (409, "it is in personal already")
    assert app.c.post(f"/chats/{TERMINAL}/move", json={"account": "personal"}).status_code == 404
    assert app.c.post(f"/chats/{old}/move", json={}).status_code == 422
    assert app.c.get("/moves/none").status_code == 404

    move = app.over(app.c.post("/steps/demo/103/move", json={"account": "backup"}).json())
    step = app.step("103")
    assert (step["account"], step["runs"][-1]["session"], step["move"]) == (
        "backup",
        move["new"],
        None,
    )
    assert app.c.post("/steps/demo/999/move", json={"account": "backup"}).status_code == 404
