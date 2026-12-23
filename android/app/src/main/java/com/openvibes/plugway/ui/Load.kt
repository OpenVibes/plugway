package com.openvibes.plugway.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.openvibes.plugway.data.Api
import java.io.IOException

/** What a screen read for itself. The old value stays while it is read again, so nothing flashes. */
class Loaded<T>(val value: T?, val error: String?, val reload: () -> Unit)

/** Reads again when [keys] change, when the server says something changed, and on request. */
@Composable
fun <T> load(model: Model, vararg keys: Any?, block: suspend (Api) -> T): Loaded<T> {
    var value by remember(*keys) { mutableStateOf<T?>(null) }
    var error by remember(*keys) { mutableStateOf<String?>(null) }
    var round by remember { mutableIntStateOf(0) }
    LaunchedEffect(model.changes, round, *keys) {
        try {
            value = block(model.api)
            error = null
        } catch (e: IOException) {
            if (!model.ended(e)) error = e.message
        }
    }
    return Loaded(value, error) { round++ }
}
