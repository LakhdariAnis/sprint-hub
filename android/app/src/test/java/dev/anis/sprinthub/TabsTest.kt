package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
private val projects = state.projects
private fun project(id: String) = projects.single { it.id == id }
private fun step(key: String) = projects.flatMap { it.groups }.flatMap { it.steps }.single { it.key == key }
private fun tap(action: String, project: String, step: String?, sprint: Int? = null, result: String? = null, question: String? = null) =
    Tap("1", action, project, step, sprint, OffsetDateTime.parse("2026-12-22T14:32:05+01:00"), result, question = question)

class TabsTest {
    @Test
    fun `the first start opens what needs him or runs`() {
        assertEquals(Tabs(listOf("demo", "internship", "notes"), "demo"), Tabs.first(projects))
        assertEquals(Tabs(listOf("robot-arm"), "robot-arm"), Tabs.first(listOf(project("robot-arm"))))
        assertEquals("notes", Tabs.first(listOf(project("robot-arm"), project("notes")))?.current)
        assertNull(Tabs.first(emptyList()))
    }

    @Test
    fun `what is kept comes back the same`() {
        for (tabs in listOf(Tabs(listOf("a b", "c"), "c"), Tabs(emptyList(), null), Tabs(listOf("x"), null))) {
            assertEquals(tabs, Tabs.of(tabs.text))
        }
    }

    @Test
    fun `the project used last opens, one that is gone gives way to the first tab`() {
        assertEquals("notes", Tabs(listOf("demo", "notes"), "notes").shown(projects).current)
        val gone = Tabs(listOf("old", "notes", "demo"), "old")
        assertEquals(Tabs(listOf("notes", "demo"), "notes"), gone.shown(projects))
        assertEquals(Tabs(emptyList(), null), Tabs(listOf("old"), "old").shown(projects))
        assertEquals(Tabs(emptyList(), null), gone.shown(emptyList()))
    }

    @Test
    fun `open and close`() {
        val tabs = Tabs(listOf("a", "b", "c"), "b")
        assertEquals(Tabs(listOf("a", "b", "c", "d"), "d"), tabs.opened("d"))
        assertEquals(Tabs(listOf("a", "b", "c"), "a"), tabs.opened("a"))
        assertEquals(Tabs(listOf("a", "c"), "c"), tabs.closed("b"))
        assertEquals(Tabs(listOf("a", "b"), "b"), tabs.closed("c"))
        assertEquals("b", tabs.opened("c").closed("c").current)
        assertEquals(Tabs(emptyList(), null), Tabs(listOf("a"), "a").closed("a"))
    }
}

class PlacesTest {
    private val tabs = Tabs(listOf("demo", "notes"), "notes")

    @Test
    fun `it starts on the project used last`() {
        assertEquals(listOf("project:notes"), places(emptyList(), tabs))
        assertEquals(listOf("project:"), places(emptyList(), Tabs(emptyList(), null)))
        assertNull(projectOf(listOf("project:", LIST)))
    }

    @Test
    fun `back goes to where he was`() {
        val been = places(emptyList(), tabs).goTo("report:notes/300").goTo("chat:notes/300")
        assertEquals(listOf("project:notes", "report:notes/300", "chat:notes/300"), places(been, tabs))
        assertEquals("notes", projectOf(been))
        // To the project before, not to the list he picked it in.
        assertEquals(listOf("project:notes", "project:demo"), listOf("project:notes", LIST).goTo("project:demo"))
        assertEquals(listOf("project:notes", LIST, DAY), listOf("project:notes", LIST).goTo(DAY))
        // There and back again: each place once.
        assertEquals(listOf("project:demo", "project:notes"), listOf("project:notes", "project:demo").goTo("project:notes"))
    }

    @Test
    fun `nothing of a closed or gone project is left behind`() {
        val been = listOf("project:old", "report:old/1", "project:notes", "chat:notes/301")
        assertEquals(listOf("project:notes", "chat:notes/301"), places(been, tabs))
        assertEquals(listOf("project:notes"), places(listOf("project:old", "report:old/1"), tabs))
    }

    @Test
    fun `a step opens what fits`() {
        assertEquals("step:notes/303", placeOf(step("notes/303")))
        assertEquals("chat:notes/301", placeOf(step("notes/301")))
        assertEquals("chat:demo/104", placeOf(step("demo/104")))
        assertEquals("report:demo/103", placeOf(step("demo/103")))
        assertEquals("report:notes/300", placeOf(step("notes/300"))) // without a report it is checked there
        val sentBack = step("notes/401")
        assertEquals(if (sentBack.chat != null) "chat:notes/401" else "step:notes/401", placeOf(sentBack))
    }
}

class DotTest {
    @Test
    fun `a project that waits for him has a dot`() {
        assertEquals(
            listOf(true, true, true, true), // robot-arm: a finished step to read
            projects.map { needsHim(it, emptyList(), Link.READY) },
        )
    }

    @Test
    fun `it goes when he has answered, also before the laptop has it`() {
        val arm = project("robot-arm")
        val read = arm.groups.flatMap { it.steps }.filter { toRead(it, emptyList()) }
        val sent = read.map { tap("checked", it.project, it.step) } + tap("approve_sprint", "robot-arm", null, 1)
        assertFalse(needsHim(arm, sent, Link.READY))
        assertTrue(needsHim(arm, sent.map { it.copy(result = "refused") }, Link.READY))
        // Sprint 1 can be approved.
        assertTrue(needsHim(arm, sent.dropLast(1), Link.READY))
        // A phone that only reads cannot approve.
        assertFalse(needsHim(arm, sent.dropLast(1), Link.UNPAIRED))
    }

    @Test
    fun `an answer that is on its way counts`() {
        val questions = project("notes").needs.mapNotNull { it.question }
        val only = with(project("notes")) {
            Project(id, name, short, color, icon, state, sprint, hoursLeft, mails, done, needs.filter { it.question != null }, emptyList())
        }
        val answers = questions.map { tap("answer", "notes", "302", question = it.text) }
        assertTrue(needsHim(only, answers.take(1), Link.READY))
        assertFalse(needsHim(only, answers, Link.READY))
    }
}
