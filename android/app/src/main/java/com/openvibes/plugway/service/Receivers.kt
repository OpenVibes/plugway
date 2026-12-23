package com.openvibes.plugway.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.openvibes.plugway.PlugwayApp
import com.openvibes.plugway.data.ApiError
import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.data.PlugJson
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/** Allow and Deny on an approval's notification. */
class AnswerReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as PlugwayApp
        // The question travels with the button, so it can be put back when the answer doesn't arrive.
        val approval = intent.getStringExtra(APPROVAL)?.let { PlugJson.decodeFromString(Approval.serializer(), it) } ?: return
        val title = intent.getStringExtra(TITLE).orEmpty()
        val decision = intent.getStringExtra(DECISION) ?: return
        val api = app.store.api() ?: return app.notifier.cancelApproval(approval.id)
        val pending = goAsync()
        app.appScope.launch {
            val failed = try {
                if (withTimeoutOrNull(8_000) { api.answer(approval.id, decision) } == null) "The server didn't answer in time." else null
            } catch (e: ApiError) {
                // 409: already answered or expired, so there is nothing left to ask.
                e.message.takeUnless { e.status == 409 || e.status == 404 }
            }
            if (failed == null) app.notifier.cancelApproval(approval.id)
            else app.notifier.ask(approval, title, approval.reason, failed = "Not sent. $failed")
            pending.finish()
        }
    }

    companion object {
        const val APPROVAL = "approval"
        const val TITLE = "title"
        const val DECISION = "decision"
    }
}

/** After a restart or an update the checks start again. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as PlugwayApp
        if (app.store.api() != null) app.startWatching()
    }
}
