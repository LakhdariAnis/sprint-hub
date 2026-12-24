"""`~/Hub/hub.toml`: hubd settings. A missing file means all defaults."""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError, field_validator

from hubd.room import SIZES
from hubd.vault import _write_atomic


class Settings(BaseModel):
    # argv that opens a terminal in `{cwd}`; the claude command is appended to it.
    terminal: list[str] = ["xdg-terminal-exec", "--dir={cwd}"]
    # Deadline reminders are sent from this hour on (local time), never earlier that day.
    reminder_hour: int = 9
    # A popup when a step run or a chat ends its turn or waits for a permission.
    notify_waiting: bool = True
    # Write `phone/state.json` and the step chats in the vault for the Android app, and act on the
    # taps in `phone/inbox/` (docs/phone-format.md).
    phone: bool = False
    # GB of RAM for all step runs together: a step that hubd starts by itself waits until it fits.
    runs_ram_gb: float = 9
    # The same while Anis is at the PC (the profile Laptop, 1405), so his browser has room.
    laptop_ram_gb: float = 4.5
    # GB of RAM that stay free on the PC after such a start.
    free_ram_gb: float = 2
    # Under this many GB free on the disk of a project's repo, none of its steps starts by itself.
    free_disk_gb: float = 10
    # The general folders where the phone can open a chat without a project: name -> folder. The
    # phone only sends the name.
    places: dict[str, str] = {
        "personal": "~/Projects/personal",
        "benwhispers": "~/Work/benwhispers",
    }

    @field_validator("terminal")
    @classmethod
    def _cwd(cls, argv: list[str]) -> list[str]:
        if not any("{cwd}" in arg for arg in argv):
            raise ValueError("must contain {cwd}, the folder the terminal opens in")
        return argv

    @field_validator("reminder_hour")
    @classmethod
    def _hour(cls, hour: int) -> int:
        if not 0 <= hour <= 23:
            raise ValueError("must be 0–23")
        return hour

    @field_validator("runs_ram_gb", "laptop_ram_gb")
    @classmethod
    def _runs(cls, gb: float) -> float:
        if not SIZES["small"] <= gb <= 1000:  # nan too: TOML has it
            raise ValueError("must be 1.5–1000 GB: a small step takes 1.5")
        return gb

    @field_validator("free_ram_gb", "free_disk_gb")
    @classmethod
    def _free(cls, gb: float) -> float:
        if not 0 <= gb <= 1000:
            raise ValueError("must be 0–1000 GB")
        return gb

    @field_validator("places")
    @classmethod
    def _places(cls, places: dict[str, str]) -> dict[str, str]:
        for name, folder in places.items():
            if not re.fullmatch(r"\w[\w -]{0,29}", name):
                raise ValueError("a name is 1–30 letters, digits, spaces, - or _")
            if not folder.startswith(("/", "~/")):
                raise ValueError(f"the folder of {name} must start with / or ~/")
        return places


@dataclass
class Current:
    """What hubd runs with now. `error`: why hub.toml could not be read, so these are defaults."""

    settings: Settings
    error: str | None = None


def reason(exc: ValidationError) -> str:
    """`reminder_hour: must be 0–23`, one line per bad field."""
    return "; ".join(
        f"{'.'.join(map(str, e['loc']))}: {str(e['msg']).removeprefix('Value error, ')}"
        for e in exc.errors()
    )


def load_settings(path: Path) -> Settings:
    if not path.is_file():
        return Settings()
    return Settings.model_validate(tomllib.loads(path.read_text()))


def load_current(path: Path) -> Current:
    """Like `load_settings`, but a file that does not parse gives defaults and the reason."""
    try:
        return Current(load_settings(path))
    except ValidationError as exc:
        return Current(Settings(), f"{path}: {reason(exc)}")
    except (OSError, ValueError) as exc:  # TOMLDecodeError, bad UTF-8
        return Current(Settings(), f"{path}: {exc}")


def has_comments(path: Path) -> bool:
    """A save rewrites the file from the settings: comments and other keys go."""
    try:
        return "#" in path.read_text()
    except OSError:
        return False


def save_settings(path: Path, settings: Settings) -> None:
    # JSON strings are TOML strings for what a terminal argv or a folder holds.
    places = ", ".join(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in settings.places.items())
    text = (
        f"terminal = {json.dumps(settings.terminal)}\n"
        f"reminder_hour = {settings.reminder_hour}\n"
        f"notify_waiting = {json.dumps(settings.notify_waiting)}\n"
        f"phone = {json.dumps(settings.phone)}\n"
        f"runs_ram_gb = {settings.runs_ram_gb}\n"
        f"laptop_ram_gb = {settings.laptop_ram_gb}\n"
        f"free_ram_gb = {settings.free_ram_gb}\n"
        f"free_disk_gb = {settings.free_disk_gb}\n"
        f"places = {{ {places} }}\n"
    )
    if path.exists():
        _write_atomic(path, text.encode())
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
