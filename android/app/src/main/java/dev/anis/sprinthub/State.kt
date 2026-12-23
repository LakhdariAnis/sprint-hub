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
    /** One per step that has a run now. */
    val running: List<Step>,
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
)

/** [options] are the answers the question names itself, [recommended] is one of them or null. */
class Question(val project: String, val step: String, val text: String, val options: List<String>, val recommended: String?)

/** [tick] false: it comes from a step's `due:` and cannot be ticked. */
class Deadline(val date: LocalDate, val text: String, val tick: Boolean)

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
    /** The report of its step, if it has one. */
    val report: Report?,
    /** Its step has a chat to open. */
    val chat: Boolean,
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
) {
    val key = "$project/$step"
}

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
    /** What needs Anis comes first: the sprints, and the steps in each. */
    val groups: List<Group>,
)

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
    val byKey = steps.associateBy { it.key }
    val questions = root.objects("questions").map {
        Question(
            it.getString("project"),
            it.getString("step"),
            it.getString("text"),
            it.strings("options"),
            it.orNull("recommended") { key -> getString(key) },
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
            report = step?.let { id -> byKey["$project/$id"]?.report },
            chat = step?.let { id -> byKey["$project/$id"]?.chat } != null,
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
        running = steps.filter { it.run != null },
        keyCheck = root.orNull("key_check") { key -> getString(key) },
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
            .map { Deadline(LocalDate.parse(it.getString("date")), it.getString("text"), it.getBoolean("tick")) }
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
                groups = groups(id, steps.filter { step -> step.project == id }, own, sprints),
            )
        }.distinctBy { it.id },
    )
} catch (e: JSONException) {
    throw TroubleException(Trouble.BROKEN)
} catch (e: java.time.format.DateTimeParseException) {
    throw TroubleException(Trouble.BROKEN)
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
    )
}

private fun groups(
    project: String,
    steps: List<Step>,
    needs: List<Need>,
    sprints: Map<Pair<String, Int>, JSONObject>,
): List<Group> {
    // The place of the oldest need that fits, so it sorts first; what nothing waits for keeps its order.
    fun rank(fits: (Need) -> Boolean) = needs.indexOfFirst(fits).let { if (it < 0) needs.size else it }
    val inOrder = steps.sortedBy { step -> rank { it.step == step.step } }
    return inOrder.groupBy { it.sprint }.entries
        .sortedWith(
            compareBy<Map.Entry<Int?, List<Step>>> { (sprint, of) ->
                rank { need -> need.sprint == sprint && sprint != null || of.any { it.step == need.step } }
            }.thenBy { it.key ?: Int.MAX_VALUE },
        )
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
            )
        }
}

internal fun JSONObject.objects(key: String): List<JSONObject> =
    getJSONArray(key).let { list -> List(list.length()) { list.getJSONObject(it) } }

private fun JSONObject.strings(key: String): List<String> =
    getJSONArray(key).let { list -> List(list.length()) { list.getString(it) } }

/** A field is always there, so a missing one is a broken file and not a null. */
internal fun <T> JSONObject.orNull(key: String, read: JSONObject.(String) -> T): T? {
    if (!has(key)) throw JSONException("no $key")
    return if (isNull(key)) null else read(key)
}
