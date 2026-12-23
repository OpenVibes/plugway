package com.openvibes.plugway.ui

import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.PersistableBundle
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Key
import com.openvibes.plugway.data.NewKey
import com.openvibes.plugway.data.Profile
import com.openvibes.plugway.logic.Setup
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.io.IOException
import java.time.Instant

private val scopes = mapOf(
    "agent" to "Only the gateway's tools.",
    "full" to "Also manages Plugway itself.",
    "read" to "Only looks, for dashboards.",
)

@Composable
fun KeysPage(model: Model) {
    val keys = load(model) { it.keys().keys }
    var making by remember { mutableStateOf(false) }
    var made by remember { mutableStateOf<NewKey?>(null) }
    val scope = rememberCoroutineScope()

    fun revoke(key: Key) {
        scope.launch {
            val answer = model.ask(
                "Revoke ${key.name}?", "The agent with this key stops working at once, for every app.",
                choices = listOf(Triple("yes", "Revoke", Look.Danger), Triple("no", "Cancel", Look.Plain)),
            )
            if (answer == "yes") model.act("${key.name} is revoked.") { it.revokeKey(key.id) }
        }
    }

    Column(Modifier.fillMaxSize()) {
        Header("Keys", model::back)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item { Btn("New key", { making = true }, Modifier.fillMaxWidth(), Look.Primary, icon = Icons.Add) }
            keys.error?.let { item { Trouble(it, keys.reload) } }
            val list = keys.value
            if (list == null && keys.error == null) item { Loading() }
            if (list != null && list.isEmpty()) item { Empty("No keys yet. An agent needs one to connect.") }
            items(list.orEmpty(), key = { it.id }) { key ->
                Panel {
                    Text(key.name, style = Type.heading)
                    Hint("${key.prefix}… · ${key.scope} · profile ${key.profileName}")
                    Hint(
                        (key.lastUsedAt?.let { "Last seen ${Words.ago(it, Instant.now())}${key.lastAgent?.let { a -> " as $a" }.orEmpty()}" } ?: "Never used") +
                            " · ${Words.plural(key.calls24h, "call")} today",
                    )
                    Btn("Revoke", { revoke(key) }, Modifier.padding(top = 8.dp), Look.Danger)
                }
            }
        }
    }
    if (making) NewKeySheet(model, { making = false }) {
        making = false
        made = it
    }
    made?.let { KeySheet(model, it) { made = null } }
}

@Composable
private fun NewKeySheet(model: Model, close: () -> Unit, done: (NewKey) -> Unit) {
    var name by remember { mutableStateOf("") }
    var scope by remember { mutableStateOf("agent") }
    var profile by remember { mutableStateOf<Profile?>(null) }
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val profiles = load(model) { it.profiles().profiles }
    val run = rememberCoroutineScope()
    val picked = profile ?: profiles.value?.firstOrNull { it.isDefault }
    Sheet(close, "New key") {
        Field(name, { name = it }, "Name", hint = "Claude Code on the laptop")
        Column {
            Text("May", style = Type.label, modifier = Modifier.padding(bottom = 6.dp))
            Segmented(listOf("agent" to "Agent", "full" to "Full", "read" to "Read"), scope, { scope = it }, Modifier.fillMaxWidth())
            Hint(scopes.getValue(scope), Modifier.padding(top = 6.dp))
        }
        profiles.value?.takeIf { it.size > 1 }?.let { all ->
            Column {
                Text("Profile", style = Type.label, modifier = Modifier.padding(bottom = 6.dp))
                Segmented(all.map { "${it.id}" to it.name }, "${picked?.id}", { id -> profile = all.firstOrNull { "${it.id}" == id } }, wrap = true)
            }
        }
        if (error.isNotEmpty()) Text(error, style = Type.body, color = skin.trouble)
        Btn(if (busy) "Making…" else "Make key", {
            error = if (name.isBlank()) "Give the key a name." else ""
            if (error.isEmpty()) {
                busy = true
                run.launch {
                    try {
                        done(model.api.makeKey(name.trim(), scope, picked?.id))
                    } catch (e: IOException) {
                        if (!model.ended(e)) error = e.message.orEmpty()
                    } finally {
                        busy = false
                    }
                }
            }
        }, Modifier.fillMaxWidth(), Look.Primary, enabled = !busy)
    }
}

/** The one time the key itself is shown. */
@Composable
private fun KeySheet(model: Model, made: NewKey, close: () -> Unit) {
    var agent by remember { mutableStateOf("claude-code") }
    val context = LocalContext.current
    val chosen = Setup.agents.first { it.id == agent }
    val text = chosen.text("${model.plug.store.server}/mcp", made.token)
    Sheet(close, "${made.key.name}: copy it now") {
        Hint("This is the only time the key is shown.")
        Code(made.token)
        Segmented(Setup.agents.map { it.id to it.name }, agent, { agent = it }, wrap = true)
        Hint(chosen.how)
        Code(text)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Btn("Copy", { copy(context, text) }, Modifier.weight(1f), icon = Icons.Copy)
            Btn("Share", {
                val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, "${chosen.how}\n\n$text")
                context.startActivity(Intent.createChooser(send, "Share the setup"))
            }, Modifier.weight(1f), Look.Primary, icon = Icons.Share)
        }
        Btn("Copy the key only", { copy(context, made.token) }, Modifier.fillMaxWidth())
    }
}

/** Marked as secret, so the keyboard and the clipboard preview don't show it. */
private fun copy(context: Context, text: String) {
    val clip = ClipData.newPlainText("Plugway key", text)
    clip.description.extras = PersistableBundle().apply { putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
    context.getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
}
