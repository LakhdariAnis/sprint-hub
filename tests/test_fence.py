import re
import subprocess
from collections.abc import Callable

import pytest

from hubd import fence

SESSION = "550e8400-e29b-41d4-a716-446655440000"
PROBLEM = fence.problem  # the real one: conftest turns it off for every test

Answer = Callable[[list[str]], subprocess.CompletedProcess]


def answers(monkeypatch: pytest.MonkeyPatch, answer: Answer) -> list[list[str]]:
    """`systemd-run` on PATH and a faked `subprocess.run`; returns the calls."""
    calls: list[list[str]] = []

    def run(argv: list[str], **_: object) -> subprocess.CompletedProcess:
        calls.append(argv)
        return answer(argv)

    monkeypatch.setattr(fence, "problem", PROBLEM)
    monkeypatch.setattr(fence.shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(fence.session, "env", dict)
    monkeypatch.setattr(fence.subprocess, "run", run)
    return calls


def said(code: int = 0, out: str = "", err: str = "") -> Answer:
    return lambda argv: subprocess.CompletedProcess(argv, code, out, err)


def test_unit_name_holds_only_what_systemd_allows() -> None:
    name = fence.unit("my café/hub", "01a", SESSION)
    assert re.fullmatch(r"hubrun-my_caf__hub-01a-550e8400-[0-9a-f]{8}\.scope", name)
    assert fence.unit("p", "1", SESSION) != fence.unit("p", "1", SESSION)  # a reopened chat
    assert len(fence.unit("p" * 300, "1" * 300, SESSION)) < 256


def test_the_session_of_a_scope() -> None:
    assert fence.session_of(fence.unit("my café/hub", "01a", SESSION)) == "550e8400"
    odd = "a1b2…c3d"  # the short form of the demo's old runs
    assert fence.session_of(fence.unit("p", "1", odd)) == fence.short(odd) == "a1b2_c3d"
    assert fence.session_of("hubchat-550e8400-0123abcd.scope") == "550e8400"
    assert fence.session_of("app-Hyprland-foot-550e8400-0123abcd.scope") is None
    assert fence.session_of("hubprobe-0123abcd.scope") is None


def test_a_chat_has_a_scope_and_no_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fence, "CHATS", "app.slice")  # nothing runs: `run` is faked
    calls = answers(monkeypatch, said(out="6442450944\n"))
    argv = fence.chat_prefix(SESSION)
    assert argv[:5] == ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
    assert argv[5] == "--slice=app.slice"
    assert fence.session_of(argv[6].removeprefix("--unit=")) == "550e8400"
    assert argv[7:] == ["--expand-environment=no", "--property=OOMPolicy=continue"]
    assert not any("set-property" in call for call in calls)  # the runs' slice stays as it is


def test_a_chat_starts_without_a_scope_where_there_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers(monkeypatch, said(code=1, err="Failed to connect to bus\n"))
    assert fence.chat_prefix(SESSION) == []


def test_slice_name_has_no_dash() -> None:
    assert "-" not in fence.SLICE


def test_prefix_limits_the_run_and_all_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fence, "SLICE", "hubruns.slice")  # nothing runs: `run` is faked
    calls = answers(monkeypatch, said(out="6442450944\n"))
    argv = fence.prefix("demo", "106", SESSION, (2.25, 12))
    assert argv[:6] == [
        *("systemd-run", "--user", "--scope", "--quiet", "--collect"),
        "--slice=hubruns.slice",
    ]
    assert argv[6].startswith("--unit=hubrun-demo-106-550e8400-")
    assert argv[7:] == [
        "--expand-environment=no",
        "--property=MemoryMax=2304M",
        "--property=MemorySwapMax=1G",
        "--property=CPUWeight=50",
        "--property=OOMPolicy=continue",
        "--property=TimeoutStopSec=10",
    ]
    assert calls[-1] == [
        *("systemctl", "--user", "set-property", "--runtime", "hubruns.slice"),
        *("MemoryMax=12288M", "MemorySwapMax=2G"),  # the CPU share follows the profile: `weigh`
    ]


def test_a_profile_changes_the_cpu_share_and_no_ram_limit(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(fence, "SLICE", "hubruns.slice")  # nothing runs: `run` is faked
    calls = answers(monkeypatch, said())
    assert fence.weigh("laptop") and fence.weigh("away")
    command = ["systemctl", "--user", "set-property", "--runtime", "hubruns.slice"]
    assert calls == [[*command, "CPUWeight=20"], [*command, "CPUWeight=50"]]
    answers(monkeypatch, said(1, err="no bus\n"))
    assert not fence.weigh("laptop")
    assert "the runs keep their CPU share: no bus" in caplog.text


def test_no_systemd_run_means_no_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = answers(monkeypatch, said())
    monkeypatch.setattr(fence.shutil, "which", lambda exe: None)
    assert fence.problem() == "systemd-run not on PATH"
    assert fence.prefix("demo", "106", SESSION) == []
    assert calls == []


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (said(1, err="Failed to connect to bus: No medium found\n"), "Failed to connect to bus"),
        (said(0, "max\n"), "does not keep a RAM limit"),  # no memory controller
        (said(1), "does not keep a RAM limit"),
    ],
)
def test_a_refusal_means_no_prefix(
    monkeypatch: pytest.MonkeyPatch, answer: Answer, why: str
) -> None:
    answers(monkeypatch, answer)
    assert why in (fence.problem() or "")
    assert fence.prefix("demo", "106", SESSION) == []


def test_systemd_that_hangs_means_no_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    def hang(argv: list[str]) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired(argv, fence.WAIT)

    answers(monkeypatch, hang)
    assert fence.prefix("demo", "106", SESSION) == []


def test_a_slice_without_limit_still_limits_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(argv: list[str]) -> subprocess.CompletedProcess:
        code = int(argv[0] == "systemctl")
        return subprocess.CompletedProcess(argv, code, "6442450944\n", "refused" * code)

    answers(monkeypatch, answer)
    assert fence.prefix("demo", "106", SESSION)[0] == "systemd-run"
