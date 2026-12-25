"""A chat in any folder of the PC (1611c): which folders, the listing, the routes, a restart."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api_chats import NEW, client, until

from hubd import accounts, chatlog, folders, session
from hubd.daemon import Hub, NotFound


@pytest.fixture
def home(
    tmp_path_factory: pytest.TempPathFactory, hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> Path:
    home = tmp_path_factory.mktemp("me")  # beside the vault, not in it
    for name in ("Work/website", "Work/wordlist", "Work/.cache", ".ssh", ".gnupg", ".config/x",
                 ".claude", ".claude-personal", ".local/share", "Downloads"):  # fmt: skip
        (home / name).mkdir(parents=True)
    (home / "notes.txt").write_text("x")
    (home / "Work" / "out").symlink_to(tmp_path_factory.mktemp("outside"))
    (home / "Work" / "keys").symlink_to(home / ".ssh")
    monkeypatch.setattr(session, "CONFIG_DIRS", {})
    hub.home = home
    return home


@pytest.mark.parametrize(
    ("typed", "why"),
    [
        ("~", "home folder itself"),
        ("~/Work/..", "home folder itself"),
        ("~/Work/../..", "only inside your home"),
        ("/etc", "only inside your home"),
        ("~/Work/out", "only inside your home"),
        ("~/Work/keys", "keys or settings"),
        ("~/.ssh", "keys or settings"),
        ("~/.gnupg", "keys or settings"),
        ("~/.config/x", "keys or settings"),
        ("~/.claude", "keys or settings"),
        ("~/.claude-personal", "keys or settings"),
        ("~/.local/share", "keys or settings"),
        ("~/notes.txt", "is a file"),
        ("~/nope", "no folder"),
        ("~/a\0b", "no folder"),
        ("Work", "starts with"),
    ],
)
def test_refused(hub: Hub, home: Path, typed: str, why: str) -> None:
    with pytest.raises(NotFound, match=why):
        folders.check(typed, home, hub.vault)


def test_the_vault_and_a_config_that_is_a_link(home: Path) -> None:
    vault = home / "Hub"
    (vault / "projects").mkdir(parents=True)
    with pytest.raises(NotFound, match="vault"):
        folders.check("~/Hub/projects", home, vault)
    (home / ".config" / "x").rmdir()
    (home / ".config").rmdir()
    (home / "dotfiles").mkdir()
    (home / ".config").symlink_to(home / "dotfiles")
    with pytest.raises(NotFound, match="keys or settings"):
        folders.check("~/dotfiles", home, vault)
    assert folders.check("~/Work/website/", home, vault) == home / "Work" / "website"


def test_listing(hub: Hub, home: Path) -> None:
    def names(typed: str) -> list[str]:
        return folders.listing(typed, home, hub.vault)

    assert names("~/Wo") == ["~/Work"]
    assert names("~/wo") == ["~/Work"]
    assert names("~") == names("~/") == ["~/Downloads", "~/Work"]  # no hidden, no file
    assert names("~/.") == []  # every hidden one here is refused
    assert names("~/Work/") == ["~/Work/website", "~/Work/wordlist"]  # not out, not keys
    assert names("~/Work/.") == ["~/Work/.cache"]
    assert names("~/.ssh/") == names("/etc/") == names("Wo") == names("~/nope/") == []


def test_a_folder_with_its_own_claude_settings_needs_trust(hub: Hub, home: Path) -> None:
    site = home / "Work" / "website"
    (site / ".claude").mkdir()
    (site / ".claude" / "settings.json").write_text("{}")
    with pytest.raises(NotFound, match="does not trust it yet"):
        hub.chat_folder("~/Work/website")
    state = {"projects": {str(site): {"hasTrustDialogAccepted": True}}}
    (home / ".claude.json").write_text(json.dumps(state))
    assert accounts.trusts(site, home)
    assert hub.chat_folder("~/Work/website") == (site, None)


def test_a_chat_in_a_folder_restarts_there_and_says_when_it_is_gone(hub: Hub, home: Path) -> None:
    site = home / "Work" / "website"
    c, events = client(hub)
    with c:
        got = c.post("/chats", json=NEW | {"folder": "~/Work/website"}).json()
        assert got["folder"] == str(site) and got["project"] is None
        chat_id = got["id"]
        assert c.post(f"/chats/{chat_id}/message", json={"text": "hi"}).status_code == 200
        until(lambda: [e["kind"] for e in events].count("turn_end") == 1)
        chat = c.get(f"/chats/{chat_id}").json()
        assert chat["cwd"] == chat["folder"] == str(site)
        assert c.get("/folders").json() == {"folders": ["~/Work/website"]}
    [entry] = chatlog.load(chatlog.path_of(hub.vault, None))
    assert entry.folder == str(site)

    c, events = client(hub)
    with c:
        assert c.get(f"/chats/{chat_id}").json()["cwd"] == str(site)
        assert c.post(f"/chats/{chat_id}/message", json={"text": "again"}).status_code == 200
        until(lambda: [e["kind"] for e in events].count("turn_end") == 1)

    site.rmdir()
    c, _ = client(hub)
    with c:
        assert c.get(f"/chats/{chat_id}").status_code == 200  # it can be read
        r = c.post(f"/chats/{chat_id}/message", json={"text": "hi"})
        assert r.status_code == 404 and "no folder" in r.json()["detail"]
        site.symlink_to(home / "Downloads")
        r = c.post(f"/chats/{chat_id}/message", json={"text": "hi"})
        assert "a link to another folder" in r.json()["detail"]


def test_routes_refuse_with_a_reason(hub: Hub, home: Path) -> None:
    c = TestClient(client(hub)[0].app)
    with c:
        for r in (
            c.post("/chats", json=NEW | {"folder": "~/.ssh"}),
            c.get("/folders/pick", params={"path": "~/.ssh"}),
        ):
            assert r.status_code == 404 and "keys or settings" in r.json()["detail"]
        r = c.post("/chats", json=NEW | {"folder": "~/Downloads", "project": "demo"})
        assert r.status_code == 422
        assert c.get("/folders", params={"path": "~/Wo"}).json() == {"folders": ["~/Work"]}


def test_a_project_repo_opens_as_that_projects_chat(hub: Hub, home: Path) -> None:
    repo = home / "Work" / "website"
    project = next(p for p, s in hub.index.projects.items() if s.type != "internship")
    hub.index.projects[project] = hub.index.projects[project].model_copy(update={"repo": repo})
    c, _ = client(hub)
    with c:
        assert c.get("/folders/pick", params={"path": str(repo)}).json()["project"] == project
        got = c.post("/chats", json=NEW | {"folder": "~/Work/website"}).json()
        assert got["project"] == project and got["folder"] is None and got["context"]
        assert c.get(f"/chats/{got['id']}").json()["cwd"] == str(repo)
