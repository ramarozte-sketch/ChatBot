package pt.rui.chatlocal.ui

import android.provider.Settings
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.TileMode
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import kotlinx.coroutines.delay
import kotlin.random.Random

// As cores do icone da app
private val VIOLET = Color(0xFF8B5CF6)
private val CYAN = Color(0xFF22C3DD)
private val PINK = Color(0xFFF472B6)

private val WORDS = listOf("A pensar", "A juntar ideias", "A ligar os pontos", "A magicar", "A escolher as palavras", "A afinar pormenores", "A dar a volta ao assunto", "A cozinhar a resposta")
private val DRAWING = listOf("A imaginar", "A escolher as cores", "A esboçar", "A pintar", "A dar os últimos retoques")

/** O Android tem as animacoes desligadas (acessibilidade ou poupanca de bateria)? */
@Composable
private fun stillness(): Boolean {
    val ctx = LocalContext.current
    return remember { Settings.Global.getFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

/** O logotipo da app vivo: as tres cores giram aos tercos, juntam-se e afastam-se, e a faisca pulsa. */
@Composable
fun ThinkingOrb(modifier: Modifier = Modifier) {
    val still = stillness()
    val t = rememberInfiniteTransition(label = "orbe")
    val ease = CubicBezierEasing(0.6f, 0.1f, 0.3f, 0.95f)
    val turn by t.animateFloat(0f, 360f, infiniteRepeatable(keyframes {
        durationMillis = 3600
        0f at 0 using ease
        120f at 1200 using ease
        240f at 2400 using ease
    }), label = "volta")
    val breath by t.animateFloat(1f, 0.82f, infiniteRepeatable(tween(900, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "respira")
    val spark by t.animateFloat(0.8f, 1.25f, infiniteRepeatable(tween(900, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "faisca")
    val star = remember { Path() }
    Canvas(modifier) {
        // Medidas do icone: quadrado de 60 unidades centrado em (54, 52)
        val u = size.minDimension / 60f
        val c = center
        val b = if (still) 1f else breath
        rotate(if (still) 0f else turn, c) {
            drawCircle(VIOLET, 19.2f * u, c + Offset(-9.3f, -5.4f) * u * b, alpha = 0.92f)
            drawCircle(CYAN, 19.2f * u, c + Offset(9.3f, -5.4f) * u * b, alpha = 0.80f)
            drawCircle(PINK, 19.2f * u, c + Offset(0f, 10.1f) * u * b, alpha = 0.80f)
        }
        val s = if (still) 1f else spark
        scale(s, c) {
            rotate(if (still) 0f else (s - 0.8f) * 100f, c) {
                val r = 12.4f * u
                val near = 2.05f * u
                val far = 3.41f * u
                star.reset()
                star.moveTo(c.x, c.y - r)
                star.cubicTo(c.x + near, c.y - far, c.x + far, c.y - near, c.x + r, c.y)
                star.cubicTo(c.x + far, c.y + near, c.x + near, c.y + far, c.x, c.y + r)
                star.cubicTo(c.x - near, c.y + far, c.x - far, c.y + near, c.x - r, c.y)
                star.cubicTo(c.x - far, c.y - near, c.x - near, c.y - far, c.x, c.y - r)
                star.close()
                drawPath(star, Color.White)
            }
        }
    }
}

/** O que a IA esta a fazer, com as cores do logotipo a passar pelas letras. Com [status] mostra-o; sem ele vai mudando de expressao. */
@Composable
fun ThinkingText(status: String?, drawing: Boolean = false) {
    val words = if (drawing) DRAWING else WORDS
    var i by remember(drawing) { mutableIntStateOf(if (drawing) 0 else Random.nextInt(WORDS.size)) }
    LaunchedEffect(status, drawing) {
        while (status == null) {
            delay(3200)
            i++
        }
    }
    val still = stillness()
    val t = rememberInfiniteTransition(label = "cores")
    val shift by t.animateFloat(0f, 900f, infiniteRepeatable(tween(4000, easing = LinearEasing)), label = "cores")
    val x = if (still) 0f else shift
    Text(
        status ?: (words[i % words.size] + "…"),
        style = MaterialTheme.typography.bodyMedium.copy(
            brush = Brush.linearGradient(listOf(VIOLET, CYAN, PINK, VIOLET), start = Offset(x, 0f), end = Offset(x + 900f, 0f), tileMode = TileMode.Repeated),
            fontWeight = FontWeight.Medium,
        ),
    )
}
