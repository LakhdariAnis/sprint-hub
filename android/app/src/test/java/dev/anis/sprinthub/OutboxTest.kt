package dev.anis.sprinthub

import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The same example files as hubd's tests. */
private val fixtures = File(System.getProperty("fixtures")!!)
private val example = JSONObject(File(fixtures, "key.json").readText())
private val key = example.getString("key")
private val now = OffsetDateTime.parse("2026-12-22T14:32:05+01:00")
private val checked = linkedMapOf<String, Any?>("project" to "demo", "step" to "103", "done_at" to "2026-12-22T13:02:00+01:00")

class OutboxTest {
    @get:Rule val temp = TemporaryFolder()

    private val vault by lazy { temp.newFolder("Hub") }
    private val own by lazy { temp.newFolder("outbox") }
    private val inbox get() = File(vault, "phone/inbox").listFiles().orEmpty().toList()

    private fun send(outbox: Outbox = Outbox(own)) = outbox.send(vault, key, "checked", checked, now)

    @Test
    fun `taps in one second keep their order`() {
        val outbox = Outbox(own)
        val sent = List(4) { outbox.send(vault, key, "message", mapOf("project" to "demo", "step" to "103", "text" to "$it"), now)!! }
        assertEquals(sent.map { it.id }.sorted(), sent.map { it.id })
        assertEquals(4, sent.map { it.id.substringBefore('-') }.toSet().size)
        assertEquals("20261222T133205Z", sent[0].id.substringBefore('-'))
    }

    @Test
    fun `the choice of a profile is sent, and a new one drops the refusal of an old one`() {
        val outbox = Outbox(own)
        val first = outbox.send(vault, key, "profile", mapOf("choice" to "away"), now)!!
        assertEquals("away" to "profile", first.text to first.target)
        outbox.update(vault, mapOf(first.id to Ack("refused", "an older hubd")), now)
        val second = outbox.send(vault, key, "profile", mapOf("choice" to "laptop"), now)!!
        assertEquals(listOf(second.id), outbox.all().map { it.id })
    }

    private val message = linkedMapOf<String, Any?>("project" to "demo", "step" to "103", "text" to "")

    private fun picture(end: String, content: String) = temp.newFile("p$content.$end").apply { writeText(content) }

    @Test
    fun `the pictures are in the vault as the signed tap names them`() {
        val own = listOf(picture("jpg", "one"), picture("png", "two"))
        val tap = Outbox(this.own).send(vault, key, "message", message, now, own)!!
        assertEquals(2, tap.pictures)
        val body = JSONObject(JSONObject(inbox.single().readText()).getString("payload"))
        val named = body.getJSONArray("pictures")
        for ((i, source) in own.withIndex()) {
            val field = named.getJSONObject(i)
            assertTrue(Regex("[0-9a-f]{32}\\.${source.extension}").matches(field.getString("name")))
            val there = File(vault, "phone/pictures/${field.getString("name")}").readBytes()
            assertEquals(source.readText(), String(there))
            assertEquals(there.size, field.getInt("size"))
            val hash = MessageDigest.getInstance("SHA-256").digest(there).joinToString("") { "%02x".format(it) }
            assertEquals(hash, field.getString("sha256"))
        }
    }

    @Test
    fun `the pictures come first, and without them there is no tap`() {
        // The inbox cannot be written: the picture is there all the same, so it was written first.
        File(vault, "phone").mkdirs()
        File(vault, "phone/inbox").writeText("in the way")
        assertThrows(IOException::class.java) {
            Outbox(own).send(vault, key, "message", message, now, listOf(picture("jpg", "one")))
        }
        assertEquals(1, File(vault, "phone/pictures").list()!!.size)
        // The pictures cannot be written: no tap, and none that a later read would send.
        File(vault, "phone/inbox").delete()
        File(vault, "phone/pictures").deleteRecursively()
        File(vault, "phone/pictures").writeText("in the way")
        assertThrows(IOException::class.java) {
            Outbox(own).send(vault, key, "message", message, now, listOf(picture("jpg", "two")))
        }
        assertTrue(inbox.isEmpty())
        assertTrue(Outbox(own).all().isEmpty())
    }

    @Test
    fun `an open usage page is said, and nothing waits for an answer`() {
        val outbox = Outbox(own)
        outbox.look(vault, key, now)
        val body = JSONObject(JSONObject(inbox.single().readText()).getString("payload"))
        assertEquals("usage_open", body.getString("action"))
        assertEquals(listOf("action", "id", "made_at", "version"), body.keys().asSequence().toList().sorted())
        assertTrue(outbox.all().isEmpty())
    }

    @Test
    fun `the typed code gives the key`() {
        assertEquals(key, keyFromCode(example.getString("typed")))
        assertEquals(key, keyFromCode(example.getString("code")))
        assertEquals(example.getString("key_check"), keyCheck(key))
        assertNull(keyFromCode("DEM0"))
        assertNull(keyFromCode("UEM0-DEM0-DEM0-DEM0-DEM0"))
    }

    @Test
    fun `every example tap is written byte for byte`() {
        val files = File(fixtures, "inbox").listFiles()!!.sorted()
        assertEquals(31, files.size)
        for (file in files) {
            val text = file.readText()
            val body = JSONObject(JSONObject(text).getString("payload"))
            val action = body.getString("action")
            val order = when (action) {
                "checked", "approve_step" -> listOf("project", "step", "done_at")
                "checked_steps" -> listOf("project", "steps")
                "changes" -> listOf("project", "step", "done_at", "comment")
                "approve_sprint" -> listOf("project", "sprint", "steps")
                "answer" -> listOf("project", "step", "question", "answer")
                "deadline" -> listOf("date", "text")
                "plan" -> listOf("date", "project", "mode", "goal")
                "profile" -> listOf("choice")
                "usage_open", "screen_off" -> emptyList()
                // From 1.0.0 on without a step: with `app`, or with `show` alone.
                "screen_on" -> listOf("project", "step", "show", "app").filter(body::has)
                "start_step", "stop_step" -> listOf("project", "step")
                "start_bulk" -> listOf("project", "sprint", "steps")
                "stop_bulk" -> listOf("project", "sprint", "running")
                "stop_chat" -> listOf("chat")
                "chat_model" -> listOf("chat", "model", "effort")
                // Of a chat without a step, or of a step.
                "move_chat" -> listOf("chat", "project", "step", "account").filter(body::has)
                "project_account" -> listOf("project", "account")
                "new_chat" -> listOf("project", "place", "model", "effort", "text", "pictures")
                "chat_message" -> listOf("chat", "text", "pictures")
                "new_project" -> listOf("name", "kind", "text", "pictures")
                "permission" -> listOf("chat", "request", "hash", "answer")
                // `pictures` is new in 0.10.0: a message without them is written as in 0.9.0.
                else -> listOf("project", "step", "text") + listOf("pictures").filter(body::has)
            }
            val fields = order.associateWith { name ->
                when (val value = body.get(name)) {
                    // Android's JSONObject keeps no order to rely on here.
                    is JSONObject -> value.keys().asSequence().sorted()
                        .associateWith { if (value.isNull(it)) null else value.getString(it) }
                    is JSONArray -> List(value.length()) { n ->
                        val item = value.get(n)
                        if (item is JSONObject) listOf("name", "size", "sha256").associateWith { item.get(it) } else item
                    }
                    JSONObject.NULL -> null
                    else -> value
                }
            }
            val payload = payload(body.getString("id"), body.getString("made_at"), action, fields)
            assertEquals(file.name, text, inboxText(payload, sign(key, payload)))
        }
    }

    @Test
    fun `the example question has the hash of its exact text`() {
        val ask = JSONObject(File(fixtures, "ask.json").readText())
        val digest = MessageDigest.getInstance("SHA-256").digest(ask.getString("call").toByteArray())
        assertEquals(ask.getString("hash"), digest.joinToString("") { "%02x".format(it) })
        assertEquals("Bash", JSONObject(ask.getString("call")).getString("tool"))
    }

    @Test
    fun `a tap is written whole and waits`() {
        val outbox = Outbox(own)
        val tap = send(outbox)!!
        assertEquals(listOf("${tap.id}.json"), inbox.map { it.name }) // no .tmp left
        assertEquals(inbox.single().readText(), File(own, "${tap.id}.json").readText())
        assertEquals("2026-12-22T14:32:05+01:00", JSONObject(JSONObject(inbox.single().readText()).getString("payload")).getString("made_at"))
        assertTrue(tap.id.matches(Regex("20261222T133205Z-[0-9a-f]{8}")))
        assertTrue(outbox.update(vault, emptyMap(), now).single().waiting)
    }

    @Test
    fun `the same step cannot be sent twice while it waits`() {
        val outbox = Outbox(own)
        send(outbox)
        assertNull(send(outbox))
        assertNull(outbox.send(vault, key, "changes", checked + ("comment" to "no"), now))
        assertEquals(1, inbox.size)
    }

    @Test
    fun `an approval holds back the steps of its sprint`() {
        val outbox = Outbox(own)
        outbox.send(vault, key, "approve_sprint", linkedMapOf("project" to "demo", "sprint" to 1, "steps" to emptyMap<String, String>()), now)
        assertEquals("approve_sprint", outbox.all().waitingFor("demo", "103", 1)?.action)
        assertNull(outbox.all().waitingFor("demo", "203", 2))
        assertNull(outbox.all().waitingFor("notes", "103", 1))
    }

    @Test
    fun `done shows for a while, then goes`() {
        val outbox = Outbox(own)
        val tap = send(outbox)!!
        val done = outbox.update(vault, mapOf(tap.id to Ack("done", null)), now).single()
        assertEquals("done", done.result)
        assertEquals(emptyList<Tap>(), outbox.update(vault, emptyMap(), now.plusMinutes(11)))
        assertEquals(emptyList<File>(), own.listFiles()!!.toList())
    }

    @Test
    fun `refused stays with its reason until Anis drops it`() {
        val outbox = Outbox(own)
        val tap = send(outbox)!!
        outbox.update(vault, mapOf(tap.id to Ack("refused", "103 ran again")), now)
        val kept = outbox.update(vault, emptyMap(), now.plusDays(30)).single()
        assertEquals("refused" to "103 ran again", kept.result to kept.reason)
        val again = send(outbox)!! // it can be sent again, and the old refusal goes
        assertEquals(listOf(again.id), outbox.all().map { it.id })
        outbox.drop(again.id)
        assertEquals(emptyList<Tap>(), outbox.all())
    }

    @Test
    fun `an app killed before the ack still waits`() {
        val tap = send()!!
        val again = Outbox(own)
        assertEquals(listOf(tap.id), again.update(vault, emptyMap(), now).map { it.id })
        assertNull(send(again))
        assertEquals("done", again.update(vault, mapOf(tap.id to Ack("done", null)), now).single().result)
    }

    @Test
    fun `a tap cut off before it reached the vault is written again`() {
        val tap = send()!!
        inbox.single().delete()
        File(own, "${tap.id}.json").renameTo(File(own, "${tap.id}.new"))
        assertTrue(Outbox(own).update(vault, emptyMap(), now).single().waiting)
        assertEquals(listOf("${tap.id}.json"), inbox.map { it.name })
    }

    @Test
    fun `with no vault nothing is kept`() {
        assertThrows(IOException::class.java) {
            Outbox(own).send(File(temp.root, "gone"), key, "checked", checked, now)
        }
        assertEquals(emptyList<Tap>(), Outbox(own).all())
    }

    @Test
    fun `after 7 days with no ack it never arrived`() {
        send()
        val tap = Outbox(own).update(vault, emptyMap(), now.plusDays(7)).single()
        assertEquals("refused", tap.result)
        assertEquals("It never arrived at the laptop.", tap.reason)
    }

    @Test
    fun `a deadline, an answer and a plan are kept and do not block the step`() {
        val outbox = Outbox(own)
        fun send(action: String, vararg fields: Pair<String, Any?>) = outbox.send(vault, key, action, linkedMapOf(*fields), now)
        val tick = arrayOf("date" to "2026-12-20", "text" to "TP report")
        val answer = arrayOf("project" to "demo", "step" to "103", "question" to "Case?", "answer" to "Yes")
        val plan = arrayOf("date" to "2026-12-23", "project" to "demo", "mode" to "alone", "goal" to "104")
        send("deadline", *tick)!!
        send("answer", *answer)!!
        send("plan", *plan)!!
        send("plan", *plan)!! // several can wait, the newest wins
        assertNull(send("deadline", *tick))
        assertNull(send("answer", *answer))
        assertNull(outbox.all().waitingFor("demo", "103", null))
        assertTrue(send("checked", "project" to "demo", "step" to "103", "done_at" to null) != null)
        val kept = Outbox(own).all().associateBy { it.action }
        assertEquals("" to "TP report", kept.getValue("deadline").let { it.project to it.text })
        assertEquals("Case?" to "Yes", kept.getValue("answer").let { it.question to it.text })
        assertEquals("alone" to "104", kept.getValue("plan").let { it.mode to it.goal })
    }
}

class LinkTest {
    private val state = File(fixtures, "state.json").readText()

    private fun paired(check: Any?) = Seen(parseState(JSONObject(state).put("key_check", check ?: JSONObject.NULL).toString()), null)

    @Test
    fun `the phone sends only with the laptop's key`() {
        val mine = paired(keyCheck(key))
        assertEquals(Link.READY, link(key, mine))
        assertEquals(Link.UNPAIRED, link(null, mine))
        assertEquals(Link.LAPTOP_UNPAIRED, link(key, paired(null)))
        assertEquals(Link.OTHER_KEY, link(key, paired("00000000")))
        assertEquals(Link.NOTHING_TO_ANSWER, link(key, Seen(mine.state, Trouble.NEWER)))
        assertEquals(Link.NOTHING_TO_ANSWER, link(key, Seen(null, Trouble.NO_FILE)))
    }

    @Test
    fun `a code is taken when it is the laptop's`() {
        assertNull(codeProblem(example.getString("typed"), keyCheck(key)))
        assertNull(codeProblem(example.getString("code"), null))
        assertTrue(codeProblem("DEM1-DEM0-DEM0-DEM0-DEM0", keyCheck(key))!!.startsWith("The laptop"))
        assertTrue(codeProblem("hello", null)!!.startsWith("A code"))
    }
}
