package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.Normalizer
import java.time.OffsetDateTime
import java.time.ZoneId
import java.util.Locale

/** The most characters hubd takes in a name. */
private const val MOST_NAME = 60

/** Where the phone keeps the name until the project is sent. */
private const val NAME = "newproject:name"

/** The home folder of each kind, as hubd has them. */
val KINDS = linkedMapOf("personal" to "~/Projects", "work" to "~/Work")

private val ACCENTS = Regex("\\p{M}+")
private val OTHERS = Regex("[^a-z0-9]+")
private val HIDDEN = Regex("\\p{C}")

/** The folder hubd makes for a project, which is its id too: `safe_folder` in init.py. */
fun folderName(name: String): String = Normalizer.normalize(name, Normalizer.Form.NFKD).replace(ACCENTS, "")
    .lowercase(Locale.ROOT).replace(OTHERS, "-").trim('-')

/** One line, no characters that nobody sees, not longer than hubd takes. */
fun typedName(text: String): String = text.replace(HIDDEN, "").take(MOST_NAME)

/** Why a project cannot get this name, as far as the phone knows; null: send it. */
fun nameProblem(name: String, projects: List<Project>, taps: List<Tap>): String? {
    val folder = folderName(name)
    val there = projects.find { folder == folderName(it.id) || folder == folderName(it.name) }
    return when {
        name.isBlank() -> "Give it a name first."
        '/' in name || '\\' in name -> "A name has no / or \\ in it."
        name.trim().startsWith('.') -> "A name does not start with a dot."
        folder.isEmpty() -> "Use at least one letter from a to z, or a digit: the folder gets it."
        there != null -> "There is already a project ${there.name}. Take another name."
        taps.any { it.action == "new_project" && it.waiting && folderName(it.name.orEmpty()) == folder } ->
            "This project is on its way to the laptop already."
        else -> null
    }
}

fun newProjectFields(name: String, kind: String, text: String) =
    linkedMapOf("name" to name.trim(), "kind" to kind, "text" to text.trim(), "pictures" to emptyList<String>())

/** The new projects of this phone that wait for the laptop, or that it refused. Newest first. */
fun newProjects(taps: List<Tap>, now: OffsetDateTime, zone: ZoneId): List<TalkRow> =
    taps.filter { it.action == "new_project" && it.result != "done" }.sortedByDescending { it.id }.map {
        TalkRow(it.id, it.name.orEmpty(), atText(it.madeAt, now, zone), messageState(it, now, zone), true)
    }

/** The name, for whom, the folder it gets, and what it should be in the field at the bottom. */
@Composable
fun NewProjectPage(state: State?, now: OffsetDateTime, modifier: Modifier = Modifier, go: (String) -> Unit, onSent: (Tap) -> Unit) {
    val phone = LocalPhone.current
    var name by rememberSaveable { mutableStateOf(phone.draft(NAME)) }
    var kind by rememberSaveable { mutableStateOf(KINDS.keys.first()) }
    var problem by rememberSaveable { mutableStateOf<String?>(null) }
    val rows = remember(phone.taps, now) { newProjects(phone.taps, now, ZoneId.systemDefault()) }
    Column(modifier.fillMaxSize()) {
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(14.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item(key = "name") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Words("name", color = Ink.soft, size = 13.sp, mono = true)
                    TextBox(name, "Name, like bird house", {
                        name = typedName(it)
                        problem = null
                        phone.saveDraft(NAME, name)
                    })
                    problem?.let {
                        Words(it, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, Ink.orange, 15.sp)
                    }
                }
            }
            item(key = "kind") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Words("for", color = Ink.soft, size = 13.sp, mono = true)
                    Picks(KINDS.keys.toList(), kind, { it }) { kind = it }
                    Words("folder ${KINDS[kind]}/${folderName(name).ifEmpty { "..." }}", color = Ink.soft, size = 13.sp, mono = true)
                }
            }
            if (rows.isNotEmpty()) {
                item(key = "waiting") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Headline("Not made yet")
                        TalkRows(rows, go)
                    }
                }
            }
        }
        FieldBar {
            SendField("newproject", "what should it be?", onSent = {
                name = "" // the page keeps it too, and the next project would start with it
                phone.saveDraft(NAME, "")
                onSent(it)
            }) { text, pictures, sent ->
                problem = nameProblem(name, state?.projects.orEmpty(), phone.taps)
                if (problem == null) phone.post("new_project", newProjectFields(name, kind, text), pictures, sent) else sent(null)
            }
        }
    }
}
