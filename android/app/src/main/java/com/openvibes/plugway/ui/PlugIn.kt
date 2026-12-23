package com.openvibes.plugway.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.CatalogApp
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.IOException

/** Plug in an app by its address and key. Test reads it before it is saved. */
@Composable
fun PlugIn(model: Model) {
    val catalog = load(model) { it.catalog().apps.filter { app -> app.found && !app.plugged } }
    var name by rememberSaveable { mutableStateOf("") }
    var url by rememberSaveable { mutableStateOf("") }
    var auth by rememberSaveable { mutableStateOf("bearer") }
    var header by rememberSaveable { mutableStateOf("") }
    var key by remember { mutableStateOf("") }
    var keyWhere by rememberSaveable { mutableStateOf("") }
    var good by remember { mutableStateOf("") }
    var bad by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun body(): JsonObject = buildJsonObject {
        put("name", name.trim())
        put("transport", "http")
        put("url", url.trim())
        put("auth", auth)
        if (auth == "header") put("header_name", header.trim())
        if (auth != "none" && key.isNotBlank()) put("key", key.trim())
    }

    fun missing(): String = when {
        name.isBlank() -> "Give the app a name."
        url.isBlank() -> "Type the app's address, for example http://my-server:8800/mcp."
        else -> ""
    }

    fun test() {
        good = ""
        bad = missing()
        if (bad.isNotEmpty()) return
        busy = true
        scope.launch {
            try {
                val seen = model.api.testApp(body())
                good = "It answers: ${seen.server.ifBlank { name }}, ${Words.plural(seen.tools, "tool")}, " +
                    "${Words.plural(seen.tokensDirect, "token")} if loaded directly."
            } catch (e: IOException) {
                if (!model.ended(e)) bad = e.message.orEmpty()
            } finally {
                busy = false
            }
        }
    }

    fun plugIn() {
        good = ""
        bad = missing()
        if (bad.isNotEmpty()) return
        busy = true
        val request = body()
        model.act(failed = { busy = false }) {
            val app = it.addApp(request).app
            model.say("${app.name} is plugged in.")
            if (model.pages.lastOrNull() == Page.PlugIn) {
                model.back()
                model.open(Page.AppPage(app.slug))
            }
        }
    }

    fun pick(app: CatalogApp) {
        name = app.name
        url = app.url
        auth = "bearer"
        keyWhere = app.keyWhere
        good = ""
        bad = ""
    }

    Column(Modifier.fillMaxSize()) {
        Header("Plug in an app", model::back)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            val found = catalog.value.orEmpty()
            if (found.isNotEmpty()) {
                Text("Found on this server", style = Type.heading)
                Panel(pad = 0.dp) { found.forEach { Row2(it.name, it.about, onClick = { pick(it) }) } }
                Text("By address", style = Type.heading)
            }
            Field(name, { name = it }, "Name", hint = "Paperloft")
            Field(url, { url = it }, "Address", hint = "http://my-server:8800/mcp", keyboard = KeyboardType.Uri)
            Column {
                Text("How the key is sent", style = Type.label, modifier = Modifier.padding(bottom = 6.dp))
                Segmented(listOf("bearer" to "Bearer", "header" to "Header", "none" to "No key"), auth, { auth = it }, Modifier.fillMaxWidth())
            }
            if (auth == "header") Field(header, { header = it }, "Header name", hint = "X-API-Key")
            if (auth != "none") {
                Column {
                    Field(key, { key = it }, "Key", password = true)
                    if (keyWhere.isNotBlank()) Hint("Find it in $keyWhere.", Modifier.padding(top = 6.dp))
                }
            }
            if (good.isNotEmpty()) Text(good, style = Type.body, color = skin.okay)
            if (bad.isNotEmpty()) Text(bad, style = Type.body, color = skin.trouble)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Btn("Test", ::test, Modifier.weight(1f), enabled = !busy)
                Btn(if (busy) "One moment…" else "Plug in", ::plugIn, Modifier.weight(1f), Look.Primary, enabled = !busy)
            }
            Hint("Apps started by a command are added in the web app.")
        }
    }
}
