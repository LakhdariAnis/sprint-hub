from datetime import date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from hubd import days
from hubd.model import DayPlan, DayProject, State
from hubd.states import InvalidTransition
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


def lane(goal: str, mode: str = "with-me", project: str = "demo") -> DayProject:
    return DayProject(project=project, mode=mode, goal=goal)


def test_lane_steps_run_from_the_first_open_step_to_the_goal(vault: Path) -> None:
    index = load_vault(vault)  # sprint 1: 101 todo, 102 doing, 103 done, 104 changes, 105 approved
    assert [e.step.step for e in days.lane_steps(index, lane("102"))] == ["101", "102"]
    assert [e.step.step for e in days.lane_steps(index, lane("104"))] == ["101", "102", "104"]


def test_a_goal_outside_the_sprint_or_project_is_refused(vault: Path) -> None:
    (vault / "projects/demo/steps/201.md").write_text(
        "---\nstep: 201\ntitle: Next\nstate: todo\n---\n"
    )
    index = load_vault(vault)
    cases = {
        "201": "demo 201 is in sprint 2, not the current sprint 1",
        "103": "demo 103 is done: a goal is todo, changes, doing or done today",
        "105": "demo 105 is approved",
        "999": "demo has no step 999",
    }
    for goal, why in cases.items():
        with pytest.raises(InvalidTransition, match=why):
            days.check(index, plan(projects=[lane(goal)]), DAY)
    with pytest.raises(InvalidTransition, match="no project nope"):
        days.check(index, plan(projects=[lane("101", project="nope")]), DAY)
    days.check(index, plan(projects=[lane("104")]), DAY)


def test_a_step_done_today_may_be_the_goal(vault: Path) -> None:
    index = load_vault(vault)  # 103's run: 2026-10-15 22:10, 42 min: it ended the 15th
    days.check(index, plan(projects=[lane("103")]), date(2026, 10, 15))
    with pytest.raises(InvalidTransition):
        days.check(index, plan(projects=[lane("103")]), date(2026, 10, 16))


def test_a_bad_mode_is_refused() -> None:
    with pytest.raises(ValidationError, match="mode"):
        plan(projects=[{"project": "demo", "mode": "vibe", "goal": "101"}])
    with pytest.raises(ValidationError, match="twice"):
        plan(projects=[lane("101"), lane("102")])
    with pytest.raises(ValidationError, match="own time"):
        plan(own_time={"demo": 4})


def test_minutes_use_the_median_of_recorded_runs(vault: Path) -> None:
    index = load_vault(vault)  # runs: 42, 20 and 15 min (102's has no end yet)
    [view] = days.view(index, plan(projects=[lane("104")]))["projects"]
    assert view["minutes"] == 3 * 20
    assert view["steps"][0] == {"step": "101", "title": "Set up the repo"}
    index.steps = [e for e in index.steps if e.step.step in ("101", "102")]  # no run ended
    assert days.view(index, plan(projects=[lane("104")]))["projects"][0]["minutes"] == 2 * 13


def test_a_third_with_me_project_warns(vault: Path) -> None:
    index = load_vault(vault)
    two = [lane("101"), lane("101", project="b")]
    assert days.view(index, plan(projects=two))["warn"] is None
    three = days.view(index, plan(projects=[*two, lane("101", project="c")]))
    assert three["warn"] == "3 projects with me: more than 2"
    alone = days.view(index, plan(projects=[*two, lane("101", "alone", "c")]))
    assert alone["warn"] is None


def test_candidates_carry_the_last_mode_and_goal(vault: Path) -> None:
    index = load_vault(vault)
    index.days = {
        date(2026, 12, 13): plan(date=date(2026, 12, 13), projects=[lane("101", "alone")]),
        date(2026, 12, 14): plan(date=date(2026, 12, 14), projects=[]),
        date(2026, 12, 16): plan(date=date(2026, 12, 16), projects=[lane("104")]),
    }
    [demo] = [c for c in days.candidates(index, DAY) if c["project"] == "demo"]
    assert (demo["project"], demo["sprint"], demo["mode"], demo["goal"]) == (
        "demo",
        1,
        "alone",
        "101",
    )
    assert [s["step"] for s in demo["steps"]] == ["101", "102", "104"]
    assert demo["minutes"] == round(days.step_minutes(index, "demo"))
    index.days = {}
    assert {c["mode"] for c in days.candidates(index, DAY)} == {None}


def test_a_goal_done_that_day_stays_on_the_card(vault: Path) -> None:
    index = load_vault(vault)
    goal = next(e.step for e in index.steps if (e.project, e.step.step) == ("demo", "103"))
    index.days = {DAY: plan(projects=[lane("103")])}

    def offered() -> list[str]:
        [demo] = [c for c in days.candidates(index, DAY) if c["project"] == "demo"]
        return [s["step"] for s in demo["steps"]]

    assert "103" not in offered()  # done another day
    goal.runs[-1].started = datetime(2026, 12, 15, 11)
    assert offered() == ["101", "102", "103", "104"]


def test_a_sprint_all_done_is_not_the_current_one(vault: Path) -> None:
    index = load_vault(vault)
    for e in index.steps:
        if e.project == "demo" and e.step.state in days.OPEN:
            e.step.state = State.done
    index.steps[0].step.sprint = 2  # 101: still todo, in the next sprint
    index.steps[0].step.state = State.todo
    assert days.current_sprint(index, "demo") == 2


def test_shifts_and_a_night_past_midnight() -> None:
    day = plan(shifts={"day": "10-19", "night": "22-01"})
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m)  # noqa: E731
    assert days.shifts(day) == [(at(15, 10), at(15, 19), "day"), (at(15, 22), at(16, 1), "night")]
    assert [days.in_shift(day, at(*t)) for t in ((15, 9, 59), (15, 10), (15, 19), (16, 0, 30))] == [
        False,
        True,
        False,
        True,
    ]
    assert not days.in_shift(day, at(16, 1))
    assert days.next_shift(day, at(15, 19, 30)) == at(15, 22)
    assert days.next_shift(day, at(15, 23)) is None
    assert days.shifts(plan(shifts={"day": "8-24"})) == [(at(15, 8), at(16, 0), "day")]
