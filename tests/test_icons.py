"""`icons.txt` and the icon a project's name gets."""

import pytest
from test_phone_format import ICON, load

from hubd.icons import DEFAULT, FILE, ICONS, WORDS, suggest


def test_every_icon_is_9_by_9_and_drawn_once() -> None:
    assert 30 <= len(ICONS) <= 40
    assert DEFAULT in ICONS
    assert all(ICON.fullmatch(pixels) for pixels in ICONS.values())
    assert len(set(ICONS.values())) == len(ICONS)


def test_a_word_picks_one_icon() -> None:
    heads = [b.split("\n")[0] for b in FILE.read_text().strip().split("\n\n")[1:]]
    words = [w for head in heads for w in head.replace(":", " ").split()]
    assert sorted(words) == sorted(WORDS)


def test_the_example_file_has_these_icons() -> None:
    names = {"demo": "play", "internship": "briefcase", "notes": "notes", "robot-arm": "arm"}
    for project in load("state.json")["projects"]:
        assert project["icon"] == ICONS[names[project["id"]]]


@pytest.mark.parametrize(
    ("names", "icon"),
    [
        (("ros2_car", "ros2-car"), "car"),  # the last word says what it is
        (("robot arm",), "arm"),
        (("Robot telemetry",), "chart"),
        (("Sprint Hub", "sprint-hub-v2"), "list"),
        (("Something", "web-site"), "web"),  # the name says nothing, the id does
        (("Scarab",), "folder"),  # no parts of words
        (("",), "folder"),
    ],
)
def test_suggest(names: tuple[str, ...], icon: str) -> None:
    assert suggest(*names) == icon
