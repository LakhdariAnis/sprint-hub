package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneOffset
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

private val fixtures = File(System.getProperty("fixtures")!!)

class TalkTest {
    @get:Rule val temp = TemporaryFolder()

    private val state = parseState(File(fixtures, "state.json").readText())
    private val vault by lazy { temp.newFolder("Hub") }
    private val outbox by lazy { Outbox(temp.newFolder("outbox")) }
    private val key = JSONObject(File(fixtures, "key.json").readText()).getString("key")
    private val now = OffsetDateTime.parse("2026-12-22T14:40:00+01:00")
    private val zone = ZoneOffset.ofHours(1)

    private fun start(text: String, project: String? = "notes", place: String? = null) =
        outbox.send(vault, key, "new_chat", newChatFields(project, place, MODEL, EFFORT, text), now)!!

    /** The laptop's chat for [tap]. */
    private fun opened(tap: Tap, file: String?) = Talk(
        "c-${tap.id}", "notes", null, "one", MODEL, EFFORT, now, "running", null, file, tap.id,
    )

    private fun rows(talks: List<Talk>) = talkRows(talks, outbox.all(), now, zone) { project, _ -> project == "notes" }

    @Test
    fun `the example chats and places are read`() {
        assertEquals(listOf("personal", "work"), state.places)
        assertEquals(3, state.chats.size)
        assertEquals("notes", state.chats.first().project)
        assertTrue(state.projects.first { it.id == "notes" }.newChat)
    }

    @Test
    fun `a new chat is there at once and becomes the real one when its file comes`() {
        val tap = start("one")
        val waiting = rows(emptyList()).single()
        assertEquals(tap.id to "Waiting for the laptop", waiting.key to waiting.under)
        assertEquals(listOf(tap.id), talkMessages(null, tap.id, null, outbox.all()).map { it.id })

        outbox.update(vault, mapOf(tap.id to Ack("done", null, now)), now)
        val talk = opened(tap, "phone/free-chats/x.json")
        // Its key stays good: the page that is open does not change under him.
        assertEquals(talk, talkOf(listOf(talk), tap.id))
        assertEquals(listOf(talk.chat), rows(listOf(talk)).map { it.key })
        assertEquals(1, talkMessages(talk, tap.id, null, outbox.all()).size)
        val file = Chat(true, false, listOf(Said("me", now, "one", tap.id)))
        assertTrue(talkMessages(talk, tap.id, file, outbox.all()).isEmpty())
    }

    @Test
    fun `a refused new chat says why and stays until he removes it`() {
        val tap = start("one")
        outbox.update(vault, mapOf(tap.id to Ack("refused", "no place x", now)), now.plusDays(1))
        assertEquals("Not sent: no place x", rows(emptyList()).single().under)
        outbox.drop(tap.id)
        assertTrue(rows(emptyList()).isEmpty())
    }

    @Test
    fun `two new chats at once stay apart`() {
        val one = start("one")
        val two = start("two")
        assertEquals(listOf("two", "one"), rows(emptyList()).map { it.title })
        assertEquals(listOf(two.id), talkMessages(null, two.id, null, outbox.all()).map { it.id })
        val talk = opened(one, null)
        assertEquals(listOf(two.id, talk.chat), rows(listOf(talk)).map { it.key })
        assertEquals(listOf(one.id), talkMessages(talk, talk.chat, null, outbox.all()).map { it.id })
    }

    @Test
    fun `a chat without a project is not on a project page`() {
        start("one", project = null, place = "personal")
        assertTrue(rows(emptyList()).isEmpty())
        assertNotNull(talkRows(emptyList(), outbox.all(), now, zone) { project, _ -> project == null }.single())
    }

    @Test
    fun `a stop goes once, a change of the model counts at once`() {
        fun stop() = outbox.send(vault, key, "stop_chat", linkedMapOf("chat" to "a"), now)
        assertNotNull(stop())
        assertNull(stop())
        val talk = Talk("a", null, "personal", "t", "sonnet", "medium", now, null, null, null, null)
        outbox.send(vault, key, "chat_model", linkedMapOf("chat" to "a", "model" to "opus", "effort" to "high"), now)
        assertEquals("opus" to "high", talkModel(talk, outbox.all()))
    }

    @Test
    fun `the place of last time, else the first`() {
        val all = wheres(state)
        assertEquals("personal", whereOf(all, "")?.name)
        assertEquals("notes", whereOf(all, "project:notes")?.project)
        assertEquals("personal", whereOf(all, "project:gone")?.name)
    }

    @Test
    fun `a chosen folder is a place and goes in the tap`() {
        assertEquals(listOf("~/Work/website", "~/Projects/demo"), state.folders)
        val one = whereOf(wheres(state, "~/Work/site"), "folder:~/Work/site")!!
        assertEquals("site", one.name)
        val fields = newChatFields(one.project, one.place, MODEL, EFFORT, "hi", one.folder)
        val tap = outbox.send(vault, key, "new_chat", fields, now)!!
        assertEquals("~/Work/site", tap.folder)
        assertEquals("", tap.project)
        assertNull(tap.place)
        // No folder: the field is not there at all.
        assertTrue("folder" !in newChatFields("notes", null, MODEL, EFFORT, "hi"))
    }

    @Test
    fun `a laptop without folders gets no folder`() {
        val json = JSONObject(File(fixtures, "state.json").readText()).apply { remove("folders") }
        val old = parseState(json.toString())
        assertNull(old.folders)
        assertEquals("personal", whereOf(wheres(old, "~/Work/site"), "folder:~/Work/site")?.name)
    }

    @Test
    fun `what is typed after the home is a path or nothing`() {
        assertEquals("~/Work/site", typedFolder(" Work/site/ "))
        assertEquals("~/Work", typedFolder("~/Work"))
        for (bad in listOf("", "  ", "/etc", "~", "~other")) assertNull(bad, typedFolder(bad))
    }

    @Test
    fun `a chat stays in the way back`() {
        val tabs = Tabs(listOf("notes"), "notes")
        assertEquals(listOf("project:notes", "talk:abc"), places(listOf("project:notes", "talk:abc"), tabs))
        val report = listOf("project:notes", "talk:abc", "$TALK_REPORT:abc")
        assertEquals(report, places(report, tabs))
    }

    @Test
    fun `a chat can have a report`() {
        assertEquals(listOf(true, false, false), state.chats.map { it.reportAt != null })
        assertEquals("report, 14:32", reportText(state.chats.first().reportAt!!, now, zone))
        assertEquals("report, 22 Dec, 14:32", reportText(state.chats.first().reportAt!!, now.plusDays(1), zone))
        // A laptop from before 1.0.0 does not have the field.
        val json = JSONObject(File(fixtures, "state.json").readText())
        json.getJSONArray("chats").let { all -> for (n in 0 until all.length()) all.getJSONObject(n).remove("report") }
        assertTrue(parseState(json.toString()).chats.all { it.reportAt == null })
    }

    @Test
    fun `the report of a chat has a folder of its own`() {
        val folder = talkReportFolder(vault, "abc")!!
        assertEquals(File(vault, "phone/chat-reports/abc"), folder)
        assertNull(loadReport(folder))
        folder.mkdirs()
        File(folder, "report.md").writeText("# Lists\n\n![One](1.png)\n")
        assertEquals(2, loadReport(folder)!!.size)
        for (bad in listOf("", ".", "..", "a/b")) assertNull(bad, talkReportFolder(vault, bad))
    }

    @Test
    fun `only the report of a running step is not finished`() {
        fun step(state: String, report: Report?) =
            Step("demo", "1", "t", 1, state, null, null, false, 0, 0, null, report, null, null, emptyList(), null)
        assertEquals("not finished", earlyText(step("doing", Report(0, 0))))
        assertNull(earlyText(step("doing", null)))
        assertNull(earlyText(step("done", Report(0, 0))))
        assertNull(earlyText(null))
    }
}
