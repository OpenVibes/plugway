package com.openvibes.plugway.ui

import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import com.openvibes.plugway.PlugwayApp
import com.openvibes.plugway.data.Api
import com.openvibes.plugway.data.ApiError
import com.openvibes.plugway.data.App
import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.data.Apps
import com.openvibes.plugway.data.Session
import com.openvibes.plugway.logic.Rocker
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.put
import java.io.IOException

enum class Tab(val title: String) { Sockets("Sockets"), Approvals("Approvals"), Sets("Sets"), Log("Log"), You("You") }

/** A page opened on top of a tab. */
sealed interface Page {
    data class AppPage(val slug: String) : Page
    data object PlugIn : Page
    data object Keys : Page
    data object Profiles : Page
    data class ProfilePage(val id: Int) : Page
    data object Instructions : Page
    data object Changes : Page
}

class Question(val title: String, val text: List<String>, val choices: List<Triple<String, String, Look>>) {
    val answer = CompletableDeferred<String?>()
}

/** What the screens share: who is signed in, the apps and approvals, the switches, and where the person is. */
class Model(application: Application) : AndroidViewModel(application) {
    val plug = application as PlugwayApp
    private val scope = plug.appScope

    var signedIn by mutableStateOf(plug.store.api() != null)
        private set
    private var client: Api? = plug.store.api()
    val api: Api get() = client ?: Api(plug.store.server, null)

    var theme by mutableStateOf(plug.store.theme)
        private set

    var tab by mutableStateOf(Tab.Sockets)
        private set
    val pages = mutableStateListOf<Page>()
    var usageShown by mutableStateOf(false)

    var apps by mutableStateOf<Apps?>(null)
        private set
    var appsError by mutableStateOf<String?>(null)
        private set
    var approvals by mutableStateOf<List<Approval>?>(null)
        private set
    var approvalsError by mutableStateOf<String?>(null)
        private set
    var pending by mutableIntStateOf(0)
        private set

    /** Goes up when the server says something changed; screens that loaded lists read them again. */
    var changes by mutableIntStateOf(0)
        private set

    val rockers = mutableStateMapOf<String, Rocker>()
    val messages = Channel<String>(Channel.BUFFERED)
    var question by mutableStateOf<Question?>(null)
        private set

    fun say(text: String?) {
        if (!text.isNullOrBlank()) messages.trySend(text)
    }

    // ---- where the person is

    fun show(next: Tab) {
        pages.clear()
        tab = next
    }

    fun open(page: Page) {
        if (pages.lastOrNull() != page) pages.add(page)
    }

    fun back() {
        pages.removeLastOrNull()
    }

    fun go(where: String) {
        when {
            where.startsWith("app:") -> {
                show(Tab.Sockets)
                open(Page.AppPage(where.removePrefix("app:")))
            }
            where == "plug-in" -> {
                show(Tab.Sockets)
                open(Page.PlugIn)
            }
            where == "log" || where == "usage" -> {
                usageShown = where == "usage"
                show(Tab.Log)
            }
            where in listOf("keys", "profiles", "instructions", "activity") -> {
                show(Tab.You)
                open(
                    when (where) {
                        "keys" -> Page.Keys
                        "profiles" -> Page.Profiles
                        "instructions" -> Page.Instructions
                        else -> Page.Changes
                    },
                )
            }
            else -> Tab.entries.firstOrNull { it.name.equals(where, ignoreCase = true) }?.let(::show)
        }
    }

    fun pickTheme(value: String) {
        theme = value
        plug.store.theme = value
    }

    // ---- account

    /** Throws ApiError with a sentence for the person. */
    suspend fun signIn(server: String, email: String, password: String) {
        val anonymous = Api(server, null)
        if (anonymous.authState().needsOwner) {
            throw ApiError(0, "This Plugway has no account yet. Open $server/app/ in a browser and make the first one.")
        }
        val session: Session = anonymous.login(email.trim(), password, "${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}")
        plug.feed.reset()
        plug.store.saveSession(server, session)
        client = plug.store.api()
        reset()
        signedIn = true
        plug.startWatching()
        // The first read of the feed only notes where it stands.
        scope.launch { quietly { plug.feed.run() } }
    }

    fun signOut(reason: String? = null) {
        if (!signedIn) return
        val old = client
        signedIn = false
        client = null
        say(reason)
        scope.launch {
            if (reason == null) quietly { old?.logout() }
            plug.forget()
            reset()
        }
    }

    private fun reset() {
        apps = null
        appsError = null
        approvals = null
        approvalsError = null
        pending = 0
        rockers.clear()
        pages.clear()
        tab = Tab.Sockets
    }

    /** True when the error was the session ending, which leads back to the sign-in page. */
    fun ended(e: IOException): Boolean {
        if (e is ApiError && e.signedOut) {
            signOut("Sign in again. This phone's session has ended.")
            return true
        }
        return false
    }

    private suspend fun quietly(block: suspend () -> Unit) {
        try {
            block()
        } catch (e: IOException) {
            ended(e)
        }
    }

    // ---- what the server says

    suspend fun refreshApps() {
        if (!signedIn) return
        try {
            apps = api.apps()
            appsError = null
        } catch (e: IOException) {
            if (!ended(e)) appsError = e.message
        }
    }

    suspend fun refreshApprovals() {
        if (!signedIn) return
        try {
            val answer = api.approvals(all = true)
            approvals = answer.approvals
            pending = answer.pending
            approvalsError = null
            plug.notifier.keepOnly(answer.approvals.filter { it.status == "pending" }.map { it.id }.toSet())
        } catch (e: IOException) {
            if (!ended(e)) approvalsError = e.message
        }
    }

    suspend fun refresh() {
        refreshApps()
        refreshApprovals()
        changes++
    }

    /** Runs while the app is on screen: everything, then whatever the event stream names. */
    suspend fun watch() = coroutineScope {
        val news = Channel<String>(Channel.UNLIMITED)
        launch {
            while (true) {
                try {
                    api.events(onOpen = { news.trySend("all") }, onEvent = { news.trySend(it) })
                } catch (e: IOException) {
                    if (ended(e)) return@launch
                    refresh()
                }
                delay(5_000)
            }
        }
        launch {
            // "Sleeps in 12 min" and approvals running out need a look now and then even when nothing happens.
            while (true) {
                delay(30_000)
                refreshApps()
                if (pending > 0) refreshApprovals()
            }
        }
        refresh()
        while (true) {
            val names = mutableSetOf(news.receive())
            // Events come in bursts; one read serves them all.
            withTimeoutOrNull(300) { while (true) names.add(news.receive()) }
            if (names.any { it in setOf("all", "app", "apps", "settings", "sets", "profiles", "call") }) refreshApps()
            if (names.any { it == "all" || it == "approval" }) refreshApprovals()
            changes++
        }
    }

    // ---- doing things

    /** Something the person asked for. It finishes even when they leave the screen; a refusal is shown. */
    fun act(done: String? = null, failed: () -> Unit = {}, block: suspend (Api) -> Unit) {
        scope.launch {
            try {
                block(api)
                say(done)
                refreshApps()
                changes++
            } catch (e: IOException) {
                failed()
                if (!ended(e)) say(e.message)
            }
        }
    }

    suspend fun ask(title: String, vararg text: String, choices: List<Triple<String, String, Look>>): String? {
        question?.answer?.complete(null)
        val next = Question(title, text.toList(), choices)
        question = next
        return next.answer.await().also { if (question === next) question = null }
    }

    fun put(app: App) {
        apps = apps?.let { all -> all.copy(apps = all.apps.map { if (it.slug == app.slug) app else it }) }
    }

    /**
     * Tips a switch at once and tells the server. [send] answers whether the thing is now on, or null when the
     * person changed their mind; a refusal tips the switch back and says why.
     */
    fun flip(key: String, on: Boolean, send: suspend (Boolean) -> Boolean?) {
        val (rocker, first) = (rockers[key]?.report(on) ?: Rocker(on)).flip()
        rockers[key] = rocker
        var next: Boolean? = first ?: return
        scope.launch {
            try {
                while (next != null) {
                    val answer = send(next!!) ?: break
                    val (settled, more) = rockers[key]?.accepted(answer) ?: break
                    rockers[key] = settled
                    next = more
                }
            } catch (e: IOException) {
                if (!ended(e)) say(e.message)
            }
            rockers.remove(key)
            changes++
        }
    }

    /** The warning before stopping a server that other things than agents use. Returns false when it should stay on. */
    private suspend fun outsideAllows(app: App, verb: String): Boolean {
        val answer = ask(
            "${app.name} is also used outside your agents",
            app.outsideNote.ifBlank { "Something other than an agent uses it, and would stop working." },
            "Hiding it from agents leaves it running.",
            choices = listOf(
                Triple("yes", verb, Look.Danger), Triple("hide", "Hide it from agents instead", Look.Primary), Triple("no", "Cancel", Look.Plain),
            ),
        )
        if (answer == "hide") act { put(it.connect(app.slug, false).app) }
        return answer == "yes"
    }

    /** The switch: whether agents may use the app. Its server isn't touched, unless its mode had stopped it. */
    fun giveApp(app: App, shownOn: Boolean) {
        flip("app:${app.slug}", shownOn) { on ->
            var changed = if (on && app.state == "off") app else api.connect(app.slug, on).app
            if (on && changed.state == "off") changed = api.power(app.slug, true, false).app
            put(changed)
            Words.isGiven(changed)
        }
    }

    fun wakeApp(app: App, on: Boolean) {
        scope.launch {
            val confirm = !on && app.outsideUse
            if (confirm && !outsideAllows(app, "Let it sleep")) return@launch
            act { put(it.power(app.slug, on, confirm).app) }
        }
    }

    fun setMode(app: App, mode: String) {
        scope.launch {
            val confirm = app.outsideUse && (mode == "off" || mode == "on_demand")
            if (confirm && !outsideAllows(app, if (mode == "off") "Stop it" else "Let it sleep")) return@launch
            act {
                put(it.changeApp(app.slug) {
                    put("mode", mode)
                    if (confirm) put("confirm", true)
                }.app)
            }
        }
    }

    fun answer(approval: Approval, decision: String) {
        act { api ->
            try {
                api.answer(approval.id, decision)
            } finally {
                plug.notifier.cancelApproval(approval.id)
                refreshApprovals()
            }
        }
    }
}
