package dev.anis.sprinthub

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Test

class StepPageTest {
    private val steps = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
        .projects.flatMap { it.groups }.flatMap { it.steps }.associateBy { it.key }

    @Test
    fun `who does it`() {
        assertEquals("me", steps.values.first { it.by == "me" }.by)
        assertEquals("You do this one yourself.", whoText("me", "alone"))
        assertEquals("Claude does it with you: it will ask you things.", whoText("claude", "with-me"))
        assertEquals("Claude does it alone: it needs nothing from you.", whoText("claude", "alone"))
        assertEquals("Claude does it.", whoText("claude", null))
    }

    @Test
    fun `a step before it runs is not started, and says what it waits for`() {
        val step = steps.getValue("notes/303")
        assertEquals("303, not started", planLine(step))
        assertEquals("needs 302", step.blocked)
    }
}
