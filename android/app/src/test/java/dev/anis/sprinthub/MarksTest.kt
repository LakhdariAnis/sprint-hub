package dev.anis.sprinthub

import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()

private fun step(id: String, state: String = "todo", run: String? = null, checked: Boolean = false, done: Int = 0, of: Int = 0) =
    Step("p", id, "t", 1, state, run, null, checked, done, of, null, null, null, null, emptyList(), null)

private fun group(total: Int?, vararg steps: Step) = Group(1, false, total, 0, 0, steps.toList(), "sprint", null, null)

class MarksTest {
    @Test
    fun `each state of a step has its mark and its words`() {
        assertEquals("[x]" to "checked", markOf(step("1", "done", checked = true)).let { it.text to it.words })
        assertEquals("[!]" to "to read", markOf(step("1", "done")).let { it.text to it.words })
        assertEquals("[>]" to "running", markOf(step("1", "doing", run = "running")).let { it.text to it.words })
        assertEquals("[>]" to "asks you", markOf(step("1", "doing", run = "asks")).let { it.text to it.words })
        assertEquals("[>]" to "terminal closed", markOf(step("1", "doing", run = "gone")).let { it.text to it.words })
        assertEquals("[~]" to "changes asked", markOf(step("1", "changes")).let { it.text to it.words })
        assertEquals("[ ]" to "to do", markOf(step("1")).let { it.text to it.words })
        assertEquals(Mark.WAITS, markOf(step("1", "a new state")))
    }

    @Test
    fun `the bar has one piece per step, approved ones first`() {
        val bar = pieces(group(5, step("104"), step("103", "doing", "running", done = 1, of = 3), step("102", "done")))
        assertEquals(
            listOf(
                Piece(Mark.CHECKED, 6, 6),
                Piece(Mark.CHECKED, 6, 6),
                Piece(Mark.READ, 6, 6),
                Piece(Mark.RUNS, 2, 6),
                Piece(Mark.WAITS, 0, 6),
            ),
            bar,
        )
    }

    @Test
    fun `a long sprint and an empty one fit too`() {
        val long = pieces(group(70, *Array(70) { step("%03d".format(it), if (it < 35) "done" else "todo") }))
        assertEquals(30, long.sumOf { it.cells })
        assertEquals(15, long.sumOf { it.full })
        assertTrue(pieces(group(null)).isEmpty())
        assertEquals(1, pieces(group(1, step("1"), step("2"))).first().cells / 15)
    }

    @Test
    fun `an icon is 9 rows of 9, all else is none`() {
        val icons = parseState(example).projects.map { pixels(it.icon) }
        assertTrue(icons.all { !it.isNullOrEmpty() })
        assertEquals(listOf(0 to 0, 8 to 8), pixels("1........|" + ".........|".repeat(7) + "........1"))
        assertNull(pixels(null))
        assertNull(pixels(""))
        assertNull(pixels("1........|" + ".........|".repeat(7) + "........x"))
        assertNull(pixels(".........|".repeat(8)))
    }

    @Test
    fun `a laptop without icons still gives its projects`() {
        val old = JSONObject(example)
        old.getJSONArray("projects").let { for (n in 0 until it.length()) it.getJSONObject(n).remove("icon") }
        assertEquals(listOf(null, null, null, null), parseState(old.toString()).projects.map { it.icon })
    }

    @Test
    fun `names of buttons are small, answers stay as they are`() {
        assertEquals("[\u00A0send answer\u00A0]", buttonText("Send answer", null, false))
        assertEquals("[\u00A0OK\u00A0]", buttonText("OK", null, false))
        assertEquals("[\u00A0Yes\u00A0]", buttonText("Yes", null, true))
        assertEquals("[x] checked", buttonText("Checked", "[x]", false))
        assertEquals("[\u00A0\u00A0]", buttonText("", null, false))
    }

    @Test
    fun `answers stand side by side only when they fit`() {
        assertTrue(sideBySide(listOf("Yes", "No"), 360f, 1f))
        assertFalse(sideBySide(listOf("Everything", "No"), 411f, 1f))
        assertFalse(sideBySide(listOf("drafts/", "old/"), 411f, 1.3f))
        assertTrue(sideBySide(listOf("drafts/", "old/"), 411f, 1f))
    }
}
