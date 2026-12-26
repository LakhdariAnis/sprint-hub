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
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime
import java.time.ZoneId

/** What the phone keeps as the last place. */
private const val LAST = "where"
/** And as the folder he chose last: its tile stays when he picks another place. */
private const val FOLDER = "where.folder"

private val CHAT_ICON =
    pixels(".........|.1111111.|1.......1|1.1.1.1.1|1.......1|.1111111.|..11.....|..1......|.........").orEmpty()

/** One place to start in, with the icon of its project. [on] null: it is no place, it opens the folder sheet. */
@Composable
private fun Place(name: String, project: Project?, on: Boolean?, modifier: Modifier, onClick: () -> Unit) = Row(
    modifier
        .clip(Corner)
        .background(Ink.text.copy(alpha = 0.09f))
        .then(if (on == true) Modifier.border(1.dp, Ink.text, Corner) else Modifier)
        .then(
            if (on == null) Modifier.clickable(role = Role.Button, onClick = onClick)
            else Modifier.selectable(on, role = Role.RadioButton, onClick = onClick),
        )
        .heightIn(min = 52.dp)
        .padding(horizontal = 12.dp, vertical = 8.dp),
    Arrangement.spacedBy(10.dp),
    Alignment.CenterVertically,
) {
    Box(Modifier.clearAndSetSemantics {}) {
        if (project == null) Pixels(CHAT_ICON, Ink.soft, 27.dp) else Icon(project, projectColor(project.color))
    }
    Words(name, Modifier.weight(1f), lines = if (on == null) 2 else 1)
}

/** `model  sonnet, normal  [+]`: a tap unfolds what is under it. */
@Composable
private fun FoldRow(name: String, value: String, open: Boolean, flip: () -> Unit) = Row(
    Modifier
        .fillMaxWidth()
        .clickable(role = Role.Button, onClick = flip)
        .semantics(mergeDescendants = true) { stateDescription = if (open) "open" else "closed" }
        .heightIn(min = 48.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    Words(name, Modifier.weight(1f), Ink.soft)
    Words("$value  ${if (open) "[-]" else "[+]"}", size = 13.sp, mono = true)
}

/** The last folders of the laptop, and a field for another one. */
@Composable
private fun FolderSheet(folders: List<String>, onClose: () -> Unit, onPick: (String) -> Unit) = Sheet("Other folder", onClose) {
    var typed by rememberSaveable { mutableStateOf("") }
    var wrong by rememberSaveable { mutableStateOf(false) }
    fun use() = typedFolder(typed)?.let(onPick) ?: run { wrong = true }
    if (folders.isNotEmpty()) {
        Rows {
            for (one in folders) ItemRow(one, last = one === folders.last()) { onPick(one) }
        }
    }
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        Words("~/", Modifier.clearAndSetSemantics {}, Ink.soft, mono = true)
        TextBox(typed, "Path after ~/", { typed = it; wrong = false }, Modifier.weight(1f), onDone = ::use, keys = PATH_KEYS)
    }
    Words("The phone cannot see the folders of the PC: type the whole path.", color = Ink.soft, size = 14.sp)
    if (wrong) Words("Type a folder inside your home, such as Work/site.", color = Ink.orange, size = 14.sp)
    Button("use this folder", main = true, onClick = ::use)
}

/** No capital and no correction: a path is taken letter for letter. */
private val PATH_KEYS =
    KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done)

/** Where, the model in one folded line, the chats without a project, and the field at the bottom. */
@Composable
fun NewChatPage(state: State?, now: OffsetDateTime, modifier: Modifier = Modifier, go: (String) -> Unit, onSent: (Tap) -> Unit) {
    val phone = LocalPhone.current
    var folder by rememberSaveable { mutableStateOf(phone.draft(FOLDER)) }
    val all = state?.let { wheres(it, folder) }.orEmpty()
    var last by rememberSaveable { mutableStateOf(phone.draft(LAST)) }
    var picking by rememberSaveable { mutableStateOf(false) }
    val folders = state?.folders
    if (picking && folders != null) {
        FolderSheet(folders, { picking = false }) {
            folder = it
            phone.saveDraft(FOLDER, it)
            last = Where(null, null, lastName(it), it).key
            phone.saveDraft(LAST, last)
            picking = false
        }
    }
    val where = whereOf(all, last)
    var model by rememberSaveable { mutableStateOf(MODEL) }
    var effort by rememberSaveable { mutableStateOf(EFFORT) }
    var open by rememberSaveable { mutableStateOf(false) }
    var accounts by rememberSaveable { mutableStateOf(false) }
    // The one of the project, `claude` without one; what he chose goes with this place only.
    val own = state?.projects?.find { it.id == where?.project }?.account ?: DEFAULT_ACCOUNT
    var picked by rememberSaveable(where?.key) { mutableStateOf<String?>(null) }
    val usage = state?.usage.orEmpty()
    val account = picked?.takeIf { name -> usage.any { it.name == name } } ?: own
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
                    // The last tile, null, opens the sheet.
                    for (pair in (if (folders == null) all else all + null).chunked(2)) {
                        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
                            for (one in pair) {
                                if (one == null) {
                                    Place("other folder", null, null, Modifier.weight(1f)) { picking = true }
                                    continue
                                }
                                val on = one.key == where?.key
                                Place(one.name, state?.projects?.find { it.id == one.project }, on, Modifier.weight(1f)) {
                                    last = one.key
                                    phone.saveDraft(LAST, one.key)
                                }
                            }
                            if (pair.size == 1) Spacer(Modifier.weight(1f))
                        }
                    }
                    // Two folders can have one name: which one this is.
                    where?.folder?.let { Words(it, color = Ink.soft, size = 13.sp, mono = true) }
                }
            }
            item(key = "model") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    FoldRow("model", "$model, ${effortWord(effort)}", open) { open = !open }
                    if (open) {
                        Picks(MODELS, model, { it }) { model = it }
                        Picks(EFFORTS, effort, ::effortWord) { effort = it }
                    }
                }
            }
            if (where != null && knowsAccounts(usage)) {
                item(key = "account") {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        FoldRow("account", accountName(usage, account), accounts) { accounts = !accounts }
                        if (accounts) {
                            AccountRows(usage, account, now, moving = true) { picked = it; accounts = false }
                        }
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
                    val other = account.takeIf { it != own }
                    val fields = newChatFields(where.project, where.place, model, effort, text, where.folder, other)
                    phone.post("new_chat", fields, pictures, sent)
                }
            }
        }
    }
}
