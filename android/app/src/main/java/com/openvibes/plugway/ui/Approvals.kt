package com.openvibes.plugway.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.time.Instant

@Composable
fun Approvals(model: Model) {
    val all = model.approvals
    val scope = rememberCoroutineScope()
    val (waiting, before) = all.orEmpty().partition { it.status == "pending" }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Text("Approvals", style = Type.title, modifier = Modifier.padding(top = 12.dp, bottom = 2.dp)) }
        model.approvalsError?.let { error -> item { Trouble(error, { scope.launch { model.refreshApprovals() } }) } }
        when {
            all == null -> if (model.approvalsError == null) item { Loading() }
            waiting.isEmpty() -> item { Empty("Nothing needs you.", face = "asleep") }
            // Oldest first: a new question never takes the place of the one being read.
            else -> items(waiting.reversed(), key = { it.id }) { Waiting(model, it) }
        }
        if (before.isNotEmpty()) {
            item { SectionTitle("Answered before") }
            items(before, key = { it.id }) { Past(it) }
        }
    }
}

private fun asks(a: Approval) = if (a.kind == "wake") "Wake ${a.app.name}" else "${a.app.name} · ${a.tool}"

@Composable
private fun Waiting(model: Model, approval: Approval) {
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Sock(if (approval.kind == "wake") "asleep" else "on", 48.dp, collar = appColor(approval.app.color), blinks = false)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(asks(approval), style = Type.heading)
                Hint(listOfNotNull(approval.agent.ifBlank { approval.key?.name }, approval.profile?.name).joinToString(" · "))
            }
        }
        if (approval.reason.isNotBlank()) Text("“${approval.reason}”", style = Type.body, modifier = Modifier.padding(top = 10.dp))
        if (approval.args.isNotBlank() && approval.args != "{}") Code(approval.args, Modifier.padding(top = 10.dp))
        Hint("Runs out in ${Words.until(approval.expiresAt, Instant.now())}", Modifier.padding(top = 8.dp, bottom = 6.dp))
        Btn("Allow once", { model.answer(approval, "once") }, Modifier.fillMaxWidth(), Look.Primary)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Btn("For an hour", { model.answer(approval, "hour") }, Modifier.weight(1f))
            Btn("Always", { model.answer(approval, "always") }, Modifier.weight(1f))
        }
        Btn("Deny", { model.answer(approval, "deny") }, Modifier.fillMaxWidth(), Look.Danger)
    }
}

/** Monospace text in its own box; long ones scroll inside it. */
@Composable
fun Code(text: String, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(8.dp)
    Box(
        modifier.fillMaxWidth().clip(shape).background(skin.ground).border(1.dp, skin.line, shape).heightIn(max = 220.dp)
            .verticalScroll(rememberScrollState()).padding(10.dp),
    ) { Text(text, style = Type.code) }
}

@Composable
private fun Past(approval: Approval) {
    val (word, colour) = when (approval.status) {
        "allowed" -> when (approval.decision) {
            "hour" -> "Allowed for an hour" to skin.okay
            "always" -> "Always allowed" to skin.okay
            else -> "Allowed once" to skin.okay
        }
        "denied" -> "Denied" to skin.trouble
        else -> "Ran out" to skin.dim
    }
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(asks(approval), style = Type.strong, modifier = Modifier.weight(1f))
            Text(word, style = Type.label, color = colour)
        }
        val by = approval.decidedBy?.let { " · on the ${if (it == "mail") "mail" else it}" } ?: ""
        Hint("${approval.agent} · ${Words.clock(approval.decidedAt ?: approval.createdAt, Instant.now())}$by", Modifier.padding(bottom = 8.dp))
        Line()
    }
}
