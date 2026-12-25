package dev.anis.sprinthub

import android.graphics.ImageDecoder
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import java.io.File
import java.io.IOException
import kotlin.math.min
import kotlin.math.sqrt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** What [fromFile] has of a file: [value] is null when it is not there or cannot be read. */
class Loaded<T>(val stamp: Pair<Long, Long>, val value: T?) {
    val missing = stamp.second < 0
}

/** Reads a file of the report off the main thread, and again when it is another one. Null while the first read runs. */
@Composable
fun <T> fromFile(folder: File, name: String, change: Int, load: (File) -> T?): Loaded<T>? {
    var loaded by remember(folder, name) { mutableStateOf<Loaded<T>?>(null) }
    LaunchedEffect(folder, name, change) {
        loaded = withContext(Dispatchers.IO) {
            val file = inFolder(folder, name)?.takeIf { it.isFile }
            val stamp = if (file == null) 0L to -1L else file.lastModified() to file.length()
            loaded?.takeIf { it.stamp == stamp } ?: Loaded(stamp, file?.let(load))
        }
    }
    return loaded
}

/** The size to decode at: no wider than [width], and never more than [pixels] of them. */
fun fitted(w: Int, h: Int, width: Int, pixels: Int): Pair<Int, Int> {
    val scale = min(1.0, min(width.toDouble() / w, sqrt(pixels.toDouble() / w / h)))
    return (w * scale).toInt().coerceAtLeast(1) to (h * scale).toInt().coerceAtLeast(1)
}

/** 4 MB a million: what a phone can hold a few of. */
private const val INLINE = 4_000_000
private const val ZOOMED = 12_000_000

private fun decode(file: File, width: Int, pixels: Int): ImageBitmap? = try {
    ImageDecoder.decodeBitmap(ImageDecoder.createSource(file)) { decoder, info, _ ->
        val (w, h) = fitted(info.size.width, info.size.height, width, pixels)
        decoder.setTargetSize(w, h)
    }.asImageBitmap()
} catch (_: IOException) {
    null // also half a file: the rest of it brings another event
}

@Composable
fun Picture(folder: File, picture: Block.Picture, change: Int, onZoom: () -> Unit) {
    val screen = LocalWindowInfo.current.containerSize.width.coerceAtLeast(1)
    val loaded = fromFile(folder, picture.name, change) { decode(it, screen, INLINE) }
    val image = loaded?.value
    val shape = Corner
    if (image != null) {
        Image(
            image,
            picture.alt.ifEmpty { picture.name },
            Modifier
                .fillMaxWidth()
                .aspectRatio(image.width.toFloat() / image.height)
                .clip(shape)
                .clickable(onClickLabel = "Open full screen", role = Role.Image, onClick = onZoom),
            contentScale = ContentScale.Fit,
        )
    } else {
        Box(
            Modifier.fillMaxWidth().heightIn(min = 96.dp).background(Ink.dark, shape).padding(14.dp),
            Alignment.Center,
        ) {
            if (loaded != null) Words(mediaText("picture", picture.name, loaded.missing), color = Ink.soft, size = 14.sp)
        }
    }
    if (picture.alt.isNotEmpty()) Words(picture.alt, color = Ink.soft, size = 14.sp)
}

fun mediaText(kind: String, name: String, missing: Boolean): String = if (missing) {
    "The $kind $name is not on this phone yet. It appears when Syncthing brings it."
} else {
    "The $kind $name cannot be read."
}

/** A picture or a video in a report: small and whole, its caption beside it. A tap anywhere on the row opens it big. */
@Composable
fun MediaRow(folder: File, item: Shown, change: Int, onOpen: () -> Unit) {
    val (wide, high) = with(LocalDensity.current) { 96.dp.roundToPx() to 128.dp.roundToPx() }
    val loaded = fromFile(folder, item.name, change) { file ->
        if (item.video) firstFrame(file)?.asImageBitmap() else decode(file, wide * 2, wide * high * 4)
    }
    val image = loaded?.value
    Row(
        Modifier.fillMaxWidth().clickable(onClickLabel = "Open full screen", role = Role.Button, onClick = onOpen),
        Arrangement.spacedBy(10.dp),
        Alignment.CenterVertically,
    ) {
        Box(Modifier.size(96.dp, 128.dp).clip(Corner).background(Ink.dark), Alignment.Center) {
            image?.let { Image(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
            if (item.video) Words("▶", Modifier.background(Ink.darker.copy(alpha = 0.85f), Corner).padding(10.dp, 6.dp))
        }
        Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
            Words(item.caption.ifEmpty { item.name }, color = if (item.caption.isEmpty()) Ink.soft else Ink.text, size = 14.sp)
            if (loaded != null && image == null) {
                Words(mediaText(if (item.video) "video" else "picture", item.name, loaded.missing), color = Ink.soft, size = 13.sp)
            }
        }
    }
}

/** A picture of a message field or of a message, small; [words] say what a tap on it does. */
@Composable
fun Thumb(file: File, words: String, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val side = with(LocalDensity.current) { 64.dp.roundToPx() }
    // Twice the side, so the cut to a square stays sharp.
    val image = fromFile(file.parentFile!!, file.name, 0) { decode(it, side * 2, side * side * 8) }?.value
    Box(
        modifier.size(64.dp).clip(Corner).background(Ink.dark)
            .clickable(role = Role.Button, onClick = onClick)
            .semantics { contentDescription = words },
    ) {
        image?.let { Image(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
    }
}

/**
 * Pictures and videos of [items] on the whole screen, from [start]. A swipe goes to the next one while the picture is not
 * zoomed in: pinch or double tap to zoom, then a drag moves it.
 */
@Composable
fun FullScreen(folder: File, items: List<Shown>, start: Int, change: Int, onClose: () -> Unit) {
    if (items.isEmpty()) return
    // Out here: the dialog goes while the app is away, and comes back at the same one.
    val pager = rememberPagerState(start.coerceIn(0, items.lastIndex)) { items.size }
    var sound by rememberSaveable { mutableStateOf(false) }
    Over(onClose, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        var zoom by remember { mutableFloatStateOf(1f) }
        var move by remember { mutableStateOf(Offset.Zero) }
        val at = pager.currentPage.coerceAtMost(items.lastIndex)
        Column(Modifier.fillMaxSize().background(Ink.darker).safeDrawingPadding()) {
            HorizontalPager(pager, Modifier.weight(1f).fillMaxWidth().clipToBounds(), userScrollEnabled = zoom <= 1f) { page ->
                val item = items.getOrNull(page) ?: return@HorizontalPager
                if (item.video) {
                    BigVideo(folder, item, change, playing = page == pager.settledPage, sound)
                    return@HorizontalPager
                }
                val screen = LocalWindowInfo.current.containerSize.width.coerceAtLeast(1)
                val loaded = fromFile(folder, item.name, change) { decode(it, screen * 3, ZOOMED) }
                val image = loaded?.value
                if (image == null) {
                    Box(Modifier.fillMaxSize().padding(14.dp), Alignment.Center) {
                        if (loaded != null) Words(mediaText("picture", item.name, loaded.missing), color = Ink.soft)
                    }
                    return@HorizontalPager
                }
                // The picture stays over the screen: no further than what the zoom adds on each side.
                fun kept(to: Offset, by: Float, width: Int, height: Int): Offset {
                    val x = width * (by - 1) / 2
                    val y = height * (by - 1) / 2
                    return Offset(to.x.coerceIn(-x, x), to.y.coerceIn(-y, y))
                }
                Image(
                    image,
                    item.caption.ifEmpty { item.name },
                    Modifier
                        .fillMaxSize()
                        .pointerInput(Unit) {
                            detectTapGestures(onDoubleTap = {
                                zoom = if (zoom > 1f) 1f else 3f
                                move = Offset.Zero
                            })
                        }
                        // Not detectTransformGestures: it takes every drag, and the swipe would never get one.
                        .pointerInput(Unit) {
                            awaitEachGesture {
                                awaitFirstDown(requireUnconsumed = false)
                                var drag = Offset.Zero
                                var ours = false
                                do {
                                    val event = awaitPointerEvent()
                                    val fingers = event.changes.count { it.pressed }
                                    val pan = event.calculatePan()
                                    drag += pan
                                    // A tap moves a little too, and must stay a tap.
                                    ours = ours || fingers > 1 || (zoom > 1f && drag.getDistance() > viewConfiguration.touchSlop)
                                    if (ours) {
                                        val next = (zoom * event.calculateZoom()).coerceIn(1f, 6f)
                                        // What is under the fingers stays there.
                                        val centre = event.calculateCentroid(useCurrent = false)
                                        if (centre != Offset.Unspecified) {
                                            val from = centre - Offset(size.width / 2f, size.height / 2f)
                                            move = kept(from - (from - move) * (next / zoom) + pan, next, size.width, size.height)
                                            zoom = next
                                        }
                                        event.changes.forEach { if (it.positionChanged()) it.consume() }
                                    }
                                } while (event.changes.any { it.pressed })
                            }
                        }
                        .graphicsLayer {
                            // The ones beside it, seen during a swipe, are not zoomed: a swipe starts only at 1.
                            scaleX = zoom
                            scaleY = zoom
                            translationX = move.x
                            translationY = move.y
                        },
                    contentScale = ContentScale.Fit,
                )
            }
            Column(Modifier.fillMaxWidth().padding(12.dp), Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) {
                val item = items[at]
                if (item.caption.isNotEmpty()) Words(item.caption, size = 14.sp, align = TextAlign.Center, lines = 4)
                if (items.size > 1) Words("${at + 1} of ${items.size}", color = Ink.soft, size = 14.sp, mono = true)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (item.video) Button(if (sound) "Sound off" else "Sound on", Modifier.width(160.dp)) { sound = !sound }
                    Button("Close", Modifier.width(160.dp), onClick = onClose)
                }
            }
        }
    }
}
