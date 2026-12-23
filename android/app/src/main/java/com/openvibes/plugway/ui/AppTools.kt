package com.openvibes.plugway.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.App
import com.openvibes.plugway.data.Tool
import com.openvibes.plugway.logic.Words

private val groups = listOf("read" to "Only read", "write" to "Change things", "danger" to "Can destroy")

/** An app's tools under the profile picked, as items of the page's list. */
@Composable
fun toolsSection(model: Model, app: App): LazyListScope.() -> Unit {
    val profiles = load(model) { it.profiles().profiles }
    var picked by rememberSaveable(app.slug) { mutableStateOf<Int?>(null) }
    val profile = profiles.value?.let { all -> all.firstOrNull { it.id == picked } ?: all.firstOrNull { it.isDefault } }
    val tools = load(model, app.slug, profile?.id) { api -> profile?.let { api.tools(it.id, app.slug).tools } }
    // What was just tapped shows at once; the next read confirms it.
    val chosen = remember(app.slug, profile?.id, tools.value) { mutableStateMapOf<String, String>() }
    return {
        item {
            Column {
                SectionTitle("Tools")
                val all = profiles.value
                if (all != null && all.size > 1 && profile != null) {
                    Hint("Rules for the profile", Modifier.padding(bottom = 6.dp))
                    Segmented(all.map { "${it.id}" to it.name }, "${profile.id}", { picked = it.toInt() }, wrap = true)
                }
                if (profile?.readOnly == true) Hint("This profile is read only, so everything that writes is blocked.", Modifier.padding(top = 8.dp))
                val list = tools.value
                when {
                    list == null && (tools.error ?: profiles.error) != null -> Trouble((tools.error ?: profiles.error)!!, tools.reload)
                    list == null -> Loading()
                    list.isEmpty() -> Hint("It has no tools.")
                }
            }
        }
        val list = tools.value.orEmpty()
        groups.forEach { (kind, title) ->
            val some = list.filter { it.kind == kind }
            if (some.isEmpty()) return@forEach
            item(key = kind) { Text("$title · ${some.size}", style = Type.label, color = skin.dim, modifier = Modifier.padding(top = 16.dp, bottom = 4.dp)) }
            items(some, key = { it.ref }) { tool ->
                ToolRow(tool, chosen[tool.ref] ?: tool.policy) { policy ->
                    val id = profile?.id ?: return@ToolRow
                    if (policy != null) chosen[tool.ref] = policy else chosen.remove(tool.ref)
                    model.act(failed = { chosen.remove(tool.ref) }) { it.setPolicy(id, tool.ref, policy) }
                }
            }
        }
    }
}

@Composable
private fun ToolRow(tool: Tool, policy: String, onPolicy: (String?) -> Unit) {
    var all by rememberSaveable(tool.ref) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
        Text(tool.name, style = Type.code)
        if (tool.description.isNotBlank()) {
            Text(
                tool.description, Modifier.fillMaxWidth().clickable { all = !all }.padding(vertical = 3.dp),
                style = Type.small, color = skin.dim, maxLines = if (all) 20 else 2, overflow = TextOverflow.Ellipsis,
            )
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Hint(
                "${Words.plural(tool.tokens, "token")} · ${Words.plural(tool.calls30d, "call")} in 30 days" + if (tool.pinned) " · pinned" else "",
                Modifier.weight(1f),
            )
            if (tool.policyFrom == "profile") TextButton({ onPolicy(null) }) { Text("Default", style = Type.label, color = skin.text) }
        }
        Segmented(listOf("allow" to "Allow", "ask" to "Ask", "block" to "Block"), policy, { onPolicy(it) }, Modifier.fillMaxWidth().padding(top = 6.dp))
        Line()
    }
}
