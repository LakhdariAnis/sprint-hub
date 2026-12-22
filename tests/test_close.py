import subprocess
from datetime import date
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient

from hubd import close
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.states import InvalidTransition
from hubd.vault import _load_step

TODAY = date(2026, 11, 17)
HEAD = (
    "# Demo\n\nSome text | with a pipe.\n\n## Sprints\n\n"
    "| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n"
    "|---|---|---|---|---|---|---|---|\n"
)
ROWS = (
    "| 1 | personal | 2026-W46 | 0.2.0 | Core  |  10 h | | current |\n"
    "| 2 | personal | 2026-W47 | 0.2.0 | Next | ~8 h | | planned |\n"
)
TAIL = "\nAfter the table.\n\n## Sprint 1 — steps\n\n| # | File |\n|---|---|\n| 101 | x |\n"
PROGRESS = (
    "# Progress\n\nDated log.\n\n"
    "## 2026-11-16 — Step 105 approved (branch step/105-x)\n\nTime: 1.5 h (agent 1 h)\n\n"
    "## 2026-11-15 — Step 101 built (branch step/101-x)\n\n- Built: things.\n\n"
    "## 2026-11-14 — Step 101 approved\n\nTime: 9 h (agent 9 h)\n\n"
    "## 2026-11-13 — Step 102 built\n\n- Built: no time here.\n"
)


@pytest.fixture
def repo(hub: Hub) -> Path:
    """demo-repo with a sprint table and a PROGRESS log; sprint 1 holds 101-105, 105 approved."""
    repo = hub.vault / "demo-repo"
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS + TAIL)
    (repo / "sprint" / "PROGRESS.md").write_text(PROGRESS)
    return repo


def plan(hub: Hub, number: int = 1, own: float | None = None) -> close.Closed:
    tables, _ = hub.sprint_tables()
    return close.plan(hub.repo("demo"), "demo", number, own, hub.index.steps, tables)  # type: ignore[arg-type]


def test_step_times_take_the_newest_entry_of_each_step() -> None:
    assert close.step_times(PROGRESS) == {"105": 1.5, "101": 9.0}


def test_sums_without_own_hours(hub: Hub, repo: Path) -> None:
    c = plan(hub)
    assert c.hours == {"101": 9.0, "105": 1.5}
    assert c.no_time == ["102", "103", "104"]  # counted 0
    assert (c.actual, c.own_hours, c.planned) == (10.5, None, 10.0)
    assert c.moved == ["101", "102", "103", "104"]  # all but the approved 105
    assert (c.next, c.next_status) == (2, "current")
    assert (c.factor, c.factor_sprints, c.factor_from) == (1.05, 1, "project")


def test_next_stays_planned_while_another_sprint_is_current(hub: Hub, repo: Path) -> None:
    third = "| 3 | personal | 2026-W48 | 0.2.0 | Later | 8 h | | planned |\n"
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS + third + TAIL)
    assert close._next_status(repo, 2, "planned") == "planned"  # 2 ran parallel, 1 still goes
    assert close._next_status(repo, 1, "planned") == "current"


def test_own_hours_are_added(hub: Hub, repo: Path) -> None:
    c = plan(hub, own=2)
    assert (c.actual, c.own_hours) == (12.5, 2)
    assert c.factor == 1.25


def test_plan_with_steps_about_to_be_approved(hub: Hub, repo: Path) -> None:
    tables, _ = hub.sprint_tables()
    approving = {i: 0.5 for i in ("101", "102", "103", "104")}
    c = close.plan(hub.repo("demo"), "demo", 1, None, hub.index.steps, tables, approving)  # type: ignore[arg-type]
    assert c.moved == [] and c.no_time == []
    assert c.hours == {"101": 0.5, "102": 0.5, "103": 0.5, "104": 0.5, "105": 1.5}
    assert c.actual == 3.5


def test_missing_next_row_refuses(hub: Hub, repo: Path) -> None:
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS.split("\n")[0] + "\n")
    with pytest.raises(InvalidTransition, match="Sprint 2 has no row"):
        plan(hub)


def test_last_sprint_with_nothing_to_move_closes(hub: Hub, repo: Path) -> None:
    c = plan(hub, 2)  # sprint 2 has no step, so it needs no sprint 3 row
    assert (c.moved, c.next_status, c.actual) == ([], None, 0)


def test_a_closed_next_sprint_takes_no_steps(hub: Hub, repo: Path) -> None:
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS.replace("| planned |", "| closed |"))
    with pytest.raises(InvalidTransition, match="Sprint 2 is closed"):
        plan(hub)


def test_closed_sprint_refuses(hub: Hub, repo: Path) -> None:
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS.replace("| current |", "| closed |"))
    with pytest.raises(InvalidTransition, match="already closed"):
        plan(hub)


def test_unknown_sprint_refuses(hub: Hub, repo: Path) -> None:
    with pytest.raises(InvalidTransition, match="no Sprint 9 row"):
        plan(hub, 9)


def test_tracked_sprint_folder_refuses(hub: Hub, repo: Path) -> None:
    for args in (("init", "-q"), ("add", "sprint/README.md")):
        subprocess.run(["git", *args], cwd=repo, check=True)
    with pytest.raises(InvalidTransition, match="tracked by git"):
        plan(hub)


def test_plan_writes_nothing(hub: Hub, repo: Path) -> None:
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    plan(hub, own=2)
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before


def test_write_changes_only_the_cells(hub: Hub, repo: Path) -> None:
    close.write(repo, plan(hub, own=2), TODAY)
    text = (repo / "sprint" / "README.md").read_text()
    assert (
        text
        == HEAD
        + ROWS.replace("| | current |", "| 12.5 h | closed |").replace("| planned |", "| current |")
        + TAIL
    )


def test_next_row_not_right_after_stays_planned(hub: Hub, repo: Path) -> None:
    rows = ROWS.split("\n")
    other = "| 7 | work | 2026-W47 | 0.1.0 | Other | 3 h | | planned |"
    (repo / "sprint" / "README.md").write_text(HEAD + "\n".join([rows[0], other, rows[1]]) + "\n")
    c = plan(hub)
    assert c.next_status == "planned"
    close.write(repo, c, TODAY)
    assert "| Next | ~8 h | | planned |" in (repo / "sprint" / "README.md").read_text()


def test_progress_entry_on_top(hub: Hub, repo: Path) -> None:
    close.write(repo, plan(hub, own=2), TODAY)
    text = (repo / "sprint" / "PROGRESS.md").read_text()
    assert text == PROGRESS.replace(
        "## 2026-11-16",
        "## 2026-11-17 — Sprint 1 closed\n\n"
        "- Planned 10 h, actual 12.5 h (steps 10.5 h, Anis's own 2 h).\n"
        "- No `Time:` line, counted 0: 102, 103, 104.\n"
        "- Moved to Sprint 2: 101, 102, 103, 104.\n"
        "- Calibration factor: 1.25 (last 1 closed sprints, project).\n\n"
        "## 2026-11-16",
        1,
    )


def test_progress_file_missing_is_made(hub: Hub, repo: Path) -> None:
    (repo / "sprint" / "PROGRESS.md").unlink()
    c = plan(hub)
    assert (c.hours, c.actual) == ({}, 0)
    close.write(repo, c, TODAY)
    assert (
        (repo / "sprint" / "PROGRESS.md")
        .read_text()
        .startswith("# Progress\n\n## 2026-11-17 — Sprint 1 closed\n")
    )


def test_api_preview_writes_nothing(hub: Hub, repo: Path) -> None:
    files = [*repo.rglob("*"), *(hub.vault / "projects").rglob("*")]
    before = {p: p.read_bytes() for p in files if p.is_file()}
    client = TestClient(create_app(hub))
    for _ in range(2):
        r = client.get("/projects/demo/sprints/1/close", params={"own_hours": 2})
        assert r.status_code == 200
        assert (r.json()["actual"], r.json()["moved"]) == (12.5, ["101", "102", "103", "104"])
    assert {p: p.read_bytes() for p in files if p.is_file()} == before


def test_api_close_moves_the_steps(hub: Hub, repo: Path) -> None:
    client = TestClient(create_app(hub))
    r = client.post("/projects/demo/sprints/1/close", json={"own_hours": 2})
    assert (r.status_code, r.json()["actual"], r.json()["factor"]) == (200, 12.5, 1.25)
    steps = hub.vault / "projects" / "demo" / "steps"
    for step_id in ("101", "102", "103", "104"):
        assert _load_step(steps / f"{step_id}.md").sprint == 2
        assert "\nsprint: 2\n" in (steps / f"{step_id}.md").read_text()
    assert _load_step(steps / "105.md").sprint is None  # approved: stays, nothing written
    assert {e.step.step for e in hub.index.steps if e.step.sprint == 2} >= {"101", "104"}
    again = client.post("/projects/demo/sprints/1/close", json={"own_hours": 2})
    assert (again.status_code, again.json()["detail"]) == (409, "Sprint 1 is already closed")


def report_with_video(hub: Hub, project: str, step_id: str) -> Path:
    folder = hub.vault / "projects" / project / "reports" / step_id
    folder.mkdir(parents=True)
    for name in ("report.md", "1.png", "demo.mp4", "two.webm"):
        (folder / name).write_text(f"{step_id} {name}")
    return folder


def test_close_moves_only_that_sprints_videos(hub: Hub, repo: Path) -> None:
    done = report_with_video(hub, "demo", "105")  # approved in sprint 1
    others = [
        report_with_video(hub, "demo", "104"),  # unfinished: goes on in sprint 2
        report_with_video(hub, "demo", "201"),  # no step of sprint 1
        report_with_video(hub, "other", "105"),  # the same id in another project
    ]
    with TestClient(create_app(hub)) as client:
        assert client.get("/projects/demo/sprints/1/close").status_code == 200
        assert len(list(done.iterdir())) == 4  # the preview moves nothing
        assert client.post("/projects/demo/sprints/1/close").status_code == 200
        media = client.get("/steps/demo/105/report").json()["media"]
        assert client.get("/steps/demo/105/media/demo.mp4").status_code == 404
    assert sorted(p.name for p in done.iterdir()) == ["1.png", "report.md"]
    laptop = repo / "sprint" / "archive" / "sprint-1" / "media"
    assert {str(p.relative_to(laptop)): p.read_text() for p in laptop.rglob("*.*")} == {
        "105/demo.mp4": "105 demo.mp4",
        "105/two.webm": "105 two.webm",
    }
    assert all(len(list(folder.iterdir())) == 4 for folder in others)
    assert media == [
        {"name": "1.png", "note": None},
        {"name": "demo.mp4", "note": "on the laptop only"},
        {"name": "two.webm", "note": "on the laptop only"},
    ]


def test_a_video_that_cannot_move_stays_and_the_sprint_still_closes(
    hub: Hub, repo: Path, notifier: Recorder
) -> None:
    done = report_with_video(hub, "demo", "105")
    laptop = repo / "sprint" / "archive" / "sprint-1" / "media" / "105"
    laptop.mkdir(parents=True)
    (laptop / "demo.mp4").write_text("another file of that name")
    (laptop / "two.webm.tmp").mkdir()  # the copy fails half way
    r = TestClient(create_app(hub)).post("/projects/demo/sprints/1/close")
    assert r.status_code == 200
    assert (done / "demo.mp4").read_text() == "105 demo.mp4"
    assert (done / "two.webm").read_text() == "105 two.webm"
    assert (laptop / "demo.mp4").read_text() == "another file of that name"
    assert [title for title, _ in notifier.sent] == ["Video not moved"] * 2


def test_api_refusals(hub: Hub, repo: Path) -> None:
    client = TestClient(create_app(hub))
    assert client.post("/projects/nope/sprints/1/close").status_code == 404
    assert client.post("/projects/demo/sprints/1/close", json={"own_hours": -1}).status_code == 422
    (repo / "sprint" / "README.md").write_text(HEAD + ROWS.split("\n")[0] + "\n")
    r = client.post("/projects/demo/sprints/1/close")
    assert r.status_code == 409 and "Sprint 2 has no row" in r.json()["detail"]


def _own(hub: Hub, **by_day: dict[str, float]) -> None:
    from hubd.model import DayPlan

    for day, own in by_day.items():
        d = date.fromisoformat(day.replace("d", "").replace("_", "-"))
        hub.index.days[d] = DayPlan(date=d, own_time=own)


def _clear_runs(hub: Hub) -> None:
    for e in hub.index.steps:  # the fixture's own runs would widen the sprint's dates
        e.step.runs = []


def _ran(hub: Hub, step: str, started: str, minutes: int) -> None:
    from datetime import datetime

    from hubd.model import Run

    entry = next(e for e in hub.index.steps if e.project == "demo" and e.step.step == step)
    entry.step.runs.append(
        Run(started=datetime.fromisoformat(started), model="x", session="s", minutes=minutes)
    )


def test_own_time_sums_over_the_sprints_dates(hub: Hub, repo: Path) -> None:
    _clear_runs(hub)
    _ran(hub, "101", "2026-11-10T10:00", 30)
    _ran(hub, "102", "2026-11-12T23:50", 30)  # ends on the 13th
    _own(
        hub,
        d2026_11_09={"demo": 3},  # before the sprint
        d2026_11_10={"demo": 1},
        d2026_11_11={"other": 2},  # a day without the project adds 0
        d2026_11_13={"demo": 0.5},
        d2026_11_14={"demo": 2},  # after
    )
    tables, _ = hub.sprint_tables()
    c = close.plan(
        hub.repo("demo"),
        "demo",
        1,
        None,
        hub.index.steps,
        tables,
        None,
        hub.index.days,  # type: ignore[arg-type]
    )
    assert (c.own_sum, c.own_days) == (1.5, 2)
    assert (c.own_from, c.own_to) == (date(2026, 11, 10), date(2026, 11, 13))


def test_own_time_is_zero_without_runs_or_days(hub: Hub, repo: Path) -> None:
    _clear_runs(hub)
    c = plan(hub)
    assert (c.own_sum, c.own_from, c.own_to, c.own_days) == (0, None, None, 0)


def test_close_preview_carries_the_own_time_sum(hub: Hub, repo: Path) -> None:
    _clear_runs(hub)
    _ran(hub, "101", "2026-11-10T10:00", 30)
    _own(hub, d2026_11_10={"demo": 2})
    body = TestClient(create_app(hub)).get("/projects/demo/sprints/1/close").json()
    assert (body["own_sum"], body["own_from"], body["own_days"]) == (2, "2026-11-10", 1)
    assert body["own_hours"] is None  # the box is the UI's to fill
