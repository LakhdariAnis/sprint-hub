"""Two sprints of one project at once (1203): one run and one bulk queue per folder."""

import asyncio
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import test_parallel
from conftest import Recorder
from fastapi.testclient import TestClient
from test_parallel import Where, git

from hubd import bulk, days
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import DayPlan, DayProject, State
from hubd.runners.claude import ClaudeCodeRunner
from hubd.states import InvalidTransition

all_steps = test_parallel.repo


@pytest.fixture
def repo(vault: Path, all_steps: Path) -> Path:
    """Only 201, 202 (sprint 2) and 301, 302 (sprint 3, `parallel`), all todo."""
    for path in (vault / "projects" / "demo" / "steps").glob("1*.md"):
        path.unlink()
    return all_steps


class Strict(Where):
    """Refuses a second run in a folder, in the real runner's words."""

    def refusal(self, step_id, cwd, fresh, running, account="claude") -> str | None:
        if not running:
            return None
        return ClaudeCodeRunner.refusal(self, step_id, cwd, fresh, running, account)


@pytest.fixture
def trees(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("trees")


def new_hub(vault: Path, trees: Path, state: Path | None = None, delay: float = 60) -> Hub:
    return Hub(
        vault, lambda ended: Strict(ended, delay=delay), Recorder(), state=state, folders=trees
    )


def test_one_run_per_folder(vault: Path, repo: Path, trees: Path) -> None:
    hub = new_hub(vault, trees)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.start("demo", "301"))
    assert hub.runner.cwds == [repo, trees / "demo" / "sprint-3"]
    for step_id, busy in (("202", "201"), ("302", "301")):
        with pytest.raises(InvalidTransition, match=f"step {busy} is running .*parallel"):
            asyncio.run(hub.start("demo", step_id))
        assert hub.entry("demo", step_id).step.state == State.todo


def test_a_day_lane_takes_no_step_of_a_parallel_sprint(
    vault: Path, repo: Path, trees: Path
) -> None:
    hub = new_hub(vault, trees)
    hub.index.projects["demo"].parallel = [2]  # the lower one: the day's sprint is 3
    assert days.current_sprint(hub.index, "demo") == 3
    [found] = [c for c in hub.day_candidates(date.today()) if c["project"] == "demo"]
    assert [s["step"] for s in found["steps"]] == ["301", "302"]
    lane = DayProject(project="demo", mode="alone", goal="302")
    assert [e.step.step for e in days.lane_steps(hub.index, lane)] == ["301", "302"]
    plan = DayPlan(date=date.today(), projects=[lane.model_copy(update={"goal": "202"})])
    with pytest.raises(InvalidTransition, match="202 is in the parallel sprint 2: start it with"):
        asyncio.run(hub.save_day(plan))


@pytest.fixture
def state(vault: Path) -> Path:
    return vault / "state" / "bulk.json"


@pytest.fixture
def both(vault: Path, repo: Path, trees: Path, state: Path) -> Hub:
    """Both sprints queued whole: 201 and 301 run."""
    hub = new_hub(vault, trees, state)

    async def main() -> None:
        assert (await hub.bulk("demo", 5))["queued"] == ["201", "202"]
        assert (await hub.bulk("demo", 5, 3))["queued"] == ["301", "302"]

    asyncio.run(main())
    return hub


def queues(hub: Hub) -> tuple[dict, dict]:
    """The normal queue and sprint 3's."""
    status = hub.bulk_status("demo")
    return status, status["parallel"]["3"]


def session(hub: Hub, step_id: str) -> str:
    return hub.entry("demo", step_id).step.runs[-1].session


def work(hub: Hub, repo: Path, step_id: str, mark: str = "x") -> None:
    """The run's commit on its branch, and its checklist."""
    tree = hub.run_dir(hub.entry("demo", step_id))
    git(tree, "switch", "-q", f"step/{step_id}-x")
    git(tree, "commit", "-q", "--allow-empty", "-m", f"work {step_id}")
    progress = repo / "sprint" / "progress" / f"{step_id}.md"
    progress.parent.mkdir(exist_ok=True)
    progress.write_text(f"# Step {step_id}\n- [{mark}] Do it\n")


async def turn_ends(hub: Hub, *step_ids: str) -> None:
    await asyncio.gather(*(hub.run_stopped(session(hub, s), s) for s in step_ids))


def test_each_sprint_has_its_own_queue(both: Hub, repo: Path, trees: Path, state: Path) -> None:
    normal, own = queues(both)
    assert (normal["sprint"], normal["running"], normal["queue"]) == (2, "201", ["202"])
    assert own == {"queue": ["302"], "running": "301", "sprint": 3, "stopped": None}
    assert both.runner.cwds == [repo, trees / "demo" / "sprint-3"]
    assert set(json.loads(state.read_text())) == {"demo", "demo/3"}
    for sprint in (None, 2, 3):
        with pytest.raises(InvalidTransition, match="has a bulk run going"):
            asyncio.run(both.bulk("demo", 1, sprint))


def test_no_sprint_named_never_takes_a_parallel_one(vault: Path, repo: Path, trees: Path) -> None:
    hub = new_hub(vault, trees)
    hub.index.projects["demo"].parallel = [2]
    assert asyncio.run(hub.bulk("demo", 5))["sprint"] == 3
    other = new_hub(vault, trees)
    other.index.projects["demo"].parallel = [2, 3]
    with pytest.raises(InvalidTransition, match="only parallel sprints have todo steps"):
        asyncio.run(other.bulk("demo", 5))


def test_a_stop_of_one_queue_leaves_the_other(both: Hub, repo: Path) -> None:
    work(both, repo, "301", " ")
    asyncio.run(turn_ends(both, "301"))
    normal, own = queues(both)
    assert own["stopped"] == {"step": "301", "reason": "checklist not done"} and not own["queue"]
    assert (normal["running"], normal["queue"], normal["stopped"]) == ("201", ["202"], None)
    work(both, repo, "201")
    asyncio.run(turn_ends(both, "201"))
    assert queues(both)[0]["running"] == "202"
    asyncio.run(both.bulk_cancel("demo", 3))
    assert queues(both)[1]["stopped"] is None and queues(both)[0]["running"] == "202"


def test_cancel_empties_only_the_queue_of_its_sprint(both: Hub) -> None:
    asyncio.run(both.bulk_cancel("demo", 9))  # no queue of it: nothing changes
    assert [q["queue"] for q in queues(both)] == [["202"], ["302"]]
    asyncio.run(both.bulk_cancel("demo", 3))
    assert [q["queue"] for q in queues(both)] == [["202"], []]
    asyncio.run(both.bulk_cancel("demo", 2))
    assert [q["queue"] for q in queues(both)] == [[], []]
    assert [q["running"] for q in queues(both)] == ["201", "301"]


def test_the_cap_ends_only_the_run_over_it(both: Hub) -> None:
    now = datetime.now()
    both.bulks["demo/3"]["started"] = (now - timedelta(hours=5)).isoformat()
    asyncio.run(both.check_bulk(now))
    normal, own = queues(both)
    assert own["stopped"] == {"step": "301", "reason": "over 4 h"}
    assert normal["running"] == "201" and normal["stopped"] is None


def test_a_cut_off_run_is_retried_in_its_own_queue(both: Hub) -> None:
    both.runner.errors[session(both, "301")] = "unknown"
    asyncio.run(both.run_ended(session(both, "301"), "301"))
    normal, own = queues(both)
    assert own["queue"] == ["302", "301"] and own["running"] is None
    assert normal["queue"] == ["202"] and normal["running"] == "201"
    asyncio.run(both.check_bulk(datetime.now() + timedelta(minutes=6)))
    assert [q["running"] for q in queues(both)] == ["201", "302"]


def test_an_old_bulk_json_loads(vault: Path, repo: Path, trees: Path, state: Path) -> None:
    first = new_hub(vault, trees)
    asyncio.run(first.bulk("demo", 2))
    state.parent.mkdir(exist_ok=True)
    old = {
        "sprint": 2,
        "queue": ["202"],
        "done": 0,
        "running": "201",
        "started": "2026-12-22T10:00",
    }
    state.write_text(json.dumps({"demo": old}))  # as 0.7.0 wrote it
    hub = new_hub(vault, trees, state)
    status = hub.bulk_status("demo")
    assert (status["running"], status["queue"], status["parallel"]) == ("201", ["202"], {})
    work(hub, repo, "201")
    asyncio.run(turn_ends(hub, "201"))
    assert hub.bulk_status("demo")["running"] == "202"


def test_the_api_reads_and_stops_each_queue(vault: Path, repo: Path, trees: Path) -> None:
    hub = new_hub(vault, trees)
    with TestClient(create_app(hub)) as client, hub.subscribe() as events:
        url = "/projects/demo/bulk"
        client.post(url, json={"count": 5})
        client.post(url, json={"count": 5, "sprint": 3})
        got = client.get(url).json()
        assert (got["sprint"], got["running"], got["queue"]) == (2, "201", ["202"])
        assert got["parallel"]["3"]["queue"] == ["302"]
        while not events.empty():
            events.get_nowait()
        got = client.delete(url, params={"sprint": 3}).json()
        assert (got["queue"], got["parallel"]["3"]["queue"]) == (["202"], [])
        sent = [events.get_nowait() for _ in range(events.qsize())]
        [event] = [e for e in sent if e["type"] == "bulk"]
        assert event == {"type": "bulk", "project": "demo", "changed": 3} | got
        got = client.delete(url).json()  # no sprint: the normal one
        assert (got["queue"], got["running"]) == ([], "201")


def test_a_bulk_run_knows_that_another_sprint_runs(both: Hub, repo: Path) -> None:
    rules = both.runner.rules
    assert bulk.BESIDE not in rules[session(both, "201")]  # it started alone
    assert bulk.BESIDE in rules[session(both, "301")]
    work(both, repo, "201")
    asyncio.run(turn_ends(both, "201"))
    assert bulk.BESIDE in rules[session(both, "202")]
    asyncio.run(both.bulk_cancel("demo", 2))
    work(both, repo, "202")
    work(both, repo, "301")
    asyncio.run(turn_ends(both, "202"))
    asyncio.run(turn_ends(both, "301"))
    assert bulk.BESIDE not in rules[session(both, "302")]  # sprint 2 is done
