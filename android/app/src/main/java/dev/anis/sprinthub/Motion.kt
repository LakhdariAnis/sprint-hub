package dev.anis.sprinthub

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.toRect
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.drawscope.ContentDrawScope
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.node.DrawModifierNode
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/**
 * Every time and the one curve of the app's moves, only moving and fading. Compose itself ends a move at once when
 * Android's animations are off; what loops or follows a finger asks `ValueAnimator.areAnimatorsEnabled()`.
 */
object Motion {
    const val PRESS = 120
    const val MESSAGE = 180
    const val PAGE = 200
    const val CHANGE = 250
    /** A change waits for its page. */
    const val AFTER = 90
    /** One way of a running step's breath: a loop, not a move. */
    const val BREATH = 900

    val curve = CubicBezierEasing(0.2f, 0.7f, 0.2f, 1f)

    fun <T> move(time: Int, delay: Int = 0) = tween<T>(time, delay, curve)
}

/** What each thing looked like when it was last on screen. */
class LastSeen {
    private val seen = HashMap<String, Any>()

    /** Keeps [now] and gives what was there before. Null: it was never on screen. */
    @Suppress("UNCHECKED_CAST")
    fun <T : Any> swap(key: String, now: T): T? = seen.put(key, now) as T?
}

/** One for the whole app: what changed while it was locked still shows. */
val lastSeen = LastSeen()

/** The messages that were there when a chat opened stand still; each one that comes after slides in, once. */
class Fresh {
    private val known = HashSet<String>()
    private val waiting = HashSet<String>()
    private var open = false

    /** All messages on screen now. Call it only when the chat has been read. */
    fun see(ids: List<String>) {
        for (id in ids) if (known.add(id) && open) waiting.add(id)
        open = true
    }

    /** True once: [id] is new. */
    fun take(id: String) = waiting.remove(id)
}

/** The pieces of a sprint's bar that fill anew. None when the bar is new or has other steps now. */
fun filling(was: List<Piece>?, now: List<Piece>): Set<Int> =
    if (was == null || was.size != now.size) emptySet() else now.indices.filter { was[it] != now[it] }.toSet()

/**
 * From which side the page that opens comes: 1 from the right, -1 from the left, 0 it stands there. [open] are the
 * tabs: a project beside comes from the side of its tab.
 */
fun pageWay(was: List<String>, now: List<String>, open: List<String>): Int {
    val from = was.lastOrNull() ?: return 0
    val to = now.last()
    // "project:" is the page before the first project is there.
    val none = "$PROJECT:"
    if (from == to || from == none || to == none) return 0
    if (from.startsWith(none) && to.startsWith(none)) {
        return if (open.indexOf(to.removePrefix(none)) < open.indexOf(from.removePrefix(none))) -1 else 1
    }
    // Back: nothing is new, only what was on top is gone.
    return if (now == was.take(now.size)) -1 else 1
}

/**
 * Comes in from [x] and [y] away, fading in. [run] false, asked once per [key]: it stands there. Only the layer
 * changes: nothing is laid out or composed again while it moves.
 */
@Composable
fun Modifier.comesIn(key: Any?, x: Dp = 0.dp, y: Dp = 0.dp, time: Int = Motion.PAGE, run: Boolean = true): Modifier {
    // No layer for what stands there: a long list has one row after the other.
    if (!remember(key) { run }) return this
    val at = remember(key) { Animatable(0f) }
    LaunchedEffect(at) { at.animateTo(1f, Motion.move(time)) }
    return graphicsLayer {
        compositingStrategy = CompositingStrategy.ModulateAlpha
        val left = 1 - at.value
        translationX = left * x.toPx()
        translationY = left * y.toPx()
        alpha = at.value
    }
}

/** A button under the finger gets a little smaller and paler. */
object GiveWay : IndicationNodeFactory {
    override fun create(interactionSource: InteractionSource): DelegatableNode = GiveWayNode(interactionSource)

    override fun equals(other: Any?) = other === this

    override fun hashCode() = 1
}

private class GiveWayNode(private val source: InteractionSource) : Modifier.Node(), DrawModifierNode {
    private val down = Animatable(0f)

    override fun onAttach() {
        coroutineScope.launch {
            // One after the other: a quick tap is seen too.
            source.interactions.collect {
                if (it is PressInteraction.Press) down.animateTo(1f, Motion.move(Motion.PRESS))
                if (it is PressInteraction.Release || it is PressInteraction.Cancel) {
                    down.animateTo(0f, Motion.move(Motion.PRESS))
                }
            }
        }
    }

    override fun ContentDrawScope.draw() {
        val by = down.value
        if (by == 0f) return drawContent()
        scale(1f - 0.035f * by) {
            drawContext.canvas.saveLayer(size.toRect(), Paint().apply { alpha = 1f - 0.2f * by })
            this@draw.drawContent()
            drawContext.canvas.restore()
        }
    }
}
