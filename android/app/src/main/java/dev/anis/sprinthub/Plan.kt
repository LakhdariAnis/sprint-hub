package dev.anis.sprinthub

import androidx.compose.foundation.clickable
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
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

/** The day the tab opens on, in days from today: until 05:00 the day Anis means is the one about to start. */
fun opensOn(now: OffsetDateTime): Int = if (now.hour < 5) 0 else 1

/** One project on the Plan tab. [lane] null: it is not in the plan of the day. */
class PlanRow(val project: Project, val lane: Lane?, val goals: List<String>, val waiting: Boolean)

/** The projects of the day's plan in their order, with what this phone sent on top, then the ones that could join. */
fun planRows(state: State, day: Day, taps: List<Tap>): List<PlanRow> {
    val sent = taps.filter { it.action == "plan" && it.waiting && it.date == day.date.toString() }
    val lanes = LinkedHashMap(day.lanes.associateBy { it.project })
    // In the order sent: the newest of one project wins, a new one is added at the end, as the laptop does it.
    for (tap in sent) {
        val goal = tap.goal.orEmpty()
        lanes[tap.project] = Lane(tap.project, tap.mode.orEmpty(), goal, stepTitle(state, tap.project, goal))
    }
    val projects = state.projects.associateBy { it.id }
    val others = state.projects.map { it.id }.filter { it !in lanes && !day.goals[it].isNullOrEmpty() }
    return (lanes.keys + others).mapNotNull { id ->
        val project = projects[id] ?: return@mapNotNull null
        PlanRow(project, lanes[id], day.goals[id].orEmpty(), sent.any { it.project == id })
    }
}

fun stepTitle(state: State, project: String, step: String): String? =
    state.projects.find { it.id == project }?.groups?.flatMap { it.steps }?.find { it.step == step }?.title

fun modeText(mode: String): String = if (mode == "with-me") "with me" else mode

fun planFields(date: String, project: String, mode: String, goal: String): Map<String, Any?> =
    linkedMapOf("date" to date, "project" to project, "mode" to mode, "goal" to goal)

@Composable
fun PlanPage(seen: Seen, now: OffsetDateTime, folder: String) {
    val phone = LocalPhone.current
    // Null: Anis has not chosen, the clock does.
    var chosen by rememberSaveable { mutableStateOf<Int?>(null) }
    val offset = chosen ?: opensOn(now)
    val state = seen.state
    val date = now.toLocalDate().plusDays(offset.toLong())
    val day = state?.plan?.find { it.date == date }
    val rows = if (state != null && day != null) planRows(state, day, phone.taps) else emptyList()
    val refused = phone.taps.filter { (it.action == "plan" || it.action == "deadline") && it.result == "refused" }
    Screen(seen, folder) {
        if (state == null) return@Screen
        item(key = "days") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((n, name) in listOf("Today", "Tomorrow").withIndex()) {
                    Button(name, Modifier.weight(1f).semantics { selected = n == offset }, main = n == offset) { chosen = n }
                }
            }
        }
        if (refused.isNotEmpty()) item(key = "refused") { Refused(refused) }
        if (day == null) {
            item(key = "no day") { Words("The laptop has not sent this day yet.", color = Ink.soft) }
        } else if (rows.isEmpty()) {
            item(key = "no rows") { Words("No project has a step to plan.", color = Ink.soft) }
        }
        items(rows, key = { "plan:$date/${it.project.id}" }) { LaneCard(state, date.toString(), it) }
        heading("Deadlines")
        if (state.deadlines.isEmpty()) item(key = "no deadlines") { Words("No deadline is open.", color = Ink.soft) }
        items(state.deadlines, key = { "deadline:${deadlineKey(it)}" }) { DeadlineCard(it, now.toLocalDate()) }
    }
}

@Composable
private fun LaneCard(state: State, date: String, row: PlanRow) {
    val phone = LocalPhone.current
    val (project, lane) = row.project to row.lane
    var choosing by rememberSaveable(date, project.id) { mutableStateOf(false) }
    fun save(mode: String, goal: String) = phone.send("plan", planFields(date, project.id, mode, goal))
    Card {
        Head(project, project.name, lane?.let { modeText(it.mode) } ?: "Not in the plan")
        lane?.let { Words("Goal: ${listOfNotNull(it.goal, it.title).joinToString(" ")}", size = 15.sp) }
        if (row.waiting) Words("Saved here, waiting for the laptop", color = Ink.yellow, size = 14.sp)
        if (phone.link != Link.READY || row.goals.isEmpty()) return@Card
        if (choosing) {
            Column {
                for (goal in row.goals) {
                    val on = goal == lane?.goal
                    val name = "$goal ${stepTitle(state, project.id, goal).orEmpty()}"
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .heightIn(min = 48.dp)
                            .clickable(role = Role.RadioButton) {
                                choosing = false
                                if (!on) save(lane?.mode ?: "with-me", goal)
                            }
                            .semantics { selected = on }
                            .padding(vertical = 8.dp),
                        Alignment.CenterStart,
                    ) {
                        Words(
                            "${if (on) "(o)" else "( )"} $name",
                            Modifier.clearAndSetSemantics { contentDescription = name },
                            color = if (on) Ink.accent else Ink.text,
                            size = 14.sp,
                            mono = true,
                        )
                    }
                }
            }
            Button("Cancel") { choosing = false }
            return@Card
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(if (lane == null) "Choose a goal" else "Change goal", Modifier.weight(1f), main = lane != null) {
                choosing = true
            }
            // The laptop leaves out a lane whose goal can no longer be one: choose a new goal first.
            if (lane != null && lane.goal in row.goals) {
                val other = if (lane.mode == "with-me") "alone" else "with-me"
                Button(modeText(other).replaceFirstChar { it.uppercase() }, Modifier.weight(1f)) { save(other, lane.goal) }
            }
        }
    }
}
