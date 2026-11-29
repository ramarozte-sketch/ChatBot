package pt.rui.chatlocal.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.sp
import pt.rui.chatlocal.data.ThemeMode

val Terracota = Color(0xFFC96442)

private val Claro = lightColorScheme(
    primary = Terracota,
    onPrimary = Color.White,
    secondary = Color(0xFF6B6A64),
    background = Color(0xFFF5F4EF),
    onBackground = Color(0xFF1F1E1D),
    surface = Color(0xFFF5F4EF),
    onSurface = Color(0xFF1F1E1D),
    surfaceVariant = Color(0xFFEAE7DE),
    onSurfaceVariant = Color(0xFF5E5D59),
    surfaceContainer = Color(0xFFFFFFFF),
    surfaceContainerHigh = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFEFEDE6),
    outline = Color(0xFFD5D2C8),
    outlineVariant = Color(0xFFE2DFD6),
    error = Color(0xFFB3261E),
)

private val Escuro = darkColorScheme(
    primary = Color(0xFFD97757),
    onPrimary = Color.White,
    secondary = Color(0xFFA6A39A),
    background = Color(0xFF262624),
    onBackground = Color(0xFFECEAE3),
    surface = Color(0xFF262624),
    onSurface = Color(0xFFECEAE3),
    surfaceVariant = Color(0xFF3A3936),
    onSurfaceVariant = Color(0xFFB7B4AB),
    surfaceContainer = Color(0xFF30302E),
    surfaceContainerHigh = Color(0xFF353432),
    surfaceContainerLow = Color(0xFF1F1E1D),
    outline = Color(0xFF4A4945),
    outlineVariant = Color(0xFF3F3E3B),
    error = Color(0xFFF2B8B5),
)

private val base = Typography()
val Tipografia = base.copy(
    bodyLarge = base.bodyLarge.copy(fontSize = 16.sp, lineHeight = 24.sp),
    bodyMedium = base.bodyMedium.copy(fontSize = 15.sp, lineHeight = 22.sp),
)

/** Texto das respostas do assistente: serifado, como num documento. */
val RespostaStyle = TextStyle(fontFamily = FontFamily.Serif, fontSize = 16.sp, lineHeight = 25.sp)

@Composable
fun ChatLocalTheme(mode: ThemeMode, content: @Composable () -> Unit) {
    val dark = when (mode) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.LIGHT -> false
        ThemeMode.DARK -> true
    }
    MaterialTheme(colorScheme = if (dark) Escuro else Claro, typography = Tipografia, content = content)
}
