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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Profile
import com.openvibes.plugway.logic.Words
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.put

private val modeWords = mapOf(
    "compact" to "Six tools; the agent looks up the rest when it needs them.",
    "direct" to "Every allowed tool is listed from the start.",
)

private fun summary(p: Profile): String {
    val apps = p.appList?.let { Words.plural(it.size, "app") } ?: "all apps"
    return listOfNotNull(p.mode, apps, "read only".takeIf { p.readOnly }, Words.plural(p.keys, "key")).joinToString(" · ")
}

@Composable
fun ProfilesPage(model: Model) {
    val profiles = load(model) { it.profiles().profiles }
    Column(Modifier.fillMaxSize()) {
        Header("Profiles", model::back)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
            profiles.error?.let { Trouble(it, profiles.reload, Modifier.padding(16.dp)) }
            if (profiles.value == null && profiles.error == null) Loading()
            profiles.value.orEmpty().forEach {
                Row2(it.name + if (it.isDefault) " (default)" else "", summary(it), onClick = { model.open(Page.ProfilePage(it.id)) }) {
                    Text("${Words.num(it.tokens.total)} tokens", style = Type.label, color = skin.dim)
                }
                Line()
            }
            if (profiles.value != null) Hint("New profiles and their tool rules are made in the web app or on an app's page.", Modifier.padding(16.dp))
        }
    }
}

@Composable
fun ProfilePage(model: Model, id: Int) {
    val profiles = load(model) { it.profiles().profiles }
    val profile = profiles.value?.firstOrNull { it.id == id }
    Column(Modifier.fillMaxSize()) {
        Header(profile?.name ?: "Profile", model::back)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
            profiles.error?.let { Trouble(it, profiles.reload) }
            if (profile == null) {
                if (profiles.error == null) Loading()
                return@Column
            }
            Hint(
                "An agent starts with ${Words.num(profile.tokens.total)} tokens" +
                    if (profile.tokens.direct > profile.tokens.total) " instead of ${Words.num(profile.tokens.direct)}." else ".",
            )
            SectionTitle("How tools are shown")
            Segmented(listOf("compact" to "Compact", "direct" to "Direct"), profile.mode, { mode ->
                model.act { it.changeProfile(id) { put("mode", mode) } }
            }, Modifier.fillMaxWidth())
            Hint(modeWords[profile.mode].orEmpty(), Modifier.padding(top = 6.dp))

            Row(Modifier.fillMaxWidth().padding(top = 18.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(1f)) {
                    Text("Read only", style = Type.strong)
                    Hint("Everything that writes is blocked.")
                }
                val rocker = model.rockers["profile:$id"]
                val on = rocker?.shown ?: profile.readOnly
                RockerSwitch(on, "Read only", {
                    model.flip("profile:$id", on) { want ->
                        model.api.changeProfile(id) { put("read_only", want) }
                        want
                    }
                }, waiting = rocker?.waiting == true)
            }

            SectionTitle("Apps it sees")
            val all = model.apps?.apps.orEmpty()
            val picked = profile.appList
            fun save(apps: List<String>?) = model.act {
                it.changeProfile(id) {
                    if (apps == null) put("apps", "all") else put("apps", buildJsonArray { apps.forEach { slug -> add(slug) } })
                }
            }
            Tick(picked == null, "All apps, also ones added later", { save(if (it) null else all.map { a -> a.slug }) })
            if (picked != null) {
                all.forEach { app ->
                    Tick(app.slug in picked, app.name, { save(if (it) picked + app.slug else picked - app.slug) })
                }
            }
        }
    }
}
