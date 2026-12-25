package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()
private val noon = OffsetDateTime.parse("2026-12-22T12:00:00+01:00")

private fun list(json: JSONObject, name: String) = json.getJSONArray(name).let { all -> List(all.length()) { all.getJSONObject(it) } }

/** The example without anything that waits; [change] adds what the test is about. */
private fun state(change: JSONObject.() -> Unit = {}): State {
    val json = JSONObject(example).put("needs", JSONArray()).put("bulk", JSONArray()).put("chats", JSONArray())
    list(json, "steps").filter { it.get("state") == "done" }.forEach { it.put("checked", true) }
    return parseState(json.apply(change).toString())
}

private fun JSONObject.need(kind: String, step: String?, text: String = "x", since: String = "2026-12-22T14:00:00+01:00", project: String = "notes") =
    getJSONArray("needs").put(
        JSONObject().put("kind", kind).put("project", project).put("step", step ?: JSONObject.NULL)
            .put("sprint", JSONObject.NULL).put("text", text).put("since", since),
    )

private fun JSONObject.bulk(state: String, vararg steps: String, at: String? = null) = getJSONArray("bulk").put(
    JSONObject().put("project", "demo").put("sprint", 1).put("state", state).put("steps", JSONArray(steps))
        .put("step", at ?: JSONObject.NULL).put("why", JSONObject.NULL),
)

private fun JSONObject.step(id: String, state: String, doneAt: String? = null) {
    list(this, "steps").single { it.get("project") == "demo" && it.get("step") == id }
        .put("state", state).put("checked", false).put("run", JSONObject.NULL).put("done_at", doneAt ?: JSONObject.NULL)
}

/** A phone that already looked once at nothing. */
private class Shade(var bells: Bells = Bells(on = true), var told: Set<String>? = emptySet()) {
    val shown = linkedMapOf<String, Notice>()

    /** What rings now. */
    fun look(state: State, vararg taps: Tap, now: OffsetDateTime = noon): List<String> {
        val ring = ring(state, taps.toList(), bells, told, now)
        told = ring.told
        shown.keys.retainAll(ring.stay)
        ring.post.forEach { shown[it.tag] = it }
        return ring.post.map { "${it.title}: ${it.text} > ${it.place}" }
    }
}

private fun JSONObject.chat(id: String, run: String?, usedAt: String, error: String? = null) = getJSONArray("chats").put(
    JSONObject().put("chat", id).put("project", "demo").put("place", JSONObject.NULL).put("title", "secret words")
        .put("model", "sonnet").put("effort", "medium").put("used_at", usedAt).put("open", true)
        .put("run", run ?: JSONObject.NULL).put("error", error ?: JSONObject.NULL)
        .put("file", JSONObject.NULL).put("action", JSONObject.NULL),
)

private const val OLD = "2026-12-20T10:00:00+01:00"
private const val JUST = "2026-12-22T11:59:00+01:00"
private const val ANSWERED = "demo chat: Claude answered > talk:a"

class BellsTest {
    private val everything = Bells(on = true, off = emptySet())

    @Test
    fun `an answer in a chat rings once, when Claude is done`() {
        val shade = Shade()
        assertEquals(emptyList<String>(), shade.look(state { chat("a", "running", OLD) }))
        assertEquals(listOf(ANSWERED), shade.look(state { chat("a", null, OLD) }))
        assertEquals(emptyList<String>(), shade.look(state { chat("a", null, OLD) }))
        assertEquals(setOf("ANSWER/demo/null/talk:a"), shade.shown.keys)
        // Written again and answered before the phone saw it work.
        assertEquals(listOf(ANSWERED), shade.look(state { chat("a", null, JUST) }))
    }

    @Test
    fun `a new chat answered at once rings, an old one that only now is listed does not`() {
        val shade = Shade()
        assertEquals(listOf(ANSWERED), shade.look(state { chat("a", null, JUST); chat("b", null, OLD) }))
        assertEquals(emptyList<String>(), shade.look(state { chat("a", null, JUST); chat("b", null, OLD) }))
    }

    @Test
    fun `the chat on the screen does not ring, and a failed answer is none`() {
        val bells = Bells(on = true)
        val done = ring(state { chat("a", null, JUST) }, emptyList(), bells, emptySet(), noon, open = "a")
        assertTrue(done.post.isEmpty() && done.stay.isEmpty())
        // Nor later, when he has left it.
        assertTrue(ring(state { chat("a", null, JUST) }, emptyList(), bells, done.told, noon).post.isEmpty())
        assertEquals(emptyList<String>(), Shade().look(state { chat("a", null, JUST, "Claude did not start") }))
        assertEquals(listOf("demo chat: Claude waits for a permission > talk:a"), Shade().look(state { chat("a", "asks", JUST) }))
    }

    @Test
    fun `a chat in a folder is named after it`() {
        val state = state {
            chat("a", null, JUST)
            getJSONArray("chats").getJSONObject(0).put("project", JSONObject.NULL).put("folder", "~/Work/site")
        }
        assertEquals(listOf("site chat: Claude answered > talk:a"), Shade().look(state))
    }

    @Test
    fun `each kind says what it is and where it opens`() {
        val state = state {
            need("question", "302", "Should the search ignore case?")
            need("permission", "301", "Claude asks for a permission")
            need("account", "303", "work: no login")
            need("stopped", "401", "merge conflict in sync.py")
            step("103", "done", "2026-12-22T13:02:00+01:00")
        }
        assertEquals(
            listOf(
                "demo 103: Done, to read > report:demo/103",
                "notes 302: Claude asks you > chat:notes/302",
                "notes 301: Claude waits for a permission > chat:notes/301",
                "notes 303: Cannot start: the Claude account waits for you > chat:notes/303",
                "notes 401: The run stopped > chat:notes/401",
            ),
            Shade(everything).look(state),
        )
    }

    @Test
    fun `a finished step is off at first, and mails never ring`() {
        val state = state {
            step("103", "done", "2026-12-22T13:02:00+01:00")
            need("mail", null, project = "internship")
        }
        assertEquals(emptyList<String>(), Shade().look(state))
    }

    @Test
    fun `once per thing, also when hubd or the phone starts again`() {
        val shade = Shade()
        assertEquals(1, shade.look(state { need("question", "302", "A?") }).size)
        // hubd started again: another time, the same question.
        assertEquals(0, shade.look(state { need("question", "302", "A?", "2026-12-22T15:00:00+01:00") }).size)
        // The phone started again: its shade is empty, what was told is kept.
        assertEquals(0, Shade(told = shade.told).look(state { need("question", "302", "A?") }).size)
        // A second question rings and takes the place of the first.
        assertEquals(1, shade.look(state { need("question", "302", "A?"); need("question", "302", "B?") }).size)
        assertEquals(1, shade.shown.size)
    }

    @Test
    fun `the next command of a step is a new thing`() {
        val shade = Shade()
        shade.look(state { need("permission", "302") })
        assertEquals(1, shade.look(state { need("permission", "302", since = "2026-12-22T14:09:00+01:00") }).size)
    }

    @Test
    fun `it goes away when the thing is done or answered here`() {
        val asked = state {
            need("question", "302", "Should the search ignore case?")
            need("permission", "301")
        }
        val shade = Shade()
        shade.look(asked)
        val answer = Tap("1", "answer", "notes", "302", null, noon, question = "Should the search ignore case?")
        assertEquals(0, shade.look(asked, answer).size)
        assertEquals(listOf("notes 301"), shade.shown.values.map { it.title })
        shade.look(state())
        assertTrue(shade.shown.isEmpty())
    }

    @Test
    fun `a tap the laptop answered while the app was closed holds nothing back`() {
        fun JSONObject.ack(result: String) =
            put("acks", JSONObject().put("1", JSONObject().put("result", result).put("reason", "x").put("at", "$noon")))
        // The outbox still says that both wait: it reads the acks only while the app is open.
        val shade = Shade(everything)
        val changes = Tap("1", "changes", "demo", "103", null, noon)
        assertEquals(0, shade.look(state { step("103", "done", "2026-12-22T11:00:00+01:00") }, changes).size)
        val again = state { step("103", "done", "2026-12-22T13:00:00+01:00"); ack("done") }
        assertEquals(listOf("demo 103: Done, to read > report:demo/103"), shade.look(again, changes))

        val answer = Tap("1", "answer", "notes", "302", null, noon, question = "Should the search ignore case?")
        val asked: JSONObject.() -> Unit = { need("question", "302", "Should the search ignore case?") }
        assertEquals(0, shade.look(state(asked), answer).size)
        val refused = state { asked(); ack("refused") }
        assertEquals(listOf("notes 302: Claude asks you > chat:notes/302"), shade.look(refused, answer))
    }

    @Test
    fun `a bulk run rings once at its end and opens the last report`() {
        val shade = Shade(everything)
        val first = "2026-12-22T13:00:00+01:00"
        val second = "2026-12-22T14:00:00+01:00"
        assertEquals(0, shade.look(state { step("103", "done", first); bulk("running", "103", "104", at = "104") }).size)
        val done = state { step("103", "done", first); step("104", "done", second); bulk("done", "103", "104") }
        assertEquals(listOf("demo sprint 1: Bulk run done, 2 steps to read > report:demo/104"), shade.look(done))
        assertEquals(0, shade.look(done).size)
        // Both checked on the phone.
        shade.look(done, Tap("1", "checked_steps", "demo", null, null, noon, steps = listOf("103", "104")))
        assertTrue(shade.shown.isEmpty())
        // One ran again by itself after that: this is a step, not the bulk run again.
        val again = state { step("103", "done", "2026-12-22T18:00:00+01:00"); bulk("done", "103") }
        shade.told = shade.told!! + "${Kind.BULK_DONE}/demo/1/[103]"
        assertEquals(listOf("demo 103: Done, to read > report:demo/103"), shade.look(again))
    }

    @Test
    fun `a stopped bulk run is one thing, with or without its need`() {
        val shade = Shade(everything)
        fun stopped(change: JSONObject.() -> Unit = {}) = state {
            step("103", "done", "2026-12-22T13:00:00+01:00")
            step("104", "doing")
            bulk("stopped", "103", "104", at = "104")
            change()
        }
        assertEquals(listOf("demo 104: The run stopped > chat:demo/104"), shade.look(stopped()))
        assertEquals(0, shade.look(stopped { need("stopped", "104", project = "demo") }).size)
        // Over: the step was done by hand. It was not in a run any more, so it tells its own end.
        assertEquals(
            listOf("demo 104: Done, to read > report:demo/104"),
            shade.look(stopped { step("104", "done", "2026-12-22T16:00:00+01:00") }),
        )
        assertFalse(shade.shown.values.any { it.kind == Kind.BULK_STOPPED })
    }

    @Test
    fun `a muted project or step is silent, and does not ring for old things after`() {
        val asked = state { need("question", "302", "A?"); need("question", "301", "B?") }
        val step = Shade(Bells(on = true, muted = setOf("notes/302")))
        assertEquals(listOf("notes 301: Claude asks you > chat:notes/301"), step.look(asked))
        step.bells = step.bells.turned("notes/302")
        assertEquals(0, step.look(asked).size)
        assertEquals(0, Shade(Bells(on = true, muted = setOf("notes"))).look(asked).size)
        // Muted while it stands there.
        val late = Shade()
        late.look(asked)
        late.bells = late.bells.turned("notes")
        late.look(asked)
        assertTrue(late.shown.isEmpty())
    }

    @Test
    fun `a kind that is off is silent`() {
        assertEquals(0, Shade(Bells(on = true).switched(Kind.ASKS)).look(state { need("question", "302") }).size)
    }

    @Test
    fun `what waits when they are turned on does not ring`() {
        val shade = Shade(told = null)
        assertEquals(0, shade.look(state { need("question", "302", "A?") }).size)
        assertEquals(1, shade.look(state { need("question", "302", "A?"); need("question", "301", "B?") }).size)
    }

    @Test
    fun `the evening asks for a plan only when there is none`() {
        val evening = OffsetDateTime.parse("2026-12-22T20:00:00+01:00")
        val shade = Shade()
        val empty = state { put("plan", JSONArray()) }
        assertEquals(0, shade.look(empty, now = evening.minusMinutes(1)).size)
        assertEquals(listOf("Plan tomorrow: No project is chosen yet > day"), shade.look(empty, now = evening))
        assertEquals(0, shade.look(empty, now = evening.plusHours(6)).size)
        assertEquals(1, shade.shown.size)
        val tap = Tap("1", "plan", "demo", null, null, evening, date = "2026-12-23", goal = "104")
        shade.look(empty, tap, now = evening.plusHours(1))
        assertTrue(shade.shown.isEmpty())
        // The example has a plan for the 23rd.
        assertEquals(0, Shade().look(state(), now = evening).size)
        assertEquals(evening, nextEvening(evening.minusHours(3)))
        assertEquals(evening.plusDays(1), nextEvening(evening))
    }

    @Test
    fun `no notification holds the question or the command`() {
        val shade = Shade(everything)
        shade.look(state { need("question", "302", "SECRET"); need("account", "301", "SECRET"); need("stopped", "401", "SECRET") })
        assertEquals(3, shade.shown.size)
        assertFalse(shade.shown.values.any { "SECRET" in it.title + it.text })
    }

    @Test
    fun `a chat without a step rings when it waits, without its title`() {
        val asked = state {
            val all = JSONObject(example).getJSONArray("chats")
            val talk = (0 until all.length()).map(all::getJSONObject).single { it.get("run") == "asks" }
            getJSONArray("chats").put(talk.put("title", "SECRET"))
        }
        val talk = asked.chats.single { it.run == "asks" }
        val shade = Shade()
        val rang = shade.look(asked).single()
        assertTrue(rang, rang.endsWith(" chat: Claude waits for a permission > talk:${talk.chat}"))
        assertFalse("SECRET" in rang)
        assertEquals(0, shade.look(asked).size)
        assertTrue(canOpen("talk:${talk.chat}", asked.projects, asked.chats))
        assertFalse(canOpen("talk:other", asked.projects, asked.chats))
        assertEquals(
            listOf("project:demo", LIST, "talk:x"),
            listOf("project:demo").goFromBell("talk:x"),
        )
    }

    @Test
    fun `a tap opens the page, and back goes to its project`() {
        val projects = state().projects
        assertTrue(canOpen("chat:notes/302", projects))
        assertTrue(canOpen(DAY, projects))
        assertTrue(canOpen(LIST, projects))
        assertFalse(canOpen("chat:other/1", projects))
        assertFalse(canOpen("settings", projects))
        assertEquals(
            listOf("project:demo", "project:notes", "chat:notes/302"),
            listOf("project:demo", "chat:notes/302").goFromBell("chat:notes/302"),
        )
        assertEquals(listOf("project:demo", DAY), listOf("project:demo").goFromBell(DAY))
    }
}
