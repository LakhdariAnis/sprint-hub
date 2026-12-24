package dev.anis.sprinthub

import java.io.File
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
private fun project(id: String) = state.projects.single { it.id == id }

class ListPageTest {
    private val tabs = Tabs(listOf("demo", "notes"), "notes")

    @Test
    fun `a tile says what waits, else what runs, else what is left`() {
        fun line(id: String) = tiles(state.projects, emptyList(), Link.READY).single { it.project.id == id }.line
        assertTrue(line("demo").startsWith("104 wants to run a command"))
        // Nothing of notes is left to answer: the run that waits for room.
        assertEquals("303 waits for RAM", tiles(listOf(quiet("notes", project("notes").bulk)), emptyList(), Link.READY).single().line)
        val runs = quiet("a", groups = listOf(group(step("301", "running"))))
        assertEquals("301 running", tiles(listOf(runs), emptyList(), Link.READY).single().line)
        val gone = quiet("b", groups = listOf(group(step("302", "gone"))))
        assertEquals(Busy.QUIET, tiles(listOf(gone), emptyList(), Link.READY).single().busy)
    }

    @Test
    fun `who needs him first, then who runs, then the others, the resting last, also without a sprint`() {
        val rests = quiet("rests")
        val idle = quiet("idle", groups = listOf(group(step("301", null), sprint = null)))
        val runs = quiet("runs", groups = listOf(group(step("302", "asks"))))
        val got = tiles(listOf(rests, idle, runs, project("demo")), emptyList(), Link.READY)
        assertEquals(listOf("demo", "runs", "idle", "rests"), got.map { it.project.id })
        assertEquals(listOf(Busy.NEEDS, Busy.RUNS, Busy.QUIET, Busy.RESTS), got.map { it.busy })
        assertEquals("No sprint now", got.last().line)
        assertEquals("1 project needs you", needText(got.count { it.busy == Busy.NEEDS }))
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
    fun `a project closes the + page, and the plan opens over it`() {
        val list = places(emptyList(), tabs).goTo(LIST)
        assertEquals(listOf("project:notes", "project:demo"), list.goTo("project:demo"))
        assertEquals(listOf("project:notes", LIST, DAY), list.goTo(DAY))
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

private fun step(id: String, run: String?) =
    Step("x", id, "T", 3, "doing", run, null, false, 0, 0, null, null, null, null, emptyList(), null)

private fun group(vararg steps: Step, sprint: Int? = 3) =
    Group(sprint, false, null, 0, 0, steps.toList(), "sprint", "main", null)

private fun quiet(id: String, bulk: List<Bulk> = emptyList(), groups: List<Group> = emptyList()) =
    Project(id, id, id.take(2), "m", null, "quiet", null, null, null, null, emptyList(), groups, bulk)
