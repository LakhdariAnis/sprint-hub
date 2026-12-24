package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MotionTest {
    @Test
    fun `every move takes 120 to 250 ms`() {
        for (time in listOf(Motion.PRESS, Motion.MESSAGE, Motion.PAGE, Motion.CHANGE)) assertTrue("$time", time in 120..250)
    }

    private val tabs = listOf("demo", "notes")

    private fun way(was: List<String>, now: List<String>) = pageWay(was, now, tabs)

    @Test
    fun `a page comes from the right and goes back to it`() {
        val home = listOf("project:notes")
        val report = home + "report:notes/301"
        assertEquals(1, way(home, report))
        assertEquals(-1, way(report, home))
        // A place that was further down and comes up again is a new page on top.
        assertEquals(1, way(home + "list" + "day", home + "day" + "list"))
    }

    @Test
    fun `a project comes from the side of its tab`() {
        assertEquals(1, way(listOf("project:demo"), listOf("project:demo", "project:notes")))
        assertEquals(-1, way(listOf("project:demo", "project:notes"), listOf("project:notes", "project:demo")))
        // Picked in the list: the list goes, the project comes.
        assertEquals(1, way(listOf("project:demo", "list"), listOf("project:demo", "project:notes")))
    }

    @Test
    fun `the first page stands there`() {
        assertEquals(0, way(emptyList(), listOf("project:demo")))
        assertEquals(0, way(listOf("project:"), listOf("project:demo")))
        assertEquals(0, way(listOf("project:demo"), listOf("project:demo")))
    }

    @Test
    fun `what was seen before is kept`() {
        val seen = LastSeen()
        assertNull(seen.swap("row:notes/301", Mark.RUNS))
        assertEquals(Mark.RUNS, seen.swap("row:notes/301", Mark.READ))
    }

    @Test
    fun `only the pieces that changed fill anew`() {
        val running = Piece(Mark.RUNS, 4, 10)
        val waits = Piece(Mark.WAITS, 0, 10)
        assertEquals(setOf(0), filling(listOf(running, waits), listOf(Piece(Mark.READ, 10, 10), waits)))
        assertEquals(emptySet<Int>(), filling(null, listOf(running)))
        assertEquals(emptySet<Int>(), filling(listOf(running), listOf(running, waits)))
    }

    @Test
    fun `a message that comes slides in once, those that were there do not`() {
        val fresh = Fresh()
        fresh.see(listOf("a", "b"))
        assertFalse(fresh.take("b"))
        fresh.see(listOf("a", "b", "c"))
        assertTrue(fresh.take("c"))
        assertFalse(fresh.take("c"))
        fresh.see(listOf("b", "c"))
        assertFalse(fresh.take("b"))
    }
}
