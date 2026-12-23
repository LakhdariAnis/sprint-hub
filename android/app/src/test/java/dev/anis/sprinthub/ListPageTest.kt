package dev.anis.sprinthub

import java.io.File
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
private fun project(id: String) = state.projects.single { it.id == id }

class ListPageTest {
    private val tabs = Tabs(listOf("demo", "notes"), "notes")

    @Test
    fun `a project says what waits, else what is left`() {
        val lines = waiting(state.projects, emptyList(), Link.READY)
        assertEquals("104 wants to run a command", listLine(project("demo"), lines))
        // Claude waits for him there: that comes before the run that waits for room.
        assertEquals("302 asks you", listLine(project("notes"), lines.filter { it.project == "notes" && it.text == "302 asks you" }))
        assertEquals("303 waits for RAM", listLine(project("notes"), emptyList()))
        // Something to read does not: it is in *Needs you* above.
        val read = listOf(Waiting("notes", false, "301 is done, to read", "", null))
        assertEquals("303 waits for RAM", listLine(project("notes"), read))
    }

    @Test
    fun `the plan row counts its projects and the late deadlines`() {
        val day = state.plan.last().date
        val lanes = state.plan.last().lanes.size
        assertEquals(count(lanes, "project"), planText(state, day, LocalDate.of(2026, 1, 1)))
        assertEquals("nothing planned", planText(state, day.plusDays(9), LocalDate.of(2026, 1, 1)))
        val late = state.deadlines.size
        assertEquals("nothing planned, ${count(late, "deadline")} late", planText(state, day.plusDays(9), LocalDate.of(2030, 1, 1)))
    }

    @Test
    fun `a chat or a report from the list opens its tab, and back comes to the list`() {
        val list = places(emptyList(), tabs).goTo(LIST)
        val next = list.goFromList("chat:robot-arm/21")
        assertEquals(listOf("project:notes", "project:robot-arm", LIST, "chat:robot-arm/21"), next)
        assertEquals("robot-arm", projectOf(next))
        // A project closes the list.
        assertEquals(listOf("project:notes", "project:demo"), list.goFromList("project:demo"))
        assertEquals(listOf("project:notes", LIST, DAY), list.goFromList(DAY))
    }

    @Test
    fun `x takes the tab away, also the last one, and the list stays`() {
        val after = tabs.closed("notes")
        assertEquals(listOf("project:demo", LIST), places(listOf(LIST), after))
        val none = after.closed("demo")
        assertEquals(Tabs(emptyList(), null), none)
        assertEquals(listOf("project:", LIST), places(listOf(LIST), none))
        // Undo puts the tabs of before back.
        assertEquals(listOf("project:notes", LIST), places(listOf(LIST), tabs.shown(state.projects)))
    }
}
