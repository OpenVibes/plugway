package com.openvibes.plugway.ui

import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.selection.toggleable
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp

private val Lit = Color(0xFFFFA63D)
private val Unlit = Color(0xFF6E4B48)

/**
 * The app's one kind of toggle: a two-part rocker that tips, with the lamp dot in it.
 * [waiting] blinks the lamp until the server has answered; [dead] is tipped on with nothing lit (down).
 */
@Composable
fun RockerSwitch(
    on: Boolean,
    label: String,
    onFlip: () -> Unit,
    modifier: Modifier = Modifier,
    waiting: Boolean = false,
    dead: Boolean = false,
    enabled: Boolean = true,
    big: Boolean = false,
) {
    val view = LocalView.current
    val tip by animateFloatAsState(if (on) 1f else 0f, spring(dampingRatio = 0.55f, stiffness = 700f), label = "tip")
    val pulse = if (waiting && !stillness()) {
        val loop = rememberInfiniteTransition(label = "waiting")
        val at by loop.animateFloat(0f, 1f, infiniteRepeatable(tween(600, easing = LinearEasing), RepeatMode.Reverse), label = "waiting")
        at
    } else {
        0f
    }
    val colors = skin
    val width = if (big) 104.dp else 60.dp
    val height = if (big) 56.dp else 32.dp
    Box(
        modifier
            .sizeIn(minWidth = 48.dp, minHeight = 48.dp)
            .toggleable(
                value = on,
                enabled = enabled,
                role = Role.Switch,
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
                onValueChange = {
                    val tick = when {
                        Build.VERSION.SDK_INT < 34 -> HapticFeedbackConstants.CLOCK_TICK
                        it -> HapticFeedbackConstants.TOGGLE_ON
                        else -> HapticFeedbackConstants.TOGGLE_OFF
                    }
                    view.performHapticFeedback(tick)
                    onFlip()
                },
            )
            .semantics {
                contentDescription = label
                stateDescription = if (waiting) "Waiting" else if (on) "On" else "Off"
            },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(width, height).alpha(if (enabled) 1f else 0.4f)) {
            val pad = if (big) 5.dp.toPx() else 3.dp.toPx()
            val radius = if (big) 11.dp.toPx() else 7.dp.toPx()
            drawRoundRect(colors.housing, cornerRadius = CornerRadius(radius))
            drawRoundRect(colors.line, cornerRadius = CornerRadius(radius), style = Stroke(1.dp.toPx()))

            val w = size.width - pad * 2
            val h = size.height - pad * 2
            val mid = pad + w / 2
            // The half that is pressed in sits deeper: shorter at its outer edge.
            val dipLeft = h * 0.13f * (1f - tip)
            val dipRight = h * 0.13f * tip
            val left = Path().apply {
                moveTo(pad, pad + dipLeft)
                lineTo(mid, pad)
                lineTo(mid, pad + h)
                lineTo(pad, pad + h - dipLeft)
                close()
            }
            val right = Path().apply {
                moveTo(mid, pad)
                lineTo(pad + w, pad + dipRight)
                lineTo(pad + w, pad + h - dipRight)
                lineTo(mid, pad + h)
                close()
            }
            val t = tip.coerceIn(0f, 1f)
            drawPath(left, lerp(colors.rockerLow, colors.rocker, t))
            drawPath(right, lerp(colors.rocker, colors.rockerLow, t))
            drawLine(Color(0x382A0810), Offset(mid, pad), Offset(mid, pad + h), 1.dp.toPx())

            // O on the off half, the lamp on the on half.
            val mark = if (big) 7.dp.toPx() else 4.dp.toPx()
            drawCircle(Unlit, mark - 0.8.dp.toPx(), Offset(pad + w * 0.25f, size.height / 2), style = Stroke(1.6.dp.toPx()))
            val lampAt = Offset(pad + w * 0.75f, size.height / 2)
            drawCircle(Color(0xFF2A0810), mark + (if (big) 3.dp.toPx() else 2.dp.toPx()), lampAt)
            val lamp = when {
                waiting -> lerp(Lit, Unlit, pulse)
                on && !dead -> Lit
                else -> Unlit
            }
            drawCircle(lamp, mark + 0.5.dp.toPx(), lampAt)
        }
    }
}
