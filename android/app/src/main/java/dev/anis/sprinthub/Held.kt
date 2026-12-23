package dev.anis.sprinthub

import java.time.OffsetDateTime

/**
 * Taps that wait a few seconds before they are sent, so they can be undone. [wait] runs something later, [cancel]
 * takes that back, [changed] gets the keys that wait now. Only the main thread uses it.
 */
class Held(
    private val wait: (Runnable, Long) -> Unit,
    private val cancel: (Runnable) -> Unit,
    private val changed: (Set<String>) -> Unit,
) {
    private val waiting = LinkedHashMap<String, Pair<Runnable, () -> Unit>>()

    fun hold(key: String, millis: Long, send: () -> Unit) {
        if (key in waiting) return
        val later = Runnable {
            waiting.remove(key)
            send()
            tell()
        }
        waiting[key] = later to send
        wait(later, millis)
        tell()
    }

    /** Nothing is sent. */
    fun undo(key: String) {
        val (later, _) = waiting.remove(key) ?: return
        cancel(later)
        tell()
    }

    /** Anis leaves the app: what he did not undo goes now, the app can be killed any time after. */
    fun flush() {
        for ((later, _) in waiting.values.toList()) {
            cancel(later)
            later.run()
        }
    }

    /** Another vault: what was held belongs to the old one. */
    fun clear() {
        waiting.keys.toList().forEach(::undo)
    }

    private fun tell() = changed(waiting.keys.toSet())
}

/**
 * A `checked` or `checked_steps` that waits for its Undo time. It counts as on its way, so the lists show it at once.
 * Its id is its key in [Held].
 */
fun heldCheck(action: String, fields: Map<String, Any?>, now: OffsetDateTime): Tap {
    val project = fields["project"] as String
    val step = fields["step"] as String?
    val steps = (fields["steps"] as Map<*, *>?)?.keys?.map { it as String }.orEmpty()
    return Tap("check:$project/${step ?: steps.joinToString()}", action, project, step, null, now, steps = steps)
}
