package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/** The day the page opens on, in days from today: until 05:00 the day Anis means is the one about to start. */
fun opensOn(now: OffsetDateTime): Int = if (now.hour < 5) 0 else 1

private val DATE = DateTimeFormatter.ofPattern("EEEE d MMMM", Locale.ENGLISH)

fun dateText(date: LocalDate): String = date.format(DATE)

/** One project of the plan. [lane] null: it is not in the plan of the day. */
class PlanRow(val project: Project, val lane: Lane?, val goals: List<String>, val waiting: Boolean)

/** The projects of the day's plan in their order, with what this phone sent on top, then the ones that could join. */
fun planRows(state: State, day: Day, taps: List<Tap>, held: Set<String> = emptySet()): List<PlanRow> {
    val sent = taps.filter { it.action == "plan" && it.waiting && it.date == day.date.toString() }
    val lanes = LinkedHashMap(day.lanes.associateBy { it.project })
    // In the order sent: the newest of one project wins, a new one is added at the end, as the laptop does it.
    for (tap in sent) {
        val goal = tap.goal
        if (goal == null) {
            lanes.remove(tap.project)
        } else {
            lanes[tap.project] = Lane(tap.project, tap.mode.orEmpty(), goal, stepTitle(state, tap.project, goal))
        }
    }
    val projects = state.projects.associateBy { it.id }
    val others = state.projects.map { it.id }.filter { it !in lanes && !day.goals[it].isNullOrEmpty() }
    return (lanes.keys + others).mapNotNull { id ->
        // Taken out and still in its Undo time: neither a lane nor one to add.
        if (takeOutKey(day.date.toString(), id) in held) return@mapNotNull null
        val project = projects[id] ?: return@mapNotNull null
        PlanRow(project, lanes[id], day.goals[id].orEmpty(), sent.any { it.project == id })
    }
}

/** How a lane in its Undo time stands in [Phone.held]. */
fun takeOutKey(date: String, project: String) = "plan/$date/$project"

/** The goals on the screen: the next three, and the chosen one wherever it is. */
fun shownGoals(goals: List<String>, chosen: String?, all: Boolean): List<String> =
    if (all) goals else goals.filterIndexed { n, goal -> n < GOALS || goal == chosen }

private const val GOALS = 3

fun stepTitle(state: State, project: String, step: String): String? =
    state.projects.find { it.id == project }?.groups?.flatMap { it.steps }?.find { it.step == step }?.title

fun modeText(mode: String): String = if (mode == "with-me") "with me" else mode

/** [goal] null: the project is taken out of the day. */
fun planFields(date: String, project: String, mode: String, goal: String?): Map<String, Any?> =
    linkedMapOf("date" to date, "project" to project, "mode" to mode, "goal" to goal)

@Composable
fun PlanPage(seen: Seen, now: OffsetDateTime, folder: String, offset: Int, onDay: (Int) -> Unit) {
    val phone = LocalPhone.current
    val state = seen.state
    val date = now.toLocalDate().plusDays(offset.toLong())
    val day = state?.plan?.find { it.date == date }
    val rows = if (state != null && day != null) planRows(state, day, phone.taps, phone.held) else emptyList()
    val (lanes, rest) = rows.partition { it.lane != null }
    val refused = phone.taps.filter { (it.action == "plan" || it.action == "deadline") && it.result == "refused" }
    Screen(seen, folder) {
        if (state == null) return@Screen
        item(key = "days") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((n, name) in listOf("Today", "Tomorrow").withIndex()) {
                    Button(name, Modifier.weight(1f).semantics { selected = n == offset }, main = n == offset) { onDay(n) }
                }
            }
        }
        if (refused.isNotEmpty()) item(key = "refused") { Refused(refused) }
        if (day == null) {
            item(key = "no day") { Words("The laptop has not sent this day yet.", color = Ink.soft) }
        } else if (lanes.isEmpty()) {
            item(key = "no rows") {
                val add = rest.isNotEmpty() && phone.link == Link.READY
                Words(if (add) "Nothing planned. Add a project." else "Nothing planned.", color = Ink.soft)
            }
        }
        items(lanes, key = { "plan:$date/${it.project.id}" }) { LaneCard(state, date.toString(), it) }
        if (rest.isNotEmpty() && phone.link == Link.READY) {
            item(key = "add:$date") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (row in rest) {
                        Button(row.project.name, mark = "+", asIs = true, say = "Add ${row.project.name}") {
                            phone.send("plan", planFields(date.toString(), row.project.id, "alone", row.goals.first()))
                        }
                    }
                }
            }
        }
        heading("Deadlines")
        item(key = "deadlines") {
            if (state.deadlines.isEmpty()) {
                Words("No deadline is open.", color = Ink.soft)
            } else {
                Rows {
                    for (deadline in state.deadlines) {
                        DeadlineRow(deadline, now.toLocalDate(), last = deadline === state.deadlines.last())
                    }
                }
            }
        }
        if (phone.link == Link.READY) item(key = "saved") { Words("Saved by itself.", color = Ink.soft, size = 13.sp) }
    }
}

/** One project of the day: who works, take out, and the steps that can be its goal. */
@Composable
private fun LaneCard(state: State, date: String, row: PlanRow) {
    val phone = LocalPhone.current
    val project = row.project
    val lane = row.lane ?: return
    val can = phone.link == Link.READY
    // The laptop leaves out a lane whose goal can no longer be one.
    val gone = lane.goal !in row.goals
    var all by rememberSaveable(date, project.id) { mutableStateOf(false) }
    fun save(mode: String, goal: String) = phone.send("plan", planFields(date, project.id, mode, goal))
    Column(Modifier.fillMaxWidth().panel().padding(horizontal = 10.dp, vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Tag(project)
            Words(project.name, Modifier.weight(1f), bold = true, lines = 2)
            val mode = modeText(lane.mode)
            val other = if (lane.mode == "with-me") "alone" else "with-me"
            val change = if (can && !gone) {
                Modifier.clip(Corner).clickable(onClickLabel = "Change to ${modeText(other)}", role = Role.Button) {
                    save(other, lane.goal)
                }
            } else {
                Modifier
            }
            Box(change.heightIn(min = 48.dp).padding(horizontal = 8.dp), Alignment.Center) {
                Words(mode, color = Ink.soft, size = 13.sp, mono = true)
            }
            if (can) SignButton(Sign.CLOSE, "Take ${project.name} out") { phone.takeOut(date, project.id) }
        }
        if (row.waiting) Words("Waits for the laptop", color = Ink.yellow, size = 14.sp)
        if (gone) {
            val next = if (row.goals.isEmpty()) "No step is left, take it out." else "Pick another one."
            Words("Goal ${lane.goal} is gone. $next", color = Ink.orange, size = 14.sp)
        }
        for (goal in shownGoals(row.goals, lane.goal, all)) {
            GoalRow(goal, stepTitle(state, project.id, goal).orEmpty(), goal == lane.goal, can) { save(lane.mode, goal) }
        }
        val more = row.goals.size - shownGoals(row.goals, lane.goal, false).size
        if (more > 0) Button(if (all) "Fewer steps" else count(more, "more step"), Modifier.padding(top = 4.dp)) { all = !all }
    }
}

@Composable
private fun GoalRow(goal: String, title: String, on: Boolean, can: Boolean, pick: () -> Unit) = Row(
    Modifier
        .fillMaxWidth()
        .clip(Corner)
        .background(if (on) Ink.text.copy(alpha = 0.09f) else Color.Transparent)
        .selectable(selected = on, enabled = can, role = Role.RadioButton) { if (!on) pick() }
        .heightIn(min = 48.dp)
        .padding(horizontal = 4.dp, vertical = 8.dp),
    Arrangement.spacedBy(9.dp),
    Alignment.CenterVertically,
) {
    Words(if (on) "(o)" else "( )", Modifier.clearAndSetSemantics {}, if (on) Ink.accent else Ink.soft, 13.sp, mono = true)
    Words(goal, color = Ink.soft, size = 13.sp, mono = true)
    Words(title, Modifier.weight(1f))
    if (on) Words("goal", Modifier.clearAndSetSemantics {}, Ink.soft, 13.sp, mono = true)
}
