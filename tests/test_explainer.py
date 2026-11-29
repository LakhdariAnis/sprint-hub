import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import frontmatter
import pytest

from hubd.explainer import (
    HUB,
    SECTIONS,
    STAGES,
    TYPE_LINE,
    Page,
    blocks,
    page,
    problems,
    prompt,
    refresh_weakspots,
    set_weakspots,
    weakspots,
    write,
)
from hubd.graph import FakeGraph
from hubd.runners.fake import EXPLAINER


@pytest.mark.parametrize("kind", list(STAGES))
def test_prompt_has_the_nine_headings_in_order_and_the_type_stages(kind: str) -> None:
    text = prompt("tinyml", kind)
    numbered = re.findall(r"(?m)^\d\. (.+)$", text)
    assert numbered == list(SECTIONS) and len(numbered) == 9
    assert " → ".join(STAGES[kind]) in text
    others = [k for k in STAGES if k != kind]
    assert all(" → ".join(STAGES[k]) not in text for k in others)
    assert TYPE_LINE not in text


def test_prompt_without_type_lists_every_type_and_asks_to_say_which() -> None:
    text = prompt("tinyml", None)
    assert all(" → ".join(s) in text for s in STAGES.values())
    assert f"`{TYPE_LINE}<type>`" in text


def test_prompt_keeps_numbers_real_and_names_as_code() -> None:
    text = prompt("tinyml", "ml")
    assert "never invent" in text and "inline code" in text
    assert all(f"```{b}" in text for b in ("stages", "kpis", "bars"))


def test_the_fake_explainer_parses_with_no_problems() -> None:
    assert problems(EXPLAINER) == []
    found = blocks(EXPLAINER)
    assert [r[0] for r in found["stages"]] == list(STAGES["ml"])
    assert found["kpis"][0] == ["40", "code graph nodes"] and found["bars"][1] == [
        "CNN accuracy",
        "86",
    ]


def test_problems_names_what_is_off() -> None:
    text = "## In one sentence\n\n```stages\na | b\n```\n\n```bars\nx | 3 KB\n```\n"
    found = problems(text)
    assert any("headings" in p for p in found)
    assert "stages: a | b has not 5 cells" in found
    assert "no ```kpis block" in found and "bars: 3 KB is not a plain number" in found


def test_page_reads_the_guessed_type_and_drops_preamble() -> None:
    p = page(EXPLAINER, None)
    assert (p.kind, p.guessed) == ("ml", True) and p.body.startswith("## In one sentence")
    assert page("type: spaceship\n## In one sentence", None).kind is None
    assert page("Here it is:\n## In one sentence", "ml") == Page("ml", False, "## In one sentence")


def test_write_lands_next_to_project_md_with_frontmatter(tmp_path: Path) -> None:
    (tmp_path / "project.md").write_text("---\nname: demo\n---\n")
    path = write(
        tmp_path, page(EXPLAINER, "app"), "2026-11-27T10:00:00+00:00", "0123456", "opus", 0.42
    )
    assert path == tmp_path / "explainer.md"
    doc = frontmatter.load(path)
    assert doc.metadata == {
        "written": datetime(2026, 11, 27, 10, tzinfo=UTC),
        "commit": "0123456",
        "model": "opus",
        "type": "app",
        "cost": 0.42,
        "history": [{"date": "2026-11-27T10:00:00+00:00", "commit": "0123456", "cost": 0.42}],
    }
    assert doc.content.startswith("## In one sentence") and problems(doc.content) == []


def test_history_keeps_the_last_five_writes_and_the_body_stays(tmp_path: Path) -> None:
    for i in range(7):
        write(tmp_path, page(EXPLAINER, "app"), f"2026-11-2{i}", f"{i}{i}", None, i / 10)
    doc = frontmatter.load(tmp_path / "explainer.md")
    assert [h["commit"] for h in doc["history"]] == ["22", "33", "44", "55", "66"]
    assert doc["history"][-1] == {"date": "2026-11-26", "commit": "66", "cost": 0.6}
    assert doc.content.startswith("## In one sentence") and problems(doc.content) == []


def test_a_broken_old_file_does_not_stop_a_new_write(tmp_path: Path) -> None:
    (tmp_path / "explainer.md").write_text("---\nhistory: [oops\n---\n")
    write(tmp_path, page(EXPLAINER, "app"), "t", "abc", None, None)
    assert len(frontmatter.load(tmp_path / "explainer.md")["history"]) == 1


def test_a_guessed_type_says_so_in_the_file(tmp_path: Path) -> None:
    doc = frontmatter.load(write(tmp_path, page(EXPLAINER, None), "t", None, None, None))
    assert doc.metadata["guessed"] is True and doc.metadata["type"] == "ml"
    assert doc.content.startswith("> Type guessed by Claude: ml.")


GRAPH = (
    "# Graph Report\n\n- 2-file cycle: `a.py -> b.py`\n- Unclassified: 2 file(s) (top: x.c, y.c)\n"
)


def test_weakspots_lists_busy_nodes_cycles_and_unread_files() -> None:
    graph = FakeGraph().graph
    busy = replace(
        next(n for n in graph.nodes if n.file and n.label != Path(n.file).name), degree=HUB + 1
    )
    got = weakspots(replace(graph, nodes=[busy]), GRAPH)
    assert got.splitlines() == [
        f"- `{busy.label}` in `{busy.file}` has {HUB + 1} links: a change there reaches a lot.",
        "- Import cycle: `a.py` → `b.py`.",
        "- 2 files the graph could not read: `x.c`, `y.c`.",
    ]
    assert "No node with more than 15 links" in weakspots(graph, "")


PAGE = (
    "---\nwritten: 2026-11-27\n---\n> note  \n\n## Weak spots\n\nClaude: no tests. é\t\n"
    "\n```weakspots-graph\n- old\n```\n\nClaude's last line.\n\n"
    "## How to run\n\n```\n## Weak spots\n```\n"
)


def test_set_weakspots_changes_the_block_body_and_nothing_else() -> None:
    new = set_weakspots(PAGE, "- one\n- two")
    assert new == PAGE.replace("- old", "- one\n- two")
    assert set_weakspots(new, "- one\n- two") == new  # same facts: same bytes
    assert set_weakspots(new, "- old") == PAGE


def test_set_weakspots_adds_the_block_at_the_end_of_the_section() -> None:
    bare = PAGE.replace("\n```weakspots-graph\n- old\n```\n", "")
    new = set_weakspots(bare, "- one")
    assert new == bare.replace(
        "é\t\n\nClaude's last line.\n",
        "é\t\n\nClaude's last line.\n\n```weakspots-graph\n- one\n```\n",
    )
    assert problems_free(set_weakspots(EXPLAINER, "- x"))


def problems_free(text: str) -> bool:
    return problems(text) == [] and text.count("```weakspots-graph") == 1


def test_set_weakspots_without_the_section_or_with_crlf() -> None:
    assert set_weakspots("## The problem\r\nx\r\n", "- one") == "## The problem\r\nx\r\n"
    crlf = "## Weak spots\r\ntext\r\n```weakspots-graph\r\n- old\r\n```\r\n"
    assert set_weakspots(crlf, "- a\n- b") == crlf.replace("- old", "- a\r\n- b")


def test_refresh_writes_only_when_the_block_changes(tmp_path: Path) -> None:
    path = tmp_path / "explainer.md"
    path.write_bytes(PAGE.encode())
    assert refresh_weakspots(path, "- one") is True
    stamp = path.stat().st_mtime_ns
    assert refresh_weakspots(path, "- one") is False and path.stat().st_mtime_ns == stamp
    assert path.read_bytes() == PAGE.replace("- old", "- one").encode()
