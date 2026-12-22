package dev.anis.sprinthub

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

/** One project: what needs Anis, then its open sprints and steps. */
@Composable
fun ProjectPage(
    seen: Seen,
    project: Project?,
    now: OffsetDateTime,
    folder: String,
    onReport: (String) -> Unit,
) = Screen(seen, folder) {
    if (project == null) {
        item(key = "gone") { Words("This project is not there any more.", color = Ink.soft) }
        return@Screen
    }
    item(key = "project") {
        Card(Modifier.semantics(mergeDescendants = true) {}) {
            Head(project, project.name, leftText(project), project.state, stateColor(project.state))
            project.done?.let { Bar(it, projectColor(project.color)) }
        }
    }
    if (project.needs.isNotEmpty()) {
        heading("Needs you")
        items(project.needs, key = { "need:${it.key}" }) { NeedCard(it, project, now, onReport) }
    }
    for (group in project.groups) {
        heading(groupTitle(group), groupText(group))
        items(group.steps, key = { "step:${it.key}" }) { StepCard(it, project, onReport) }
    }
    if (project.groups.isEmpty()) {
        item(key = "no steps") { Words("No open step to show.", color = Ink.soft) }
    }
}

@Composable
private fun StepCard(step: Step, project: Project, onReport: (String) -> Unit) = Card(
    Modifier.opens(step.report?.let { { onReport(step.key) } }),
) {
    Column {
        Words("${step.step} ${step.title}", bold = true)
        Words(stepText(step), color = Ink.soft, size = 14.sp)
    }
    if (step.run != null && step.tasks > 0) Bar(step.tasksDone.toFloat() / step.tasks, projectColor(project.color))
    if (step.report != null) ReadIt()
}
