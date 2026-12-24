"""How much of each Claude account is used: the 5 hour and the weekly limit.

`claude -p /usage` answers without a model call (0 tokens) and carries the numbers in
`usage_report`: https://code.claude.com/docs/en/agent-sdk/typescript ("SDKUsageReport",
experimental, checked 2026-12-24). Claude Code asks with its own login; hubd never sees a token.
"""

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hubd import session

# Nothing of Anis's setup is needed for it: no hooks, no plugins, no MCP servers, no session file.
ARGS = ["-p", "/usage", "--output-format", "stream-json", "--verbose", "--no-session-persistence"]
ARGS += ["--setting-sources", "", "--strict-mcp-config"]
KINDS = {"session": "five_hour", "weekly_all": "week"}  # the report's names -> hubd's
TIMEOUT = 60.0
EVERY = timedelta(minutes=5)  # between two looks at an account
WARN, FULL = 80, 95  # percent
LAST_KNOWN = "last-known usage"  # Claude's note on numbers it saved up to an hour ago


class Unknown(Exception):
    """No number, and why: Anis reads it in the bar."""


@dataclass
class Limit:
    percent: float
    resets_at: datetime | None  # None: Claude gave no time


Limits = dict[str, Limit]  # by the names in `KINDS`
Read = Callable[[str], Awaitable[Limits]]  # account -> its limits, or `Unknown`


def parse(out: str) -> Limits:
    """The limits in the stream-json of `/usage`. A limit it does not name is left out."""
    for line in out.splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue  # not a message
        if not isinstance(message, dict) or "usage_report" not in message:
            continue
        try:
            if LAST_KNOWN in json.dumps(message.get("message")):
                raise Unknown("Claude Code could not get new numbers")
            rows = (message["usage_report"]["rate_limits"] or {}).get("limits")
            found = {
                KINDS[row["kind"]]: Limit(float(row["percent"]), _time(row["resets_at"]))
                for row in rows or []
                if row["kind"] in KINDS
            }
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Unknown("Claude Code answered in a way hubd does not know") from exc
        if not found:
            raise Unknown("Claude Code could not get the limits of this login")
        return found
    raise Unknown("Claude Code gave no limits: no Pro or Max login, or it is too old")


def _time(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text).astimezone() if text else None


async def read(account: str, claude: str = "claude") -> Limits:
    """Ask Claude Code. Takes 1 to 3 seconds."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "HUB_RUN")}
    try:
        process = await asyncio.create_subprocess_exec(
            claude,
            *ARGS,
            cwd=Path.home(),
            env=env | session.account_env(account),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise Unknown("Claude Code did not start") from exc
    try:
        out, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError as exc:
        raise Unknown("Claude Code did not answer") from exc
    finally:
        if process.returncode is None:  # too slow, or hubd ends
            process.kill()
            await process.wait()
    return parse(out.decode(errors="replace"))


@dataclass
class FakeUsage:
    """Demo and tests: an account that is not in `limits` has no number."""

    limits: dict[str, Limits] = field(default_factory=dict)

    async def __call__(self, account: str) -> Limits:
        if account not in self.limits:
            raise Unknown("Claude Code could not get the limits of this login")
        return self.limits[account]


@dataclass
class Account:
    """What hubd knows of one account. A look that fails keeps the numbers of the one before."""

    limits: Limits = field(default_factory=dict)
    at: datetime | None = None  # when `limits` were read
    why: str | None = "not read yet"  # why the last look gave no numbers
    looked: datetime | None = None

    def due(self, now: datetime) -> bool:
        """Is it time for a new look? Also when a limit started again since the last one."""
        if self.looked is None or not timedelta(0) <= now - self.looked < EVERY:
            return True
        times = [x.resets_at for x in self.limits.values() if x.resets_at]
        return any(self.looked < at <= now for at in times)

    def view(self, name: str, now: datetime) -> dict:
        """As the screens get it. A limit is `null` when not known, never 0; `why` says why."""
        limits = {key: self._limit(key, now) for key in KINDS.values()}
        why = self.why
        if why is None and None in limits.values():
            over = any(key in self.limits for key, shown in limits.items() if shown is None)
            why = "started again, not read since" if over else "Claude Code did not say"
        at = self.at.isoformat(timespec="seconds") if self.at else None
        return {"account": name, **limits, "at": at, "why": why}

    def _limit(self, key: str, now: datetime) -> dict | None:
        limit = self.limits.get(key)
        if limit is None or (limit.resets_at and limit.resets_at <= now):
            return None  # it started again: the old percentage says nothing
        percent = round(limit.percent)
        level = "full" if percent >= FULL else "warn" if percent >= WARN else "ok"
        at = limit.resets_at.isoformat(timespec="seconds") if limit.resets_at else None
        return {"percent": percent, "level": level, "resets_at": at}
