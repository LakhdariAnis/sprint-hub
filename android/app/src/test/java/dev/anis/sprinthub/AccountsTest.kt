package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

private val fixtures = File(System.getProperty("fixtures")!!)
private val example = File(fixtures, "state.json").readText()
private val key = JSONObject(File(fixtures, "key.json").readText()).getString("key")
private val now = OffsetDateTime.parse("2026-12-22T14:35:00+01:00")

private fun account(name: String, percent: Int = 10, login: Boolean = true, title: String? = null) = Account(
    name,
    Limit(percent, if (percent >= 95) "full" else "ok", null),
    null,
    now,
    null,
    title,
    null,
    login,
)

private fun talk(chat: String = "new", was: List<String> = listOf("old"), full: Full? = null, move: Move? = null) =
    Talk(chat, null, "personal", "Title", "sonnet", "medium", now, null, null, null, "tap-1", account = "claude", full = full, move = move, was = was)

private val usage = listOf(account("claude"), account("backup", title = "Spare"))

class AccountsTest {
    @get:Rule val temp = TemporaryFolder()

    private val vault by lazy { temp.newFolder("Hub") }
    private val outbox by lazy { Outbox(temp.newFolder("outbox")) }

    private fun tap(action: String, fields: Map<String, Any?>) = outbox.send(vault, key, action, fields, now)

    @Test
    fun `the state says the account of every chat, step and login`() {
        val state = parseState(example)
        assertTrue(knowsAccounts(state.usage))
        assertEquals("My own", accountName(state.usage, "personal"))
        assertEquals("claude", state.steps().first().account)
        assertEquals("backup", state.chats.first { it.move != null }.move!!.to)
    }

    @Test
    fun `an old state has no account, and nothing is offered`() {
        val old = JSONObject(example).apply {
            for (name in listOf("usage", "steps", "chats")) {
                val all = getJSONArray(name)
                for (n in 0 until all.length()) {
                    val gone = if (name == "usage") listOf("title", "color", "login") else listOf("account", "full", "move", "was")
                    for (field in gone) all.getJSONObject(n).remove(field)
                }
            }
        }
        val state = parseState(old.toString())
        assertEquals(false, knowsAccounts(state.usage))
        assertNull(state.steps().first().account)
        assertNull(state.chats.first().move)
        assertEquals(emptyList<String>(), state.chats.first().was)
    }

    @Test
    fun `what each account has left, and which cannot take a chat`() {
        assertEquals("5 h 90 % left, week not known", leftText(account("a"), now))
        assertEquals("no login", leftText(account("a", login = false), now))
        assertNull(whyNoMove(account("a"), now))
        assertEquals("full", whyNoMove(account("a", 96), now))
        assertEquals("no login", whyNoMove(account("a", login = false), now))
    }

    @Test
    fun `a moved chat is still the same chat`() {
        val talks = listOf(talk())
        assertNotNull(talkOf(talks, "old"))
        assertTrue(canOpen("$TALK:old", emptyList(), talks))
        assertEquals("old", talk().firstId)
        // What he wrote before the move still shows in it.
        val sent = tap("chat_message", chatMessageFields("old", "hi"))!!
        assertEquals(listOf(sent.id), talkMessages(talk(), "old", null, listOf(sent)).map { it.id })
    }

    @Test
    fun `an answer that rang before a move does not ring again`() {
        fun state(chat: String, was: List<String>) = JSONObject(example).let { root ->
            val row = root.getJSONArray("chats").getJSONObject(0)
            row.put("chat", chat).put("was", org.json.JSONArray(was)).put("run", JSONObject.NULL).put("error", JSONObject.NULL)
            parseState(root.toString())
        }
        val told = news(state("old", emptyList()), emptyList(), emptySet(), now).keys
        val after = news(state("new", listOf("old")), emptyList(), told, now).keys
        assertEquals(emptySet<String>(), after.filter { it.startsWith("${Kind.ANSWER}/$TALK/") }.toSet() - told)
    }

    @Test
    fun `a tap moves a chat or a step, and the chat says so until the laptop did it`() {
        val of = mover(talk())
        val sent = tap("move_chat", moveFields(of, "backup"))!!
        assertEquals("move/new" to "backup", sent.target to sent.account)
        assertNull(tap("move_chat", moveFields(of, "backup"))) // the same again
        assertEquals("moves to Spare", moveLine(of, listOf(sent), usage)!!.text)
        val busy = sent.copy(result = "waiting", reason = "Claude is answering: it moves right after that")
        assertEquals("moves to Spare. Claude is answering: it moves right after that", moveLine(of, listOf(busy), usage)!!.text)
        val refused = sent.copy(result = "refused", reason = "Spare is full")
        assertEquals("Not moved to Spare: Spare is full", moveLine(of, listOf(refused), usage)!!.text)
        assertEquals(sent.id, moveLine(of, listOf(refused), usage)!!.tap!!.id)
        assertNull(moveLine(of, listOf(sent.copy(result = "done")), usage))
        // Another account takes its place.
        assertNotNull(tap("move_chat", moveFields(of, "claude")))
    }

    @Test
    fun `a step is named by its project and number`() {
        val step = parseState(example).steps().first()
        val sent = tap("move_chat", moveFields(mover(step), "personal"))!!
        assertEquals("move/${step.project}/${step.step}", sent.target)
        assertTrue(mover(step).mine(sent))
        assertEquals(false, mover(talk()).mine(sent))
    }

    @Test
    fun `a move the laptop knows of shows without a tap of this phone`() {
        fun line(state: String, reason: String?) = moveLine(mover(talk(move = Move("backup", state, reason))), emptyList(), usage)!!
        assertEquals("moves to Spare", line("moving", null).text)
        assertEquals("Not moved to Spare: it is open in a terminal", line("refused", "it is open in a terminal").text)
    }

    @Test
    fun `a full account offers who has the most room`() {
        val of = mover(talk(full = Full("claude", listOf("backup", "personal"))))
        assertEquals("backup", goOnWith(of, emptyList()))
        assertNull(goOnWith(of, listOf(tap("move_chat", moveFields(of, "backup"))!!)))
        assertNull(goOnWith(mover(talk(full = Full("claude", emptyList()))), emptyList()))
        assertNull(goOnWith(mover(talk()), emptyList()))
    }

    @Test
    fun `the account of a project is changed with a tap`() {
        val project = parseState(example).projects.first()
        val sent = tap("project_account", linkedMapOf("project" to project.id, "account" to "backup"))!!
        assertNull(tap("project_account", linkedMapOf("project" to project.id, "account" to "backup")))
        assertEquals("changes to Spare", projectAccountNote(project, listOf(sent), usage))
        val refused = sent.copy(result = "refused", reason = "there is no account backup")
        assertEquals("Not changed to Spare: there is no account backup", projectAccountNote(project, listOf(refused), usage))
        assertNull(projectAccountNote(project, listOf(sent.copy(result = "done")), usage))
    }

    @Test
    fun `a new chat names its account only when it was chosen`() {
        assertEquals(false, "account" in newChatFields("demo", null, MODEL, EFFORT, "hi"))
        assertEquals("backup", newChatFields("demo", null, MODEL, EFFORT, "hi", account = "backup")["account"])
    }

    private fun State.steps() = projects.flatMap { p -> p.groups.flatMap { it.steps } }
}
