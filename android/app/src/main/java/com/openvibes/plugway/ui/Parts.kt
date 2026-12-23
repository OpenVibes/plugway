package com.openvibes.plugway.ui

import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

enum class Look { Plain, Primary, Danger }

/** A button sits on a 2 dp edge and presses into it. */
@Composable
fun Btn(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, look: Look = Look.Plain, enabled: Boolean = true, icon: ImageVector? = null) {
    val colors = skin
    val press = remember { MutableInteractionSource() }
    val pressed by press.collectIsPressedAsState()
    val sink by animateDpAsState(if (pressed) 2.dp else 0.dp, label = "sink")
    val shape = RoundedCornerShape(8.dp)
    val face = if (look == Look.Primary) colors.primary else colors.raised
    val ink = when (look) {
        Look.Primary -> colors.onPrimary
        Look.Danger -> colors.trouble
        Look.Plain -> colors.text
    }
    Box(
        modifier.alpha(if (enabled) 1f else 0.5f).defaultMinSize(minHeight = 48.dp)
            .clickable(press, indication = null, enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 3.dp),
        propagateMinConstraints = true,
    ) {
        Box(Modifier.offset(y = 2.dp).matchParentSize().clip(shape).background(if (look == Look.Primary) colors.primaryEdge else colors.edge))
        Row(
            Modifier.offset(y = sink).clip(shape).background(face)
                .border(1.dp, if (look == Look.Primary) face else colors.line, shape)
                .defaultMinSize(minHeight = 42.dp).padding(horizontal = 14.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (icon != null) {
                Icon(icon, null, Modifier.size(18.dp), tint = ink)
                Spacer(Modifier.width(8.dp))
            }
            Text(text, style = Type.strong, color = ink, textAlign = TextAlign.Center)
        }
    }
}

@Composable
fun Panel(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, pad: Dp = 14.dp, content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(10.dp)
    Column(
        modifier.fillMaxWidth().clip(shape).background(skin.panel).border(1.dp, skin.line, shape)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(pad),
        content = content,
    )
}

/** A segmented choice: one of a few, side by side. */
@Composable
fun Segmented(options: List<Pair<String, String>>, value: String, onPick: (String) -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, wrap: Boolean = false) {
    val colors = skin
    val shape = RoundedCornerShape(8.dp)
    Row(
        modifier.clip(shape).background(colors.ground).border(1.dp, colors.line, shape)
            .then(if (wrap) Modifier.horizontalScroll(rememberScrollState()) else Modifier)
            .padding(2.dp).alpha(if (enabled) 1f else 0.55f),
    ) {
        options.forEach { (id, label) ->
            val on = id == value
            Box(
                (if (wrap) Modifier else Modifier.weight(1f))
                    .clip(RoundedCornerShape(6.dp)).background(if (on) colors.line else Color.Transparent)
                    .selectable(selected = on, enabled = enabled, role = Role.RadioButton) { if (!on) onPick(id) }
                    .defaultMinSize(minHeight = 40.dp).padding(horizontal = 10.dp, vertical = 6.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(label, style = Type.label, color = if (on) colors.text else colors.dim, textAlign = TextAlign.Center, maxLines = if (wrap) 1 else 2)
            }
        }
    }
}

@Composable
fun Field(
    value: String,
    onChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    hint: String? = null,
    password: Boolean = false,
    keyboard: KeyboardType = KeyboardType.Text,
    lines: Int = 1,
    onDone: (() -> Unit)? = null,
    style: TextStyle = Type.body,
) {
    Column(modifier.fillMaxWidth()) {
        Text(label, style = Type.label, modifier = Modifier.padding(bottom = 6.dp))
        OutlinedTextField(
            value = value,
            onValueChange = onChange,
            modifier = Modifier.fillMaxWidth().semantics { this.contentDescriptionText(label) },
            singleLine = lines == 1,
            minLines = lines,
            textStyle = style,
            shape = RoundedCornerShape(8.dp),
            placeholder = hint?.let { { Text(it, style = style, color = skin.dim.copy(alpha = 0.7f)) } },
            visualTransformation = if (password) PasswordVisualTransformation() else VisualTransformation.None,
            keyboardOptions = KeyboardOptions(
                keyboardType = if (password) KeyboardType.Password else keyboard,
                capitalization = if (keyboard == KeyboardType.Text && !password && lines > 1) KeyboardCapitalization.Sentences else KeyboardCapitalization.None,
                autoCorrectEnabled = lines > 1,
            ),
            keyboardActions = KeyboardActions(onDone = onDone?.let { { it() } }, onGo = onDone?.let { { it() } }),
            colors = OutlinedTextFieldDefaults.colors(
                unfocusedBorderColor = skin.strongLine, focusedBorderColor = skin.text, cursorColor = skin.text,
                unfocusedContainerColor = skin.ground, focusedContainerColor = skin.ground,
            ),
        )
    }
}

private fun androidx.compose.ui.semantics.SemanticsPropertyReceiver.contentDescriptionText(text: String) {
    this[androidx.compose.ui.semantics.SemanticsProperties.ContentDescription] = listOf(text)
}

/** The top of a screen: its name, and the way back when it was opened from somewhere. */
@Composable
fun Header(title: String, back: (() -> Unit)? = null, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().padding(start = if (back != null) 4.dp else 16.dp, end = 8.dp, top = 8.dp, bottom = 4.dp).defaultMinSize(minHeight = 52.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (back != null) IconButton(onClick = back) { Icon(Icons.Back, "Back") }
        Text(title, style = if (back != null) Type.heading else Type.title, modifier = Modifier.weight(1f).semantics { heading() }, maxLines = 2)
        trailing()
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) =
    Text(text, style = Type.heading, modifier = modifier.padding(top = 22.dp, bottom = 10.dp).semantics { heading() })

@Composable
fun Hint(text: String, modifier: Modifier = Modifier, color: Color = skin.dim) = Text(text, style = Type.small, color = color, modifier = modifier)

@Composable
fun Empty(text: String, modifier: Modifier = Modifier, face: String? = null, action: @Composable () -> Unit = {}) {
    Column(modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 36.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (face != null) {
            Sock(face, 96.dp)
            Spacer(Modifier.height(16.dp))
        }
        Text(text, style = Type.body, color = skin.dim, textAlign = TextAlign.Center)
        Spacer(Modifier.height(14.dp))
        action()
    }
}

/** What went wrong and a way to try again. */
@Composable
fun Trouble(message: String, retry: (() -> Unit)?, modifier: Modifier = Modifier) {
    Panel(modifier) {
        Text(message, style = Type.body, color = skin.trouble)
        if (retry != null) Btn("Try again", retry, Modifier.padding(top = 8.dp))
    }
}

/** Nothing for half a second: most answers are quicker than that. */
@Composable
fun Loading(modifier: Modifier = Modifier) {
    var shown by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay(500)
        shown = true
    }
    if (shown) Text("Loading…", style = Type.body, color = skin.dim, modifier = modifier.padding(16.dp))
}

/** One row of a list that opens something. */
@Composable
fun Row2(title: String, detail: String? = null, icon: ImageVector? = null, onClick: (() -> Unit)? = null, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .defaultMinSize(minHeight = 56.dp).padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, null, Modifier.size(22.dp), tint = skin.dim)
            Spacer(Modifier.width(14.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = Type.strong)
            if (!detail.isNullOrBlank()) Text(detail, style = Type.small, color = skin.dim)
        }
        trailing()
    }
}

@Composable
fun Line() = Box(Modifier.fillMaxWidth().height(1.dp).background(skin.line))

/** A tick box with its label; the whole row is the target. */
@Composable
fun Tick(checked: Boolean, label: String, onChange: (Boolean) -> Unit, detail: String? = null) {
    Row(
        Modifier.fillMaxWidth().selectable(selected = checked, role = Role.Checkbox) { onChange(!checked) }
            .defaultMinSize(minHeight = 48.dp).padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val shape = RoundedCornerShape(5.dp)
        Box(
            Modifier.size(22.dp).clip(shape).background(if (checked) skin.primary else skin.ground)
                .border(1.5.dp, if (checked) skin.primary else skin.strongLine, shape),
            contentAlignment = Alignment.Center,
        ) { if (checked) Icon(Icons.Check, null, Modifier.size(16.dp), tint = skin.onPrimary) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(label, style = Type.body)
            if (detail != null) Text(detail, style = Type.small, color = skin.dim)
        }
    }
}
