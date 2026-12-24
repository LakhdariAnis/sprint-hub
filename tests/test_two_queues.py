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

from hubd import bulk, daemon, days
from hubd.api import create_app
from hubd.daemon import Hub, MergeConflict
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
    assert own == {
        "queue": ["302"],
        "running": "301",
        "sprint": 3,
        "stopped": None,
        "waiting": None,
    }
    assert both.runner.cwds == [repo, trees / "demo" / "sprint-3"]
    assert set(json.loads(state.read_text())) == {"demo", "demo/3"}
    for sprint in (None, 2, 3):
        with pytest.raises(InvalidTransition, match="has a bulk run going"):
            asyncio.run(both.bulk("demo", 1, sprint))


def test_both_sprints_have_their_last_run(both: Hub, repo: Path) -> None:
    def last() -> list[tuple]:
        return [(r["sprint"], r["state"], r["steps"]) for r in both.last_bulks("demo")]

    assert last() == [(2, "running", ["201", "202"]), (3, "running", ["301", "302"])]
    asyncio.run(both.bulk_cancel("demo", 3))
    work(both, repo, "301")
    asyncio.run(turn_ends(both, "301"))
    assert last() == [(2, "running", ["201", "202"]), (3, "done", ["301"])]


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
    asyncio.run(both.check_bulk(datetime.now() + timedelta(minutes=16)))
    normal, own = queues(both)
    assert own["stopped"] == {"step": "301", "reason": "checklist not done"} and not own["queue"]
    assert (normal["running"], normal["queue"], normal["stopped"]) == ("201", ["202"], None)
    work(both, repo, "201")
    asyncio.run(turn_ends(both, "201"))
    assert queues(both)[0]["running"] == "202"
    asyncio.run(both.bulk_cancel("demo", 3))
    assert queues(both)[1]["stopped"] is None and queues(both)[0]["running"] == "202"


def test_a_parallel_run_waits_for_its_background_task(both: Hub, repo: Path) -> None:
    """Its queue waits (1206), the normal one goes on meanwhile."""
    work(both, repo, "201")
    work(both, repo, "301", " ")
    asyncio.run(both.run_stopped(session(both, "301"), "301", background=True))
    asyncio.run(turn_ends(both, "201"))
    asyncio.run(both.check_bulk(datetime.now() + timedelta(hours=1)))
    normal, own = queues(both)
    assert normal["running"] == "202"
    assert (own["running"], own["queue"], own["stopped"]) == ("301", ["302"], None)
    work(both, repo, "301")
    asyncio.run(turn_ends(both, "301"))
    normal, own = queues(both)
    assert (normal["running"], own["running"]) == ("202", "302")


def test_a_parallel_run_whose_process_is_gone_stops_its_queue_only(both: Hub, repo: Path) -> None:
    work(both, repo, "301", " ")
    asyncio.run(both.run_stopped(session(both, "301"), "301", background=True))
    both.runner.ended.add(session(both, "301"))
    asyncio.run(both.check_bulk())
    normal, own = queues(both)
    assert own["stopped"] == {"step": "301", "reason": "checklist not done"}
    assert normal["running"] == "201" and normal["stopped"] is None


def test_a_run_whose_end_was_never_heard_does_not_hold_its_queue(
    both: Hub, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """hubd was down when it ended, or the kernel stopped Claude itself: no hook came."""
    for step_id, mark in (("201", "x"), ("301", " ")):
        work(both, repo, step_id, mark)
        both.runner.ended.add(session(both, step_id))
    asyncio.run(both.check_bulk())
    assert [q["running"] for q in queues(both)] == ["201", "301"]  # maybe no process yet
    monkeypatch.setattr(daemon, "STARTING", timedelta(0))
    asyncio.run(both.check_bulk())
    normal, own = queues(both)
    assert (normal["running"], normal["stopped"]) == ("202", None)
    assert own["stopped"] == {"step": "301", "reason": "checklist not done"}


def test_an_odd_error_stops_one_queue_and_not_the_loop(
    both: Hub, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: object, **__: object) -> None:
        raise OSError("no such disk")

    work(both, repo, "201")
    monkeypatch.setattr(both, "start", broken)
    asyncio.run(turn_ends(both, "201"))
    normal, own = queues(both)
    assert normal["stopped"] == {"step": "202", "reason": "hubd failed: OSError('no such disk')"}
    assert own["running"] == "301"

    looks: list[int] = []

    async def loop() -> None:
        stop = asyncio.Event()

        async def check() -> None:
            looks.append(1)
            both.freed.set()
            if len(looks) == 2:
                stop.set()
            raise ValueError("odd")

        monkeypatch.setattr(both, "check_bulk", check)
        await both.bulk_loop(stop)

    asyncio.run(loop())
    assert len(looks) == 2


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


def test_two_queues_run_to_the_end_together(
    vault: Path, repo: Path, trees: Path, state: Path
) -> None:
    hub = new_hub(vault, trees, state, delay=0.01)  # the fake runs tick and end by themselves

    async def main() -> None:
        await hub.bulk("demo", 5)
        await hub.bulk("demo", 5, 3)
        assert [q["running"] for q in queues(hub)] == ["201", "301"]
        async with asyncio.timeout(20):
            while any(q["running"] for q in queues(hub)):
                await asyncio.sleep(0.02)

    asyncio.run(main())
    tree = trees / "demo" / "sprint-3"
    assert sorted(hub.runner.cwds) == sorted([repo, repo, tree, tree])
    for step_id in ("201", "202", "301", "302"):
        assert hub.entry("demo", step_id).step.state == State.done
    done = [body for title, body in hub.notifier.sent if title == "Bulk done"]
    assert sorted(done) == [f"Bulk done: 2 steps of demo, review sprint {n}" for n in (2, 3)]


def test_two_steps_ending_in_the_same_second_both_merge(both: Hub, repo: Path) -> None:
    async def main() -> None:  # one loop: the second one waits on the hub's lock
        for pair, after in ((("201", "301"), ["202", "302"]), (("202", "302"), [None, None])):
            for step_id in pair:
                work(both, repo, step_id)
            await turn_ends(both, *pair)
            assert [q["running"] for q in queues(both)] == after

    asyncio.run(main())
    for sprint, mine, other in ((2, "20", "30"), (3, "30", "20")):
        log = git(repo, "log", "--format=%s", f"sprint/{sprint}").splitlines()
        assert {f"work {mine}1", f"work {mine}2"} <= set(log)
        assert not any(f"work {other}" in line for line in log)
        for step_id in (f"{mine}1", f"{mine}2"):
            step = both.entry("demo", step_id).step
            assert step.sprint_commit and step.sprint_note is None


def test_a_restart_in_the_middle_keeps_both_queues(
    both: Hub, vault: Path, repo: Path, trees: Path, state: Path
) -> None:
    hub = new_hub(vault, trees, state)  # the runs go on in their terminals
    assert queues(hub) == queues(both)
    for pair in (("301", "201"), ("202", "302")):
        for step_id in pair:
            work(hub, repo, step_id)
            asyncio.run(turn_ends(hub, step_id))
    for q in queues(hub):
        assert (q["running"], q["queue"], q["stopped"]) == (None, [], None)
    assert [hub.bulks[k]["done"] for k in ("demo", "demo/3")] == [2, 2]


def test_approve_forgets_the_queue_of_the_sprint(both: Hub, repo: Path) -> None:
    (repo / "sprint" / "README.md").write_text(
        "# Demo\n\n## Sprints\n\n"
        "| Sprint | Track | Version | Goal | Planned | Actual | Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 3 | personal | 0.2.0 | Side | 6 h | | current |\n"
    )
    for step_id in ("301", "302"):
        work(both, repo, step_id)
        asyncio.run(turn_ends(both, step_id))
    asyncio.run(both.approve_sprint("demo", 3, write=True))
    status = both.bulk_status("demo")
    assert status["parallel"] == {} and status["running"] == "201"
    assert list(json.loads(both.bulk_path.read_text())) == ["demo"]


def test_two_sprints_that_change_one_file(both: Hub, repo: Path, trees: Path) -> None:
    row = "| {} | personal | 0.2.0 | Core | 6 h | | {} |\n"
    (repo / "sprint" / "README.md").write_text(
        "# Demo\n\n## Sprints\n\n"
        "| Sprint | Track | Version | Goal | Planned | Actual | Status |\n"
        "|---|---|---|---|---|---|---|\n" + row.format(2, "current") + row.format(3, "planned")
    )
    tree = trees / "demo" / "sprint-3"
    for step_id in ("201", "301", "202", "302"):
        work(both, repo, step_id)
        if step_id.endswith("1"):
            folder = both.run_dir(both.entry("demo", step_id))
            (folder / "same.txt").write_text(f"{step_id}\n")
            git(folder, "add", "same.txt")
            git(folder, "commit", "-q", "-m", "same")
        asyncio.run(turn_ends(both, step_id))
    assert both.step_json(both.entry("demo", "301"))["folder"] == str(tree)
    assert both.step_json(both.entry("demo", "201"))["folder"] is None
    asyncio.run(both.approve_sprint("demo", 2, write=True))
    before = [git(repo, "rev-parse", b) for b in ("main", "sprint/3")]
    with pytest.raises(MergeConflict) as exc:
        asyncio.run(both.approve_sprint("demo", 3, write=True))
    assert exc.value.files == ["same.txt"]
    assert f"Fix: cd {tree} && git switch sprint/3 && git merge main" in exc.value.reason
    assert [git(repo, "rev-parse", b) for b in ("main", "sprint/3")] == before
    assert tree.is_dir() and "demo/3" in both.bulks
    assert both.entry("demo", "302").step.state == State.done
    # As it says: merged by hand in the folder, then approved.
    git(tree, "switch", "-q", "sprint/3")
    git(tree, "merge", "-q", "-X", "ours", "--no-edit", "main")
    asyncio.run(both.approve_sprint("demo", 3, write=True))
    assert git(repo, "show", "main:same.txt") == "301"
    assert not tree.exists()


def test_check_survives_a_queue_approved_meanwhile(both: Hub) -> None:
    past = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    both.bulks["demo"]["retry_at"] = past

    async def next_step(key: str) -> None:
        both.bulks.pop("demo/3")  # what an approve does while a setup runs

    both._bulk_next = next_step
    asyncio.run(both.check_bulk())
    assert list(both.bulks) == ["demo"]
