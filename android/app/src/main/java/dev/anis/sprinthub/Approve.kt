package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog

/** What a sprint card says about approving: a button, why not, or nothing yet. */
sealed interface Approval {
    data class Offer(val fields: Map<String, Any?>) : Approval
    data class Blocked(val why: String) : Approval
}

/** Only a sprint that is approved as a whole, with every step checked and nothing on its way. */
fun approval(project: String, group: Group, taps: List<Tap>, link: Link): Approval? {
    val sprint = group.sprint
    if (sprint == null || group.review != "sprint" || group.checked != group.total) return null
    if (link != Link.READY || taps.any { it.waiting && it.project == project && it.sprint == sprint }) return null
    // A step with a tap on its way can still change.
    if (group.steps.any { taps.waitingFor(project, it.step, sprint) != null }) return null
    group.whyNot?.let { return Approval.Blocked(it) }
    val steps = group.steps.sortedBy { it.step }.associate { it.step to it.doneAt }
    return Approval.Offer(linkedMapOf("project" to project, "sprint" to sprint, "steps" to steps))
}

@Composable
fun ApproveSprint(project: Project, group: Group) {
    val phone = LocalPhone.current
    when (val approval = approval(project.id, group, phone.taps, phone.link)) {
        null -> {}
        is Approval.Blocked -> Words("Cannot be approved yet: ${approval.why}", color = Ink.orange, size = 14.sp)
        is Approval.Offer -> AskOnce(
            button = "Approve sprint ${group.sprint}",
            title = "Approve ${project.name}, sprint ${group.sprint}?",
            text = "The laptop merges it into ${group.base}. It does not push.",
            main = true,
        ) { phone.send("approve_sprint", approval.fields) }
    }
}

/** A button that asks once before it does it. */
@Composable
fun AskOnce(button: String, title: String, text: String, main: Boolean = false, onYes: () -> Unit) {
    var asking by rememberSaveable(title) { mutableStateOf(false) }
    Button(button, main = main) { asking = true }
    if (!asking) return
    Dialog(onDismissRequest = { asking = false }) {
        Card {
            Words(title, size = 18.sp, bold = true)
            Words(text)
            Button("Approve", main = true) {
                asking = false
                onYes()
            }
            Button("Cancel") { asking = false }
        }
    }
}
