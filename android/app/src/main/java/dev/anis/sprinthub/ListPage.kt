package dev.anis.sprinthub

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Duration
import java.time.LocalDate
import java.time.OffsetDateTime

/** Under *Tomorrow*: how many projects the plan of [day] has, and the deadlines that are over. */
fun planText(state: State, day: LocalDate, today: LocalDate): String {
    val lanes = state.plan.find { it.date == day }?.lanes.orEmpty().size
    val late = state.deadlines.count { it.date < today }
    val planned = if (lanes == 0) "nothing planned" else count(lanes, "project")
    return planned + if (late == 0) "" else ", ${count(late, "deadline")} late"
}

/** The run of [project] that waits for room, unless Claude waits for Anis there: that comes first. */
fun listWait(project: Project, lines: List<Waiting>): Wait? =
    project.bulk.firstNotNullOfOrNull { it.wait }?.takeIf { lines.none { it.asks && it.project == project.id } }

/** The line under a project in the list: what waits for him, else what waits for room, else what runs, else what is left. */
fun listLine(project: Project, lines: List<Waiting>): String =
    listWait(project, lines)?.let(::waitLine)
        ?: lines.firstOrNull { it.project == project.id }?.text
        ?: project.groups.flatMap { it.steps }.find { it.run != null }?.let { "${it.step} running" }
        ?: leftText(project)

/** Everything of all projects. [open] are the ids of the tabs, in their order. */
@Composable
fun ListPage(
    seen: Seen,
    open: List<String>,
    now: OffsetDateTime,
    folder: String,
    onClose: (Project) -> Unit,
    go: (String) -> Unit,
) {
    val phone = LocalPhone.current
    Screen(seen, folder) {
        val state = seen.state ?: return@Screen
        val projects = state.projects.associateBy { it.id }
        val lines = waiting(state.projects, phone.taps, phone.link)
        if (isOld(state.writtenAt, now)) item(key = "old") { Warn(seenText(state.writtenAt, now)) }
        heading(if (lines.isEmpty()) "Needs you" else "Needs you ${lines.size}")
        item(key = "needs") {
            if (lines.isEmpty()) {
                Words("Nothing waits for you.", color = Ink.soft)
            } else {
                Rows {
                    for (line in lines) {
                        val project = projects.getValue(line.project)
                        ListRow(
                            project,
                            line.text,
                            Ink.yellow,
                                mark = if (line.text.endsWith("asks you")) "?" else "!",
                            end = line.since?.let { span(Duration.between(it, now).coerceAtLeast(Duration.ZERO)) },
                            last = line === lines.last(),
                        ) { go(line.place) }
                    }
                }
            }
        }
        heading("Plan")
        item(key = "plan") {
            val today = now.toLocalDate()
            val offset = opensOn(now)
            Rows {
                ItemRow(
                    if (offset == 0) "Today" else "Tomorrow",
                    number = ">>",
                    under = planText(state, today.plusDays(offset.toLong()), today),
                    last = true,
                ) { go(DAY) }
            }
        }
        if (state.projects.isEmpty()) {
            heading("Projects")
            item(key = "none") { Words("The laptop has no projects yet.", color = Ink.soft) }
            return@Screen
        }
        val parts = listOf(
            "Open" to open.mapNotNull(projects::get),
            "Closed" to state.projects.filter { it.id !in open },
        )
        for ((name, of) in parts) {
            heading(name)
            item(key = name) {
                if (of.isEmpty()) {
                    Words(if (name == "Open") "No tab is open." else "None.", color = Ink.soft)
                } else {
                    Rows {
                        for (project in of) {
                            val asks = lines.any { it.project == project.id } && listWait(project, lines) == null
                            ListRow(
                                project,
                                listLine(project, lines),
                                if (asks) Ink.yellow else stateColor(project.state),
                                last = project === of.last(),
                                onClose = if (name == "Open") ({ onClose(project) }) else null,
                            ) { go("$PROJECT:${project.id}") }
                        }
                    }
                }
            }
        }
    }
}

/** Icon, name and one line. With [onClose] the x beside it. */
@Composable
private fun ListRow(
    project: Project,
    line: String,
    color: Color,
    end: String? = null,
    /** Drawn before the line; a screen reader skips it. */
    mark: String? = null,
    last: Boolean = false,
    onClose: (() -> Unit)? = null,
    onClick: () -> Unit,
) {
    val rule = Ink.line
    Row(
        Modifier.fillMaxWidth().drawBehind { if (!last) drawRect(rule, Offset(0f, size.height - 1.dp.toPx())) },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Row(
            Modifier
                .weight(1f)
                .clickable(role = Role.Button, onClick = onClick)
                .semantics(mergeDescendants = true) {}
                .heightIn(min = 56.dp)
                .padding(vertical = 8.dp),
            Arrangement.spacedBy(11.dp),
            Alignment.CenterVertically,
        ) {
            Tag(project)
            Column(Modifier.weight(1f)) {
                Words(project.name, lines = 1)
                Words(
                    if (mark == null) line else "$mark $line",
                    Modifier.clearAndSetSemantics { contentDescription = line },
                    color,
                    13.sp,
                    lines = 2,
                    mono = true,
                )
            }
            if (end != null) Words(end, color = Ink.soft, size = 13.sp, mono = true)
        }
        if (onClose != null) SignButton(Sign.CLOSE, "Close the tab of ${project.name}", onClick = onClose)
    }
}
