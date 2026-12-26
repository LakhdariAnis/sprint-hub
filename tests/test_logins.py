"""Adding, taking in, naming and taking out a Claude account (1707). All in a temporary home."""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hubd import accounts, install, phone, session
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.fake import FakeChat, FakeRunner
from hubd.settings import load_current, load_settings

MAIL = "someone@example.org"


class Runner(FakeRunner):
    """Its login is the real check, on the files in the temporary home."""

    home: Path

    def missing(self, cwd: Path, account: str, session_id: str | None) -> dict[str, str]:
        found = accounts.missing(account, cwd, self.home)
        return {k: v for k, v in found.items() if k == "login"}


class Env:
    def __init__(self, vault: Path, home: Path, notifier) -> None:
        self.vault, self.home, self.toml = vault, home, vault / "hub.toml"
        session.use(load_current(self.toml).settings.folders(), home)
        self.hub = Hub(vault, lambda ended: Runner(ended, delay=0), notifier, home=home)
        self.hub.runner.home = home
        self.app = create_app(self.hub, chat=lambda on: FakeChat(on, delay=0))
        self.c = TestClient(self.app)

    def add(self, name: str, code: int = 201, **more) -> dict:
        answer = self.c.post("/accounts", json={"name": name, **more})
        assert answer.status_code == code, answer.text
        return answer.json()

    def row(self, name: str) -> dict:
        self.hub.logins.clear()  # it is kept some seconds
        rows = self.c.get("/accounts").json()["accounts"]
        return next(r for r in rows if r["account"] == name)

    def out(self, name: str) -> str:
        """Why it cannot be taken out."""
        before = self.toml.read_bytes()
        answer = self.c.delete(f"/accounts/{name}")
        assert answer.status_code == 409, answer.text
        assert self.toml.read_bytes() == before and name in session.homes()
        return answer.json()["detail"]


def log_in(folder: Path, state: Path | None = None) -> None:
    folder.mkdir(exist_ok=True)
    login = {"claudeAiOauth": {"accessToken": "secret-1", "refreshToken": "secret-2"}}
    (folder / ".credentials.json").write_text(json.dumps(login))
    about = {"emailAddress": MAIL, "organizationType": "claude_max"}
    (state or folder / ".claude.json").write_text(json.dumps({"oauthAccount": about}))


def files(folder: Path) -> dict[str, bytes]:
    found = (p for p in folder.rglob("*") if p.is_file())
    return {str(p.relative_to(folder)): p.read_bytes() for p in found}


@pytest.fixture
def env(vault: Path, tmp_path_factory: pytest.TempPathFactory, notifier, monkeypatch) -> Env:
    for key in accounts.KEYS:
        monkeypatch.delenv(key, raising=False)
    home = tmp_path_factory.mktemp("home")
    log_in(home / ".claude", home / ".claude.json")
    own = home / ".claude-personal"
    log_in(own)
    for name, text in {
        "CLAUDE.md": "be brief",
        "skills/sprint/SKILL.md": "plan",
        "skills/synced/x/SKILL.md": "of that claude.ai login",
        "skills/sprint/.credentials.json": "secret-3",
        "plugins/installed_plugins.json": "{}",
        "plugins/cache/big": "big",
        "projects/-home/a.jsonl": "{}",
        "projects/-home/b.jsonl": "{}",
        "history.jsonl": "{}",
    }.items():
        (own / name).parent.mkdir(parents=True, exist_ok=True)
        (own / name).write_text(text)
    (own / "skills" / "omarchy").symlink_to("/usr/share/omarchy")
    settings = {
        "model": "opus",
        "apiKeyHelper": "secret-4",
        "env": {"ANTHROPIC_API_KEY": "secret-5", "CLAUDE_CODE_TMPDIR": "/x"},
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]},
    }
    (own / "settings.json").write_text(json.dumps(settings))
    return Env(vault, home, notifier)


def test_a_new_one_gets_what_the_others_share_and_no_secret(env: Env) -> None:
    before = files(env.home / ".claude-personal")
    row = env.add("work")
    new = env.home / ".claude-work"
    assert set(files(new)) == {
        "CLAUDE.md",
        "settings.json",
        "skills/sprint/SKILL.md",
        "plugins/installed_plugins.json",
    }
    assert (new / "skills" / "omarchy").readlink() == Path("/usr/share/omarchy")
    assert not any(b"secret" in text for text in files(new).values())
    assert new.stat().st_mode & 0o777 == 0o700
    settings = json.loads((new / "settings.json").read_text())
    assert settings["model"] == "opus" and settings["env"] == {"CLAUDE_CODE_TMPDIR": "/x"}
    assert all(install.hook_problem(new / "settings.json", e) is None for e in install.EVENTS)
    assert "mine" in json.dumps(settings["hooks"])
    assert files(env.home / ".claude-personal") == before
    assert env.hub.runner.asked == [("work", new)]  # the terminal for the login
    assert (row["login"], row["mail"], row["folder"]) == (False, None, "~/.claude-work")
    assert row["problem"] is row["hooks"] is None
    assert load_settings(env.toml).folders()["work"] == "~/.claude-work"
    assert session.account_env("work") == {"CLAUDE_CONFIG_DIR": str(new)}
    assert [p.name for p in env.home.iterdir() if "work" in p.name] == [".claude-work"]


def test_like_another_one_or_like_none(env: Env) -> None:
    assert env.c.get("/accounts").json()["like"] == "personal"  # `backup` has no folder here
    env.add("bare", like=None)
    assert set(files(env.home / ".claude-bare")) == {"settings.json"}
    env.add("plain", like="claude")
    assert set(files(env.home / ".claude-plain")) == {"settings.json"}
    assert "no account x" in env.add("other", 409, like="x")["detail"]
    assert not (env.home / ".claude-other").exists()


def test_the_login_is_seen_with_who_and_which_plan(env: Env) -> None:
    env.add("work")
    log_in(env.home / ".claude-work")
    row = env.row("work")
    assert (row["login"], row["mail"], row["plan"]) == (True, MAIL, "max")
    own = env.row("personal")
    assert (own["chats"], own["projects"], own["open"]) == (2, [], [])
    assert env.c.post("/accounts/work/login").status_code == 200
    assert [name for name, _ in env.hub.runner.asked] == ["work", "work"]
    assert env.c.post("/accounts/nobody/login").status_code == 404


def test_the_mail_is_only_in_the_answer_to_the_pc(env: Env, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    with env.hub.subscribe() as events:
        env.add("work")
        env.c.patch("/accounts/work", json={"title": "Work"})
        sent = [events.get_nowait() for _ in range(events.qsize())]
    assert MAIL in env.c.get("/accounts").text
    said = json.dumps([sent, phone.state(env.hub), env.c.get("/usage").json()], default=str)
    assert sent and MAIL not in said + caplog.text + env.toml.read_text()
    assert "secret" not in said + caplog.text + env.c.get("/accounts").text


def test_a_folder_is_taken_in_as_it_is(env: Env) -> None:
    old = env.home / ".claude-old"
    log_in(old)
    (old / "projects" / "-x").mkdir(parents=True)
    (old / "projects" / "-x" / "c.jsonl").write_text("{}")
    (old / "settings.json").write_text('{"model": "haiku"}')
    before = files(old)
    assert "take that folder in" in env.add("old", 409)["detail"]
    row = env.add("old", folder="~/.claude-old")
    after = files(old)
    settings = json.loads(after.pop("settings.json"))
    assert before.pop("settings.json") and after == before  # only hubd's hooks are new
    assert install.uninstalled(settings) == {"model": "haiku"}
    assert (row["login"], row["chats"], row["mail"]) == (True, 1, MAIL)
    assert env.hub.runner.asked == []  # it has a login


def test_a_folder_that_cannot_be_taken_in(env: Env) -> None:
    (env.home / "Work").mkdir()
    (env.home / "link").symlink_to(env.home / ".claude-personal")
    broken = env.home / ".claude-broken"
    broken.mkdir()
    (broken / "settings.json").write_text("{ not json")
    for folder, why in {
        "~/nothing": "there is no folder",
        "~/Work": "is not a folder of Claude",
        "Work": "must start with / or ~/",
        "~/.claude": "is the folder of claude already",
        "~/link": "is the folder of personal already",
        "~/.claude-broken": "~/.claude-broken: ",
    }.items():
        assert why in env.add("more", 409, folder=folder)["detail"]
    assert (broken / "settings.json").read_text() == "{ not json"
    assert not env.toml.exists() and "more" not in session.homes()


@pytest.mark.parametrize("name", ["", "Work", "a b", "../x", "no", "-a", "a" * 21, "wörk", "a\n"])
def test_a_bad_name(env: Env, name: str) -> None:
    before = sorted(env.home.iterdir())
    assert "a name is" in env.add(name, 409)["detail"]
    assert "already" in env.add("personal", 409)["detail"]
    assert sorted(env.home.iterdir()) == before and not env.toml.exists()


def test_a_copy_that_fails_leaves_nothing(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_, **__):
        raise OSError("No space left on device")

    monkeypatch.setattr("hubd.logins.shutil.copy2", full)
    before = sorted(env.home.iterdir())
    assert "No space left" in env.add("work", 409)["detail"]
    assert sorted(env.home.iterdir()) == before and "work" not in session.homes()


def test_a_broken_hub_toml_is_not_written_over(env: Env) -> None:
    env.toml.write_text("terminal = [")
    broken = Env(env.vault, env.home, env.hub.notifier)
    assert "repair hub.toml first" in broken.add("work", 409)["detail"]
    assert env.toml.read_text() == "terminal = ["
    assert not (env.home / ".claude-work").exists()


def test_title_and_colour_change_and_the_name_does_not(env: Env) -> None:
    row = env.c.patch("/accounts/personal", json={"title": "Mine", "color": "g"}).json()
    assert (row["account"], row["title"], row["color"]) == ("personal", "Mine", "g")
    assert env.c.patch("/accounts/personal", json={"title": None}).json()["color"] == "g"
    assert load_settings(env.toml).accounts["personal"].title is None
    assert env.c.patch("/accounts/personal", json={"color": "pink"}).status_code == 409
    assert env.c.patch("/accounts/nobody", json={"color": "g"}).status_code == 404


def test_taken_out_only_from_the_list(env: Env) -> None:
    before = files(env.home / ".claude-personal")
    answer = env.c.delete("/accounts/personal").json()
    assert (answer["folder"], answer["chats"]) == ("~/.claude-personal", 2)
    assert "stays, with its 2 chats" in answer["text"]
    assert files(env.home / ".claude-personal") == before
    assert list(load_settings(env.toml).accounts) == ["claude", "backup"]
    assert [a["account"] for a in env.c.get("/usage").json()] == ["claude", "backup"]
    assert env.c.patch("/projects/demo", json={"account": "personal"}).status_code == 409
    assert env.add("personal", folder="~/.claude-personal")["chats"] == 2  # and back again


def test_not_taken_out_while_it_is_used(env: Env) -> None:
    env.add("work", like=None)
    assert "chats without a project use it" in env.out("claude")
    env.c.patch("/projects/demo", json={"account": "work"})
    assert env.out("work") == "work is in use: project demo"
    env.c.patch("/projects/demo", json={"account": "claude"})

    step = env.hub.entry("demo", "103").step
    step.account = "work"
    assert env.out("work") == "work is in use: step demo 103"
    step.state = State.approved
    chat = env.c.post("/chats", json={"model": "haiku", "effort": "low"}).json()["id"]
    known = env.app.state.chats.chats[chat]
    known.account, known.title = "work", "Fruit"
    assert env.out("work") == 'work is in use: chat "Fruit"'
    known.open = False

    env.hub.moves["m"] = {"state": "waiting", "to": "work", "at": datetime.now().isoformat()}
    assert "a chat that moves to it" in env.out("work")
    env.hub.moves.clear()

    running = env.home / ".claude-work" / "sessions" / "1.json"
    running.parent.mkdir()
    running.write_text(json.dumps({"pid": os.getpid(), "sessionId": "x"}))
    assert "a Claude that runs in it now" in env.out("work")
    running.write_text(json.dumps({"pid": 2**30, "sessionId": "x"}))  # it crashed
    assert env.c.delete("/accounts/work").status_code == 200


def test_a_terminal_that_does_not_open_is_said(env: Env, monkeypatch) -> None:
    from hubd.states import InvalidTransition

    async def no(*_) -> None:
        raise InvalidTransition("terminal foot exited with code 1; see hub.toml")

    monkeypatch.setattr(env.hub.runner, "login", no)
    assert "exited with code 1" in env.add("work")["problem"]
    assert "work" in session.homes()  # the login can be tried again
    assert env.c.post("/accounts/work/login").status_code == 409
