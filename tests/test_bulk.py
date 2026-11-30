import asyncio
import json
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_sprint_branch import STEPS, git, make_hub, step_file
from test_sprint_branch import repo as repo  # its fixture: steps 201, 202 (sprint 2) and x1

from hubd import bulk
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition


def add_step(vault: Path, repo: Path, step_id: str) -> None:
    (vault / STEPS / f"{step_id}.md").write_text(step_file(step_id, f"step/{step_id}-s"))
    (repo / "sprint" / f"{step_id}-s.md").write_text(f"# Step {step_id}\n\n## Tasks\n- Do it\n")


@pytest.fixture
def state(vault: Path, repo: Path) -> Path:
    """`review: sprint`, steps 201-203 of sprint 2; 101 (by: me, sprint 1) is out of the way."""
    (vault / STEPS / "101.md").unlink()
    add_step(vault, repo, "203")
    make_hub(vault, "sprint")
    return vault / "state" / "bulk.json"


def new_hub(vault: Path, state: Path | None = None) -> Hub:
    return Hub(vault, lambda ended: FakeRunner(ended, delay=60), Recorder(), state=state)


def test_only_bulk_runs_get_the_rules(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, "sprint")
    asyncio.run(hub.start("demo", "201", in_bulk=True))
    asyncio.run(hub.start("demo", "202"))
    first, second = (s for s, _ in hub.runner.started)
    assert hub.runner.bulk == {first: bulk.rules("201")}
    assert "sprint/bulk/201-decisions.md" in bulk.rules("201")
    assert second not in hub.runner.bulk


def test_bulk_needs_review_sprint(vault: Path, repo: Path) -> None:
    with TestClient(create_app(make_hub(vault, None))) as client:
        r = client.post("/projects/demo/bulk", json={"count": 2})
    assert r.status_code == 409 and r.json()["detail"] == "bulk needs review: sprint"


def test_bulk_queues_in_id_order_and_starts_the_first(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    answer = asyncio.run(hub.bulk("demo", 2))
    assert answer == {"queued": ["201", "202"], "ended_by": None, "sprint": 2}
    assert hub.bulk_status("demo") == {
        "queue": ["202"],
        "running": "201",
        "sprint": 2,
        "stopped": None,
    }
    [(session, prompt)] = hub.runner.started
    assert prompt.startswith("/sprint-201 ") and session in hub.runner.bulk
    with pytest.raises(InvalidTransition, match="has a bulk run going"):
        asyncio.run(hub.bulk("demo", 1))


def test_bulk_no_ends_the_list(vault: Path, repo: Path, state: Path) -> None:
    spec = repo / "sprint" / "202-b.md"
    spec.write_text(spec.read_text() + "\nBulk: no — discussion\n")
    hub = new_hub(vault)
    answer = asyncio.run(hub.bulk("demo", 3))
    assert answer["queued"] == ["201"]
    assert answer["ended_by"] == {"step": "202", "reason": "discussion"}


def test_bulk_no_parse() -> None:
    assert bulk.bulk_no("# x\nBulk: no — Anis places the code\n") == "Anis places the code"
    assert bulk.bulk_no("Bulk: no\n") == "Bulk: no"
    assert bulk.bulk_no("Bulk: nope\nBulk: yes\n") is None
    assert bulk.bulk_no(None) is None


def test_bulk_folder_made_and_ignored_once(vault: Path, repo: Path, state: Path) -> None:
    asyncio.run(new_hub(vault).bulk("demo", 1))
    assert (repo / "sprint" / "bulk").is_dir()
    assert (repo / ".gitignore").read_text() == "sprint/bulk/\n"
    bulk.prepare(repo)
    assert (repo / ".gitignore").read_text() == "sprint/bulk/\n"
    git(repo, "check-ignore", "-q", "sprint/bulk/201-decisions.md")


def test_bulk_folder_not_added_when_sprint_ignored(vault: Path, repo: Path) -> None:
    (repo / ".gitignore").write_text("sprint/")
    bulk.prepare(repo)
    assert (repo / ".gitignore").read_text() == "sprint/"


def test_delete_empties_the_queue(vault: Path, repo: Path, state: Path) -> None:
    with TestClient(create_app(new_hub(vault))) as client:
        r = client.post("/projects/demo/bulk", json={"count": 3})
        assert r.json()["queued"] == ["201", "202", "203"]
        r = client.delete("/projects/demo/bulk")
        assert r.json()["queue"] == [] and r.json()["running"] == "201"  # the step goes on
        assert client.get("/projects/demo/bulk").json()["queue"] == []
        assert client.get("/steps/demo/201").json()["state"] == "doing"


def test_restart_keeps_the_queue(vault: Path, repo: Path, state: Path) -> None:
    asyncio.run(new_hub(vault, state).bulk("demo", 3))
    assert json.loads(state.read_text())["demo"]["queue"] == ["202", "203"]
    again = new_hub(vault, state)
    assert again.bulk_status("demo")["queue"] == ["202", "203"]
    assert again.bulk_status("demo")["running"] == "201"
