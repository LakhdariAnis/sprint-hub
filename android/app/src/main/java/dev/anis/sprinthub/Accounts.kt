package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

/** Which Claude account a chat, a step and a project are in, and changing it (docs/phone-format.md). */

const val DEFAULT_ACCOUNT = "claude"
const val ADD_ON_PC = "Add an account or log in on the laptop: Usage page (U)."

/** The account is that full, or was when Claude last answered. [goOn]: who can go on, the most room first. */
class Full(val account: String, val goOn: List<String>)

/** As the laptop has it: `waiting`, `moving`, or `refused` with the reason. */
class Move(val to: String, val state: String, val reason: String?)

/** Only a laptop from 1.0.0 on can move a chat, and only it says who is logged in. */
fun knowsAccounts(usage: List<Account>): Boolean = usage.any { it.login != null }

fun accountName(usage: List<Account>, name: String): String = usage.find { it.name == name }?.title ?: name

/** `5 h 38 % left, week 16 % left`. */
fun leftText(account: Account, now: OffsetDateTime): String {
    if (account.login == false) return "no login"
    fun left(limit: Limit?) = percentOf(limit, now)?.let { "${(100 - it).coerceAtLeast(0)} % left" } ?: "not known"
    return "5 h ${left(account.fiveHour)}, week ${left(account.week)}"
}

/** Why no chat can go on in it now; null: it can. */
fun whyNoMove(account: Account, now: OffsetDateTime): String? = when {
    account.login == false -> "no login"
    listOf(account.fiveHour, account.week).any { it?.level == "full" && percentOf(it, now) != null } -> "full"
    else -> null
}

/** A chat without a step or a step's chat: what a move needs to know of it. */
class Mover(
    /** What names it in a tap. */
    val fields: Map<String, String>,
    val account: String?,
    val full: Full?,
    val move: Move?,
    /** Is this tap about it? */
    val mine: (Tap) -> Boolean,
)

fun mover(talk: Talk) =
    Mover(mapOf("chat" to talk.chat), talk.account, talk.full, talk.move) { it.chat in talk.ids }

fun mover(step: Step) = Mover(mapOf("project" to step.project, "step" to step.step), step.account, step.full, step.move) {
    it.chat == null && it.project == step.project && it.step == step.step
}

fun moveFields(mover: Mover, to: String): Map<String, Any?> = LinkedHashMap<String, Any?>(mover.fields).apply { put("account", to) }

/** What the chat says of a move. [tap]: the one of this phone that was refused, for its OK. */
class MoveLine(val text: String, val refused: Boolean, val tap: Tap? = null)

fun moveLine(mover: Mover, taps: List<Tap>, usage: List<Account>): MoveLine? {
    val tap = taps.lastOrNull { it.action == "move_chat" && mover.mine(it) }
    fun moves(to: String, reason: String?) = MoveLine(
        listOfNotNull("moves to ${accountName(usage, to)}", reason).joinToString(". "),
        refused = false,
    )
    fun not(to: String, reason: String?, of: Tap? = null) =
        MoveLine("Not moved to ${accountName(usage, to)}: $reason", refused = true, tap = of)
    val move = mover.move
    return when {
        tap != null && tap.waiting -> moves(tap.account.orEmpty(), tap.reason)
        move != null && move.state != "refused" -> moves(move.to, move.reason)
        tap?.result == "refused" -> not(tap.account.orEmpty(), tap.reason, tap)
        move != null -> not(move.to, move.reason)
        else -> null
    }
}

/** Who the button of a full account goes to; null: it is not full, nobody has room, or it moves already. */
fun goOnWith(mover: Mover, taps: List<Tap>): String? =
    mover.full?.goOn?.firstOrNull()?.takeIf { taps.none { it.action == "move_chat" && it.waiting && mover.mine(it) } }

/** Over the field of a chat: the move that is on its way or was refused, and the button of a full account. */
@Composable
fun MoveBar(mover: Mover) {
    val phone = LocalPhone.current
    val usage = LocalUsage.current
    if (!knowsAccounts(usage)) return
    var seen by rememberSaveable(mover.fields.toString()) { mutableStateOf<String?>(null) }
    moveLine(mover, phone.taps, usage)?.takeIf { it.text != seen }?.let { line ->
        Words(line.text, color = if (line.refused) Ink.orange else Ink.yellow, size = 14.sp)
        line.tap?.let { tap -> Button("OK") { seen = line.text; phone.dismiss(tap.id) } }
    }
    val full = mover.full ?: return
    if (phone.link != Link.READY) return
    val next = goOnWith(mover, phone.taps)
    if (next != null) {
        Words("${accountName(usage, full.account)} is full.", color = Ink.yellow, size = 14.sp)
        Button("go on with ${accountName(usage, next)}", main = true, mark = ">") {
            phone.send("move_chat", moveFields(mover, next))
        }
    } else if (full.goOn.isEmpty()) {
        Words("${accountName(usage, full.account)} is full, and no other account has room.", color = Ink.yellow, size = 14.sp)
    }
}

/** One row per account with what it has left; [moving]: those that cannot take a chat now are only shown. */
@Composable
fun AccountRows(usage: List<Account>, current: String?, now: OffsetDateTime, moving: Boolean, pick: (String) -> Unit) = Rows {
    for (account in usage) {
        val here = account.name == current
        val why = if (moving) whyNoMove(account, now) else null
        ItemRow(
            account.title ?: account.name,
            end = if (here) "now" else why.takeIf { it != "no login" },
            under = leftText(account, now),
            underColor = if (why != null || account.login == false) Ink.orange else Ink.soft,
            last = account === usage.last(),
            onClick = if (here || why != null) null else ({ pick(account.name) }),
        )
    }
}

/** `account` in the `...` of a chat or a step: a tap moves it. */
@Composable
fun AccountPick(mover: Mover, close: () -> Unit) {
    val phone = LocalPhone.current
    val usage = LocalUsage.current
    if (!knowsAccounts(usage) || mover.account == null) return
    Words("account", color = Ink.soft, size = 13.sp, mono = true)
    if (phone.link != Link.READY) {
        Words("${accountName(usage, mover.account)}. This phone only reads: pair it to move the chat.", color = Ink.yellow)
        return
    }
    AccountRows(usage, mover.account, OffsetDateTime.now(), moving = true) {
        close()
        phone.send("move_chat", moveFields(mover, it))
    }
    Words(ADD_ON_PC, color = Ink.soft, size = 14.sp)
}

/** What the project's row says under its account: a change on its way, or why it was refused. */
fun projectAccountNote(project: Project, taps: List<Tap>, usage: List<Account>): String? {
    val tap = taps.lastOrNull { it.action == "project_account" && it.project == project.id } ?: return null
    val to = accountName(usage, tap.account.orEmpty())
    return when {
        tap.waiting -> "changes to $to"
        tap.result == "refused" -> "Not changed to $to: ${tap.reason}"
        else -> null
    }
}

/** The account of a project, on its page; a tap opens the list. */
@Composable
fun AccountRow(project: Project) {
    val phone = LocalPhone.current
    val usage = LocalUsage.current
    val account = project.account ?: return
    if (!knowsAccounts(usage)) return
    var open by rememberSaveable(project.id) { mutableStateOf(false) }
    val note = projectAccountNote(project, phone.taps, usage)
    val refused = phone.taps.filter { it.action == "project_account" && it.project == project.id && it.result == "refused" }
    ItemRow(
        "Account",
        end = accountName(usage, account),
        under = note,
        underColor = if (refused.isNotEmpty()) Ink.orange else Ink.yellow,
        onClick = { open = true },
    )
    if (!open) return
    fun close() {
        open = false
        refused.forEach { phone.dismiss(it.id) }
    }
    Sheet("Account of ${project.name}", ::close) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            note?.let { Words(it, color = if (refused.isNotEmpty()) Ink.orange else Ink.yellow, size = 14.sp) }
            if (phone.link != Link.READY) {
                Words("This phone only reads: pair it to change the account.", color = Ink.yellow)
            } else {
                Words("New chats and steps use it. Chats that are open keep theirs.", color = Ink.soft, size = 14.sp)
                AccountRows(usage, account, OffsetDateTime.now(), moving = false) {
                    close()
                    phone.send("project_account", linkedMapOf("project" to project.id, "account" to it))
                }
                Words(ADD_ON_PC, color = Ink.soft, size = 14.sp)
            }
        }
    }
}
