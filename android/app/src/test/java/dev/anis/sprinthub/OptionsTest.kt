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
