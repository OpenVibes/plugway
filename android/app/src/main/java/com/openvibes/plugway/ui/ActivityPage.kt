package com.openvibes.plugway.ui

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
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.Change
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.io.IOException
import java.time.Instant

private val via = mapOf("web" to "in the web app", "phone" to "on a phone", "mcp" to "through an agent", "cli" to "from the command line", "plugway" to "by itself")

@Composable
fun ActivityPage(model: Model) {
    val first = load(model) { it.activity() }
    val older = remember { mutableStateListOf<Change>() }
    var next by remember { mutableStateOf<Int?>(null) }
    val scope = rememberCoroutineScope()
    val rows = (first.value?.items.orEmpty() + older).distinctBy { it.id }
    val more = if (older.isEmpty()) first.value?.nextBefore else next
    Column(Modifier.fillMaxSize()) {
        Header("Activity", model::back)
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp)) {
            first.error?.let { item { Trouble(it, first.reload) } }
            if (first.value == null && first.error == null) item { Loading() }
            if (first.value != null && rows.isEmpty()) item { Empty("Nothing has changed yet.") }
            items(rows, key = { it.id }) { change ->
                Column(Modifier.fillMaxWidth()) {
                    Row(Modifier.padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f).padding(end = 10.dp)) {
                            Text(change.text, style = Type.body)
                            Hint("${change.who} · ${via[change.via] ?: change.via} · ${Words.clock(change.at, Instant.now())}")
                        }
                        when {
                            change.undone -> Hint("Undone")
                            change.undoable -> Btn("Undo", {
                                older.clear()
                                model.act("Undone.") { it.undo(change.id) }
                            }, icon = Icons.Undo)
                        }
                    }
                    Line()
                }
            }
            if (more != null) {
                item {
                    Btn("Show older", {
                        scope.launch {
                            try {
                                val page = model.api.activity(more)
                                older.addAll(page.items)
                                next = page.nextBefore
                            } catch (e: IOException) {
                                if (!model.ended(e)) model.say(e.message)
                            }
                        }
                    }, Modifier.fillMaxWidth().padding(top = 10.dp))
                }
            }
        }
    }
}
