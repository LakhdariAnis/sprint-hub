package dev.anis.sprinthub

import android.hardware.biometrics.BiometricPrompt
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/** Anis can be away this long before the app asks for the finger again. */
const val AWAY_MILLIS = 2 * 60_000L

/** What stands on the locked page. */
enum class Locked(val title: String, val text: String, val button: String? = null) {
    /** Android's own sheet is over it. */
    ASK("Locked", "Touch the sensor to open it."),
    SHUT("Locked", "Nothing is shown and nothing can be tapped until then.", "Use your finger"),
    NONE(
        "No fingerprint yet",
        "This phone has none. Sprint Hub opens only with one, so add yours first.",
        "Open Android settings",
    ),
    OUT(
        "Too many tries",
        "Android wants the PIN of the phone first. Lock the phone, unlock it with the PIN, then come back.",
        "Try again",
    ),
    /** Android made the key unusable. */
    GONE(
        "A new finger was added",
        "To be safe the old key is gone. Pair the phone with the laptop once more.",
        "Pair again",
    ),
}

/** The page after Android's sheet ended without the right finger. */
fun lockedAfter(error: Int): Locked = when (error) {
    BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT, BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT_PERMANENT -> Locked.OUT
    BiometricPrompt.BIOMETRIC_ERROR_NO_BIOMETRICS, BiometricPrompt.BIOMETRIC_ERROR_HW_NOT_PRESENT -> Locked.NONE
    else -> Locked.SHUT
}

/**
 * Whether the app is open, and the key that signs the taps while it is. In memory only: a killed app is locked.
 * [now] must go on while the phone sleeps. [wait] runs something later, [cancel] takes that back. Only the main thread
 * uses it.
 */
class Lock(
    private val now: () -> Long,
    private val wait: (Runnable, Long) -> Unit,
    private val cancel: (Runnable) -> Unit,
) {
    /** Null: the app is open. */
    var why by mutableStateOf<Locked?>(Locked.ASK)
        private set

    /** Null while it is locked, and when the phone is not paired. */
    var key by mutableStateOf<String?>(null)
        private set

    /** Null: he is here. */
    private var leftAt: Long? = null
    private val late = Runnable { close(Locked.ASK) }

    /** Nothing may be drawn. Also true between the moment he comes back too late and [come]: Android can draw first. */
    val hides get() = why != null || leftAt.let { it != null && now() - it >= AWAY_MILLIS }

    /** The right finger. */
    fun open(key: String?) {
        this.key = key
        why = null
    }

    fun close(why: Locked) {
        key = null
        this.why = why
    }

    fun pairedWith(key: String) {
        if (why == null) this.key = key
    }

    fun leave() {
        leftAt = now()
        wait(late, AWAY_MILLIS)
    }

    /** [late] does not run while the phone sleeps, so the time is looked at too. */
    fun come() {
        cancel(late)
        if (hides) close(Locked.ASK)
        leftAt = null
    }
}
