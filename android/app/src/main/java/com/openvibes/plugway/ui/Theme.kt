package com.openvibes.plugway.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import com.openvibes.plugway.R

/** docs/BRAND.md. Lamp amber means one thing: power is on. */
@Immutable
data class Skin(
    val dark: Boolean,
    val ground: Color, val panel: Color, val raised: Color, val line: Color, val strongLine: Color, val edge: Color,
    val text: Color, val dim: Color,
    val primary: Color, val onPrimary: Color, val primaryEdge: Color,
    val lamp: Color, val okay: Color, val trouble: Color, val asleep: Color,
    val rocker: Color, val rockerLow: Color, val housing: Color, val bar: Color,
)

val Night = Skin(
    dark = true,
    ground = Color(0xFF160B0E), panel = Color(0xFF211316), raised = Color(0xFF2B1A1E), line = Color(0xFF3A2529),
    strongLine = Color(0xFF7D6468), edge = Color(0xFF0C0507), text = Color(0xFFF6ECDA), dim = Color(0xFFB9A79C),
    primary = Color(0xFFF6ECDA), onPrimary = Color(0xFF4A0D18), primaryEdge = Color(0xFFB39A78),
    lamp = Color(0xFFFFA63D), okay = Color(0xFF8FD6A0), trouble = Color(0xFFFF6B5E), asleep = Color(0xFF8C9BC9),
    rocker = Color(0xFFF6ECDA), rockerLow = Color(0xFFCDBB9F), housing = Color(0xFF0A0406), bar = Color(0xFF8B7770),
)

val Day = Skin(
    dark = false,
    ground = Color(0xFFFBF5EA), panel = Color(0xFFFFFFFF), raised = Color(0xFFF5ECDD), line = Color(0xFFE7DAC6),
    strongLine = Color(0xFF927C70), edge = Color(0xFFD9C8AE), text = Color(0xFF2A0810), dim = Color(0xFF75605A),
    primary = Color(0xFF4A0D18), onPrimary = Color(0xFFF6ECDA), primaryEdge = Color(0xFF1F0509),
    lamp = Color(0xFFD97706), okay = Color(0xFF1F7A3D), trouble = Color(0xFFC4291C), asleep = Color(0xFF55639A),
    rocker = Color(0xFFFFFAF0), rockerLow = Color(0xFFDCCBB0), housing = Color(0xFF3A2025), bar = Color(0xFFB7A48F),
)

val LocalSkin = staticCompositionLocalOf { Night }

val skin: Skin @Composable @ReadOnlyComposable get() = LocalSkin.current

@OptIn(ExperimentalTextApi::class)
private fun archivo(width: Float) = FontFamily(
    listOf(400, 500, 600, 700, 800).map {
        Font(R.font.archivo, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it), FontVariation.width(width)))
    },
)

private val Narrow = archivo(100f)
private val Wide = archivo(120f)

/** The few text styles the app uses. */
object Type {
    val title = TextStyle(fontFamily = Wide, fontWeight = FontWeight.W800, fontSize = 27.sp, lineHeight = 31.sp, letterSpacing = (-0.012).em)
    val heading = TextStyle(fontFamily = Wide, fontWeight = FontWeight.W700, fontSize = 17.sp, lineHeight = 22.sp)
    val body = TextStyle(fontFamily = Narrow, fontWeight = FontWeight.W400, fontSize = 15.sp, lineHeight = 21.sp)
    val strong = body.copy(fontWeight = FontWeight.W600)
    val small = TextStyle(fontFamily = Narrow, fontWeight = FontWeight.W400, fontSize = 13.sp, lineHeight = 18.sp)
    val label = small.copy(fontWeight = FontWeight.W600)
    val tiny = small.copy(fontSize = 11.5.sp, lineHeight = 15.sp)
    val code = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 12.5.sp, lineHeight = 18.sp)
}

@Composable
fun PlugwayTheme(theme: String, content: @Composable () -> Unit) {
    val dark = when (theme) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }
    val tone = if (dark) Night else Day
    val base = if (dark) darkColorScheme() else lightColorScheme()
    val colors = base.copy(
        primary = tone.text, onPrimary = tone.ground, secondaryContainer = tone.line, onSecondaryContainer = tone.text,
        background = tone.ground, onBackground = tone.text, surface = tone.ground, onSurface = tone.text,
        onSurfaceVariant = tone.dim, surfaceVariant = tone.raised, surfaceContainer = tone.panel, surfaceContainerLow = tone.panel,
        surfaceContainerHigh = tone.panel, surfaceContainerHighest = tone.raised, outline = tone.strongLine,
        outlineVariant = tone.line, error = tone.trouble,
    )
    val type = Typography(bodyLarge = Type.body, bodyMedium = Type.body, bodySmall = Type.small, labelLarge = Type.strong, titleLarge = Type.heading)
    CompositionLocalProvider(LocalSkin provides tone) {
        MaterialTheme(colorScheme = colors, typography = type, content = content)
    }
}
