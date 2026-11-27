"""Step 660: `POST /projects/{name}/explainer` writes `explainer.md` through a ChatRunner."""

import asyncio
import subprocess
from pathlib import Path

import frontmatter
from fastapi.testclient import TestClient
from test_api_chats import until

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.demo import demo_app
from hubd.explainer import Explainers, _Job, problems
from hubd.runners.fake import GRAPH_COMMAND, FakeChat
from hubd.vault import save_graph


def client(hub: Hub, delay: float = 0, graph: bool = True) -> tuple[TestClient, list[dict]]:
    """A client on the demo project (graph on) and the `explainer_*` events hubd emitted."""
    if graph:
        save_graph(hub.vault / "projects" / "demo" / "project.md", True)
        hub._reload_all()
    events: list[dict] = []
    emit = hub.emit
    hub.emit = lambda e: (events.append(e) if e["type"].startswith("explainer") else None, emit(e))
    return TestClient(create_app(hub, chat=lambda on: FakeChat(on, delay=delay))), events


def test_it_lands_next_to_project_md_with_progress_and_done(vault: Path, hub: Hub) -> None:
    c, events = client(hub)
    with c:
        assert c.post("/projects/demo/explainer").status_code == 202
        until(lambda: events and events[-1]["type"] in ("explainer_done", "explainer_failed"))
    path = vault / "projects" / "demo" / "explainer.md"
    assert [e["type"] for e in events] == [
        "explainer_started",
        "explainer_progress",
        "explainer_done",
    ]
    assert events[-1]["path"] == str(path) and events[-1]["cost_usd"] == 0.02
    meta = frontmatter.load(path).metadata
    assert meta["model"] == hub.index.projects["demo"].model and meta["cost"] == 0.02
    assert set(meta) >= {"written", "commit", "model", "type", "cost"}


def test_a_write_carries_the_graphs_weak_spots_with_no_extra_event(hub: Hub) -> None:
    c, events = client(hub)
    with c:
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_done")
        text = c.get("/projects/demo/explainer").json()["text"]
    assert text.count("```weakspots-graph\n- ") == 1 and text.index("## Weak spots") < text.index(
        "```weakspots-graph"
    ) < text.index("## How to run")
    assert [e["type"] for e in events] == [
        "explainer_started",
        "explainer_progress",
        "explainer_done",
    ]


def test_a_second_post_while_one_runs_is_409(hub: Hub) -> None:
    c, events = client(hub, delay=0.2)
    with c:
        assert c.post("/projects/demo/explainer").status_code == 202
        second = c.post("/projects/demo/explainer")
        assert second.status_code == 409 and "being written" in second.json()["detail"]
        until(lambda: events and events[-1]["type"] == "explainer_done")
        assert c.post("/projects/demo/explainer").status_code == 202  # done: it may run again


def test_no_graph_or_no_project_is_404(hub: Hub) -> None:
    c, _ = client(hub, graph=False)
    with c:
        assert "has no graph" in c.post("/projects/demo/explainer").json()["detail"]
        assert c.post("/projects/nope/explainer").status_code == 404


def test_it_only_reads_the_graph() -> None:
    graph = Path("/g/graph.json")
    ex = Explainers(lambda on: FakeChat(on), lambda e: None)
    ex.jobs["c1"] = _Job("demo", graph)
    command = GRAPH_COMMAND.replace("graph.json", str(graph))

    def ask(tool: str, given: dict) -> str:
        return asyncio.run(ex.ask("c1", tool, given))["behavior"]

    assert ask("Bash", {"command": command}) == "allow"
    assert ask("Bash", {"command": "rm -rf /"}) == "deny"
    assert ask("Write", {"file_path": "/r/a.py"}) == "deny"
    assert asyncio.run(ex.ask("other", "Bash", {"command": command}))["behavior"] == "deny"


def test_an_error_fails_it_and_writes_nothing(vault: Path, hub: Hub) -> None:
    c, events = client(hub)
    with c:
        app_explainers = c.app.state.explainers
        original = app_explainers.runner.send

        async def broken(chat_id: str, text: str) -> None:
            await app_explainers.on_event(chat_id, {"type": "error", "message": "claude died"})

        app_explainers.runner.send = broken
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_failed")
        app_explainers.runner.send = original
    assert events[-1]["reason"] == "claude died"
    assert not (vault / "projects" / "demo" / "explainer.md").exists()


def test_fake_chat_answers_the_prompt_with_the_fixed_explainer(vault: Path, hub: Hub) -> None:
    c, events = client(hub)
    with c:
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_done")
    doc = frontmatter.load(vault / "projects" / "demo" / "explainer.md")
    assert events[-1]["problems"] == [] and problems(doc.content.split("\n", 2)[-1]) == []
    assert doc.metadata["type"] == "app" and doc.metadata["guessed"] is True  # demo has no type:
    assert doc.content.startswith("> Type guessed by Claude: app.")
    assert "## Glossary" in doc.content and "```stages" in doc.content


def test_demo_mode_writes_the_fake() -> None:
    with TestClient(demo_app()) as c:
        assert c.post("/projects/demo/explainer").status_code == 202
        vault = c.app.state.chats.vault
        path = vault / "projects" / "demo" / "explainer.md"
        until(lambda: path.exists())
        assert "## In one sentence" in path.read_text()


def commit(repo: Path, message: str) -> None:
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", message], check=True)


def test_get_is_empty_before_and_the_page_with_its_frontmatter_after(hub: Hub) -> None:
    c, events = client(hub)
    with c:
        assert c.get("/projects/demo/explainer").json() == {"exists": False, "writing": False}
        assert (repo := hub.repo("demo")) and commit(repo, "first") is None
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_done")
        got = c.get("/projects/demo/explainer").json()
        assert c.get("/projects/nope/explainer").status_code == 404
    assert got["exists"] and got["type"] == "app" and got["cost"] == 0.02
    assert "## In one sentence" in got["text"] and "```stages" in got["text"]
    assert got["commit"] and got["stale"] is False


def test_get_says_stale_when_the_repo_moved_on(hub: Hub) -> None:
    c, events = client(hub)
    with c:
        repo = hub.repo("demo")
        assert repo
        commit(repo, "first")
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_done")
        assert c.get("/projects/demo/explainer").json()["stale"] is False
        commit(repo, "later")
        assert c.get("/projects/demo/explainer").json()["stale"] is True


def test_patch_saves_the_type_byte_safe_and_the_next_write_uses_it(vault: Path, hub: Hub) -> None:
    path = vault / "projects" / "demo" / "project.md"
    c, events = client(hub)
    before = path.read_bytes()  # after the client turned the graph on
    with c:
        got = c.patch("/projects/demo", json={"type": "robotics"}).json()
        assert got["type"] == "robotics" and hub.index.projects["demo"].type == "robotics"
        assert path.read_text().count("type: robotics") == 1
        assert c.patch("/projects/demo", json={"type": "ml"}).json()["type"] == "ml"
        assert c.patch("/projects/demo", json={"type": "spaceship"}).status_code == 422
        assert c.patch("/projects/nope", json={"type": "ml"}).status_code == 404
        c.post("/projects/demo/explainer")
        until(lambda: events and events[-1]["type"] == "explainer_done")
        assert c.get("/projects/demo/explainer").json()["type"] == "ml"
    assert path.read_bytes().replace(b"type: ml\n", b"") == before  # only that line differs
