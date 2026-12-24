package dev.anis.sprinthub

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.IndicationNodeFactory
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.PressInteraction
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.toRect
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.drawscope.ContentDrawScope
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.node.DelegatableNode
import androidx.compose.ui.node.DrawModifierNode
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

    val curve = CubicBezierEasing(0.2f, 0.7f, 0.2f, 1f)

    fun <T> move(time: Int, delay: Int = 0) = tween<T>(time, delay, curve)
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
