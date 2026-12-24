package dev.anis.sprinthub

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/**
 * The message field of every page: `> message`, 5 lines and then it scrolls, the microphone and *Send*. Spoken words
 * go in at the cursor and are never sent by themselves. With [onStop] (Claude works) and nothing written, *Send* is a
 * red stop; the caller asks once.
 */
@Composable
fun MessageField(
    text: String,
    label: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    onStop: (() -> Unit)? = null,
    onSend: () -> Unit,
) = Column(modifier.fillMaxWidth()) {
    val tint = LocalTint.current.takeOrElse { Ink.accent }
    val mic = rememberMic()
    // The cursor is the field's own, the text is the caller's: a text from outside puts the cursor at its end.
    var field by remember { mutableStateOf(TextFieldValue(text, TextRange(text.length))) }
    val value = if (field.text == text) field else TextFieldValue(text, TextRange(text.length))
    val change by rememberUpdatedState(onChange)
    fun listen() {
        val dictation = Dictation(value.text, value.selection.start, value.selection.end)
        mic.start { words ->
            val (new, cursor) = dictation.with(words)
            field = TextFieldValue(new, TextRange(cursor))
            change(new)
        }
    }
    val context = LocalContext.current
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) listen() else mic.problem = NO_MICROPHONE
    }
    mic.problem?.let { problem ->
        val settings = {
            val app = Uri.fromParts("package", context.packageName, null)
            context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app))
        }
        Box(
            Modifier
                .fillMaxWidth()
                .then(if (problem == NO_MICROPHONE) Modifier.heightIn(min = 48.dp).clickable(onClick = settings) else Modifier)
                .padding(start = 14.dp, end = 14.dp, top = 8.dp)
                .semantics { liveRegion = LiveRegionMode.Polite },
            Alignment.CenterStart,
        ) { Words(problem, color = Ink.orange, size = 14.sp) }
    }
    Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp), verticalAlignment = Alignment.Bottom) {
        Box(Modifier.heightIn(min = 56.dp), Alignment.Center) {
            Words(">", Modifier.padding(end = 9.dp).clearAndSetSemantics {}, tint, 14.sp, bold = true, mono = true)
        }
        BasicTextField(
            value,
            {
                field = it
                // Typing takes over from speaking.
                if (it.text != value.text) {
                    mic.cancel()
                    mic.problem = null
                    onChange(it.text)
                }
            },
            Modifier.weight(1f).semantics { contentDescription = label },
            textStyle = TextStyle(color = Ink.text, fontSize = 16.sp),
            cursorBrush = SolidColor(tint),
            maxLines = 5,
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
            decorationBox = { inner ->
                Box(Modifier.heightIn(min = 56.dp).padding(vertical = 8.dp), Alignment.CenterStart) {
                    if (text.isEmpty()) Words(if (mic.listening) "speak..." else label, Modifier.clearAndSetSemantics {}, Ink.soft)
                    inner()
                }
            },
        )
        if (mic.listening) {
            var seconds by remember { mutableIntStateOf(0) }
            LaunchedEffect(Unit) {
                while (true) {
                    delay(1000)
                    seconds++
                }
            }
            Box(Modifier.heightIn(min = 56.dp).padding(start = 6.dp), Alignment.Center) {
                Words(
                    "${wave(mic.levels)} ${spokenTime(seconds)}",
                    Modifier.clearAndSetSemantics { contentDescription = "Listening" },
                    Ink.red, 13.sp, mono = true,
                )
            }
        }
        // 1514 puts the picture button here.
        Row(Modifier.padding(bottom = 4.dp)) {
            SignButton(
                Sign.MIC,
                if (mic.listening) "Stop listening" else "Speak",
                color = if (mic.listening) Ink.red else Ink.soft,
            ) {
                when {
                    mic.listening -> mic.finish()
                    context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED -> listen()
                    else -> ask.launch(Manifest.permission.RECORD_AUDIO)
                }
            }
            if (onStop != null && text.isBlank() && !mic.listening) {
                SignButton(Sign.STOP, "Stop Claude", color = Ink.red, onClick = onStop)
            } else {
                // Nothing to send yet: it is grey.
                SignButton(Sign.SEND, "Send", color = if (text.isBlank()) Ink.soft else tint) {
                    mic.cancel()
                    onSend()
                }
            }
        }
    }
}
