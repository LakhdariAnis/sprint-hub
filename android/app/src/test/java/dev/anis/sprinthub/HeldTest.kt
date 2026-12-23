package dev.anis.sprinthub

import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

class HeldTest {
    private val later = mutableListOf<Runnable>()
    private var keys = emptySet<String>()
    private val held = Held({ run, _ -> later.add(run) }, { later.remove(it) }) { keys = it }
    private val tap = heldCheck(
        "checked_steps",
        mapOf("project" to "demo", "steps" to mapOf("101" to "a", "102" to "b")),
        OffsetDateTime.parse("2026-12-23T10:00:00+01:00"),
    )
    private var sent = 0

    @Test
    fun `a held check counts at once and undo sends nothing`() {
        held.hold(tap.id, 5_000) { sent++ }
        assertEquals(setOf(tap.id), keys)
        assertEquals(tap, listOf(tap).waitingFor("demo", "102", 1))
        held.undo(tap.id)
        held.flush()
        assertEquals(emptySet<String>(), keys)
        assertEquals(0, sent)
        assertEquals(0, later.size)
    }

    @Test
    fun `without undo it is sent once, also when he leaves the app`() {
        held.hold(tap.id, 5_000) { sent++ }
        held.flush()
        assertEquals(1, sent)
        assertEquals(emptySet<String>(), keys)
    }
}
