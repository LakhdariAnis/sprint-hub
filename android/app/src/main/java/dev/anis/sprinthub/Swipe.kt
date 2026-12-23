package dev.anis.sprinthub

import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.systemGestures
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInWindow
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sign

/** A sideways swipe, not a slanted one: twice as far across as up or down, and at least [far]. -1 left, 1 right. */
fun swipeWay(dx: Float, dy: Float, far: Float): Int = if (abs(dx) >= far && sideways(dx, dy)) sign(dx).toInt() else 0

fun sideways(dx: Float, dy: Float) = abs(dx) >= 2 * abs(dy)

/** Android's *back* starts at an edge: a finger that starts there is not ours. */
fun fromEdge(x: Float, width: Float, left: Float, right: Float) = x < left || x > width - right

private val FAR = 72.dp
private val EDGE = 32.dp

/**
 * [onSwipe] gets -1 or 1. A child with its own swipe wins, and so does a list that already scrolls.
 * [onMove] gets how far the finger is while it is ours, then 0.
 */
@Composable
fun Modifier.swipe(onMove: (Float) -> Unit = {}, onSwipe: (Int) -> Unit): Modifier {
    val done by rememberUpdatedState(onSwipe)
    val moved by rememberUpdatedState(onMove)
    val density = LocalDensity.current
    val direction = LocalLayoutDirection.current
    val gestures = WindowInsets.systemGestures
    val left by rememberUpdatedState(max(gestures.getLeft(density, direction).toFloat(), with(density) { EDGE.toPx() }))
    val right by rememberUpdatedState(max(gestures.getRight(density, direction).toFloat(), with(density) { EDGE.toPx() }))
    val width by rememberUpdatedState(LocalWindowInfo.current.containerSize.width.toFloat())
    val start = remember { mutableFloatStateOf(0f) }
    return onGloballyPositioned { start.floatValue = it.positionInWindow().x }.pointerInput(Unit) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            if (fromEdge(start.floatValue + down.position.x, width, left, right)) return@awaitEachGesture
            var ours = false
            while (true) {
                val event = awaitPointerEvent()
                val finger = event.changes.find { it.id == down.id } ?: break
                if (event.changes.size > 1 || finger.isConsumed) break
                val (dx, dy) = finger.position - down.position
                if (!finger.pressed) {
                    if (ours) {
                        finger.consume()
                        swipeWay(dx, dy, FAR.toPx()).let { if (it != 0) done(it) }
                    }
                    break
                }
                if (!ours) {
                    if (abs(dx) > viewConfiguration.touchSlop && sideways(dx, dy)) ours = true
                    else if (abs(dy) > viewConfiguration.touchSlop) break
                }
                if (ours) {
                    finger.consume()
                    moved(dx)
                }
            }
            moved(0f)
        }
    }
}

/** The project beside the one on the tabs: [way] -1, the finger went left, is the next one. Null: there is none. */
fun beside(tabs: Tabs, way: Int): String? = tabs.current?.let { tabs.open.getOrNull(tabs.open.indexOf(it) - way) }
