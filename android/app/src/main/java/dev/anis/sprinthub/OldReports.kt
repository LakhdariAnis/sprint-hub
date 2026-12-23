package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import java.io.File
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject

/** The report of an approved step. */
class Old(val step: String, val title: String, val sprint: Int?)

/** `phone/reports/<project>.json`, newest first. Throws [JSONException] when it is not one this app can read. */
fun parseOld(text: String): List<Old> {
    val root = JSONObject(text)
    if (root.getInt("version") > VERSION) throw JSONException("newer")
    return root.objects("reports").map {
        Old(it.getString("step"), it.getString("title"), it.orNull("sprint") { key -> getInt(key) })
    }.distinctBy { it.step }
}

/** Not on the main thread. Empty: the project has none. Null: the file cannot be read. */
fun loadOld(vault: File, project: String): List<Old>? {
    // As for a report: an id that is not a plain folder name leads nowhere.
    if (project in setOf("", ".", "..") || '/' in project) return emptyList()
    return try {
        inFolder(File(vault, "phone/reports"), "$project.json")?.takeIf { it.isFile }?.let { parseOld(it.readText()) }.orEmpty()
    } catch (_: IOException) {
        null
    } catch (_: JSONException) {
        null
    }
}

@Composable
fun OldReports(seen: Seen, project: Project?, folder: String, go: (String) -> Unit) {
    var read by remember(folder, project?.id) { mutableStateOf<Result<List<Old>?>?>(null) }
    // A new state file comes with every change of the reports too.
    LaunchedEffect(folder, project?.id, seen) {
        read = Result.success(withContext(Dispatchers.IO) { loadOld(File(folder), project?.id.orEmpty()) })
    }
    Screen(seen, folder) {
        val old = (read ?: return@Screen).getOrNull()
        if (old == null) {
            item(key = "broken") { Words("The list from the laptop cannot be read.", color = Ink.yellow) }
        } else if (old.isEmpty()) {
            item(key = "none") { Nothing("No old reports", "Reports of approved sprints come here.") }
        } else {
            for ((sprint, reports) in old.groupBy { it.sprint }) {
                heading(sprint?.let { "Sprint $it" } ?: "No sprint")
                item(key = "sprint $sprint") {
                    Rows {
                        for (each in reports) {
                            ItemRow(each.title, Mark.CHECKED, each.step, last = each === reports.last()) {
                                go("$REPORT:${project?.id}/${each.step}")
                            }
                        }
                    }
                }
            }
        }
    }
}
