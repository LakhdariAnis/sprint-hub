"""The folders a chat may run in (1611c): any inside Anis's home, but those with keys or settings
and the vault. Also what the page lists while he types a path."""

from contextlib import suppress
from pathlib import Path

from hubd import accounts, session
from hubd.model import NotFound

# Folders of the home that no chat runs in, and `.claude*`.
NO = (".ssh", ".gnupg", ".config", ".local")
MOST = 50  # rows of one listing


def tilde(path: Path, home: Path) -> str:
    home = home.resolve()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _expand(typed: str, home: Path) -> Path:
    if typed == "~" or typed.startswith("~/"):
        return home / typed[2:]
    if typed.startswith("/"):
        return Path(typed)
    raise NotFound("a path starts with ~/ or /")


def _refusal(real: Path, home: Path, vault: Path) -> str | None:
    """Why no chat runs in `real`. All three paths have their links resolved."""
    if real == home:
        return "a chat does not run in the home folder itself: choose a folder in it"
    if not real.is_relative_to(home):
        return "a chat runs only inside your home folder"
    first = real.relative_to(home).parts[0]
    # Where these lead too, when one of them is a link into another folder.
    kept = [*NO, *(p.name for p in home.glob(".claude*"))]
    if (
        first in NO
        or first.startswith(".claude")
        or any(real.is_relative_to((home / name).resolve()) for name in kept)
    ):
        return f"a chat never runs in {tilde(real, home)}: it holds keys or settings"
    if real.is_relative_to(vault):
        return "a chat never runs in the vault"
    # The vault's chat list keeps one line per value, its ends stripped.
    if str(real) != str(real).strip() or not str(real).isprintable():
        return "the folder's name ends in a space or has a character that cannot be shown"
    return None


def check(typed: str, home: Path, vault: Path) -> Path:
    """The folder `typed` names, links resolved. NotFound: why a chat cannot run there."""
    try:
        real = _expand(typed, home).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise NotFound(f"no folder {typed}") from None
    if not real.is_dir():
        raise NotFound(f"{typed} is a file, not a folder")
    if why := _refusal(real, home.resolve(), vault.resolve()):
        raise NotFound(why)
    return real


def listing(typed: str, home: Path, vault: Path) -> list[str]:
    """The folders that fit the path typed so far, spelled as typed. Hidden ones only after a
    typed `.`; none that `check` refuses."""
    typed = "~/" if typed == "~" else typed
    head, slash, start = typed.rpartition("/")
    if not slash:
        return []
    home, vault = home.resolve(), vault.resolve()
    try:
        base = _expand(f"{head}/", home).resolve(strict=True)
        if base != home and _refusal(base, home, vault):
            return []
        found = [
            p.name
            for p in base.iterdir()
            if p.name.lower().startswith(start.lower())
            and (start.startswith(".") or not p.name.startswith("."))
            and p.is_dir()
            and not _refusal(p.resolve(), home, vault)
        ]
    except (NotFound, OSError, RuntimeError, ValueError):
        return []
    return [f"{head}/{name}" for name in sorted(found, key=str.lower)[:MOST]]


def suggest(offered: list[Path], home: Path, vault: Path, most: int = 8) -> list[str]:
    """Those of `offered` that a chat can run in, as `~/…`, each once."""
    out = []
    for folder in offered:
        with suppress(NotFound):
            out.append(tilde(check(str(folder), home, vault), home))
    return list(dict.fromkeys(out))[:most]


def untrusted(folder: Path, home: Path, account: str = "claude") -> str | None:
    """Why a chat must not start in `folder` yet. `claude -p` asks nobody to trust a folder, and
    runs its hooks all the same: with Claude settings of its own, a folder is trusted first."""
    home = home.resolve()
    roots = {folder, accounts.root(folder)} - {home}
    names = ("settings.json", "settings.local.json")
    if not any((r / ".claude" / n).exists() for r in roots for n in names):
        return None
    if accounts.trusts(folder, home, account):
        return None
    own = session.config_dir(account)
    command = f"CLAUDE_CONFIG_DIR={own} claude" if own else "claude"
    return (
        f"{tilde(folder, home)} has Claude settings of its own, and Claude does not trust it yet. "
        f"Run `{command}` in that folder, answer its question, then try again"
    )
