"""The one interface hubd uses to run an agent (docs/ROADMAP.md rule 4)."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from hubd import fence
from hubd.model import Step

# Called once when a run ends: (session_id, step id).
RunEnded = Callable[[str, str], Awaitable[None]]

# In the first prompt of a new chat, before Anis's review comment.
CHANGES = "Changes requested on the earlier run: "

# The prompt of a stopped step that goes on in its chat.
GO_ON = (
    "sprint-hub: this run was stopped before step {step} was done, and Anis lets it go on now. "
    "Look at the checklist and at what is not committed, then go on from there."
)


RATE_LIMIT = "rate_limit"  # Claude's error when its account is full


class Unavailable(Exception):
    """The desktop cannot do it right now (no `hyprctl`, or it refused): the API says 503."""


class AgentRunner(Protocol):
    """`start` and `resume` return once the run is launched. The end comes later: `RunEnded`."""

    def refusal(
        self, step_id: str, cwd: Path, fresh: bool, running: str | None, account: str = "claude"
    ) -> str | None:
        """Why this run must not start, checked before any file changes; None = go.

        `fresh`: a new chat with the step's command, not a resumed one.
        `running`: the step with a run in `cwd` right now, if any.
        """
        ...

    def missing(self, cwd: Path, account: str, session_id: str | None) -> dict[str, str]:
        """What keeps this account from working in `cwd`: `login`, `trust` and `hooks`, each with
        what to do; {}: nothing. `session_id`: the chat of a run that was launched already."""
        ...

    async def login(self, account: str, folder: Path) -> None:
        """Open a terminal in `folder`, the account's own, where Anis logs in. InvalidTransition:
        why it did not open."""
        ...

    def has_remote_control(self) -> bool:
        """Does the agent's CLI offer Remote Control? Asked before each run."""
        ...

    def running(self, session_id: str) -> bool:
        """Is this session alive right now? Asked when hubd starts."""
        ...

    def close(self, session_id: str) -> None:
        """End this session's Claude, its terminal, and all it started. Nothing when it is gone."""
        ...

    def left(self, session_id: str) -> bool:
        """Is anything of this session's run still there: Claude, its terminal, what it started?"""
        ...

    def api_error(self, session_id: str) -> str | None:
        """The API error of Claude's last answer in this session (`rate_limit`…), else None."""
        ...

    async def focus(self, workspace: int) -> None:
        """Switch the desktop to this Hyprland workspace; raises `Unavailable` with the reason."""
        ...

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
        """`workspace`: the project's Hyprland workspace for the run's terminal; None = anywhere.

        `account`: which Claude login the run uses (`Project.account`).
        `remote`: the name the phone app lists the run under; None = no Remote Control.
        `rules`: appended to the run's system prompt (the report's, 1105; a bulk run's too, 803).
        `bulk`: Anis is away, no permission prompts.
        `project`: with the step's id in the name of the run's scope (`hubd.fence`).
        `ram`: GB the kernel lets this run take, and all runs together.
        """
        ...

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
    ) -> None: ...
