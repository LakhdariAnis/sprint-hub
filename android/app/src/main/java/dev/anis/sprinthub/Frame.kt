package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.isSpecified
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.offset

/** The top bar: a little of the colour of the project on screen. */
@Composable
fun topColor(): Color = LocalTint.current.let { if (it.isSpecified) lerp(Ink.bg, it, 0.2f) else Ink.bg }

/** A page that fills the screen between two solid bars, from edge to edge: nothing floats and nothing scrolls under them. */
@Composable
fun Frame(
    top: @Composable () -> Unit,
    bottom: @Composable () -> Unit,
    /** False: the page has nothing on top, so no bar is drawn there. */
    topBar: Boolean = true,
    content: @Composable () -> Unit,
) =
    Column(Modifier.fillMaxSize().background(Ink.bg)) {
        Column(
            Modifier.fillMaxWidth().then(if (topBar) Modifier.bar(topColor(), atTop = true) else Modifier)
                .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top)),
        ) { top() }
        Box(Modifier.weight(1f).fillMaxWidth()) { content() }
        bottom()
    }

/** A solid bar with a line on the side of the page. One with nothing in it, and no height, draws nothing. */
@Composable
fun Modifier.bar(color: Color = Ink.dark, atTop: Boolean = false): Modifier {
    val line = Ink.line
    return drawBehind {
        if (size.height == 0f) return@drawBehind
        drawRect(color)
        val thick = 1.dp.toPx()
        drawRect(line, Offset(0f, if (atTop) size.height - thick else 0f), Size(size.width, thick))
    }
}

/** Room around what is there; none around nothing. */
fun Modifier.roomIfAny(side: Dp, end: Dp) = layout { measurable, room ->
    val h = side.roundToPx()
    val v = end.roundToPx()
    val placed = measurable.measure(room.offset(-2 * h, -2 * v))
    if (placed.height == 0) {
        layout(placed.width, 0) {}
    } else {
        layout(placed.width + 2 * h, placed.height + 2 * v) { placed.place(h, v) }
    }
}
