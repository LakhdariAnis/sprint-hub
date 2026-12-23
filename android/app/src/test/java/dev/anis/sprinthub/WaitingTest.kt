package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()

private fun projects(change: JSONObject.() -> Unit = {}) = parseState(JSONObject(example).apply(change).toString()).projects

private fun lines(projects: List<Project>, vararg taps: Tap) =
    waiting(projects, taps.toList(), Link.READY).map { "${if (it.asks) "?" else "!"} ${it.project}: ${it.text} > ${it.place}" }

private fun JSONObject.bulk(state: String, vararg steps: String, step: String? = null) = put(
    "bulk",
    JSONArray().put(
        JSONObject().put("project", "demo").put("sprint", 1).put("state", state).put("steps", JSONArray(steps))
            .put("step", step ?: JSONObject.NULL).put("why", if (state == "stopped") "why" else JSONObject.NULL),
    ),
)

private fun JSONObject.done(vararg keys: String) {
    val steps = getJSONArray("steps")
    for (n in 0 until steps.length()) {
        val step = steps.getJSONObject(n)
        if ("${step.get("project")}/${step.get("step")}" in keys) {
            step.put("state", "done").put("checked", false).put("run", JSONObject.NULL)
        }
    }
}

class WaitingTest {
    @Test
    fun `what Claude waits for comes first, the oldest first in each`() {
        assertEquals(
            listOf(
                "? notes: bulk run stopped at 401 > chat:notes/401",
                "? demo: 104 wants to run a command > chat:demo/104",
                "? notes: 302 asks you > chat:notes/302",
                // By when its last run ended.
                "! robot-arm: sprint 1 can be approved > project:robot-arm",
                "! robot-arm: 21 is done, to read > report:robot-arm/21",
                "! internship: 3 mails to check > project:internship",
                "! demo: 103 is done, to read > report:demo/103",
                "! notes: 300 is done, to read > report:notes/300",
            ),
            lines(projects()),
        )
    }

    @Test
    fun `a finished bulk run is one line that opens the last report`() {
        val all = projects {
            done("demo/104")
            getJSONArray("needs").let { needs ->
                put("needs", JSONArray(List(needs.length()) { needs.getJSONObject(it) }.filter { it.get("project") == "demo" && it.get("kind") == "check" }))
            }
            bulk("done", "103", "104")
        }
        assertEquals(
            listOf("! demo: bulk run done, 2 steps to read > report:demo/104"),
            lines(all).filter { "demo" in it },
        )
        // One checked: what is left is an ordinary step.
        val checked = Tap("1", "checked", "demo", "104", 1, OffsetDateTime.parse("2026-12-22T14:32:05+01:00"))
        assertEquals(listOf("! demo: 103 is done, to read > report:demo/103"), lines(all, checked).filter { "demo" in it })
    }

    @Test
    fun `a stopped bulk run takes its finished steps into its one line`() {
        val all = projects {
            // It stopped at 104: that one did not finish and no run is on.
            done("demo/104")
            val steps = getJSONArray("steps")
            List(steps.length()) { steps.getJSONObject(it) }
                .single { it.get("project") == "demo" && it.get("step") == "104" }.put("state", "doing")
            bulk("stopped", "103", "104", step = "104")
        }
        assertEquals(
            listOf("? demo: bulk run stopped at 104, 1 to read > chat:demo/104", "? demo: 104 wants to run a command > chat:demo/104"),
            lines(all).filter { "demo" in it },
        )
    }
}
