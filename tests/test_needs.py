"""Step dependencies (1112): what blocks a step, and what `start`, a bulk run and a lane do then."""

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_bulk import commit
from test_bulk import new_hub as bulk_hub
from test_bulk import state as state  # `review: sprint`, 201-203 of sprint 2 todo
from test_sprint_branch import STEPS, git
from test_sprint_branch import repo as repo

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.states import InvalidTransition


def needs(vault: Path, step_id: str, ids: str, steps: Path = STEPS) -> None:
    path = vault / steps / f"{step_id}.md"
    path.write_text(path.read_text().replace("by: claude", f"by: claude\nneeds: [{ids}]", 1))


def field(vault: Path, step_id: str, old: str, new: str) -> None:
    path = vault / STEPS / f"{step_id}.md"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))


def blocked(hub: Hub, step_id: str) -> tuple[list[str], str | None]:
    step = hub.step_json(hub.entry("demo", step_id))
    return step["blocked_by"], step["blocked_why"]


def test_no_needs_is_not_blocked(vault: Path, repo: Path, state: Path) -> None:
    assert blocked(bulk_hub(vault), "201") == ([], None)


def test_met_by_merge_not_by_checked(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    assert blocked(hub, "202") == (["201"], "needs 201 (todo)")
    asyncio.run(hub.start("demo", "201"))
    assert blocked(hub, "202") == (["201"], "needs 201 (doing)")
    commit(repo, hub, "201")
    asyncio.run(hub.finish("demo", "201"))
    assert blocked(hub, "202") == ([], None)


def test_checked_but_not_merged_still_blocks(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    commit(repo, hub, "201", "same.txt", "one\n")
    git(repo, "switch", "-q", "sprint/2")
    (repo / "same.txt").write_text("two\n")
    git(repo, "add", "same.txt")
    git(repo, "commit", "-q", "-m", "in the way")
    git(repo, "switch", "-q", "main")
    asyncio.run(hub.finish("demo", "201"))  # done, its merge is a conflict
    asyncio.run(hub.checked("demo", "201"))
    why = "needs 201 (done, not merged into sprint/2)"
    assert blocked(hub, "202") == (["201"], why)

    git(repo, "switch", "-q", "sprint/2")  # merged by hand: it is in
    git(repo, "merge", "-q", "-X", "ours", "--no-edit", "step/201-a")
    git(repo, "switch", "-q", "main")
    assert blocked(hub, "202") == ([], None)


def test_nothing_to_merge_counts(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.finish("demo", "201"))
    assert hub.entry("demo", "201").step.sprint_note == "nothing to merge"
    assert blocked(hub, "202") == ([], None)


def test_a_done_step_of_anis_has_nothing_to_merge(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    field(vault, "201", "by: claude", "by: me")
    field(vault, "201", "branch: step/201-a\n", "")
    field(vault, "201", "state: todo", "state: done")
    assert blocked(bulk_hub(vault), "202") == ([], None)


def test_another_sprint_needs_approve(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    field(vault, "202", "branch:", "sprint: 3\nbranch:")
    field(vault, "201", "state: todo", "state: done\nsprint_note: nothing to merge")
    assert blocked(bulk_hub(vault), "202") == (["201"], "needs 201 (done, not approved)")
    field(vault, "201", "state: done", "state: approved")
    assert blocked(bulk_hub(vault), "202") == ([], None)


def test_review_step_needs_approve(vault: Path, repo: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    git(repo, "branch", "step/201-a")
    asyncio.run(hub.finish("demo", "201"))
    asyncio.run(hub.checked("demo", "201"))
    assert blocked(hub, "202") == (["201"], "needs 201 (done, not approved)")
    asyncio.run(hub.approve("demo", "201"))
    assert blocked(hub, "202") == ([], None)


def test_missing_id_and_circles_say_so(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "201", "203, 999")
    needs(vault, "202", "201")
    needs(vault, "203", "202")
    needs(vault, "x1", "x1")
    hub = bulk_hub(vault)
    assert blocked(hub, "201") == (
        ["203", "999"],
        "201, 203, 202 need each other; needs 999, which does not exist",
    )
    assert blocked(hub, "202") == (["201"], "202, 201, 203 need each other")
    assert blocked(hub, "x1") == (["x1"], "needs itself")


def test_a_step_behind_a_circle_is_not_in_it(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "201", "202")
    needs(vault, "202", "201")
    needs(vault, "203", "202")
    assert blocked(bulk_hub(vault), "203") == (["202"], "needs 202 (todo)")


def test_a_need_that_moves_sends_the_steps_behind_it(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    with hub.subscribe() as events:
        asyncio.run(hub.finish("demo", "201"))
        got = [events.get_nowait() for _ in range(events.qsize())]
    sent = [(e["step"], e["blocked_by"]) for e in got if e["type"] == "step"]
    assert sent == [("201", []), ("202", [])]


def test_api_shows_blocked_by(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    with TestClient(create_app(bulk_hub(vault))) as client:
        got = {s["step"]: s["blocked_by"] for s in client.get("/projects/demo/steps").json()}
        assert client.get("/steps/demo/202").json()["blocked_why"] == "needs 201 (todo)"
    assert got["201"] == [] and got["202"] == ["201"]
    assert "blocked" not in (vault / STEPS / "202.md").read_text()  # computed, never stored


@pytest.mark.parametrize(
    ("ids", "why"),
    [
        ("201", "needs 201 (todo)"),
        ("999", "needs 999, which does not exist"),
        ("202", "needs itself"),
    ],
)
def test_start_refuses_a_blocked_step(
    vault: Path, repo: Path, state: Path, ids: str, why: str
) -> None:
    needs(vault, "202", ids)
    hub = bulk_hub(vault)
    before = (vault / STEPS / "202.md").read_text()
    with pytest.raises(InvalidTransition, match=re.escape(f"step 202: {why}")):
        asyncio.run(hub.start("demo", "202"))
    assert (vault / STEPS / "202.md").read_text() == before and hub.runner.started == []


def test_start_works_once_the_need_is_in(vault: Path, repo: Path, state: Path) -> None:
    needs(vault, "202", "201")
    hub = bulk_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.finish("demo", "201"))
    asyncio.run(hub.start("demo", "202"))
    assert hub.entry("demo", "202").step.state == "doing"
