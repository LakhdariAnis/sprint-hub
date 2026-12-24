package dev.anis.sprinthub

import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private val fixtures = File(System.getProperty("fixtures")!!)

private fun example(name: String) =
    asks(JSONObject().put("asks", org.json.JSONArray().put(JSONObject(File(fixtures, name).readText())))).single()

private fun call(tool: String, input: JSONObject) =
    readCall(JSONObject().put("tool", tool).put("input", input).put("folder", "/p").toString())!!

private fun Call.text() = lines.joinToString("\n") { it.text }

class PermitTest {
    @Test
    fun `the example command is read, and its hash is the one of hubd`() {
        val ask = example("ask.json")
        assertEquals(JSONObject(File(fixtures, "ask.json").readText()).getString("hash"), callHash(ask.call!!))
        val call = readCall(ask.call!!)!!
        assertEquals("Bash", call.tool)
        assertEquals("/home/demo/Projects/demo", call.folder)
        assertEquals("$ rm -r build/ && echo \"é → ok\"\nls -l\ndescription: Remove the old build", call.text())
    }

    @Test
    fun `one that is too long has no call`() {
        val ask = example("ask-long.json")
        assertNull(ask.call)
        assertEquals(true, ask.laptop!!.contains("too long for the phone"))
    }

    @Test
    fun `an edit shows what goes and what comes, and the rest of the input`() {
        val call = call(
            "Edit",
            JSONObject().put("file_path", "a.py").put("old_string", "x = 1\ny").put("new_string", "x = 2")
                .put("replace_all", true),
        )
        assertEquals("a.py\n- x = 1\n- y\n+ x = 2\nreplace_all: true", call.text())
        assertEquals(listOf(' ', '-', '-', '+', ' '), call.lines.map { it.sign })
    }

    @Test
    fun `a new file and another tool are shown whole`() {
        assertEquals("n.txt\n+ a/b", call("Write", JSONObject().put("file_path", "n.txt").put("content", "a/b")).text())
        val edits = org.json.JSONArray().put(JSONObject().put("new_string", "1\n2").put("old_string", "0"))
        assertEquals(
            "f\nedits:\n  -:\n    new_string:\n      1\n      2\n    old_string: 0",
            call("MultiEdit", JSONObject().put("file_path", "f").put("edits", edits)).text(),
        )
        assertEquals("url: http://x/y", call("WebFetch", JSONObject().put("url", "http://x/y")).text())
    }

    @Test
    fun `a hidden character is written out`() {
        assertEquals("ls \\u202egpj\\u200b\\u000d\u0020é\\u00a0🙂\t", visible("ls \u202egpj\u200b\r é\u00a0🙂\t"))
    }

    @Test
    fun `what cannot be read cannot be answered`() {
        assertNull(readCall("{\"tool\": \"Bash\"}"))
        assertNull(readCall("ls"))
    }

    @Test
    fun `a chat file of an older hubd has no question`() {
        assertEquals(emptyList<Ask>(), asks(JSONObject()))
    }
}

class PermitTapTest {
    @get:org.junit.Rule val temp = org.junit.rules.TemporaryFolder()

    private val vault by lazy { temp.newFolder("Hub") }
    private val outbox by lazy { Outbox(temp.newFolder("outbox")) }
    private val key = JSONObject(File(fixtures, "key.json").readText()).getString("key")
    private val now = java.time.OffsetDateTime.parse("2026-12-22T14:36:40+01:00")
    private val ask = example("ask.json")

    private fun answer(answer: String, ask: Ask = this.ask) =
        outbox.send(vault, key, "permission", permissionFields(ask, ask.call!!, answer), now)

    @Test
    fun `the answer is the example tap of the format`() {
        val tap = answer("allow")!!
        val example = JSONObject(File(fixtures, "inbox/20261222T133640Z-a3b4c5d6.json").readText())
        val sent = JSONObject(JSONObject(File(vault, "phone/inbox/${tap.id}.json").readText()).getString("payload"))
        val expected = JSONObject(example.getString("payload"))
        for (name in listOf("action", "chat", "request", "hash", "answer")) {
            assertEquals(expected.getString(name), sent.getString(name))
        }
    }

    @Test
    fun `one question is answered once, the next one is another`() {
        answer("allow")!!
        assertNull(answer("deny"))
        assertEquals("allow", outbox.all().answerTo(ask)!!.text)
        answer("deny", ask.copy(request = "other"))!!
    }

    @Test
    fun `what became of an answer stands over the question that is gone`() {
        val tap = answer("deny")!!
        assertEquals("you said no", goneText(outbox.all().answerTo(ask)))
        outbox.update(vault, mapOf(tap.id to Ack("refused", "this question does not wait any more", now)), now)
        assertEquals("not taken: this question does not wait any more", goneText(outbox.all().answerTo(ask)))
        assertEquals("answered on the laptop, or over", goneText(null))
        assertEquals(emptyList<Tap>(), outbox.update(vault, emptyMap(), now.plusMinutes(10)))
    }
}
