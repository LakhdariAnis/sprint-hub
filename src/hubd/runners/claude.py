"""Run a real Claude Code session in a new terminal. Documented CLI flags only (ROADMAP rule 4)."""

import asyncio
import json
import os
import shlex
import shutil
import signal
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import suppress
from pathlib import Path

from hubd import accounts, fence, install, pictures, room, session
from hubd.model import Step
from hubd.runners.base import Unavailable
from hubd.states import InvalidTransition

# Every flag below is in https://code.claude.com/docs/en/cli-reference (checked 2026-10-16).
# `claude "query"` starts an interactive session with that first prompt (same page, "CLI commands").
MODEL = "--model"  # model alias or full name
SESSION_ID = "--session-id"  # must be a valid UUID
RESUME = "--resume"  # session ID or name
# `--remote-control [name]` is in the same page (checked 2026-11-29), and in
# https://code.claude.com/docs/en/remote-control. The name is one argument.
REMOTE_CONTROL = "--remote-control"
# Same page (checked 2026-11-30): a bulk run decides alone; every run gets rules after the defaults.
PERMISSION_MODE = "--permission-mode"
APPEND_SYSTEM_PROMPT = "--append-system-prompt"
# Same page (checked 2026-12-22): takes several folders, so another flag must follow it.
ADD_DIR = "--add-dir"
HYPRCTL_WAIT = 5  # seconds hyprctl gets to answer
GRACE = 0.3  # seconds a terminal gets to fail on bad arguments, before the start counts as launched


def _remote(name: str | None) -> list[str]:
    return [REMOTE_CONTROL, name] if name else []


def _append(rules: str | None) -> list[str]:
    return [APPEND_SYSTEM_PROMPT, rules] if rules else []


def _auto(bulk: bool) -> list[str]:
    return [PERMISSION_MODE, "auto"] if bulk else []


def _linked(cwd: Path) -> list[str]:
    """A parallel sprint's `sprint/` is a link out of its folder: Claude may not write there."""
    link = cwd / "sprint"
    return [ADD_DIR, str(link.resolve())] if link.is_symlink() and link.is_dir() else []


def _processes() -> Iterator[tuple[int, bytes]]:
    """Each process and its argv. Not with `Path`: it is asked many times a minute."""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                yield int(pid), f.read()
        except OSError:
            continue  # that process just ended


class ClaudeCodeRunner:
    def __init__(
        self,
        terminal: list[str],
        hub_url: str,
        settings: Path = install.SETTINGS,
        images: Path | None = None,
    ):
        self.terminal = terminal
        self.hub_url = hub_url
        self.settings = settings  # Claude's settings.json, where the hook must be
        self.images = images  # the folder of the pictures from the phone (1513)

    def refusal(
        self, step_id: str, cwd: Path, fresh: bool, running: str | None, account: str = "claude"
    ) -> str | None:
        # Two sessions in one work tree would switch branches under each other.
        if running:
            return (
                f"step {running} is running in this folder, or stopped there and is not done: wait "
                "for it or let it go on, or mark the sprint parallel (`parallel: [<n>]` in "
                "project.md) to run it in a folder of its own"
            )
        # A resumed chat gets the review comment as its prompt, not the command.
        command = cwd / ".claude" / "commands" / f"sprint-{step_id}.md"
        if fresh and not command.is_file():
            return f"no {command}: without it, /sprint-{step_id} is not a command"
        if shutil.which("claude") is None:
            return "claude not on PATH of hubd: install it, then restart hubd"
        if why := session.unknown(account):
            return why
        # Each other login keeps its own settings.json: the hook must be there too.
        own = session.config_dir(account)
        settings = own / "settings.json" if own else self.settings
        return install.hook_problem(settings)

    def missing(self, cwd: Path, account: str, session_id: str | None) -> dict[str, str]:
        found = accounts.missing(account, cwd)
        if "trust" in found and session_id and accounts.started(account, session_id):
            del found["trust"]
        return found

    async def login(self, account: str, folder: Path) -> None:
        if shutil.which("claude") is None:
            raise InvalidTransition("claude not on PATH of hubd: install it, then restart hubd")
        # On Claude's own argv: a terminal can hand the window to one that runs already, with
        # another environment. In the account's folder: Claude asks to trust the one it is in.
        own = [f"{k}={v}" for k, v in session.account_env(account).items()]
        argv = [arg.replace("{cwd}", str(folder)) for arg in self.terminal]
        argv += ["env", "-u", "HUB_RUN", "-u", "CLAUDE_CONFIG_DIR", *own, "claude"]
        argv += [] if accounts.new(account, Path.home()) else ["/login"]
        await self._spawn(argv, folder, await asyncio.to_thread(session.env))

    def has_remote_control(self) -> bool:
        """Does this `claude` list the flag? An older one would exit on it."""
        try:
            out = subprocess.run(
                ["claude", "--help"], capture_output=True, text=True, timeout=HYPRCTL_WAIT
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return False
        return REMOTE_CONTROL in out.split()

    def running(self, session_id: str) -> bool:
        # `--session-id` or `--resume` holds it: on the argv of `claude` and of its terminal.
        return any(session_id.encode() in argv for _, argv in _processes())

    def close(self, session_id: str) -> None:
        # Its whole fence: also what it started and left running (a Gradle daemon, a server).
        if (scopes := [s.name for s in room.scopes(session_id)]) and fence.stop(scopes):
            return
        # No fence: only Claude itself can be found, its terminal closes with it.
        for pid, argv in _processes():
            words = argv.split(b"\0")
            if os.path.basename(words[0]) == b"claude" and session_id.encode() in words:
                with suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGTERM)

    def left(self, session_id: str) -> bool:
        return self.running(session_id) or any(room.scopes(session_id))

    def command(
        self,
        step: Step,
        cwd: Path,
        claude_args: list[str],
        workspace: int | None = None,
        account: str = "claude",
        fenced: Sequence[str] = (),
    ) -> list[str]:
        """The terminal argv with `{cwd}` filled in, then `claude` and its args.

        `fenced` (`fence.prefix`) goes in front of `claude`, not of the terminal: some terminals
        hand the window to an instance that already runs, outside the fence.

        With a workspace and `hyprctl` on PATH: `hl.dsp.exec_cmd` opens it there, without
        switching to it. Hyprland starts that process, not hubd, so the hook's env goes on it.
        `HUB_WORKSPACE` sends the windows Claude opens there too (`hubd.windows`).
        """
        argv = [arg.replace("{cwd}", str(cwd)) for arg in self.terminal]
        argv += [*fenced, "claude", *claude_args]
        if workspace is None or shutil.which("hyprctl") is None:
            return argv
        env = [f"HUB_RUN={step.step}", f"HUB_URL={self.hub_url}", f"HUB_WORKSPACE={workspace}"]
        env += [f"{k}={v}" for k, v in session.account_env(account).items()]
        line = shlex.join(["env", *env, *argv])  # run by `sh -c`: a path with spaces needs quotes
        # Hyprland's Lua dispatch; a JSON string is also a valid Lua string here, but Lua does not
        # know JSON's `\u2014`: text stays as it is.
        rules = f'{{ workspace = "{workspace} silent" }}'
        return [
            "hyprctl",
            "dispatch",
            f"hl.dsp.exec_cmd({json.dumps(line, ensure_ascii=False)}, {rules})",
        ]

    def env(self, step: Step, account: str = "claude") -> dict[str, str]:
        return {
            **session.env(),
            "HUB_RUN": step.step,
            "HUB_URL": self.hub_url,
            **session.account_env(account),
        }

    async def start(
        self,
        step: Step,
        session_id: str,
        model: str,
        cwd: Path,
        prompt: str,
        workspace: int | None = None,
        account: str = "claude",
        remote: str | None = None,
        rules: str | None = None,
        bulk: bool = False,
        project: str = "",
        ram: tuple[float, float] = fence.RAM,
    ) -> None:
        # `remote`: the name the phone lists; before the prompt, so it is not read as one.
        args = [
            *_linked(cwd),
            *pictures.allow(self.images, f"{project}/{step.step}"),
            MODEL,
            model,
            SESSION_ID,
            session_id,
            *_remote(remote),
            *_auto(bulk),
            *_append(rules),
        ]
        args.append(prompt)
        await self._launch(step, cwd, args, workspace, account, project, session_id, ram)

    async def resume(
        self,
        step: Step,
        session_id: str,
        cwd: Path,
        prompt: str,
        workspace: int | None = None,
        account: str = "claude",
        remote: str | None = None,
        rules: str | None = None,
        bulk: bool = False,
        project: str = "",
        ram: tuple[float, float] = fence.RAM,
    ) -> None:
        # No prompt (a reopen): the chat opens as it was left, waiting for Anis.
        args = [*_linked(cwd), *pictures.allow(self.images, f"{project}/{step.step}")]
        args += [RESUME, session_id, *_remote(remote), *_auto(bulk), *_append(rules)]
        args += [prompt] if prompt else []
        await self._launch(step, cwd, args, workspace, account, project, session_id, ram)

    async def _launch(
        self,
        step: Step,
        cwd: Path,
        claude_args: list[str],
        workspace: int | None,
        account: str,
        project: str,
        session_id: str,
        ram: tuple[float, float],
    ) -> None:
        fenced = await asyncio.to_thread(fence.prefix, project, step.step, session_id, ram)
        argv = self.command(step, cwd, claude_args, workspace, account, fenced)
        if argv[0] == "hyprctl":
            await self._hypr(argv, self.env(step, account))
        else:
            await self._spawn(argv, cwd, self.env(step, account))

    def api_error(self, session_id: str, projects: Path | None = None) -> str | None:
        from hubd.runners.chat import PROJECTS, transcript_roots  # chat imports this module

        # The session file is not documented (ROADMAP rule 4): anything odd reads as no error.
        projects = projects or PROJECTS
        for path in (
            p for r in transcript_roots(projects) for p in r.glob(f"*/{session_id}.jsonl")
        ):
            try:
                lines = path.read_text(errors="replace").splitlines()
                said = [m for line in lines if (m := json.loads(line)).get("type") == "assistant"]
            except (OSError, ValueError, AttributeError):
                return None
            error = said[-1].get("error") if said else None
            return error if isinstance(error, str) else None
        return None

    async def focus(self, workspace: int) -> None:
        if shutil.which("hyprctl") is None:
            raise Unavailable("hyprctl not on PATH of hubd: workspaces need Hyprland")
        argv = ["hyprctl", "dispatch", f'hl.dsp.focus({{ workspace = "{workspace}" }})']
        try:
            done = await asyncio.to_thread(
                subprocess.run,
                argv,
                env=session.env(),
                capture_output=True,
                text=True,
                timeout=HYPRCTL_WAIT,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Unavailable(f"hyprctl failed: {exc}") from exc
        if (out := done.stdout.strip()) != "ok":
            raise Unavailable(f"hyprctl said {out or done.stderr.strip() or 'nothing'}")

    async def _hypr(self, argv: list[str], env: dict[str, str]) -> None:
        # hyprctl prints `ok` and exits 0 even when the terminal never starts, so only a missing
        # terminal and a refused dispatch are caught here; a terminal that exits at once is not.
        if shutil.which(self.terminal[0]) is None:
            raise InvalidTransition(
                f"terminal did not launch: {self.terminal[0]} not on PATH; see hub.toml"
            )
        try:
            done = await asyncio.to_thread(
                subprocess.run, argv, env=env, capture_output=True, text=True, timeout=HYPRCTL_WAIT
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InvalidTransition(f"terminal did not launch: {exc}; see hub.toml") from exc
        if (out := done.stdout.strip()) != "ok":
            raise InvalidTransition(
                f"terminal did not launch: hyprctl said {out or done.stderr.strip() or 'nothing'}"
            )

    async def _spawn(self, argv: list[str], cwd: Path, env: dict[str, str]) -> None:
        # Own session: the terminal outlives hubd; the run's end comes back through the hook.
        try:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise InvalidTransition(f"terminal did not launch: {exc}; see hub.toml") from exc
        await asyncio.sleep(GRACE)
        # Exit 0 is fine: a terminal may hand the window to an instance already running.
        if code := process.poll():
            raise InvalidTransition(f"terminal {argv[0]} exited with code {code}; see hub.toml")
