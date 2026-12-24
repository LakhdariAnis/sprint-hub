package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.selection.selectable
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime
import java.time.ZoneId

/** What the phone keeps as the last place. */
private const val LAST = "where"

private val CHAT_ICON =
    pixels(".........|.1111111.|1.......1|1.1.1.1.1|1.......1|.1111111.|..11.....|..1......|.........").orEmpty()

/** One place to start in, with the icon of its project. */
@Composable
private fun Place(name: String, project: Project?, on: Boolean, modifier: Modifier, onClick: () -> Unit) = Row(
    modifier
        .clip(Corner)
        .background(Ink.text.copy(alpha = 0.09f))
        .then(if (on) Modifier.border(1.dp, Ink.text, Corner) else Modifier)
        .selectable(on, role = Role.RadioButton, onClick = onClick)
        .heightIn(min = 52.dp)
        .padding(horizontal = 12.dp, vertical = 8.dp),
    Arrangement.spacedBy(10.dp),
    Alignment.CenterVertically,
) {
    Box(Modifier.clearAndSetSemantics {}) {
        if (project == null) Pixels(CHAT_ICON, Ink.soft, 27.dp) else Icon(project, projectColor(project.color))
    }
    Words(name, Modifier.weight(1f), lines = 1)
}

/** Where, the model in one folded line, the chats without a project, and the field at the bottom. */
@Composable
fun NewChatPage(state: State?, now: OffsetDateTime, modifier: Modifier = Modifier, go: (String) -> Unit, onSent: (Tap) -> Unit) {
    val phone = LocalPhone.current
    val all = state?.let(::wheres).orEmpty()
    var last by rememberSaveable { mutableStateOf(phone.draft(LAST)) }
    val where = whereOf(all, last)
    var model by rememberSaveable { mutableStateOf(MODEL) }
    var effort by rememberSaveable { mutableStateOf(EFFORT) }
    var open by rememberSaveable { mutableStateOf(false) }
    val rows = remember(state, phone.taps, now) {
        talkRows(state?.chats.orEmpty(), phone.taps, now, ZoneId.systemDefault()) { project, _ -> project == null }
    }
    Column(modifier.fillMaxSize()) {
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item(key = "where") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Words("where", color = Ink.soft, size = 13.sp, mono = true)
                    if (where == null) {
                        Words("No place for a chat: the laptop names none. Update hubd there.", color = Ink.yellow)
                    }
                    for (pair in all.chunked(2)) {
                        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
                            for (one in pair) {
                                val on = one.key == where?.key
                                Place(one.name, state?.projects?.find { it.id == one.project }, on, Modifier.weight(1f)) {
                                    last = one.key
                                    phone.saveDraft(LAST, one.key)
                                }
                            }
                            if (pair.size == 1) Spacer(Modifier.weight(1f))
                        }
                    }
                }
            }
            item(key = "model") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable(role = Role.Button) { open = !open }
                            .semantics(mergeDescendants = true) { stateDescription = if (open) "open" else "closed" }
                            .heightIn(min = 48.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Words("model", Modifier.weight(1f), Ink.soft)
                        Words("$model, ${effortWord(effort)}  ${if (open) "[-]" else "[+]"}", size = 13.sp, mono = true)
                    }
                    if (open) {
                        Picks(MODELS, model, { it }) { model = it }
                        Picks(EFFORTS, effort, ::effortWord) { effort = it }
                    }
                }
            }
            if (rows.isNotEmpty()) {
                item(key = "chats") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Headline("Chats without a project")
                        TalkRows(rows, go)
                    }
                }
            }
        }
        FieldBar {
            if (where != null) {
                // One text for every place: he can change the place after writing.
                SendField("newchat", "Message in ${where.name}", onSent = onSent) { text, pictures, sent ->
                    phone.post("new_chat", newChatFields(where.project, where.place, model, effort, text), pictures, sent)
                }
            }
        }
    }
}
