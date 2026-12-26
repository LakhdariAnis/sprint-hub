package dev.anis.sprinthub

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime
import kotlin.math.roundToInt
import kotlinx.coroutines.delay

/** The accounts of the laptop, for who shows one beside something else. */
val LocalUsage = compositionLocalOf { emptyList<Account>() }

/** The time of now, every second while [on]: the age of live numbers counts up. */
@Composable
fun ticking(on: Boolean, now: OffsetDateTime): OffsetDateTime {
    val time by produceState(now, on) {
        while (on) {
            value = OffsetDateTime.now()
            delay(1000)
        }
    }
    return if (on) time else now
}

/** The colour of a number: grey when it is old, never that of a live one. */
fun levelColor(level: String?, old: Boolean): Color = when {
    old -> Ink.soft
    level == "full" -> Ink.red
    level == "warn" -> Ink.yellow
    else -> Ink.blue
}

/** On top of the + page: `claude 62% 84%  pc 45% 64°`, and how old each is. A tap opens the page. */
@Composable
fun UsageLine(usage: List<Account>, resources: Resources?, now: OffsetDateTime, onClick: () -> Unit) = Column(
    Modifier
        .fillMaxWidth()
        .panel()
        .clickable(role = Role.Button, onClickLabel = "Usage", onClick = onClick)
        .semantics(mergeDescendants = true) {}
        .heightIn(min = 56.dp)
        .padding(horizontal = 14.dp, vertical = 8.dp),
) {
    val claude = usage.find { it.name == "claude" }
    val old = accountOld(claude?.at, now)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Words("claude", size = 14.sp, mono = true)
        for (limit in listOf(claude?.fiveHour, claude?.week)) {
            val percent = percentOf(limit, now)
            Words(
                percent?.let { "$it%" } ?: "?",
                color = levelColor(limit?.level, old || percent == null),
                size = 14.sp,
                bold = true,
                mono = true,
            )
        }
        val pc = resources?.pc
        Words(
            "pc ${pc?.cpu?.let { "${it.roundToInt()}%" } ?: "?"} ${pc?.heat?.let { "$it°" } ?: "?"}",
            Modifier.weight(1f),
            if (resources == null || pcOld(resources.at, now)) Ink.soft else Ink.text,
            14.sp,
            mono = true,
            align = androidx.compose.ui.text.style.TextAlign.End,
        )
    }
    Words("claude ${agoText(claude?.at, now)}, pc ${agoText(resources?.at, now)}  >", color = Ink.soft, size = 12.sp, mono = true)
}

/** `5 h  62 %  new at 17:40`, and the bar under it. */
@Composable
private fun LimitRow(name: String, limit: Limit?, old: Boolean, now: OffsetDateTime) {
    val percent = percentOf(limit, now)
    val color = levelColor(limit?.level, old || percent == null)
    Column(Modifier.semantics(mergeDescendants = true) {}, Arrangement.spacedBy(2.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp)) {
            Words(name, color = Ink.soft, size = 14.sp, mono = true)
            Words(percent?.let { "$it %" } ?: "not known", color = color, size = 14.sp, bold = true, mono = true)
            Words(
                resetText(limit, now).orEmpty(),
                Modifier.weight(1f),
                Ink.soft,
                13.sp,
                mono = true,
                align = androidx.compose.ui.text.style.TextAlign.End,
            )
        }
        if (percent != null) Bar(percent / 100f, color)
    }
}

@Composable
private fun AccountCard(account: Account, now: OffsetDateTime) = Card {
    val old = accountOld(account.at, now)
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp)) {
        Words(account.title ?: account.name, Modifier.weight(1f), account.color?.let(::projectColor) ?: Ink.text, bold = true)
        // Its numbers, if there are any left, are of before: the card says only what matters.
        if (account.login == false) {
            Words("no login", color = Ink.orange, size = 14.sp, bold = true, mono = true)
        } else {
            Words(agoText(account.at, now), color = if (old) Ink.orange else Ink.soft, size = 13.sp, mono = true)
        }
    }
    if (account.login == false) return@Card
    LimitRow("5 h ", account.fiveHour, old, now)
    LimitRow("week", account.week, old, now)
    account.why?.let { Words(it, color = Ink.orange, size = 14.sp) }
}

private class Stat(val name: String, val value: String, val under: String, val color: Color? = null)

private fun stats(it: Resources): List<Stat> {
    val pc = it.pc
    fun line(name: String, low: Double, high: Double) = spark(it.line[name].orEmpty(), low, high)
    return listOf(
        Stat("cpu", cpuText(pc.cpu), line("cpu", 0.0, 100.0)),
        Stat(
            "ram",
            gbText(pc.ram),
            (pc.ramTotal?.let { total -> "of ${total.roundToInt()} GB  ${line("ram", 0.0, total)}" }).orEmpty(),
        ),
        Stat(
            "heat",
            pc.heat?.let { heat -> "$heat°" } ?: "not known",
            line("heat", 30.0, 100.0),
            pc.heat?.let { heat -> if (heat >= 90) Ink.red else if (heat >= 80) Ink.yellow else null },
        ),
        Stat(
            "fan",
            pc.fan?.let { fan -> "$fan rpm" } ?: "not known",
            line("fan", 0.0, it.line["fan"].orEmpty().filterNotNull().maxOrNull() ?: 0.0),
        ),
        Stat(
            "disk",
            pc.disk?.let { free -> "${free.roundToInt()} GB" } ?: "not known",
            "free",
            // Under 10 GB nothing starts by itself.
            pc.disk?.let { free -> if (free < 10) Ink.yellow else null },
        ),
        Stat(
            "battery",
            pc.battery?.let { level -> "$level %" } ?: "not known",
            pc.plugged?.let { on -> if (on) "plugged in" else "on battery" }.orEmpty(),
        ),
    )
}

/** Two in a row. */
@Composable
private fun PcStats(resources: Resources, old: Boolean) = Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
    for (pair in stats(resources).chunked(2)) {
        Row(Modifier.height(IntrinsicSize.Max), Arrangement.spacedBy(10.dp)) {
            for (stat in pair) {
                Column(
                    Modifier.weight(1f).fillMaxHeight().panel().padding(12.dp).semantics(mergeDescendants = true) {},
                ) {
                    Words(stat.name, color = Ink.soft, size = 13.sp, mono = true)
                    val color = if (old) Ink.soft else stat.color ?: Ink.text
                    Words(stat.value, color = color, size = 19.sp, bold = true, mono = true)
                    Words(stat.under, color = Ink.soft, size = 13.sp, mono = true)
                }
            }
        }
    }
}

@Composable
private fun TakerRow(item: Taker, old: Boolean, onClick: (() -> Unit)?) = Column(
    Modifier
        .fillMaxWidth()
        .then(if (onClick == null) Modifier else Modifier.clickable(role = Role.Button, onClick = onClick))
        .semantics(mergeDescendants = true) {}
        .heightIn(min = 50.dp)
        .padding(start = 14.dp, top = 6.dp, bottom = 6.dp),
) {
    Words(if (item.kind == "step") "${item.id} ${item.title}" else item.title, lines = 2)
    Words(takesText(item.ram, item.cpu), color = if (old) Ink.soft else Ink.text, size = 13.sp, mono = true)
    for (program in item.programs) {
        Words("  ${program.name}  ${takesText(program.ram, program.cpu)}", color = Ink.soft, size = 12.sp, mono = true)
    }
}

/** Each project, the biggest first as the laptop has them. A tap unfolds its runs, chats and their programs. */
@Composable
private fun Takers(resources: Resources, state: State, old: Boolean, open: (String) -> Unit) = Rows {
    var unfolded by rememberSaveable { mutableStateOf(listOf<String>()) }
    for (share in resources.projects) {
        val id = share.project.orEmpty()
        val project = state.projects.find { it.id == id }
        val on = id in unfolded
        Row(
            Modifier
                .fillMaxWidth()
                .then(
                    if (share.items.isEmpty()) {
                        Modifier
                    } else {
                        Modifier.clickable(role = Role.Button) { unfolded = if (on) unfolded - id else unfolded + id }
                    },
                )
                .semantics(mergeDescendants = true) {
                    if (share.items.isNotEmpty()) stateDescription = if (on) "open" else "closed"
                }
                .heightIn(min = 56.dp)
                .padding(vertical = 8.dp),
            Arrangement.spacedBy(11.dp),
            Alignment.CenterVertically,
        ) {
            Tag(project)
            Column(Modifier.weight(1f)) {
                Words(project?.name ?: share.project ?: "no project", lines = 2)
                Words(takesText(share.ram, share.cpu), color = if (old) Ink.soft else Ink.text, size = 13.sp, mono = true)
            }
            if (share.items.isNotEmpty()) Words(if (on) "[-]" else "[+]", color = Ink.soft, mono = true)
        }
        if (!on) continue
        for (item in share.items) {
            // A job has nothing to open, nor has what this phone does not have.
            val place = when (item.kind) {
                "step" -> project?.groups?.flatMap { it.steps }?.find { it.step == item.id }?.let(::placeOf)
                "chat" -> "$TALK:${item.id}".takeIf { state.chats.any { it.chat == item.id } }
                else -> null
            }
            TakerRow(item, old, place?.let { { open(it) } })
        }
    }
    val (ram, cpu) = resources.other
    Column(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}.heightIn(min = 50.dp).padding(vertical = 8.dp)) {
        Words("everything else", color = Ink.soft)
        Words(takesText(ram, cpu), color = if (old) Ink.soft else Ink.text, size = 13.sp, mono = true)
    }
}

@Composable
fun UsagePage(seen: Seen, now: OffsetDateTime, folder: String, open: (String) -> Unit) {
    KeepOpen()
    val time = ticking(true, now)
    Screen(seen, folder) {
        val state = seen.state ?: return@Screen
        val resources = newer(state.resources, seen.live)
        if (state.usage.isEmpty() && resources == null) {
            item(key = "none") { Nothing("No numbers yet", "The laptop has not sent any. It does from hubd 0.11.0 on.") }
            return@Screen
        }
        heading("accounts")
        for (account in state.usage) item(key = "account:${account.name}") { AccountCard(account, time) }
        if (knowsAccounts(state.usage)) item(key = "add") { Words(ADD_ON_PC, color = Ink.soft, size = 14.sp) }
        if (resources == null) return@Screen
        val old = pcOld(resources.at, time)
        heading("the pc", "measured ${agoText(resources.at, time)}" + if (old) ", old" else "")
        item(key = "pc") { PcStats(resources, old) }
        heading("who takes it")
        item(key = "takes") { Takers(resources, state, old, open) }
    }
}
