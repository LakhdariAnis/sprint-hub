"""`phone/inbox/`: what Anis tapped on the phone (docs/phone-format.md)."""

import hashlib
import hmac
import json
import re
import secrets
import stat
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from hubd.vault import _write_atomic

KEY = Path("~/.config/sprint-hub/phone.key").expanduser()
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # no I, L, O, U
VERSION = 1
MAX_BYTES = 32 * 1024
MAX_AGE = timedelta(days=7)
AHEAD = timedelta(hours=1)  # the phone's clock can be a bit off


class Dropped(Exception):
    """hubd cannot know that the file came from Anis: it goes, with no ack."""


class Refused(Exception):
    """It came from Anis, but it cannot be done; the text says why."""


class Tap(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: int
    id: str
    made_at: AwareDatetime
    action: str


class StepTap(Tap):
    project: str
    step: str
    done_at: AwareDatetime | None  # of the result Anis was looking at


class Checked(StepTap):
    action: Literal["checked"]


class Changes(StepTap):
    action: Literal["changes"]
    comment: str


class ApproveStep(StepTap):
    action: Literal["approve_step"]


class ApproveSprint(Tap):
    action: Literal["approve_sprint"]
    project: str
    sprint: int
    steps: dict[str, AwareDatetime | None]


ACTIONS: dict[str, type[Tap]] = {
    "checked": Checked,
    "changes": Changes,
    "approve_step": ApproveStep,
    "approve_sprint": ApproveSprint,
}


def pair(path: Path = KEY) -> str:
    """Make a new key, only Anis can read the file; returns the code to type on the phone."""
    key = "".join(secrets.choice(LETTERS) for _ in range(20))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # else the new file takes over the old one's mode
    _write_atomic(path, f"{key}\n".encode())
    return "-".join(re.findall("....", key))


def load_key(path: Path | None) -> str | None:
    """Read each time: `hubd phone pair` works while hubd runs. None: not paired."""
    try:
        key = path.read_text().strip() if path else ""
    except (OSError, ValueError):
        return None
    return key if re.fullmatch(f"[{LETTERS}]{{20}}", key) else None


def sign(key: str, text: str) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def key_check(key: str | None) -> str | None:
    return sign(key, "key")[:8] if key else None


def signed(path: Path, key: str | None) -> tuple[str, str]:
    """The id and the payload of an inbox file that Anis's phone signed; `Dropped` if it did not."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise Dropped("not a normal file")
    if info.st_size > MAX_BYTES:
        raise Dropped("over 32 KB")
    if key is None:
        raise Dropped("no phone is paired")
    try:
        file = json.loads(path.read_bytes())
        payload, sig = file["payload"], file["sig"]
        good = len(file) == 2 and hmac.compare_digest(sign(key, payload), sig)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise Dropped("not a signed tap") from None
    if not good:
        raise Dropped("a wrong signature")
    try:
        tap_id = json.loads(payload)["id"]
        known = re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", tap_id)
    except (ValueError, TypeError, KeyError, RecursionError):
        known = None
    if not known:  # signed, but there is no id to answer to
        raise Dropped("no usable id")
    return tap_id, payload


def parse(name: str, payload: str) -> Tap:
    """The tap in a signed payload of the file `<name>.json`; `Refused` if hubd cannot read it."""
    raw = json.loads(payload)
    version, action = raw.get("version"), raw.get("action")
    if type(version) is int and version > VERSION:
        raise Refused("the app is newer than hubd: update hubd")
    if type(version) is not int or version != VERSION:
        raise Refused("hubd does not know this version of the format")
    if raw["id"] != name:
        raise Refused("the file's name is not its id")
    if not isinstance(action, str) or action not in ACTIONS:
        raise Refused(f"hubd does not know the action {action!r}")
    try:
        return ACTIONS[action].model_validate_json(payload)
    except ValidationError as exc:
        error = exc.errors()[0]
        field = ".".join(map(str, error["loc"]))
        what = {"missing": "is missing", "extra_forbidden": "is not known"}
        raise Refused(f"`{field}` {what.get(error['type'], 'has a wrong value')}") from None


def in_time(tap: Tap, now: datetime) -> None:
    if now - tap.made_at > MAX_AGE:
        raise Refused("older than 7 days")
    if tap.made_at - now > AHEAD:
        raise Refused("made in the future: look at the clock of the phone")


def main() -> int:
    code = pair()
    print(f"Type this code in the app on the phone:\n\n    {code}\n")
    print("A phone paired before has to be paired again. The app needs `phone = true` in hub.toml.")
    return 0
