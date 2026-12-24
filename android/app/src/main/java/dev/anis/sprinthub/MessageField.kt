package dev.anis.sprinthub

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.runtime.saveable.rememberSaveable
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
 * red stop; the caller asks once. With [pictures] (the field's name) the button on the left adds some.
 */
@Composable
fun MessageField(
    text: String,
    label: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    onStop: (() -> Unit)? = null,
    pictures: String? = null,
    onSend: () -> Unit,
) = Column(modifier.fillMaxWidth()) {
    val pics = LocalPics.current
    val added = pictures?.let(pics.of).orEmpty()
    val busy = pictures != null && pics.busy(pictures)
    val empty = text.isBlank() && added.isEmpty()
    var adding by rememberSaveable { mutableStateOf(false) }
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
    if (pictures != null) {
        pics.problem(pictures)?.let {
            Words(it, Modifier.padding(14.dp, 8.dp).semantics { liveRegion = LiveRegionMode.Polite }, Ink.orange, 14.sp)
        }
        if (added.isNotEmpty() || busy) {
            Row(Modifier.padding(start = 14.dp, top = 8.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
                added.forEachIndexed { n, file ->
                    Box {
                        Thumb(file, "Take picture ${n + 1} out") { pics.drop(file) }
                        Words(
                            "x",
                            Modifier.align(Alignment.TopEnd).background(Ink.darker).padding(horizontal = 6.dp)
                                .clearAndSetSemantics {},
                            size = 14.sp, bold = true, mono = true,
                        )
                    }
                }
                if (busy) Words("...", Modifier.semantics { contentDescription = "Making the picture small" }, Ink.soft)
            }
        }
        if (adding) {
            Sheet("Add a picture", { adding = false }) {
                Button("gallery") {
                    adding = false
                    pics.gallery(pictures)
                }
                Button("camera") {
                    adding = false
                    pics.camera(pictures)
                }
                Words("Up to $MOST_PICTURES. Where a photo was taken is removed.", color = Ink.soft, size = 14.sp)
            }
        }
    }
    val start = if (pictures == null) 14.dp else 4.dp
    Row(Modifier.fillMaxWidth().padding(start = start, end = 4.dp), verticalAlignment = Alignment.Bottom) {
        if (pictures == null) {
            Box(Modifier.heightIn(min = 56.dp), Alignment.Center) {
                Words(">", Modifier.padding(end = 9.dp).clearAndSetSemantics {}, tint, 14.sp, bold = true, mono = true)
            }
        } else {
            SignButton(Sign.PICTURE, "Add a picture", Modifier.padding(bottom = 4.dp), Ink.soft) {
                mic.cancel()
                if (added.size < MOST_PICTURES) adding = true else pics.full(pictures)
            }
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
            if (onStop != null && empty && !busy && !mic.listening) {
                SignButton(Sign.STOP, "Stop Claude", color = Ink.red, onClick = onStop)
            } else {
                // Nothing to send yet: it is grey.
                SignButton(Sign.SEND, "Send", color = if (empty || busy) Ink.soft else tint) {
                    mic.cancel()
                    // Not before the pictures are all there.
                    if (!busy) onSend()
                }
            }
        }
    }
}
