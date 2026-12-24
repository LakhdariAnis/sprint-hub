# Claude's permission questions: what the `PermissionRequest` hook can do

Tried on 2026-12-24 with a real `claude` 2.1.354 in a terminal, on harmless commands. What the documentation says itself is
marked (docs): https://code.claude.com/docs/en/hooks.

| Question | Answer |
|---|---|
| When does it run? | When Claude Code is about to ask, for every tool: commands, edits, web, MCP tools (docs). Not for the network request of a sandboxed command (docs). A `deny` rule still wins over an "allow" of the hook (docs) |
| What does it get? | `tool_name`, the whole `tool_input`, `cwd`, `session_id`, and `agent_id` in a subagent. No `tool_use_id` |
| Can the terminal still answer while the hook waits? | Yes. The question is on the screen all the time and the hook runs beside it |
| The hook answers first | `decision.behavior` `allow` or `deny`: the question goes away, the terminal says "Allowed by PermissionRequest hook" or "Denied by …". With `deny`, Claude reads `message` |
| The terminal says yes first | Claude goes on. The hook is not stopped and not told, and what it answers later has no effect |
| The terminal says no first, or Esc | The hook gets SIGTERM. No other hook runs |
| Claude ends while the hook waits | The hook gets SIGTERM |
| The hook ends without an answer, or its `timeout` is over | The question stays in the terminal, as without a hook (docs: the output is dropped) |
| Two tools in one message | One question after the other. The second hook starts when the first question is answered |
| Exit code 2 | Not an answer on this event (docs) |
| `AskUserQuestion`, `ExitPlanMode` | They come here too, but an "allow" must bring the answers with it (docs): hubd leaves them to the terminal |

So the first answer wins, and a hook that is gone, late or without hubd never allows anything.

After a "yes" in the terminal nothing tells the hook until the command has ended (`PostToolBatch`). Claude keeps a file
`sessions/<pid>.json` in its config folder, with `"status": "waiting"` while a question is open and `"busy"` after it. It is
not documented, so the hook reads it only to give up earlier: without the file the question stays on the phone until the
command has ended.

Claude writes the message that asks to its session file only after the answer (docs: the file "may lag"), so its reason would
not be on the phone. With any hook on `PreToolUse` it writes it before, within 0.2 seconds; a hook with `async` that does
nothing is enough and holds nothing up. That is what `install-hook` adds there. It is not documented either: when it stops
working, `why` is `null` and the rest goes on.
