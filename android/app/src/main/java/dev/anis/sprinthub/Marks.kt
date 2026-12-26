package dev.anis.sprinthub

import android.animation.ValueAnimator
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.round

/** The state of a step as typed characters; [words] is what a screen reader says. */
enum class Mark(val text: String, val words: String) {
    CHECKED("[x]", "checked"),
    READ("[!]", "to read"),
    RUNS("[>]", "running"),
    ASKS("[>]", "asks you"),
    GONE("[=]", "stopped"),
    /** A start that the laptop has not seen, and a step a bulk run has not come to. */
    SENT("[.]", "sent"),
    IN_LINE("[.]", "in line"),
    CHANGES("[~]", "changes asked"),
    WAITS("[ ]", "to do"),
    ;

    val color: Color
        get() = when (this) {
            CHECKED -> Ink.green
            READ, ASKS -> Ink.yellow
            RUNS, IN_LINE -> Ink.blue
            GONE, CHANGES -> Ink.orange
            WAITS, SENT -> Ink.soft
        }
}

fun markOf(step: Step): Mark = when {
    step.run == "asks" -> Mark.ASKS
    step.run == "gone" -> Mark.GONE
    step.run != null -> Mark.RUNS
    step.state == "done" -> if (step.checked) Mark.CHECKED else Mark.READ
    step.state == "changes" -> Mark.CHANGES
    else -> Mark.WAITS
}

@Composable
fun MarkText(mark: Mark, modifier: Modifier = Modifier) = Words(
    mark.text,
    modifier.breathing(mark == Mark.RUNS && ValueAnimator.areAnimatorsEnabled())
        .clearAndSetSemantics { contentDescription = mark.words },
    mark.color,
    14.sp,
    bold = mark != Mark.WAITS,
    mono = true,
)

@Composable
private fun Modifier.breathing(on: Boolean): Modifier {
    if (!on) return this
    val alpha = rememberInfiniteTransition("breath").animateFloat(
        1f,
        0.35f,
        infiniteRepeatable(Motion.move(Motion.BREATH), RepeatMode.Reverse),
        "breath",
    )
    // Read in the layer: a breath draws, it composes nothing.
    return graphicsLayer {
        compositingStrategy = CompositingStrategy.ModulateAlpha
        this.alpha = alpha.value
    }
}

/** One step of the bar: [full] of its [cells] blocks are filled. */
data class Piece(val mark: Mark, val full: Int, val cells: Int)

private const val CELLS = 30

/** One piece per step of the sprint, in order. Approved steps are not in the state file: they count as checked. */
fun pieces(group: Group): List<Piece> {
    val gone = ((group.total ?: 0) - group.steps.size).coerceAtLeast(0)
    val steps = List(gone) { null } + group.steps
    // More steps than blocks: a block then stands for the step at its place.
    val shown = if (steps.size <= CELLS) steps else List(CELLS) { steps[it * steps.size / CELLS] }
    val cells = CELLS / shown.size.coerceAtLeast(1)
    return shown.map { step ->
        val mark = step?.let(::markOf) ?: Mark.CHECKED
        val full = when {
            mark == Mark.WAITS -> 0
            step?.run != null && step.tasks > 0 -> cells * step.tasksDone / step.tasks
            else -> cells
        }
        Piece(mark, full, cells)
    }
}

/**
 * The sprint in blocks. The text beside it says the same in words, so a screen reader skips it. [key] names the bar:
 * a piece that changed since it was last seen fills anew.
 */
@Composable
fun SprintBar(group: Group, key: String) {
    val pieces = remember(group) { pieces(group) }
    val anew = remember(key, pieces) { filling(lastSeen.swap("bar:$key", pieces), pieces) }
    val filled = remember(key, pieces) { Animatable(if (anew.isEmpty()) 1f else 0f) }
    LaunchedEffect(filled) { filled.animateTo(1f, Motion.move(Motion.CHANGE, Motion.AFTER)) }
    val part = filled.value
    Blocks(
        pieces.mapIndexed { at, it -> Triple(it.mark.color, if (at in anew) (it.full * part).toInt() else it.full, it.cells) },
        gaps = pieces.size <= CELLS / 2,
    )
}

/** One part of a whole, 0 to 1. */
@Composable
fun Bar(part: Float, color: Color) =
    Blocks(listOf(Triple(color, (part.coerceIn(0f, 1f) * CELLS).toInt(), CELLS)), gaps = false)

/** Characters, stretched to the width there is: any screen and any font size get the whole bar on one line. */
@Composable
private fun Blocks(parts: List<Triple<Color, Int, Int>>, gaps: Boolean) = BasicText(
    buildAnnotatedString {
        append("[")
        parts.forEachIndexed { at, (color, full, cells) ->
            if (gaps && at > 0) append(" ")
            withStyle(SpanStyle(color)) { append("█".repeat(full)) }
            withStyle(SpanStyle(if (full == 0) Ink.edge else color)) { append("░".repeat(cells - full)) }
        }
        append("]")
    },
    Modifier
        .fillMaxWidth()
        .clearAndSetSemantics {}
        .layout { text, room ->
            val placed = text.measure(Constraints())
            layout(room.maxWidth, placed.height) {
                placed.placeWithLayer(0, 0) {
                    transformOrigin = TransformOrigin(0f, 0.5f)
                    scaleX = room.maxWidth / placed.width.toFloat()
                }
            }
        },
    style = with(LocalDensity.current) { TextStyle(color = Ink.soft, fontSize = 14.dp.toSp(), fontFamily = Mono) },
    softWrap = false,
)

/** The filled squares of a project's icon as column to row, or null when it is not 9 rows of 9. */
fun pixels(icon: String?): List<Pair<Int, Int>>? {
    val rows = icon?.split('|') ?: return null
    if (rows.size != 9 || rows.any { row -> row.length != 9 || row.any { it != '1' && it != '.' } }) return null
    return rows.flatMapIndexed { y, row -> row.indices.filter { row[it] == '1' }.map { it to y } }
}

/** The pixel icon of a project on its colour. Without one its letters. The name stands beside it. */
@Composable
fun Tag(project: Project?) {
    val color = projectColor(project?.color.orEmpty())
    Box(
        Modifier.size(36.dp).background(color, RoundedCornerShape(4.dp)).clearAndSetSemantics {},
        Alignment.Center,
    ) { Icon(project, Ink.on(color)) }
}

@Composable
fun Icon(project: Project?, ink: Color) {
    val squares = remember(project?.icon) { pixels(project?.icon) }
    if (squares == null) {
        Words(project?.short ?: "?", color = ink, size = 14.sp, bold = true, lines = 1, mono = true)
    } else {
        Pixels(squares, ink, 27.dp)
    }
}

@Composable
fun Pixels(squares: List<Pair<Int, Int>>, ink: Color, side: Dp) = Box(
    Modifier.size(side).drawBehind {
        // Squares and not one path: a path of this shape costs the first frame much more.
        // On whole pixels, else thin lines show between them.
        fun at(n: Int) = round(n * size.width / 9)
        for ((x, y) in squares) {
            drawRect(ink, Offset(at(x), at(y)), Size(at(x + 1) - at(x), at(y + 1) - at(y)))
        }
    },
)
