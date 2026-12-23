"""Who goes first (1403): one running step per `Uses:` word, a turn for a step that waits long, and
nothing on a full disk. The two projects of `test_wait_for_room`, and a made-up PC."""

import asyncio
import random
from datetime import timedelta
from pathlib import Path

import pytest
from test_bulk import checklist
from test_sprint_branch import git, step_file
from test_sprint_branch import repo as repo
from test_wait_for_room import Pc, check, doing, lane, new_hub, session, start_day, waits
from test_wait_for_room import state as state  # `demo` 201-203 and `other` 401-402, all big

from hubd.daemon import Hub
from hubd.room import SIZES
from hubd.settings import Settings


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
    name = {"2": "demo", "4": "other", "5": "third"}[step_id[0]]
    later(hub, 1)
    checklist(vault / f"{name}-repo", step_id)
    asyncio.run(hub.run_stopped(session(hub, name, step_id), step_id))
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
    asyncio.run(hub.start("demo", "201"))  # by hand: a queue ends its own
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


def project(vault: Path, name: str, *step_ids: str) -> None:
    """One more project with a repo of its own, and steps of one sprint."""
    folder = vault / f"{name}-repo"
    (folder / "sprint" / "progress").mkdir(parents=True)
    steps = vault / "projects" / name / "steps"
    steps.mkdir(parents=True)
    (steps.parent / "project.md").write_text(
        f"---\nname: {name}\nrepo: {name}-repo\nmodel: sonnet\nreview: sprint\nmerge: manual\n---\n"
    )
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "test")
    git(folder, "config", "user.email", "test@hubd.invalid")
    git(folder, "commit", "-q", "--allow-empty", "-m", "start")
    for step_id in step_ids:
        (steps / f"{step_id}.md").write_text(step_file(step_id, f"step/{step_id}-s"))
        (folder / "sprint" / f"{step_id}-s.md").write_text("")


def by_hand(vault: Path) -> None:
    """`fourth` with the small step 601: while it runs, who is next holds the others up."""
    project(vault, "fourth", "601")
    (vault / "fourth-repo" / "sprint" / "601-s.md").write_text("Size: small\n")


def test_a_big_step_is_next_after_30_minutes(vault: Path, repo: Path, state: Path) -> None:
    """The medium steps of `demo` start as soon as the one before ends: 401 never sees 6 GB free."""
    for step_id in ("201", "202", "203"):
        spec(vault, step_id, "Size: medium")
    hub = new_hub(vault, state)
    hub.limits = Settings(runs_ram_gb=8)
    asyncio.run(hub.bulk("demo", 3))
    asyncio.run(hub.bulk("other", 1))
    later(hub, 28)
    ends(hub, vault, "201")  # 29 minutes
    assert doing(hub) == ["202"]
    ends(hub, vault, "202")  # 30 minutes: there is room for 203
    assert doing(hub) == ["401"]
    why = "203: waiting for other 401: it is next, after 30 minutes without RAM"
    assert waits(hub, "demo") == why
    assert hub.bulk_status("demo")["stopped"] is None and hub.notifier.sent == []
    ends(hub, vault, "401")
    assert doing(hub) == ["203"]


def test_who_is_next_holds_nobody_up_while_the_browser_has_the_ram(
    vault: Path, repo: Path, state: Path
) -> None:
    """No step runs, so to wait frees nothing: the others go, one at a time."""
    for step_id in ("201", "202", "203"):
        spec(vault, step_id, "Size: small")
    pc = Pc(5)  # the browser is open: 3 GB for runs, 401 needs 6
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.bulk("other", 1))
    asyncio.run(hub.bulk("demo", 3))
    later(hub, 31)
    ends(hub, vault, "201")
    assert doing(hub) == ["202"] and waits(hub, "other").startswith("401: waiting for RAM")
    pc.free = 100  # the browser is closed: 401 waits for 202 alone, and goes before 203
    pc.used[session(hub, "demo", "202")] = 5
    check(hub)
    assert doing(hub) == ["202"]
    ends(hub, vault, "202")
    assert doing(hub) == ["203", "401"]


def test_the_oldest_goes_first_also_after_a_restart(vault: Path, repo: Path, state: Path) -> None:
    project(vault, "third", "501")
    (vault / "third-repo" / "sprint" / "501-s.md").write_text("Size: small\n")
    by_hand(vault)
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.start("fourth", "601"))
    asyncio.run(hub.bulk("other", 1))
    later(hub, 5)
    asyncio.run(hub.bulk("demo", 1))
    later(hub, 60)
    asyncio.run(hub.bulk("third", 1))
    pc.free = 6.5  # room for the small one alone, but it is not its turn
    now, hub = hub.now, new_hub(vault, state, pc)
    hub.now = now
    check(hub)
    assert doing(hub) == ["601"]
    after = "it is next, after 30 minutes without RAM"
    assert waits(hub, "third") == f"501: waiting for other 401: {after}"
    assert waits(hub, "demo") == f"201: waiting for other 401: {after}"
    assert waits(hub, "other") == "401: waiting for RAM: needs 6 GB, 3 GB free for it"
    pc.free = 100
    check(hub)
    check(hub)
    assert doing(hub) == ["401", "601"]  # 1.5 GB more would do for 501, but 201 is next now
    assert waits(hub, "third") == f"501: waiting for demo 201: {after}"
    ends(hub, vault, "401")
    assert doing(hub) == ["201", "501", "601"]


def test_who_waits_for_a_word_or_is_gone_holds_nobody_up(
    vault: Path, repo: Path, state: Path
) -> None:
    spec(vault, "201", "Size: small", "Uses: emulator")
    spec(vault, "401", "Size: big", "Uses: emulator")
    project(vault, "third", "501", "502")
    by_hand(vault)
    hub = new_hub(vault, state)
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.bulk("other", 1))
    later(hub, 60)
    asyncio.run(hub.bulk("third", 1))
    assert doing(hub) == ["201", "501"]  # 401 waits an hour, but for the emulator

    ends(hub, vault, "501")
    pc = hub.ram
    pc.free = 1
    ends(hub, vault, "201")  # the emulator is free, the RAM is not
    later(hub, 60)
    asyncio.run(hub.start("fourth", "601"))
    pc.free = 7.5
    asyncio.run(hub.bulk("third", 1))
    assert waits(hub, "third").startswith("502: waiting for other 401")
    asyncio.run(hub.bulk_cancel("other"))
    check(hub)
    assert doing(hub) == ["502", "601"]


def test_a_lane_that_waits_long_is_next_too(vault: Path, repo: Path, state: Path) -> None:
    spec(vault, "401", "Size: small")
    by_hand(vault)
    pc = Pc(free=1)
    hub = new_hub(vault, state, pc)
    asyncio.run(hub.start("fourth", "601"))
    start_day(hub, ("demo", "with-me", "201"))
    later(hub, 40)
    pc.free = 6.5
    asyncio.run(hub.bulk("other", 1))
    assert waits(hub, "other").startswith("401: waiting for demo 201: it is next")
    asyncio.run(hub.pause_lane(hub.now().date(), "demo"))
    check(hub)
    assert doing(hub) == ["401", "601"]


@pytest.mark.parametrize("seed", range(4))
def test_no_queue_blocks_another_for_ever(vault: Path, repo: Path, state: Path, seed: int) -> None:
    """Four queues with sizes and words by chance, runs that end by chance: all of it gets done."""
    dice = random.Random(seed)
    queues = {"demo": ["201", "202", "203"], "other": ["401", "402"]}
    queues |= {"third": ["501", "502", "503"], "fourth": ["601", "602", "603"]}
    for name in ("third", "fourth"):
        project(vault, name, *queues[name])
    sizes, words = {}, {}
    for name, step_ids in queues.items():
        for step_id in step_ids:
            size = dice.choice(["small", "medium", "big", "big"])
            words[step_id] = set(dice.sample(["emulator", "gpu"], dice.randint(0, 2)))
            sizes[step_id] = SIZES[size]
            [path] = (vault / f"{name}-repo" / "sprint").glob(f"{step_id}-*.md")
            path.write_text(f"Size: {size}\nUses: {', '.join(words[step_id])}\n")
    hub = new_hub(vault, state)
    for name, step_ids in queues.items():
        asyncio.run(hub.bulk(name, len(step_ids)))
    for _ in range(200):
        now = doing(hub)
        assert sum(sizes[s] for s in now) <= 9
        assert not any(words[a] & words[b] for a in now for b in now if a != b)
        for name, step_ids in queues.items():
            for step_id in step_ids:
                if step_id in now and dice.random() < 0.3:
                    checklist(vault / f"{name}-repo", step_id)
                    asyncio.run(hub.run_stopped(session(hub, name, step_id), step_id))
        later(hub, 10)
        check(hub)
        if not any(q.get("queue") or q.get("running") for q in hub.bulks.values()):
            break
    done = [e.step.step for e in hub.index.steps if e.step.state == "done"]
    assert sorted(done) == sorted(s for step_ids in queues.values() for s in step_ids)


class Disks:
    """`room.disk` with made-up numbers: GB free, on one disk or on two."""

    def __init__(self, free: float) -> None:
        self.free = free
        self.other: float | None = None  # `other-repo` on a disk of its own

    def __call__(self, folder: Path) -> tuple[int, float]:
        if self.other is not None and folder.name == "other-repo":
            return 2, self.other
        return 1, self.free


FULL_DISK = "waiting for disk space: 8.5 GB free, 10 GB needed (Settings)"
TOLD = "8.5 GB free (demo). No step starts by itself until 10 GB are free"


def test_nothing_starts_on_a_full_disk(vault: Path, repo: Path, state: Path) -> None:
    for step_id in ("201", "202", "401"):
        spec(vault, step_id, "Size: small")
    hub = new_hub(vault, state)
    hub.disk = disks = Disks(50)
    asyncio.run(hub.bulk("demo", 3))
    disks.free = 8.5
    ends(hub, vault, "201")
    asyncio.run(hub.bulk("other", 1))
    for _ in range(3):
        later(hub, 1)
        check(hub)
    assert doing(hub) == []
    assert waits(hub, "demo") == f"202: {FULL_DISK}" and waits(hub, "other") == f"401: {FULL_DISK}"
    assert hub.notifier.sent == [("Disk almost full", TOLD)]

    now, hub = hub.now, new_hub(vault, state)  # a restart is no news either
    hub.now, hub.disk = now, disks
    check(hub)
    assert hub.notifier.sent == [] and doing(hub) == []

    disks.free = 10
    check(hub)
    assert doing(hub) == ["202", "401"] and hub.notifier.sent == []


def test_a_disk_around_the_limit_is_told_once_and_a_new_time_again(
    vault: Path, repo: Path, state: Path
) -> None:
    for step_id in ("201", "202", "203"):
        spec(vault, step_id, "Size: small")
    hub = new_hub(vault, state)
    hub.disk = disks = Disks(8.5)
    asyncio.run(hub.bulk("demo", 3))
    disks.free = 10.1
    check(hub)
    assert doing(hub) == ["201"]
    disks.free = 8.5
    ends(hub, vault, "201")
    assert waits(hub, "demo") == f"202: {FULL_DISK}"
    assert hub.notifier.sent == [("Disk almost full", TOLD)]
    disks.free = 30
    check(hub)
    assert doing(hub) == ["202"]
    disks.free = 8.5
    ends(hub, vault, "202")
    assert hub.notifier.sent == [("Disk almost full", TOLD)] * 2


def test_only_the_disk_of_the_repo_counts_and_a_start_by_hand_goes(
    vault: Path, repo: Path, state: Path
) -> None:
    spec(vault, "201", "Size: small")
    spec(vault, "401", "Size: small")
    hub = new_hub(vault, state)
    hub.disk = disks = Disks(8.5)
    disks.other = 50
    asyncio.run(hub.bulk("demo", 1))
    asyncio.run(hub.bulk("other", 1))
    check(hub)
    assert doing(hub) == ["401"] and len(hub.notifier.sent) == 1
    hub.limits = Settings(free_disk_gb=60)
    asyncio.run(hub.start("demo", "201"))
    assert doing(hub) == ["201", "401"]


def test_a_full_disk_gives_no_turn(vault: Path, repo: Path, state: Path) -> None:
    """401 waits an hour for space on its own disk: that is not RAM, `demo` goes on."""
    spec(vault, "201", "Size: small")
    hub = new_hub(vault, state)
    hub.disk = disks = Disks(50)
    disks.other = 1
    asyncio.run(hub.bulk("other", 1))
    later(hub, 60)
    asyncio.run(hub.bulk("demo", 1))
    assert doing(hub) == ["201"]
