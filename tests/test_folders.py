"""A chat in any folder of the PC (1611c): which folders, the listing, the routes, a restart."""

import json
from pathlib import Path

import pytest

from hubd import accounts, folders, session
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
