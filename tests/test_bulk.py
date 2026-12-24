import asyncio
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_sprint_branch import STEPS, git, make_hub, step_file
from test_sprint_branch import repo as repo  # its fixture: steps 201, 202 (sprint 2) and x1

from hubd import bulk, files, messages, step_report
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


def test_only_bulk_runs_get_the_bulk_rules(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, "sprint")
    asyncio.run(hub.start("demo", "201", in_bulk=True))
    asyncio.run(hub.start("demo", "202"))
    first, second = (s for s, _ in hub.runner.started)
    assert hub.runner.bulk == {first}
    reports = vault / "projects" / "demo" / "reports"
    made = files.rules(reports / "201" / "files")
    report = f"{step_report.rules(reports / '201', '201')}\n{made}\n{messages.RULES}"
    assert hub.runner.rules[first] == f"{bulk.rules('201', repo)}\n{report}"  # one argument
    assert f"{repo}/sprint/progress/201.md" in hub.runner.rules[first]
    assert f"{repo}/sprint/bulk/201-decisions.md" in hub.runner.rules[first]
    assert hub.runner.rules[second] == report.replace("201", "202")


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
        "waiting": None,
        "parallel": {},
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


def test_delete_forgets_why_it_stopped(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 2))
    hub._bulk_stop("demo", "201", "merge conflict")
    assert hub.bulk_status("demo")["stopped"] == {"step": "201", "reason": "merge conflict"}
    assert asyncio.run(hub.bulk_cancel("demo"))["stopped"] is None


def test_steps_say_why_a_bulk_run_skips_them(vault: Path, repo: Path, state: Path) -> None:
    spec = repo / "sprint" / "202-b.md"
    spec.write_text(spec.read_text() + "\nBulk: no — discussion\n")
    with TestClient(create_app(new_hub(vault))) as client:
        got = {s["step"]: s["bulk_no"] for s in client.get("/projects/demo/steps").json()}
    assert got["201"] is None and got["202"] == "discussion"


def test_restart_keeps_the_queue(vault: Path, repo: Path, state: Path) -> None:
    asyncio.run(new_hub(vault, state).bulk("demo", 3))
    assert json.loads(state.read_text())["demo"]["queue"] == ["202", "203"]
    again = new_hub(vault, state)
    assert again.bulk_status("demo")["queue"] == ["202", "203"]
    assert again.bulk_status("demo")["running"] == "201"


def run(hub: Hub, step_id: str) -> str:
    """The session of the step's latest run."""
    return hub.entry("demo", step_id).step.runs[-1].session


def checklist(repo: Path, step_id: str, mark: str = "x") -> None:
    progress = repo / "sprint" / "progress" / f"{step_id}.md"
    progress.write_text(f"# Step {step_id}\n- [x] Read it\n- [{mark}] Do it\n")


def commit(repo: Path, hub: Hub, step_id: str, name: str = "", text: str = "") -> str:
    """A commit on the step's branch (`<id>.txt` by default); its sha."""
    branch = hub.entry("demo", step_id).step.branch
    git(repo, "switch", "-q", branch)
    (repo / (name or f"{step_id}.txt")).write_text(text or f"{step_id}\n")
    git(repo, "add", name or f"{step_id}.txt")
    git(repo, "commit", "-q", "-m", f"work {step_id}")
    git(repo, "switch", "-q", "main")
    return git(repo, "rev-parse", branch)


def stop(hub: Hub, step_id: str, background: bool = False, transcript: Path | None = None) -> bool:
    path = str(transcript) if transcript else None
    return asyncio.run(hub.run_stopped(run(hub, step_id), step_id, background, path))


def check(hub: Hub, **later: int) -> None:
    """hubd's check of each minute, `later` from now."""
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(**later)))


def goes_on(hub: Hub, step_id: str) -> bool:
    """The step still runs, nothing of it is merged and the queue is as it was."""
    status = hub.bulk_status("demo")
    entry = hub.entry("demo", step_id)
    return (status["running"], status["stopped"], entry.step.state) == (step_id, None, "doing")


def test_bulk_runs_one_after_the_other(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 3))
    commits = []
    for step_id in ("201", "202", "203"):
        assert hub.bulk_status("demo")["running"] == step_id
        assert hub.entry("demo", step_id).step.state == "doing"
        for earlier in commits:  # each step starts from all earlier work
            git(
                repo, "merge-base", "--is-ancestor", earlier, hub.entry("demo", step_id).step.branch
            )
        commits.append(commit(repo, hub, step_id))
        checklist(repo, step_id)
        assert stop(hub, step_id)
        assert hub.entry("demo", step_id).step.state == "done"
    for c in commits:
        git(repo, "merge-base", "--is-ancestor", c, "sprint/2")
    assert len(hub.runner.started) == 3
    assert hub.bulk_status("demo") == {
        "queue": [],
        "running": None,
        "sprint": 2,
        "stopped": None,
        "waiting": None,
        "parallel": {},
    }
    assert hub.notifier.sent[-1] == ("Bulk done", "Bulk done: 3 steps of demo, review sprint 2")
    assert not any(title == "Run ended" for title, _ in hub.notifier.sent)


def test_stop_hook_of_a_normal_run_changes_nothing(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.start("demo", "201"))
    checklist(repo, "201")
    assert not stop(hub, "201")
    assert hub.entry("demo", "201").step.state == "doing"


def test_stop_hook_through_the_api(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    with TestClient(create_app(hub)) as client:
        client.post("/projects/demo/bulk", json={"count": 2})
        progress = repo / "sprint" / "progress" / "201.md"
        deadline = time.monotonic() + 5
        while not progress.exists():  # the fake run writes it unticked first, on the app's loop
            assert time.monotonic() < deadline
            time.sleep(0.01)
        checklist(repo, "201")
        body = {"session_id": run(hub, "201"), "step": "201", "kind": "turn"}
        assert client.post("/runs/waiting", json=body).json() == {"sent": False}
        assert client.get("/projects/demo/bulk").json()["running"] == "202"


def test_session_end_and_finish_advance_too(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201")
    asyncio.run(hub.run_ended(run(hub, "201"), "201"))
    assert hub.bulk_status("demo")["running"] == "202"
    checklist(repo, "202")
    asyncio.run(hub.finish("demo", "202"))
    assert hub.bulk_status("demo")["running"] == "203"


def stopped_at(hub: Hub, step_id: str, reason: str) -> None:
    """The queue is empty, the reason kept, Anis told; the step after never started."""
    assert hub.bulk_status("demo") == {
        "queue": [],
        "running": None,
        "sprint": 2,
        "stopped": {"step": step_id, "reason": reason},
        "waiting": None,
        "parallel": {},
    }
    assert hub.notifier.sent[-1] == ("Bulk stopped: demo", f"Bulk stopped at {step_id}: {reason}")
    assert hub.entry("demo", "203").step.state == "todo"


def test_unticked_checklist_stops(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201", " ")
    assert stop(hub, "201")
    check(hub, minutes=14)
    assert goes_on(hub, "201")  # Claude may have more to say (1206)
    check(hub, minutes=16)
    assert hub.entry("demo", "201").step.state == "done"  # ended; the window stays open
    assert hub.entry("demo", "202").step.state == "todo"
    stopped_at(hub, "201", "checklist not done")
    assert new_hub(vault, state).bulk_status("demo")["stopped"]["reason"] == "checklist not done"


def test_a_turn_with_a_background_task_is_not_the_end(vault: Path, repo: Path, state: Path) -> None:
    """1117: Claude ended its turn while its tests ran, and hubd merged the step."""
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 2))
    checklist(repo, "201", " ")
    with TestClient(create_app(hub)) as client:
        body = {"session_id": run(hub, "201"), "step": "201", "kind": "turn", "background": True}
        assert client.post("/runs/waiting", json=body).json() == {"sent": False}
    assert goes_on(hub, "201") and hub.notifier.sent == []
    late = commit(repo, hub, "201")  # the tests are done, Claude woke up and finished
    checklist(repo, "201")
    assert stop(hub, "201")  # at once: no check in between
    assert hub.bulk_status("demo")["running"] == "202"
    git(repo, "merge-base", "--is-ancestor", late, "sprint/2")


def test_a_background_test_of_an_hour_is_waited_for(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201", " ")
    stop(hub, "201", background=True)
    check(hub, hours=3, minutes=59)
    assert goes_on(hub, "201")
    check(hub, hours=4, minutes=1)  # nothing ever came: the cap
    stopped_at(hub, "201", "over 4 h")


def test_a_finished_step_with_a_server_left_on_ends(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 2))
    checklist(repo, "201")
    stop(hub, "201", background=True)
    check(hub, minutes=14)
    assert goes_on(hub, "201")
    check(hub, minutes=16)
    assert hub.bulk_status("demo")["running"] == "202"


def test_claude_at_work_again_is_not_quiet(
    vault: Path, repo: Path, state: Path, tmp_path: Path
) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201", " ")
    session_file = tmp_path / "session.jsonl"
    session_file.touch()
    stop(hub, "201", transcript=session_file)
    wrote = time.time() + 20 * 60
    os.utime(session_file, (wrote, wrote))
    check(hub, minutes=30)
    assert goes_on(hub, "201")
    check(hub, minutes=36)
    stopped_at(hub, "201", "checklist not done")


@pytest.mark.parametrize("mark", ["x", " "])
def test_a_waiting_run_whose_process_is_gone_ends(
    vault: Path, repo: Path, state: Path, mark: str
) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201", mark)
    stop(hub, "201", background=True)
    hub = new_hub(vault, state)  # hubd restarts meanwhile: the wait is kept
    check(hub, minutes=1)
    assert goes_on(hub, "201")
    hub.runner.ended.add(run(hub, "201"))
    check(hub, minutes=2)
    if mark == "x":
        assert hub.bulk_status("demo")["running"] == "202"
    else:
        stopped_at(hub, "201", "checklist not done")


def test_a_stopped_line_does_not_wait_for_the_background(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201", " ")
    bulk.decisions(repo, "201").write_text("STOPPED: no disk space\n")
    stop(hub, "201", background=True)
    stopped_at(hub, "201", "no disk space")


def test_stopped_line_stops(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201")
    asyncio.run(hub.run_stopped(run(hub, "201"), "201"))
    checklist(repo, "202")
    bulk.decisions(repo, "202").write_text(
        "- Port: 8080, the default, nothing else uses it\nSTOPPED: the robot sim never starts\n"
    )
    stop(hub, "202")
    stopped_at(hub, "202", "the robot sim never starts")


def test_merge_conflict_stops(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    commit(repo, hub, "201", "a.txt", "201\n")
    git(repo, "switch", "-q", "sprint/2")  # sprint/2 moved by hand meanwhile, on the same file
    (repo / "a.txt").write_text("by hand\n")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-q", "-m", "by hand")
    git(repo, "switch", "-q", "main")
    checklist(repo, "201")
    stop(hub, "201")
    stopped_at(hub, "201", "merge conflict in a.txt")


def test_start_refusal_stops(vault: Path, repo: Path, state: Path) -> None:
    (repo / "sprint" / "202-b.md").unlink()
    path = vault / STEPS / "202.md"
    path.write_text(path.read_text().replace("branch: step/202-b\n", ""))
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    checklist(repo, "201")
    stop(hub, "201")
    stopped_at(hub, "202", "step 202: no branch; add `branch:` to it")


def test_first_start_refused_answers_409(vault: Path, repo: Path, state: Path) -> None:
    path = vault / STEPS / "201.md"
    path.write_text(path.read_text().replace("branch: step/201-a\n", ""))
    (repo / "sprint" / "201-a.md").unlink()
    with TestClient(create_app(new_hub(vault))) as client:
        r = client.post("/projects/demo/bulk", json={"count": 2})
        assert (
            r.status_code == 409
            and r.json()["detail"] == "step 201: no branch; add `branch:` to it"
        )
        assert client.get("/projects/demo/bulk").json()["queue"] == []


def test_four_hour_cap_stops(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(hours=3, minutes=59)))
    assert hub.bulk_status("demo")["running"] == "201"
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(hours=4, minutes=1)))
    assert hub.entry("demo", "201").step.state == "done"
    stopped_at(hub, "201", "over 4 h")


def test_the_cap_check_skips_a_project_removed_while_its_run_goes(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    del hub.index.projects["demo"]
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(hours=5)))  # no NotFound


def test_free_workspace_skips_busy_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    out = json.dumps([{"id": 9, "windows": 2}, {"id": 8, "windows": 0}, {"id": 1, "windows": 3}])
    monkeypatch.setattr(bulk.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": out})())
    assert bulk.free_workspace() == 8

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(bulk.subprocess, "run", boom)
    assert bulk.free_workspace() is None


def last(hub: Hub) -> list[tuple]:
    keys = ("sprint", "state", "steps", "step", "why")
    return [tuple(run[k] for k in keys) for run in hub.last_bulks("demo")]


def ends(hub: Hub, repo: Path, step_id: str) -> None:
    checklist(repo, step_id)
    assert stop(hub, step_id)


def test_the_last_run_of_each_sprint_is_kept(vault: Path, repo: Path, state: Path) -> None:
    add_step(vault, repo, "301")
    hub = new_hub(vault, state)
    assert last(hub) == []
    asyncio.run(hub.bulk("demo", 2))
    assert last(hub) == [(2, "running", ["201", "202"], "201", None)]
    ends(hub, repo, "201")
    ends(hub, repo, "202")
    two = (2, "done", ["201", "202"], None, None)
    assert last(hub) == [two]
    asyncio.run(hub.bulk("demo", 1, 3))
    assert last(hub) == [two, (3, "running", ["301"], "301", None)]
    again = new_hub(vault, state)  # a restart keeps them
    assert last(again) == last(hub)
    ends(hub, repo, "301")
    asyncio.run(hub.bulk("demo", 1, 2))  # a new run of sprint 2 takes the place of its old one
    assert last(hub) == [(2, "running", ["203"], "203", None), (3, "done", ["301"], None, None)]


def test_a_stopped_run_says_where_why_and_what_did_not_run(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 3))
    ends(hub, repo, "201")
    checklist(repo, "202", " ")
    asyncio.run(hub.run_ended(run(hub, "202"), "202"))
    steps = ["201", "202", "203"]
    assert last(hub) == [(2, "stopped", steps, "202", "checklist not done")]
    asyncio.run(hub.bulk_cancel("demo"))  # the stop is forgotten
    assert last(hub) == [(2, "done", ["201", "202"], None, None)]


def test_a_cancelled_or_cut_off_run_lists_its_steps_once(
    vault: Path, repo: Path, state: Path
) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 3))
    hub.runner.errors[run(hub, "201")] = "unknown"
    asyncio.run(hub.run_ended(run(hub, "201"), "201"))
    assert last(hub) == [(2, "running", ["202", "203", "201"], None, None)]
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(minutes=6)))
    asyncio.run(hub.bulk_cancel("demo"))
    assert last(hub) == [(2, "running", ["201", "202"], "202", None)]
    ends(hub, repo, "202")
    assert last(hub) == [(2, "done", ["201", "202"], None, None)]


def test_a_queue_of_an_older_hubd_has_no_last_run(vault: Path, repo: Path, state: Path) -> None:
    state.parent.mkdir(exist_ok=True)
    old = {"sprint": 2, "queue": [], "done": 2, "running": None, "started": "2026-12-22T10:00:00"}
    state.write_text(json.dumps({"demo": old}))
    hub = new_hub(vault, state)
    assert last(hub) == []
    asyncio.run(hub.bulk("demo", 1))
    assert last(hub) == [(2, "running", ["201"], "201", None)]


def test_bulk_can_pick_a_later_sprint(vault: Path, repo: Path, state: Path) -> None:
    add_step(vault, repo, "301")
    hub = new_hub(vault)
    with pytest.raises(InvalidTransition, match="sprint 7 has no todo step"):
        asyncio.run(hub.bulk("demo", 3, 7))
    assert asyncio.run(hub.bulk("demo", 3, 3))["queued"] == ["301"]


def test_connection_error_retries_the_step_last(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 2))
    hub.runner.errors[hub.entry("demo", "201").step.runs[-1].session] = "unknown"
    asyncio.run(hub.run_ended(hub.entry("demo", "201").step.runs[-1].session, "201"))
    status = hub.bulk_status("demo")
    assert status["queue"] == ["202", "201"] and status["running"] is None
    assert hub.entry("demo", "201").step.state == "todo"
    asyncio.run(hub.check_bulk(datetime.now() + timedelta(minutes=6)))
    assert hub.bulk_status("demo")["running"] == "202"
    assert hub.bulk_status("demo")["stopped"] is None


def test_second_cut_off_skips_the_step(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 1))
    for _ in range(2):
        session = hub.entry("demo", "201").step.runs[-1].session
        hub.runner.errors[session] = "unknown"
        asyncio.run(hub.run_ended(session, "201"))
        asyncio.run(hub.check_bulk(datetime.now() + timedelta(minutes=6)))
    assert hub.bulk_status("demo")["running"] is None
    assert hub.notifier.sent[-1][0] == "Bulk done"
    assert "skipped 201" in hub.notifier.sent[-1][1]


def test_login_or_usage_error_still_stops(vault: Path, repo: Path, state: Path) -> None:
    hub = new_hub(vault)
    asyncio.run(hub.bulk("demo", 2))
    session = hub.entry("demo", "201").step.runs[-1].session
    hub.runner.errors[session] = "rate_limit"
    asyncio.run(hub.run_ended(session, "201"))
    assert hub.bulk_status("demo")["stopped"]["step"] == "201"
