"""Step 811a: `POST`/`GET /projects/{p}/sprints/{n}/report` with FakeChat."""

from pathlib import Path

import test_sprint_branch
import test_step_into_sprint
from fastapi.testclient import TestClient
from test_api_chats import until

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.fake import REPORT, FakeChat

repo = test_sprint_branch.repo  # a git repo, steps 201, 202 (sprint 2) and x1
sprint_hub = test_step_into_sprint.sprint_hub  # `review: sprint`, a third step 203
URL = "/projects/demo/sprints/2/report"


def client(hub: Hub, name: str | None = "Acme", delay: float = 0) -> tuple[TestClient, list]:
    """A client on demo (`client: <name>` unless None) and the `report_*` events hubd emitted."""
    if name:
        project = hub.vault / "projects" / "demo" / "project.md"
        project.write_text(project.read_text().replace("merge:", f"client: {name}\nmerge:"))
        hub._reload_all()
    events: list[dict] = []
    emit = hub.emit
    hub.emit = lambda e: (events.append(e) if e["type"].startswith("report") else None, emit(e))
    return TestClient(create_app(hub, chat=lambda on: FakeChat(on, delay=delay))), events


def written(c: TestClient, events: list, url: str = URL) -> None:
    events.clear()
    assert c.post(url).status_code == 202
    until(lambda: events and events[-1]["type"] in ("report_done", "report_failed"))
    assert events[-1]["type"] == "report_done", events


def test_client_report_lands_in_the_vault_with_its_cost(vault: Path, sprint_hub: Hub) -> None:
    c, events = client(sprint_hub)
    with c:
        assert c.get(URL).json() == {"exists": False, "writing": False, "client": "Acme"}
        written(c, events)
        got = c.get(URL).json()
    path = vault / "projects" / "demo" / "reports" / "sprint-2.md"
    assert path.is_file() and got["path"] == str(path)
    assert got["text"] == REPORT.strip() and got["cost"] == 0.02 and got["edited"] is False
    assert got["written_at"] and got["writing"] is False


def test_client_report_edited_is_refused_without_force(vault: Path, sprint_hub: Hub) -> None:
    c, events = client(sprint_hub)
    with c:
        written(c, events)
        written(c, events)  # not edited: a rewrite needs no force
        path = vault / "projects" / "demo" / "reports" / "sprint-2.md"
        path.write_text(path.read_text().replace("newest first", "newest first (mine)"))
        assert c.get(URL).json()["edited"] is True
        refused = c.post(URL)
        assert refused.status_code == 409 and "your edits are lost" in refused.json()["detail"]
        assert "(mine)" in path.read_text()
        written(c, events, URL + "?force=true")
        assert c.get(URL).json()["edited"] is False and "(mine)" not in path.read_text()


def test_client_report_no_client_is_409_no_project_404(sprint_hub: Hub) -> None:
    c, _ = client(sprint_hub, name=None)
    with c:
        for answer in (c.get(URL), c.post(URL)):
            assert answer.status_code == 409 and "has no client" in answer.json()["detail"]
        assert c.post("/projects/nope/sprints/2/report").status_code == 404


def test_client_report_one_at_a_time_and_no_sprint_404(sprint_hub: Hub) -> None:
    c, events = client(sprint_hub, delay=0.2)
    with c:
        assert c.post("/projects/demo/sprints/9/report").status_code == 404
        assert c.post(URL).status_code == 202
        second = c.post(URL)
        assert second.status_code == 409 and "being written" in second.json()["detail"]
        assert c.get(URL).json()["writing"] is True
        until(lambda: events and events[-1]["type"] == "report_done")


def test_client_report_put_saves_the_text_and_marks_it_edited(vault: Path, sprint_hub: Hub) -> None:
    c, events = client(sprint_hub)
    with c:
        assert c.put(URL, json={"text": "x"}).status_code == 404  # nothing written yet
        written(c, events)
        saved = c.put(URL, json={"text": "# Mine\n\nChanged.\n"})
        assert saved.status_code == 200 and saved.json()["edited"] is True
        got = c.get(URL).json()
        assert got["text"] == "# Mine\n\nChanged." and got["cost"] == 0.02 and got["written_at"]
        assert "Changed." in (vault / "projects/demo/reports/sprint-2.md").read_text()
        assert c.put(URL, json={"text": "  "}).status_code == 409
