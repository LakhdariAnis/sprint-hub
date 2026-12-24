"""`PATCH /projects/<p>` with `parallel` (1204): the mark in project.md, until the sprint starts."""

from pathlib import Path

from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub


def test_mark_and_unmark_until_the_sprint_starts(vault: Path, hub: Hub) -> None:
    md = vault / "projects" / "demo" / "project.md"
    before = md.read_text()
    steps = sorted((vault / "projects" / "demo" / "steps").glob("*.md"))
    for path in steps:
        path.unlink()
    step = vault / "projects" / "demo" / "steps" / "201.md"
    step.write_text("---\nstep: 201\ntitle: A\nstate: todo\nby: claude\nsprint: 2\n---\n")
    md.write_text(before.replace("merge:", "review: sprint\nmerge:", 1))
    before = md.read_text()
    hub._reload_all()

    with TestClient(create_app(hub)) as client:

        def mark(sprint: int, on: bool):
            body = {"parallel": {"sprint": sprint, "on": on}}
            return client.patch("/projects/demo", json=body)

        assert mark(2, True).json()["parallel"] == [2]
        assert "parallel: [2]\n" in md.read_text()
        assert {p["id"]: p["parallel"] for p in client.get("/projects").json()}["demo"] == [2]
        assert mark(2, False).json()["parallel"] == []
        assert md.read_text() == before
        assert mark(9, True).status_code == 404

        step.write_text(step.read_text().replace("state: todo", "state: done"))
        hub._reload_all()
        refused = client.patch("/projects/demo", json={"parallel": {"sprint": 2, "on": True}})
        assert refused.status_code == 409
        assert "sprint 2 has started (step 201 is done)" in refused.json()["detail"]
        assert md.read_text() == before


def test_review_step_project_is_refused(hub: Hub) -> None:
    with TestClient(create_app(hub)) as client:
        refused = client.patch("/projects/demo", json={"parallel": {"sprint": 1, "on": True}})
        assert refused.status_code == 409
        assert "review: sprint" in refused.json()["detail"]
