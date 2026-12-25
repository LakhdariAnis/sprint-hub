"""The chat of a finished step beside a running one (1611b), with real git repos."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
import test_parallel
from conftest import Recorder, needs
from test_parallel import Where, git, step_file

from hubd.daemon import CLOSED, Hub
from hubd.model import State
from hubd.states import InvalidTransition

repo = test_parallel.repo
Main = Callable[[], Awaitable[None]]


def new_hub(vault: Path, trees: Path) -> Hub:
    state = vault / "state" / "bulk.json"
    return Hub(vault, lambda end: Where(end, delay=60), Recorder(), folders=trees, state=state)


@pytest.fixture
def trees(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("trees")


@pytest.fixture
def hub(vault: Path, repo: Path, trees: Path) -> Hub:
    """201, 202 and 203 are todo, 203 needs 201; nothing else runs."""
    path = vault / "projects/demo/steps/102.md"
    path.write_text(path.read_text().replace("state: doing", "state: done", 1))
    (vault / "projects/demo/steps/203.md").write_text(step_file("203", "step/203-x"))
    (repo / "sprint" / "203-x.md").write_text("# Step 203\n\n## Tasks\n- Do it\n")
    needs(vault, "203", "201")
    return new_hub(vault, trees)


def write(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(text)
    git(folder, "add", name)
    git(folder, "commit", "-q", "-m", f"{name}: {text}")


def tick(repo: Path, step_id: str) -> None:
    (repo / "sprint" / "progress").mkdir(exist_ok=True)
    (repo / "sprint" / "progress" / f"{step_id}.md").write_text("- [x] Do it\n")


def session(hub: Hub, step_id: str) -> str:
    return hub.entry("demo", step_id).step.runs[-1].session


async def work(hub: Hub, repo: Path, step_id: str, name: str, text: str) -> None:
    """What Claude does in a run: its branch, a commit, the checklist."""
    await asyncio.sleep(0)  # the fake run writes its own checklist once
    git(repo, "switch", "-q", f"step/{step_id}-x")
    write(repo, name, text)
    tick(repo, step_id)


async def end(hub: Hub, step_id: str) -> None:
    """The turn that was the whole run is over, and hubd closed its terminal."""
    assert await hub.run_stopped(session(hub, step_id), step_id)
    hub.runner.close(session(hub, step_id))


async def first(hub: Hub, repo: Path) -> None:
    """201 ran and is merged; 202 runs on its branch."""
    await hub.start("demo", "201")
    await work(hub, repo, "201", "a.txt", "one")
    await hub.finish("demo", "201")
    hub.runner.close(session(hub, "201"))
    assert hub.entry("demo", "201").step.sprint_note is None
    await hub.start("demo", "202")
    git(repo, "switch", "-q", "step/202-x")
    (repo / "half.txt").write_text("half done\n")


async def say(hub: Hub, text: str, step_id: str = "201") -> Path:
    """A message; the folder its chat opened in."""
    clock = hub.clock()
    await hub.message("demo", step_id, text)
    await hub.deliver()
    hub.clock = lambda: clock + CLOSED + 1
    await hub.deliver()
    hub.clock = lambda: clock
    hub.closed.clear()
    assert [m["state"] for m in hub.messages.values()][-1] == "got", hub.messages
    return hub.runner.cwds[-1]


def look(folder: Path) -> tuple[str, ...]:
    files = {str(p): p.read_bytes() for p in folder.glob("*") if p.is_file()}
    status = git(folder, "status", "--porcelain", "--branch")
    return git(folder, "rev-parse", "HEAD"), status, repr(files)


def run(main: Main) -> None:
    asyncio.run(main())


def titles(hub: Hub) -> list[str]:
    return [title for title, _ in hub.notifier.sent]


@pytest.mark.parametrize("how", ["message", "o", "changes"])
def test_a_finished_step_works_beside_the_running_one(
    hub: Hub, repo: Path, trees: Path, how: str
) -> None:
    async def main() -> None:
        await first(hub, repo)
        before = look(repo)
        if how == "message":
            tree = await say(hub, "make it two")
        elif how == "o":
            await hub.reopen("demo", "201")
        else:
            await hub.request_changes("demo", "201", "make it two")
            await hub.start("demo", "201")
        tree = hub.runner.cwds[-1]
        assert tree == trees / "demo" / "step-201"
        assert git(tree, "branch", "--show-current") == "step/201-x"
        asked = hub.runner.resumed[-1]
        assert asked[0] == session(hub, "201")
        assert (how == "o") == (asked[1] == "") and (how == "o" or str(tree) in asked[1])
        assert f"never in {repo}" in hub.runner.rules[asked[0]]
        assert hub._running_in(hub.entry("demo", "202")) is None
        seen = hub.step_json(hub.entry("demo", "201"))
        assert (seen["folder"], seen["own_folder"]) == (str(tree), True)
        write(tree, "a.txt", "two")
        await hub.finish("demo", "201")
        await hub.tidy()  # the terminal is still there
        assert tree.exists()
        assert hub.step_json(hub.entry("demo", "201"))["folder_kept"] == "its chat is still open"
        hub.runner.close(session(hub, "201"))
        await hub.tidy()
        assert not tree.exists() and hub.kept == {}
        assert git(repo, "show", "sprint/2:a.txt") == "two"
        assert look(repo) == before
        step = hub.entry("demo", "201").step
        assert (step.state, len(step.sprint_commit), step.sprint_note) == (State.done, 2, None)
        assert hub.entry("demo", "202").step.state == State.doing

    run(main)


def test_a_free_folder_is_used_as_before(hub: Hub, repo: Path, trees: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        await hub.finish("demo", "202")
        assert await say(hub, "why?") == repo
        assert not (trees / "demo").exists()

    run(main)


def test_only_an_answer_merges_nothing(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        sprint = git(repo, "rev-parse", "sprint/2")
        tree = await say(hub, "why?")
        await end(hub, "201")
        await hub.tidy()
        assert not tree.exists()
        assert git(repo, "rev-parse", "sprint/2") == sprint
        assert hub.entry("demo", "201").step.sprint_note == "nothing to merge"

    run(main)


def test_a_bulk_run_goes_on(hub: Hub, repo: Path) -> None:
    """203 needs 201, which is in the middle of its chat, then ends with a conflict."""

    async def main() -> None:
        await hub.bulk("demo", 3, 2)
        await work(hub, repo, "201", "a.txt", "one")
        await end(hub, "201")
        assert hub.bulk_status("demo")["running"] == "202"
        tree = await say(hub, "make it two")
        write(tree, "a.txt", "two")
        await work(hub, repo, "202", "a.txt", "202's")
        await end(hub, "202")
        assert hub.bulk_status("demo")["running"] == "203"
        assert hub.entry("demo", "201").step.state == State.doing
        await end(hub, "201")
        await hub.tidy()
        assert tree.exists()
        await work(hub, repo, "203", "c.txt", "three")
        await end(hub, "203")
        assert hub.bulks["demo"]["done"] == 3 and not hub.bulk_status("demo").get("stopped")
        assert "Bulk done" in titles(hub)

    run(main)


def test_a_conflict_merges_nothing_and_says_so(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        tree = await say(hub, "make it two")
        write(tree, "a.txt", "two")
        await asyncio.to_thread((repo / "half.txt").unlink)
        await work(hub, repo, "202", "a.txt", "202's")
        await hub.finish("demo", "202")
        sprint = git(repo, "rev-parse", "sprint/2")
        await end(hub, "201")
        assert git(repo, "rev-parse", "sprint/2") == sprint
        await hub.tidy()
        await hub.tidy()
        assert hub.kept == {("demo", "201"): "merge conflict in a.txt"}
        assert hub.entry("demo", "201").step.sprint_note == "merge conflict in a.txt"
        assert titles(hub).count("Merge conflict") == 1  # not each time it is looked at
        [body] = [b for t, b in hub.notifier.sent if t == "Merge conflict"]
        assert f"cd {tree} && git merge sprint/2" in body
        # The next step starts all the same, and the folder's own fix is merged by itself.
        await hub.start("demo", "203")
        git(tree, "merge", "-q", "-X", "ours", "sprint/2")
        await hub.tidy()
        assert not tree.exists() and git(repo, "show", "sprint/2:a.txt") == "two"
        assert hub.entry("demo", "201").step.sprint_note is None

    run(main)


def test_uncommitted_files_keep_the_folder(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        tree = await say(hub, "make it two")
        (tree / "new.txt").write_text("not committed\n")
        await end(hub, "201")
        await hub.tidy()
        assert (tree / "new.txt").read_text() == "not committed\n"
        why = hub.step_json(hub.entry("demo", "201"))["folder_kept"]
        assert why == "uncommitted changes in new.txt"
        assert await say(hub, "commit it") == tree  # it goes on where it was
        write(tree, "new.txt", "now it is")
        await end(hub, "201")
        await hub.tidy()
        assert not tree.exists() and git(repo, "show", "sprint/2:new.txt") == "now it is"

    run(main)


def test_a_branch_still_open_in_the_held_folder(hub: Hub, repo: Path) -> None:
    """202 has not switched yet: the chat works beside the branch, which moves once it can."""

    async def main() -> None:
        await first(hub, repo)
        git(repo, "switch", "-q", "step/201-x")
        before = look(repo)
        tree = await say(hub, "make it two")
        assert git(tree, "branch", "--show-current") == ""
        write(tree, "a.txt", "two")
        await end(hub, "201")
        await hub.tidy()
        assert look(repo) == before and tree.exists()
        assert "is open in another folder" in hub.kept["demo", "201"]
        git(repo, "switch", "-q", "step/202-x")
        await hub.tidy()
        assert not tree.exists() and git(repo, "show", "sprint/2:a.txt") == "two"

    run(main)


def test_no_merge_under_a_step_that_has_the_sprint_open(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        git(repo, "switch", "-q", "sprint/2")
        before = look(repo)
        tree = await say(hub, "make it two")
        write(tree, "a.txt", "two")
        await end(hub, "201")
        await hub.tidy()
        assert look(repo) == before
        assert "step 202 has it open in its folder" in hub.kept["demo", "201"]
        git(repo, "switch", "-q", "step/202-x")
        await hub.tidy()
        assert not tree.exists() and git(repo, "show", "sprint/2:a.txt") == "two"

    run(main)


def test_a_chat_that_opened_the_sprint_does_not_stop_the_others(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        tree = await say(hub, "merge it yourself")
        write(tree, "a.txt", "two")
        git(tree, "switch", "-q", "sprint/2")
        git(tree, "merge", "-q", "--no-ff", "-m", "by hand", "step/201-x")
        (repo / "half.txt").unlink()
        await work(hub, repo, "202", "b.txt", "202's")
        await hub.finish("demo", "202")
        assert hub.entry("demo", "202").step.sprint_note is None
        await end(hub, "201")
        await hub.tidy()
        assert not tree.exists()
        assert git(repo, "show", "sprint/2:a.txt", "sprint/2:b.txt") == "two202's"

    run(main)


@pytest.mark.parametrize("when", ["chat runs", "chat ended"])
def test_a_restart_in_the_middle(hub: Hub, repo: Path, vault: Path, trees: Path, when: str) -> None:
    async def main() -> None:
        await first(hub, repo)
        tree = await say(hub, "make it two")
        write(tree, "a.txt", "two")
        if when == "chat ended":
            await end(hub, "201")
        new = new_hub(vault, trees)  # FakeRunner: what it did not end is alive
        if when == "chat runs":
            assert new.run_dir(new.entry("demo", "201")) == tree
            await new.tidy()
            assert tree.exists()
            await end(new, "201")
        new.runner.close(session(new, "201"))
        await new.tidy()
        assert not tree.exists() and git(repo, "show", "sprint/2:a.txt") == "two"
        assert new.entry("demo", "202").step.state == State.doing

    run(main)


def test_a_step_that_stopped_halfway_still_waits(hub: Hub, repo: Path, trees: Path) -> None:
    """Its files are in the held folder: no other one can go on with them."""

    async def main() -> None:
        await first(hub, repo)
        hub.entry("demo", "201").step.state = State.doing
        hub.entry("demo", "201").run_gone = True
        entry = hub.entry("demo", "201")
        assert "works in the same folder" in hub._message_waits(entry)
        assert not (trees / "demo").exists()

    run(main)


def test_a_chat_left_open_in_the_held_folder_gets_nothing(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await first(hub, repo)
        hub.runner.ended.discard(session(hub, "201"))  # `/clear`: Anis goes on there
        await hub.message("demo", "201", "hi")
        assert hub.hook_messages(session(hub, "201"), "201", since=1.0)["ids"] == []
        await hub.deliver()
        [m] = hub.messages.values()
        assert "once that chat is closed" in m["reason"]
        with pytest.raises(InvalidTransition, match="still open"):
            await hub.reopen("demo", "201")

    run(main)


def test_setup_runs_in_the_folder_first(hub: Hub, repo: Path) -> None:
    (repo / "sprint" / "setup.sh").write_text('pwd >> "$MAIN_REPO/sprint/ran.txt"\n')

    async def main() -> None:
        await first(hub, repo)
        tree = await say(hub, "hi")
        assert (repo / "sprint" / "ran.txt").read_text() == f"{tree}\n"

    run(main)
