package dev.anis.sprinthub

import java.time.LocalDate
import java.time.OffsetDateTime
import org.json.JSONException
import org.json.JSONObject

/** What the app shows of `phone/state.json`. The format is in docs/phone-format.md. */
class State(
    val writtenAt: OffsetDateTime,
    val projects: List<Project>,
    /** Oldest first. */
    val needs: List<Need>,
    /** Which key the laptop holds, null: it is not paired. */
    val keyCheck: String?,
    /** What happened to each tap, by its id. */
    val acks: Map<String, Ack>,
    /** Every open question. */
    val questions: List<Question>,
    /** By day: the late ones are first. */
    val deadlines: List<Deadline>,
    /** Today and tomorrow as the laptop saw them. */
    val plan: List<Day>,
    /** The colours of the PC as JSON for [Palette], null: none, or not a theme this app can use. */
    val theme: String?,
    /** Null: the laptop does not say. */
    val profile: Profile? = null,
    /** The general folders where a chat without a project can start. Empty before 0.10.0. */
    val places: List<String> = emptyList(),
    /** Where the last chats ran, `~/…`. Null: a laptop before 0.11.0, it takes no folder. */
    val folders: List<String>? = null,
    /** The chats without a step, the last used first. */
    val chats: List<Talk> = emptyList(),
    /** Per Claude account how much is used, `claude` first. Empty before 0.11.0. */
    val usage: List<Account> = emptyList(),
    /** What takes the PC. Null: the laptop did not say. */
    val resources: Resources? = null,
    /** The screen of the PC is shared. Null: it is off. */
    val screen: Shared? = null,
    /** The apps of the PC that the phone can open. Null: a laptop before 1.0.0, it opens none. */
    val apps: List<PcApp>? = null,
)

/** [secret] is where to connect and with which password, encrypted: see [vncLink]. No [project] and [step]: for no step. */
class Shared(val project: String?, val step: String?, val until: OffsetDateTime, val secret: String, val show: String = "apart")

class PcApp(val id: String, val name: String)

/** What a report says to try on the PC. [opens]: it is an address there and opens by itself. */
class ToTry(val text: String, val opens: Boolean)

/** [options] are the answers the question names itself, [recommended] is one of them or null. */
class Question(val project: String, val step: String, val text: String, val options: List<String>, val recommended: String?)

/** [tick] false: it comes from a step's `due:` and cannot be ticked. */
class Deadline(
    val date: LocalDate,
    val text: String,
    val tick: Boolean,
    /** The project it belongs to, null: none. */
    val project: String? = null,
)

/** [goals]: per project the steps that can be its goal, in order. */
class Day(val date: LocalDate, val lanes: List<Lane>, val goals: Map<String, List<String>>)

/** [mode] is `with-me` or `alone`. */
data class Lane(val project: String, val mode: String, val goal: String, val title: String?)

class Need(
    val kind: String,
    val project: String,
    val step: String?,
    val sprint: Int?,
    val text: String,
    val since: OffsetDateTime,
    /** What it asks, when it is a question. */
    val question: Question?,
) {
    /** Unique in [State.needs]: a list with two equal keys crashes. */
    val key = "$kind/$project/$step/$sprint/$since/$text"
}

class Step(
    val project: String,
    val step: String,
    val title: String,
    val sprint: Int?,
    val state: String,
    val run: String?,
    val startedAt: OffsetDateTime?,
    val checked: Boolean,
    val tasksDone: Int,
    val tasks: Int,
    val blocked: String?,
    val report: Report?,
    /** Sent back with a tap, so the laptop knows what Anis looked at. */
    val doneAt: String?,
    /** All its finished runs together. */
    val minutes: Int?,
    val checklist: List<Task>,
    /** The chat file from the vault's root, null: there is none. */
    val chat: String?,
    /** What it will do. Null: it started, or the laptop does not say. */
    val about: About? = null,
    /** `claude` or `me`. */
    val by: String = "claude",
    /** Null: the report names nothing to try. */
    val test: ToTry? = null,
    /** The Claude account its chat is in. Null: a laptop before 1.0.0, as [full] and [move] then. */
    val account: String? = null,
    val full: Full? = null,
    val move: Move? = null,
) {
    val key = "$project/$step"
}

class About(val goal: String?, val tasks: List<String>)

/** The last bulk run of a sprint. [step]: the one that runs now, or the one it stopped at. */
class Bulk(
    val sprint: Int,
    val state: String,
    val steps: List<String>,
    val step: String?,
    val why: String?,
    /** Its next step waits for room. */
    val wait: Wait? = null,
)

/** [reason] is in the laptop's words. */
class Wait(val step: String, val reason: String, val since: OffsetDateTime)

/** How much of the PC the runs may take: what Anis chose, and what holds now. */
class Profile(val choice: String, val now: String)

class Task(val text: String, val state: String)

class Report(val pictures: Int, val videos: Int)

/** A sprint of a project and its open steps. Without a row in `sprints` the counts are null. */
class Group(
    val sprint: Int?,
    val parallel: Boolean,
    val total: Int?,
    val done: Int,
    val checked: Int,
    val steps: List<Step>,
    /** `sprint`: approved as a whole. `step`: each step alone. Null: no row in `sprints`. */
    val review: String?,
    val base: String?,
    val whyNot: String?,
    /** The laptop says what can be started and stopped (0.10.0). False: no button for it. */
    val starts: Boolean = false,
    /** The step that has the folder of the sprint now, null: it is free. */
    val busy: String? = null,
    /** Why no bulk run of it can start now. */
    val bulkNo: String? = null,
    /** Per blocked step the steps it waits for, and per step why a bulk run cannot take it. */
    val needs: Map<String, List<String>> = emptyMap(),
    val withMe: Map<String, String> = emptyMap(),
    /** The model a start of each step would use. */
    val models: Map<String, String> = emptyMap(),
)

class Project(
    val id: String,
    val name: String,
    val short: String,
    val color: String,
    /** For [pixels]. Null: a laptop before 0.9.0. */
    val icon: String?,
    val state: String,
    val sprint: Int?,
    val hoursLeft: Double?,
    val mails: Mails?,
    /** How much of the current sprint is finished, 0 to 1. Null: it has no step left, or there is no sprint. */
    val done: Float?,
    val needs: List<Need>,
    /** The current sprint comes first, then the others by number. The steps are in the order of the laptop. */
    val groups: List<Group>,
    val bulk: List<Bulk> = emptyList(),
    /** The rows of its sprint table. Empty: it has none, or the laptop does not say (before 0.10.0). */
    val rows: List<SprintRow> = emptyList(),
    /** A chat can start in it. */
    val newChat: Boolean = false,
    /** The Claude account its runs use. Null: a laptop before 0.11.0. */
    val account: String? = null,
)

class SprintRow(val sprint: Int, val goal: String?, val closed: Boolean)

class Mails(val check: Int, val send: Int, val reply: Int)

enum class Trouble { NO_FOLDER, NO_FILE, BROKEN, NEWER }

class TroubleException(val trouble: Trouble) : Exception(trouble.name)

const val VERSION = 1

/** Throws [TroubleException] when the text is not a state this app can read. */
fun parseState(text: String): State = try {
    val root = JSONObject(text)
    // First, because in a newer version every other field can be different.
    if (root.getInt("version") > VERSION) throw TroubleException(Trouble.NEWER)
    val sprints = root.objects("sprints").associateBy { it.getString("project") to it.getInt("sprint") }
    val steps = root.objects("steps").map(::step).distinctBy { it.key }
    val questions = root.objects("questions").map {
        Question(
            it.getString("project"),
            it.getString("step"),
            it.getString("text"),
            it.strings("options"),
            it.orNull("recommended") { key -> getString(key) },
        )
    }
    // New in 0.9.0: an older laptop has none.
    val bulk = (if (root.has("bulk")) root.objects("bulk") else emptyList()).groupBy({ it.getString("project") }) {
        Bulk(
            it.getInt("sprint"),
            it.getString("state"),
            it.strings("steps"),
            it.orNull("step") { key -> getString(key) },
            it.orNull("why") { key -> getString(key) },
            // New in 0.9.1, as `profile`: an older laptop has neither.
            it.optJSONObject("waiting")?.let { w ->
                Wait(w.getString("step"), w.getString("reason"), OffsetDateTime.parse(w.getString("since")))
            },
        )
    }
    val needs = root.objects("needs").map {
        val project = it.getString("project")
        val step = it.orNull("step") { key -> getString(key) }
        Need(
            kind = it.getString("kind"),
            project = project,
            step = step,
            sprint = it.orNull("sprint") { key -> getInt(key) },
            text = it.getString("text"),
            since = OffsetDateTime.parse(it.getString("since")),
            question = if (it.getString("kind") != "question") {
                null
            } else {
                questions.find { q -> q.project == project && q.step == step && q.text == it.getString("text") }
            },
        )
    }.sortedBy { it.since.toInstant() }.distinctBy { it.key }
    State(
        writtenAt = OffsetDateTime.parse(root.getString("written_at")),
        needs = needs,
        places = if (root.has("places")) root.strings("places") else emptyList(),
        folders = if (root.has("folders")) root.strings("folders") else null,
        chats = (if (root.has("chats")) root.objects("chats") else emptyList()).map(::talk).distinctBy { it.chat },
        keyCheck = root.orNull("key_check") { key -> getString(key) },
        // New in 0.11.0, and only numbers: broken ones never hide the rest.
        usage = extra { root.objects("usage").map(::accountOf).distinctBy { it.name } }.orEmpty(),
        resources = extra { root.optJSONObject("resources")?.let(::resourcesOf) },
        profile = root.optJSONObject("profile")?.let { Profile(it.getString("choice"), it.getString("now")) },
        acks = root.getJSONObject("acks").let { all ->
            all.keys().asSequence().associateWith { id ->
                val ack = all.getJSONObject(id)
                Ack(
                    ack.getString("result"),
                    ack.orNull("reason") { key -> getString(key) },
                    OffsetDateTime.parse(ack.getString("at")),
                )
            }
        },
        questions = questions,
        // Only looks: a broken one, or none from an older laptop, never hides the rest.
        theme = root.optJSONObject("theme")?.toString()?.takeIf { Palette.of(it) != null },
        deadlines = root.objects("deadlines")
            .map {
                val link = it.orNull("link") { key -> getString(key) }
                Deadline(
                    LocalDate.parse(it.getString("date")),
                    it.getString("text"),
                    it.getBoolean("tick"),
                    link?.substringBefore('/'),
                )
            }
            .sortedBy { it.date }
            .distinctBy { it.date to it.text },
        plan = root.objects("plan").map {
            val goals = it.getJSONObject("goals")
            Day(
                date = LocalDate.parse(it.getString("date")),
                lanes = it.objects("lanes").map { lane ->
                    Lane(
                        lane.getString("project"),
                        lane.getString("mode"),
                        lane.getString("goal"),
                        lane.orNull("title") { key -> getString(key) },
                    )
                }.distinctBy { lane -> lane.project },
                goals = goals.keys().asSequence().associateWith { id -> goals.strings(id) },
            )
        },
        screen = root.optJSONObject("screen")?.let {
            Shared(
                it.orNull("project") { key -> getString(key) },
                it.orNull("step") { key -> getString(key) },
                OffsetDateTime.parse(it.getString("until")),
                it.getString("secret"),
                it.getString("show"),
            )
        },
        apps = if (root.has("apps")) extra { root.objects("apps").map { PcApp(it.getString("id"), it.getString("name")) }.distinctBy { it.id } } else null,
        projects = root.objects("projects").map {
            val id = it.getString("id")
            val sprint = it.orNull("sprint") { key -> getInt(key) }
            val own = needs.filter { need -> need.project == id }
            Project(
                id = id,
                name = it.getString("name"),
                short = it.getString("short"),
                color = it.getString("color"),
                icon = it.opt("icon") as? String,
                state = it.getString("state"),
                sprint = sprint,
                hoursLeft = it.orNull("hours_left") { key -> getDouble(key) },
                mails = it.orNull("mails") { key -> getJSONObject(key) }
                    ?.let { m -> Mails(m.getInt("check"), m.getInt("send"), m.getInt("reply")) },
                done = sprint?.let { number -> sprints[id to number] }?.let { row ->
                    val total = row.getInt("total")
                    if (total > 0) row.getInt("done").toFloat() / total else null
                },
                needs = own,
                groups = groups(id, steps.filter { step -> step.project == id }, sprint, sprints),
                bulk = bulk[id].orEmpty(),
                newChat = it.optBoolean("new_chat"),
                account = it.opt("account") as? String,
                rows = (if (it.has("all_sprints")) it.objects("all_sprints") else emptyList()).map { row ->
                    SprintRow(row.getInt("sprint"), row.orNull("goal") { key -> getString(key) }, row.getBoolean("closed"))
                },
            )
        }.distinctBy { it.id },
    )
} catch (e: JSONException) {
    throw TroubleException(Trouble.BROKEN)
} catch (e: java.time.format.DateTimeParseException) {
    throw TroubleException(Trouble.BROKEN)
}

private fun <T> extra(read: () -> T): T? = try {
    read()
} catch (_: JSONException) {
    null
} catch (_: java.time.format.DateTimeParseException) {
    null
}

private fun talk(it: JSONObject) = Talk(
    chat = it.getString("chat"),
    project = it.orNull("project") { key -> getString(key) },
    place = it.orNull("place") { key -> getString(key) },
    // Not in a file from before 0.11.0.
    folder = it.opt("folder") as? String,
    title = it.getString("title"),
    model = it.getString("model"),
    effort = it.getString("effort"),
    usedAt = it.orNull("used_at") { key -> OffsetDateTime.parse(getString(key)) },
    run = it.orNull("run") { key -> getString(key) },
    error = it.orNull("error") { key -> getString(key) },
    file = it.orNull("file") { key -> getString(key) },
    action = it.orNull("action") { key -> getString(key) },
    // Not in a file from before 1.0.0.
    reportAt = it.optJSONObject("report")?.let { report -> OffsetDateTime.parse(report.getString("at")) },
    account = it.opt("account") as? String,
    full = fullOf(it),
    move = moveOf(it),
    was = if (it.has("was")) it.strings("was") else emptyList(),
)

private fun fullOf(it: JSONObject): Full? = it.optJSONObject("full")?.let { f -> Full(f.getString("account"), f.strings("go_on")) }

private fun moveOf(it: JSONObject): Move? = it.optJSONObject("move")?.let { m ->
    Move(m.getString("to"), m.getString("state"), m.orNull("reason") { key -> getString(key) })
}

private fun step(it: JSONObject): Step {
    val tasks = it.objects("tasks")
    return Step(
        project = it.getString("project"),
        step = it.getString("step"),
        title = it.getString("title"),
        sprint = it.orNull("sprint") { key -> getInt(key) },
        state = it.getString("state"),
        run = it.orNull("run") { key -> getString(key) },
        startedAt = it.orNull("started_at") { key -> OffsetDateTime.parse(getString(key)) },
        checked = it.getBoolean("checked"),
        tasksDone = tasks.count { task -> task.getString("state") == "done" },
        tasks = tasks.size,
        blocked = it.orNull("blocked") { key -> getString(key) },
        report = it.orNull("report") { key -> getJSONObject(key) }
            ?.let { r -> Report(r.getInt("pictures"), r.getInt("videos")) },
        doneAt = it.orNull("done_at") { key -> getString(key) },
        minutes = it.orNull("minutes") { key -> getInt(key) },
        checklist = tasks.map { task -> Task(task.getString("text"), task.getString("state")) },
        chat = it.orNull("chat") { key -> getString(key) },
        about = it.optJSONObject("about")?.let { a -> About(a.orNull("goal") { key -> getString(key) }, a.strings("tasks")) },
        by = it.getString("by"),
        test = it.optJSONObject("test")?.let { t -> ToTry(t.getString("text"), t.getBoolean("opens")) },
        account = it.opt("account") as? String,
        full = fullOf(it),
        move = moveOf(it),
    )
}

private fun groups(
    project: String,
    steps: List<Step>,
    current: Int?,
    sprints: Map<Pair<String, Int>, JSONObject>,
): List<Group> {
    // An older laptop has none of these fields.
    val knows = sprints.values.any { it.has("busy") }
    return steps.groupBy { it.sprint }.entries
        .sortedWith(compareBy({ it.key == null || it.key != current }, { it.key ?: Int.MAX_VALUE }))
        .map { (sprint, of) ->
            val row = sprint?.let { sprints[project to it] }
            Group(
                sprint = sprint,
                parallel = row?.getBoolean("parallel") == true,
                total = row?.getInt("total"),
                done = row?.getInt("done") ?: 0,
                checked = row?.getInt("checked") ?: 0,
                steps = of,
                review = row?.getString("review"),
                base = row?.getString("base"),
                whyNot = row?.orNull("why_not") { key -> getString(key) },
                starts = knows,
                busy = row?.opt("busy") as? String,
                bulkNo = row?.opt("bulk_no") as? String,
                needs = row?.optJSONObject("needs")?.let { o -> o.keys().asSequence().associateWith { o.strings(it) } }.orEmpty(),
                withMe = row?.optJSONObject("with_me").texts(),
                models = row?.optJSONObject("models").texts(),
            )
        }
}

private fun JSONObject?.texts(): Map<String, String> =
    this?.let { o -> o.keys().asSequence().associateWith { o.getString(it) } }.orEmpty()

internal fun JSONObject.objects(key: String): List<JSONObject> =
    getJSONArray(key).let { list -> List(list.length()) { list.getJSONObject(it) } }

private fun JSONObject.strings(key: String): List<String> =
    getJSONArray(key).let { list -> List(list.length()) { list.getString(it) } }

/** A field is always there, so a missing one is a broken file and not a null. */
internal fun <T> JSONObject.orNull(key: String, read: JSONObject.(String) -> T): T? {
    if (!has(key)) throw JSONException("no $key")
    return if (isNull(key)) null else read(key)
}
