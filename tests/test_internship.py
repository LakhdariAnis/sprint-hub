import shutil
from pathlib import Path

import pytest

from hubd import internship
from hubd.internship import (
    FIXTURE,
    Conflict,
    FakeInternship,
    FolderInternship,
    Search,
    edit_tracker,
    parse_searches,
)


@pytest.fixture
def folder(tmp_path: Path) -> FolderInternship:
    """A copy of the fixture: the tests may change it."""
    shutil.copytree(FIXTURE, tmp_path / "internship")
    return FolderInternship(tmp_path / "internship")


def test_mails_of_every_folder_with_followups(folder: FolderInternship) -> None:
    mails = folder.mails()
    assert [(m.folder, m.file) for m in mails] == [
        ("to-check", "acme-robotics.md"),
        ("to-check", "followups/nordlab-meyer.md"),
        ("to-check", "lakeside-lab.md"),
        ("to-send", "no-row.md"),
        ("to-send", "tinyedge.md"),
        ("sent", "followups/sensorwerk.md"),
        ("sent", "nordlab-meyer.md"),
        ("sent", "sensorwerk.md"),
        ("replies", "sensorwerk.md"),
    ]
    assert [m.followup for m in mails[:3]] == [False, True, False]


def test_mail_fields_and_its_tracker_row(folder: FolderInternship) -> None:
    mail = folder.mail("to-check", "acme-robotics.md")
    assert mail.to == "jobs@acme-robotics.example"
    assert mail.subject == "Internship request: embedded robotics (2027, 3+ months)"
    assert mail.body.startswith("Dear team,") and mail.body.endswith("Demo Student")
    assert folder.tracker().rows[mail.row].cells["company"] == "Acme Robotics"
    assert folder.mail("to-send", "no-row.md").row is None


def test_link_ignores_case_and_needs_the_whole_address(folder: FolderInternship) -> None:
    path = folder.root / "outreach" / "to-send" / "tinyedge.md"
    path.write_text(path.read_text().replace("hello@tinyedge.example", "HELLO@TinyEdge.example"))
    assert folder.mail("to-send", "tinyedge.md").row == 3
    path.write_text(path.read_text().replace("HELLO@TinyEdge.example", "lo@tinyedge.example"))
    assert folder.mail("to-send", "tinyedge.md").row is None


@pytest.mark.parametrize(
    ("folder_name", "file"),
    [
        ("drafts", "acme-robotics.md"),
        ("to-check", "../to-send/tinyedge.md"),
        ("to-check", "followups/../../sent/sensorwerk.md"),
        ("to-check", "acme-robotics.txt"),
        ("to-check", "missing.md"),
    ],
)
def test_mail_outside_the_folders_is_none(folder: FolderInternship, folder_name, file) -> None:
    assert folder.mail(folder_name, file) is None


def test_tracker_keeps_every_column_and_chance_as_written(folder: FolderInternship) -> None:
    path = folder.root / "tracker.csv"
    lines = path.read_text().splitlines()
    lines[0] += ",ref"
    lines[1] += ",A-1"
    path.write_text("\n".join(lines) + "\n")
    tracker = folder.tracker()
    assert tracker.columns[-2:] == ["notes", "ref"]
    assert tracker.rows[0].cells["ref"] == "A-1" and tracker.rows[1].cells["ref"] == ""
    assert [r.cells["chance"] for r in tracker.rows[:4]] == ["good", "medium", "low-med", "medium"]
    assert tracker.rows[2].cells["notes"] == "Mobile robots, SLAM"  # a quoted comma


def test_applications_have_no_email_leads_are_open(folder: FolderInternship) -> None:
    rows = folder.tracker().rows
    apps = [r.cells["company"] for r in rows if r.application]
    assert apps == [
        "Portal Systems",
        "Formwerk Institute",
        "North Robotics",
        "Cloud Account Ltd",
        "Dropped Co",
        "Closed GmbH",
    ]
    closed = {r.cells["status"] for r in rows if not r.lead}
    assert closed == {"rejected", "dropped", "closed"}
    assert sum(r.lead for r in rows) == 9


def test_searches_are_the_table_rows(folder: FolderInternship) -> None:
    runs = folder.searches()
    assert len(runs) == 3
    assert runs[0] == Search(
        "2026-12-07 (2) (posted jobs, Sonnet)",
        "8 web searches (DE embedded, ROS 2, TinyML)",
        "2 added: Portal Systems, Formwerk Institute. Dropped: Dropped Co (Dutch)",
    )


def test_a_pipe_in_the_last_cell_stays_in_it() -> None:
    text = "| Date | What | New |\n|---|---|---|\n| 2026-12-01 | web | a | b |\n"
    assert parse_searches(text) == [Search("2026-12-01", "web", "a | b")]


def test_missing_files_read_as_empty(tmp_path: Path) -> None:
    empty = FolderInternship(tmp_path)
    assert empty.mails() == [] and empty.searches() == []
    assert empty.tracker().rows == [] and empty.mail("sent", "x.md") is None


def test_fake_is_a_copy_of_the_fixture(tmp_path: Path) -> None:
    fake = FakeInternship(tmp_path / "demo")
    assert len(fake.mails()) == 9 and len(fake.searches()) == 3
    assert {r.cells["status"] for r in fake.tracker().rows} >= {"new", "sent", "rejected"}


# As Anis's file is: CRLF, a cell quoted that need not be, a quoted newline, a short row.
CRLF = (
    "company,role,status,notes\r\n"
    '"Acme",Intern,new,"a, b"\r\n'
    'Nordlab,"SLAM\nintern",drafted,"say ""hi"""\r\n'
    "\r\n"
    "Short,Row\r\n"
)


def test_edit_changes_only_that_cell(tmp_path: Path) -> None:
    path = tmp_path / "tracker.csv"
    path.write_bytes(CRLF.encode())
    edit_tracker(path, {1: {"status": "planned"}})
    assert path.read_bytes() == CRLF.replace("drafted", "planned").encode()
    edit_tracker(path, {0: {"notes": 'one "more", line'}, 2: {"notes": "x"}})
    assert path.read_bytes().decode() == (
        CRLF.replace("drafted", "planned")
        .replace('"a, b"', '"one ""more"", line"')
        .replace("Short,Row", "Short,Row,,x")
    )


def test_fixture_round_trip_is_byte_identical(folder: FolderInternship) -> None:
    path = folder.root / "tracker.csv"
    before = path.read_bytes()
    edit_tracker(path, {3: {"chance": "high"}})
    edit_tracker(path, {3: {"chance": "medium"}})
    assert path.read_bytes() == before


def test_a_write_that_would_add_or_drop_a_row_fails(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "tracker.csv"
    path.write_bytes(CRLF.encode())
    monkeypatch.setattr(internship, "_quote", lambda v: v)  # a newline left unquoted: a new row
    with pytest.raises(Conflict, match="other rows"):
        edit_tracker(path, {0: {"notes": "a\nb"}})
    for edits, why in (({5: {"notes": "x"}}, "no row 5"), ({0: {"chance": "x"}}, "no column")):
        with pytest.raises(Conflict, match=why):
            edit_tracker(path, edits)
    assert path.read_bytes() == CRLF.encode()
    assert list(tmp_path.iterdir()) == [path]  # no temp file left


def test_a_move_whose_tracker_write_fails_moves_back(folder: FolderInternship, monkeypatch) -> None:
    def fail(*_) -> None:
        raise Conflict("no")

    monkeypatch.setattr(internship, "edit_tracker", fail)
    with pytest.raises(Conflict):
        folder.check("acme-robotics.md")  # drafted: its row changes
    assert folder.mail("to-check", "acme-robotics.md") and not folder.mail(
        "to-send", "acme-robotics.md"
    )


def test_a_move_never_overwrites(folder: FolderInternship) -> None:
    shutil.copy(folder.root / "outreach/to-check/lakeside-lab.md", folder.root / "outreach/to-send")
    with pytest.raises(Conflict, match="there already"):
        folder.check("lakeside-lab.md")
    assert folder.mail("to-check", "lakeside-lab.md")
