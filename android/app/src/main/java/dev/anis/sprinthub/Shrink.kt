package dev.anis.sprinthub

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import androidx.core.graphics.createBitmap
import java.io.ByteArrayOutputStream
import java.io.IOException
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** A picture before it goes to the laptop: small enough, upright, and it does not say where it was taken. */

private const val LONG_SIDE = 2000

/** What hubd takes for one picture, docs/phone-format.md. */
const val MOST_PICTURE = 3 * 1024 * 1024

/** At most [LONG_SIDE] on the long side, never bigger than it is. */
fun small(w: Int, h: Int): Pair<Int, Int> {
    val scale = min(1.0, LONG_SIDE.toDouble() / max(w, h))
    return (w * scale).roundToInt().coerceAtLeast(1) to (h * scale).roundToInt().coerceAtLeast(1)
}

class Shrunk(val bytes: ByteArray, val end: String)

/**
 * Null: it cannot be read. ImageDecoder turns it as the camera says it was held, and what is written again has nothing
 * of what was beside the pixels. A screenshot stays a PNG while that fits, so its text stays sharp. Not for the main
 * thread.
 */
fun shrink(source: ImageDecoder.Source): Shrunk? = try {
    var photo = false
    val bitmap = ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
        photo = info.mimeType != "image/png"
        val (w, h) = small(info.size.width, info.size.height)
        decoder.setTargetSize(w, h)
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
    }
    val png = if (photo) null else packed(bitmap, Bitmap.CompressFormat.PNG, 100).takeIf { it.size <= MOST_PICTURE }
    if (png != null) {
        Shrunk(png, "png")
    } else {
        // A JPEG has no see-through: what was would turn black.
        val solid = if (!bitmap.hasAlpha()) {
            bitmap
        } else {
            createBitmap(bitmap.width, bitmap.height).also {
                Canvas(it).apply { drawColor(Color.WHITE) }.drawBitmap(bitmap, 0f, 0f, null)
            }
        }
        sequenceOf(90, 80, 65).map { bare(packed(solid, Bitmap.CompressFormat.JPEG, it)) }
            .firstOrNull { it.size <= MOST_PICTURE }?.let { Shrunk(it, "jpg") }
    }
} catch (_: IOException) {
    null
} catch (_: SecurityException) {
    null // the other app took back its yes
}

private fun packed(bitmap: Bitmap, format: Bitmap.CompressFormat, quality: Int): ByteArray =
    ByteArrayOutputStream().also { bitmap.compress(format, quality, it) }.toByteArray()

/**
 * A JPEG without what stands beside its pixels: EXIF (the place), XMP and comments. The colour profile stays. Android
 * writes no EXIF itself; this holds it also when a phone's own encoder does.
 */
fun bare(jpeg: ByteArray): ByteArray {
    val out = ByteArrayOutputStream(jpeg.size)
    fun byte(i: Int) = jpeg[i].toInt() and 0xff
    out.write(jpeg, 0, min(2, jpeg.size))
    var at = 2
    // Parts up to the pixels (SOS, DA): FF, what it is, its length with the two bytes of it.
    while (at + 4 <= jpeg.size && byte(at) == 0xff && byte(at + 1) != 0xda) {
        val kind = byte(at + 1)
        val end = min(at + 2 + (byte(at + 2) shl 8 or byte(at + 3)), jpeg.size)
        val profile = kind == 0xe2 && String(jpeg, at + 4, min(11, jpeg.size - at - 4), Charsets.US_ASCII) == "ICC_PROFILE"
        if (kind == 0xe0 || profile || (kind !in 0xe1..0xef && kind != 0xfe)) out.write(jpeg, at, end - at)
        at = end
    }
    if (at < jpeg.size) out.write(jpeg, at, jpeg.size - at)
    return out.toByteArray()
}
