package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneOffset
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

private val fixtures = File(System.getProperty("fixtures")!!)

class NewProjectTest {
    @get:Rule val temp = TemporaryFolder()

    private val projects = parseState(File(fixtures, "state.json").readText()).projects
    private val vault by lazy { temp.newFolder("Hub") }
    private val outbox by lazy { Outbox(temp.newFolder("outbox")) }
    private val key = JSONObject(File(fixtures, "key.json").readText()).getString("key")
    private val now = OffsetDateTime.parse("2026-12-22T14:40:00+01:00")

    private fun make(name: String) = outbox.send(vault, key, "new_project", newProjectFields(name, "work", " A house. "), now)!!

    // The same names are in test_new_project.py.
    @Test
    fun `the folder is the one hubd makes`() {
        val folders = mapOf(
            "Bird house!" to "bird-house",
            "Été 2027" to "ete-2027",
            "  Straße -- Nr. 5 " to "stra-e-nr-5",
            "ros2_car" to "ros2-car",
            "İzmir ﬁnal" to "izmir-final",
            "../x" to "x",
            "--help" to "help",
            "مشروع" to "",
            "..." to "",
            "" to "",
        )
        for ((name, folder) in folders) assertEquals(name, folder, folderName(name))
    }

    @Test
    fun `a name that cannot be is refused before it is sent`() {
        fun why(name: String) = nameProblem(name, projects, outbox.all())
        assertNull(why("Bird house!"))
        assertEquals("Give it a name first.", why("  "))
        assertTrue(why("../x")!!.startsWith("A name has no /"))
        assertTrue(why(" .x")!!.startsWith("A name does not start"))
        assertTrue(why("مشروع")!!.startsWith("Use at least one letter"))
        assertEquals("There is already a project notes. Take another name.", why("NOTES!"))
        val tap = make("Bird house")
        assertTrue(why("bird-house")!!.startsWith("This project is on its way"))
        outbox.update(vault, mapOf(tap.id to Ack("refused", "no disk space", now)), now)
        assertNull(why("bird-house"))
    }

    @Test
    fun `a name is one line of at most 60 characters`() {
        assertEquals("birdhouse", typedName("bird\nhouse\u200b"))
        assertEquals(60, typedName("x".repeat(80)).length)
    }

    @Test
    fun `a new project waits under its name, and its chat is there at once`() {
        fun rows() = newProjects(outbox.all(), now, ZoneOffset.ofHours(1))
        val tap = make(" Bird house ")
        assertEquals("Bird house" to "A house.", tap.name to tap.text)
        assertEquals("Bird house" to "Waiting for the laptop", rows().single().run { title to under })
        assertEquals(listOf(tap.id), talkMessages(null, tap.id, null, outbox.all()).map { it.id })
        // Not among the chats without a project.
        assertTrue(talkRows(emptyList(), outbox.all(), now, ZoneOffset.UTC) { project, _ -> project == null }.isEmpty())
        outbox.update(vault, mapOf(tap.id to Ack("done", null, now)), now)
        assertTrue(rows().isEmpty())
    }
}
