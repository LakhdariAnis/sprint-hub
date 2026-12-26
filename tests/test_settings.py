from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from hubd import accounts, session
from hubd.api import create_app, serve_app
from hubd.daemon import Hub
from hubd.settings import (
    Current,
    Settings,
    has_comments,
    load_current,
    load_settings,
    reason,
    save_settings,
)


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "hub.toml") == Settings()
    assert Settings().terminal == ["xdg-terminal-exec", "--dir={cwd}"]


def test_terminal_from_file(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text('terminal = ["foot", "--working-directory={cwd}"]\n')
    assert load_settings(path).terminal == ["foot", "--working-directory={cwd}"]


def test_wrong_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text('terminal = "foot"\n')
    with pytest.raises(ValidationError):
        load_settings(path)


def test_reminder_hour(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    assert Settings().reminder_hour == 9
    path.write_text("reminder_hour = 7\n")
    assert load_settings(path).reminder_hour == 7
    path.write_text("reminder_hour = 24\n")
    with pytest.raises(ValidationError):
        load_settings(path)


def test_terminal_needs_cwd() -> None:
    Settings(terminal=["foot", "--working-directory={cwd}"])
    for argv in (["foot"], []):
        with pytest.raises(ValidationError, match=r"\{cwd\}"):
            Settings(terminal=argv)


def test_room_for_runs(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text("runs_ram_gb = 4.5\nfree_ram_gb = 0\n")
    assert (load_settings(path).runs_ram_gb, load_settings(path).free_ram_gb) == (4.5, 0)
    for bad in ("runs_ram_gb = 1", "runs_ram_gb = nan", "free_ram_gb = -1", "free_ram_gb = inf"):
        path.write_text(bad + "\n")
        assert "must be" in load_current(path).error
        assert load_current(path).settings == Settings()  # hubd runs with the defaults


def test_reminder_hour_message() -> None:
    with pytest.raises(ValidationError) as exc:
        Settings(reminder_hour=99)
    assert reason(exc.value) == "reminder_hour: must be 0–23"


def test_load_current_survives_a_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text("broken = [\n")
    cur = load_current(path)
    assert cur.settings == Settings()
    assert cur.error and str(path) in cur.error
    path.write_text("reminder_hour = 99\n")
    assert load_current(path).error.endswith("reminder_hour: must be 0–23")
    path.write_text("reminder_hour = 8\n")
    assert load_current(path) == Current(Settings(reminder_hour=8))


def test_save_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    new = Settings(terminal=["foot", "-D", "{cwd}", 'q"x'], reminder_hour=7, runs_ram_gb=7.5)
    save_settings(path, new)
    assert load_settings(path) == new
    assert not has_comments(path)
    path.write_text("# mine\nreminder_hour = 8\n")
    assert has_comments(path)
    save_settings(path, new)
    assert load_settings(path) == new and not has_comments(path)
    assert [p.name for p in tmp_path.iterdir()] == ["hub.toml"]


def test_hubd_starts_on_a_broken_hub_toml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "hub.toml").write_text("broken = [\n")
    monkeypatch.setenv("HUB_VAULT", str(tmp_path))
    client = TestClient(serve_app())
    assert client.get("/health").json()["ok"] is True


def test_accounts_without_the_list_are_the_three_of_before(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text("reminder_hour = 8\n")
    assert load_settings(path).folders() == {
        "claude": "~/.claude",
        "personal": "~/.claude-personal",
        "backup": "~/.claude-backup",
    }


def test_accounts_are_saved_and_read(tmp_path: Path) -> None:
    path = tmp_path / "hub.toml"
    path.write_text('[accounts.work]\nfolder = "~/.claude-work"\ntitle = "Wörk 🚀 \\"a\\""\n')
    found = load_settings(path)
    assert list(found.accounts) == ["claude", "work"]  # `claude` is always there, and first
    assert found.accounts["work"].title == 'Wörk 🚀 "a"'
    found.accounts["work"].color = "g"
    save_settings(path, found)
    assert load_current(path) == Current(found)


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ('Work = { folder = "~/w" }', "pattern"),
        ('"../x" = { folder = "~/w" }', "pattern"),
        ('no = { folder = "~/w" }', "no cannot be a name"),
        ('work = { folder = "w" }', "must start with / or ~/"),
        ('work = { folder = "~/.claude/" }', "two accounts have the same folder"),
        ('claude = { folder = "~/w" }', "the folder of claude is ~/.claude"),
        ('work = { folder = "~/w", color = "pink" }', "Input should be"),
    ],
)
def test_bad_accounts(tmp_path: Path, line: str, why: str) -> None:
    path = tmp_path / "hub.toml"
    path.write_text(f"[accounts]\n{line}\n")
    assert why in load_current(path).error
    assert load_current(path).settings == Settings()


def test_nothing_runs_in_an_account_that_is_not_in_the_list(tmp_path: Path) -> None:
    session.use({"claude": "~/.claude", "work": "~/.claude-work"}, tmp_path)
    assert session.account_env("work") == {"CLAUDE_CONFIG_DIR": str(tmp_path / ".claude-work")}
    why = "there is no account backup in hub.toml"
    with pytest.raises(LookupError, match=why):
        session.account_env("backup")  # never the default login instead
    assert why in accounts.missing("backup", tmp_path, tmp_path)["login"]


def test_the_settings_page_cannot_change_the_accounts(hub: Hub) -> None:
    c = TestClient(create_app(hub))
    assert "accounts" not in c.get("/settings").json()
    assert c.put("/settings", json={"reminder_hour": 7, "accounts": {}}).status_code == 200
    assert load_settings(hub.vault / "hub.toml").accounts == Settings().accounts
