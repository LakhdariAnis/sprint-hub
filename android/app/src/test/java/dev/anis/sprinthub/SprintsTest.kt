package dev.anis.sprinthub

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class SprintsTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private val example = File(System.getProperty("fixtures")!!, "reports/robot-arm.json").readText()

    private fun load(project: String) = loadOld(tmp.root, project)

    @Test
    fun `the approved steps with a report, newest first`() {
        File(tmp.root, "phone/reports").mkdirs()
        val file = File(tmp.root, "phone/reports/robot-arm.json")
        file.writeText(example)
        assertEquals(listOf("03" to 0, "02" to 0, "01" to 0), load("robot-arm")?.map { it.step to it.sprint })
        for (bad in listOf("{", example.replace("\"version\": 1", "\"version\": 2"))) {
            file.writeText(bad)
            assertNull(load("robot-arm"))
        }
    }

    @Test
    fun `a project without the file, or with a strange id, has none`() {
        assertEquals(emptyList<Old>(), load("demo"))
        for (id in listOf("", "..", "../x")) assertEquals(emptyList<Old>(), load(id))
    }

    @Test
    fun `a report that Syncthing did not bring is said to be missing`() {
        val folder = reportFolder(tmp.root, "robot-arm", "03")!!
        assertNull(loadReport(folder))
        assertEquals("This report is not on this phone yet. It appears when Syncthing brings it.", missingText(false))
        File(folder.apply { mkdirs() }, "report.md").writeText("# 03 — Talk to the board")
        assertEquals(1, loadReport(folder)?.size)
    }

    @Test
    fun `an empty list is no old reports`() {
        File(tmp.root, "phone/reports").mkdirs()
        File(tmp.root, "phone/reports/demo.json").writeText("""{"version": 1, "project": "demo", "reports": []}""")
        assertEquals(emptyList<Old>(), load("demo"))
    }

    private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
    private fun project(id: String) = state.projects.single { it.id == id }

    @Test
    fun `the sprint he works on, then what comes later, then the finished ones`() {
        val notes = project("notes")
        assertEquals(listOf("First version", "Better pages"), notes.rows.take(2).map { it.goal })
        val got = panels(notes, emptyList())
        assertEquals(listOf(3 to When.NOW, 4 to When.LATER, 5 to When.LATER, 2 to When.DONE, 1 to When.DONE), got.map { it.sprint to it.time })
        // A later one with no step file is there, and empty.
        assertNull(got[2].group)
        assertEquals("later", panelEnd(got[2], notes, emptyList()))
        assertEquals("1 to read, ${hoursText(notes.hoursLeft!!)}", panelEnd(got[0], notes, emptyList()))
        assertEquals("done", panelEnd(got.last(), notes, emptyList()))
    }

    @Test
    fun `old reports stand in their sprints, oldest step first`() {
        val arm = project("robot-arm")
        val got = panels(arm, load("nothing").orEmpty() + parseOld(example))
        val zero = got.single { it.sprint == 0 }
        assertEquals(When.DONE, zero.time)
        assertEquals(listOf("01", "02", "03"), zero.old.map { it.step })
        // Without the table too: an older laptop.
        val bare = Project("x", "x", "x", "m", null, "quiet", null, null, null, null, emptyList(), emptyList())
        assertEquals(listOf(0 to When.DONE), panels(bare, parseOld(example)).map { it.sprint to it.time })
        assertEquals(emptyList<Panel>(), panels(bare, emptyList()))
    }

    @Test
    fun `an earlier sprint with open steps stands among the earlier ones, and a step without a sprint comes later`() {
        fun group(sprint: Int?) = Group(sprint, false, null, 0, 0, emptyList(), "sprint", "main", null)
        val groups = listOf(group(12), group(13), group(null), group(14))
        val rows = (1..14).map { SprintRow(it, "goal $it", it < 12) }
        val many = Project("x", "x", "x", "m", null, "quiet", 13, null, null, null, emptyList(), groups, rows = rows)
        val got = panels(many, emptyList())
        assertEquals(listOf(13, 14, null, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1), got.map { it.sprint })
        assertEquals(When.OPEN, got[3].time)
        assertEquals(true, opensByItself(got[0], many, emptyList()))
        assertEquals(false, opensByItself(got[1], many, emptyList()))
    }

    @Test
    fun `the order he asked for`() {
        val rows = (7..18).map { SprintRow(it, "goal $it", it < 16) }
        val open = listOf(11, 15).map { Group(it, false, null, 0, 0, emptyList(), "sprint", "main", null) }
        val his = Project("x", "x", "x", "m", null, "quiet", 16, null, null, null, emptyList(), open, rows = rows)
        assertEquals(listOf(16, 17, 18, 15, 14, 13, 12, 11, 10, 9, 8, 7), panels(his, emptyList()).map { it.sprint })
    }
}
