package com.openvibes.plugway.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.logic.Words

/** Your own words alone may take this much of the 400; the rest is for the apps. */
private const val OWN_WORDS = 300

@Composable
fun InstructionsPage(model: Model) {
    val read = load(model) { it.instructions() }
    var typed by rememberSaveable { mutableStateOf<String?>(null) }
    val saved = read.value?.text
    val text = typed ?: saved
    Column(Modifier.fillMaxSize()) {
        Header("Instructions", model::back)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
            read.error?.let { Trouble(it, read.reload) }
            if (text == null) {
                if (read.error == null) Loading()
                return@Column
            }
            Field(text, { typed = it }, "What every agent is told at the start", hint = "Keep answers short and use metric units.", lines = 8)
            val words = Words.words(text)
            Text(
                "$words of $OWN_WORDS words, about ${Words.plural(Words.tokens(text), "token")}." + if (typed != null && typed != saved) " Not saved yet." else "",
                style = Type.label, color = if (words > OWN_WORDS) skin.trouble else skin.dim, modifier = Modifier.padding(top = 8.dp),
            )
            Hint("The whole welcome text stays under ${read.value?.limitWords ?: 400} words: app notes and descriptions are shortened to fit, your own words never are.", Modifier.padding(top = 4.dp, bottom = 12.dp))
            Btn("Save", {
                model.act("Saved. Agents get it the next time they connect.") {
                    it.saveInstructions(text)
                    typed = null
                }
            }, Modifier.fillMaxWidth(), Look.Primary, enabled = typed != null && typed != saved && words <= OWN_WORDS)
        }
    }
}
