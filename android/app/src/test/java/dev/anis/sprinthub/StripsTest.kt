package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()

private fun project(id: String, change: JSONObject.() -> Unit = {}) =
    parseState(JSONObject(example).apply(change).toString()).projects.single { it.id == id }

private fun JSONObject.need(kind: String, project: String, step: String?, sprint: Int?) = getJSONArray("needs").put(
    JSONObject().put("kind", kind).put("project", project).put("step", step ?: JSONObject.NULL)
        .put("sprint", sprint ?: JSONObject.NULL).put("text", "why").put("since", "2026-12-22T08:00:00+01:00"),
)

private fun JSONObject.step(key: String): JSONObject = getJSONArray("steps").let { all ->
    List(all.length()) { all.getJSONObject(it) }.single { "${it.get("project")}/${it.get("step")}" == key }
}

private fun JSONObject.bulk(project: String, sprint: Int, state: String, steps: List<String>, step: String? = null) = put(
    "bulk",
    JSONArray().put(
        JSONObject().put("project", project).put("sprint", sprint).put("state", state).put("steps", JSONArray(steps))
            .put("step", step ?: JSONObject.NULL).put("why", if (state == "stopped") "why" else JSONObject.NULL),
    ),
)

private fun tap(action: String, project: String, step: String?, sprint: Int?, result: String?) =
    Tap("1", action, project, step, sprint, OffsetDateTime.parse("2026-12-22T14:32:05+01:00"), result, "no")

private fun names(project: Project, vararg taps: Tap) =
    strips(project, taps.toList(), Link.READY).map { it::class.simpleName }

class StripsTest {
    @Test
    fun `the order is what is wrong, questions, commands, the bulk run, approve`() {
        val all = project("notes") {
            need("permission", "notes", "301", 3)
            need("account", "notes", "303", 3)
        }
        assertEquals(
            listOf("Told", "Stuck", "Ask", "Ask", "Command", "Run", "Run"),
            names(all, tap("changes", "notes", "401", 4, "refused")),
        )
        assertEquals(listOf("Approve"), names(project("robot-arm")))
        assertEquals(listOf("Command"), names(project("demo"))) // its finished step is a row
        assertTrue(names(project("internship")).isEmpty()) // its mails are rows
    }

    @Test
    fun `a panel keeps its key when another comes above it`() {
        fun keys(vararg taps: Tap) = strips(project("robot-arm"), taps.toList(), Link.READY).map { it.key }
        assertEquals(listOf("approve 1"), keys())
        assertEquals(listOf("told", "approve 1"), keys(tap("changes", "robot-arm", "21", 2, "refused")))
        val asks = strips(project("notes"), emptyList(), Link.READY).filterIsInstance<Strip.Ask>()
        assertEquals(2, asks.map { it.key }.distinct().size)
        assertEquals(listOf(false, true), asks.map { it.chat })
        assertEquals("3.7 h left", hoursText(3.66))
        assertEquals("4 h left", hoursText(3.98))
    }

    @Test
    fun `a run that stopped is said once`() {
        val run = strips(project("notes"), emptyList(), Link.READY).filterIsInstance<Strip.Run>().single { it.bulk.state == "stopped" }
        assertEquals("401", run.bulk.step)
        // Without the run in the file the need still says it.
        assertEquals(listOf("Stuck", "Ask", "Ask"), names(project("notes") { put("bulk", JSONArray()) }))
    }

    @Test
    fun `a stopped run is over when its step went on`() {
        fun JSONObject.noNeeds() = put("needs", JSONArray())
        // The other run, which waits, stays.
        fun stopped(p: Project) = strips(p, emptyList(), Link.READY).filterIsInstance<Strip.Run>().count { it.bulk.state == "stopped" }
        assertEquals(1, stopped(project("notes") { noNeeds() }))
        assertEquals(0, stopped(project("notes") { noNeeds(); step("notes/401").put("run", "running") }))
        assertEquals(0, stopped(project("notes") { noNeeds(); step("notes/401").put("state", "done") }))
    }

    @Test
    fun `after a run he reads the last report, with one step left the row is enough`() {
        fun done(checked: Boolean) = project("demo") {
            put("needs", JSONArray())
            for (id in listOf("102", "103")) step("demo/$id").put("state", "done").put("checked", checked)
            bulk("demo", 1, "done", listOf("102", "103", "104"))
        }
        val run = strips(done(false), emptyList(), Link.READY).single() as Strip.Run
        assertEquals(2 to "103", run.count to run.read?.step)
        assertTrue(names(done(true)).isEmpty())
        assertTrue(names(done(false), tap("checked", "demo", "102", null, null)).isEmpty())
    }

    @Test
    fun `an approval is told until he has seen the answer, also when the sprint is gone`() {
        val approve = tap("approve_sprint", "robot-arm", null, 1, null)
        assertEquals(listOf("Told"), names(project("robot-arm"), approve))
        assertEquals(listOf("Told"), names(project("robot-arm") {
            for (id in listOf("11", "12")) step("robot-arm/$id").put("sprint", 2)
        }, approve.copy(result = "done")))
        assertTrue(names(project("notes") { put("needs", JSONArray()); remove("bulk") }, approve).isEmpty())
    }

    @Test
    fun `the end of a row`() {
        val steps = project("notes").groups.flatMap { it.steps }
        assertEquals(listOf("to read", "2 of 3", "asks you", null, null, null), steps.map { rowEnd(it, emptyList()) })
        assertEquals(listOf(null, null, null, "needs 302", "changes asked", "needs 401"), steps.map(::rowUnder))
        assertEquals("sent", rowEnd(steps[0], listOf(tap("checked", "notes", "300", null, null))))
    }
}
