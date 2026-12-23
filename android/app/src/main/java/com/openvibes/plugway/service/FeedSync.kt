package com.openvibes.plugway.service

import android.content.Context
import androidx.core.content.edit
import com.openvibes.plugway.data.Store
import com.openvibes.plugway.logic.FeedLogic
import com.openvibes.plugway.logic.FeedMemory
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Reads `/feed` for the worker and for Stay connected. One memory and one lock, so nothing notifies twice. */
class FeedSync(context: Context, private val store: Store, private val notifier: Notifier) {
    private val prefs = context.getSharedPreferences("plugway_feed", Context.MODE_PRIVATE)
    private val lock = Mutex()

    /** Throws ApiError when the server can't be read. */
    suspend fun run() = lock.withLock {
        withContext(Dispatchers.IO) {
            val api = store.api() ?: return@withContext
            // A long absence can leave more than one page of 200 events.
            repeat(5) {
                val memory = load()
                val feed = api.feed(memory.cursor)
                if (store.api() == null) return@withContext
                val (next, notices) = FeedLogic.step(memory, feed)
                save(next)
                notices.forEach(notifier::show)
                if (feed.events.size < 200) return@withContext
            }
        }
    }

    suspend fun reset() = lock.withLock { prefs.edit(commit = true) { clear() } }

    private fun load() = FeedMemory(
        prefs.getString("cursor", null),
        prefs.getString("seen", "").orEmpty().split(',').mapNotNull { it.toIntOrNull() },
    )

    private fun save(memory: FeedMemory) = prefs.edit(commit = true) {
        putString("cursor", memory.cursor)
        putString("seen", memory.seen.joinToString(","))
    }
}
