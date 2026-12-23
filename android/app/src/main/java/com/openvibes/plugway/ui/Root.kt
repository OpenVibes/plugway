@file:OptIn(androidx.compose.animation.ExperimentalSharedTransitionApi::class)

package com.openvibes.plugway.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibilityScope
import androidx.compose.animation.BoundsTransform
import androidx.compose.animation.SharedTransitionLayout
import androidx.compose.animation.SharedTransitionScope
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.receiveAsFlow

/** Lets a tile and the page it opens into be the same object for a moment. */
class Shared(val transition: SharedTransitionScope, val visibility: AnimatedVisibilityScope)

val LocalShared = compositionLocalOf<Shared?> { null }

// Opening is a soft spring with a little bounce; closing is quicker and never bounces.
private val Grow = BoundsTransform { from: Rect, to: Rect ->
    if (to.width * to.height > from.width * from.height) spring(dampingRatio = 0.8f, stiffness = 380f) else spring(dampingRatio = 1f, stiffness = 520f)
}

@Composable
fun Modifier.opens(key: String): Modifier {
    val shared = LocalShared.current ?: return this
    return with(shared.transition) {
        sharedBounds(
            rememberSharedContentState(key),
            shared.visibility,
            boundsTransform = Grow,
            enter = fadeIn(tween(220, delayMillis = 60)),
            exit = fadeOut(tween(120)),
            resizeMode = SharedTransitionScope.ResizeMode.RemeasureToBounds,
        )
    }
}

/** The face that travels from the tile to the top of the page. */
@Composable
fun Modifier.travels(key: String): Modifier {
    val shared = LocalShared.current ?: return this
    return with(shared.transition) { sharedElement(rememberSharedContentState(key), shared.visibility, boundsTransform = Grow) }
}

@Composable
fun Root(model: Model) {
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { model.messages.receiveAsFlow().collect { snackbar.showSnackbar(it) } }
    val owner = LocalLifecycleOwner.current
    LaunchedEffect(model.signedIn, owner) {
        if (model.signedIn) owner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) { model.watch() }
    }
    BackHandler(enabled = model.pages.isNotEmpty()) { model.back() }
    BackHandler(enabled = model.pages.isEmpty() && model.tab != Tab.Sockets && model.signedIn) { model.show(Tab.Sockets) }

    Scaffold(
        containerColor = skin.ground,
        contentWindowInsets = WindowInsets(0),
        snackbarHost = {
            SnackbarHost(snackbar, Modifier.windowInsetsPadding(WindowInsets.ime)) {
                Snackbar(it, containerColor = skin.primary, contentColor = skin.onPrimary)
            }
        },
        bottomBar = { if (model.signedIn && model.pages.isEmpty()) Tabs(model) },
    ) { padding ->
        Box(
            Modifier.fillMaxSize().padding(padding).statusBarsPadding()
                .then(if (model.signedIn && model.pages.isEmpty()) Modifier else Modifier.navigationBarsPadding())
                .windowInsetsPadding(WindowInsets.ime),
        ) {
            if (model.signedIn) Screens(model) else SignIn(model)
        }
    }
    QuestionDialog(model)
}

@Composable
private fun Screens(model: Model) {
    val kept = rememberSaveableStateHolder()
    val here: Any = model.pages.lastOrNull() ?: model.tab
    SharedTransitionLayout {
        AnimatedContent(here, transitionSpec = { fadeIn(tween(200, delayMillis = 40)) togetherWith fadeOut(tween(120)) }, label = "screen") { screen ->
            CompositionLocalProvider(LocalShared provides Shared(this@SharedTransitionLayout, this)) {
                kept.SaveableStateProvider(screen.toString()) {
                    Box(Modifier.fillMaxSize()) {
                        when (screen) {
                            Tab.Sockets -> Sockets(model)
                            Tab.Approvals -> Approvals(model)
                            Tab.Sets -> Sets(model)
                            Tab.Log -> Log(model)
                            Tab.You -> You(model)
                            is Page.AppPage -> AppPage(model, screen.slug)
                            Page.PlugIn -> PlugIn(model)
                            Page.Keys -> KeysPage(model)
                            Page.Profiles -> ProfilesPage(model)
                            is Page.ProfilePage -> ProfilePage(model, screen.id)
                            Page.Instructions -> InstructionsPage(model)
                            Page.Changes -> ActivityPage(model)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Tabs(model: Model) {
    Column(Modifier.fillMaxWidth().background(skin.panel)) {
        Line()
        Row(Modifier.fillMaxWidth().navigationBarsPadding().height(64.dp)) {
            Tab.entries.forEach { tab ->
                val on = model.tab == tab
                val icon = when (tab) {
                    Tab.Sockets -> Icons.Sockets
                    Tab.Approvals -> Icons.Bell
                    Tab.Sets -> Icons.Sets
                    Tab.Log -> Icons.Log
                    Tab.You -> Icons.Person
                }
                val ink = if (on) skin.text else skin.dim
                Column(
                    Modifier.weight(1f).height(64.dp).selectable(selected = on, role = Role.Tab) { model.show(tab) },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Box(Modifier.size(width = 44.dp, height = 28.dp), contentAlignment = Alignment.Center) {
                        Icon(icon, null, Modifier.size(23.dp), tint = ink)
                        if (tab == Tab.Approvals && model.pending > 0) Count(model.pending, Modifier.align(Alignment.TopEnd))
                    }
                    Spacer(Modifier.height(3.dp))
                    Text(tab.title, style = Type.tiny.let { if (on) it.copy(fontWeight = androidx.compose.ui.text.font.FontWeight.W700) else it }, color = ink)
                }
            }
        }
    }
}

@Composable
private fun Count(n: Int, modifier: Modifier) {
    Box(
        modifier.background(skin.text, androidx.compose.foundation.shape.CircleShape).padding(horizontal = 5.dp).height(17.dp),
        contentAlignment = Alignment.Center,
    ) { Text(n.toString(), style = Type.tiny, color = skin.ground, textAlign = TextAlign.Center) }
}

@Composable
private fun QuestionDialog(model: Model) {
    val question = model.question ?: return
    AlertDialog(
        onDismissRequest = { question.answer.complete(null) },
        containerColor = skin.panel,
        title = { Text(question.title, style = Type.heading) },
        text = { Column(verticalArrangement = Arrangement.spacedBy(10.dp)) { question.text.forEach { Text(it, style = Type.body, color = skin.dim) } } },
        confirmButton = {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                question.choices.forEach { (id, label, look) -> Btn(label, { question.answer.complete(id) }, Modifier.fillMaxWidth(), look) }
            }
        },
    )
}
