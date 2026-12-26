"""What keeps a project's Claude account from starting a run in a folder: no login, a folder it does
not trust, hubd's hooks. hubd only reads Claude's files and says what to do: never a login, a trust
or a setting on its own.

Where they are: https://code.claude.com/docs/en/authentication (`.credentials.json`) and
https://code.claude.com/docs/en/permissions (`.claude.json`, "Project allow rules and workspace
trust"), checked 2026-12-23. A file that cannot be read, or that has an unknown shape, says nothing:
a wrong alarm is worse than none, Claude itself still asks in its window.
"""

import json
import os
import time
from pathlib import Path

from hubd import install, session

# A run can do without the login when one of these is set, in the environment or in the settings.
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


def missing(account: str, folder: Path, home: Path | None = None) -> dict[str, str]:
    """`login`, `trust` and `hooks`, each only when it is missing: what is wrong and what to do."""
    if why := session.unknown(account):
        return {"login": why}
    home = home or Path.home()
    own = session.config_dir(account)
    config = own or home / ".claude"
    folder = folder.resolve()
    claude = f"CLAUDE_CONFIG_DIR={_tilde(own, home)} claude" if own else "claude"
    settings = _read(config / "settings.json") or {}
    # The default login keeps this one file beside its folder, not in it.
    state = _read((own or home) / ".claude.json")
    out = {}
    if not _logged_in(config, settings, state or {}):
        out["login"] = f"{account} account: not logged in. On the laptop run {claude}, then /login"
    if state is not None and not _trusted(state, folder):
        out["trust"] = (
            f"{account} account: does not trust the folder {_tilde(root(folder), home)} yet. "
            "On the laptop answer Claude's question in the window of this step, "
            f"or run {claude} in that folder"
        )
    for event in (e for e in install.EVENTS if e not in install.OPTIONAL):
        if why := install.hook_problem(config / "settings.json", event):
            out["hooks"] = f"{account} account: {why}"
            break
    return out


def who(account: str, home: Path) -> dict[str, str | None]:
    """`mail` and `plan` of a login, as Claude Code keeps them beside it; None: it does not say."""
    state = _read((session.config_dir(account) or home) / ".claude.json") or {}
    login = state.get("oauthAccount")
    login = login if isinstance(login, dict) else {}
    mail, plan = login.get("emailAddress"), login.get("organizationType")
    return {
        "mail": mail if isinstance(mail, str) else None,
        "plan": plan.removeprefix("claude_") if isinstance(plan, str) else None,
    }


def new(account: str, home: Path) -> bool:
    """Did Claude never ask its first questions in this account? Then they end in the login."""
    state = _read((session.config_dir(account) or home) / ".claude.json") or {}
    return state.get("hasCompletedOnboarding") is not True


def trusts(folder: Path, home: Path, account: str = "claude") -> bool:
    """Has Anis answered this login's trust question for `folder`? False: it cannot be read."""
    state = _read((session.config_dir(account) or home) / ".claude.json")
    return state is not None and _trusted(state, folder.resolve())


def _tilde(path: Path, home: Path) -> str:
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def started(account: str, session_id: str) -> bool:
    """Did this login's Claude write the chat's session file? Then it is past its trust question."""
    own = session.config_dir(account) or Path.home() / ".claude"
    return any((own / "projects").glob(f"*/{session_id}.jsonl"))


def _read(path: Path) -> dict | None:
    """{}: no such file. None: it says nothing."""
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _logged_in(config: Path, settings: dict, state: dict) -> bool:
    env = settings.get("env")
    env = {**os.environ, **(env if isinstance(env, dict) else {})}
    if any(env.get(k) for k in KEYS) or settings.get("apiKeyHelper") or state.get("primaryApiKey"):
        return True
    saved = _read(config / ".credentials.json")
    if saved is None:
        return True
    login = saved.get("claudeAiOauth")
    if not isinstance(login, dict):
        return False
    ends = login.get("refreshTokenExpiresAt")  # ms; using Claude does not make it later
    if isinstance(ends, int | float) and ends / 1000 < time.time():
        return False
    return bool(login.get("refreshToken") or login.get("accessToken"))


def root(folder: Path) -> Path:
    """The folder Claude keeps the trust for: the repository's, for a worktree the main one's."""
    for at in (folder, *folder.parents):
        git = at / ".git"
        if git.is_dir():
            return at
        if git.is_file():
            try:
                main = Path(git.read_text().removeprefix("gitdir:").strip())
            except (OSError, ValueError):
                return at
            # `<main>/.git/worktrees/<name>`; a submodule has `<main>/.git/modules/<name>`
            return main.parents[2] if main.parent.name == "worktrees" else at
    return folder


def _trusted(state: dict, folder: Path) -> bool:
    top = root(folder)
    projects = state.get("projects", {})
    if not isinstance(projects, dict):
        return True
    # In a repository only its own root counts, else also a folder above it.
    outside = top == folder and not (top / ".git").exists()
    return any(
        isinstance(p := projects.get(str(at)), dict) and p.get("hasTrustDialogAccepted") is True
        for at in ((top, *top.parents) if outside else (top,))
    )
