package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The same example files as hubd's tests. */
private val fixtures = File(System.getProperty("fixtures")!!)
private val example = File(fixtures, "state.json").readText()

private fun changed(change: JSONObject.() -> Unit) = JSONObject(example).apply(change).toString()

private fun troubleOf(text: String) = assertThrows(TroubleException::class.java) { parseState(text) }.trouble

class StateTest {
    @Test
    fun `the example file gives its projects`() {
        val state = parseState(example)
        assertEquals(OffsetDateTime.parse("2026-12-22T14:35:10+01:00"), state.writtenAt)
        assertEquals(listOf("demo", "Internship", "notes", "robot arm"), state.projects.map { it.name })
        assertEquals(listOf("de", "in", "no", "ra"), state.projects.map { it.short })
        assertEquals(listOf("needs you", "needs you", "running", "quiet"), state.projects.map { it.state })
        assertEquals(listOf(0.75f, null, 0.25f, 0.5f), state.projects.map { it.done })
        assertEquals(
            listOf("sprint 1, 3 h left", "3 mails to check", "sprint 3, 5 h left", "sprint 2, 8.5 h left"),
            state.projects.map(::leftText),
        )
    }

    @Test
    fun `an empty state is no trouble`() {
        assertTrue(parseState(File(fixtures, "state-empty.json").readText()).projects.isEmpty())
    }

    @Test
    fun `a file that is not a state is broken`() {
        val bad = listOf(
            "", "{", "[]", "null", example.take(example.length / 2),
            changed { remove("version") },
            changed { remove("projects") },
            changed { put("written_at", "yesterday") },
            changed { getJSONArray("projects").getJSONObject(0).remove("hours_left") },
            changed { getJSONArray("projects").put(0, "demo") },
        )
        for (text in bad) assertEquals(text.take(60), Trouble.BROKEN, troubleOf(text))
    }

    @Test
    fun `a newer version is said as such, whatever else is in it`() {
        assertEquals(Trouble.NEWER, troubleOf("""{"version": 2}"""))
        assertEquals(Trouble.NEWER, troubleOf(changed { put("version", 2) }))
    }

    @Test
    fun `the laptop is old after 10 minutes`() {
        val written = OffsetDateTime.parse("2026-12-22T14:35:10+01:00")
        fun after(seconds: Long) = seenText(written, written.plusSeconds(seconds))
        assertEquals("Laptop seen just now", after(-30))
        assertEquals("Laptop seen just now", after(59))
        assertEquals("Laptop seen 9 min ago", after(599))
        assertEquals("Laptop not seen for 10 min, this can be old", after(600))
        assertEquals("Laptop not seen for 23 h, this can be old", after(86_399))
        assertEquals("Laptop not seen for 1 day, this can be old", after(86_400))
        assertFalse(isOld(written, OffsetDateTime.parse("2026-12-22T13:36:00Z")))
    }
}

class VaultTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private val hub by lazy { File(tmp.root, "Hub") }
    private val vault by lazy { Vault(hub, File(tmp.root, "copy.json")) }

    private fun write(text: String) {
        vault.phone.mkdirs()
        File(vault.phone, "state.json").writeText(text)
    }

    @Test
    fun `nothing there yet`() {
        assertNull(vault.last().state)
        assertEquals(Trouble.NO_FOLDER, vault.read().trouble)
        hub.mkdirs()
        assertEquals(Trouble.NO_FILE, vault.read().trouble)
        assertNull(vault.read().state)
    }

    @Test
    fun `the last good state stays when the file goes bad`() {
        write(example)
        assertNull(vault.read().trouble)
        assertEquals(4, vault.last().state!!.projects.size)

        for ((text, trouble) in listOf("{" to Trouble.BROKEN, """{"version": 2}""" to Trouble.NEWER)) {
            write(text)
            val seen = vault.read()
            assertEquals(trouble, seen.trouble)
            assertEquals(4, seen.state!!.projects.size)
        }
        hub.deleteRecursively()
        assertEquals(Trouble.NO_FOLDER, vault.read().trouble)
        assertEquals(4, vault.last().state!!.projects.size)
        vault.forget()
        assertNull(vault.last().state)
    }

    @Test
    fun `a picked folder becomes a path`() {
        val primary = File("/storage/emulated/0")
        assertEquals("/storage/emulated/0/Hub", pickedFolder("primary:Hub", primary)!!.path)
        assertEquals("/storage/emulated/0/a/b", pickedFolder("primary:a/b", primary)!!.path)
        assertEquals("/storage/emulated/0", pickedFolder("primary:", primary)!!.path)
        assertEquals("/storage/emulated/0/Documents/Hub", pickedFolder("home:Hub", primary)!!.path)
        assertEquals("/storage/1A2B-3C4D/Hub", pickedFolder("1A2B-3C4D:Hub", primary)!!.path)
        assertNull(pickedFolder("something", primary))
    }
}
