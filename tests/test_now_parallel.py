"""Now with a parallel sprint beside the day's lane (1205)."""

import asyncio
from datetime import date
from pathlib import Path

from test_now import ask, now
from test_two_queues import all_steps as all_steps
from test_two_queues import new_hub
from test_two_queues import repo as repo
from test_two_queues import trees as trees

from hubd.model import DayPlan, DayProject


class Kept(list):
    """The workspace of each start of the hub's runner."""

    def __init__(self, hub) -> None:
        start = hub.runner.start

        async def spy(step, session_id, model, cwd, comment, workspace, *args, **kwargs):
            self.append(workspace)
            await start(step, session_id, model, cwd, comment, workspace, *args, **kwargs)

        hub.runner.start = spy
        super().__init__()


def test_both_sprints_have_a_card_and_their_needs_name_them(
    vault: Path, repo: Path, trees: Path
) -> None:
    hub = new_hub(vault, trees)
    hub.index.projects["demo"].workspace = 4
    workspaces = Kept(hub)
    lane = DayProject(project="demo", mode="with-me", goal="202")
    plan = DayPlan(date=date.today(), shifts={"day": "0-24"}, projects=[lane])
    asyncio.run(hub.save_day(plan))
    assert now(hub)["parallel"] == [] and now(hub)["two"] == []

    async def both() -> None:
        await hub.bulk("demo", 2, 3)
        await hub.start("demo", "201")

    asyncio.run(both())
    assert workspaces == [4, 4]
    view = now(hub)
    [card] = view["parallel"]
    assert (card["lane"], card["sprint"], card["state"]) == ("A", 3, "running")
    assert card["current"]["step"] == "301"
    assert [n["step"] for n in card["next"]] == ["302"]
    assert view["two"] == ["demo"]

    ask(repo, "301")
    asyncio.run(hub.reload(repo / "sprint" / "questions" / "301.md"))
    view = now(hub)
    assert view["parallel"][0]["state"] == "asks"
    assert [(n["step"], n["sprint"]) for n in view["needs"]] == [("301", 3)]

    hub._bulk_stop("demo/3", "301", "no network")
    view = now(hub)
    [card] = view["parallel"]
    assert (card["state"], card["reason"]) == ("stopped", "no network")
    assert ("stopped", "301") in [(n["kind"], n["step"]) for n in view["needs"]]

    asyncio.run(hub.bulk_cancel("demo", 3))  # dismissed: the card goes
    assert now(hub)["parallel"] == []
