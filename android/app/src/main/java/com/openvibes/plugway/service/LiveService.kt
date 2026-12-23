package com.openvibes.plugway.service

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.openvibes.plugway.PlugwayApp
import com.openvibes.plugway.R
import com.openvibes.plugway.data.ApiError
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.IOException

/** "Stay connected": reads the feed every 15 seconds, so a question arrives at once. */
class LiveService : Service() {
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val app = applicationContext as PlugwayApp
        val notification = NotificationCompat.Builder(this, Notifier.STAY)
            .setSmallIcon(R.drawable.ic_stat_sock)
            .setContentTitle("Stay connected")
            .setContentText("Watching for questions from your agents")
            .setContentIntent(app.notifier.open("approvals", 0))
            .setOngoing(true)
            .setSilent(true)
            .setShowWhen(false)
            .build()
        try {
            // Must be called even when about to stop: the system was promised a foreground service.
            startForeground(NOTIFICATION, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE.takeIf { android.os.Build.VERSION.SDK_INT >= 34 } ?: 0)
        } catch (_: Exception) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (app.store.api() == null || !app.store.stayConnected) {
            stopSelf()
            return START_NOT_STICKY
        }
        job?.cancel()
        job = app.appScope.launch {
            while (isActive && app.store.stayConnected && app.store.api() != null) {
                try {
                    app.feed.run()
                } catch (e: ApiError) {
                    if (e.signedOut) break // the key to the server is gone: the next open asks to sign in
                } catch (_: IOException) {
                    // Out of reach for now.
                }
                delay(EVERY_MS)
            }
            stopSelf()
        }
        return START_STICKY
    }

    override fun onDestroy() {
        job?.cancel()
        super.onDestroy()
    }

    companion object {
        private const val EVERY_MS = 15_000L
        private const val NOTIFICATION = 1

        fun sync(context: Context, on: Boolean) {
            val intent = Intent(context, LiveService::class.java)
            if (!on) {
                context.stopService(intent)
                return
            }
            try {
                ContextCompat.startForegroundService(context, intent)
            } catch (_: Exception) {
                // Not allowed from the background; the next open of the app starts it.
            }
        }
    }
}
