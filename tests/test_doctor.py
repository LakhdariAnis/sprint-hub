import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hubd import doctor, fence, install, syncthing
from hubd.api import create_app

THEME = Path(__file__).parent / "fixtures" / "theme" / "colors.toml"

HELP = """Usage: claude [options] [command] [prompt]
  --model <model>        Model for the current session.
  --session-id <uuid>    Use a specific session ID
  -r, --resume [value]   Resume a conversation
  --remote-control [name]  Start with Remote Control
"""


@pytest.fixture(autouse=True)
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty vault, never the real ~/Hub; a terminal every PATH below has."""
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "hub.toml").write_text('terminal = ["claude", "{cwd}"]\n')
    monkeypatch.setenv("HUB_VAULT", str(vault))
    return vault


@pytest.fixture(autouse=True)
def no_syncthing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whether this machine has Syncthing must not matter."""
    which = doctor.shutil.which
    monkeypatch.setattr(
        doctor.shutil, "which", lambda c, *a, **k: None if c == "syncthing" else which(c, *a, **k)
    )


def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, help_text: str) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = --version ]; then echo "9.9.9 (Claude Code)"; exit 0; fi\n'
        f"cat <<'EOF'\n{help_text}EOF\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")  # the script needs cat


@pytest.fixture(autouse=True)
def no_systemctl(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.service, "state", lambda: "not installed")


def settings(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(data))
    return path


def test_all_good(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    graphify = tmp_path / "bin" / "graphify"
    graphify.write_text("#!/bin/sh\necho graphify 0.9.120\n")
    graphify.chmod(0o755)
    ffmpeg = tmp_path / "bin" / "ffmpeg"
    ffmpeg.write_text("#!/bin/sh\n")
    ffmpeg.chmod(0o755)
    pandoc = tmp_path / "bin" / "pandoc"
    pandoc.write_text("#!/bin/sh\n")
    pandoc.chmod(0o755)
    monkeypatch.setattr(fence, "problem", lambda: None)
    path = settings(tmp_path, install.with_hook({}))
    assert doctor.main(path, THEME) == 0
    out = capsys.readouterr().out.splitlines()
    assert out.pop() == "ℹ hubd service: not installed"  # info line, never a failure
    assert out.pop().startswith("⚠ warning: syncthing not on PATH")  # no syncthing: a hint
    assert all(line.startswith("✔") for line in out)
    assert "✔ version 9.9.9 (Claude Code)" in out
    assert f"✔ graphify 0.9.120 at {graphify}" in out
    assert f"✔ ffmpeg at {ffmpeg}" in out
    assert f"✔ pandoc at {pandoc}" in out
    assert "✔ runs have a RAM limit: 2.25, 4.5 or 9 GB by the step's size, 9 GB together" in out
    assert len(out) == 19  # path, version, 4 flags, 7 hooks, theme, 3 programs, terminal, RAM


def test_no_fence_is_a_warning_with_the_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    monkeypatch.setattr(fence, "problem", lambda: "systemd-run not on PATH")
    assert doctor.main(settings(tmp_path, install.with_hook({})), THEME) == 0
    out = capsys.readouterr().out
    assert "⚠ warning: runs have no RAM limit: systemd-run not on PATH" in out


def test_missing_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fake_claude(tmp_path, monkeypatch, HELP.replace("--session-id", "--session"))
    assert doctor.main(settings(tmp_path, install.with_hook({})), THEME) == 1
    out = capsys.readouterr().out
    assert "✘ flag --session-id missing from claude --help" in out
    assert "✔ flag --model in claude --help" in out


def test_no_claude_and_no_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert doctor.main(tmp_path / "missing.json", tmp_path / "colors.toml") == 1
    assert capsys.readouterr().out.splitlines() == [
        "✘ claude not on PATH",
        "✘ SessionEnd hook missing: run hubd install-hook",
        "✘ Stop hook missing: run hubd install-hook",
        "✘ Notification hook missing: run hubd install-hook",
        "✘ SessionStart hook missing: run hubd install-hook",
        "✘ PostToolBatch hook missing: run hubd install-hook",
        "✘ PermissionRequest hook missing: run hubd install-hook",
        "✘ PreToolUse hook missing: run hubd install-hook",
        f"✘ theme {tmp_path / 'colors.toml'} not found: the app uses its default colours",
        "⚠ warning: graphify not on PATH: project graphs cannot be built",
        "⚠ warning: ffmpeg not on PATH: videos in step reports are not made smaller",
        "⚠ warning: pandoc not on PATH: reports cannot be opened in the browser",
        "✘ terminal claude not on PATH",
        "⚠ warning: runs have no RAM limit: off in tests",
        "⚠ warning: syncthing not on PATH: the vault is not synced (docs/phone.md)",
        "ℹ hubd service: not installed",
    ]


def test_service_info_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    path = settings(tmp_path, install.with_hook({}))
    assert doctor.main(path, THEME, lambda: "failed") == 0
    assert "ℹ hubd service: failed" in capsys.readouterr().out


def test_claude_that_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    (tmp_path / "bin" / "claude").write_text("#!/bin/sh\nexit 3\n")
    assert doctor.main(tmp_path / "missing.json", THEME) == 1
    assert "✘ claude does not run" in capsys.readouterr().out


def test_hook_from_other_venv_and_broken_settings(tmp_path: Path) -> None:
    other = {"type": "command", "command": "/old/bin/python -m hubd.hook"}
    path = settings(tmp_path, {"hooks": {"SessionEnd": [{"hooks": [other]}]}})
    assert doctor._hook(path) == [
        (False, "SessionEnd hook points to another python: run hubd install-hook"),
        (False, "Stop hook missing: run hubd install-hook"),
        (False, "Notification hook missing: run hubd install-hook"),
        (False, "SessionStart hook missing: run hubd install-hook"),
        (False, "PostToolBatch hook missing: run hubd install-hook"),
        (False, "PermissionRequest hook missing: run hubd install-hook"),
        (False, "PreToolUse hook missing: run hubd install-hook"),
    ]
    path.write_text("{")
    [(ok, text)] = doctor._hook(path)
    assert not ok and text.startswith("cannot read")


def test_each_of_the_hooks(tmp_path: Path) -> None:
    only_end = install.with_hook({})
    del only_end["hooks"]["Stop"]
    assert doctor._hook(settings(tmp_path, only_end)) == [
        (True, "SessionEnd hook installed"),
        (False, "Stop hook missing: run hubd install-hook"),
        (True, "Notification hook installed"),
        (True, "SessionStart hook installed"),
        (True, "PostToolBatch hook installed"),
        (True, "PermissionRequest hook installed"),
        (True, "PreToolUse hook installed"),
    ]


def add_step(vault: Path, step: str, state: str = "todo") -> Path:
    repo = vault / "repo"
    (repo / ".claude" / "commands").mkdir(parents=True, exist_ok=True)
    folder = vault / "projects" / "try"
    (folder / "steps").mkdir(parents=True, exist_ok=True)
    (folder / "project.md").write_text(
        "---\nname: try\nrepo: repo\nmodel: haiku\nmerge: manual\n---\n"
    )
    (folder / "steps" / f"{step}.md").write_text(
        f"---\nstep: {step}\ntitle: Note\nstate: {state}\nby: claude\n---\n"
    )
    return repo / ".claude" / "commands"


def test_todo_steps_need_their_command(vault: Path) -> None:
    commands = add_step(vault, "901")
    add_step(vault, "902", "approved")  # no longer starts: needs no command
    assert doctor._commands(vault) == [(False, f"try: no command in {commands} for 901")]
    (commands / "sprint-901.md").write_text("Go\n")
    assert doctor._commands(vault) == [(True, "try: command for each of 1 todo steps")]


def test_terminal(vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert doctor._terminal(vault) == (False, "terminal claude not on PATH")
    (vault / "hub.toml").write_text("terminal = [")
    assert doctor._terminal(vault)[1].startswith("cannot read the terminal")


def test_report_has_a_fix_for_the_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: Path
) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    path = settings(tmp_path, {})
    rows = doctor.report(vault, path, THEME)
    hook = [r for r in rows if "hook" in r["text"]]
    assert hook == [
        {
            "ok": False,
            "text": f"{event} hook missing: run hubd install-hook",
            "fix": "uv run hubd install-hook",
        }
        for event in install.EVENTS
    ]
    assert all(r["fix"] is None for r in rows if r["ok"])


def test_get_doctor(hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))  # no claude, no terminal
    body = TestClient(create_app(hub)).get("/doctor").json()
    assert body["vault"] == str(hub.vault)
    assert body["service"] == "not installed"
    assert body["version"]
    assert {"ok": False, "text": "claude not on PATH", "fix": None} in body["checks"]


def add_project(vault: Path, name: str, workspace: int | None) -> None:
    folder = vault / "projects" / name
    folder.mkdir(parents=True, exist_ok=True)
    line = f"workspace: {workspace}\n" if workspace else ""
    (folder / "project.md").write_text(
        f"---\nname: {name}\nmodel: haiku\nmerge: manual\n{line}---\n"
    )


def test_workspace_lines(vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    add_project(vault, "robot", 3)
    add_project(vault, "notes", None)  # no workspace: no line
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: "/usr/bin/hyprctl")
    assert doctor._workspaces(vault) == [(True, "robot: runs open on workspace 3")]
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: None)
    [(ok, text)] = doctor._workspaces(vault)
    assert not ok and "robot: workspace 3 needs hyprctl on PATH" in text


def test_shared_workspace_warns_once(vault: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    for name in ("a", "b"):
        add_project(vault, name, 3)
    add_project(vault, "c", 4)
    monkeypatch.setattr(doctor.shutil, "which", lambda exe: "/usr/bin/hyprctl")
    results = doctor._workspaces(vault)
    assert results[-1] == (True, "warning: workspace 3 is shared by a, b")
    assert [t for _, t in results].count(results[-1][1]) == 1
    assert all(ok for ok, _ in results)  # a warning never fails the doctor


def test_remote_control_flag_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    doctor.main(settings(tmp_path, install.with_hook({})), THEME)
    assert "✔ flag --remote-control in claude --help" in capsys.readouterr().out

    (tmp_path / "old").mkdir()
    fake_claude(tmp_path / "old", monkeypatch, HELP.replace("--remote-control", "--remote"))
    assert doctor.main(settings(tmp_path, install.with_hook({})), THEME) == 1
    assert "✘ flag --remote-control missing from claude --help: update claude" in (
        capsys.readouterr().out
    )


def sync(
    vault: Path, folders: dict, devices: dict | None = None, late: list[str] | None = None
) -> list[tuple[bool, str]]:
    """`_syncthing` with a fake Syncthing: its config is a dict, not a REST call."""
    info = {"me": "ME", "devices": {"ME": "laptop", **(devices or {})}, "folders": folders}
    return doctor._syncthing(vault, lambda: info, "/usr/bin/syncthing", lambda *_: late or [])


def test_syncthing_all_good(vault: Path) -> None:
    (vault / ".stignore").write_text("x\n" + "\n".join(syncthing.NEEDED))
    rows = sync(vault, {str(vault): ["ME", "PHONE123456"]}, {"PHONE123456": "pixel"})
    assert rows == [
        (True, "syncthing at /usr/bin/syncthing, running"),
        (True, "shared with pixel (PHONE12)"),
        (True, f".stignore at {vault / '.stignore'}"),
    ]


def test_syncthing_with_old_copies_of_chats(vault: Path) -> None:
    folders = {str(vault): ["ME", "PHONE123456"]}
    names = [f"notes/{n}.json" for n in range(301, 306)]
    ok, text = sync(vault, folders, {"PHONE123456": "pixel"}, late=names)[2]
    assert not ok and "5 chat(s)" in text and "notes/303.json and 2 more" in text
    assert doctor.fix_for(text) == "systemctl --user restart syncthing"


def test_syncthing_not_running(vault: Path) -> None:
    def down() -> dict:
        raise doctor.syncthing.Unreachable("refused")

    [(ok, text)] = doctor._syncthing(vault, down, "/usr/bin/syncthing")
    assert not ok and "not running: systemctl --user enable --now syncthing" in text


def test_syncthing_folder_not_shared(vault: Path) -> None:
    (vault / ".stignore").write_text("x\n")
    rows = sync(vault, {"/elsewhere": ["ME"]})
    assert rows[1] == (False, f"{vault} is not a Syncthing folder: add it (docs/phone.md)")


def test_syncthing_unknown_device_and_no_stignore(vault: Path) -> None:
    rows = sync(vault, {str(vault): ["ME", "STRANGER99"]})  # in no device list: no name
    assert rows[1] == (False, "shared with a device with no name (STRANGE)")
    assert rows[2] == (False, f"no {vault / '.stignore'}: run hubd doctor --fix")


def test_doctor_fix_writes_stignore_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: Path, capsys
) -> None:
    fake_claude(tmp_path, monkeypatch, HELP)
    path = settings(tmp_path, install.with_hook({}))
    doctor.main(path, THEME, fix=True)
    assert "wrote" in capsys.readouterr().out
    (vault / ".stignore").write_text("mine\n")
    doctor.main(path, THEME, fix=True)
    assert "wrote" in capsys.readouterr().out  # the needed lines, added under mine
    doctor.main(path, THEME, fix=True)
    assert "wrote" not in capsys.readouterr().out
    assert (vault / ".stignore").read_text() == "mine\n\n" + "\n".join(syncthing.NEEDED) + "\n"


def test_stignore_without_the_apps_line(vault: Path) -> None:
    (vault / ".stignore").write_text("mine\n")
    ok, text = sync(vault, {str(vault): ["ME"]})[-1]
    assert not ok and doctor.fix_for(text) == "uv run hubd doctor --fix"


def test_fix_for_stignore() -> None:
    assert doctor.fix_for("no x: run hubd doctor --fix") == "uv run hubd doctor --fix"


def phone_vault(vault: Path, tmp_path: Path, on: str = "true") -> Path:
    """The vault with `phone` set, and where the key would be (never the real one)."""
    (vault / "hub.toml").write_text(f"phone = {on}\n")
    (vault / "phone" / "inbox").mkdir(parents=True)
    return tmp_path / "phone.key"


def test_phone_off_says_nothing(vault: Path, tmp_path: Path) -> None:
    key = phone_vault(vault, tmp_path, on="false")
    assert doctor._phone(vault, key) == []


def test_phone_without_a_key(vault: Path, tmp_path: Path) -> None:
    key = phone_vault(vault, tmp_path)
    [(ok, text)] = doctor._phone(vault, key)
    assert not ok and doctor.fix_for(text) == "uv run hubd phone pair"


def test_phone_paired(vault: Path, tmp_path: Path) -> None:
    key = phone_vault(vault, tmp_path)
    doctor.phone_inbox.pair(key)
    assert [ok for ok, _ in doctor._phone(vault, key)] == [True]


@pytest.mark.parametrize("name", ["phone.key", "apk.p12", "apk.pass"])
def test_a_key_others_can_read(vault: Path, tmp_path: Path, name: str) -> None:
    key = phone_vault(vault, tmp_path)
    doctor.phone_inbox.pair(key)
    (tmp_path / name).touch()
    (tmp_path / name).chmod(0o644)
    assert [text for ok, text in doctor._phone(vault, key) if not ok] == [
        f"others can read {tmp_path / name}: chmod 600 {tmp_path / name}"
    ]


def test_old_inbox_files(vault: Path, tmp_path: Path) -> None:
    key = phone_vault(vault, tmp_path)
    doctor.phone_inbox.pair(key)
    inbox = vault / "phone" / "inbox"
    for name, age in (("old.json", 7200), ("new.json", 60), (".hidden.json", 7200)):
        (inbox / name).write_text("{}")
        then = time.time() - age
        os.utime(inbox / name, (then, then))
    [(ok, text)] = [r for r in doctor._phone(vault, key) if not r[0]]
    assert not ok and text.startswith("1 file(s) in phone/inbox older than an hour")
