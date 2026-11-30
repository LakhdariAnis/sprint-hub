import asyncio
from pathlib import Path

from test_sprint_branch import make_hub, repo  # noqa: F401  # its fixture: steps 201, 202, x1

from hubd import bulk


def test_only_bulk_runs_get_the_rules(vault: Path, repo: Path) -> None:  # noqa: F811
    hub = make_hub(vault, "sprint")
    asyncio.run(hub.start("demo", "201", in_bulk=True))
    asyncio.run(hub.start("demo", "202"))
    first, second = (s for s, _ in hub.runner.started)
    assert hub.runner.bulk == {first: bulk.rules("201")}
    assert "sprint/bulk/201-decisions.md" in bulk.rules("201")
    assert second not in hub.runner.bulk
