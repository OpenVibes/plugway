package com.openvibes.plugway.service

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.openvibes.plugway.PlugwayApp
import java.io.IOException
import java.util.concurrent.TimeUnit

/** The check every 15 minutes. */
class FeedWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = try {
        (applicationContext as PlugwayApp).feed.run()
        Result.success()
    } catch (_: IOException) {
        Result.success() // The next round is soon enough.
    }

    companion object {
        private const val NAME = "plugway-feed"
        private val network = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<FeedWorker>(15, TimeUnit.MINUTES).setConstraints(network).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }

        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(NAME)
        }

        /** Debug hook `--es test_feed 1`: one check now, through the same worker. */
        fun once(context: Context) {
            WorkManager.getInstance(context).enqueue(OneTimeWorkRequestBuilder<FeedWorker>().setConstraints(network).build())
        }
    }
}
