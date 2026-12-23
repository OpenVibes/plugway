package com.openvibes.plugway.logic

import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.data.Feed

/** Where the last read of `/feed` ended, and the events already dealt with. */
data class FeedMemory(val cursor: String? = null, val seen: List<Int> = emptyList())

sealed interface Notice {
    data class Ask(val approval: Approval, val title: String, val text: String) : Notice
    data class Answered(val approvalId: Int) : Notice
    data class Trouble(val app: String, val title: String, val text: String, val back: Boolean) : Notice

    /** Nothing is waiting any more, so no approval notification may stay. */
    data object NothingWaits : Notice
}

object FeedLogic {
    private const val REMEMBERED = 400

    /**
     * What one answer of `/feed` means for the notification shade. The first read is silent; an event
     * notifies once; a question that was answered before the phone heard of it never notifies.
     */
    fun step(memory: FeedMemory, feed: Feed): Pair<FeedMemory, List<Notice>> {
        val before = memory.cursor?.toLongOrNull()
        if (before == null) return FeedMemory(feed.cursor, feed.events.map { it.id }) to emptyList()

        // A cursor that went back means the server was restored: old event ids will be used again.
        val restored = (feed.cursor.toLongOrNull() ?: before) < before
        val seen = LinkedHashSet(if (restored) emptyList() else memory.seen)
        val notices = mutableListOf<Notice>()
        val answeredHere = feed.events.filter { it.kind == "answered" }.mapNotNull { it.approval?.id }.toSet()
        for (event in feed.events) {
            if (!seen.add(event.id)) continue
            when (event.kind) {
                "approval" -> event.approval
                    ?.takeIf { it.status == "pending" && it.id !in answeredHere }
                    ?.let { notices += Notice.Ask(it, event.title, event.text) }
                "answered" -> event.approval?.let { notices += Notice.Answered(it.id) }
                "down", "back" -> event.app?.let { notices += Notice.Trouble(it, event.title, event.text, event.kind == "back") }
            }
        }
        if (feed.pending == 0) notices += Notice.NothingWaits
        return FeedMemory(feed.cursor, seen.toList().takeLast(REMEMBERED)) to notices
    }
}
