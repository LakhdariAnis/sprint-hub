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

    @Test
    fun `take out, then undo`() {
        val day = state.plan[1]
        val held = setOf(takeOutKey("2026-12-23", "demo"))
        assertEquals(listOf("notes", "robot-arm"), planRows(state, day, emptyList(), held).map { it.project.id })
        assertEquals(listOf("demo", "notes", "robot-arm"), planRows(state, day, emptyList()).map { it.project.id })
    }

    @Test
    fun `taken out and sent, it can be added again`() {
        val out = Tap("1", "plan", "demo", null, null, at("14:40:00"), date = "2026-12-23", mode = "alone", goal = null)
        val rows = planRows(state, state.plan[1], listOf(out))
        assertEquals(listOf("notes", "demo", "robot-arm"), rows.map { it.project.id })
        assertEquals(null, rows[1].lane)
        assertEquals(true, rows[1].waiting)
    }

    @Test
    fun `a goal that is gone stays visible with its lane`() {
        val day = Day(state.plan[1].date, listOf(Lane("notes", "alone", "299", null)), state.plan[1].goals)
        val row = planRows(state, day, emptyList()).first()
        assertEquals(false, row.lane!!.goal in row.goals)
        assertEquals(listOf("301", "302", "303"), shownGoals(row.goals, row.lane.goal, false))
    }

    @Test
    fun `three goals, the chosen one too, all when unfolded`() {
        val goals = listOf("1", "2", "3", "4", "5")
        assertEquals(listOf("1", "2", "3"), shownGoals(goals, null, false))
        assertEquals(listOf("1", "2", "3", "5"), shownGoals(goals, "5", false))
        assertEquals(goals, shownGoals(goals, "5", true))
    }

    @Test
    fun `late, today and ahead`() {
        val today = java.time.LocalDate.parse("2026-12-22")
        assertEquals(
            listOf("2 days late", "1 day late", "today", "tomorrow", "in 3 days"),
            listOf(-2L, -1L, 0L, 1L, 3L).map { dueText(today.plusDays(it), today) },
        )
    }

    @Test
    fun `undo sends nothing, the others go after the wait or when the app is left`() {
        val later = mutableListOf<Runnable>()
        val sent = mutableListOf<String>()
        var waiting = emptySet<String>()
        val held = Held({ run, _ -> later += run }, { later -= it }) { waiting = it }
        for (key in listOf("a", "b", "c")) held.hold(key, 5_000) { sent += key }
        held.hold("a", 5_000) { sent += "twice" }
        held.undo("a")
        assertEquals(setOf("b", "c"), waiting)
        later.removeAt(0).run() // the wait of b is over
        held.flush()
        assertEquals(listOf("b", "c"), sent)
        assertEquals(emptySet<String>(), waiting)
        assertEquals(emptyList<Runnable>(), later)
    }
}
