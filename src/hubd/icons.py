"""The pixel icon of a project: `icons.txt`, the same ones for the PC app and the phone."""

import re
from pathlib import Path

FILE = Path(__file__).with_name("icons.txt")


def _load(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Name → pixels, rows joined by `|` (docs/phone-format.md), and word → name."""
    icons, words = {}, {}
    for block in text.strip().split("\n\n")[1:]:  # the first one is the explanation
        head, *rows = block.split("\n")
        name, _, picks = head.partition(":")
        icons[name] = "|".join(rows)
        words |= dict.fromkeys([name, *picks.split()], name)
    return icons, words


ICONS, WORDS = _load(FILE.read_text())
DEFAULT = "folder"


def suggest(*names: str) -> str:
    """The icon a project's name asks for: its last word that has one, "robot arm" is an arm."""
    for name in names:
        for word in reversed(re.findall(r"[^\W_]+", name.lower())):
            if word in WORDS:
                return WORDS[word]
    return DEFAULT
