import subprocess
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api_chats import until

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.demo import demo_app, demo_vault
from hubd.notify import NullNotifier
from hubd.runners.fake import FakeRunner
from hubd.vault import load_vault


@pytest.fixture(autouse=True)
def demo_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Demo vaults go where pytest cleans up, not into `/tmp`."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def test_demo_vault_is_a_git_repo_without_broken() -> None:
    vault = demo_vault()
    assert not (vault / "projects" / "broken").exists()
    out = subprocess.run(
        ["git", "log", "--format=%D"], cwd=vault / "demo-repo", capture_output=True, text=True
    )
    assert "main" in out.stdout


def test_demo_lists_projects_and_start_runs_fake_runner() -> None:
    with TestClient(demo_app()) as client:
        assert client.get("/health").json()["demo"] is True
        assert [p["id"] for p in client.get("/projects").json()] == ["demo", "internship", "notes"]
        states = {
            s["state"] for p in ("demo", "notes") for s in client.get(f"/projects/{p}/steps").json()
        }
        assert states == {"todo", "doing", "done", "changes", "approved"}
        assert client.post("/steps/demo/104/start").json()["state"] == "doing"
        deadline = time.monotonic() + 5
        while client.get("/steps/demo/104").json()["state"] != "done":
            assert time.monotonic() < deadline, "FakeRunner did not end the run"
            time.sleep(0.05)


def test_demo_chats_run_in_folders_of_its_own() -> None:
    with TestClient(demo_app()) as client:
        settings = client.get("/settings").json()
        folders = {name: Path(folder) for name, folder in settings["places"].items()}
        assert folders.keys() == {"personal", "benwhispers"}
        demo = Path(settings["path"]).parent
        assert all(f.is_dir() and f.is_relative_to(demo) for f in folders.values())


def test_demo_approve_merges_into_the_demo_repo() -> None:
    with TestClient(demo_app()) as client:
        response = client.post("/steps/demo/103/approve")
        assert response.json()["state"] == "approved"
        repo = client.get("/steps/demo/103").json()["path"].split("/projects/")[0] + "/demo-repo"
        log = subprocess.run(
            ["git", "log", "-1", "--format=%s"], cwd=repo, capture_output=True, text=True
        )
        assert log.stdout.strip() == "Merge branch 'step/103-ui'"


def test_demo_has_two_open_questions() -> None:
    questions = TestClient(demo_app()).get("/questions").json()
    assert [(q["project"], q["step"]) for q in questions] == [("notes", "302")] * 2


def test_demo_has_two_sprints() -> None:
    with TestClient(demo_app()) as client:
        steps = client.get("/projects/demo/steps").json()
        done = {s["state"] for s in steps if s["sprint"] == 2}
        assert done == {"approved"}
        assert {s["sprint"] for s in steps} == {1, 2}


def test_demo_deadlines_overdue_first() -> None:
    with TestClient(demo_app()) as client:
        items = client.get("/deadlines?days=7").json()
    texts = [i["text"] for i in items if i["link"] is None or i["link"] == "demo/104"]
    assert texts == [
        "Compilation TP report",
        "Fraunhofer IPA application",
        "Release notes for the demo",
    ]
    assert items[0]["overdue"] is True
    assert "PFE topic form" not in [i["text"] for i in items]
    # Step `due:` dates follow today too: only the overdue file deadline is late, on any day.
    assert [i["overdue"] for i in items] == [True] + [False] * (len(items) - 1)
    last = (items[-1]["link"], items[-1]["date"])
    assert last == ("notes/301", str(date.today() + timedelta(days=5)))


def test_demo_manual_step_ticks() -> None:
    with TestClient(demo_app()) as client:
        step = client.get("/steps/demo/101").json()
        assert (step["by"], step["state"], len(step["tasks"])) == ("me", "todo", 3)
        assert client.post("/steps/demo/101/tasks/0/tick").json()["state"] == "doing"


def test_demo_sprint_tables_parse() -> None:
    from hubd.demo import demo_vault

    hub = Hub(demo_vault(), lambda ended: FakeRunner(ended), NullNotifier())
    assert hub.sprint_tables()[1] == []
    assert "Week" not in (hub.vault / "demo-repo/sprint/README.md").read_text()
    assert hub.eta("demo")["sprints"] == 2


def test_demo_records_its_popups_and_only_the_demo_serves_them(hub: Hub) -> None:
    with TestClient(demo_app()) as client:
        assert client.get("/demo/notifications").json() == []
        chat_id = client.post("/chats", json={"model": "haiku", "effort": "low"}).json()["id"]
        client.post(f"/chats/{chat_id}/message", json={"text": "say hi"})
        until(lambda: client.get("/demo/notifications").json())
        assert client.get("/demo/notifications").json() == [
            {"title": "Claude answered", "body": "say hi"}
        ]
    assert TestClient(create_app(hub)).get("/demo/notifications").status_code == 404


def test_demo_focus_and_start_never_call_hyprctl(monkeypatch: pytest.MonkeyPatch) -> None:
    real_popen = subprocess.Popen

    def no_process(*a: object, **kw: object) -> object:
        if a and isinstance(a[0], list) and a[0][0] == "git":  # notes' sprint branch (801)
            return real_popen(*a, **kw)
        raise AssertionError("demo mode started a process")

    with TestClient(demo_app()) as client:
        projects = {p["id"]: p["workspace"] for p in client.get("/projects").json()}
        assert projects == {"demo": None, "internship": None, "notes": 2}
        monkeypatch.setattr(subprocess, "Popen", no_process)  # `subprocess.run` uses it too
        assert client.post("/projects/notes/focus").json() == {"workspace": 2}
        assert client.post("/projects/demo/focus").status_code == 404
        assert client.post("/steps/notes/301/start").status_code == 200


def test_demo_sprint_branch_on_notes() -> None:
    with TestClient(demo_app()) as client:
        projects = {p["id"]: p["review"] for p in client.get("/projects").json()}
        assert projects == {"demo": "step", "internship": "step", "notes": "sprint"}
        assert client.post("/steps/notes/301/start").status_code == 200
        step = client.get("/steps/notes/301").json()
        repo = step["path"].split("/projects/")[0] + "/notes-repo"
        branches = subprocess.run(
            ["git", "branch", "--format=%(refname:short)"], cwd=repo, capture_output=True, text=True
        ).stdout.split()
        assert step["sprint_branch"] == "sprint/3" and "sprint/3" in branches


def test_demo_run_end_merges_into_notes_sprint() -> None:
    with TestClient(demo_app()) as client:
        assert client.post("/steps/notes/301/start").status_code == 200
        deadline = time.monotonic() + 10
        while (step := client.get("/steps/notes/301").json())["state"] != "done":
            assert time.monotonic() < deadline, "FakeRunner did not end the run"
            time.sleep(0.05)
        repo = step["path"].split("/projects/")[0] + "/notes-repo"
        log = subprocess.run(
            ["git", "log", "--format=%H %s", "sprint/3"], cwd=repo, capture_output=True, text=True
        ).stdout.splitlines()
        assert log[0] == f"{step['sprint_commit'][-1]} Merge branch 'step/301-parse' into sprint/3"
        assert any(line.endswith(" step 301") for line in log)


def test_demo_bulk_run_ends_before_bulk_no() -> None:
    with TestClient(demo_app()) as client:
        r = client.post("/projects/notes/bulk", json={"count": 3})
        assert r.json() == {
            "queued": ["301"],
            "ended_by": {"step": "303", "reason": "discussion: Anis picks the tag format"},
            "sprint": 3,
        }
        deadline = time.monotonic() + 10
        done = {"title": "Bulk done", "body": "Bulk done: 1 steps of notes, review sprint 3"}
        while done not in client.get("/demo/notifications").json():
            assert time.monotonic() < deadline, "the fake bulk run did not end"
            time.sleep(0.05)
        assert client.get("/steps/notes/301").json()["sprint_commit"]
        assert client.get("/projects/notes/bulk").json()["running"] is None


def test_demo_closes_a_sprint() -> None:
    with TestClient(demo_app()) as client:
        r = client.post("/projects/notes/sprints/3/close", json={"own_hours": 2})
        assert (r.status_code, r.json()["moved"], r.json()["next_status"]) == (
            200,
            ["301", "302", "303"],
            "current",
        )
        steps = client.get("/projects/notes/steps").json()
        assert {s["step"]: s["sprint"] for s in steps if s["sprint"] != 2} == {
            "301": 4,
            "302": 4,
            "303": 4,
        }
        r = client.post("/projects/notes/sprints/4/close")
        assert r.status_code == 409 and "Sprint 5 has no row" in r.json()["detail"]


def test_demo_serves_its_graph_from_fakegraph() -> None:
    with TestClient(demo_app()) as client:
        base = "/projects/demo/graph"
        assert len(client.get(base).json()["nodes"]) == 40
        assert client.get(f"{base}/affected?node=src_store_load").json()["affected"]
        assert client.get(f"{base}/path?from=src_ui&to=src_store").json()["path"]
        assert client.get(f"{base}/report").json()["god_nodes"]
        assert client.get(f"{base}/find?q=load").json()["nodes"]
        assert client.get("/projects/notes/graph").status_code == 404  # off there


def test_demo_has_an_internship_folder_project() -> None:
    vault = demo_vault()
    p = load_vault(vault).projects["internship"]
    assert (p.type, p.path, p.repo) == ("internship", Path("internship"), None)


def test_demo_sprint_review_has_three_merged_steps_and_a_conflict() -> None:
    with TestClient(demo_app()) as client:
        review = client.get("/projects/notes/sprints/2/review").json()
    assert (review["branch"], review["ready"]) == ("sprint/2", False)
    assert [(s["step"], s["note"]) for s in review["steps"]] == [
        ("201", None),
        ("202", None),
        ("203", None),
        ("204", "merge conflict in index.md"),
    ]
    for step in review["steps"]:
        assert step["report"] and step["tasks"] and step["hours"] == 0.2
    assert [s["stat"].split()[0] for s in review["steps"][:3]] == [
        "read.py",
        "split.py",
        "index.md",
    ]
    assert review["steps"][3]["diff"] is None


def test_demo_sprint_review_shows_the_bulk_decisions() -> None:
    with TestClient(demo_app()) as client:
        review = client.get("/projects/notes/sprints/2/review").json()
    steps = {s["step"]: s for s in review["steps"]}
    assert steps["201"]["decisions"] == []
    assert steps["204"]["decisions"][-1] == "STOPPED: merge conflict in index.md"


def test_demo_client_report_of_notes_sprint_2() -> None:
    with TestClient(demo_app()) as client:
        url = "/projects/notes/sprints/2/report"
        assert client.get(url).json()["client"] == "Demo client"
        assert client.post(url).status_code == 202
        until(lambda: client.get(url).json()["exists"])
        report = client.get(url).json()
    assert report["text"].startswith("# Demo client: sprint 2") and report["cost"] == 0.02


def test_demo_night_push() -> None:
    """demo and notes are one commit ahead of their bare remote; notes is local only (812)."""
    with TestClient(demo_app()) as client:
        rows = {r["project"]: r for r in client.get("/push").json()["projects"]}
    assert [c.split(" ", 1)[1] for c in rows["demo"]["commits"]] == ["Add the changelog"]
    assert rows["demo"]["can_push"] and rows["demo"]["upstream"] == "origin/main"
    assert rows["notes"]["reason"] == "local only" and not rows["notes"]["can_push"]


def test_demo_plans_today_and_tomorrow() -> None:
    client = TestClient(demo_app())
    tomorrow = client.get(f"/days/{date.today() + timedelta(days=1)}").json()
    assert [(p["project"], p["mode"], p["goal"]) for p in tomorrow["projects"]] == [
        ("demo", "with-me", "104"),
        ("notes", "alone", "303"),
    ]
    assert [len(p["steps"]) for p in tomorrow["projects"]] == [3, 3]
    assert client.get(f"/days/{date.today()}").json()["own_time"] == {"demo": 1}
    # The demo's day files are valid plans: saving one again is not refused.
    today = client.get(f"/days/{date.today()}").json()
    assert client.put(f"/days/{date.today()}", json=today).status_code == 200


def test_demo_clock_moves_the_day_and_goes_back(hub: Hub) -> None:
    with TestClient(demo_app()) as client:
        at = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0, second=0)
        r = client.post("/demo/clock", json={"at": at.isoformat()})
        assert r.json()["now"].startswith(at.isoformat(timespec="minutes"))
        assert client.get("/now").json()["day"]["date"] == at.date().isoformat()
        client.post("/demo/clock", json={"at": None})
        assert client.get("/now").json()["day"]["date"] == date.today().isoformat()
    assert TestClient(create_app(hub)).post("/demo/clock", json={}).status_code in (404, 405)


def test_demo_internship_sent_log_then_reset() -> None:
    """1011a: the e2e plays `send_mail.py --send` (a sent-log row), then puts the fixture back."""
    with TestClient(demo_app()) as client:
        assert client.post("/demo/internship/sent-log/missing.md").status_code == 404
        assert client.post("/internship/mails/tinyedge.md/sent").status_code == 409
        assert client.post("/demo/internship/sent-log/tinyedge.md").status_code == 200
        assert client.post("/internship/mails/tinyedge.md/sent").json()["folder"] == "sent"
        assert client.post("/demo/internship/reset").status_code == 200
        mails = {m["file"]: m["folder"] for m in client.get("/internship/mails").json()}
        assert mails["tinyedge.md"] == "to-send"
        assert client.post("/internship/mails/tinyedge.md/sent").status_code == 409


def test_demo_vault_goes_when_hubd_stops() -> None:
    with TestClient(demo_app()) as client:
        vault = Path(client.get("/health").json()["vault"])
        assert vault.is_dir()
    assert not vault.exists()


def test_demo_has_one_step_running_and_one_waiting_for_ram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("HUBD_DEMO_ROOM")
    with TestClient(demo_app()) as client:

        def view() -> dict:
            return client.get("/now").json()["room"]

        until(lambda: "free for it" in str(view()["waiting"]))
        assert {"project": "notes", "step": "302"} in view()["running"]
        (waits,) = view()["waiting"]
        assert waits["step"] == "401"
        assert waits["reason"] == "waiting for RAM: needs 3 GB, 0.6 GB free for it"
        client.post("/demo/room", json={"free": 50})
        client.put("/settings", json={"runs_ram_gb": 100})
        until(lambda: client.get("/steps/site/401").json()["state"] != "todo")
        assert not view()["waiting"]


def test_demo_without_room_lets_every_step_go() -> None:
    with TestClient(demo_app()) as client:
        assert client.get("/now").json()["room"]["waiting"] == []
