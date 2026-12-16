"""Step 1002: the internship routes read the `type: internship` project's folder."""

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.internship import FIXTURE
from hubd.notify import NullNotifier
from hubd.runners.fake import FakeRunner

PROJECT = "---\nname: Internship\nmodel: sonnet\nmerge: manual\ntype: internship\n{path}---\n"


def client(vault: Path, path: str | None = "path: internship\n") -> TestClient:
    if path is not None:
        (vault / "projects" / "internship").mkdir()
        (vault / "projects" / "internship" / "project.md").write_text(PROJECT.format(path=path))
        shutil.copytree(FIXTURE, vault / "internship")
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=0), NullNotifier())
    return TestClient(create_app(hub))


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
    }


def test_one_mail_with_its_body_a_followup_too(vault: Path) -> None:
    c = client(vault)
    mail = c.get("/internship/mails/to-check/acme-robotics.md").json()
    assert mail["row"] == 0 and "embedded robotics at Acme Robotics" in mail["body"]
    assert c.get("/internship/mails/sent/followups/sensorwerk.md").json()["followup"] is True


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
