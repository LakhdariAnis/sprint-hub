"""A step written by a chat (1114): its files land one by one, in any order."""

import asyncio
from itertools import permutations
from pathlib import Path

import pytest

from hubd.daemon import Hub

FILES = {
    "spec": ("sprint/119-new.md", "# Step 119 — A new one\n\nBody.\n"),
    "command": (
        ".claude/commands/sprint-119.md",
        "---\nmodel: opus\nhours: 1\nneeds: [104]\n---\nDo it.\n",
    ),
}


@pytest.mark.parametrize("order", list(permutations(FILES)), ids="-".join)
def test_model_and_needs_arrive_whatever_the_order(
    vault: Path, hub: Hub, order: tuple[str, ...]
) -> None:
    repo = vault / "demo-repo"

    async def main() -> None:
        for name in order:
            path = repo / FILES[name][0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(FILES[name][1])
            await hub.reload(path)

    asyncio.run(main())
    step = hub.entry("demo", "119").step
    assert (step.model, step.needs, step.sprint) == ("opus", ["104"], 1)
    assert hub.entry("demo", "119").planned == 1
