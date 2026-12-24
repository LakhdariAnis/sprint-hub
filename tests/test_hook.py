import io
import json
import urllib.request
from pathlib import Path

import pytest

from hubd import hook

SAMPLE = (Path(__file__).parent / "fixtures" / "hook" / "session-end.json").read_text()


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch) -> list[urllib.request.Request]:
    sent: list[urllib.request.Request] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        sent.append(request)
        return io.BytesIO()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return sent


def test_fixture_is_a_session_end_event() -> None:
    event = json.loads(SAMPLE)
    assert event["hook_event_name"] == "SessionEnd"
    assert event["session_id"]


def test_posts_session_and_step(posts: list[urllib.request.Request]) -> None:
    env = {"HUB_RUN": "106", "HUB_URL": "http://127.0.0.1:9"}
    assert hook.main(io.StringIO(SAMPLE), env) == 0
    [request] = posts
    assert request.full_url == "http://127.0.0.1:9/runs/ended"
    assert request.get_method() == "POST"
    assert json.loads(request.data) == {
        "session_id": "d1e48e65-7771-418b-9a6d-2188084da351",
        "step": "106",
    }


def test_no_hub_run_no_post(posts: list[urllib.request.Request]) -> None:
    assert hook.main(io.StringIO(SAMPLE), {}) == 0
    assert posts == []


def test_hubd_down_exits_quietly() -> None:
    env = {"HUB_RUN": "106", "HUB_URL": "http://127.0.0.1:1"}  # nothing listens on port 1
    assert hook.main(io.StringIO(SAMPLE), env) == 0


def test_bad_input_exits_quietly(posts: list[urllib.request.Request]) -> None:
    assert hook.main(io.StringIO("not json"), {"HUB_RUN": "106"}) == 0
    assert hook.main(io.StringIO("{}"), {"HUB_RUN": "106"}) == 0
    assert posts == []


def event(**fields: object) -> io.StringIO:
    return io.StringIO(json.dumps({**json.loads(SAMPLE), **fields}))


ENV = {"HUB_RUN": "106", "HUB_URL": "http://127.0.0.1:9"}
SESSION = "d1e48e65-7771-418b-9a6d-2188084da351"


def test_stop_posts_a_turn(posts: list[urllib.request.Request]) -> None:
    assert hook.main(event(hook_event_name="Stop", stop_hook_active=False), ENV) == 0
    [request] = posts
    assert request.full_url == "http://127.0.0.1:9/runs/waiting"
    assert json.loads(request.data) == {
        "session_id": SESSION,
        "step": "106",
        "kind": "turn",
        "background": False,
        "transcript": json.loads(SAMPLE)["transcript_path"],
    }


# As `claude` 2.1.354 sent them; both lists are empty when nothing is under way.
TASK = {"id": "bj8gzxii6", "type": "shell", "status": "running", "command": "sleep 20"}
CRON = {"id": "cron-001", "schedule": "0 9 * * 1-5", "recurring": False, "prompt": "go on"}


@pytest.mark.parametrize(
    ("tasks", "crons", "background"),
    [([], [], False), ([TASK], [], True), ([], [CRON], True), (None, None, False)],
)
def test_stop_says_if_work_goes_on(
    posts: list[urllib.request.Request], tasks: object, crons: object, background: bool
) -> None:
    fields = {"background_tasks": tasks, "session_crons": crons}
    assert hook.main(event(hook_event_name="Stop", **fields), ENV) == 0
    assert json.loads(posts[0].data)["background"] is background


def test_a_turn_end_after_a_message_counts_too(posts: list[urllib.request.Request]) -> None:
    """Claude went on because of a hook: a bulk run would never end without this one."""
    assert hook.main(event(hook_event_name="Stop", stop_hook_active=True), ENV) == 0
    assert json.loads(posts[0].data)["kind"] == "turn"


@pytest.mark.parametrize(
    ("kind", "sent"), [("permission_prompt", "permission"), ("idle_prompt", "idle")]
)
def test_notification_posts_its_kind(
    posts: list[urllib.request.Request], kind: str, sent: str
) -> None:
    assert hook.main(event(hook_event_name="Notification", notification_type=kind), ENV) == 0
    [request] = posts
    assert request.full_url == "http://127.0.0.1:9/runs/waiting"
    assert json.loads(request.data)["kind"] == sent


def test_other_notification_sends_nothing(posts: list[urllib.request.Request]) -> None:
    assert (
        hook.main(event(hook_event_name="Notification", notification_type="auth_success"), ENV) == 0
    )
    assert hook.main(event(hook_event_name="Notification"), ENV) == 0
    assert posts == []


@pytest.mark.parametrize("name", ["Stop", "Notification"])
def test_new_events_outside_a_hub_run(posts: list[urllib.request.Request], name: str) -> None:
    fields = {"hook_event_name": name, "notification_type": "permission_prompt"}
    assert hook.main(event(**fields), {}) == 0
    assert posts == []


def test_new_events_with_hubd_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hook, "RESTART", 0)
    env = {"HUB_RUN": "106", "HUB_URL": "http://127.0.0.1:1"}
    assert hook.main(event(hook_event_name="Stop"), env) == 0
    assert (
        hook.main(event(hook_event_name="Notification", notification_type="idle_prompt"), env) == 0
    )


def test_odd_json_exits_quietly(posts: list[urllib.request.Request]) -> None:
    assert hook.main(io.StringIO("[]"), ENV) == 0
    assert hook.main(io.StringIO('"x"'), ENV) == 0
    assert posts == []


class Hubd:
    """Answers per path, in order; the last one again after that."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, **answers: list) -> None:
        self.answers, self.asked = answers, []
        monkeypatch.setattr(urllib.request, "urlopen", self.open)
        monkeypatch.setattr(hook.time, "sleep", lambda _: None)

    def open(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        name = request.full_url.rpartition("/")[2]
        self.asked.append((name, json.loads(request.data)))
        waiting = self.answers[name]
        answer = waiting.pop(0) if len(waiting) > 1 else waiting[0]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())


NONE = {"ids": [], "text": "", "listen": True}
ONE = {"ids": ["m1"], "text": "Hi", "listen": True}


@pytest.mark.parametrize(
    ("name", "path", "out"),
    [
        ("Stop", "waiting", {"decision": "block", "reason": "Hi"}),
        (
            "PostToolBatch",
            "messages",
            {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolBatch",
                    "additionalContext": "Hi",
                }
            },
        ),
    ],
)
def test_a_message_goes_to_claude_once_hubd_agrees(
    monkeypatch: pytest.MonkeyPatch, capsys, name: str, path: str, out: dict
) -> None:
    hubd = Hubd(monkeypatch, **{path: [ONE], "took": [{"took": True}, {"took": False}]})
    assert hook.main(event(hook_event_name=name), ENV) == 0
    assert json.loads(capsys.readouterr().out) == out
    assert hubd.asked[1] == ("took", {"session_id": SESSION, "step": "106", "ids": ["m1"]})
    assert hook.main(event(hook_event_name=name), ENV) == 0
    assert capsys.readouterr().out == ""  # another hook had it first


def test_an_older_hubd_has_no_message(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    Hubd(monkeypatch, waiting=[{"sent": True}])
    assert hook.main(event(hook_event_name="Stop"), ENV) == 0
    assert capsys.readouterr().out == ""


def test_a_subagent_gets_no_message(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """hubd only hears that what it asked is answered; an older one does not know the path."""
    hubd = Hubd(monkeypatch, permission=[{"wait": False}, http(405)])
    for _ in range(2):
        assert hook.main(event(hook_event_name="PostToolBatch", agent_id="a1"), ENV) == 0
    over = {"session_id": SESSION, "step": "106", "agent": "a1", "over": True}
    assert hubd.asked == [("permission", over)] * 2
    assert capsys.readouterr().out == ""


def http(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "", None, None)


def test_listen_waits_through_a_restart_and_wakes_claude(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    down = OSError("hubd is down")
    hubd = Hubd(
        monkeypatch,
        messages=[NONE, down, http(500), ONE, ONE],
        took=[{"took": False}, {"took": True}],
    )
    assert hook.main(event(hook_event_name="Stop"), ENV, ("listen",)) == hook.WAKE
    assert capsys.readouterr().err == "Hi\n"
    assert len(hubd.asked) == 7


def test_the_end_of_a_turn_waits_for_a_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    down = urllib.error.URLError(ConnectionRefusedError())
    hubd = Hubd(
        monkeypatch, waiting=[down, ConnectionResetError(), NONE, http(409), TimeoutError()]
    )
    assert hook.main(event(hook_event_name="Stop"), ENV) == 0
    assert len(hubd.asked) == 3
    for _ in range(2):  # hubd is there: it said no, or is slow and has it already
        assert hook.main(event(hook_event_name="Stop"), ENV) == 0
    assert len(hubd.asked) == 5


@pytest.mark.parametrize("answer", [http(404), {**ONE, "listen": False}])
def test_listen_ends(monkeypatch: pytest.MonkeyPatch, capsys, answer: object) -> None:
    hubd = Hubd(monkeypatch, messages=[answer])
    assert hook.main(event(hook_event_name="SessionStart"), ENV, ("listen",)) == 0
    assert capsys.readouterr().err == "" and len(hubd.asked) == 1


def test_listen_ends_with_claude(monkeypatch: pytest.MonkeyPatch) -> None:
    hubd = Hubd(monkeypatch, messages=[NONE])
    parents = iter([10, 10, 10, 1])
    monkeypatch.setattr(hook.os, "getppid", lambda: next(parents))
    assert hook.main(event(hook_event_name="Stop"), ENV, ("listen",)) == 0
    assert len(hubd.asked) == 2


def test_listen_outside_a_hub_run(posts: list[urllib.request.Request]) -> None:
    assert hook.main(event(hook_event_name="Stop"), {}, ("listen",)) == 0
    assert posts == []


# Permission questions (1510)

WAIT = {"wait": True, "answer": None, "message": None}
OVER = WAIT | {"wait": False}


def asks(tool: str = "Bash", **more: object) -> io.StringIO:
    given = {"tool_name": tool, "tool_input": {"command": "ls"}, "cwd": "/repo"}
    return event(hook_event_name="PermissionRequest", **given, **more)


@pytest.fixture
def status(tmp_path: Path) -> Path:
    """The file where Claude says what it does; the test is its hook's parent."""
    (tmp_path / "sessions").mkdir()
    return tmp_path / "sessions" / f"{hook.os.getppid()}.json"


def env(status: Path) -> dict[str, str]:
    return ENV | {"CLAUDE_CONFIG_DIR": str(status.parent.parent)}


@pytest.mark.parametrize(
    ("answer", "decision"),
    [
        ({"answer": "allow", "message": None}, {"behavior": "allow"}),
        ({"answer": "deny", "message": "No."}, {"behavior": "deny", "message": "No."}),
    ],
)
def test_an_answer_from_the_phone_goes_to_claude(
    monkeypatch: pytest.MonkeyPatch, capsys, status: Path, answer: dict, decision: dict
) -> None:
    """Also when hubd was down for a while: the same question, asked again."""
    down = urllib.error.URLError(ConnectionRefusedError())
    hubd = Hubd(monkeypatch, permission=[WAIT, down, http(500), WAIT, OVER | answer])
    assert hook.main(asks(), env(status)) == 0
    out = json.loads(capsys.readouterr().out)
    name = "PermissionRequest"
    assert out == {"hookSpecificOutput": {"hookEventName": name, "decision": decision}}
    first = hubd.asked[0][1]
    assert len(first.pop("request")) == 12
    assert first == {
        "session_id": SESSION,
        "step": "106",
        "agent": None,
        "tool": "Bash",
        "input": {"command": "ls"},
        "folder": "/repo",
    }
    assert len(hubd.asked) == 5 and hubd.asked[0] != hubd.asked[1]  # popped above
    assert all(a == hubd.asked[1] for a in hubd.asked[1:])


@pytest.mark.parametrize("answer", [http(404), http(405), OVER, {}, {"answer": "yes"}])
def test_no_answer_leaves_the_question_to_the_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys, status: Path, answer: object
) -> None:
    """An older hubd, a run it does not know, the terminal was first, something odd."""
    hubd = Hubd(monkeypatch, permission=[WAIT, answer])
    assert hook.main(asks(), env(status)) == 0
    assert capsys.readouterr().out == "" and len(hubd.asked) == 2


def test_hubd_that_stays_off_allows_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys, status: Path
) -> None:
    hubd = Hubd(monkeypatch, permission=[OSError("down")])
    left = [status_pid := hook.os.getppid()] * 50
    monkeypatch.setattr(hook.os, "getppid", lambda: left.pop() if left else status_pid + 1)
    assert hook.main(asks(), env(status)) == 0  # Claude ended
    assert capsys.readouterr().out == "" and len(hubd.asked) > 40


def test_the_terminal_said_yes(monkeypatch: pytest.MonkeyPatch, capsys, status: Path) -> None:
    hubd = Hubd(monkeypatch, permission=[WAIT, WAIT, WAIT, OVER])
    says = iter(["busy", "waiting", "waiting", "busy"])  # busy first: the prompt is not there yet

    def sleep(_: float) -> None:
        status.write_text(json.dumps({"status": next(says)}))

    sleep(0)
    monkeypatch.setattr(hook.time, "sleep", sleep)
    assert hook.main(asks(agent_id="a1"), env(status)) == 0
    assert capsys.readouterr().out == ""
    sent = [body for _, body in hubd.asked]
    assert [b.get("over", False) for b in sent] == [False, False, False, True]
    assert (sent[-1]["request"], sent[-1]["agent"]) == (sent[0]["request"], "a1")


@pytest.mark.parametrize("tool", ["AskUserQuestion", "ExitPlanMode"])
def test_a_question_that_needs_more_than_yes(
    posts: list[urllib.request.Request], tool: str
) -> None:
    assert hook.main(asks(tool), ENV) == 0
    assert posts == []


def test_a_permission_question_outside_a_hub_run(posts: list[urllib.request.Request]) -> None:
    assert hook.main(asks(), {}) == 0
    assert posts == []
