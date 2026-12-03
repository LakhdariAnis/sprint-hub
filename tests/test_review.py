import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest
import test_sprint_branch
import test_step_into_sprint
from fastapi.testclient import TestClient
from test_sprint_branch import git, start
from test_step_into_sprint import end, work

from hubd import review
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.review import sprint

repo = test_sprint_branch.repo  # a git repo, steps 201, 202 (sprint 2) and x1
sprint_hub = test_step_into_sprint.sprint_hub  # `review: sprint`, a third step 203

PROGRESS = """# Progress

## 2026-12-01 — Step 201 built (branch step/201-a)

Time: 0.5 h (agent 0.5 h, Anis not recorded)

- Built: b.txt.

## 2026-12-01 — Step 2010 built (branch step/2010-x)

Time: 3 h
"""


def get(hub: Hub, url: str) -> dict:
    response = TestClient(create_app(hub)).get(url)
    assert response.status_code == 200, response.text
    return response.json()


def merged(hub: Hub, repo: Path, step_id: str, branch: str, name: str) -> None:
    """Run `step_id`, commit `name` on its branch, end the run: 802 merges it into sprint/2."""
    start(hub, step_id)
    work(repo, branch, name, f"{step_id}\n")
    end(hub, step_id)


def test_review_whole_diff_and_each_step_its_own(repo: Path, sprint_hub: Hub) -> None:
    (repo / "sprint" / "PROGRESS.md").write_text(PROGRESS)
    checklist = repo / "sprint" / "progress" / "201.md"
    checklist.write_text("# Step 201\n- [x] Do it\n")
    sprint_hub._reload_tasks(checklist.resolve())  # the watcher's move
    merged(sprint_hub, repo, "201", "step/201-a", "b.txt")
    merged(sprint_hub, repo, "202", "step/202-b", "c.txt")
    bulk = repo / "sprint" / "bulk"
    bulk.mkdir(parents=True, exist_ok=True)
    (bulk / "202-decisions.md").write_text("- picked A\n\nSTOPPED: needs Anis\n")
    review = get(sprint_hub, "/projects/demo/sprints/2/review")
    assert (review["base"], review["branch"]) == ("main", "sprint/2")
    assert review["diff"] == git(repo, "diff", "main...sprint/2")
    assert review["stat"] == git(repo, "diff", "--stat", "main...sprint/2")
    assert "b.txt" in review["diff"] and "c.txt" in review["diff"]
    steps = {s["step"]: s for s in review["steps"]}
    assert list(steps) == ["201", "202", "203"]
    one, two, three = steps["201"], steps["202"], steps["203"]
    assert "b.txt" in one["diff"] and "c.txt" not in one["diff"]
    assert "c.txt" in two["diff"] and "b.txt" not in two["diff"]
    assert one["stat"].startswith("b.txt | 1 +")
    assert (one["state"], one["note"], one["hours"]) == ("done", None, 0.5)
    assert one["report"].startswith("## 2026-12-01 — Step 201 built")
    assert "2010" not in one["report"]
    assert (one["decisions"], two["decisions"]) == ([], ["- picked A", "STOPPED: needs Anis"])
    assert one["tasks"] == [{"text": "Do it", "state": "done"}]
    assert (two["hours"], two["report"], two["tasks"]) == (None, "", [])
    # Not run yet: listed, with no diff.
    assert (three["state"], three["diff"], three["stat"]) == ("todo", None, None)


def test_review_404(sprint_hub: Hub) -> None:
    client = TestClient(create_app(sprint_hub))
    assert client.get("/projects/nope/sprints/2/review").status_code == 404
    response = client.get("/projects/demo/sprints/9/review")
    assert response.status_code == 404
    assert response.json() == {"detail": "project demo: no step in sprint 9"}


def test_review_409_on_a_review_step_project(hub: Hub) -> None:
    response = TestClient(create_app(hub)).get("/projects/demo/sprints/1/review")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "project demo has review: step, each step is reviewed on its own"
    }


def test_review_before_any_run_has_no_sprint_branch(sprint_hub: Hub) -> None:
    review = get(sprint_hub, "/projects/demo/sprints/2/review")
    assert (review["diff"], review["stat"]) == ("", "")
    assert all(s["diff"] is None for s in review["steps"])


def test_ready_only_when_every_step_merged(repo: Path, sprint_hub: Hub) -> None:
    merged(sprint_hub, repo, "201", "step/201-a", "b.txt")
    merged(sprint_hub, repo, "202", "step/202-b", "c.txt")
    assert get(sprint_hub, "/projects/demo/sprints/2/review")["ready"] is False  # 203 is todo
    merged(sprint_hub, repo, "203", "step/203-c", "d.txt")
    assert get(sprint_hub, "/projects/demo/sprints/2/review")["ready"] is True


def test_not_ready_with_a_conflict(repo: Path, sprint_hub: Hub) -> None:
    start(sprint_hub, "201")
    start(sprint_hub, "202")  # both from sprint/2 as it is now: both edit a.txt
    work(repo, "step/201-a", "a.txt", "201\n")
    work(repo, "step/202-b", "a.txt", "202\n")
    end(sprint_hub, "201")
    end(sprint_hub, "202")
    review = get(sprint_hub, "/projects/demo/sprints/2/review")
    two = review["steps"][1]
    assert (two["state"], two["note"], two["diff"]) == ("done", "merge conflict in a.txt", None)
    assert review["ready"] is False
    # Not only 203 (todo): 201 merged and 202 in conflict is not ready either.
    both = [sprint_hub.entry("demo", "201"), sprint_hub.entry("demo", "202")]
    assert sprint(repo, "main", 2, both)["ready"] is False
    assert sprint(repo, "main", 2, both[:1])["ready"] is True


def test_big_diff_is_cut_the_stat_never(
    repo: Path, sprint_hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(review, "CAP", 200)
    start(sprint_hub, "201")
    work(repo, "step/201-a", "big.txt", "".join(f"line {i}\n" for i in range(100)))
    work(repo, "step/201-a", "small.txt", "small\n")
    end(sprint_hub, "201")
    got = get(sprint_hub, "/projects/demo/sprints/2/review")
    one = got["steps"][0]
    for part in (got, one):
        assert part["truncated"] is True and len(part["diff"].encode()) <= 200
        assert part["diff"].endswith(" lines]") and "big.txt" in part["diff"]
        assert "small.txt" in part["stat"] and "2 files changed, 101 insertions" in part["stat"]


def test_binary_and_latin1_files(repo: Path, sprint_hub: Hub) -> None:
    start(sprint_hub, "201")
    git(repo, "switch", "-q", "step/201-a")
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    (repo / "old.txt").write_bytes("caf\xe9\n".encode("latin-1"))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "binary")
    git(repo, "switch", "-q", "main")
    end(sprint_hub, "201")
    one = get(sprint_hub, "/projects/demo/sprints/2/review")["steps"][0]
    assert "Binary files /dev/null and b/logo.png differ" in one["diff"]
    logo = [x.split() for x in one["stat"].splitlines() if "logo.png" in x]
    assert logo == [["logo.png", "|", "Bin", "0", "->", "11", "bytes"]]
    assert "+caf�" in one["diff"] and one["truncated"] is False


def events(hub: Hub, do: Callable[[], object]) -> list[dict]:
    """The events `do` sends."""
    with hub.subscribe() as queue:
        do()
        got = []
        while not queue.empty():
            got.append(queue.get_nowait())
    return got


def test_sprint_event_when_a_step_merges_or_changes(repo: Path, sprint_hub: Hub) -> None:
    sprint = {"type": "sprint", "project": "demo", "sprint": 2}
    got = events(sprint_hub, lambda: start(sprint_hub, "201"))
    assert sprint in got
    work(repo, "step/201-a", "b.txt", "201\n")
    got = events(sprint_hub, lambda: end(sprint_hub, "201"))
    merged_at = next(i for i, e in enumerate(got) if e["type"] == "step" and e["sprint_commit"])
    assert got[merged_at + 1] == sprint


def test_no_sprint_event_on_a_review_step_project(hub: Hub) -> None:
    got = events(hub, lambda: asyncio.run(hub.start("demo", "104")))
    assert [e["type"] for e in got if e["type"] in ("step", "sprint")] == ["step"]
