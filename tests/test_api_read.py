import asyncio
from pathlib import Path

from conftest import Recorder
from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.icons import ICONS
from hubd.runners.fake import FakeRunner


def test_projects(hub: Hub) -> None:
    response = TestClient(create_app(hub)).get("/projects")
    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "broken",
            "name": "broken",
            "repo": None,
            "path": None,
            "base": "main",
            "workspace": None,
            "account": "claude",
            "model": "sonnet",
            "merge": "manual",
            "archived": False,
            "remote_control": False,
            "graph": False,
            "graph_docs": [],
            "type": None,
            "review": "step",
            "parallel": [],
            "client": None,
            "push": True,
            "color": "b",
            "short": "br",
            "color_set": None,
            "short_set": None,
            "icon": ICONS["folder"],
            "repo_missing": False,
            "graph_status": None,
        },
        {
            "id": "demo",
            "name": "demo",
            "repo": "demo-repo",
            "path": None,
            "base": "main",
            "workspace": None,
            "account": "claude",
            "model": "sonnet",
            "merge": "manual",
            "archived": False,
            "remote_control": False,
            "graph": False,
            "graph_docs": [],
            "type": None,
            "review": "step",
            "parallel": [],
            "client": None,
            "push": True,
            "color": "g",
            "short": "de",
            "color_set": None,
            "short_set": None,
            "icon": ICONS["play"],
            "repo_missing": False,
            "graph_status": None,
        },
    ]


def test_project_steps(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    steps = client.get("/projects/demo/steps").json()
    assert [(s["step"], s["state"]) for s in steps] == [
        ("101", "todo"),
        ("102", "doing"),
        ("103", "done"),
        ("104", "changes"),
        ("105", "approved"),
    ]
    assert steps[1]["tasks"] == [
        {"text": "Add the FastAPI app", "state": "done"},
        {"text": "Serve `/health`", "state": "doing"},
        {"text": "Test it", "state": "todo"},
    ]
    assert {s["sprint"] for s in steps} == {1}
    assert client.get("/projects/nope/steps").status_code == 404


def test_one_step_has_spec_checklist_runs_review(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    step = client.get("/steps/demo/102").json()
    assert step["spec"].startswith("# Step 102 — Serve the API\n")
    assert len(step["tasks"]) == 3
    assert step["runs"][0]["session"] == "3f2a…c91"
    assert step["review"] == {"verdict": None, "comment": "", "hours": None}
    assert step["path"] == str(hub.vault / "projects" / "demo" / "steps" / "102.md")
    assert client.get("/steps/demo/101").json()["spec"] is None
    assert client.get("/steps/demo/999").status_code == 404


def ids(steps: list[dict]) -> list[str]:
    return [s["step"] for s in steps]


def test_today(vault: Path) -> None:
    steps = vault / "projects" / "demo" / "steps"
    # 106 needs 104, which is not approved: blocked, so not in "next".
    (steps / "106.md").write_text("---\nstep: 106\ntitle: Later\nstate: todo\nneeds: [104]\n---\n")
    # 107 needs only approved 105, and has a due date: first in "next".
    (steps / "107.md").write_text(
        "---\nstep: 107\ntitle: Soon\nstate: todo\nneeds: [105]\ndue: 2026-10-20\n---\n"
    )
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=0), Recorder())
    today = TestClient(create_app(hub)).get("/today").json()
    assert ids(today["running"]) == ["102"]
    assert ids(today["review"]) == ["103"]
    assert ids(today["next"]) == ["107", "101", "104"]


def test_errors_show_the_broken_files(hub: Hub) -> None:
    errors = TestClient(create_app(hub)).get("/errors").json()
    assert errors == [
        {
            "path": "projects/broken/steps/201.md",
            "line": 3,
            "message": "bad YAML: mapping values are not allowed in this context",
        },
        {
            "path": "projects/broken/steps/202.md",
            "line": 4,
            "message": "state: Input should be 'todo', 'doing', 'done', 'changes' or 'approved'",
        },
        {"path": "projects/broken/steps/203.md", "line": None, "message": "title: Field required"},
    ]


def test_questions_lists_open_ones_only(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    assert client.get("/questions").json() == []  # no questions files = none
    path = hub.vault / "demo-repo" / "sprint" / "questions" / "102.md"
    path.parent.mkdir()
    path.write_text("# Step 102\n- [ ] Why?\n- [x] Done? → yes\n")
    asyncio.run(hub.reload(path))
    assert client.get("/questions").json() == [
        {"project": "demo", "step": "102", "title": "Serve the API", "text": "Why?"}
    ]


def test_sync_counts_conflict_copies(vault, hub) -> None:
    client = TestClient(create_app(hub))
    assert client.get("/sync").json() == {"conflicts": []}
    (vault / "deadlines.sync-conflict-20261116-120000-ABC.md").write_text("x")
    assert client.get("/sync").json() == {
        "conflicts": ["deadlines.sync-conflict-20261116-120000-ABC.md"]
    }


def test_sprint_branch_per_step(vault: Path) -> None:
    project = vault / "projects" / "demo" / "project.md"
    client = TestClient(
        create_app(Hub(vault, lambda ended: FakeRunner(ended, delay=0), Recorder()))
    )
    assert {s["sprint_branch"] for s in client.get("/projects/demo/steps").json()} == {None}
    project.write_text(
        project.read_text().replace("merge: manual", "merge: manual\nreview: sprint")
    )
    client = TestClient(
        create_app(Hub(vault, lambda ended: FakeRunner(ended, delay=0), Recorder()))
    )
    assert client.get("/steps/demo/102").json()["sprint_branch"] == "sprint/1"
