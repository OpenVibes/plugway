package com.openvibes.plugway.ui

import android.Manifest
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.openvibes.plugway.BuildConfig
import com.openvibes.plugway.service.LiveService
import kotlinx.coroutines.launch

@Composable
fun You(model: Model) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(model.plug.notifier.allowed()) }
    var stay by remember { mutableStateOf(model.plug.store.stayConnected) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
    val scope = rememberCoroutineScope()
    LifecycleResumeEffect(Unit) {
        allowed = model.plug.notifier.allowed()
        onPauseOrDispose { }
    }
    fun systemSettings() {
        context.startActivity(
            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName),
        )
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(bottom = 28.dp)) {
        Text("You", style = Type.title, modifier = Modifier.padding(start = 16.dp, top = 12.dp, bottom = 8.dp))
        Row2("Keys", "What agents sign in with", Icons.Key, { model.open(Page.Keys) }) { Chevron() }
        Row2("Profiles", "What a key may see and do", Icons.Person, { model.open(Page.Profiles) }) { Chevron() }
        Row2("Instructions", "What every agent is told at the start", Icons.Edit, { model.open(Page.Instructions) }) { Chevron() }
        Row2("Activity", "What changed, and undo", Icons.Activity, { model.open(Page.Changes) }) { Chevron() }

        Column(Modifier.padding(horizontal = 16.dp)) {
            SectionTitle("Theme")
            Segmented(listOf("system" to "Like the phone", "dark" to "Dark", "light" to "Light"), model.theme, model::pickTheme, Modifier.fillMaxWidth())

            SectionTitle("Notifications")
            if (!allowed) {
                Hint("Notifications are off, so a question from an agent can't reach you.", Modifier.padding(bottom = 6.dp), skin.trouble)
                Btn("Allow notifications", {
                    if (Build.VERSION.SDK_INT >= 33 && !model.plug.store.askedNotifications) {
                        model.plug.store.askedNotifications = true
                        ask.launch(Manifest.permission.POST_NOTIFICATIONS)
                    } else {
                        systemSettings()
                    }
                }, Modifier.fillMaxWidth(), Look.Primary)
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 4.dp)) {
                Column(Modifier.weight(1f).padding(end = 12.dp)) {
                    Text("Stay connected", style = Type.strong)
                    Hint("Questions arrive at once. Without it the phone checks every 15 minutes.")
                }
                RockerSwitch(stay, "Stay connected", {
                    stay = !stay
                    model.plug.store.stayConnected = stay
                    LiveService.sync(context, stay)
                })
            }
            Btn("Sounds and channels", ::systemSettings, Modifier.fillMaxWidth())

            SectionTitle("Server")
            Text(model.plug.store.server, style = Type.code)
            Hint(model.plug.store.email, Modifier.padding(top = 4.dp, bottom = 10.dp))
            Btn("Sign out", {
                scope.launch {
                    val answer = model.ask(
                        "Sign out?", "This phone stops hearing from the server.",
                        choices = listOf(Triple("yes", "Sign out", Look.Danger), Triple("no", "Cancel", Look.Plain)),
                    )
                    if (answer == "yes") model.signOut()
                }
            }, Modifier.fillMaxWidth(), Look.Danger, icon = Icons.SignOut)
            Hint("Plugway ${BuildConfig.VERSION_NAME} · Every tool, one plug.", Modifier.padding(top = 18.dp))
        }
    }
}

@Composable
private fun Chevron() = androidx.compose.material3.Icon(Icons.Next, null, tint = skin.dim)
