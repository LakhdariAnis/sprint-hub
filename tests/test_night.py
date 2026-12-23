"""What `scripts/night.py` calls a bad night. The night itself takes RAM: run it by hand."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "night.py"
spec = importlib.util.spec_from_file_location("night", SCRIPT)
night = sys.modules["night"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(night)
Job, problems = night.Job, night.problems

JOBS = {
    "1": Job("medium", 1),
    "2": Job("medium", 1),
    "3": Job("big", 1),
    "4": Job("small", 1, emulator=True),
    "5": Job("small", 1, emulator=True),
    "6": Job("small", 1),
}
GOOD = (
    "0 start 6, 0 start 1, 1 start 2, 2 down, 3 end 1, 4 up, 10 turn, 11 end 2, "
    "12 start 3, 15 end 3, 16 start 4, 17 end 4, 18 start 5, 19 end 5, 20 end 6"
)


def judge(text: str) -> list[str]:
    events = [line.split() for line in text.split(", ")]
    return problems([night.Event(float(at), *rest) for at, *rest in events], JOBS)


def test_a_good_night() -> None:
    assert judge(GOOD) == []


@pytest.mark.parametrize(
    ("was", "now", "said"),
    [
        ("12 start 3", "10.5 start 3", ["6 + 2 + 3 take 350 MB, over 300"]),
        ("17 end 4", "18.5 end 4", ["4 and 5 have the emulator at the same time"]),
        ("16 start 4, 17 end 4", "11.8 start 4, 11.9 end 4", ["4 started before the big step"]),
        ("10 turn, ", "", ["the big step got no turn"]),
        (", 19 end 5", "", ["5: 0 times end"]),
        ("3 end 1, 4 up", "3 up, 4 end 1", ["no run ended while hubd was down"]),
        ("15 end 3", "13 laptop, 15 end 3", []),  # what runs goes on
        ("10 turn", "8 laptop, 10 turn", ["6 + 3 take 250 MB, over 150"]),
        ("15 end 3", "14 failed 3, 15 end 3", ["3 could not do its work"]),
    ],
)
def test_a_bad_night(was: str, now: str, said: list[str]) -> None:
    assert was in GOOD
    found = judge(GOOD.replace(was, now))
    assert len(found) == len(said) and all(
        f.startswith(s) for f, s in zip(found, said, strict=True)
    )
