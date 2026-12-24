package dev.anis.sprinthub

import org.junit.Assert.assertEquals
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
}
