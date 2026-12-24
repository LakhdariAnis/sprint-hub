package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class TrayTest {
    @get:Rule val temp = TemporaryFolder()
    private val tray by lazy { Tray(temp.root) }
    private val field = "msg:demo/103"

    private fun put(to: String, text: String) = tray.add(to, text.toByteArray(), "jpg")
    private fun there(field: String) = tray.of(field).map { it.readText() }

    @Test
    fun `a field takes 4, in the order they were added`() {
        for (n in 1..4) assertTrue(put(field, "$n"))
        assertFalse(put(field, "5"))
        assertEquals(listOf("1", "2", "3", "4"), there(field))
        tray.drop(tray.of(field)[1])
        assertEquals(listOf("1", "3", "4"), there(field))
        assertEquals(setOf(field), tray.drafts().keys)
    }

    @Test
    fun `shared pictures move into a chat as far as there is room`() {
        for (n in 1..3) put(field, "$n")
        put("share", "a")
        put("share", "b")
        assertFalse(tray.move("share", field))
        assertEquals(listOf("1", "2", "3", "a"), there(field))
        assertEquals(emptyList<String>(), there("share"))
    }

    @Test
    fun `what was sent stays 30 days, by its tap`() {
        put(field, "1")
        put(field, "2")
        tray.wasSent(tray.of(field), "20261224T100000Z-0000000a")
        assertEquals(emptyMap<String, Any>(), tray.drafts())
        val sent = tray.sent()["20261224T100000Z-0000000a"]!!
        assertEquals(listOf("1", "2"), sent.map { it.readText() })
        tray.prune(sent[0].lastModified() + 29L * 86_400_000)
        assertEquals(1, tray.sent().size)
        tray.prune(sent[1].lastModified() + 30L * 86_400_000)
        assertEquals(0, tray.sent().size)
    }
}
