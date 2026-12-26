package dev.anis.sprinthub

import java.io.File
import java.nio.file.Files
import java.time.OffsetDateTime
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FilesTest {
    private val fixtures = File(System.getProperty("fixtures")!!)
    private val example = parseFiles(File(fixtures, "files.json").readText())
    private val tmp = Files.createTempDirectory("files").toFile()
    private val vault = File(tmp, "Hub")
    private val cache = File(tmp, "cache")
    private val id = "0123456789abcdef"

    @After
    fun away() {
        tmp.deleteRecursively()
    }

    private fun made(name: String = "a.pdf", size: Long = 3, path: String? = "phone/files/$id", at: String = "2026-12-22T14:00:00+01:00") =
        Made("notes/301", name, size, OffsetDateTime.parse(at), path, if (path == null) "too big: only on the laptop" else null)

    private fun copy(text: String = "one", name: String = id) =
        File(vault, "phone/files/$name").apply { parentFile!!.mkdirs() }.also { it.writeText(text) }

    @Test
    fun `the example of the format`() {
        assertEquals(
            listOf("demo-full.mp4", "list.png", "report-for-client.pdf"),
            example.filter { it.of == "demo/103" }.map { it.name },
        )
        assertEquals(listOf("ideas.txt"), example.filter { it.of == "7d3f1c52-0b1e-4a57-9c1d-2f6f0e6a9b10" }.map { it.name })
        assertEquals("48.2 MB, too big: only on the laptop", madeText(example.first { it.path == null }, here = false))
    }

    @Test
    fun `a list it cannot read is empty`() {
        val text = File(fixtures, "files.json").readText()
        assertEquals(emptyList<Made>(), parseFiles(text.replace("\"version\": 1", "\"version\": 2")))
        assertEquals(emptyList<Made>(), parseFiles(text.take(300)))
        assertEquals(emptyList<Made>(), parseFiles(text.replace("2026-12-21T18", "soon")))
    }

    @Test
    fun `sizes as on the PC`() {
        assertEquals(
            listOf("640 B", "340 KB", "1.0 MB", "1.2 MB", "48.2 MB"),
            listOf(640L, 339_600, 999_600, 1_240_000, 48_200_000).map(::sizeText),
        )
    }

    @Test
    fun `only a whole copy in its own folder`() {
        assertNull(copyOf(vault, made()))
        assertEquals("3 B, on its way to this phone", madeText(made(), here = false))
        copy("on")
        assertNull(copyOf(vault, made()))
        copy()
        assertEquals(id, copyOf(vault, made())?.name)
        assertNull(copyOf(vault, made(path = null)))
        File(vault, "phone/state.json").writeText("one")
        assertNull(copyOf(vault, made(path = "phone/files/../state.json")))
        assertNull(copyOf(vault, made(path = "phone/state.json")))
        val secret = File(tmp, "secret").apply { writeText("one") }
        Files.createSymbolicLink(File(vault, "phone/files/link").toPath(), secret.toPath())
        assertNull(copyOf(vault, made(path = "phone/files/link")))
    }

    @Test
    fun `another app gets a copy with the real name, for a day`() {
        copy()
        val first = handOver(cache, vault, made("Bericht für Müller.pdf"))!!
        assertEquals("Bericht für Müller.pdf", first.name)
        assertEquals("one", first.readText())
        val second = handOver(cache, vault, made("Bericht für Müller.pdf"))!!
        assertNotEquals(first, second)
        assertTrue(first.exists())
        first.parentFile!!.setLastModified(System.currentTimeMillis() - 25 * 60 * 60 * 1000L)
        handOver(cache, vault, made())
        assertTrue(!first.exists() && second.exists())
        assertNull(handOver(cache, vault, made("../a.pdf")))
        assertNull(handOver(cache, vault, made("..")))
    }

    @Test
    fun `in a chat a file stands under the message before it`() {
        fun line(text: String, at: String?) = Line(text, Said("claude", at?.let(OffsetDateTime::parse), text, null), null)
        val lines = listOf(
            line("a", "2026-12-22T14:00:00+01:00"),
            line("b", null),
            line("c", "2026-12-22T13:30:00Z"), // 14:30 here
        )
        val files = listOf(
            made("late.pdf", at = "2026-12-22T15:00:00+01:00"),
            made("mid.pdf", at = "2026-12-22T14:10:00+01:00"),
            made("early.pdf", at = "2026-12-22T09:00:00+01:00"),
        )
        assertEquals(
            listOf("file early.pdf", "a", "file mid.pdf", "b", "c", "file late.pdf"),
            withFiles(lines, files).map { it.key },
        )
    }
}
