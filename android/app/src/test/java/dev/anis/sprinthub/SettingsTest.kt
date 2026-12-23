package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

class SettingsTest {
    private val theme = parseState(File(System.getProperty("fixtures")!!, "state.json").readText()).theme!!
        .replace("#2d353b", "#101010", ignoreCase = true)

    @Test
    fun `colours stay fixed when they do not follow the PC`() {
        assertEquals(Palette.FIRST["bg"], paletteFor(false, theme)["bg"])
        assertEquals(Palette.of(theme)!!["bg"], paletteFor(true, theme)["bg"])
        assertEquals(Palette.FIRST, paletteFor(true, null))
    }

    @Test
    fun `the laptop's row`() {
        val at = OffsetDateTime.parse("2026-12-22T14:00:00+01:00")
        assertEquals("Seen 1 min ago" to "paired", laptopRow(Link.READY, at, at.plusSeconds(70)))
        assertEquals("Not seen for 3 h" to "waits", laptopRow(Link.READY, at, at.plusHours(3)))
        assertEquals("Has a new code" to "only reads", laptopRow(Link.OTHER_KEY, at, at))
        assertEquals("Seen just now" to "not paired", laptopRow(Link.UNPAIRED, at, at))
        assertEquals("Not seen yet" to "only reads", laptopRow(Link.NOTHING_TO_ANSWER, null, at))
    }
}
