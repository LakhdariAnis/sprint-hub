package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay

/** While this is on screen the laptop is told so, at once and every minute. Not while the app is in the background. */
@Composable
fun KeepOpen() {
    val phone by rememberUpdatedState(LocalPhone.current)
    val life = LocalLifecycleOwner.current.lifecycle
    val ready = phone.link == Link.READY
    LaunchedEffect(life, ready) {
        if (!ready) return@LaunchedEffect
        life.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                phone.look()
                delay(60_000)
            }
        }
    }
}
