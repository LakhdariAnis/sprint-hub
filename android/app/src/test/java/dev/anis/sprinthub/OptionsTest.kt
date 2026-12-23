package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Test

class OptionsTest {
    private fun option(n: String) = "### $n\n![]($n.png)\nThe line of $n.\n"

    private fun options(text: String) = parseReport(text).filterIsInstance<Block.Options>().flatMap { it.options }

    private fun report(vararg names: String) =
        "# 1\n\n## Pick one\n" + names.joinToString("") { option(it) } + "\n## Not checked\nNothing."

    @Test
    fun `no part, no options`() = assertEquals(emptyList<Option>(), options("# 1\n\n## Not checked\nNothing."))

    @Test
    fun `two options with a picture and a line, the rest of the report stays`() {
        val blocks = parseReport(report("A", "B"))
        assertEquals(listOf("A", "B"), options(report("A", "B")).map { it.name })
        assertEquals("B.png", options(report("A", "B"))[1].picture)
        assertEquals("The line of A.", options(report("A", "B"))[0].line.single().text)
        assertEquals(4, blocks.size) // title, options, heading, paragraph
    }

    @Test
    fun `four options`() = assertEquals(4, options(report("A", "B", "C", "D")).size)

    @Test
    fun `a broken part stays as it is written`() {
        for (text in listOf(
            report("A"),
            report("A", "B", "C", "D", "E"),
            report("A", "A"),
            "## Pick one\nA or B?\n",
            "## Pick one\n### A\nno picture\n" + option("B"),
        )) {
            assertEquals(text, emptyList<Option>(), options(text))
            assert(parseReport(text).isNotEmpty())
        }
    }
}

class PickTest {
    private fun step(doneAt: String, state: String = "done") = Step(
        "demo", "101", "t", 1, state, null, null, false, 0, 0, null, null, doneAt, null, emptyList(), null,
    )

    private fun message(text: String, result: String?) = Tap(
        "1", "message", "demo", "101", null, java.time.OffsetDateTime.parse("2026-12-23T10:00:00+01:00"), result, text = text,
    )

    private val kept = keptPick(step("a"), "A")

    @Test
    fun `a pick stays, unless the laptop refused it`() {
        assertEquals(null, picked(step("a"), "", emptyList()))
        assertEquals("A", picked(step("a"), kept, emptyList()))
        assertEquals("A", picked(step("a"), kept, listOf(message(pickText("A"), "done"))))
        assertEquals(null, picked(step("a"), kept, listOf(message(pickText("A"), "refused"))))
    }

    @Test
    fun `it stands while the step runs again, and a new result asks again`() {
        assertEquals("A", picked(step("b", "doing"), kept, emptyList()))
        assertEquals(null, picked(step("b"), kept, emptyList()))
    }
}

class CheckedStepsTest {
    private val tap = Tap(
        "1", "checked_steps", "demo", null, null, java.time.OffsetDateTime.parse("2026-12-23T10:00:00+01:00"),
        steps = listOf("102", "103"),
    )

    @Test
    fun `it is on its way for each of its steps, and only for them`() {
        assertEquals(tap, listOf(tap).waitingFor("demo", "103", 1))
        assertEquals(null, listOf(tap).waitingFor("demo", "104", 1))
        assertEquals(null, listOf(tap).waitingFor("demo", null, 1))
    }
}
