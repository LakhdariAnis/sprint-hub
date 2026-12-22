package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
private fun at(time: String) = OffsetDateTime.parse("2026-12-22T$time+01:00")

class PlanTest {
    @Test
    fun `until 05 00 the tab opens on today`() {
        assertEquals(0, opensOn(at("00:00:00")))
        assertEquals(0, opensOn(at("04:59:59")))
        assertEquals(1, opensOn(at("05:00:00")))
        assertEquals(1, opensOn(at("23:59:59")))
    }

    @Test
    fun `the plan of the day, then the projects that could join`() {
        val rows = planRows(state, state.plan[1], emptyList())
        assertEquals(listOf("demo", "notes", "robot-arm"), rows.map { it.project.id })
        assertEquals(listOf("104", "303", null), rows.map { it.lane?.goal })
        assertEquals(listOf(false, false, false), rows.map { it.waiting })
    }

    @Test
    fun `what was sent shows until the laptop answers, the newest wins`() {
        fun plan(id: String, project: String, mode: String, goal: String, date: String = "2026-12-23") =
            Tap(id, "plan", project, null, null, at("14:40:00"), date = date, mode = mode, goal = goal)
        val rows = planRows(
            state,
            state.plan[1],
            listOf(
                plan("1", "robot-arm", "with-me", "22"),
                plan("2", "robot-arm", "alone", "22"),
                plan("3", "notes", "alone", "301", date = "2026-12-22"),
            ),
        )
        assertEquals(Lane("robot-arm", "alone", "22", "Hold a position"), rows[2].lane)
        assertEquals("303", rows[1].lane?.goal) // that tap was for today
        assertEquals(listOf(false, false, true), rows.map { it.waiting })
    }
}
