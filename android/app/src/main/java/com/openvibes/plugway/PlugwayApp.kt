package com.openvibes.plugway

import android.app.Application
import com.openvibes.plugway.data.Store
import com.openvibes.plugway.service.FeedSync
import com.openvibes.plugway.service.FeedWorker
import com.openvibes.plugway.service.LiveService
import com.openvibes.plugway.service.Notifier
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

class PlugwayApp : Application() {
    /** Work that must finish even when the screen that asked for it is gone: answers, switches, saves. */
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    lateinit var store: Store
        private set
    lateinit var notifier: Notifier
        private set
    lateinit var feed: FeedSync
        private set

    override fun onCreate() {
        super.onCreate()
        store = Store(this)
        notifier = Notifier(this).apply { createChannels() }
        feed = FeedSync(this, store, notifier)
        if (store.api() != null) startWatching()
    }

    fun startWatching() {
        FeedWorker.schedule(this)
        LiveService.sync(this, store.stayConnected)
    }

    /** Signing out: nothing keeps watching and nothing stays in the shade. */
    suspend fun forget() {
        store.clearSession()
        FeedWorker.cancel(this)
        LiveService.sync(this, false)
        feed.reset()
        notifier.cancelAll()
    }
}
