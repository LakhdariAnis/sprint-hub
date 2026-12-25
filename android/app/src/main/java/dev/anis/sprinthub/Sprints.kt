package dev.anis.sprinthub

import java.io.File
import java.io.IOException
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

/** Where a sprint stands: the one Anis works on, one before it that still has open steps, those that come later,
 * the finished ones. */
enum class When { NOW, OPEN, LATER, DONE }

/** One sprint of a project. [group]: its open steps. [old]: the reports of its approved steps that no row of it has. */
class Panel(val sprint: Int?, val goal: String?, val time: When, val group: Group?, val old: List<Old>)

/** All sprints of [project]: those of its table, of its steps and of its old reports. */
fun panels(project: Project, old: List<Old>): List<Panel> {
    val groups = project.groups.associateBy { it.sprint }
    val rows = project.rows.associateBy { it.sprint }
    val open = project.groups.flatMap { it.steps }.map { it.step }.toSet()
    val reports = old.filter { it.step !in open }.groupBy { it.sprint }
    val current = project.sprint
    val numbers = (listOfNotNull(current) + groups.keys + rows.keys + reports.keys).distinct()
    val panels = numbers.map { n ->
        val group = groups[n]
        val before = current != null && n != null && n < current
        val time = when {
            n != null && n == current -> When.NOW
            group != null -> if (before) When.OPEN else When.LATER
            rows[n]?.closed == true || reports[n] != null || before -> When.DONE
            else -> When.LATER
        }
        val own = reports[n].orEmpty().sortedWith(compareBy<Old> { it.step.length }.thenBy { it.step })
        Panel(n, rows[n]?.goal, time, group, own)
    }
    // The current one, those that come later counting up, then all earlier ones newest first, open or not.
    fun part(panel: Panel) = when (panel.time) {
        When.NOW -> 0
        When.LATER -> 1
        When.OPEN, When.DONE -> 2
    }
    return panels.sortedWith(
        compareBy<Panel> { part(it) }.thenBy(nullsLast()) { panel ->
            panel.sprint?.let { if (part(panel) == 2) -it else it }
        },
    )
}

/** Open before Anis tapped it: the one he works on, and every one with a step that runs or waits for him. */
fun opensByItself(panel: Panel, project: Project, taps: List<Tap>): Boolean = panel.time == When.NOW ||
    panel.group?.steps.orEmpty().any { step ->
        step.run != null || toRead(step, taps) || project.needs.any { it.step == step.step }
    }

/** At the end of the line of a sprint. */
fun panelEnd(panel: Panel, project: Project, taps: List<Tap>): String {
    val read = panel.group?.steps.orEmpty().count { toRead(it, taps) }
    val toRead = "$read to read".takeIf { read > 0 }
    // The hours are those of the current sprint: they stay, also with something to read.
    if (panel.time == When.NOW) {
        return listOfNotNull(toRead, project.hoursLeft?.let(::hoursText)).joinToString(", ").ifEmpty { "now" }
    }
    return toRead ?: when (panel.time) {
        When.DONE -> "done"
        When.LATER -> "later"
        else -> "open"
    }
}
