package dev.anis.sprinthub

import android.os.FileObserver
import java.io.File
import java.io.IOException

/** What the screens draw: the last good state, and what is wrong now, if anything. */
class Seen(val state: State?, val trouble: Trouble?)

/**
 * Reads the vault that Syncthing writes. [copy] is the app's own copy of the last good state file, so the app has
 * something to show before it has read the vault, and when the vault cannot be read.
 */
class Vault(val folder: File, private val copy: File) {
    val phone = File(folder, "phone")
    private val file = File(phone, "state.json")

    /** Fast: one small file in the app's own storage. */
    fun last(): Seen = Seen(
        try {
            parseState(copy.readText())
        } catch (_: IOException) {
            null
        } catch (_: TroubleException) {
            null
        },
        null,
    )

    /** Not on the main thread: shared storage can be slow. */
    fun read(): Seen = try {
        val text = file.readText()
        val state = parseState(text)
        keep(text)
        Seen(state, null)
    } catch (e: TroubleException) {
        Seen(last().state, e.trouble)
    } catch (_: IOException) {
        Seen(last().state, if (folder.isDirectory) Trouble.NO_FILE else Trouble.NO_FOLDER)
    }

    /** Another folder is another vault: its projects are not the ones of the copy. */
    fun forget() {
        copy.delete()
    }

    private fun keep(text: String) {
        try {
            val tmp = File(copy.path + ".tmp")
            tmp.writeText(text)
            tmp.renameTo(copy)
        } catch (_: IOException) {
            // The phone is full: the app still shows what it just read.
        }
    }
}

/** Calls [tell] when something is written in `phone/`, not on the main thread. The watch on a folder that is gone is over: start it anew. */
fun watchPhone(phone: File, tell: () -> Unit): FileObserver {
    // Before the first sync there is no phone/ yet: wait for it in the nearest folder that is there.
    val there = generateSequence(phone) { it.parentFile }.first { it.isDirectory }
    val events = FileObserver.CREATE or FileObserver.CLOSE_WRITE or FileObserver.MOVED_TO or FileObserver.DELETE or
        FileObserver.DELETE_SELF or FileObserver.MOVE_SELF
    return object : FileObserver(there, events) {
        override fun onEvent(event: Int, path: String?) {
            if (isChange(event) && (there != phone || path == null || path == "state.json")) tell()
        }
    }.apply { startWatching() }
}

/**
 * Android also tells an observer that it was stopped, whatever it asked for. Taken as a change it would start a new one,
 * stop that, and so on for ever.
 */
fun isChange(event: Int) = event and FileObserver.ALL_EVENTS != 0

/**
 * The path of a folder picked in Android's own folder screen, or null when it is not a folder in the phone's storage.
 * [document] looks like `primary:Hub`, or `1A2B-3C4D:Hub` on an SD card.
 */
fun pickedFolder(document: String, primary: File): File? {
    val volume = document.substringBefore(':', "")
    val path = document.substringAfter(':')
    return when (volume) {
        "" -> null
        "primary" -> if (path.isEmpty()) primary else File(primary, path)
        "home" -> File(File(primary, "Documents"), path)
        else -> File("/storage/$volume", path)
    }
}
