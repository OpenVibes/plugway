package com.openvibes.plugway.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.App
import com.openvibes.plugway.data.AppDetail
import com.openvibes.plugway.logic.Words
import kotlinx.serialization.json.put
import java.time.Instant

private val modeSentences = mapOf(
    "always" to "Runs all the time and answers at once.",
    "on_demand" to "Off until an agent needs it, off again when it's quiet.",
    "off" to "Stays off. Agents are told so.",
    "disconnected" to "Agents don't see it. The app is left as it is.",
)

@Composable
fun AppPage(model: Model, slug: String) {
    val detail = load(model, slug) { it.app(slug) }
    // The list knows the newest state; the detail is read once per change.
    val app = model.apps?.apps?.firstOrNull { it.slug == slug } ?: detail.value?.app
    Column(Modifier.opens("app:$slug").fillMaxSize().background(skin.ground)) {
        Header(app?.name ?: slug, model::back)
        if (app == null) {
            if (detail.error != null) Trouble(detail.error, detail.reload, Modifier.padding(16.dp)) else Loading()
            return@Column
        }
        val tools = toolsSection(model, app)
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            item { Head(model, app) }
            item { Modes(model, app) }
            item { Note(model, app) }
            tools()
            item { LastCalls(model, app) }
            item { Connection(model, app, detail.value) }
        }
    }
}

@Composable
private fun Head(model: Model, app: App) {
    val rocker = model.rockers["app:${app.slug}"]
    val on = rocker?.shown ?: Words.isOn(app)
    val waiting = rocker?.waiting == true || app.state == "waking"
    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Sock(if (waiting && on) "waking" else app.state, 100.dp, Modifier.travels("face:${app.slug}"), appColor(app.color))
            Spacer(Modifier.weight(1f))
            RockerSwitch(
                on, "${app.name}, power", { model.switchApp(app, on) },
                waiting = waiting, dead = app.state == "down", enabled = app.state != "disconnected", big = true,
            )
            Spacer(Modifier.width(8.dp))
        }
        if (app.about.isNotBlank()) Text(app.about, style = Type.body, color = skin.dim, modifier = Modifier.padding(top = 12.dp))
        Text(Words.sentence(app, Instant.now()), style = Type.strong, modifier = Modifier.padding(top = 10.dp))
    }
}

@Composable
private fun Modes(model: Model, app: App) {
    Column {
        SectionTitle("When it runs")
        Segmented(
            listOf("always" to "Always", "on_demand" to "On demand", "off" to "Off", "disconnected" to "Disconnected"),
            app.mode, { model.setMode(app, it) }, wrap = true,
        )
        Hint(modeSentences[app.mode].orEmpty(), Modifier.padding(top = 8.dp))
        if (app.mode == "on_demand") {
            Text("When an agent needs it", style = Type.label, modifier = Modifier.padding(top = 16.dp, bottom = 6.dp))
            Segmented(listOf("auto" to "It wakes by itself", "ask" to "Ask me first"), app.wakeRule, { rule ->
                model.act { model.put(it.changeApp(app.slug) { put("wake_rule", rule) }.app) }
            }, Modifier.fillMaxWidth())
            Text("Quiet minutes before it sleeps", style = Type.label, modifier = Modifier.padding(top = 16.dp, bottom = 6.dp))
            val choices = (listOf(5, 15, 30, 60, 120) + app.idleMinutes).distinct().sorted()
            Segmented(choices.map { "$it" to "$it" }, "${app.idleMinutes}", { n ->
                model.act { model.put(it.changeApp(app.slug) { put("idle_minutes", n.toInt()) }.app) }
            }, Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun Note(model: Model, app: App) {
    var text by rememberSaveable(app.slug, app.note) { mutableStateOf(app.note) }
    Column {
        SectionTitle("Your note for agents")
        Field(text, { text = it }, "Agents read this beside the app's name", hint = "For example: only read here unless I ask.", lines = 2, keyboard = KeyboardType.Text)
        if (text != app.note) {
            Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Btn("Save note", { model.act("Saved.") { model.put(it.changeApp(app.slug) { put("note", text.trim()) }.app) } }, look = Look.Primary)
                Btn("Undo typing", { text = app.note })
            }
        }
    }
}

@Composable
private fun LastCalls(model: Model, app: App) {
    val calls = load(model, app.slug) { it.calls(app = app.slug, limit = 5) }
    Column {
        SectionTitle("Last calls")
        val list = calls.value?.calls
        when {
            list == null && calls.error != null -> Trouble(calls.error, calls.reload)
            list == null -> Loading()
            list.isEmpty() -> Hint("No agent has called it yet.")
            else -> list.forEach {
                CallRow(model, it)
                Line()
            }
        }
    }
}

@Composable
private fun Connection(model: Model, app: App, detail: AppDetail?) {
    Column(Modifier.padding(bottom = 28.dp)) {
        SectionTitle("Connection")
        Panel {
            if (app.transport == "stdio") {
                Hint("Command")
                Text((listOf(app.command.substringAfterLast('/')) + app.args).joinToString(" "), style = Type.code)
            } else {
                Hint("Address")
                Text(app.url, style = Type.code)
                Hint(if (app.hasKey) "Key ${if (app.keyTail.isBlank()) "saved" else "ends in ${app.keyTail}"}" else "No key", Modifier.padding(top = 10.dp))
            }
            Hint(
                if (app.power.can) "Plugway can start and stop it." else "Plugway can't start or stop it.",
                Modifier.padding(top = 10.dp),
            )
            if (app.outsideUse) Hint("Also used outside agents: ${app.outsideNote.ifBlank { "yes" }}", Modifier.padding(top = 4.dp))
        }
        val guide = detail?.guide.orEmpty()
        if (guide.isNotBlank()) {
            var open by rememberSaveable { mutableStateOf(false) }
            Btn(
                if (open) "Hide its instructions" else "Its own instructions (${Words.plural(Words.tokens(guide), "token")})",
                { open = !open }, Modifier.fillMaxWidth().padding(top = 12.dp),
            )
            if (open) Panel(Modifier.padding(top = 8.dp)) { Text(guide, style = Type.small) }
        }
        val connected = app.mode != "disconnected"
        Btn(
            if (connected) "Disconnect" else "Connect",
            { model.act { model.put(it.connect(app.slug, !connected).app) } },
            Modifier.fillMaxWidth().padding(top = 12.dp),
        )
        Hint(
            if (connected) "Disconnect hides it from agents and leaves it running." else "Connect shows it to agents again.",
            Modifier.padding(top = 4.dp),
        )
    }
}
