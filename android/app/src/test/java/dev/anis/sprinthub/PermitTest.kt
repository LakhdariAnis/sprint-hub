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
