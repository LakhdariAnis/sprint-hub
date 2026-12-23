package dev.anis.sprinthub

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class OldReportsTest {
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
}
