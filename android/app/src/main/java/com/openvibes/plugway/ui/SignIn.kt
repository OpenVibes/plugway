package com.openvibes.plugway.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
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
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.tidyAddress
import kotlinx.coroutines.launch
import java.io.IOException

@Composable
fun SignIn(model: Model) {
    var server by rememberSaveable { mutableStateOf(model.plug.store.server) }
    var email by rememberSaveable { mutableStateOf(model.plug.store.email) }
    var password by remember { mutableStateOf("") }
    var error by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current

    fun go() {
        val address = tidyAddress(server)
        error = when {
            address == null -> "Type the server's address, for example my-server:8640."
            email.isBlank() || password.isEmpty() -> "Type your email and password."
            else -> ""
        }
        if (error.isNotEmpty() || busy) return
        busy = true
        focus.clearFocus()
        scope.launch {
            try {
                model.signIn(address!!, email, password)
            } catch (e: IOException) {
                error = e.message.orEmpty()
            } finally {
                busy = false
            }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(20.dp))
        Sock(if (busy) "waking" else "on", 104.dp)
        Spacer(Modifier.height(14.dp))
        Text("Plugway", style = Type.title)
        Text("Every tool, one plug.", style = Type.body, color = skin.dim)
        Spacer(Modifier.height(28.dp))
        Field(server, { server = it }, "Server address", hint = "my-server:8640", keyboard = KeyboardType.Uri)
        Spacer(Modifier.height(14.dp))
        Field(email, { email = it }, "Email", hint = "you@example.com", keyboard = KeyboardType.Email)
        Spacer(Modifier.height(14.dp))
        Field(password, { password = it }, "Password", password = true, onDone = ::go)
        if (error.isNotEmpty()) {
            Text(error, style = Type.body, color = skin.trouble, modifier = Modifier.fillMaxWidth().padding(top = 12.dp))
        }
        Spacer(Modifier.height(16.dp))
        Btn(if (busy) "Signing in…" else "Sign in", ::go, Modifier.fillMaxWidth(), Look.Primary, enabled = !busy)
        Spacer(Modifier.height(14.dp))
        Hint("Plain HTTP is fine on a private network: reach your server over Tailscale or WireGuard.", Modifier.fillMaxWidth())
    }
}
