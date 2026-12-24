package dev.anis.sprinthub

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * The message field of every page: `> message`, 5 lines and then it scrolls, and *Send*. With [onStop] (Claude works)
 * and nothing written, *Send* is a red stop; the caller asks once.
 */
@Composable
fun MessageField(
    text: String,
    label: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    onStop: (() -> Unit)? = null,
    onSend: () -> Unit,
) = Row(modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp), verticalAlignment = Alignment.Bottom) {
    val tint = LocalTint.current.takeOrElse { Ink.accent }
    Box(Modifier.heightIn(min = 56.dp), Alignment.Center) {
        Words(">", Modifier.padding(end = 9.dp).clearAndSetSemantics {}, tint, 14.sp, bold = true, mono = true)
    }
    BasicTextField(
        text,
        onChange,
        Modifier.weight(1f).semantics { contentDescription = label },
        textStyle = TextStyle(color = Ink.text, fontSize = 16.sp),
        cursorBrush = SolidColor(tint),
        maxLines = 5,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
        decorationBox = { field ->
            Box(Modifier.heightIn(min = 56.dp).padding(vertical = 8.dp), Alignment.CenterStart) {
                if (text.isEmpty()) Words(label, Modifier.clearAndSetSemantics {}, Ink.soft)
                field()
            }
        },
    )
    // 1512 and 1514 put the microphone and the picture button here.
    Box(Modifier.padding(bottom = 4.dp)) {
        if (onStop != null && text.isBlank()) {
            SignButton(Sign.STOP, "Stop Claude", color = Ink.red, onClick = onStop)
        } else {
            // Nothing to send yet: it is grey.
            SignButton(Sign.SEND, "Send", color = if (text.isBlank()) Ink.soft else tint, onClick = onSend)
        }
    }
}
