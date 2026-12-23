package dev.anis.sprinthub

import android.os.Build
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.windowInsetsBottomHeight
import androidx.compose.foundation.layout.windowInsetsTopHeight
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.BlurEffect
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.TileMode
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.isSpecified
import androidx.compose.ui.graphics.layer.GraphicsLayer
import androidx.compose.ui.graphics.layer.drawLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.rememberGraphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.SubcomposeLayout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp

/** What the bars cover: a page scrolls under them and leaves this room at its ends. */
val LocalBars = compositionLocalOf { PaddingValues() }

/** The page as it was drawn, for the glass above it. Null: the bars are solid. */
private val LocalBehind = staticCompositionLocalOf<GraphicsLayer?> { null }

/**
 * Off: on the emulator the blur made 7.1 % of the frames late while scrolling, 6.2 % with solid bars, 6.0 % before (1306).
 * The page with all parts turns it on with `-e glass on`. On a real phone it can be different: measure there first.
 */
var glassOn = false

/** The blur is drawn this much smaller: it looks the same and costs a part of it. */
private const val SMALLER = 4f

/** A page that fills the screen, with bars that float over it. */
@Composable
fun Frame(top: @Composable () -> Unit, bottom: @Composable () -> Unit, content: @Composable () -> Unit) {
    // Android can blur what an app draws since 12.
    val behind = if (glassOn && Build.VERSION.SDK_INT >= 31) rememberGraphicsLayer() else null
    val tint = LocalTint.current
    fun high() = if (tint.isSpecified) lerp(Ink.bg, tint, 0.2f) else Ink.bg
    val page = Modifier.fillMaxSize().drawBehind {
        drawRect(Ink.bg)
        if (tint.isSpecified) {
            val end = 330.dp.toPx()
            drawRect(Brush.verticalGradient(listOf(high(), Ink.bg), 0f, end))
        }
    }
    CompositionLocalProvider(LocalBehind provides behind) {
        SubcomposeLayout(Modifier.fillMaxSize()) { room ->
            val loose = room.copy(minWidth = 0, minHeight = 0)
            val above = subcompose("top", top).map { it.measure(loose) }
            val below = subcompose("bottom", bottom).map { it.measure(loose) }
            val bars = PaddingValues(
                top = (above.maxOfOrNull { it.height } ?: 0).toDp(),
                bottom = (below.maxOfOrNull { it.height } ?: 0).toDp(),
            )
            val under = subcompose("page") {
                Box(if (behind == null) page else Modifier.recorded(behind).then(page)) {
                    CompositionLocalProvider(LocalBars provides bars, content = content)
                    // The clock and the buttons of the phone stay readable over what scrolls there.
                    val wide = Modifier.fillMaxWidth()
                    Box(wide.drawBehind { drawRect(high(), alpha = 0.9f) }.windowInsetsTopHeight(WindowInsets.systemBars))
                    Box(
                        wide.align(Alignment.BottomStart).drawBehind { drawRect(Ink.bg, alpha = 0.9f) }
                            .windowInsetsBottomHeight(WindowInsets.systemBars),
                    )
                }
            }.map { it.measure(room) }
            layout(room.maxWidth, room.maxHeight) {
                under.forEach { it.place(0, 0) }
                above.forEach { it.place(0, 0) }
                below.forEach { it.place(0, room.maxHeight - it.height) }
            }
        }
    }
}

private fun Modifier.recorded(layer: GraphicsLayer) = drawWithContent {
    layer.record { this@drawWithContent.drawContent() }
    drawLayer(layer)
}

/** Only for the top bar, the bottom bar and the list. [Frame] fills the window, so its corner is the root's. */
@Composable
fun Modifier.glass(): Modifier {
    val shape = RoundedCornerShape(6.dp)
    val edge = Modifier.clip(shape).border(1.dp, Ink.text.copy(alpha = 0.17f), shape)
        .pointerInput(Unit) {} // a tap on the bar does not reach what is under it
    val behind = LocalBehind.current ?: return then(edge).drawBehind { drawRect(Ink.dark) }
    val small = rememberGraphicsLayer()
    var at by remember { mutableStateOf(Offset.Zero) }
    return onGloballyPositioned { at = it.positionInRoot() }.then(edge).drawBehind {
        val radius = 16.dp.toPx() / SMALLER
        small.renderEffect = BlurEffect(radius, radius, TileMode.Clamp)
        small.record(size = IntSize((size.width / SMALLER).toInt() + 1, (size.height / SMALLER).toInt() + 1)) {
            scale(1 / SMALLER, Offset.Zero) { translate(-at.x, -at.y) { drawLayer(behind) } }
        }
        scale(SMALLER, Offset.Zero) { drawLayer(small) }
        drawRect(Ink.dark, alpha = 0.88f) // less, and small text over a white picture is not readable
    }
}
