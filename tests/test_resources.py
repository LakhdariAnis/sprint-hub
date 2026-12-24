"""What each run and chat takes of the PC (1602), read from made-up files of the kernel. For real:
`test_resources_real.py`."""

from pathlib import Path

import pytest

from hubd import fence, resources, room
from hubd.resources import Process, Sample, Taken, compare, read

RUN = "550e8400-e29b-41d4-a716-446655440000"
CHAT = "8f6a0c2e-3b1d-4c5e-9f7a-1b2c3d4e5f60"
MB = 1024 * 1024
HZ = resources.TICK


@pytest.fixture
def kernel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A PC with 16 GB of which 5 are free, 8 cores, a CPU of 64 degrees, a fan and a battery."""
    monkeypatch.setattr(room, "MEMINFO", tmp_path / "proc" / "meminfo")
    monkeypatch.setattr(room, "CGROUPS", tmp_path / "cgroup")
    monkeypatch.setattr(resources, "PROC", tmp_path / "proc")
    monkeypatch.setattr(resources, "SYS", tmp_path / "sys")
    (tmp_path / "cgroup" / fence.SLICE).mkdir(parents=True)
    write(tmp_path / "proc" / "meminfo", "MemTotal: 16777216 kB\nMemAvailable: 5242880 kB\n")
    worked(tmp_path, 0, 0)
    write(tmp_path / "sys/hwmon/hwmon0/name", "nvme\n")
    write(tmp_path / "sys/hwmon/hwmon0/temp1_input", "90000\n")
    write(tmp_path / "sys/hwmon/hwmon1/name", "coretemp\n")
    write(tmp_path / "sys/hwmon/hwmon1/temp1_input", "64000\n")
    write(tmp_path / "sys/hwmon/hwmon2/name", "asus\n")
    write(tmp_path / "sys/hwmon/hwmon2/fan1_input", "3800\n")
    write(tmp_path / "sys/power_supply/AC0/type", "Mains\n")
    write(tmp_path / "sys/power_supply/AC0/online", "1\n")
    write(tmp_path / "sys/power_supply/BAT0/type", "Battery\n")
    write(tmp_path / "sys/power_supply/BAT0/capacity", "81\n")
    write(tmp_path / "sys/power_supply/mouse/type", "Battery\n")
    write(tmp_path / "sys/power_supply/mouse/scope", "Device\n")
    write(tmp_path / "sys/power_supply/mouse/capacity", "7\n")
    return tmp_path


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def worked(kernel: Path, busy: float, idle: float) -> None:
    """Seconds of all cores together."""
    write(
        kernel / "proc" / "stat",
        f"cpu  {int(busy * HZ)} 0 0 {int(idle * HZ)} 0 0 0 0 0 0\ncpu0 1 1 1 1 1 1 1 1 1 1\n",
    )


def scope(kernel: Path, name: str, gb: float, cpu: float, pids: list[int]) -> Path:
    folder = kernel / "cgroup" / fence.SLICE / name
    write(folder / "memory.current", f"{int(gb * room.GB) + 100}\n")
    write(folder / "memory.stat", "anon 1\ninactive_file 60\nactive_file 40\n")
    write(folder / "cpu.stat", f"usage_usec {int(cpu * 1e6)}\nuser_usec 1\n")
    write(folder / "cgroup.procs", "".join(f"{pid}\n" for pid in pids))
    return folder


def process(kernel: Path, pid: int, exe: str, mb: float, cpu: float, title: str = "x") -> None:
    folder = kernel / "proc" / str(pid)
    ticks = int(cpu * HZ)
    write(folder / "stat", f"{pid} ({title}) S 1 1 1 0 -1 0 0 0 0 0 {ticks} 0 0 0 20 0 1 0 9\n")
    pages = int(mb * MB / resources.PAGE)
    write(folder / "statm", f"{pages * 9} {pages + 50} 50 1 0 1 0\n")
    if exe and not (folder / "exe").is_symlink():
        (folder / "exe").symlink_to(exe)


def test_the_pc_itself(kernel: Path) -> None:
    worked(kernel, 3, 5)
    sample = read(kernel)
    assert (sample.busy, sample.total) == (3, 8)
    disk = sample.pc.pop("disk")
    assert disk == pytest.approx(room.disk(kernel)[1], abs=1)
    assert sample.pc == {
        "cores": resources.os.cpu_count(),
        "ram": 11,
        "ram_total": 16,
        "heat": 64,  # of the CPU, not of the hotter disk
        "fan": 3800,
        "battery": 81,  # of the PC, not of the mouse
        "plugged": True,
    }


def test_what_this_pc_does_not_have_is_null(kernel: Path) -> None:
    for name in ("hwmon", "power_supply"):
        (kernel / "sys" / name).rename(kernel / name)
    (kernel / "proc" / "meminfo").unlink()
    (kernel / "proc" / "stat").unlink()
    sample = read(kernel / "gone")
    names = ("ram", "ram_total", "heat", "fan", "disk", "battery", "plugged")
    assert {k: sample.pc[k] for k in names} == dict.fromkeys(names)
    assert compare(sample, sample, {}) == (None, {})  # no CPU: null too


def test_a_fan_that_stands_still_is_zero(kernel: Path) -> None:
    write(kernel / "sys/hwmon/hwmon2/fan1_input", "0\n")
    assert read(kernel).pc["fan"] == 0


def test_a_run_and_a_chat(kernel: Path) -> None:
    run, chat = fence.unit("demo", "106", RUN), "hubchat-8f6a0c2e-0123abcd.scope"
    scope(kernel, run, 2, 100, [11, 12, 13])
    process(kernel, 11, "/opt/claude/versions/2.1.354", 400, 50, "claude")
    process(kernel, 12, "/usr/bin/python3.14 (deleted)", 1000, 40, "python3")
    # 13 ended while it was read: it has no files any more
    scope(kernel, chat, 0.5, 7, [21])
    process(kernel, 21, "/usr/bin/node", 100, 3, "npm --token=s3cr) t")
    scope(kernel, "app-firefox-550e8400-0123abcd.scope", 9, 9, [])  # not hubd's
    old = read(kernel)
    assert set(old.scopes) == {run, chat}

    worked(kernel, 8, 8)  # the PC worked half of the 16 seconds its cores had
    scope(kernel, run, 2.5, 104, [11, 12, 13, 14])
    process(kernel, 12, "", 1000, 43)
    process(kernel, 14, "/usr/bin/pytest", 5, 0.8)  # started since
    who = {"550e8400": ("demo", "step", "106"), "8f6a0c2e": (None, "chat", CHAT)}
    cpu, took = compare(old, read(kernel), who)
    assert cpu == 50
    assert took[None, "chat", CHAT] == {
        "ram": 0.5,
        "cpu": 0,
        "programs": [{"name": "node", "ram": 0.1, "cpu": 0}],
    }
    assert took["demo", "step", "106"] == {
        "ram": 2.5,  # as `room` counts it: without the file cache
        "cpu": 25,  # 4 of the 16 seconds
        "programs": [
            {"name": "python", "ram": 0.98, "cpu": 18.8},
            {"name": "pytest", "ram": 0, "cpu": 5},
            {"name": "claude", "ram": 0.39, "cpu": 0},
        ],
    }
    assert room.read([RUN]).used[RUN] == 2.5


@pytest.mark.parametrize(
    ("exe", "title", "name"),
    [
        ("/usr/bin/node", "npm exec secret", "node"),
        ("/usr/bin/python3.14", "x", "python"),
        ("/usr/lib/jvm/bin/java", "GradleDaemon", "java"),
        ("/x/versions/2.1.354", "claude", "claude"),
        ("", "npm exec --token", "npm"),  # another user's: its file is not readable
        ("", "node-MainThread", "node"),
        ("", "", "?"),
    ],
)
def test_a_name_is_never_a_command_line(kernel: Path, exe: str, title: str, name: str) -> None:
    process(kernel, 11, exe, 1, 1, title)
    assert resources._process(kernel / "proc" / "11").name == name


def test_only_the_5_biggest_programs() -> None:
    def sample(total: float, times: list[float]) -> Sample:
        took = {i: Process(f"p{i}", i / 10, t) for i, t in enumerate(times)}
        return Sample(0, total, {"ram_total": 16}, {"a": Taken("s", 1, 0, took)})

    old, new = sample(0, [0] * 8), sample(16, [8, 0, 0, 0, 0, 0, 0, 0])
    _, took = compare(old, new, {"s": ("demo", "step", "1")})
    names = [p["name"] for p in took["demo", "step", "1"]["programs"]]
    assert names == ["p0", "p7", "p6", "p5", "p4"]  # little RAM but a busy core counts too


def test_a_scope_that_ended_while_it_was_read(kernel: Path) -> None:
    (scope(kernel, fence.unit("demo", "106", RUN), 1, 1, []) / "cpu.stat").unlink()
    assert read(kernel).scopes == {}


def test_no_memory_controller_is_not_zero(kernel: Path) -> None:
    name = fence.unit("demo", "106", RUN)
    (scope(kernel, name, 1, 1, []) / "memory.current").unlink()
    who = {"550e8400": ("demo", "step", "106")}
    sample = read(kernel)
    assert compare(sample, sample, who)[1]["demo", "step", "106"]["ram"] is None
