from datetime import date
from pathlib import Path

from hubd.weeks import Sprint, calibration, eta, parse_sprints, week_of

README = (Path(__file__).parent / "fixtures" / "sprints" / "README.md").read_text()


def test_parse_fixture() -> None:
    sprints, warnings = parse_sprints("p", README)
    assert [s.number for s in sprints] == [1, 2, 3, 4, 5, 6, 8]  # the `–` row is no sprint
    s1, s2, s3, _, _, s6, _ = sprints
    assert (s1.track, s1.planned, s1.actual, s1.status) == (
        "personal",
        13.5,
        5.75,
        "closed",
    )
    assert (s2.planned, s2.actual) == (20, None)  # "Anis not recorded" is not an actual
    assert (s3.planned, s3.actual) == (None, None)
    assert s6.track is None
    lines = [n for n, _ in warnings]
    assert lines == [21, 22, 24, 25, 26]
    assert "1 cells" in warnings[0][1]
    assert "track 'weekend'" in warnings[1][1]
    assert "status 'someday'" in warnings[2][1]
    assert "planned 'lots'" in warnings[3][1]
    assert "'ten'" in warnings[4][1]


def test_no_table_is_a_warning_not_a_crash() -> None:
    for text in ("", "# Title\n\nNo sprints here.\n", "## Sprints\n\nNothing yet.\n"):
        assert parse_sprints("p", text)[0] == []
        assert len(parse_sprints("p", text)[1]) == 1


def test_missing_column() -> None:
    sprints, warnings = parse_sprints(
        "p", "## Sprints\n\n| Sprint | Goal |\n|---|---|\n| 1 | x |\n"
    )
    assert sprints == []
    assert "lacks column track, planned, status" in warnings[0][1]


def test_week_edges() -> None:
    assert week_of(date(2026, 11, 2)) == "2026-W45"  # Monday
    assert week_of(date(2026, 11, 8)) == "2026-W45"  # Sunday
    assert week_of(date(2026, 11, 9)) == "2026-W46"
    assert week_of(date(2026, 12, 31)) == "2026-W53"  # the year changes inside a week
    assert week_of(date(2027, 1, 3)) == "2026-W53"
    assert week_of(date(2025, 12, 29)) == "2026-W01"


def test_week_column_is_optional_and_ignored() -> None:
    bare = "## Sprints\n\n| Sprint | Track | Planned | Status |\n|---|---|---|---|\n"
    old = "## Sprints\n\n| Sprint | Track | Week | Planned | Status |\n|---|---|---|---|---|\n"
    want = parse_sprints("p", bare + "| 1 | work | 5 h | current |\n")
    assert [s.number for s in want[0]] == [1] and want[1] == []
    for week in ("2026-W45", "", "TBD", "2026-W49 to W50 (before Sprint 4)", "soon"):
        assert parse_sprints("p", old + f"| 1 | work | {week} | 5 h | current |\n") == want


def sprint(n: int, track: str, status: str = "current", **kw) -> Sprint:
    base = dict(
        project="a",
        number=n,
        track=track,
        goal=f"goal {n}",
        planned=10.0,
        actual=None,
        status=status,
    )
    return Sprint(**{**base, **kw})


def test_calibration_without_data() -> None:
    assert calibration("a", {}) == (1.0, 0, "none")
    # Closed with "not recorded" hours does not count.
    assert calibration("a", {"a": [sprint(1, "work", "closed")]}) == (1.0, 0, "none")


def test_calibration_last_three_closed() -> None:
    closed = [
        sprint(n, "work", "closed", planned=10.0, actual=a)
        for n, a in ((4, 15.0), (1, 100.0), (3, 10.0), (2, 5.0))  # by number, not table order
    ]
    factor, used, source = calibration("a", {"a": closed})
    assert (factor, used, source) == (
        1.0,
        3,
        "project",
    )  # sprint 1 (100 h) is older than the last 3


def test_calibration_falls_back_on_the_track() -> None:
    tables = {
        "a": [sprint(1, "work", "planned")],
        "b": [sprint(1, "work", "closed", project="b", planned=10.0, actual=5.0)],
    }
    assert calibration("a", tables) == (0.5, 1, "track")


def test_eta() -> None:
    tables = {
        "a": [
            sprint(1, "work", "closed", planned=10.0, actual=5.0),
            sprint(2, "work", "current"),
            sprint(3, "work", "planned", planned=14.0),
            sprint(4, "work", "planned", planned=6.0),
            sprint(5, "work", "planned", planned=None),
        ]
    }
    e = eta("a", tables, [])
    assert (e["sprints"], e["raw_hours"], e["factor"], e["hours"]) == (4, 30.0, 0.5, 15.0)
    assert not {"week", "sunday", "flags"} & e.keys()
    assert list(e["status"].values()) == ["closed", "current", "planned", "planned", "planned"]


def test_eta_no_data() -> None:
    e = eta("a", {"a": [sprint(1, "work")]}, [])
    assert (e["factor"], e["factor_from"]) == (1.0, "none")
    assert eta("a", {}, [])["data"] is False
