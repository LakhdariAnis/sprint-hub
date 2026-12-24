package dev.anis.sprinthub

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.compose.LifecycleStartEffect

/**
 * A window of its own over the page. Android keeps what was drawn on it and would show that first when Anis comes back,
 * before the locked page is there. So it is gone while he is away, and opens again with the page.
 */
@Composable
fun Over(onClose: () -> Unit, properties: DialogProperties, content: @Composable () -> Unit) {
    var here by remember { mutableStateOf(true) }
    LifecycleStartEffect(Unit) {
        here = true
        onStopOrDispose { here = false }
    }
    if (here) Dialog(onClose, properties, content)
}

private val LOCK = pixels(
    "..11111..|.11...11.|.1.....1.|.1.....1.|111111111|1111.1111|1111.1111|111111111|111111111",
).orEmpty()

/** All there is before the finger. Nothing of a project may stand here, not even a colour or a name. */
@Composable
fun LockPage(why: Locked, onAsk: () -> Unit, onSettings: () -> Unit, onPair: (String) -> String?) {
    var pairing by rememberSaveable { mutableStateOf(false) }
    if (why == Locked.GONE && pairing) {
        BackHandler { pairing = false }
        Frame({ Top("Pair this phone", "The old key is gone", onBack = { pairing = false }) }, {}) { PairPage(onPair) }
        return
    }
    Frame({}, {}, topBar = false) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 30.dp)
                .padding(top = 150.dp, bottom = 40.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Pixels(LOCK, Ink.accent, 74.dp)
            Words(
                why.title,
                Modifier.padding(top = 20.dp, bottom = 8.dp).semantics { heading() },
                size = 21.sp,
                bold = true,
                align = TextAlign.Center,
            )
            Words(why.text, Modifier.padding(bottom = 22.dp), Ink.soft, align = TextAlign.Center)
            why.button?.let { name ->
                Button(name, main = true, color = Ink.text) {
                    when (why) {
                        Locked.NONE -> onSettings()
                        Locked.GONE -> pairing = true
                        else -> onAsk()
                    }
                }
            }
        }
    }
}
