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

private val steps =
    parseState(File(fixtures, "state.json").readText()).projects.flatMap { it.groups }.flatMap { it.steps }

class ChatFileTest {
    private val text = File(fixtures, "chats/notes/301.json").readText()

    @Test
    fun `the example chat is read, oldest first`() {
        val chat = parseChat(text)!!
        assertEquals(true, chat.cut)
        assertEquals(listOf("work", "claude", "me", "work", "claude", "me"), chat.messages.map { it.from })
        assertNull(chat.messages[0].at)
        assertEquals("20261222T133110Z-c4d5e6f7", chat.messages[2].action)
    }

    @Test
    fun `a chat the laptop could not read is read, with the reason in it`() {
        val chat = parseChat(File(fixtures, "chats/robot-arm/12.json").readText())!!
        assertEquals(false, chat.readable)
        assertTrue(chat.messages.isEmpty())
    }

    @Test
    fun `a newer or broken chat is not read`() {
        assertNull(parseChat(text.replace("\"version\": 1", "\"version\": 2")))
        assertNull(parseChat(text.take(80)))
        assertNull(chatFile(File("/v"), "..", "301"))
        assertNull(chatFile(File("/v"), "notes", "a/b"))
    }

    @Test
    fun `a running step has its checklist and its chat`() {
        val step = steps.first { it.key == "notes/301" }
        assertEquals(listOf("done", "done", "doing"), step.checklist.map { it.state })
        assertEquals("phone/chats/notes/301.json", step.chat)
    }
}

class MessageTest {
    @Test
    fun `a chat the laptop made but did not send says so`() {
        val at = OffsetDateTime.parse("2026-12-22T12:00:00+01:00")
        fun tap(result: String?) = Tap("20261222T110000Z-0000000a", "new_chat", "demo", null, null, at, result = result)
        assertEquals("The laptop has not sent this chat yet.", missingTalk(tap("done")))
        // On its way or refused: the message itself says it.
        assertNull(missingTalk(tap(null)))
        assertNull(missingTalk(tap("refused")))
        assertEquals("This chat is not on this phone any more. It is on the laptop.", missingTalk(null))
    }

    @get:Rule val temp = TemporaryFolder()

    private val vault by lazy { temp.newFolder("Hub") }
    private val outbox by lazy { Outbox(temp.newFolder("outbox")) }
    private val key = JSONObject(File(fixtures, "key.json").readText()).getString("key")
    private val now = OffsetDateTime.parse("2026-12-22T14:32:05+01:00")
    private val zone = ZoneOffset.ofHours(1)

    private fun say(text: String, after: Long = 0) = outbox.send(
        vault, key, "message", linkedMapOf("project" to "notes", "step" to "301", "text" to text),
        now.plusSeconds(after),
    )!!

    private fun states(at: OffsetDateTime = now) = ownMessages(null, outbox.all(), "notes/301")
        .map { messageState(it, at, zone) }

    @Test
    fun `a message waits, the laptop has it, Claude gets it`() {
        val tap = say("one")
        assertEquals("one", outbox.all().single().text)
        assertEquals(listOf("Waiting for the laptop"), states())
        outbox.update(vault, mapOf(tap.id to Ack("waiting", "Claude waits for a permission on the laptop", now)), now)
        assertEquals(listOf("The laptop has it. Claude waits for a permission on the laptop"), states())
        outbox.update(vault, mapOf(tap.id to Ack("waiting", null, now)), now)
        assertEquals(listOf("The laptop has it"), states())
        // The laptop has it: it is not lost, however long Claude takes.
        outbox.update(vault, mapOf(tap.id to Ack("waiting", null, now)), now.plusDays(8))
        assertEquals(listOf("The laptop has it"), states())
        outbox.update(vault, mapOf(tap.id to Ack("done", null, now.plusMinutes(1))), now.plusMinutes(2))
        assertEquals(listOf("Claude got it, 14:33"), states())
        assertEquals(listOf("Claude got it, 22 Dec, 14:33"), states(now.plusDays(1)))
    }

    @Test
    fun `a message with pictures says so until the laptop has it`() {
        val now = OffsetDateTime.parse("2026-12-24T10:00:00Z")
        val tap = Tap("20261224T100000Z-0000000a", "message", "demo", "103", null, now, pictures = 2)
        assertEquals("The pictures go to the laptop", messageState(tap, now, ZoneOffset.UTC))
        val waits = tap.copy(result = "waiting", reason = "its pictures are not on the laptop yet")
        assertEquals("The laptop has it. Its pictures are not on the laptop yet", messageState(waits, now, ZoneOffset.UTC))
        assertEquals(2, chatLines(null, listOf(tap), now, ZoneOffset.UTC).single().said.pictures)
    }

    @Test
    fun `the chat file says how many pictures came with a message`() {
        fun said(more: String) = parseChat(
            """{"version":1,"readable":true,"cut":false,"why":null,"messages":[{"from":"me","at":null,"text":"","action":null$more}]}""",
        )!!.messages.single().pictures
        assertEquals(3, said(""","pictures":3"""))
        assertEquals(0, said(""))
    }

    @Test
    fun `a refused one says why`() {
        val tap = say("one")
        outbox.update(vault, mapOf(tap.id to Ack("refused", "step 301 is approved", now)), now)
        assertEquals(listOf("Not sent: step 301 is approved"), states())
    }

    @Test
    fun `several wait, in the order they were written`() {
        val first = say("one")
        say("two", after = 1)
        say("three", after = 2)
        assertEquals(listOf("one", "two", "three"), ownMessages(null, outbox.all(), "notes/301").map { it.text })
        assertEquals(emptyList<Tap>(), ownMessages(null, outbox.all(), "notes/302"))
        // What the chat file has is not shown twice.
        val chat = Chat(true, false, listOf(Said("me", now, "one", first.id)))
        assertEquals(listOf("two", "three"), ownMessages(chat, outbox.all(), "notes/301").map { it.text })
    }

    @Test
    fun `a message decides nothing`() {
        say("one")
        assertNull(outbox.all().waitingFor("notes", "301", 3))
        val checked = linkedMapOf<String, Any?>("project" to "notes", "step" to "301", "done_at" to null)
        assertTrue(outbox.send(vault, key, "checked", checked, now) != null)
        assertEquals(2, outbox.all().size)
    }
}

class ChatLinesTest {
    private val chat = parseChat(File(fixtures, "chats/notes/301.json").readText())!!
    private val now = OffsetDateTime.parse("2026-12-22T14:35:00+01:00")
    private val zone = ZoneOffset.ofHours(1)

    private fun tap(id: String, text: String) =
        Tap(id, "message", "notes", "301", null, now, text = text)

    @Test
    fun `the file's messages come first, then what still waits`() {
        val lines = chatLines(chat, listOf(tap("z", "Skip the export")), now, zone)
        assertEquals("Skip the export", lines.last().said.text)
        assertEquals("Waiting for the laptop", lines.last().state)
        assertEquals("Claude got it, 14:32", lines[2].state)
        assertEquals("14:29", lines[1].state)
    }

    @Test
    fun `keys stay when older messages drop out and when work counts on`() {
        val keys = chatLines(chat, emptyList(), now, zone).map { it.key }
        assertEquals(keys.size, keys.toSet().size)
        val later = Chat(true, true, chat.messages.drop(1).map { if (it.from == "work") it.copy(text = "9 commands") else it })
        assertEquals(keys.drop(1), chatLines(later, emptyList(), now, zone).map { it.key })
        val twice = Chat(true, false, listOf(chat.messages[5], chat.messages[5]))
        assertEquals(2, chatLines(twice, emptyList(), now, zone).map { it.key }.toSet().size)
    }

    @Test
    fun `a picture in a message is only its words`() {
        assertEquals(listOf(Block.Para(listOf(Span("The list")))), chatBlocks("![The list](1.png)"))
    }
}

class NoChatTest {
    private val now = OffsetDateTime.parse("2026-12-22T14:35:00+01:00")
    private val zone = ZoneOffset.ofHours(1)

    private fun step(run: String? = null, chat: String? = null, state: String = "doing", doneAt: String? = null) = Step(
        "demo", "1", "t", 1, state, run, run?.let { now.minusMinutes(37) }, false, 0, 0, null, null, doneAt, null,
        emptyList(), chat,
    )

    private fun need(kind: String) = Need(kind, "demo", "1", 1, "Log in", now, null)

    private fun note(step: Step?, chat: Chat? = null, there: Boolean = false, vararg needs: Need) =
        chatNote(step, chat, there, chat?.messages.isNullOrEmpty(), needs.toList(), now, zone)

    @Test
    fun `each missing chat has its own reason`() {
        assertEquals("This step is approved. Its chat is gone.", note(null))
        assertEquals(
            "This chat is not on this phone. The laptop has it since 13:58. Syncthing did not bring it here.",
            note(step("running", "c.json")),
        )
        assertTrue(note(step(chat = "c.json", state = "done", doneAt = "2026-12-21T09:00:00+01:00"))!!.contains("since 21 Dec, 09:00"))
        assertTrue(note(step(chat = "c.json"))!!.contains("The laptop has it. Syncthing"))
        assertTrue(note(step(), there = true)!!.contains("cannot read the chat file"))
        assertTrue(note(step("running"))!!.contains("started at 13:58"))
        assertTrue(note(step("gone"))!!.contains("was stopped"))
        assertTrue(note(step("asks"), needs = arrayOf(need("permission")))!!.contains("on the laptop"))
        assertTrue(note(step("running"), needs = arrayOf(need("account")))!!.contains("cannot start"))
        assertTrue(note(step(state = "todo"))!!.contains("did not start"))
        assertTrue(note(step(state = "done"))!!.contains("A message starts Claude"))
    }

    @Test
    fun `a chat the laptop could not read says the laptop's reason`() {
        assertEquals("Trust the folder", note(step(), Chat(false, false, emptyList(), "Trust the folder"), true))
        assertEquals("The laptop could not read this chat.", note(step(), Chat(false, false, emptyList()), true))
        assertEquals("No messages yet.", note(step(), Chat(true, false, emptyList()), true))
    }

    @Test
    fun `why is read from the file`() {
        val chat = parseChat(File(fixtures, "chats/robot-arm/12.json").readText())!!
        assertEquals(JSONObject(File(fixtures, "chats/robot-arm/12.json").readText()).getString("why"), chat.why)
    }
}

class ChatAsksTest {
    private val notes = parseState(File(fixtures, "state.json").readText()).projects.first { it.id == "notes" }
    private val question = notes.needs.mapNotNull { it.question }.first()

    private fun asks(taps: List<Tap> = emptyList(), project: Project = notes) =
        chatAsks(project, question.step, taps, Link.READY)

    private fun answer(result: String?) = Tap(
        "a", "answer", question.project, question.step, null, OffsetDateTime.parse("2026-12-22T14:35:00+01:00"),
        question = question.text, text = "Yes", result = result, reason = "it changed",
    )

    @Test
    fun `the question of the step stands in its chat, without a button to the chat`() {
        val asked = asks().filterIsInstance<Strip.Ask>()
        assertTrue(asked.any { it.question.text == question.text })
        assertTrue(asked.none { it.chat })
        assertTrue(chatAsks(notes, "999", emptyList(), Link.READY).isEmpty())
    }

    @Test
    fun `a question answered on the project page waits here too`() {
        val taps = listOf(answer(null))
        assertEquals(taps.single(), taps.answerTo(asks(taps).filterIsInstance<Strip.Ask>().first { it.question.text == question.text }.question))
    }

    @Test
    fun `a question answered at the laptop goes, and a refused answer to it is said`() {
        val gone = Project(
            notes.id, notes.name, notes.short, notes.color, notes.icon, notes.state, notes.sprint, notes.hoursLeft,
            notes.mails, notes.done, notes.needs.filter { it.question == null }, notes.groups, notes.bulk,
        )
        assertTrue(asks(project = gone).none { it is Strip.Ask })
        assertEquals(1, asks(listOf(answer("refused")), gone).filterIsInstance<Strip.Told>().size)
    }
}

class SayTest {
    @Test
    fun `only a finished step says that a message starts Claude again`() {
        val step = steps.first { it.run != null }
        assertNull(saysAgain(step))
        fun of(state: String) =
            Step("demo", "1", "t", 1, state, null, null, false, 0, 0, null, null, null, null, emptyList(), null)
        assertTrue(saysAgain(of("done"))!!.contains("starts Claude again"))
        assertNull(saysAgain(of("changes")))
    }
}
