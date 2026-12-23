package com.openvibes.plugway.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Call
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.io.IOException
import java.time.Instant

@Composable
fun Log(model: Model) {
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 8.dp)) {
            Text("Log", style = Type.title, modifier = Modifier.padding(bottom = 10.dp))
            Segmented(listOf("calls" to "Calls", "usage" to "Usage"), if (model.usageShown) "usage" else "calls", { model.usageShown = it == "usage" }, Modifier.fillMaxWidth())
        }
        if (model.usageShown) UsageView(model) else CallsView(model)
    }
}

@Composable
private fun CallsView(model: Model) {
    var status by rememberSaveable { mutableStateOf("") }
    val first = load(model, status) { it.calls(status = status) }
    // Pages read further back stay while new calls arrive at the top.
    val older = remember(status) { mutableStateListOf<Call>() }
    var next by remember(status) { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()
    val top = first.value?.calls.orEmpty()
    val rows = (top + older).distinctBy { it.id }
    val more = if (older.isEmpty()) first.value?.nextBefore else next

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp)) {
        item {
            Segmented(
                listOf("" to "All", "error" to "Failed", "refused" to "Refused", "waiting" to "Waiting"), status, { status = it },
                Modifier.fillMaxWidth().padding(bottom = 6.dp),
            )
        }
        first.error?.let { error -> item { Trouble(error, first.reload) } }
        if (first.value == null && first.error == null) item { Loading() }
        if (first.value != null && rows.isEmpty()) item { Empty(if (status.isEmpty()) "No calls yet. They appear here as agents work." else "None.") }
        items(rows, key = { it.id }) {
            CallRow(model, it)
            Line()
        }
        if (more != null) {
            item {
                Btn("Show older", {
                    scope.launch {
                        try {
                            val page = model.api.calls(status = status, before = more)
                            older.addAll(page.calls)
                            next = page.nextBefore
                        } catch (e: IOException) {
                            if (!model.ended(e)) model.say(e.message)
                        }
                    }
                }, Modifier.fillMaxWidth().padding(top = 10.dp))
            }
        }
    }
}

@Composable
fun statusWord(status: String) = when (status) {
    "ok" -> "Ok" to skin.dim
    "error" -> "Failed" to skin.trouble
    "refused" -> "Refused" to skin.trouble
    else -> "Waiting" to skin.text
}

/** One call; a tap opens its details. */
@Composable
fun CallRow(model: Model, call: Call) {
    var open by remember { mutableStateOf(false) }
    val (word, colour) = statusWord(call.status)
    Column(Modifier.fillMaxWidth().clickable(onClickLabel = "Details") { open = true }.padding(vertical = 9.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(call.ref, style = Type.code, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(word, style = Type.label, color = colour)
        }
        if (call.argsLine.isNotBlank()) Text(call.argsLine, style = Type.small, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Hint(listOf(Words.clock(call.at, Instant.now()), call.agent, Words.ms(call.ms), "${Words.size(call.chars)} characters").filter { it.isNotBlank() }.joinToString(" · "))
        call.note?.let { Hint(it) }
        if (call.status != "ok") call.message?.let { Text(it, style = Type.small, color = colour, maxLines = 2, overflow = TextOverflow.Ellipsis) }
    }
    if (open) CallSheet(model, call) { open = false }
}

@Composable
private fun CallSheet(model: Model, call: Call, close: () -> Unit) {
    val full = load(model, call.id) { it.call(call.id).call }
    val shown = full.value ?: call
    val (word, colour) = statusWord(shown.status)
    Sheet(close, shown.ref) {
        Text(word, style = Type.strong, color = colour)
        shown.message?.let { Text(it, style = Type.body) }
        shown.note?.let { Text(it, style = Type.body) }
        Hint("${Words.clock(shown.at, Instant.now())} · ${shown.agent}${shown.key?.let { " · key ${it.name}" } ?: ""}")
        Hint("Took ${Words.ms(shown.ms)} · answered with ${Words.num(shown.chars)} characters")
        Text("Arguments", style = Type.label)
        Code(shown.argsLine.ifBlank { "none" })
        full.error?.let { Trouble(it, full.reload) }
    }
}
