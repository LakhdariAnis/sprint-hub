package dev.anis.sprinthub

import android.os.FileObserver
import java.io.File
import java.io.IOException
import java.util.concurrent.CopyOnWriteArrayList

/** What the screens draw: the last good state, and what is wrong now, if anything. */
class Seen(val state: State?, val trouble: Trouble?, /** `resources.json`, when it can be read. */ val live: Resources? = null, /** `files.json`. */ val files: List<Made> = emptyList())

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
        Seen(state, null, live(), files())
    } catch (e: TroubleException) {
        Seen(last().state, e.trouble)
    } catch (_: IOException) {
        Seen(last().state, if (folder.isDirectory) Trouble.NO_FILE else Trouble.NO_FOLDER)
    }

    private fun live(): Resources? = try {
        parseResources(File(phone, "resources.json").readText())
    } catch (_: IOException) {
        null
    }

    private fun files(): List<Made> = try {
        parseFiles(File(phone, "files.json").readText())
    } catch (_: IOException) {
        emptyList() // an older laptop has none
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
fun watchPhone(phone: File, names: Set<String> = setOf("state.json"), tell: () -> Unit): Watching {
    // Before the first sync there is no phone/ yet: wait for it in the nearest folder that is there.
    val there = generateSequence(phone) { it.parentFile }.first { it.isDirectory }
    return watchFolder(there) { path -> if (there != phone || path == null || path in names) tell() }
}

/**
 * One watch per folder for the whole app. Android keeps one observer per folder in a process: with a second one, of the
 * notifications beside the screen, the first hears nothing any more, and when one stops both can be over.
 */
private class FolderWatch(val folder: File) : FileObserver(folder, CHANGES) {
    val tells = CopyOnWriteArrayList<(String?) -> Unit>()

    override fun onEvent(event: Int, path: String?) {
        // The folder is gone or moved: who asks again gets a new watch.
        if (event and OVER != 0) synchronized(watches) { if (watches[folder] === this) watches.remove(folder) }
        if (isChange(event)) tells.forEach { it(path) }
    }

    companion object {
        const val CHANGES = CREATE or CLOSE_WRITE or MOVED_TO or DELETE or DELETE_SELF or MOVE_SELF
        const val OVER = DELETE_SELF or MOVE_SELF or 0x8000 // Android's word that the watch ended
    }
}

private val watches = HashMap<File, FolderWatch>()

/** Ends the part of one listener. */
fun interface Watching {
    fun stopWatching()
}

/** Calls [tell] with the name of what changed in [folder], not on the main thread. */
fun watchFolder(folder: File, tell: (String?) -> Unit): Watching = synchronized(watches) {
    val watch = watches.getOrPut(folder) { FolderWatch(folder) }
    watch.tells += tell
    watch.startWatching() // does nothing when it runs already
    Watching {
        synchronized(watches) {
            watch.tells -= tell
            if (watch.tells.isEmpty()) {
                watch.stopWatching()
                if (watches[folder] === watch) watches.remove(folder)
            }
        }
    }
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
