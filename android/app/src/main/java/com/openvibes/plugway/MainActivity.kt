package com.openvibes.plugway

import android.Manifest
import android.content.Intent
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.lifecycleScope
import com.openvibes.plugway.data.tidyAddress
import com.openvibes.plugway.service.FeedWorker
import com.openvibes.plugway.ui.Model
import com.openvibes.plugway.ui.PlugwayTheme
import com.openvibes.plugway.ui.Root
import kotlinx.coroutines.launch
import java.io.IOException

class MainActivity : ComponentActivity() {
    private val model: Model by viewModels()
    private val notifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val dark = when (model.theme) {
                "dark" -> true
                "light" -> false
                else -> isSystemInDarkTheme()
            }
            DisposableEffect(dark) {
                val bars = if (dark) SystemBarStyle.dark(Color.TRANSPARENT) else SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
                enableEdgeToEdge(bars, bars)
                onDispose {}
            }
            LaunchedEffect(model.signedIn) { if (model.signedIn) askForNotifications() }
            PlugwayTheme(model.theme) { Root(model) }
        }
        if (savedInstanceState == null) handle(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    /** Asked once, right after signing in; afterwards the You tab offers it. */
    private fun askForNotifications() {
        val store = model.plug.store
        if (Build.VERSION.SDK_INT < 33 || store.askedNotifications || model.plug.notifier.allowed()) return
        store.askedNotifications = true
        notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    private fun handle(intent: Intent) {
        val where = intent.getStringExtra(EXTRA_OPEN)
        if (!BuildConfig.DEBUG) {
            where?.let(model::go)
            return
        }
        // `adb shell am start -n com.openvibes.plugway/.MainActivity --es test_server … --es test_open …`
        val server = intent.getStringExtra("test_server")?.let(::tidyAddress)
        val email = intent.getStringExtra("test_email")
        val password = intent.getStringExtra("test_password")
        intent.getStringExtra("test_theme")?.let(model::pickTheme)
        lifecycleScope.launch {
            if (server != null && email != null && password != null && !model.signedIn) {
                try {
                    model.signIn(server, email, password)
                } catch (e: IOException) {
                    model.say(e.message)
                }
            }
            (intent.getStringExtra("test_open") ?: where)?.let(model::go)
            if (intent.getStringExtra("test_feed") == "1") FeedWorker.once(applicationContext)
        }
    }

    companion object {
        const val EXTRA_OPEN = "open"
    }
}
