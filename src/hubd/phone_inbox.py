"""`phone/inbox/`: what Anis tapped on the phone (docs/phone-format.md)."""

import hashlib
import hmac
import re
import secrets
from pathlib import Path

from hubd.vault import _write_atomic

KEY = Path("~/.config/sprint-hub/phone.key").expanduser()
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # no I, L, O, U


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


def main() -> int:
    code = pair()
    print(f"Type this code in the app on the phone:\n\n    {code}\n")
    print("A phone paired before has to be paired again. The app needs `phone = true` in hub.toml.")
    return 0
