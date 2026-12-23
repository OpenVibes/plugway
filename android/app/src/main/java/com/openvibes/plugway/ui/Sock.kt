package com.openvibes.plugway.ui

import android.provider.Settings
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlin.random.Random

private val Hole = Color(0xFF2A0810)
private val Depth = Color(0xFF120306)
private val Ivory = Color(0xFFF6ECDA)
private val Rim = Color(0xFFC9B08F)
private val Lit = Color(0xFFFFA63D)
private val Unlit = Color(0xFF6E4B48)

fun appColor(text: String): Color {
    val hex = text.removePrefix("#")
    val value = hex.takeIf { it.length == 6 }?.toLongOrNull(16) ?: return Color(0xFFB9A79C)
    return Color(0xFF000000 or value)
}

/** True when the person has switched animations off. */
@Composable
fun stillness(): Boolean {
    val resolver = LocalContext.current.contentResolver
    return remember { Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

/**
 * Plugway's face, drawn with the numbers of brand/README.md in a 96 box. The state is always written in
 * words beside it, so the drawing itself says nothing to a screen reader.
 */
@Composable
fun Sock(state: String, size: Dp, modifier: Modifier = Modifier, collar: Color? = null, blinks: Boolean = true) {
    val still = stillness()
    val blink = remember { Animatable(1f) }
    LaunchedEffect(state, blinks, still) {
        blink.snapTo(1f)
        if (state != "on" || !blinks || still) return@LaunchedEffect
        while (true) {
            delay(Random.nextLong(4000, 9000))
            blink.animateTo(0.1f, tween(60))
            delay(40)
            blink.animateTo(1f, tween(40))
        }
    }
    val lampPulse = if (state == "waking" && !still) {
        val loop = rememberInfiniteTransition(label = "lamp")
        val at by loop.animateFloat(0f, 1f, infiniteRepeatable(tween(800, easing = LinearEasing), RepeatMode.Reverse), label = "lamp")
        at
    } else {
        0f
    }
    val yawn by animateFloatAsState(if (state == "waking") 1f else 0f, label = "yawn")

    Canvas(modifier.size(size)) {
        // With a collar the drawing needs room around the plate: the same 114 box as the web.
        val box = if (collar != null) 114f else 96f
        val k = this.size.minDimension / box
        scale(k, k, Offset.Zero) {
            translate((box - 96f) / 2, (box - 96f) / 2) {
                if (state == "disconnected") outline() else face(state, collar, blink.value, yawn, lampPulse)
            }
        }
    }
}

private fun DrawScope.roundSquare(color: Color, x: Float, y: Float, w: Float, h: Float, r: Float, stroke: Stroke? = null) =
    drawRoundRect(color, Offset(x, y), Size(w, h), CornerRadius(r), style = stroke ?: androidx.compose.ui.graphics.drawscope.Fill)

private fun DrawScope.outline() = roundSquare(
    Color(0xFF95807A), 6f, 6f, 84f, 84f, 19f,
    Stroke(4f, cap = StrokeCap.Round, pathEffect = PathEffect.dashPathEffect(floatArrayOf(8.5f, 10.461f), -18.75f)),
)

private fun DrawScope.face(state: String, collar: Color?, blink: Float, yawn: Float, pulse: Float) {
    val off = state == "off"
    val hole = if (off) Color(0xFF55443F) else Hole
    val depth = if (off) hole else Depth
    if (collar != null) roundSquare(collar.copy(alpha = if (off) 0.45f else 1f), -5.5f, -5.5f, 107f, 107f, 30f, Stroke(6f))
    roundSquare(if (off) Color(0xFF6B5C55) else Rim, 4f, 4f, 88f, 88f, 21f)
    roundSquare(if (off) Color(0xFF8F7F76) else Ivory, 6f, 6f, 84f, 81f, 19f)

    for (cx in listOf(28.5f, 67.5f)) {
        val right = cx > 48
        when {
            state == "down" -> {
                line(hole, cx - 5.5f, 37.5f, cx + 5.5f, 48.5f)
                line(hole, cx + 5.5f, 37.5f, cx - 5.5f, 48.5f)
            }
            state == "asleep" || (state == "waking" && right) -> line(hole, cx - 6.25f, 43f, cx + 6.25f, 43f)
            else -> scale(1f, blink, Offset(cx, 43f)) { holeAt(cx, 43f, 8.5f, hole, depth) }
        }
    }

    when (state) {
        "down" -> {
            val wave = Path().apply {
                moveTo(31.5f, 65f)
                relativeQuadraticTo(5.5f, -10f, 11f, 0f)
                relativeQuadraticTo(5.5f, 10f, 11f, 0f)
                relativeQuadraticTo(5.5f, -10f, 11f, 0f)
            }
            drawPath(wave, hole, style = Stroke(5.5f, cap = StrokeCap.Round))
        }
        "asleep" -> drawCircle(hole, 4.5f, Offset(48f, 65f))
        else -> scale(1f - 0.22f * yawn, 1f + 0.26f * yawn, Offset(48f, 65f)) { holeAt(48f, 65f, 11.5f, hole, depth) }
    }

    val down = state == "down"
    drawCircle(if (down) Color(0xFFFF6B5E) else if (off) hole else Hole, if (down) 9.5f else 8.25f, Offset(76f, 20f))
    val lamp = when {
        down -> Hole
        off -> hole
        state == "on" -> Lit
        state == "waking" -> lerp(Lit, Unlit, pulse)
        else -> Unlit
    }
    drawCircle(lamp, if (down) 5.5f else 6f, Offset(76f, 20f))
}

/** A round hole with a 3-high crescent of shadow along its top edge. */
private fun DrawScope.holeAt(cx: Float, cy: Float, r: Float, hole: Color, depth: Color) {
    drawCircle(hole, r, Offset(cx, cy))
    val round = Path().apply { addOval(androidx.compose.ui.geometry.Rect(Offset(cx, cy), r)) }
    val lower = Path().apply { addOval(androidx.compose.ui.geometry.Rect(Offset(cx, cy + 3f), r)) }
    drawPath(Path.combine(androidx.compose.ui.graphics.PathOperation.Difference, round, lower), depth)
}

private fun DrawScope.line(color: Color, x1: Float, y1: Float, x2: Float, y2: Float) =
    drawLine(color, Offset(x1, y1), Offset(x2, y2), 5.5f, StrokeCap.Round)
