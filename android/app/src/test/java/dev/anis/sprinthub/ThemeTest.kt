package dev.anis.sprinthub

import androidx.compose.ui.graphics.Color
import java.io.File
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()

private fun themed(change: JSONObject.() -> Unit): State =
    parseState(JSONObject(example).apply { getJSONObject("theme").change() }.toString())

class ThemeTest {
    @After
    fun back() {
        Ink.palette = Palette.FIRST
    }

    @Test
    fun `a theme arrives and everything wears it`() {
        val state = themed { getJSONObject("colors").put("bg", "#0d0b16").put("m", "#c48af0") }
        Ink.palette = Palette.of(state.theme)!!
        assertEquals(Color(0xFF0D0B16), Ink.bg)
        assertEquals(Color(0xFFC48AF0), projectColor("m"))
        assertFalse(Ink.palette.light)
    }

    @Test
    fun `the first colours are the ones of the example`() {
        val sent = Palette.of(parseState(example).theme)!!
        for (name in Palette.NAMES) assertEquals(name, sent[name], Palette.FIRST[name])
    }

    @Test
    fun `without a theme the state still opens`() {
        for (change in listOf<JSONObject.() -> Unit>({ put("theme", JSONObject.NULL) }, { remove("theme") }, { put("theme", 7) })) {
            val state = parseState(JSONObject(example).apply(change).toString())
            assertNull(state.theme)
            assertEquals(4, state.projects.size)
        }
        assertNull(Palette.of(null))
        assertNull(Palette.of("not json"))
    }

    @Test
    fun `half a theme is no theme`() {
        assertNull(themed { getJSONObject("colors").remove("fg") }.theme)
        assertNull(themed { getJSONObject("colors").put("fg", "red") }.theme)
        assertNull(themed { getJSONObject("colors").put("fg", "#fff") }.theme)
        assertNull(themed { put("mode", "blue") }.theme)
        assertNull(themed { remove("colors") }.theme)
        assertNotNull(themed { put("new field", 1) }.theme)
    }

    @Test
    fun `a light theme is light, and text on its colours can be read`() {
        val light = themed {
            put("mode", "light")
            // Catppuccin Latte, as hubd sends it.
            getJSONObject("colors").put("bg", "#eff1f5").put("dk", "#e1e3e6").put("dkr", "#d2d4d8").put("fg", "#4c4f69")
                .put("y", "#855f2c").put("g", "#33762c")
        }
        Ink.palette = Palette.of(light.theme)!!
        assertTrue(Ink.palette.light)
        for (color in listOf(Ink.yellow, Ink.green, Ink.text)) assertTrue(contrast(Ink.on(color), color) > 4.2f)
        Ink.palette = Palette.FIRST
        for (color in listOf(Ink.yellow, Ink.green, Ink.text)) assertTrue(contrast(Ink.on(color), color) > 4.2f)
    }
}
