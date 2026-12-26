package dev.anis.sprinthub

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
