"""What Anis writes to a step chat (1214): the texts, and how Claude reads them."""

LONGEST = 8000  # characters of one message
# Claude Code keeps 10,000 characters of a hook's text: what is over waits for the next time.
# https://code.claude.com/docs/en/hooks (checked 2026-12-22)
ROOM = 9500
KEEP_DAYS = 30  # messages Claude got, for the chat file on the phone

# How a text to Claude starts. `transcript.Said` knows it by this: the phone's chat file takes the
# message from hubd's own list, so it is there once, whichever way it went.
MARK = "Message from Anis, sent through sprint-hub:\n"


def fitting(waiting: list[dict]) -> list[dict]:
    """The first messages that go to Claude in one text, at least one."""
    size, out = 0, []
    for m in waiting:
        size += len(MARK) + len(m["text"]) + 2
        if out and size > ROOM - 600:  # room for the lines around them
            break
        out.append(m)
    return out


def for_claude(texts: list[str], *notes: str) -> str:
    said = [f"{MARK}{t}" for t in texts]
    return "\n\n".join([*said, *(n for n in notes if n), "Answer in this chat."])
