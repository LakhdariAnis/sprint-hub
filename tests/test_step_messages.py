"""Messages from Anis to a step chat (1214): each gets there once, whatever the chat does."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_bulk import state as state  # its fixtures: steps 201-203 of sprint 2, `review: sprint`
from test_sprint_branch import git
from test_sprint_branch import repo as repo

from hubd import daemon, messages
from hubd.api import create_app
from hubd.daemon import CLOSED, Hub
from hubd.messages import MARK
from hubd.model import State
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition

OPEN = "3f2a…c91"  # 102's run, `doing` in the fixture vault
DONE = "7b1e…a04"  # 103's, `done`
CHANGES = "9c3d…e12"  # 104's, `changes`


class Clock:
    def __init__(self, hub: Hub) -> None:
        self.at = 100.0
        hub.clock = lambda: self.at


def new_hub(vault: Path) -> Hub:
    path = vault / "state" / "bulk.json"
    return Hub(vault, lambda ended: FakeRunner(ended, delay=60), Recorder(), state=path)


@pytest.fixture
def hub(vault: Path) -> Hub:
    (vault / "demo-repo" / "sprint" / "102-api.md").write_text("# Step 102\n\n## Tasks\n- Do it\n")
    (vault / "demo-repo" / "sprint" / "103-ui.md").write_text("# Step 103\n\n## Tasks\n- Show it\n")
    return new_hub(vault)


def alone(vault: Path) -> None:
    """102 is not running any more: the folder is free."""
    path = vault / "projects/demo/steps/102.md"
    path.write_text(path.read_text().replace("state: doing", "state: done", 1))


def run(main: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(main())


async def write(hub: Hub, step: str, *texts: str) -> list[str]:
    return [(await hub.message("demo", step, t))["id"] for t in texts]


async def closed(hub: Hub, clock: Clock) -> None:
    """Two looks: a chat's process has to be gone for a moment."""
    await hub.deliver()
    clock.at += CLOSED
    await hub.deliver()


def states(hub: Hub) -> list[str]:
    return [m["state"] for m in hub.messages.values()]


def reasons(hub: Hub) -> list[str | None]:
    return [m["reason"] for m in hub.messages.values()]


# Claude works


def test_a_working_chat_gets_two_in_order_and_once(hub: Hub) -> None:
    async def main() -> None:
        ids = await write(hub, "102", "first", "second\nline")
        given = hub.hook_messages(OPEN, "102", working=True)
        assert given["ids"] == ids
        said = f"{MARK}first\n\n{MARK}second\nline\n\nAnswer in this chat. {messages.QUOTE}"
        assert given["text"] == said  # it is `doing`: nothing about a branch
        assert states(hub) == ["waiting"] * 2  # not before the hook has them
        assert hub.hook_took(OPEN, "102", ids)
        assert states(hub) == ["got"] * 2
        assert not hub.hook_took(OPEN, "102", ids)  # another hook at the same moment
        assert hub.hook_messages(OPEN, "102")["ids"] == []
        await hub.deliver()
        assert hub.runner.resumed == []

    run(main)


def test_two_that_came_in_the_wrong_order(hub: Hub) -> None:
    async def main() -> None:
        now = datetime.now()
        await hub.message("demo", "102", "second", "b", now)
        await hub.message("demo", "102", "first", "a", now - timedelta(seconds=5))
        assert hub.hook_messages(OPEN, "102")["ids"] == ["a", "b"]

    run(main)


def test_what_does_not_fit_goes_next_time(hub: Hub) -> None:
    async def main() -> None:
        ids = await write(hub, "102", "a" * 5000, "b" * 5000)
        given = hub.hook_messages(OPEN, "102")
        assert given["ids"] == ids[:1] and len(given["text"]) < messages.ROOM
        assert hub.hook_took(OPEN, "102", ids[:1])
        assert hub.hook_messages(OPEN, "102")["ids"] == ids[1:]

    run(main)
    with pytest.raises(InvalidTransition, match="8000 characters at most"):
        asyncio.run(hub.message("demo", "102", "x" * 8001))


def test_an_open_permission_holds_it(hub: Hub) -> None:
    async def main() -> None:
        ids = await write(hub, "102", "hi")
        hub.run_waiting(OPEN, "102", "permission")
        assert hub.hook_messages(OPEN, "102", since=1.0) == {"ids": [], "text": "", "listen": True}
        assert not hub.hook_took(OPEN, "102", ids)
        await hub.deliver()
        assert reasons(hub) == ["Claude waits for a permission on the laptop"]
        assert hub.hook_messages(OPEN, "102", working=True)["ids"] == ids  # answered: tools ran
        assert not hub.asking

    run(main)


def test_another_session_gets_nothing(hub: Hub) -> None:
    run(lambda: write(hub, "103", "hi"))
    with TestClient(create_app(hub)) as client:
        body = {"session_id": "nested", "step": "103"}
        assert client.post("/runs/messages", json=body).status_code == 404


# Open and idle


def test_an_idle_chat_of_a_finished_step_wakes_up(vault: Path, hub: Hub) -> None:
    alone(vault)
    hub = new_hub(vault)

    async def main() -> None:
        assert hub.hook_messages(DONE, "103", since=5.0)["listen"]
        ids = await write(hub, "103", "one more thing")
        await hub.deliver()
        assert reasons(hub) == [None]  # the listener takes it in a moment
        given = hub.hook_messages(DONE, "103", since=5.0)
        assert "Its branch is step/103-ui" in given["text"]
        assert hub.hook_took(DONE, "103", ids)
        step = hub.entry("demo", "103").step
        assert step.state == State.doing and [r.session for r in step.runs] == [DONE, DONE]
        assert "state: doing" in (vault / "projects/demo/steps/103.md").read_text()
        # the turn that answers is the whole run
        assert await hub.run_stopped(DONE, "103", background=True) is False
        assert hub.entry("demo", "103").step.state == State.doing
        assert await hub.run_stopped(DONE, "103")
        step = hub.entry("demo", "103").step
        assert step.state == State.done and step.runs[-1].minutes == 0
        assert hub.notifier.sent[-1][0] == "Claude answered"
        assert hub.runner.resumed == []

    run(main)


def test_a_listener_gives_nothing_to_a_chat_that_works(hub: Hub) -> None:
    """Else a bulk run's turn end finds no message, and ends the step Claude wakes up in."""

    async def main() -> None:
        hub.hook_messages(OPEN, "102", working=True)
        ids = await write(hub, "102", "hi")
        assert hub.hook_messages(OPEN, "102", since=1.0)["ids"] == []
        await hub.run_stopped(OPEN, "102")  # the turn end gives it, not the listener
        assert hub.hook_messages(OPEN, "102", since=1.0)["ids"] == []
        assert hub.hook_messages(OPEN, "102")["ids"] == ids
        hub.run_waiting(OPEN, "102", "idle")  # that hook failed: quiet for a minute
        assert hub.hook_messages(OPEN, "102", since=1.0)["ids"] == ids
        assert hub.hook_took(OPEN, "102", ids)
        assert OPEN in hub.working
        await hub.run_stopped(OPEN, "102")
        assert OPEN not in hub.working

    run(main)


def test_the_newest_listener_stays(hub: Hub) -> None:
    assert hub.hook_messages(OPEN, "102", since=5.0)["listen"]
    assert hub.hook_messages(OPEN, "102", since=9.0)["listen"]
    assert not hub.hook_messages(OPEN, "102", since=5.0)["listen"]
    hub.entry("demo", "102").step.state = State.approved
    assert not hub.hook_messages(OPEN, "102", since=9.0)["listen"]


def test_an_open_chat_with_no_listener_says_what_to_do(hub: Hub) -> None:
    async def main() -> None:
        await write(hub, "102", "hi")
        await hub.deliver()
        assert "hubd install-hook" in reasons(hub)[0]
        assert hub.runner.resumed == []  # never a second Claude on a live chat

    run(main)


# Closed


def test_a_closed_chat_is_resumed_with_it(vault: Path, hub: Hub) -> None:
    alone(vault)
    hub = new_hub(vault)
    hub.runner.ended.add(DONE)
    clock = Clock(hub)

    async def main() -> None:
        await write(hub, "103", "--help", "two")
        await hub.deliver()
        assert hub.runner.resumed == []  # its SessionEnd may be on its way
        await closed(hub, clock)
        [(session, prompt)] = hub.runner.resumed
        assert session == DONE
        assert prompt.startswith(f"{MARK}--help\n\n{MARK}two\n\n")  # never read as a flag
        assert states(hub) == ["got"] * 2
        assert hub.entry("demo", "103").step.state == State.doing
        await closed(hub, clock)
        assert len(hub.runner.resumed) == 1
        assert await hub.run_stopped(DONE, "103")
        assert hub.entry("demo", "103").step.state == State.done

    run(main)


def test_a_step_in_changes_gets_the_comment_too(vault: Path, hub: Hub) -> None:
    alone(vault)
    hub = new_hub(vault)
    hub.runner.ended.add(CHANGES)

    async def main() -> None:
        await write(hub, "104", "and be short")
        await closed(hub, Clock(hub))
        [(_, prompt)] = hub.runner.resumed
        assert "and be short" in prompt and "earlier run: Add the install section." in prompt
        assert hub.entry("demo", "104").step.state == State.doing

    run(main)


def test_a_run_that_is_gone_goes_on(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    hub.runner.ended.add(OPEN)
    clock = Clock(hub)

    async def main() -> None:
        await write(hub, "102", "go on")
        entry = hub.entry("demo", "102")
        monkeypatch.setattr(daemon, "STARTING", timedelta(days=9999))
        await closed(hub, clock)
        assert hub.runner.resumed == []  # just started: its process comes
        monkeypatch.undo()
        await hub.deliver()
        assert len(hub.runner.resumed) == 1
        assert await hub.run_stopped(OPEN, "102") is False  # an unfinished run: `doing` stays
        assert entry.step.state == State.doing

    run(main)


def test_a_terminal_that_does_not_open_refuses_it(vault: Path, hub: Hub) -> None:
    alone(vault)
    hub = new_hub(vault)
    hub.runner.ended.add(DONE)

    async def no(*_: object) -> None:
        raise InvalidTransition("terminal did not launch")

    hub.runner.resume = no

    async def main() -> None:
        await write(hub, "103", "hi")
        await closed(hub, Clock(hub))
        assert states(hub) == ["refused"] and reasons(hub) == ["terminal did not launch"]
        step = hub.entry("demo", "103").step
        assert step.state == State.done and len(step.runs) == 1
        assert hub.notifier.sent == [("Message not sent", "demo 103: terminal did not launch")]

    run(main)


# Another step in the folder, a bulk run


def test_a_busy_folder_says_which_step(hub: Hub) -> None:
    hub.runner.ended.add(DONE)
    clock = Clock(hub)

    async def main() -> None:
        ids = await write(hub, "103", "hi")
        await closed(hub, clock)
        assert reasons(hub) == ["step 102 works in the same folder: Claude gets it after that"]
        assert hub.hook_messages(DONE, "103", since=1.0)["ids"] == []
        assert not hub.hook_took(DONE, "103", ids)
        await hub.finish("demo", "102")
        await closed(hub, clock)
        assert states(hub) == ["got"]

    run(main)


def tick(repo: Path, step: str) -> None:
    folder = repo / "sprint" / "progress"
    folder.mkdir(exist_ok=True)
    (folder / f"{step}.md").write_text(f"# Step {step}\n- [x] Do it\n")


def test_a_bulk_run_gives_the_message_first_and_merges_after(
    vault: Path, repo: Path, state: Path
) -> None:
    alone(vault)
    hub = new_hub(vault)

    async def main() -> None:
        await hub.bulk("demo", 2)
        session = hub.runner.started[0][0]
        git(repo, "switch", "-q", "step/201-a")
        git(repo, "commit", "-q", "--allow-empty", "-m", "work")
        await asyncio.sleep(0)  # the fake run writes its checklist once
        tick(repo, "201")
        ids = await write(hub, "201", "wait")
        assert await hub.run_stopped(session, "201")
        assert hub.bulk_status("demo")["running"] == "201"
        assert hub.entry("demo", "201").step.state == State.doing
        assert hub.hook_messages(session, "201")["ids"] == ids
        assert hub.hook_took(session, "201", ids)
        assert await hub.run_stopped(session, "201")  # answered
        assert hub.entry("demo", "201").step.sprint_commit
        assert hub.bulk_status("demo")["running"] == "202"
        # A message to the finished step now: not between two steps of the queue.
        await write(hub, "201", "later")
        await hub.deliver()
        assert "step 202 works in the same folder" in reasons(hub)[1]
        hub.entry("demo", "202").step.state = State.done
        await hub.deliver()
        assert "step 202 works in the same folder" in reasons(hub)[1]  # the queue has not moved on

    run(main)


# Refused, and a restart


def test_who_refuses(hub: Hub) -> None:
    def refused(step: str, match: str) -> None:
        with pytest.raises(InvalidTransition, match=match):
            asyncio.run(hub.message("demo", step, "hi"))

    refused("101", "manual step")
    refused("105", "approved, its chat is over")
    hub.entry("demo", "104").step.state = State.todo
    refused("104", "no chat yet, start the step first")
    assert hub.messages == {}


def test_approved_while_it_waits(hub: Hub) -> None:
    async def main() -> None:
        await write(hub, "103", "hi")
        hub.entry("demo", "103").step.state = State.approved
        await hub.deliver()
        assert reasons(hub) == ["step 103: approved before Claude got it"]
        assert states(hub) == ["refused"]

    run(main)


def test_a_restart_keeps_what_waits_and_gives_nothing_twice(vault: Path, hub: Hub) -> None:
    async def before() -> None:
        [first] = await write(hub, "102", "one")
        assert hub.hook_took(OPEN, "102", [first])
        await write(hub, "102", "two", "three")

    run(before)
    again = new_hub(vault)
    assert states(again) == ["got", "waiting", "waiting"]
    given = again.hook_messages(OPEN, "102")
    assert "one" not in given["text"] and given["text"].index("two") < given["text"].index("three")


def test_a_restart_in_the_middle_of_a_resume(vault: Path, hub: Hub) -> None:
    run(lambda: write(hub, "102", "one"))
    message = next(iter(hub.messages.values()))
    message.update(state="sending", session=OPEN)
    hub._messages_changed(None)
    assert states(new_hub(vault)) == ["got"]  # its process is there

    class Gone(FakeRunner):
        def running(self, session_id: str) -> bool:
            return False

    path = vault / "state" / "bulk.json"
    assert states(Hub(vault, Gone, Recorder(), state=path)) == ["waiting"]


def test_the_routes(hub: Hub) -> None:
    with TestClient(create_app(hub)) as client:
        r = client.post("/steps/demo/102/message", json={"text": "  hi "})
        assert r.status_code == 200
        [shown] = client.get("/steps/demo/102").json()["messages"]
        assert shown["text"] == "hi" and shown["id"] == r.json()["id"]
        assert client.post("/steps/demo/102/message", json={"text": " "}).status_code == 422
        assert client.post("/steps/demo/105/message", json={"text": "x"}).status_code == 409
        who = {"session_id": OPEN, "step": "102"}
        turn = client.post("/runs/waiting", json={**who, "kind": "turn"}).json()
        assert turn["ids"] == [shown["id"]] and turn["sent"] is False
        assert hub.notifier.sent == []  # no "Claude answered": it goes on
        took = {**who, "ids": turn["ids"]}
        assert client.post("/runs/messages/took", json=took).json() == {"took": True}
        assert client.post("/runs/messages/took", json=took).json() == {"took": False}
        assert client.get("/steps/demo/102").json()["messages"] == []
        assert client.post("/runs/messages", json={**who, "since": 1}).json() == {
            "ids": [],
            "text": "",
            "listen": True,
        }
    assert json.loads(hub.messages_path.read_text())[shown["id"]]["state"] == "got"
