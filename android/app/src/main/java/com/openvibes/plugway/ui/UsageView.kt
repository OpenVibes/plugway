package com.openvibes.plugway.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Usage
import com.openvibes.plugway.logic.Words
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable
fun UsageView(model: Model) {
    var days by rememberSaveable { mutableStateOf(7) }
    val usage = load(model, days) { it.usage(days) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(start = 16.dp, end = 16.dp, bottom = 28.dp)) {
        Segmented(listOf("7" to "7 days", "30" to "30 days"), "$days", { days = it.toInt() }, Modifier.fillMaxWidth())
        usage.error?.let { Trouble(it, usage.reload, Modifier.padding(top = 10.dp)) }
        val u = usage.value
        if (u == null) {
            if (usage.error == null) Loading()
        } else {
            UsageBody(u, days)
        }
    }
}

@Composable
private fun UsageBody(u: Usage, days: Int) {
    val calls = u.days.sumOf { it.calls }
    val failed = u.days.sumOf { it.errors }
    Text(
        "${Words.plural(calls, "call")} in $days days, ${if (failed == 0) "none" else Words.num(failed)} failed.",
        style = Type.heading, modifier = Modifier.padding(top = 16.dp),
    )
    Chart(u)

    SectionTitle("About ${Words.num(u.savedTokens)} tokens saved")
    Hint(
        "An estimate: in each of the ${Words.plural(u.sessions, "session")} your agents started with Plugway's short list " +
            "instead of every app's own tools. A token is counted as four characters.",
    )

    SectionTitle("Most used")
    if (u.tools.isEmpty()) Hint("No calls in this time.")
    val most = u.tools.firstOrNull()?.calls ?: 1
    u.tools.take(8).forEach { Ranked(it.ref, Words.num(it.calls), it.calls.toFloat() / most) }

    if (u.failing.isNotEmpty()) {
        SectionTitle("Failing")
        u.failing.take(8).forEach {
            Column(Modifier.padding(vertical = 6.dp)) {
                Row {
                    Text(it.ref, style = Type.code, modifier = Modifier.weight(1f))
                    Text(Words.num(it.errors), style = Type.label, color = skin.trouble)
                }
                Hint(it.lastError)
            }
        }
    }

    SectionTitle("Never used")
    if (u.never.isEmpty()) {
        Hint("Every tool was called.")
    } else {
        Hint("${Words.plural(u.never.size, "tool")}, ${Words.num(u.never.sumOf { it.tokens })} tokens if loaded directly. An app whose tools are all here can probably be unplugged.")
        u.never.take(12).forEach { Text(it.ref, style = Type.code, modifier = Modifier.padding(top = 6.dp)) }
        if (u.never.size > 12) Hint("and ${u.never.size - 12} more", Modifier.padding(top = 6.dp))
    }

    if (u.agents.isNotEmpty()) {
        SectionTitle("Agents")
        val top = u.agents.first().calls
        u.agents.forEach { Ranked(it.name, Words.num(it.calls), it.calls.toFloat() / top) }
    }
}

@Composable
private fun Chart(u: Usage) {
    val top = (u.days.maxOfOrNull { it.calls } ?: 0).coerceAtLeast(1)
    val bar = skin.bar
    val bad = skin.trouble
    val words = u.days.joinToString { "${it.date}: ${it.calls} calls, ${it.errors} failed" }
    Canvas(Modifier.fillMaxWidth().height(120.dp).padding(top = 14.dp).semantics { contentDescription = words }) {
        val slot = size.width / u.days.size.coerceAtLeast(1)
        val width = slot * 0.66f
        u.days.forEachIndexed { i, day ->
            val x = i * slot + (slot - width) / 2
            val h = size.height * day.calls / top
            drawRoundRect(bar, Offset(x, size.height - h), Size(width, h), CornerRadius(3.dp.toPx()))
            val e = size.height * day.errors / top
            drawRoundRect(bad, Offset(x, size.height - e), Size(width, e), CornerRadius(2.dp.toPx()))
        }
    }
    val format = DateTimeFormatter.ofPattern("d MMM", Locale.US)
    Row(Modifier.fillMaxWidth().padding(top = 4.dp)) {
        Hint(u.days.firstOrNull()?.let { LocalDate.parse(it.date).format(format) }.orEmpty(), Modifier.weight(1f))
        Text("Today, up to ${Words.num(top)} a day", style = Type.small, color = skin.dim, textAlign = TextAlign.End)
    }
}

@Composable
private fun Ranked(name: String, value: String, share: Float) {
    Column(Modifier.padding(vertical = 5.dp)) {
        Row {
            Text(name, style = Type.code, modifier = Modifier.weight(1f))
            Text(value, style = Type.label)
        }
        Box(Modifier.fillMaxWidth(share.coerceIn(0.02f, 1f)).height(6.dp).background(skin.bar, androidx.compose.foundation.shape.RoundedCornerShape(3.dp)))
    }
}
