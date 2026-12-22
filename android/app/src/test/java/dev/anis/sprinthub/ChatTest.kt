package dev.anis.sprinthub

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private val fixtures = File(System.getProperty("fixtures")!!)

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
    fun `a newer or broken chat is not read`() {
        assertNull(parseChat(text.replace("\"version\": 1", "\"version\": 2")))
        assertNull(parseChat(text.take(80)))
        assertNull(chatFile(File("/v"), "..", "301"))
        assertNull(chatFile(File("/v"), "notes", "a/b"))
    }

    @Test
    fun `a running step has its checklist and its chat`() {
        val state = parseState(File(fixtures, "state.json").readText())
        val step = state.running.first { it.key == "notes/301" }
        assertEquals(listOf("done", "done", "doing"), step.checklist.map { it.state })
        assertEquals("phone/chats/notes/301.json", step.chat)
    }
}
