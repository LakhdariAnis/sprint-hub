package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BulkReadTest {
    private fun step(id: String, state: String = "done", checked: Boolean = false, doneAt: String = "at-$id") = Step(
        "demo", id, "t", 1, state, null, null, checked, 0, 0, null, null, doneAt, null, emptyList(), null,
    )

    private fun project(vararg steps: Step, state: String = "done") = Project(
        "demo", "demo", "dem", "c", null, "idle", 1, null, null, null, emptyList(),
        listOf(Group(1, false, steps.size, 0, 0, steps.toList(), null, null, null)),
        listOf(Bulk(1, state, steps.map { it.step }, null, null)),
    )

    private val a = step("101")
    private val b = step("102")
    private val c = step("103")

    @Test
    fun `the last report of a run has the others, and names those on this phone`() {
        val read = bulkRead(project(a, b, c), c, emptyList()) { it != b }!!
        assertEquals(listOf("101", "102"), read.others.map { it.step })
        assertEquals(listOf("101", "103"), read.named.map { it.step })
        assertEquals(1, read.left)
        assertEquals(
            mapOf("project" to "demo", "steps" to mapOf("101" to "at-101", "103" to "at-103")),
            checkedFields("demo", read.named),
        )
    }

    @Test
    fun `not on another report, not while it runs, not with nothing else to read`() {
        assertNull(bulkRead(project(a, b, c), b, emptyList()) { true })
        assertNull(bulkRead(project(a, b, c, state = "running"), c, emptyList()) { true })
        assertNull(bulkRead(project(step("101", checked = true), c), c, emptyList()) { true })
    }

    @Test
    fun `a step that runs again is not named, and one that ran again is named with its new result`() {
        val running = bulkRead(project(a, step("102", state = "doing"), c), c, emptyList()) { true }!!
        assertEquals(listOf("101", "103"), running.named.map { it.step })
        val again = bulkRead(project(step("101", doneAt = "later"), c), c, emptyList()) { true }!!
        assertEquals("later", (checkedFields("demo", again.named)["steps"] as Map<*, *>)["101"])
    }
}
