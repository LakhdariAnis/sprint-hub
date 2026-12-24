package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SharePartTest {
    @Test
    fun `only an address of another app's provider is read`() {
        val own = "dev.anis.sprinthub.camera"
        assertTrue(fromOutside("content", "media", own))
        assertFalse(fromOutside("file", null, own))
        assertFalse(fromOutside("content", own, own))
        assertFalse(fromOutside("content", "0@$own", own))
        assertFalse(fromOutside(null, "media", own))
    }

    @Test
    fun `a new chat comes first, then the chats the laptop has and the steps with a chat`() {
        val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())!!
        val all = targets(state, emptyList(), OffsetDateTime.parse("2026-12-22T14:40:00+01:00"), ZoneOffset.UTC)
        assertEquals("newchat", all.first().field)
        assertEquals(state.chats.size, all.count { it.field.startsWith("talk:") })
        val steps = state.projects.flatMap { p -> p.groups.flatMap { it.steps } }.filter { it.chat != null || it.run != null }
        assertEquals(steps.map { "msg:${it.key}" }, all.filter { it.field.startsWith("msg:") }.map { it.field })
    }
}
