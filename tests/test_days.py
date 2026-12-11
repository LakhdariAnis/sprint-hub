from datetime import date
from pathlib import Path

from hubd.model import DayPlan
from hubd.vault import load_day, load_vault, save_day

DAY = date(2026, 12, 15)


def plan(**extra: object) -> DayPlan:
    return DayPlan.model_validate(
        {
            "date": DAY,
            "shifts": {"day": "10-19"},
            "projects": [{"project": "demo", "mode": "with-me", "goal": "104"}],
            "own_time": {"demo": 0.5},
        }
        | extra
    )


def test_save_and_load_round_trip_keeps_the_body(vault: Path) -> None:
    path = vault / "days" / f"{DAY}.md"
    path.parent.mkdir()
    path.write_text("---\ndate: 2026-12-15\n---\nNotes of Anis.\n")
    save_day(vault, plan())
    assert load_day(path) == plan()
    text = path.read_text()
    assert text.endswith("---\nNotes of Anis.\n")
    assert "date: 2026-12-15\n" in text and "goal: '104'" in text


def test_a_missing_shifts_key_is_the_default_day(vault: Path) -> None:
    path = vault / "days" / f"{DAY}.md"
    path.parent.mkdir()
    path.write_text("---\nprojects:\n  - {project: demo, mode: alone, goal: 104}\n---\n")
    day = load_day(path)
    assert day.shifts == {"day": "10-19", "night": "22-01"}
    assert day.projects[0].goal == "104"


def test_a_broken_day_file_is_listed(vault: Path) -> None:
    (vault / "days").mkdir()
    (vault / "days" / f"{DAY}.md").write_text("---\nprojects: [{project: demo, mode: vibe}]\n---\n")
    (vault / "days" / "2026-12-16.md").write_text("---\ndate: 2026-12-17\n---\n")
    index = load_vault(vault)
    assert index.days == {}
    errors = [e for e in index.errors if e.path.parent.name == "days"]
    assert [(e.path.name, e.line) for e in errors] == [
        ("2026-12-15.md", 2),
        ("2026-12-16.md", None),
    ]
    assert "mode" in errors[0].message
