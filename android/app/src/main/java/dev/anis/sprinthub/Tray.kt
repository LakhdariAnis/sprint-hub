package dev.anis.sprinthub

import android.content.ContentResolver
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Handler
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.io.File
import java.io.IOException
import java.net.URLDecoder
import java.net.URLEncoder
import java.time.Duration

/** How many pictures one message can have. */
const val MOST_PICTURES = 4

const val FULL = "$MOST_PICTURES pictures is the most."

/** As long as the laptop keeps its own copies. */
private val KEPT = Duration.ofDays(30)

/**
 * The pictures on this phone, ready to go: in the app's private storage, so a draft is still there after a kill.
 * `draft/<field>/` waits in a message field, `sent/<tap id>-<n>` is what a message had, to show it.
 */
class Tray(private val root: File) {
    private fun folder(field: String) = File(root, "draft/" + URLEncoder.encode(field, "UTF-8"))
    private val gone get() = File(root, "sent")

    fun of(field: String): List<File> = folder(field).listFiles().orEmpty().sortedBy { it.name }

    /** All fields that have some. */
    fun drafts(): Map<String, List<File>> = File(root, "draft").list().orEmpty()
        .map { URLDecoder.decode(it, "UTF-8") }.associateWith(::of).filterValues { it.isNotEmpty() }

    /** By the tap that sent them. */
    fun sent(): Map<String, List<File>> =
        gone.listFiles().orEmpty().sortedBy { it.name }.groupBy { it.name.substringBeforeLast('-') }

    /** False: the field is full. */
    fun add(field: String, bytes: ByteArray, end: String): Boolean {
        val there = of(field)
        if (there.size >= MOST_PICTURES) return false
        val folder = folder(field).apply { mkdirs() }
        // Names keep the order they were added in.
        val last = there.lastOrNull()?.nameWithoutExtension?.toLongOrNull() ?: 0
        File(folder, "%019d.%s".format(maxOf(System.currentTimeMillis(), last + 1), end)).writeBytes(bytes)
        return true
    }

    /** As many as there is room for move to [to]; the rest go, and then it is false. */
    fun move(from: String, to: String): Boolean {
        var all = true
        for (picture in of(from)) {
            all = add(to, picture.readBytes(), picture.extension) && all
            picture.delete()
        }
        return all
    }

    fun drop(picture: File) {
        picture.delete()
    }

    fun clear(field: String) = of(field).forEach(::drop)

    /** A message has them now. */
    fun wasSent(pictures: List<File>, tap: String) {
        if (pictures.isEmpty()) return
        gone.mkdirs()
        pictures.forEachIndexed { n, picture -> picture.renameTo(File(gone, "$tap-$n.${picture.extension}")) }
    }

    fun prune(now: Long) {
        gone.listFiles().orEmpty().filter { now - it.lastModified() >= KEPT.toMillis() }.forEach { it.delete() }
    }
}

/**
 * The tray as the screens see it, one for the whole app: a picture that is still being made small finds its field also
 * when Android made the page anew meanwhile. [disk] does the work, [main] shows it.
 */
class Attached(private val tray: Tray, private val disk: (Runnable) -> Unit, private val main: Handler) {
    var drafts by mutableStateOf(tray.drafts())
        private set
    var sent by mutableStateOf(tray.sent())
        private set

    /** Pictures that are being made small, by field. */
    var busy by mutableStateOf(emptyMap<String, Int>())
        private set

    /** What did not work, by field. */
    var problems by mutableStateOf(emptyMap<String, String>())
        private set

    fun say(field: String, problem: String) {
        problems = problems + (field to problem)
    }

    /** Makes the pictures behind [from] small and puts them into [field]; [done] runs after on the disk thread. */
    fun take(field: String, from: List<Uri>, resolver: ContentResolver, done: () -> Unit = {}) =
        work(field, from.size) {
            var full = false
            var bad = false
            for (uri in from) {
                val room = tray.of(field).size < MOST_PICTURES
                val picture = if (room) shrink(ImageDecoder.createSource(resolver, uri)) else null
                full = full || !room
                bad = bad || room && picture == null
                if (picture != null) tray.add(field, picture.bytes, picture.end)
            }
            done()
            listOfNotNull(
                FULL.takeIf { full },
                "A picture could not be read.".takeIf { bad },
            ).joinToString(" ")
        }

    fun drop(picture: File) {
        problems = emptyMap() // there is room again
        change { tray.drop(picture) }
    }

    fun move(from: String, to: String) {
        val count = drafts[from].orEmpty().size
        if ((drafts[to].orEmpty().size) + count > MOST_PICTURES) say(to, FULL)
        problems = problems - from
        change { tray.move(from, to) }
    }

    fun clear(field: String) {
        problems = problems - field
        change { tray.clear(field) }
    }

    /** On the disk thread, after a message was written. */
    fun wasSent(pictures: List<File>, tap: String) {
        tray.wasSent(pictures, tap)
        show()
    }

    private fun change(what: () -> Unit) = disk.invoke(
        Runnable {
            what()
            show()
        },
    )

    private fun show() {
        val new = tray.drafts()
        val old = tray.sent()
        main.post {
            drafts = new
            sent = old
        }
    }

    private fun work(field: String, count: Int, what: () -> String) {
        busy = busy + (field to (busy[field] ?: 0) + count)
        problems = problems - field
        disk.invoke(
            Runnable {
                val problem = try {
                    what()
                } catch (_: IOException) {
                    "The picture could not be kept on this phone."
                }
                show()
                main.post {
                    busy = busy + (field to (busy[field] ?: count) - count)
                    if (problem.isNotEmpty()) say(field, problem)
                }
            },
        )
    }
}

/** The pictures of the message fields, for the screens. */
class Pics(
    val of: (field: String) -> List<File> = { emptyList() },
    val busy: (field: String) -> Boolean = { false },
    val problem: (field: String) -> String? = { null },
    val gallery: (field: String) -> Unit = {},
    val camera: (field: String) -> Unit = {},
    val drop: (File) -> Unit = {},
    /** One more than [field] takes was asked for. */
    val full: (field: String) -> Unit = {},
    /** All of [from] into the field [to]. */
    val move: (from: String, to: String) -> Unit = { _, _ -> },
    val clear: (field: String) -> Unit = {},
    /** What the message of this tap had. */
    val sent: (tap: String) -> List<File> = { emptyList() },
)

val LocalPics = compositionLocalOf { Pics() }
