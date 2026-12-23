@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.openvibes.plugway.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.TaskSet
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.time.Instant

/** A sheet from the bottom, used for the small forms. */
@Composable
fun Sheet(onClose: () -> Unit, title: String, content: @Composable () -> Unit) {
    ModalBottomSheet(onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = skin.panel) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 28.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(title, style = Type.heading)
            content()
        }
    }
}

@Composable
fun Sets(model: Model) {
    val sets = load(model) { it.sets().sets }
    // null: closed. id 0: a new one.
    var editing by remember { mutableStateOf<TaskSet?>(null) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            Column(Modifier.padding(top = 12.dp, bottom = 2.dp)) {
                Text("Sets", style = Type.title)
                Hint("The apps a task needs, on one switch.", Modifier.padding(top = 4.dp))
            }
        }
        val list = sets.value
        sets.error?.let { error -> item { Trouble(error, sets.reload) } }
        when {
            list == null -> if (sets.error == null) item { Loading() }
            list.isEmpty() -> item { Empty("No sets yet. Make one for something you do often, like writing a paper.") }
            else -> items(list, key = { it.id }) { SetCard(model, it) { editing = it } }
        }
        if (list != null) item { Btn("New set", { editing = TaskSet(id = 0) }, Modifier.fillMaxWidth(), if (list.isEmpty()) Look.Primary else Look.Plain, icon = Icons.Add) }
    }
    editing?.let { SetEditor(model, it) { editing = null } }
}

@Composable
private fun SetCard(model: Model, set: TaskSet, edit: () -> Unit) {
    val rocker = model.rockers["set:${set.id}"]
    val on = rocker?.shown ?: set.on
    val all = model.apps?.apps.orEmpty().associateBy { it.slug }
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(set.name, style = Type.heading)
                Hint(
                    when {
                        set.on && set.endsAt != null -> "On · switches off at ${Words.clock(set.endsAt, Instant.now())} if nothing calls it"
                        set.on -> "On"
                        else -> "Off · switches itself off after ${set.idleMinutes} quiet minutes"
                    },
                )
            }
            RockerSwitch(on, "${set.name}, set", {
                model.flip("set:${set.id}", on) { want -> model.api.switchSet(set.id, want).set.on }
            }, waiting = rocker?.waiting == true)
        }
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            set.apps.forEach { slug ->
                val app = all[slug]
                Column(Modifier.width(62.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Sock(app?.state ?: "disconnected", 50.dp, collar = app?.let { appColor(it.color) })
                    Text(app?.name ?: slug, style = Type.tiny, maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center)
                }
            }
        }
        Btn("Edit", edit, icon = Icons.Edit)
    }
}

@Composable
private fun SetEditor(model: Model, set: TaskSet, close: () -> Unit) {
    var name by remember { mutableStateOf(set.name) }
    var picked by remember { mutableStateOf(set.apps.toSet()) }
    var error by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    Sheet(close, if (set.id == 0) "New set" else "Edit ${set.name}") {
        Field(name, { name = it }, "Name", hint = "Writing a paper")
        Column {
            model.apps?.apps.orEmpty().forEach { app ->
                Tick(app.slug in picked, app.name, { picked = if (it) picked + app.slug else picked - app.slug })
            }
        }
        if (error.isNotEmpty()) Text(error, style = Type.body, color = skin.trouble)
        Btn("Save set", {
            error = when {
                name.isBlank() -> "Give the set a name."
                picked.isEmpty() -> "Tick at least one app."
                else -> ""
            }
            if (error.isEmpty()) {
                model.act { it.saveSet(set.id.takeIf { id -> id != 0 }, name.trim(), picked.toList()) }
                close()
            }
        }, Modifier.fillMaxWidth(), Look.Primary)
        if (set.id != 0) {
            Btn("Delete set", {
                scope.launch {
                    val answer = model.ask(
                        "Delete ${set.name}?", "The apps stay plugged in and go back to their own mode.",
                        choices = listOf(Triple("yes", "Delete", Look.Danger), Triple("no", "Cancel", Look.Plain)),
                    )
                    if (answer == "yes") {
                        model.act { it.deleteSet(set.id) }
                        close()
                    }
                }
            }, Modifier.fillMaxWidth(), Look.Danger)
        }
    }
}
