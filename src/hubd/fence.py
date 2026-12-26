"""A step run in a systemd scope of its own, with a RAM limit the kernel keeps (1401). A chat of the
app has a scope too, without a limit: only to see what it takes (1602)."""

import logging
import re
import secrets
import shutil
import subprocess

from hubd import session

log = logging.getLogger(__name__)

# All runs together. No dash in the name: `hub-runs.slice` would be a child of `hub.slice`.
SLICE = "hubruns.slice"
CHATS = "app.slice"  # the app's chats: beside the browser and hubd, where they were before 1602
# Swap is zram here: it lives in RAM and `MemoryMax` does not count it, so it has its own limit.
ALL = {"MemorySwapMax": "2G"}
# `CPUWeight` of the slice by profile (`weigh`). It works between neighbours: the browser has 100
# and goes first, more so while Anis is at the PC (1405).
WEIGHTS = {"away": 50, "laptop": 20}
# `OOMPolicy=continue`: the kernel stops the biggest program of the run, not the whole run.
# `TimeoutStopSec`: seconds its programs get to end by themselves (`stop`).
RUN = {
    "MemorySwapMax": "1G",
    "CPUWeight": "50",
    "OOMPolicy": "continue",
    "TimeoutStopSec": "10",
}
# `MemoryMax`, in GB: a medium run, all runs together. hubd gives each run its own (1402).
RAM = (4.5, 9.0)
WAIT = 5  # seconds systemd gets to answer
# Without the memory controller systemd takes the limit and nothing keeps it: read it back.
READ_BACK = 'cat "/sys/fs/cgroup$(cut -d: -f3- /proc/self/cgroup)/memory.max"'


def unit(project: str, step: str, session_id: str) -> str:
    """`hubrun-<project>-<step>-<session>-<random>.scope`: a reopened chat gets a new scope."""
    name = f"{_safe(project[:80])}-{_safe(step[:40])}-{short(session_id)}"
    return f"hubrun-{name}-{secrets.token_hex(4)}.scope"


def scopes(session_id: str) -> str:
    """The glob that finds the scopes of a session's runs in the folder of `SLICE`."""
    return f"hubrun-*-{short(session_id)}-*.scope"


def short(session_id: str) -> str:
    """How a session stands in the name of its scope."""
    return _safe(session_id[:8])


def session_of(scope: str) -> str | None:
    """Which session (as `short` has it) a scope of hubd is of; None: another scope."""
    m = re.fullmatch(r"hub(?:run|chat)-(?:.*-)?(.{8})-[0-9a-f]{8}\.scope", scope)
    return m and m[1]


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", text)


def _max(gb: float) -> str:
    return f"MemoryMax={round(gb * 1024)}M"


def _scope(slice_: str, name: str, *properties: str) -> list[str]:
    return [
        *("systemd-run", "--user", "--scope", "--quiet", "--collect"),
        *(f"--slice={slice_}", f"--unit={name}"),
        "--expand-environment=no",  # a `$` in a prompt stays a `$`
        *(f"--property={p}" for p in properties),
    ]


def _limited(name: str, gb: float) -> list[str]:
    return _scope(SLICE, name, _max(gb), *(f"{k}={v}" for k, v in RUN.items()))


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        env=session.env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=WAIT,
    )


def stop(scopes: list[str]) -> bool:
    """End all programs in these scopes; the kernel kills what does not listen. Does not wait."""
    try:
        return _run(["systemctl", "--user", "stop", "--no-block", *scopes]).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def weigh(profile: str) -> bool:
    """Give all runs together, also those that go on, the CPU share of the profile. Only that: a
    lower `MemoryMax` would have the kernel stop programs at once."""
    error = _set_slice([f"CPUWeight={WEIGHTS[profile]}"])
    if error is not None:
        log.warning("the runs keep their CPU share: %s", error)
    return error is None


def _set_slice(properties: list[str]) -> str | None:
    """Set them on `SLICE`, until the PC restarts; returns why not. It may have no run yet."""
    try:
        done = _run(["systemctl", "--user", "set-property", "--runtime", SLICE, *properties])
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    return done.stderr.strip() if done.returncode else None


def problem() -> str | None:
    """Why a run gets no limit on this machine; None = it gets one. Tried with a tiny scope."""
    if shutil.which("systemd-run") is None:
        return "systemd-run not on PATH"
    try:
        probe = _limited(f"hubprobe-{secrets.token_hex(4)}.scope", RAM[0])
        done = _run([*probe, "sh", "-c", READ_BACK])
    except (OSError, subprocess.SubprocessError) as exc:
        return f"systemd-run failed: {exc}"
    if done.returncode == 0 and done.stdout.strip().isdigit():
        return None
    said = done.stderr.strip().splitlines()
    return f"systemd-run said {said[-1]}" if said else "the kernel does not keep a RAM limit here"


def prefix(project: str, step: str, session_id: str, ram: tuple[float, float] = RAM) -> list[str]:
    """The argv in front of `claude`; empty when there is no limit to give: a run never waits
    for one. `systemd-run --scope` becomes `claude`: same pid, folder and environment.
    `ram`: this run's limits, as in `RAM`."""
    if why := problem():
        log.warning("%s %s runs without a RAM limit: %s", project, step, why)
        return []
    limits = [_max(ram[1]), *(f"{k}={v}" for k, v in ALL.items())]
    if (error := _set_slice(limits)) is not None:  # the run's own limit still holds
        log.warning("no RAM limit for all runs together: %s", error)
    return _limited(unit(project, step, session_id), ram[0])


def chat_prefix(chat_id: str) -> list[str]:
    """The argv in front of the `claude` of a chat, as `prefix`; empty: nobody can measure it."""
    if why := problem():
        log.warning("chat %s is not measured: %s", chat_id, why)
        return []
    name = f"hubchat-{short(chat_id)}-{secrets.token_hex(4)}.scope"
    # Without `OOMPolicy` systemd ends the whole chat when the kernel stops one program of it.
    return _scope(CHATS, name, "OOMPolicy=continue")
