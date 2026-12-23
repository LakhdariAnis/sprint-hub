package dev.anis.sprinthub

/** The projects on the tabs in the order they were opened, and the one used last. Kept on the phone as [text]. */
data class Tabs(val open: List<String>, val current: String?) {
    // An id is a folder name, so it never has a slash.
    val text get() = (listOf(current.orEmpty()) + open).joinToString("/")

    fun opened(id: String) = Tabs(if (id in open) open else open + id, id)

    /** The next tab takes the place of the one on screen. */
    fun closed(id: String): Tabs {
        val left = open - id
        return Tabs(left, if (id == current) left.getOrNull(open.indexOf(id).coerceAtMost(left.lastIndex)) else current)
    }

    /** Without the projects the laptop does not have now. They stay kept: one can come back. */
    fun shown(projects: List<Project>): Tabs {
        val there = open.filter { id -> projects.any { it.id == id } }
        return Tabs(there, current?.takeIf { it in there } ?: there.firstOrNull())
    }

    companion object {
        fun of(text: String): Tabs = text.split('/').let { Tabs(it.drop(1), it[0].ifEmpty { null }) }

        /** Before Anis opened any: what needs him or runs, else the first project. Null: there is no project yet. */
        fun first(projects: List<Project>): Tabs? {
            val busy = projects.filter { it.state != "quiet" }.ifEmpty { projects.take(1) }
            val on = busy.find { it.state == "needs you" } ?: busy.firstOrNull() ?: return null
            return Tabs(busy.map { it.id }, on.id)
        }
    }
}

// A place is "<page>" or "<page>:<project>" or "<page>:<project>/<step>".
const val PROJECT = "project"
const val PLAN_OF_STEP = "step"
const val CHAT = "chat"
const val REPORT = "report"
const val OLD_REPORTS = "old"
const val LIST = "list"
const val DAY = "day"
const val PAIR = "pair"

/** Where Anis has been and still can be: the place he is on last, a project always first. [tabs] are the shown ones. */
fun places(been: List<String>, tabs: Tabs): List<String> {
    val there = been.filter { ':' !in it || it.substringAfter(':').substringBefore('/') in tabs.open }
    return if (there.firstOrNull()?.startsWith("$PROJECT:") == true) there else listOf("$PROJECT:${tabs.current.orEmpty()}") + there
}

/** Each place once, so back never goes round. The list closes when a project was picked in it. */
fun List<String>.goTo(place: String): List<String> =
    filter { it != place && !(it == LIST && place.startsWith("$PROJECT:")) } + place

/** The project that is on screen, or under what is. */
fun projectOf(places: List<String>): String? =
    places.last { it.startsWith("$PROJECT:") }.substringAfter(':').ifEmpty { null }

/** What a tap on a step opens: its plan, its chat while Claude works on it, its report after. */
fun placeOf(step: Step): String = when {
    step.run != null -> CHAT
    step.state == "done" -> REPORT
    step.state != "todo" && step.chat != null -> CHAT
    else -> PLAN_OF_STEP
} + ":${step.key}"

/** A finished step Anis has not looked at, with nothing on its way. */
fun toRead(step: Step, taps: List<Tap>) =
    markOf(step) == Mark.READ && taps.waitingFor(step.project, step.step, step.sprint) == null

/** The yellow dot: something here waits for Anis that he has not answered on this phone. */
fun needsHim(project: Project, taps: List<Tap>, link: Link): Boolean =
    project.needs.any {
        when {
            it.kind == "check" -> taps.waitingFor(it.project, it.step, it.sprint) == null
            it.question != null -> taps.answerTo(it.question)?.waiting != true
            else -> true
        }
    } ||
        project.groups.any { group ->
            group.steps.any { toRead(it, taps) } || approval(project.id, group, taps, link) is Approval.Offer
        } ||
        taps.any { it.project == project.id && it.result == "refused" && !it.isMessage && it.action != "plan" }
