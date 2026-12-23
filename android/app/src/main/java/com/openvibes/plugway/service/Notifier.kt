package com.openvibes.plugway.service

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.openvibes.plugway.MainActivity
import com.openvibes.plugway.R
import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.data.PlugJson
import com.openvibes.plugway.logic.Notice
import com.openvibes.plugway.logic.Words
import java.time.Instant

class Notifier(private val context: Context) {
    private val manager = NotificationManagerCompat.from(context)
    private val system = context.getSystemService(NotificationManager::class.java)

    fun createChannels() {
        system.createNotificationChannel(
            NotificationChannel(APPROVALS, "Approvals", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "An agent asks before it does something"
                enableVibration(true)
            },
        )
        system.createNotificationChannel(
            NotificationChannel(TROUBLE, "App trouble", NotificationManager.IMPORTANCE_LOW).apply {
                description = "An app stopped answering, or answers again"
            },
        )
        system.createNotificationChannel(
            NotificationChannel(STAY, "Stay connected", NotificationManager.IMPORTANCE_MIN).apply {
                description = "Shown while the phone keeps watching for questions"
                setShowBadge(false)
            },
        )
    }

    fun allowed(): Boolean =
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED ||
            android.os.Build.VERSION.SDK_INT < 33

    fun show(notice: Notice) {
        when (notice) {
            is Notice.Ask -> ask(notice.approval, notice.title, notice.text)
            is Notice.Answered -> cancelApproval(notice.approvalId)
            is Notice.Trouble -> trouble(notice)
            Notice.NothingWaits -> keepOnly(emptySet())
        }
    }

    /** [failed] is why the last answer from the shade didn't arrive; the buttons stay. */
    fun ask(approval: Approval, title: String, text: String, failed: String? = null) {
        val body = listOfNotNull(failed, approval.reason.ifBlank { null }, approval.args.takeIf { it.isNotBlank() && it != "{}" })
            .joinToString("\n").ifBlank { text }
        val builder = NotificationCompat.Builder(context, APPROVALS)
            .setSmallIcon(R.drawable.ic_stat_sock)
            .setColor(ACCENT)
            .setContentTitle(title)
            .setContentText(failed ?: approval.reason.ifBlank { text })
            .setStyle(NotificationCompat.BigTextStyle().bigText(body.take(600)))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(open("approvals", approval.id))
            .setAutoCancel(false)
            .setOnlyAlertOnce(failed == null)
            // Allow needs the phone unlocked: only a person may say yes.
            .addAction(answerAction(approval, title, "once", "Allow", unlock = true))
            .addAction(answerAction(approval, title, "deny", "Deny", unlock = false))
        Words.instant(approval.expiresAt)?.let { end ->
            val left = end.toEpochMilli() - Instant.now().toEpochMilli()
            if (left <= 0) return
            builder.setTimeoutAfter(left)
        }
        post(APPROVAL_TAG, approval.id, builder.build())
    }

    private fun answerAction(approval: Approval, title: String, decision: String, label: String, unlock: Boolean): NotificationCompat.Action {
        val intent = Intent(context, AnswerReceiver::class.java)
            .setAction("com.openvibes.plugway.$decision.${approval.id}")
            .putExtra(AnswerReceiver.APPROVAL, PlugJson.encodeToString(Approval.serializer(), approval))
            .putExtra(AnswerReceiver.TITLE, title)
            .putExtra(AnswerReceiver.DECISION, decision)
        val pending = PendingIntent.getBroadcast(context, approval.id, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Action.Builder(0, label, pending).setAuthenticationRequired(unlock).build()
    }

    private fun trouble(notice: Notice.Trouble) {
        val notification = NotificationCompat.Builder(context, TROUBLE)
            .setSmallIcon(R.drawable.ic_stat_sock)
            .setColor(ACCENT)
            .setContentTitle(notice.title)
            .setContentText(notice.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(notice.text))
            .setAutoCancel(true)
            .setContentIntent(open("app:${notice.app}", notice.app.hashCode()))
            .build()
        post("app:${notice.app}", 1, notification)
    }

    fun cancelApproval(id: Int) = manager.cancel(APPROVAL_TAG, id)

    /** Takes away the questions that are no longer open. */
    fun keepOnly(waiting: Set<Int>) {
        system.activeNotifications.filter { it.tag == APPROVAL_TAG && it.id !in waiting }.forEach { manager.cancel(APPROVAL_TAG, it.id) }
    }

    fun cancelAll() = manager.cancelAll()

    fun open(where: String, request: Int): PendingIntent = PendingIntent.getActivity(
        context, request,
        Intent(context, MainActivity::class.java)
            .setAction("com.openvibes.plugway.open.$where")
            .putExtra(MainActivity.EXTRA_OPEN, where)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun post(tag: String, id: Int, notification: Notification) {
        if (!allowed()) return
        try {
            manager.notify(tag, id, notification)
        } catch (_: SecurityException) {
            // The permission was taken back between the check and now.
        }
    }

    companion object {
        const val APPROVALS = "approvals"
        const val TROUBLE = "trouble"
        const val STAY = "stay_connected"
        private const val APPROVAL_TAG = "approval"
        private const val ACCENT = 0xFF4A0D18.toInt()
    }
}
