package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File

/** Whether this phone can send, and if not why. */
enum class Link { READY, UNPAIRED, LAPTOP_UNPAIRED, OTHER_KEY, NOTHING_TO_ANSWER }

fun link(key: String?, seen: Seen): Link {
    val state = seen.state
    return when {
        // A newer laptop: the app writes nothing. With no state there is nothing to tap.
        state == null || seen.trouble == Trouble.NEWER -> Link.NOTHING_TO_ANSWER
        key == null -> Link.UNPAIRED
        state.keyCheck == null -> Link.LAPTOP_UNPAIRED
        state.keyCheck != keyCheck(key) -> Link.OTHER_KEY
        else -> Link.READY
    }
}

fun linkText(link: Link): String? = when (link) {
    Link.UNPAIRED -> "This phone only reads. Pair it to check and approve steps."
    Link.LAPTOP_UNPAIRED -> "This phone only reads: the laptop is not paired. Run hubd phone pair there."
    Link.OTHER_KEY -> "This phone only reads: the laptop has a new code. Pair this phone again."
    Link.READY, Link.NOTHING_TO_ANSWER -> null
}

/** Why the typed code is not taken, or null when it is the right one. [locked]: it stands for the finger, so it must be known. */
fun codeProblem(typed: String, laptop: String?, locked: Boolean = false): String? {
    val key = keyFromCode(typed) ?: return "A code is 20 letters and digits, as hubd phone pair shows it."
    if (laptop == null && locked) return "The laptop has not sent its new code yet. Wait for Syncthing and try again."
    if (laptop != null && keyCheck(key) != laptop) {
        return "The laptop has another code. If you made this one just now, wait for Syncthing and try again."
    }
    return null
}

/** What the screens can do besides reading. */
class Phone(
    val link: Link,
    val taps: List<Tap> = emptyList(),
    /** Why the last tap could not be written. */
    val problem: String? = null,
    val send: (action: String, fields: Map<String, Any?>) -> Unit = { _, _ -> },
    val dismiss: (id: String) -> Unit = {},
    val openPairing: () -> Unit = {},
    /** The text of *Ask changes*, kept until the laptop has it: per step key. */
    val draft: (step: String) -> String = { "" },
    val saveDraft: (step: String, text: String) -> Unit = { _, _ -> },
    /** Writes a message to a step's chat; [sent] says whether it could be written. */
    val say: (project: String, step: String, text: String, sent: (written: Boolean) -> Unit) -> Unit = { _, _, _, _ -> },
    /** The deadlines that are ticked and not sent yet. */
    val held: Set<String> = emptySet(),
    val tick: (Deadline) -> Unit = {},
    val undo: (key: String) -> Unit = {},
    /** Takes a project out of a day, after its Undo time. */
    val takeOut: (date: String, project: String) -> Unit = { _, _ -> },
    /** Sends a check after its Undo time. */
    val check: (action: String, fields: Map<String, Any?>) -> Unit = { _, _ -> },
    /** As [send], with the [pictures] of a message; [after] gets the tap, or null when it could not be written. */
    val post: (action: String, fields: Map<String, Any?>, pictures: List<File>, after: (Tap?) -> Unit) -> Unit =
        { _, _, _, _ -> },
    /** Tells the laptop that the usage page is open. */
    val look: () -> Unit = {},
    /** The link for the VNC app while the PC shares its screen, null: there is none that can be read. */
    val vnc: String? = null,
    /** This phone has a Tailscale address. */
    val tailnet: Boolean = true,
) {
    fun with(openPairing: () -> Unit) =
        Phone(link, taps, problem, send, dismiss, openPairing, draft, saveDraft, say, held, tick, undo, takeOut, check, post, look, vnc, tailnet)
}

val LocalPhone = compositionLocalOf { Phone(Link.NOTHING_TO_ANSWER) }

/** Says that the app only reads, on every list. */
@Composable
fun PairCard() {
    val phone = LocalPhone.current
    val text = linkText(phone.link) ?: return
    Card {
        Words(text, color = Ink.yellow, size = 15.sp)
        Button("Pair this phone", onClick = phone.openPairing)
    }
}

/** Anis types the code once. It stays out of the saved state of the screen: only [Secret] keeps it. */
@Composable
fun PairPage(pair: (String) -> String?) {
    var typed by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    fun go() {
        problem = pair(typed)
    }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        Arrangement.spacedBy(14.dp),
    ) {
        Words("On the laptop, run hubd phone pair. Type the code it shows. You do this once.")
        TextBox(typed, "Code from the laptop", { typed = it; problem = null }, onDone = ::go)
        problem?.let { Words(it, color = Ink.orange, size = 15.sp) }
        Button("Pair", main = true, onClick = ::go)
    }
}

/** A text field in the look of the app. With [onDone] it is one line for a code. */
@Composable
fun TextBox(
    text: String,
    label: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    onDone: (() -> Unit)? = null,
    keys: KeyboardOptions? = null,
) = BasicTextField(
    text,
    onChange,
    modifier.fillMaxWidth().semantics { contentDescription = label },
    textStyle = TextStyle(color = Ink.text, fontSize = 16.sp),
    cursorBrush = SolidColor(Ink.accent),
    singleLine = onDone != null,
    maxLines = if (onDone != null) 1 else 6,
    keyboardOptions = keys ?: if (onDone != null) {
        // No suggestions: a keyboard must not learn the code.
        KeyboardOptions(
            capitalization = KeyboardCapitalization.Characters,
            autoCorrectEnabled = false,
            keyboardType = KeyboardType.Password,
            imeAction = ImeAction.Done,
        )
    } else {
        KeyboardOptions(capitalization = KeyboardCapitalization.Sentences)
    },
    keyboardActions = KeyboardActions(onDone = { onDone?.invoke() }),
    decorationBox = { field ->
        androidx.compose.foundation.layout.Box(
            Modifier
                .heightIn(min = 48.dp)
                .background(Ink.darker, Corner)
                .border(1.dp, Ink.edge, Corner)
                .padding(12.dp),
            Alignment.CenterStart,
        ) {
            if (text.isEmpty()) Words(label, color = Ink.soft)
            field()
        }
    },
)
