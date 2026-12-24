package dev.anis.sprinthub

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.webkit.MimeTypeMap
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject

/**
 * A file Claude made for Anis, of `phone/files.json` (docs/phone-format.md). [of] is the step's key or the chat.
 * [path]: the copy in the vault, null: it is only on the laptop, and [why] says so.
 */
data class Made(val of: String, val name: String, val size: Long, val at: OffsetDateTime, val path: String?, val why: String?)

/** Empty when the text is not a list this app can read: the files never hide the rest. */
fun parseFiles(text: String): List<Made> = try {
    val root = JSONObject(text)
    if (root.getInt("version") > VERSION) {
        emptyList()
    } else {
        root.objects("files").map {
            Made(
                of = it.orNull("chat") { key -> getString(key) } ?: "${it.getString("project")}/${it.getString("step")}",
                name = it.getString("name"),
                size = it.getLong("size"),
                at = OffsetDateTime.parse(it.getString("at")),
                path = it.orNull("path") { key -> getString(key) },
                why = it.orNull("why") { key -> getString(key) },
            )
        }.distinctBy { it.of to it.name }
    }
} catch (_: JSONException) {
    emptyList()
} catch (_: DateTimeParseException) {
    emptyList()
}

/** "340 KB", "1.2 MB". */
fun sizeText(size: Long): String = when {
    size < 1000 -> "$size B"
    size < 999_500 -> "${(size + 500) / 1000} KB"
    else -> String.format(Locale.US, "%.1f MB", size / 1e6)
}

/** The copy, once all of it is on this phone. Never a file outside its folder. */
fun copyOf(vault: File, made: Made): File? {
    val name = made.path?.substringAfter("phone/files/", "").orEmpty()
    if (name.isEmpty() || '/' in name) return null
    return try {
        inFolder(File(vault, "phone/files"), name)?.takeIf { it.isFile && it.length() == made.size }
    } catch (_: IOException) {
        null
    }
}

/** What stands under the name. */
fun madeText(made: Made, here: Boolean): String = when {
    made.path == null -> "${sizeText(made.size)}, ${made.why ?: "only on the laptop"}"
    here -> sizeText(made.size)
    else -> "${sizeText(made.size)}, on its way to this phone"
}

/** The rows of the files, one under the other. */
@Composable
fun MadeRows(vault: File, files: List<Made>, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var change by remember { mutableIntStateOf(0) }
    var here by remember { mutableStateOf<Set<Made>?>(null) }
    var problem by remember { mutableStateOf<Pair<Made, String>?>(null) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { change++ }
    Watch(File(vault, "phone/files"), change) { change++ }
    LaunchedEffect(files, change) {
        here = withContext(Dispatchers.IO) { files.filter { copyOf(vault, it) != null }.toSet() }
    }
    fun give(made: Made, how: (Context, File) -> Unit) {
        scope.launch {
            val why = try {
                val file = withContext(Dispatchers.IO) { handOver(context.cacheDir, vault, made) }
                if (file == null) "not on this phone any more" else null.also { how(context, file) }
            } catch (_: ActivityNotFoundException) {
                "no app on this phone opens it"
            } catch (_: IOException) {
                "the phone has no room to hand it over"
            }
            problem = why?.let { made to it }
        }
    }
    Column(modifier.fillMaxWidth().panel()) {
        for (made in files) {
            val there = here?.contains(made) != false // not looked yet: as it will almost always be
            val line = Ink.line
            Row(
                Modifier.fillMaxWidth().drawBehind {
                    if (made !== files.last()) drawRect(line, Offset(0f, size.height - 1.dp.toPx()), size.copy(height = 1.dp.toPx()))
                },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val ready = made.path != null && there
                Column(
                    Modifier
                        .weight(1f)
                        .then(
                            if (ready) {
                                Modifier.clickable(role = Role.Button, onClickLabel = "Open") { give(made, ::openFile) }
                            } else {
                                Modifier.semantics(mergeDescendants = true) {}
                            },
                        )
                        .heightIn(min = 54.dp)
                        .padding(horizontal = 14.dp, vertical = 7.dp),
                    Arrangement.Center,
                ) {
                    Words(made.name)
                    Words(madeText(made, there), color = Ink.soft, size = 13.sp, mono = true)
                    problem?.takeIf { it.first == made }?.let { (_, why) ->
                        Words(why, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, Ink.orange, 13.sp, mono = true)
                    }
                }
                if (ready) SignButton(Sign.SHARE, "Send ${made.name}") { give(made, ::shareFile) }
            }
        }
    }
}

private const val KEPT = 24 * 60 * 60 * 1000L

/**
 * A copy with its real name in the app's own storage, for the app that gets it. That one may read this one file and
 * nothing of the vault, and keeps it when the laptop takes the other away. Null: the file is not here.
 */
fun handOver(cache: File, vault: File, made: Made, now: Long = System.currentTimeMillis()): File? {
    val from = copyOf(vault, made) ?: return null
    if (made.name.isEmpty() || made.name == "." || made.name == ".." || '/' in made.name) return null
    val out = File(cache, "out")
    // Not at once: a mail he is still writing reads it when it is sent.
    out.listFiles()?.filter { now - it.lastModified() > KEPT }?.forEach { it.deleteRecursively() }
    val folder = generateSequence(now) { it + 1 }.map { File(out, "$it") }.first { !it.exists() }
    folder.mkdirs()
    return from.copyTo(File(folder, made.name))
}

private fun Context.uriOf(file: File) = FileProvider.getUriForFile(this, "$packageName.camera", file)

private fun typeOf(file: File) =
    MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "application/octet-stream"

private fun openFile(context: Context, file: File) = context.startActivity(
    Intent(Intent.ACTION_VIEW)
        .setDataAndType(context.uriOf(file), typeOf(file))
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
)

/** Android's own menu. */
private fun shareFile(context: Context, file: File) {
    val uri = context.uriOf(file)
    val send = Intent(Intent.ACTION_SEND)
        .setType(typeOf(file))
        .putExtra(Intent.EXTRA_STREAM, uri)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    // The permission goes with the clip; the menu shows its name and picture.
    send.clipData = ClipData.newUri(context.contentResolver, file.name, uri)
    context.startActivity(
        Intent.createChooser(send, null)
            // This app takes pictures from others: not its own.
            .putExtra(Intent.EXTRA_EXCLUDE_COMPONENTS, arrayOf(ComponentName(context, MainActivity::class.java))),
    )
}
