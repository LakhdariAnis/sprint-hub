package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.edit
import java.time.Duration
import java.time.OffsetDateTime

/** The laptop's row: what is known of it, and what this phone can do. */
fun laptopRow(link: Link, writtenAt: OffsetDateTime?, now: OffsetDateTime): Pair<String, String> {
    val seen = when {
        writtenAt == null -> "Not seen yet"
        isOld(writtenAt, now) -> "Not seen for ${span(Duration.between(writtenAt, now))}"
        Duration.between(writtenAt, now).toMinutes() < 1 -> "Seen just now"
        else -> "Seen ${span(Duration.between(writtenAt, now))} ago"
    }
    return when (link) {
        Link.OTHER_KEY -> "Has a new code" to "only reads"
        Link.LAPTOP_UNPAIRED -> "$seen, not paired there" to "only reads"
        Link.UNPAIRED -> seen to "not paired"
        Link.NOTHING_TO_ANSWER -> seen to "only reads"
        Link.READY -> seen to if (writtenAt != null && isOld(writtenAt, now)) "waits" else "paired"
    }
}

private val CHOICES = listOf(
    Triple("away", "Away", "The runs may use the whole PC"),
    Triple("laptop", "Laptop", "The runs leave room for you"),
    Triple("auto", "Auto", "Away when you leave the PC"),
)

/** What Anis chose last: a tap on its way counts before what the laptop says. */
fun chosen(profile: Profile, taps: List<Tap>): String =
    taps.lastOrNull { it.action == "profile" && it.waiting }?.text ?: profile.choice

@Composable
private fun ProfileRows(profile: Profile) {
    val phone = LocalPhone.current
    val on = chosen(profile, phone.taps)
    val ready = phone.link == Link.READY
    val tap = phone.taps.lastOrNull { it.action == "profile" }
    Rows {
        for ((choice, name, says) in CHOICES) {
            // Which of the two Auto is, as far as the laptop said.
            val now = if (choice == "auto" && profile.choice == "auto") {
                ", now " + CHOICES.firstOrNull { it.first == profile.now }?.second.orEmpty()
            } else {
                ""
            }
            ItemRow(
                name,
                under = says + now,
                // Without a way to send there is no button, so the choice is said in words.
                end = "chosen".takeIf { !ready && choice == on },
                last = choice == CHOICES.last().first,
                on = (choice == on).takeIf { ready },
                role = Role.RadioButton,
                onClick = if (ready) ({ if (choice != on) phone.send("profile", mapOf("choice" to choice)) }) else null,
            )
        }
    }
    if (tap != null) {
        Words(tapText(tap)!!, color = if (tap.waiting) Ink.yellow else if (tap.result == "done") Ink.green else Ink.orange, size = 14.sp)
        if (tap.result == "refused") Button("OK") { phone.dismiss(tap.id) }
    }
}

@Composable
fun SettingsPage(
    seen: Seen,
    now: OffsetDateTime,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    follow: Boolean,
    onFollow: (Boolean) -> Unit,
    openUsage: () -> Unit,
) {
    val phone = LocalPhone.current
    val ring = LocalBells.current
    Screen(seen, folder) {
        heading("Laptop")
        item(key = "laptop") {
            val (title, end) = laptopRow(phone.link, seen.state?.writtenAt, now)
            val color = when (end) {
                "paired" -> Ink.green
                "waits" -> Ink.orange
                "only reads" -> Ink.red
                else -> Ink.yellow
            }
            Rows {
                ItemRow(title, end = end, endColor = color, last = phone.link != Link.READY)
                // Not paired yet: the card on top has the button.
                if (phone.link == Link.READY) ItemRow("Pair again", end = ">", last = true, onClick = phone.openPairing)
            }
        }
        item(key = "folder") { Folder(folder, pickProblem, onPick) }
        seen.state?.profile?.let { profile ->
            heading("Room for the runs")
            item(key = "profile") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { ProfileRows(profile) }
            }
        }
        val accounts = seen.state?.usage.orEmpty()
        if (accounts.isNotEmpty()) {
            heading("Claude accounts")
            item(key = "accounts") {
                Rows {
                    for (account in accounts) {
                        val works = worksText(account) == "works"
                        ItemRow(
                            account.name,
                            under = worksText(account).takeIf { !works },
                            underColor = Ink.orange,
                            end = if (works) "works >" else ">",
                            // Grey: that it worked can be long ago.
                            endColor = if (works && !accountOld(account.at, now)) Ink.green else Ink.soft,
                            last = account == accounts.last(),
                            onClick = openUsage,
                        )
                    }
                }
            }
        }
        heading("Notifications")
        item(key = "bells") { BellRows() }
        val muted = ring.bells.muted.sorted()
        if (ring.bells.on && muted.isNotEmpty()) {
            heading("Muted")
            item(key = "muted") {
                Rows {
                    for (id in muted) {
                        val name = seen.state?.projects?.find { it.id == id.substringBefore('/') }?.name
                        val title = (name ?: id.substringBefore('/')) + id.substringAfter('/', "").let { if (it.isEmpty()) it else " $it" }
                        ItemRow(title, end = "notify again", last = id == muted.last()) { ring.change(ring.bells.turned(id)) }
                    }
                }
            }
        }
        heading("Speak in")
        item(key = "speech") { LanguageRows() }
        heading("Look")
        item(key = "look") { Rows { ItemRow("Colours follow the PC", last = true, on = follow) { onFollow(!follow) } } }
    }
}

/** The language of the microphone, first the phone's. */
@Composable
private fun LanguageRows() = Rows {
    val context = LocalContext.current
    var chosen by remember { mutableStateOf(speechPrefs(context).getString("language", "").orEmpty()) }
    for ((tag, name) in SPEECH_LANGUAGES) {
        ItemRow(name, last = tag == SPEECH_LANGUAGES.last().first, on = tag == chosen, role = Role.RadioButton) {
            chosen = tag
            speechPrefs(context).edit { putString("language", tag) }
        }
    }
}

/** The switch, and one per kind when it is on. */
@Composable
private fun BellRows() = Rows {
    val ring = LocalBells.current
    val bells = ring.bells
    ItemRow(
        "Notify me",
        under = when {
            bells.on -> null
            ring.refused -> "Android does not allow it: tap for its setting"
            else -> "Android asks you first, else the app cannot tell you"
        },
        last = !bells.on,
        on = bells.on,
    ) { ring.change(bells.copy(on = !bells.on)) }
    if (bells.on) {
        for (kind in Kind.entries) {
            ItemRow(kind.words, last = kind == Kind.entries.last(), on = kind !in bells.off) { ring.change(bells.switched(kind)) }
        }
    }
}
