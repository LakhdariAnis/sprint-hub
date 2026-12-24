package dev.anis.sprinthub

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import org.json.JSONException
import org.json.JSONObject

/** The colours of the PC. The names are those of `theme` in docs/phone-format.md. */
class Palette(val light: Boolean, private val colors: Map<String, Color>) {
    operator fun get(name: String): Color = colors.getValue(name)

    companion object {
        val NAMES = listOf(
            "bg", "dk", "dkr", "lt", "sel", "mu", "fg", "fg2", "fg3", "ac", "r", "y", "o", "g", "c", "b", "m",
        )
        private val HEX = Regex("#[0-9a-fA-F]{6}")

        /** Null when a colour is missing or broken: half a theme can be unreadable. */
        fun of(text: String?): Palette? = try {
            val root = JSONObject(text ?: return null)
            val colors = root.getJSONObject("colors")
            Palette(
                when (root.getString("mode")) {
                    "light" -> true
                    "dark" -> false
                    else -> return null
                },
                NAMES.associateWith {
                    val hex = colors.getString(it)
                    if (!HEX.matches(hex)) return null
                    Color(0xFF000000 or hex.drop(1).toLong(16))
                },
            )
        } catch (_: JSONException) {
            null
        }

        /** Until the PC has sent its own. */
        val FIRST = Palette(
            false,
            NAMES.zip(
                listOf(
                    0xFF2D353B, 0xFF21272C, 0xFF181D20, 0xFF343F44, 0xFF3D484D, 0xFF475258, 0xFFD3C6AA, 0xFF9DA9A0,
                    0xFF4F585E, 0xFF7FBBB3, 0xFFE67E80, 0xFFDBBC7F, 0xFFE09D7F, 0xFFA7C080, 0xFF83C092, 0xFF7FBBB3,
                    0xFFD699B6,
                ).map { Color(it) },
            ).toMap(),
        )
    }
}

/** What the app is drawn in: those of the PC, or its own when [follow] is off or the PC sent none. */
fun paletteFor(follow: Boolean, theme: String?): Palette = Palette.of(theme.takeIf { follow }) ?: Palette.FIRST

/** The colours everything is drawn in. Who reads one is drawn again when [palette] changes. */
object Ink {
    var palette by mutableStateOf(Palette.FIRST)

    val bg get() = palette["bg"]
    val dark get() = palette["dk"]
    val darker get() = palette["dkr"]
    val light get() = palette["lt"]
    val line get() = palette["sel"]
    val edge get() = palette["mu"]
    val text get() = palette["fg"]
    val soft get() = palette["fg2"]
    val accent get() = palette["ac"]
    val red get() = palette["r"]
    val orange get() = palette["o"]
    val yellow get() = palette["y"]
    val green get() = palette["g"]
    val blue get() = palette["b"]

    /** Text on a surface filled with [color]: in a light theme the state colours are dark. */
    fun on(color: Color): Color = listOf(darker, bg).maxBy { contrast(it, color) }
}

fun contrast(a: Color, b: Color): Float {
    val (low, high) = listOf(a.luminance(), b.luminance()).sorted()
    return (high + 0.05f) / (low + 0.05f)
}

/** The colour names of a project in `state.json`. */
fun projectColor(name: String): Color = if (name in PROJECT_COLORS) Ink.palette[name] else Ink.soft

private val PROJECT_COLORS = setOf("ac", "r", "y", "o", "g", "m", "b", "c")
