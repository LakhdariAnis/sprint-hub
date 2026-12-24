"""Pictures Anis sends from the phone (1513, docs/phone-format.md): checked, kept outside the vault,
and open to the one chat they were sent to."""

import hashlib
import os
import re
import stat
from collections.abc import Collection, Iterator
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from hubd.vault import _write_atomic

KEEP = timedelta(days=30)  # in hubd's own folder
UNSIGNED = timedelta(days=1)  # in the synced one: the phone can lose the network before the tap
STARTS = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}
# As `keep` names them: the page asks for nothing else.
OURS = re.compile(r"[0-9a-f]{32}/[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}-[1-4]\.(jpg|png|webp)")


class Bad(Exception):
    """The file is not the picture that Anis signed for; the text says why."""


def kind(data: bytes) -> str | None:
    """What the bytes are, whatever the name says."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return next((k for k, start in STARTS.items() if data.startswith(start)), None)


def read(path: Path, size: int, sha256: str) -> bytes | None:
    """The picture as it was signed; None: it is not there yet."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # a link or a pipe: no
    except FileNotFoundError:
        return None
    except OSError:
        raise Bad("a picture is not a normal file") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise Bad("a picture is not a normal file")
        data = b""
        if info.st_size == size:
            with open(fd, "rb", closefd=False) as f:
                data = f.read(size + 1)
    finally:
        os.close(fd)
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
        raise Bad("a picture is not the one you sent: send it again")
    if kind(data) is None:
        raise Bad("a picture is not a JPEG, PNG or WebP")
    return data


def folder_of(root: Path, chat: str) -> Path:
    """Where the pictures of a chat are. `chat`: its id, or `<project>/<step>` of a step's. Hashed:
    such a name can hold anything, and the folder goes into a permission rule."""
    return root / hashlib.sha256(chat.encode()).hexdigest()[:32]


def keep(root: Path, chat: str, tap_id: str, pictures: list[bytes]) -> list[Path]:
    """Write the pictures of one tap; the same tap again writes the same files."""
    folder = folder_of(root, chat)
    paths = [folder / f"{tap_id}-{n}.{kind(data)}" for n, data in enumerate(pictures, 1)]
    if paths:
        folder.mkdir(parents=True, exist_ok=True)
    for path, data in zip(paths, pictures, strict=True):
        _write_atomic(path, data)
    return paths


def allow(root: Path | None, chat: str) -> list[str]:
    """Claude opens the pictures of its own chat without a question: reading only, no other folder.
    `--allowedTools` takes several rules, so another flag must follow it.
    https://code.claude.com/docs/en/permissions, https://code.claude.com/docs/en/cli-reference
    (checked 2026-12-24, and tried with 2.1.354): `//` starts an absolute path."""
    return ["--allowedTools", f"Read(/{folder_of(root, chat)}/**)"] if root else []


def url(path: str) -> str:
    """Where the page finds a picture that `keep` wrote."""
    return "/pictures/" + "/".join(Path(path).parts[-2:])


def old(root: Path, now: datetime) -> Iterator[Path]:
    """What `keep` wrote over `KEEP` ago."""
    for path in root.glob("*/*"):
        with suppress(OSError):
            if now.timestamp() - path.lstat().st_mtime > KEEP.total_seconds():
                yield path


def unsigned(folder: Path, named: Collection[str], now: datetime) -> Iterator[Path]:
    """What lies in the synced folder and no tap asked for. By the time it came to this PC, not the
    file's own one: the laptop can have been off for days."""
    if not folder.is_dir() or folder.resolve() != folder:  # a link: hubd would empty another one
        return
    for path in folder.iterdir():
        if path.name.startswith(".") or path.name in named:  # `.`: Syncthing is writing it
            continue
        with suppress(OSError):
            if now.timestamp() - path.lstat().st_ctime > UNSIGNED.total_seconds():
                yield path
