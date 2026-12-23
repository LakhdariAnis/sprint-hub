"""Who goes first (1403): one running step per `Uses:` word, a turn for a step that waits long, and
nothing on a full disk. The two projects of `test_wait_for_room`, and a made-up PC."""

import asyncio
from datetime import timedelta
from pathlib import Path

from test_bulk import checklist
from test_sprint_branch import repo as repo
from test_wait_for_room import check, doing, lane, new_hub, session, start_day, waits
from test_wait_for_room import state as state  # `demo` 201-203 and `other` 401-402, all big

from hubd.daemon import Hub


def spec(vault: Path, step_id: str, *lines: str) -> None:
    """The step file, with only these lines."""
    folder = "other-repo" if step_id.startswith("4") else "demo-repo"
    [path] = (vault / folder / "sprint").glob(f"{step_id}-*.md")
    path.write_text("\n".join([f"# Step {step_id}", *lines, "", "## Tasks", "- Do", ""]))


def later(hub: Hub, minutes: float) -> None:
    at = hub.now() + timedelta(minutes=minutes)
    hub.now = lambda: at


def ends(hub: Hub, vault: Path, step_id: str) -> None:
    """A minute later the run ends as it should: its queue goes on, then hubd looks at all."""
    project, folder = ("other", "other-repo") if step_id[0] == "4" else ("demo", "demo-repo")
    later(hub, 1)
    checklist(vault / folder, step_id)
    asyncio.run(hub.run_stopped(session(hub, project, step_id), step_id))
    assert step_id not in doing(hub)
    check(hub)


def test_one_emulator_for_all_projects(vault: Path, repo: Path, state: Path) -> None:
    """One ends, the other starts: not the next step of the queue that just had it."""
    for step_id in ("201", "202", "401"):
        spec(vault, step_id, "Size: small", "Uses: emulator")
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 3))
    asyncio.run(hub.bulk("other", 2))
    assert doing(hub) == ["201"]
    assert waits(hub, "other") == "401: waiting for the emulator, 201 has it"
    ends(hub, vault, "201")
    assert doing(hub) == ["401"]
    assert waits(hub, "demo") == "202: waiting for the emulator, 401 is next"
    check(hub)  # a minute later
    assert waits(hub, "demo") == "202: waiting for the emulator, 401 has it"
    assert hub.notifier.sent == []


def test_the_word_is_free_when_the_terminal_was_closed(
    vault: Path, repo: Path, state: Path
) -> None:
    for step_id in ("201", "401"):
        spec(vault, step_id, "Size: small", "Uses: emulator")
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.bulk("other", 1))
    hub.runner.running = lambda s: False  # its end never came
    hub.entry("demo", "201").step.runs[-1].started -= timedelta(minutes=5)
    check(hub)
    assert doing(hub) == ["201", "401"]


def test_any_word_works_and_other_words_do_not_wait(vault: Path, repo: Path, state: Path) -> None:
    spec(vault, "201", "Size: small", "Uses: robot-sim, gpu")
    spec(vault, "401", "Size: small", "Uses: GPU")
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other") == "401: waiting for the gpu, 201 has it"
    spec(vault, "401", "Size: small", "Uses: emulator")
    check(hub)
    assert doing(hub) == ["201", "401"]


def test_a_step_started_by_hand_has_the_word(vault: Path, repo: Path, state: Path) -> None:
    for step_id in ("201", "401"):
        spec(vault, step_id, "Size: small", "Uses: emulator")
    hub = new_hub(vault, state)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other") == "401: waiting for the emulator, 201 has it"
    asyncio.run(hub.finish("demo", "201"))
    check(hub)
    assert doing(hub) == ["401"]


def test_a_lane_waits_for_the_word(vault: Path, repo: Path, state: Path) -> None:
    for step_id in ("201", "401"):
        spec(vault, step_id, "Size: small", "Uses: emulator")
    hub = new_hub(vault, state)
    start_day(hub, ("other", "alone", "401"), ("demo", "with-me", "201"))
    assert doing(hub) == ["401"]
    assert lane(hub, "demo")["reason"] == "waiting for the emulator, 401 has it"
    ends(hub, vault, "401")
    assert doing(hub) == ["201"]


def test_a_step_that_lacks_another_word_holds_nobody_up(
    vault: Path, repo: Path, state: Path
) -> None:
    """401 waits longer, but for the gpu: 202 may have the emulator meanwhile."""
    spec(vault, "201", "Size: small", "Uses: emulator")
    spec(vault, "202", "Size: small", "Uses: emulator")
    spec(vault, "203", "Size: small", "Uses: gpu")
    spec(vault, "401", "Size: small", "Uses: emulator, gpu")
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 2))
    asyncio.run(hub.bulk("other", 1))
    hub.starting.add(("demo", "203"))
    ends(hub, vault, "201")
    assert doing(hub) == ["202"]
    hub.starting.clear()
    ends(hub, vault, "202")
    assert doing(hub) == ["401"]
