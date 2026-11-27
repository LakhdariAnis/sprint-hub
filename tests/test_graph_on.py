"""Step 655: `graph: on` per project, and the builds that keep it fresh."""

import asyncio
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_approve import repo  # noqa: F401 (fixture)

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.graph import Built, FakeGraph
from hubd.notify import NullNotifier
from hubd.runners.fake import FakeRunner
from hubd.vault import _load_project, save_graph

PROJECT = "---\r\nname: p\r\nmodel: sonnet  # kept\r\nmerge: manual\r\n---\r\nbody\r\n"


def test_graph_line_comes_and_goes_byte_safe(tmp_path: Path) -> None:
    path = tmp_path / "project.md"
    path.write_bytes(PROJECT.encode())
    assert _load_project(path).graph is False
    save_graph(path, True)
    assert b"graph: on\r\n" in path.read_bytes()
    assert _load_project(path).graph is True
    save_graph(path, True)
    assert path.read_bytes().count(b"graph:") == 1
    save_graph(path, False)
    assert path.read_bytes() == PROJECT.encode()


class Counting(FakeGraph):
    """A FakeGraph that counts builds and holds each one until `go` is set."""

    def __init__(self, reason: str | None = None) -> None:
        super().__init__()
        self.calls: list[tuple[Path, str | None]] = []
        self.go = threading.Event()
        self.go.set()
        self.why = reason

    def build(self, project_path: str | Path, project: str | None = None) -> Built:
        self.calls.append((Path(project_path), project))
        self.go.wait(5)
        return Built(reason=self.why) if self.why else super().build(project_path, project)


def turn_on(vault: Path, project: str = "demo") -> None:
    save_graph(vault / "projects" / project / "project.md", True)


async def settle(hub: Hub) -> None:
    while hub.builds:
        await asyncio.sleep(0.01)


def make(vault: Path, graph: Counting) -> tuple[Hub, list[dict]]:
    hub = Hub(vault, lambda ended: FakeRunner(ended, delay=0), NullNotifier(), graph=graph)
    events: list[dict] = []
    hub.emit = events.append  # type: ignore[method-assign]
    return hub, events


def test_off_never_builds(vault: Path) -> None:
    graph = Counting()
    hub, events = make(vault, graph)

    async def main() -> None:
        hub.rebuild("demo")
        await settle(hub)

    asyncio.run(main())
    assert graph.calls == [] and events == [] and hub.graphs == {}


def test_on_builds_once_with_status_and_events(vault: Path) -> None:
    turn_on(vault)
    graph = Counting()
    hub, events = make(vault, graph)
    hub.graphs.clear()  # FakeGraph has a graph for every project already

    async def main() -> None:
        hub.rebuild("demo")
        await settle(hub)

    asyncio.run(main())
    assert graph.calls == [(vault / "demo-repo", "demo")]
    assert [e["type"] for e in events] == ["graph_building", "graph_built"]
    assert hub.graphs["demo"]["state"] == "built" and hub.graphs["demo"]["nodes"] == 10


def test_builds_do_not_pile_up(vault: Path) -> None:
    turn_on(vault)
    graph = Counting()
    graph.go.clear()
    hub, _ = make(vault, graph)

    async def main() -> None:
        for _ in range(5):  # one runs, the other four ask become one more
            hub.rebuild("demo")
            await asyncio.sleep(0.01)
        graph.go.set()
        await settle(hub)

    asyncio.run(main())
    assert len(graph.calls) == 2


def test_a_failed_build_says_why(vault: Path) -> None:
    turn_on(vault)
    hub, events = make(vault, Counting(reason="graphify not on PATH"))

    async def main() -> None:
        hub.rebuild("demo")
        await settle(hub)

    asyncio.run(main())
    assert hub.graphs["demo"] == {"state": "failed", "reason": "graphify not on PATH"}
    assert events[-1] == {"type": "graph_failed", "project": "demo", **hub.graphs["demo"]}


def test_status_of_a_graph_built_before_hubd_started(vault: Path) -> None:
    turn_on(vault)
    hub, _ = make(vault, Counting())
    assert hub.graphs == {
        "demo": {"state": "built", "nodes": 10, "at": "2026-11-25T09:00:00+00:00"}
    }


def test_run_end_builds(vault: Path) -> None:
    turn_on(vault)
    graph = Counting()
    hub, _ = make(vault, graph)

    async def main() -> None:
        await hub.run_ended("3f2a…c91", "102")  # 102 is `doing` in the fixture
        await settle(hub)

    asyncio.run(main())
    assert graph.calls == [(vault / "demo-repo", "demo")]


def test_run_end_with_graph_off_builds_nothing(vault: Path) -> None:
    graph = Counting()
    hub, _ = make(vault, graph)

    async def main() -> None:
        await hub.run_ended("3f2a…c91", "102")
        await settle(hub)

    asyncio.run(main())
    assert graph.calls == []


@pytest.mark.usefixtures("repo")
def test_approve_and_merge_builds(vault: Path) -> None:
    turn_on(vault)
    graph = Counting()
    hub, _ = make(vault, graph)

    async def main() -> None:
        await hub.approve("demo", "103")
        await settle(hub)

    asyncio.run(main())
    assert graph.calls == [(vault / "demo-repo", "demo")]


def test_patch_turns_the_graph_on_with_a_first_build_and_off(vault: Path) -> None:
    graph = Counting()
    hub, _ = make(vault, graph)
    path = vault / "projects" / "demo" / "project.md"
    with TestClient(create_app(hub)) as client:
        assert client.patch("/projects/demo", json={"graph": True}).json()["graph"] is True
        assert "graph: on" in path.read_text()
        for _ in range(100):
            status = {p["id"]: p["graph_status"] for p in client.get("/projects").json()}["demo"]
            if status["state"] == "built":
                break
            time.sleep(0.01)
        assert status["nodes"] == 10 and graph.calls == [(vault / "demo-repo", "demo")]
        assert client.patch("/projects/demo", json={"graph": False}).json()["graph"] is False
        assert "graph" not in path.read_text()
        assert {p["id"]: p["graph_status"] for p in client.get("/projects").json()}["demo"] is None
    assert len(graph.calls) == 1


class Hubby(Counting):
    """A graph whose report names an import cycle."""

    def report(self, project: str) -> str:
        return "- 2-file cycle: `a.py -> b.py`\n"


def test_a_build_refreshes_the_weak_spots_block_and_nothing_else(vault: Path) -> None:
    turn_on(vault)
    page = vault / "projects" / "demo" / "explainer.md"
    claude = "---\ntype: app\n---\n## Weak spots\n\nClaude's own line.\n\n## How to run\n\nrun it\n"
    page.write_bytes(claude.encode())
    hub, events = make(vault, Hubby())

    async def build() -> None:
        hub.rebuild("demo")
        await settle(hub)

    asyncio.run(build())
    got = page.read_text()
    assert "- Import cycle: `a.py` → `b.py`." in got and "Claude's own line.\n" in got
    assert (
        got.replace("```weakspots-graph\n- Import cycle: `a.py` → `b.py`.\n```\n\n", "") == claude
    )
    assert [e["type"] for e in events] == ["graph_building", "graph_built", "explainer_weakspots"]
    asyncio.run(build())  # same facts: the file and the event stay quiet
    assert page.read_text() == got and events[-1]["type"] == "graph_built"


def test_a_build_without_an_explainer_writes_none(vault: Path) -> None:
    turn_on(vault)
    hub, events = make(vault, Hubby())

    async def build() -> None:
        hub.rebuild("demo")
        await settle(hub)

    asyncio.run(build())
    assert not (vault / "projects" / "demo" / "explainer.md").exists()
    assert [e["type"] for e in events] == ["graph_building", "graph_built"]
