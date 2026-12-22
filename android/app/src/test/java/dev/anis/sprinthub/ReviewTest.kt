package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())

private fun tap(step: Step, result: String? = null, reason: String? = null) = Tap(
    "1", "checked", step.project, step.step, null, OffsetDateTime.parse("2026-12-22T14:32:05+01:00"), result, reason,
)

class ReviewTest {
    private val sprints = toReview(state)

    @Test
    fun `the finished steps are listed per sprint`() {
        assertEquals(
            state.projects.sumOf { p -> p.groups.sumOf { g -> g.steps.count { it.state == "done" } } },
            sprints.sumOf { it.done.size },
        )
        assertEquals(true, sprints.isNotEmpty() && sprints.all { s -> s.done.all { it.state == "done" } })
    }

    @Test
    fun `a sent step waits and is not the next to read`() {
        val sprint = sprints.first { s -> s.done.any { !it.checked } }
        val step = sprint.done.first { !it.checked }
        assertEquals(step.key, nextToRead(sprint.done, emptyList())?.key)
        assertEquals("to read", reviewWord(step, emptyList()))
        assertEquals("sent", reviewWord(step, listOf(tap(step))))
        assertEquals(false, nextToRead(sprint.done, listOf(tap(step)))?.key == step.key)
        assertEquals("Waiting for the laptop", tapText(tap(step)))
        assertEquals("Refused: it ran again", tapText(tap(step, "refused", "it ran again")))
        assertEquals("to read", reviewWord(step, listOf(tap(step, "refused", "no"))))
    }

    @Test
    fun `the line counts what is not checked`() {
        val waiting = sprints.sumOf { s -> s.done.count { !it.checked } }
        assertEquals(if (waiting == 1) "1 step waits for you" else "$waiting steps wait for you", reviewLine(sprints))
        assertEquals("No step waits for you", reviewLine(emptyList()))
    }
}

class DecideTest {
    private val done = toReview(state).flatMap { it.done }

    @Test
    fun `what was done about an earlier result is not said about the new one`() {
        val step = done.first { !it.checked }
        assertEquals(null, listOf(tap(step, "done")).lastFor(step))
        assertEquals("Refused: it ran again", tapText(listOf(tap(step, "refused", "it ran again")).lastFor(step)))
        assertEquals("Waiting for the laptop", tapText(listOf(tap(step)).lastFor(step)))
        done.find { it.checked }?.let { assertEquals("Done on the laptop", tapText(listOf(tap(it, "done")).lastFor(it))) }
    }

    @Test
    fun `a finished step offers both, a checked one only changes`() {
        val step = done.first { !it.checked }
        assertEquals(Choices(checked = true, changes = true), choices(step, Link.READY, emptyList()))
        done.find { it.checked }?.let {
            assertEquals(Choices(checked = false, changes = true), choices(it, Link.READY, emptyList()))
        }
    }

    @Test
    fun `nothing while a tap waits or the phone only reads`() {
        val step = done.first { !it.checked }
        val none = Choices(checked = false, changes = false)
        assertEquals(none, choices(step, Link.READY, listOf(tap(step))))
        assertEquals(none, choices(step, Link.UNPAIRED, emptyList()))
        assertEquals(true, choices(step, Link.READY, listOf(tap(step, "refused", "no"))).checked)
    }

    @Test
    fun `the tap says what Anis looked at`() {
        val step = done.first()
        assertEquals(listOf("project", "step", "done_at"), stepFields(step).keys.toList())
        assertEquals(step.doneAt, stepFields(step)["done_at"])
    }
}

class ApproveTest {
    private fun step(id: String, doneAt: String?) =
        Step("demo", id, id, 1, "done", null, null, true, 0, 0, null, null, doneAt, null, emptyList(), null)

    private fun group(checked: Int = 2, review: String = "sprint", why: String? = null) =
        Group(1, false, 2, 2, checked, listOf(step("102", "b"), step("101", null)), review, "main", why)

    @Test
    fun `offered when every step is checked, with what Anis saw of each`() {
        val offer = approval("demo", group(), emptyList(), Link.READY) as Approval.Offer
        assertEquals(mapOf("101" to null, "102" to "b"), offer.fields["steps"])
        assertEquals(listOf("project", "sprint", "steps"), offer.fields.keys.toList())
    }

    @Test
    fun `not offered before, twice, or for a project that approves each step`() {
        assertEquals(null, approval("demo", group(checked = 1), emptyList(), Link.READY))
        assertEquals(null, approval("demo", group(review = "step"), emptyList(), Link.READY))
        assertEquals(null, approval("demo", group(), emptyList(), Link.UNPAIRED))
        val sent = Tap("1", "approve_sprint", "demo", null, 1, OffsetDateTime.parse("2026-12-22T14:32:05+01:00"))
        assertEquals(null, approval("demo", group(), listOf(sent), Link.READY))
        assertEquals(null, approval("demo", group(), listOf(tap(step("101", null))), Link.READY))
    }

    @Test
    fun `the laptop's reason is shown in place of the button`() {
        assertEquals(Approval.Blocked("its repo is not there"), approval("demo", group(why = "its repo is not there"), emptyList(), Link.READY))
    }
}
