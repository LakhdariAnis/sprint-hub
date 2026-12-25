package dev.anis.sprinthub

import android.os.Handler
import android.os.Looper
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.max
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import java.io.File
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** A report that is read, with a count that grows each time its folder changes. */
private class Read(val blocks: List<Block>?, val change: Int)

/** Far above any real report; a longer one would make the screen slow. */
private const val MOST = 100_000

/** The report of one step, from the vault. It follows the files as Syncthing brings them. */
@Composable
/** [step]: the one whose options can be picked, null: none can, as in an old report. */
fun ReportPage(folder: File?, none: Boolean = false, step: Step? = null, below: @Composable () -> Unit = {}, above: @Composable () -> Unit = {}) {
    var change by remember { mutableIntStateOf(0) }
    var read by remember(folder) { mutableStateOf<Read?>(null) }
    // Events are lost while the app is away.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { change++ }
    if (folder != null) Watch(folder, change) { change++ }
    LaunchedEffect(folder, change) {
        read = Read(withContext(Dispatchers.IO) { folder?.let(::loadReport) }, change)
    }
    val now = read ?: return
    // Where the full screen starts: in the swipe of the report, or in that of the designs.
    var big by rememberSaveable(folder) { mutableStateOf<Int?>(null) }
    var design by rememberSaveable(folder) { mutableStateOf<Int?>(null) }
    val blocks = remember(now.blocks) { now.blocks?.let(::grouped) }
    if (folder != null && blocks != null) {
        big?.let { FullScreen(folder, swiped(blocks), it, change) { big = null } }
        val designs = blocks.filterIsInstance<Block.Options>().firstOrNull()?.options.orEmpty()
        design?.let { FullScreen(folder, designs.map { d -> Shown(d.picture, d.name) }, it, change) { design = null } }
    }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(14.dp),
        Arrangement.spacedBy(10.dp),
    ) {
        above()
        if (blocks == null) {
            Words(missingText(none), color = if (none) Ink.soft else Ink.yellow)
        } else {
            SelectionContainer {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    for (block in blocks) {
                        when (block) {
                            is Block.Options -> PickPart(block.options, folder!!, now.change, step) { name ->
                                design = block.options.indexOfFirst { it.picture == name }
                            }
                            is Block.Media -> block.items.forEachIndexed { n, item ->
                                val zoom = { big = block.first + n }
                                if (item.video) {
                                    Video(folder!!, Block.Video(item.caption, item.name), now.change)
                                } else {
                                    Picture(folder!!, Block.Picture(item.caption, item.name), now.change, zoom)
                                }
                            }
                            else -> Part(block, folder!!, now.change) {}
                        }
                    }
                }
            }
        }
        below()
    }
}

/** In place of a report. [none]: the laptop says the step has none. */
fun missingText(none: Boolean) =
    if (none) "This step has no report." else "This report is not on this phone yet. It appears when Syncthing brings it."

/** Null: the report is not on this phone. */
fun loadReport(folder: File): List<Block>? = try {
    val file = inFolder(folder, "report.md")?.takeIf { it.isFile }
    file?.reader()?.use { reader ->
        val buffer = CharArray(MOST)
        var length = 0
        while (length < MOST) {
            val got = reader.read(buffer, length, MOST - length)
            if (got < 0) break
            length += got
        }
        val blocks = parseReport(String(buffer, 0, length))
        if (length < MOST) blocks else blocks + Block.Para(listOf(Span("Cut here: the rest is on the laptop.")))
    }
} catch (_: IOException) {
    null
}

/** Watches the folder, or the nearest one above it that is there; [change] makes it look again. */
@Composable
fun Watch(folder: File, change: Int, onChange: () -> Unit) = DisposableEffect(folder, change) {
    val main = Handler(Looper.getMainLooper())
    val again = Runnable(onChange)
    val there = generateSequence(folder) { it.parentFile }.firstOrNull { it.isDirectory }
    val observer = there?.let {
        watchFolder(it) {
            // As for the state file: at once would be too early.
            main.removeCallbacks(again)
            main.postDelayed(again, 200)
        }
    }
    onDispose {
        observer?.stopWatching()
        main.removeCallbacks(again)
    }
}

@Composable
fun Part(block: Block, folder: File, change: Int, onZoom: (String) -> Unit) {
    when (block) {
        is Block.Heading -> if (block.level == 2) Headline(block.text.joinToString("") { it.text }) else Rich(
            block.text,
            Modifier.padding(top = if (block.level == 1) 0.dp else 8.dp).semantics { heading() },
            size = when (block.level) {
                1 -> 21.sp
                else -> 16.sp
            },
            bold = true,
        )
        is Block.Para -> Rich(block.text)
        is Block.Item -> Row(Modifier.padding(start = (block.depth.coerceAtMost(4) * 16).dp)) {
            Words(block.marker, Modifier.width(if (block.marker == "•") 18.dp else 30.dp), Ink.soft)
            Rich(block.text, Modifier.weight(1f))
        }
        is Block.Table -> Table(block)
        is Block.Code -> BasicText(
            block.text,
            Modifier
                .fillMaxWidth()
                .background(Ink.darker, Corner)
                .horizontalScroll(rememberScrollState())
                .padding(10.dp),
            TextStyle(color = Ink.text, fontSize = 13.sp, fontFamily = Mono),
        )
        is Block.Picture -> Picture(folder, block, change) { onZoom(block.name) }
        is Block.Video -> Video(folder, block, change)
        is Block.Options, is Block.Media -> Unit
    }
}

@Composable
private fun Rich(
    spans: List<Span>,
    modifier: Modifier = Modifier,
    size: TextUnit = 16.sp,
    color: androidx.compose.ui.graphics.Color = Ink.text,
    bold: Boolean = false,
) = BasicText(
    buildAnnotatedString {
        for (span in spans) {
            val style = when {
                span.code -> SpanStyle(fontFamily = Mono, fontSize = size * 0.9f, background = Ink.darker)
                span.bold -> SpanStyle(fontWeight = FontWeight.Bold)
                else -> SpanStyle()
            }
            withStyle(style) { append(span.text) }
        }
    },
    modifier,
    TextStyle(
        color = color,
        fontSize = size,
        lineHeight = size * 1.4f,
        fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Normal,
    ),
)

/** Columns share the width; with too many for that, the table scrolls sideways. */
@Composable
private fun Table(table: Block.Table) = BoxWithConstraints(Modifier.fillMaxWidth()) {
    val columns = table.rows[0].size.coerceAtLeast(1)
    val width = max(maxWidth / columns, 110.dp)
    Column(Modifier.horizontalScroll(rememberScrollState())) {
        table.rows.forEachIndexed { number, row ->
            Row(Modifier.height(IntrinsicSize.Min)) {
                for (cell in row) {
                    Rich(
                        cell,
                        Modifier
                            .width(width)
                            .fillMaxHeight()
                            .background(if (number == 0) Ink.light else Ink.dark)
                            .border(0.5.dp, Ink.edge)
                            .padding(8.dp),
                        size = 14.sp,
                        bold = number == 0,
                    )
                }
            }
        }
    }
}
