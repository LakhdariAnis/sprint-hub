"""Claude Code hook: tells hubd what a hub-started run does, and gives Claude Anis's messages.

`SessionEnd` (run ended), `Stop` (turn done), `Notification` (permission or idle prompt) and
`PostToolBatch` (Claude goes on after its tools). Claude runs it for every session on the machine,
so it must be fast, import little, do nothing outside hub runs, and never fail.

`python -m hubd.hook listen` is the second one on `Stop` and `SessionStart`: it stays while the chat
is open and wakes Claude up for a message (`asyncRewake`: exit code 2, the text on stderr).

`PermissionRequest` stays beside a permission prompt until Anis answers it on the phone
(docs/permission-hook.md). The prompt in the terminal works all the time: the first answer wins.
Docs: https://code.claude.com/docs/en/hooks (checked 2026-12-24)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

# SessionEnd hooks get 1.5 s in total by default; Stop holds Claude while it runs.
TIMEOUT = 1.0
TOOK_TIMEOUT = 5.0  # hubd counts the message as given: do not lose its answer
RESTART = 20.0  # seconds the end of a turn waits for a hubd that is down: a bulk queue hangs on it
EVERY = 2.0  # seconds between two looks of `listen`
PERMIT_EVERY = 1.0  # and of `permission`
TERMINAL = ("AskUserQuestion", "ExitPlanMode")  # an "allow" needs more than a yes: not on the phone
WAKE = 2  # the exit code that wakes Claude up
# `notification_type` -> kind; other types (auth, elicitation, ...) send nothing.
NOTIFICATIONS = {"permission_prompt": "permission", "idle_prompt": "idle"}


def request(event: dict, step: str) -> tuple[str, dict] | None:
    """The hubd path and body for this hook event, None when hubd needs no word."""
    name = event.get("hook_event_name", "SessionEnd")
    body = {"session_id": event["session_id"], "step": step}
    if name == "SessionEnd":
        return "/runs/ended", body
    if name == "Stop":  # also after a message made Claude go on: that turn ends too (1214)
        # Work that will wake Claude up again: hubd must not take this turn for the end (1206).
        background = bool(event.get("background_tasks") or event.get("session_crons"))
        transcript = event.get("transcript_path")
        turn = {"kind": "turn", "background": background, "transcript": transcript}
        return "/runs/waiting", {**body, **turn}
    if name == "Notification" and (kind := NOTIFICATIONS.get(event.get("notification_type"))):
        return "/runs/waiting", {**body, "kind": kind}
    if name == "PostToolBatch" and not event.get("agent_id"):  # a subagent is not the chat
        return "/runs/messages", {**body, "working": True}
    if name == "PostToolBatch":  # what the subagent asked is answered
        return "/runs/permission", {**body, "agent": event["agent_id"], "over": True}
    return None


def post(env: Mapping[str, str], path: str, body: dict, timeout: float = TIMEOUT) -> dict:
    req = urllib.request.Request(
        env.get("HUB_URL", "http://127.0.0.1:8765") + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as answer:
        return json.loads(answer.read() or b"{}")


def post_turn(env: Mapping[str, str], path: str, body: dict) -> dict:
    """`post`, again and again while hubd restarts."""
    end = time.monotonic() + RESTART
    while True:
        try:
            return post(env, path, body)
        except OSError as exc:  # only when nobody listens: a slow hubd has it already
            down = isinstance(getattr(exc, "reason", exc), ConnectionError)
            if not down or time.monotonic() >= end:
                raise
        time.sleep(1)


def take(env: Mapping[str, str], body: dict, answer: dict) -> str | None:
    """The messages in hubd's answer, once hubd knows that this hook gives them to Claude."""
    if not answer.get("ids"):
        return None
    who = {"session_id": body["session_id"], "step": body["step"], "ids": answer["ids"]}
    return answer["text"] if post(env, "/runs/messages/took", who, TOOK_TIMEOUT)["took"] else None


def output(event: dict, text: str) -> dict:
    """The documented JSON that has Claude read `text` and go on."""
    if event["hook_event_name"] == "Stop":
        return {"decision": "block", "reason": text}
    name = event["hook_event_name"]
    return {"hookSpecificOutput": {"hookEventName": name, "additionalContext": text}}


def listen(event: dict, step: str, env: Mapping[str, str]) -> int:
    """Ask hubd for a message until there is one, a newer listener is there, or Claude is gone."""
    body = {"session_id": event["session_id"], "step": step, "since": time.time()}
    claude = os.getppid()
    while os.getppid() == claude:
        try:
            answer = post(env, "/runs/messages", body)
            if not answer.get("listen"):
                return 0
            if text := take(env, body, answer):
                print(text, file=sys.stderr)
                return WAKE
        except urllib.error.HTTPError as exc:
            if exc.code == 404:  # not a run of this hubd, or an older hubd
                return 0
        except (OSError, ValueError):
            pass  # hubd is down: it may come back
        time.sleep(EVERY)
    return 0


def prompt_open(env: Mapping[str, str], claude: int) -> bool | None:
    """Does Claude's own file say that a permission prompt is open? None: it does not say.

    Nothing else tells this hook that the terminal said yes. The file is not documented: without it
    the question stays on the phone until the command has ended."""
    config = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        status = json.loads((config / "sessions" / f"{claude}.json").read_text())["status"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return status == "waiting"


def permission(event: dict, step: str, env: Mapping[str, str]) -> dict | None:
    """Ask hubd for Anis's answer until there is one: the documented JSON for Claude.

    None: only the terminal can answer, as without this hook. Nothing here allows by itself: not
    after a time, and not when hubd is down or older."""
    if event["tool_name"] in TERMINAL:
        return None
    who = {"session_id": event["session_id"], "step": step, "agent": event.get("agent_id")}
    who["request"] = uuid.uuid4().hex[:12]
    given = {"tool": event["tool_name"], "input": event["tool_input"], "folder": event["cwd"]}
    claude, seen = os.getppid(), False
    while os.getppid() == claude:
        shown = prompt_open(env, claude)
        over = seen and shown is False
        seen = seen or bool(shown)
        try:
            answer = post(env, "/runs/permission", who | ({"over": True} if over else given))
            if answer.get("answer") in ("allow", "deny"):
                decision = {"behavior": answer["answer"]}
                if answer["answer"] == "deny":
                    decision["message"] = answer["message"]
                name = event["hook_event_name"]
                return {"hookSpecificOutput": {"hookEventName": name, "decision": decision}}
            if not answer.get("wait"):
                return None
        except urllib.error.HTTPError as exc:
            if exc.code < 500:  # not a run of this hubd, or an older hubd
                return None
        except (OSError, ValueError):
            pass  # hubd is down: it may come back
        if over:
            return None
        time.sleep(PERMIT_EVERY)
    return None


def main(
    stdin: TextIO = sys.stdin, env: Mapping[str, str] = os.environ, args: tuple[str, ...] = ()
) -> int:
    step = env.get("HUB_RUN")
    if not step:
        return 0  # not a hub run
    try:
        event = json.load(stdin)
        if "listen" in args:
            return listen(event, step, env)
        if event.get("hook_event_name") == "PermissionRequest":
            if decision := permission(event, step, env):
                print(json.dumps(decision))
            return 0
        sent = request(event, step)
        if sent is None:
            return 0
        path, body = sent
        turn = event.get("hook_event_name") == "Stop"
        answer = (post_turn if turn else post)(env, path, body)
        if path != "/runs/ended" and (text := take(env, body, answer)):
            print(json.dumps(output(event, text)))
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass  # hubd down or odd input: never block or break Claude
    return 0


if __name__ == "__main__":
    sys.exit(main(args=tuple(sys.argv[1:])))
