"""Step 1002: the internship routes read the `type: internship` project's folder."""

import re
import shutil
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.internship import CHECK_REPLIES, FIXTURE, parse_replies
from hubd.notify import NullNotifier
from hubd.runners.fake import FakeRunner

PROJECT = "---\nname: Internship\nmodel: sonnet\nmerge: manual\ntype: internship\n{path}---\n"


def client(vault: Path, path: str | None = "path: internship\n") -> TestClient:
    if path is not None:
        (vault / "projects" / "internship").mkdir()
        (vault / "projects" / "internship" / "project.md").write_text(PROJECT.format(path=path))
        shutil.copytree(FIXTURE, vault / "internship")
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=0), NullNotifier())
    c = TestClient(create_app(hub))
    c.events = events = []  # type: ignore[attr-defined]  # the `internship` events hubd emitted
    emit = hub.emit
    hub.emit = lambda e: (events.append(e) if e["type"] == "internship" else None, emit(e))
    return c


def test_mails_without_their_body(vault: Path) -> None:
    mails = client(vault).get("/internship/mails").json()
    assert len(mails) == 9
    assert mails[1] == {
        "folder": "to-check",
        "file": "followups/nordlab-meyer.md",
        "followup": True,
        "to": "k.meyer@nordlab.example",
        "subject": "Re: Internship request: SLAM and mobile robots (2027)",
        "row": 2,
        "attachments": ["internship/cv/Demo_CV.pdf"],
        "command": "",
    }


def test_one_mail_with_its_body_a_followup_too(vault: Path) -> None:
    c = client(vault)
    mail = c.get("/internship/mails/to-check/acme-robotics.md").json()
    assert mail["row"] == 0 and "embedded robotics at Acme Robotics" in mail["body"]
    assert c.get("/internship/mails/sent/followups/sensorwerk.md").json()["followup"] is True


def test_only_a_to_send_mail_has_the_send_command(vault: Path) -> None:
    c = client(vault)
    cmd = c.get("/internship/mails/to-send/tinyedge.md").json()["command"]
    assert cmd == "python3 internship/send_mail.py --send internship/outreach/to-send/tinyedge.md"
    by_folder = {m["folder"]: m["command"] for m in c.get("/internship/mails").json()}
    assert by_folder["to-check"] == by_folder["sent"] == by_folder["replies"] == ""


def test_one_mail_outside_the_folders_is_404(vault: Path) -> None:
    c = client(vault)
    for url in ("drafts/acme-robotics.md", "to-check/missing.md", "to-check/..%2Ftracker.csv"):
        assert c.get(f"/internship/mails/{url}").status_code == 404, url


def test_tracker_and_searches(vault: Path) -> None:
    c = client(vault)
    tracker = c.get("/internship/tracker").json()
    assert tracker["columns"][6] == "chance" and len(tracker["rows"]) == 12
    assert tracker["rows"][5] == {
        "cells": tracker["rows"][5]["cells"],
        "application": True,
        "lead": True,
    }
    assert tracker["rows"][5]["cells"]["company"] == "Portal Systems"
    searches = c.get("/internship/searches").json()
    assert [s["date"][:10] for s in searches] == ["2026-12-07", "2026-11-24", "2026-11-10"]


def test_an_absolute_path_is_read_as_is(vault: Path, tmp_path: Path) -> None:
    shutil.copytree(FIXTURE, tmp_path / "elsewhere")
    c = client(vault, f"path: {tmp_path / 'elsewhere'}\n")
    assert len(c.get("/internship/searches").json()) == 3


def test_no_internship_project_is_404(vault: Path) -> None:
    c = client(vault, None)
    for url in ("mails", "mails/sent/x.md", "tracker", "searches"):
        r = c.get(f"/internship/{url}")
        assert r.status_code == 404 and "no internship project" in r.json()["detail"]


def test_an_internship_project_without_a_path_is_404(vault: Path) -> None:
    r = client(vault, "").get("/internship/tracker")
    assert r.status_code == 404 and "no `path:`" in r.json()["detail"]


ACME = {"company": "Acme Robotics", "role": "Embedded robotics internship"}


def test_edit_a_row_changes_only_its_cells(vault: Path) -> None:
    c = client(vault)
    path = vault / "internship" / "tracker.csv"
    before = path.read_text()
    change = {"status": "planned", "chance": "high", "follow_up_date": "2027-01-05"}
    r = c.patch("/internship/tracker/0", json={**ACME, **change, "notes": "Best\nfit, ROS 2"})
    assert r.status_code == 200, r.text
    assert r.json()["cells"]["notes"] == "Best fit, ROS 2"
    old = before.splitlines()[1]
    new = "Acme Robotics,Embedded robotics internship,Germany,https://acme-robotics.example/jobs,"
    new += "demo scan,5,high,yes,,planned,,2027-01-05,"
    new += '"HR, jobs@acme-robotics.example","Best fit, ROS 2"'
    assert path.read_text() == before.replace(old, new)
    assert c.events == [{"type": "internship"}]
    c.patch("/internship/tracker/0", json={**ACME, "follow_up_date": ""})
    assert c.get("/internship/tracker").json()["rows"][0]["cells"]["follow_up_date"] == ""


def test_edit_refuses_an_unknown_status_a_moved_row_a_bad_date(vault: Path) -> None:
    c = client(vault)
    path = vault / "internship" / "tracker.csv"
    before = path.read_bytes()
    r = c.patch("/internship/tracker/0", json={**ACME, "status": "won"})
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "unknown status 'won': one of closed, drafted, dropped, hold-account, hold-ros2, new, "
        "planned, processing, rejected, sent"
    )
    r = c.patch("/internship/tracker/1", json={**ACME, "chance": "high"})
    assert r.status_code == 409 and "reload" in r.json()["detail"]
    assert c.patch("/internship/tracker/99", json={**ACME, "chance": "x"}).status_code == 409
    assert (
        c.patch("/internship/tracker/0", json={**ACME, "follow_up_date": "soon"}).status_code == 422
    )
    assert path.read_bytes() == before and c.events == []


def test_checked_moves_to_send_with_note_path_and_planned(vault: Path) -> None:
    c = client(vault)
    folder = vault / "internship"
    path = folder / "tracker.csv"
    path.write_text(path.read_text().replace("Best fit;", "outreach/to-check/acme-robotics.md;"))
    before = path.read_text()
    r = c.post("/internship/mails/acme-robotics.md/checked")
    assert r.status_code == 200, r.text
    assert r.json()["folder"] == "to-send" and r.json()["row"] == 0
    assert not (folder / "outreach/to-check/acme-robotics.md").exists()
    assert (folder / "outreach/to-send/acme-robotics.md").is_file()
    assert path.read_text() == before.replace(",drafted,", ",planned,").replace(
        "outreach/to-check/acme", "outreach/to-send/acme"
    )
    assert c.events == [{"type": "internship"}]


def test_checked_keeps_followups_and_a_status_that_is_not_drafted(vault: Path) -> None:
    c = client(vault)
    folder = vault / "internship"
    before = (folder / "tracker.csv").read_bytes()
    r = c.post("/internship/mails/followups/nordlab-meyer.md/checked")
    assert r.status_code == 200 and r.json()["file"] == "followups/nordlab-meyer.md"
    assert (folder / "outreach/to-send/followups/nordlab-meyer.md").is_file()
    assert (folder / "tracker.csv").read_bytes() == before  # `sent` stays `sent`


def test_checked_from_another_folder_is_409(vault: Path) -> None:
    c = client(vault)
    r = c.post("/internship/mails/tinyedge.md/checked")
    assert (
        r.status_code == 409 and r.json()["detail"] == "tinyedge.md is in to-send/, not to-check/"
    )
    assert c.post("/internship/mails/missing.md/checked").status_code == 404
    assert c.post("/internship/mails/..%2Ftracker.csv/checked").status_code == 404
    assert (vault / "internship/outreach/to-send/tinyedge.md").is_file() and c.events == []


def log_sent(vault: Path, name: str) -> None:
    """As `send_mail.py --send` logs a mail (CRLF, as Python's csv writes it)."""
    with (vault / "internship/sent-log.csv").open("a", newline="") as f:
        f.write(f"2026-12-16,{name},hello@tinyedge.example,Initiative application\r\n")


def test_sent_moves_only_once_the_log_has_it(vault: Path) -> None:
    c = client(vault)
    folder = vault / "internship"
    r = c.post("/internship/mails/tinyedge.md/sent")
    assert r.status_code == 409 and r.json()["detail"] == "not in sent-log yet"
    assert (folder / "outreach/to-send/tinyedge.md").is_file() and c.events == []
    log_sent(vault, "sent/tinyedge.md")
    r = c.post("/internship/mails/tinyedge.md/sent")
    assert r.status_code == 200 and r.json()["folder"] == "sent"
    assert (folder / "outreach/sent/tinyedge.md").is_file()
    assert not (folder / "outreach/to-send/tinyedge.md").exists()
    assert c.events == [{"type": "internship"}]


def test_sent_keeps_followups_and_the_tracker(vault: Path) -> None:
    c = client(vault)
    folder = vault / "internship"
    before = (folder / "tracker.csv").read_bytes()
    c.post("/internship/mails/followups/nordlab-meyer.md/checked")
    log_sent(vault, "sent/followups/nordlab-meyer.md")
    r = c.post("/internship/mails/followups/nordlab-meyer.md/sent")
    assert r.status_code == 200 and r.json()["file"] == "followups/nordlab-meyer.md"
    assert (folder / "outreach/sent/followups/nordlab-meyer.md").is_file()
    assert (folder / "tracker.csv").read_bytes() == before


def test_sent_already_moved_by_send_mail_is_ok_a_reply_is_409(vault: Path) -> None:
    c = client(vault)
    r = c.post("/internship/mails/nordlab-meyer.md/sent")
    assert r.status_code == 200 and r.json()["folder"] == "sent"
    (vault / "internship/outreach/sent/sensorwerk.md").unlink()
    r = c.post("/internship/mails/sensorwerk.md/sent")
    assert r.status_code == 409 and r.json()["detail"] == "sensorwerk.md is in replies/"
    assert c.post("/internship/mails/missing.md/sent").status_code == 404


def test_sent_without_a_log_is_409(vault: Path) -> None:
    c = client(vault)
    (vault / "internship/sent-log.csv").unlink()
    assert c.post("/internship/mails/tinyedge.md/sent").json()["detail"] == "not in sent-log yet"


def test_a_chat_runs_in_the_internship_folder(vault: Path) -> None:
    """1007: `r` opens a chat on the project; it has a `path:`, not a `repo:`."""
    c = client(vault)
    assert c.get("/projects/internship/context").status_code == 200
    r = c.post("/chats", json={"project": "internship", "model": "sonnet", "effort": "medium"})
    assert r.status_code == 200
    assert r.json()["context"] is not None
    c.post(f"/chats/{r.json()['id']}/stop")


def test_replies_confirm_and_skip(vault: Path) -> None:
    c = client(vault)
    got = c.get("/internship/replies").json()
    assert got["errors"] == []
    assert [(r["id"], r["state"]) for r in got["replies"]] == [
        ("2026-12-15-1", "open"),
        ("2026-12-15-2", "open"),
    ]
    done = c.post("/internship/replies/2026-12-15-2/confirm").json()
    assert (done["state"], done["answered"]) == ("confirmed", str(date.today()))
    assert got["replies"][0]["answered"] == ""
    assert c.get("/internship/tracker").json()["rows"][6]["cells"]["status"] == "processing"
    assert c.post("/internship/replies/2026-12-15-1/skip").json()["state"] == "skipped"
    assert c.get("/internship/tracker").json()["rows"][2]["cells"]["status"] == "sent"
    assert len(c.events) == 2
    assert c.post("/internship/replies/2026-12-15-1/confirm").status_code == 409
    assert c.post("/internship/replies/nope/skip").status_code == 404


def test_a_broken_replies_file_is_an_error_line(vault: Path) -> None:
    c = client(vault)
    (vault / "internship" / "outreach" / "replies" / "2026-12-16.md").write_text("## X\noops\n")
    got = c.get("/internship/replies").json()
    assert got["errors"] == [
        {"file": "2026-12-16.md", "line": 2, "error": "not a `- key: value` line"}
    ]
    assert len(got["replies"]) == 2


def test_check_replies_step_made_once_a_day_and_run_in_the_folder(vault: Path) -> None:
    c = client(vault)
    step = c.post("/internship/replies/step").json()
    assert (step["step"], step["state"], step["sprint"]) == ("1", "todo", 1)
    assert step["title"] == f"Check replies {date.today()}"
    command = vault / "internship" / ".claude" / "commands" / "sprint-1.md"
    assert command.read_text() == CHECK_REPLIES
    assert c.post("/internship/replies/step").json()["step"] == "1"
    # No repo: it runs in the folder (before 1008 this was 409 "no repo to run in").
    assert c.post("/steps/internship/1/start").json()["state"] == "doing"


def test_tomorrows_card_gets_its_own_days_step_and_lists_it(vault: Path) -> None:
    c = client(vault)
    step = c.post("/internship/replies/step?day=2026-12-20").json()
    assert step["title"] == "Check replies 2026-12-20"
    card = next(
        x for x in c.get("/days/2026-12-20/candidates").json() if x["project"] == "internship"
    )
    assert [x["step"] for x in card["steps"]] == [step["step"]]


def test_the_template_asks_for_the_format_the_parser_reads() -> None:
    example = CHECK_REPLIES.split("# Replies <today>", 1)[1].split("\n   The new status")[0]
    text = example.replace("<the row number>", "2").replace(
        "<YYYY-MM-DD the reply came>", "2026-12-14"
    )
    text = re.sub(r"<YYYY-MM-DD;[^>]*>", "2027-01-15", text).replace(
        "<the row's status now, as written> → <new status>", "sent → rejected"
    )
    replies, error = parse_replies("2026-12-16.md", text)
    assert error is None and [(r.row, r.old, r.new) for r in replies] == [(2, "sent", "rejected")]
    for rule in ("Never send", "Write only `outreach/replies/<today>.md`", "sent-log.csv"):
        assert rule in CHECK_REPLIES


def test_search_prompt_has_the_rows_to_skip_and_nothing_private(vault: Path) -> None:
    c = client(vault)
    prompt = c.get("/internship/searches/prompt").json()["prompt"]
    for want in (
        "embedded systems, robotics and edge AI:",
        "Unpaid roles.",
        "Countries: Germany + Luxembourg only.",
        "- Acme Robotics: Embedded robotics internship",
        "| company | role | country | link | source | fit_1to5 | chance | paid | deadline |",
    ):
        assert want in prompt, want
    rows = c.get("/internship/tracker").json()["rows"]
    private = ("contact", "notes", "status")
    for value in (r["cells"][k] for r in rows for k in private if k != "status"):
        assert not value or value not in prompt, value
    for gone in ("@", "see CLAUDE.md", "SEARCH-STATE", "No follow-ups", "Demo Student", "drafted"):
        assert gone not in prompt, gone


def test_search_prompt_is_built_from_the_files_each_time(vault: Path) -> None:
    c = client(vault)
    (vault / "internship" / "SEARCH.md").unlink()
    with (vault / "internship" / "tracker.csv").open("a") as f:
        f.write("New Co,Firmware intern,Germany,,,,,,,new,,,,\n")
    prompt = c.get("/internship/searches/prompt").json()["prompt"]
    assert "- New Co: Firmware intern" in prompt and "What to look for" not in prompt
