from pathlib import Path

import pytest

from hubd import fence, room
from hubd.room import SIZES, Ram

SMALL, MEDIUM, BIG = SIZES.values()
BUDGET, KEEP = 9, 2
SESSION = "550e8400-e29b-41d4-a716-446655440000"


@pytest.mark.parametrize(
    ("spec", "size"),
    [
        ("# x\nSize: small\n", SMALL),
        ("Size: medium", MEDIUM),
        ("# x\n\nSize:  Big — the emulator\n\n## Tasks\n", BIG),
        ("# x\n", MEDIUM),
        ("Size: huge\n", MEDIUM),
        ("Size:\n\nsmall steps\n", MEDIUM),
        ("The line `Size: big` in a text\n", MEDIUM),
        (None, MEDIUM),
    ],
)
def test_size_line(spec: str | None, size: float) -> None:
    assert room.size(spec) == size


@pytest.mark.parametrize(
    ("spec", "words"),
    [
        (None, set()),
        ("# Step\n- `Uses: emulator` in the text\n", set()),
        ("Uses: emulator\n", {"emulator"}),
        ("Size: big\nuses:  GPU, robot-sim\n", {"gpu", "robot-sim"}),
        ("Uses: gpu emulator", {"gpu", "emulator"}),
        ("Uses: emulator (headless)\n", {"emulator"}),
        ("Uses: gpu - for the model\n", {"gpu"}),
        ("Uses:\nemulator\n", set()),
        ("Uses: none\n", set()),
    ],
)
def test_uses_line(spec: str | None, words: set[str]) -> None:
    assert room.uses(spec) == words


def test_the_emulator_makes_a_step_big_unless_it_says_its_size() -> None:
    assert room.size("Uses: emulator\n") == BIG
    assert room.size("Uses: gpu\n") == MEDIUM
    assert room.size("Uses: emulator\nSize: small\n") == SMALL


def test_a_run_may_take_its_size_plus_half() -> None:
    assert [room.limit(s) for s in SIZES.values()] == [2.25, 4.5, 9]


def fits(sizes: list[float], free: float = 100) -> bool:
    """Started one after the other, each run still at 0 GB."""
    return all(
        room.wait_for(size, [(s, None) for s in sizes[:i]], free, BUDGET, KEEP) is None
        for i, size in enumerate(sizes)
    )


def test_what_fits_in_the_budget() -> None:
    assert fits([BIG, MEDIUM])
    assert fits([BIG, SMALL, SMALL])
    assert fits([MEDIUM] * 3)
    assert not fits([BIG, BIG])
    assert not fits([MEDIUM] * 3 + [SMALL])


def test_a_step_over_the_budget_never_fits() -> None:
    assert room.too_big(BIG, 9) is None
    assert room.too_big(BIG, 6) is None
    assert room.too_big(BIG, 4.5) == "needs 6 GB, all runs together may take 4.5 GB (Settings)"


def test_the_budget_is_full() -> None:
    why = room.wait_for(BIG, [(MEDIUM, 1), (MEDIUM, 1)], 100, BUDGET, KEEP)
    assert why == "waiting for RAM: needs 6 GB, the runs may take 3 GB more"


def test_the_budget_is_free_but_ram_is_not() -> None:
    assert room.wait_for(MEDIUM, [], 5, BUDGET, KEEP) is None
    why = room.wait_for(MEDIUM, [], 4.99, BUDGET, KEEP)
    assert why == "waiting for RAM: needs 3 GB, 2.9 GB free for it"  # not "needs 3 GB, 3 GB free"
    assert "0 GB free" in room.wait_for(SMALL, [], 1, BUDGET, KEEP)


def test_what_a_run_may_still_take_is_not_free() -> None:
    assert room.wait_for(MEDIUM, [(MEDIUM, 0.5)], 7, BUDGET, KEEP)  # it still takes 2.5 GB
    assert room.wait_for(MEDIUM, [(MEDIUM, 0.5)], 7.5, BUDGET, KEEP) is None
    assert room.wait_for(MEDIUM, [(MEDIUM, None)], 7.5, BUDGET, KEEP)  # not known: all of it


def test_what_a_step_left_open_counts() -> None:
    assert room.wait_for(BIG, [(SMALL, 1)], 100, BUDGET, KEEP, 1.5) is None
    assert "5.5 GB more" in room.wait_for(BIG, [(SMALL, 1)], 100, BUDGET, KEEP, 2)


def test_a_run_over_its_size_counts_with_what_it_uses() -> None:
    assert room.wait_for(MEDIUM, [(BIG, 6)], 5, BUDGET, KEEP) is None
    assert "2.5 GB more" in room.wait_for(MEDIUM, [(BIG, 6.5)], 5, BUDGET, KEEP)
    assert room.wait_for(SMALL, [(BIG, 6.5)], 3.5, BUDGET, KEEP) is None  # and takes no more


def test_no_number_for_free_ram_checks_nothing() -> None:
    assert room.wait_for(BIG, [(BIG, None)] * 3, None, BUDGET, KEEP) is None


def test_the_highest_budget_checks_nothing() -> None:
    assert room.wait_for(BIG, [(BIG, 6)] * 3, 0, room.NO_LIMIT, KEEP) is None
    assert room.wait_for(BIG, [], 0, room.NO_LIMIT - 1, KEEP)


@pytest.fixture
def kernel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The kernel's files, with 5 GB available and an empty slice."""
    monkeypatch.setattr(room, "MEMINFO", tmp_path / "meminfo")
    monkeypatch.setattr(room, "CGROUPS", tmp_path)
    (tmp_path / "meminfo").write_text("MemTotal: 16777216 kB\nMemAvailable:  5242880 kB\nHuge: 0\n")
    (tmp_path / fence.SLICE).mkdir()
    return tmp_path


def scope(kernel: Path, session: str, gb: float, cache: int = 0) -> Path:
    folder = kernel / fence.SLICE / fence.unit("my demo", "106", session)
    folder.mkdir()
    (folder / "memory.current").write_text(f"{int(gb * room.GB) + 2 * cache}\n")
    (folder / "memory.stat").write_text(f"anon 1\ninactive_file {cache}\nactive_file {cache}\n")
    return folder


def test_read(kernel: Path) -> None:
    other = "1234…abc"
    scope(kernel, SESSION, 1.5, cache=room.GB)  # the cache is not counted
    scope(kernel, "99999999-0000", 4)
    assert room.read([SESSION, other]) == Ram(5, {SESSION: 1.5}, rest=4)
    scope(kernel, SESSION, 0.5)  # reopened, the old scope is not gone yet
    scope(kernel, other, 0.25)
    assert room.read([SESSION, other]) == Ram(5, {SESSION: 2, other: 0.25}, rest=4)


def peaks(folder: Path, peak: float, oom: int = 0, killed: int = 0, max_gb: float = 4.5) -> None:
    (folder / "memory.peak").write_text(f"{int(peak * room.GB)}\n")
    (folder / "memory.events").write_text(f"low 0\nhigh 0\nmax 9\noom {oom}\noom_kill {killed}\n")
    (folder / "memory.max").write_text(f"{int(max_gb * room.GB)}\n")


def test_read_the_peak_and_what_was_stopped(kernel: Path) -> None:
    first = scope(kernel, SESSION, 1)
    peaks(first, 1.234)
    assert (room.read([SESSION]).peak, room.read([SESSION]).stopped) == ({SESSION: 1.23}, {})
    peaks(scope(kernel, SESSION, 1), 0.5)  # reopened: the higher of the two
    assert room.read([SESSION]).peak == {SESSION: 1.23}
    peaks(first, 4.5, oom=1, killed=1)
    assert room.read([SESSION]).stopped == {SESSION: 4.5}
    peaks(first, 4, killed=1)  # not its own limit: all runs together
    assert room.read([SESSION]).stopped == {SESSION: 0.0}
    (first / "memory.peak").unlink()  # it ended while it was read
    assert room.read([SESSION]).peak == {SESSION: 0.5}


def test_read_what_is_not_there(kernel: Path) -> None:
    (scope(kernel, SESSION, 1) / "memory.current").unlink()  # ended while it was read
    (kernel / "meminfo").write_text("MemTotal: 1 kB\n")
    assert room.read([SESSION]) == Ram(None, {})
    (kernel / "meminfo").unlink()
    (kernel / fence.SLICE / "x").parent.rename(kernel / "gone")
    assert room.read([SESSION]) == Ram(None, {})


def test_read_this_pc() -> None:
    assert 0 < room.read([]).free < 10_000


def test_free_disk(tmp_path: Path) -> None:
    dev, free = room.disk(tmp_path)
    assert dev == tmp_path.stat().st_dev and free > 0
    assert room.disk(tmp_path / "gone") is None
    assert room.no_disk(10, 10) is None
    why = "waiting for disk space: 9.9 GB free, 10 GB needed (Settings)"
    assert room.no_disk(9.99, 10) == why


@pytest.mark.parametrize(
    ("spec", "peaks", "gb"),
    [
        ("", [], MEDIUM),
        ("", [1.6, 1.6], MEDIUM),  # too few to learn from
        ("Size: big", [1.6, 1.6], BIG),
        ("Size: medium", [1.6, 2, 1.7], 2),  # the highest, not the line
        ("Size: medium", [4.5, 1, 4.17], 4.5),
        ("", [0.3, 0.4, 0.5], SMALL),  # never under small
        ("", [7.0, 1, 1], BIG),  # nor over big
        ("", [5.0, 2, 2, 2, 2, 2], 2),  # only the last 5
        ("Size: huge", [1.2], MEDIUM),  # a word hubd does not know is no line
        ("Uses: emulator", [1.2] * 5, BIG),
        ("Uses: emulator\nSize: small", [5.0] * 5, SMALL),
    ],
)
def test_the_guess(spec: str, peaks: list[float], gb: float) -> None:
    assert room.size(spec, peaks) == gb


def test_steps_of_a_kind_say_the_same() -> None:
    assert room.kind("Size: medium\nUses: gpu\n") == room.kind("uses: GPU\n\nSize: Medium\n")
    assert room.kind("Size: medium\n") != room.kind("Size: medium\nUses: gpu\n")
    assert room.kind(None) == room.kind("# x\n")


def test_a_run_that_settled_counts_with_what_it_uses_and_a_bit() -> None:
    assert room.counts(BIG, 0.5, False) == BIG
    assert room.counts(BIG, 0.5, True) == 1.5
    assert room.counts(BIG, 5.5, True) == BIG  # no more than its size; `wait_for` sees 6.5
    assert room.counts(BIG, None, True) == BIG  # not known: all of it


def test_the_lines_of_the_step_page() -> None:
    notes = room.notes
    assert notes("106", "Size: big", [(1.2, None)], False) == ["said big, took 1.2 GB"]
    assert notes("106", "Size: big", [(1.2, None)], True) == []  # it may still grow
    assert notes("106", "Size: big", [(1.2, None), (5.0, None)], False) == []  # the highest run
    assert notes("106", "Size: small", [(0.1, None)], False) == []  # nothing is smaller
    assert notes("106", "Size: small", [(2.0, None)], True) == ["said small, took 2.0 GB"]
    assert notes("106", "", [(5.0, None)], False) == []  # no line, nothing said
    assert notes("106", "Size: big", [(None, None)], False) == []  # no fence
    assert notes("1402", "", [(4.5, 4.5), (None, 4.5), (2, 0.0)], True) == [
        "1402 went over 4.5 GB, a program in it was stopped",
        "all runs together took too much RAM, a program in 1402 was stopped",
    ]
