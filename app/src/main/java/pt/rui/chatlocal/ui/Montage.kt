@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package pt.rui.chatlocal.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import android.net.Uri
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** Uma foto da montagem. fx e fy: que parte se ve quando nao cabe toda (0 a 1); zoom: 1 enche a moldura. */
data class MontagePhoto(val bmp: Bitmap, val fx: Float = 0.5f, val fy: Float = 0.5f, val zoom: Float = 1f)

enum class MontageLayout(val label: String) { ROW("Lado a lado"), COLUMN("Por baixo"), GRID("Grelha"), FEATURE("Uma em destaque") }
enum class MontageFormat(val label: String, val w: Int, val h: Int) {
    SQUARE("Quadrado", 2048, 2048), PORTRAIT("Retrato 4:5", 1640, 2050), STORY("História 9:16", 1224, 2176), WIDE("Horizontal 16:9", 2176, 1224), PRINT("Foto 15×10", 2160, 1440)
}
enum class MontageFont(val label: String, val family: String) { PLAIN("Simples", "sans-serif-medium"), SERIF("Clássica", "serif"), HAND("Manuscrita", "cursive") }

data class MontageSpec(
    val layout: MontageLayout = MontageLayout.ROW,
    val format: MontageFormat = MontageFormat.SQUARE,
    val gap: Float = 0.02f,          // moldura e espaco entre fotos, em parte da largura
    val corner: Float = 0f,          // cantos redondos, em parte da largura
    val color: Int = 0xFFFFFFFF.toInt(),
    val text: String = "",
    val textOnTop: Boolean = false,
    val font: MontageFont = MontageFont.PLAIN,
)

/** Junta fotografias numa so imagem, sem IA: cada foto fica exatamente como e, so recortada para caber na moldura. */
object Montage {
    const val MAX = 6

    /** Retangulos das fotos, de 0 a 1, sem contar com os espacos. */
    fun cells(l: MontageLayout, n: Int, wide: Boolean): List<RectF> {
        fun rows(vararg counts: Int) = counts.flatMapIndexed { r, k -> (0 until k).map { RectF(it / k.toFloat(), r / counts.size.toFloat(), (it + 1) / k.toFloat(), (r + 1) / counts.size.toFloat()) } }
        fun turn(c: List<RectF>) = c.map { RectF(it.top, it.left, it.bottom, it.right) }
        return when {
            n <= 0 -> emptyList()
            n == 1 -> rows(1)
            l == MontageLayout.ROW -> rows(n)
            l == MontageLayout.COLUMN -> turn(rows(n))
            l == MontageLayout.GRID -> when (n) {
                2 -> if (wide) rows(2) else turn(rows(2))
                3 -> if (wide) turn(rows(1, 2)) else rows(1, 2)
                4 -> rows(2, 2)
                5 -> if (wide) rows(2, 3) else rows(2, 2, 1)
                else -> if (wide) rows(3, 3) else rows(2, 2, 2)
            }
            else -> {   // a primeira ocupa dois tercos
                val small = (0 until n - 1).map { i -> RectF(2 / 3f, i / (n - 1f), 1f, (i + 1) / (n - 1f)) }
                val c = listOf(RectF(0f, 0f, 2 / 3f, 1f)) + small
                if (wide) c else turn(c)
            }
        }
    }

    private fun paintFor(s: MontageSpec, size: Float) = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = size
        typeface = Typeface.create(s.font.family, if (s.font == MontageFont.HAND) Typeface.BOLD else Typeface.NORMAL)
        val c = s.color
        val lum = (0.299 * (c shr 16 and 255) + 0.587 * (c shr 8 and 255) + 0.114 * (c and 255)) / 255
        color = if (lum > 0.55) 0xFF1F1E1D.toInt() else 0xFFFFFFFF.toInt()
    }

    /** O texto encolhe ate caber em duas linhas. */
    private fun textLayout(s: MontageSpec, w: Int): StaticLayout {
        var size = w * 0.075f
        while (true) {
            val l = StaticLayout.Builder.obtain(s.text.trim(), 0, s.text.trim().length, paintFor(s, size), w).setAlignment(Layout.Alignment.ALIGN_CENTER).build()
            if (l.lineCount <= 2 || size < w * 0.03f) return l
            size *= 0.9f
        }
    }

    /** Onde fica cada foto, em pontos, para uma imagem com esta largura; o ultimo e a zona do texto (ou null). */
    fun frames(s: MontageSpec, n: Int, width: Int): Pair<List<RectF>, RectF?> {
        val h = width * s.format.h / s.format.w.toFloat()
        val g = s.gap * width
        var top = g
        var bottom = h - g
        var textArea: RectF? = null
        if (s.text.isNotBlank()) {
            val pad = width * 0.025f
            val th = textLayout(s, (width - 2 * pad - 2 * g).toInt().coerceAtLeast(10)).height + 2 * pad
            if (s.textOnTop) { textArea = RectF(g + pad, pad, width - g - pad, th - pad); top = maxOf(th, g) }
            else { textArea = RectF(g + pad, h - th + pad, width - g - pad, h - pad); bottom = h - maxOf(th, g) }
        }
        val iw = width - 2 * g + g
        val ih = bottom - top + g
        return cells(s.layout, n, s.format.w >= s.format.h).map { c -> RectF(g + c.left * iw, top + c.top * ih, g + c.right * iw - g, top + c.bottom * ih - g) } to textArea
    }

    fun render(photos: List<MontagePhoto>, s: MontageSpec, width: Int = s.format.w): Bitmap {
        val out = Bitmap.createBitmap(width, width * s.format.h / s.format.w, Bitmap.Config.ARGB_8888)
        val c = Canvas(out)
        c.drawColor(s.color)
        val (frames, area) = frames(s, photos.size, width)
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        photos.zip(frames).forEach { (ph, r) ->
            c.save()
            if (s.corner > 0) c.clipPath(Path().apply { addRoundRect(r, s.corner * width, s.corner * width, Path.Direction.CW) }) else c.clipRect(r)
            val k = scale(ph, r)
            val m = Matrix()
            m.setScale(k, k)
            m.postTranslate(r.left - (ph.bmp.width * k - r.width()) * ph.fx, r.top - (ph.bmp.height * k - r.height()) * ph.fy)
            c.drawBitmap(ph.bmp, m, p)
            c.restore()
        }
        if (area != null) {
            val l = textLayout(s, area.width().toInt().coerceAtLeast(10))
            c.save()
            c.translate(area.left, area.top)
            l.draw(c)
            c.restore()
        }
        return out
    }

    fun scale(p: MontagePhoto, r: RectF) = maxOf(r.width() / p.bmp.width, r.height() / p.bmp.height) * p.zoom

    /** Arrastar e aproximar com os dedos. */
    fun moved(p: MontagePhoto, r: RectF, dx: Float, dy: Float, zoom: Float): MontagePhoto {
        val q = p.copy(zoom = (p.zoom * zoom).coerceIn(1f, 5f))
        val k = scale(q, r)
        val ex = q.bmp.width * k - r.width()
        val ey = q.bmp.height * k - r.height()
        return q.copy(fx = if (ex > 1) (q.fx - dx / ex).coerceIn(0f, 1f) else 0.5f, fy = if (ey > 1) (q.fy - dy / ey).coerceIn(0f, 1f) else 0.5f)
    }

    /** Le uma foto da galeria ja direita (as camaras gravam-na deitada) e com um tamanho que a memoria aguenta. */
    fun load(ctx: Context, uri: Uri, max: Int = 2000): Bitmap {
        val cr = ctx.contentResolver
        val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, b) }
        var n = 1
        while (maxOf(b.outWidth, b.outHeight) / n > max) n *= 2
        val bmp = cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = n }) } ?: error("imagem inválida")
        val turn = runCatching { cr.openInputStream(uri)?.use { android.media.ExifInterface(it).getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1) } }.getOrNull() ?: 1
        val deg = when (turn) { 3 -> 180f; 6 -> 90f; 8 -> 270f; else -> return bmp }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, Matrix().apply { setRotate(deg) }, true)
    }
}

/** Fica no controlador da app: rodar o telemovel nao perde as fotos escolhidas. */
class MontageState {
    var photos by mutableStateOf(listOf<MontagePhoto>())
    var spec by mutableStateOf(MontageSpec())
    var selected by mutableIntStateOf(0)
}

private val COLORS = listOf(0xFFFFFFFF, 0xFFF5F1E8, 0xFF1F1E1D, 0xFFB3261E, 0xFF1B5E3B, 0xFF1F4E8C, 0xFFF4C2D0, 0xFFE8C468).map { it.toInt() }
private val COLOR_NAMES = listOf("Branco", "Creme", "Preto", "Vermelho", "Verde", "Azul", "Rosa", "Dourado")

@Composable
fun MontageScreen(vm: ChatViewModel, onBack: () -> Unit, onAttached: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val m = vm.montage
    var busy by remember { mutableStateOf(false) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(Montage.MAX)) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        busy = true
        scope.launch {
            val room = Montage.MAX - m.photos.size
            val new = withContext(Dispatchers.IO) { uris.take(room).mapNotNull { u -> runCatching { MontagePhoto(Montage.load(ctx, u)) }.getOrNull() } }
            m.photos = m.photos + new
            busy = false
            if (uris.size > room) vm.toast("Só cabem ${Montage.MAX} fotografias") else if (new.size < uris.size) vm.toast("Não consegui abrir todas as fotografias")
        }
    }
    fun export(then: suspend (ChatPicture, File) -> Unit) {
        busy = true
        scope.launch {
            val f = withContext(Dispatchers.Default) {
                runCatching {
                    val b = Montage.render(m.photos, m.spec)
                    File(File(ctx.cacheDir, "partilha").apply { mkdirs() }, "montagem_${System.currentTimeMillis()}.jpg").also { o -> o.outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 94, it) } }
                }.getOrNull()
            }
            if (f == null) vm.toast("Não consegui criar a montagem") else then(ChatPicture("Montagem", "image/jpeg", file = f), f)
            busy = false
        }
    }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Montagem de fotografias") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar") } },
            )
        },
        bottomBar = {
            if (m.photos.isNotEmpty()) Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = !busy, modifier = Modifier.weight(1f), onClick = { export { p, _ -> vm.toast(if (savePicture(ctx, p)) "Guardada na galeria" else "Não consegui guardar na galeria") } }) { Text("Guardar") }
                OutlinedButton(enabled = !busy, modifier = Modifier.weight(1f), onClick = { export { p, _ -> sharePicture(ctx, p) } }) { Text("Partilhar") }
                OutlinedButton(enabled = !busy, modifier = Modifier.weight(1f), onClick = { export { _, f -> vm.addImage(FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", f)); onAttached() } }) { Text("No chat") }
            }
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (m.photos.isEmpty()) Text("Junta até ${Montage.MAX} fotografias numa só imagem, com moldura e texto. As fotografias não passam por nenhuma IA e não saem do telemóvel.", style = MaterialTheme.typography.bodyMedium)
            MontageEditor(m)
            if (m.photos.size < Montage.MAX) OutlinedButton(enabled = !busy, onClick = { pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }) { Text(if (m.photos.isEmpty()) "Escolher fotografias" else "Juntar mais") }
        }
    }
}

@Composable
internal fun MontageEditor(m: MontageState) {
    if (m.photos.isEmpty()) return
    val spec = m.spec
    BoxWithConstraints(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        val ratio = spec.format.w / spec.format.h.toFloat()
        val boxW = minOf(maxWidth, 420.dp * ratio)
        val img = remember(m.photos, spec) { Montage.render(m.photos, spec, 720).asImageBitmap() }
        Image(
            img, "Pré-visualização da montagem", contentScale = ContentScale.FillBounds,
            modifier = Modifier.width(boxW).aspectRatio(ratio).border(1.dp, MaterialTheme.colorScheme.outlineVariant).pointerInput(Unit) {
                detectTransformGestures { at, pan, zoom, _ ->
                    val k = 720f / size.width
                    val fr = Montage.frames(m.spec, m.photos.size, 720).first
                    val i = fr.indexOfFirst { it.contains(at.x * k, at.y * k) }
                    if (i in m.photos.indices) {
                        m.selected = i
                        m.photos = m.photos.toMutableList().also { it[i] = Montage.moved(it[i], fr[i], pan.x * k, pan.y * k, zoom) }
                    }
                }
            },
        )
    }
    Text("Arrasta uma fotografia para escolher a parte que se vê; aproxima com dois dedos.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        val sel = m.selected.coerceIn(m.photos.indices)
        m.photos.forEachIndexed { i, p ->
            Image(
                remember(p.bmp) { Bitmap.createScaledBitmap(p.bmp, 120, (120f * p.bmp.height / p.bmp.width).toInt().coerceAtLeast(1), true).asImageBitmap() }, "Fotografia ${i + 1}", contentScale = ContentScale.Crop,
                modifier = Modifier.size(52.dp).clip(RoundedCornerShape(8.dp)).border(if (i == sel) 3.dp else 0.dp, if (i == sel) MaterialTheme.colorScheme.primary else Color.Transparent, RoundedCornerShape(8.dp)).clickable { m.selected = i },
            )
        }
        fun swap(to: Int) { m.photos = m.photos.toMutableList().also { val x = it[sel]; it[sel] = it[to]; it[to] = x }; m.selected = to }
        IconButton(enabled = sel > 0, onClick = { swap(sel - 1) }) { Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, "Passar para trás") }
        IconButton(enabled = sel < m.photos.size - 1, onClick = { swap(sel + 1) }) { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, "Passar para a frente") }
        IconButton(onClick = { m.photos = m.photos.filterIndexed { i, _ -> i != sel }; m.selected = 0 }) { Icon(Icons.Outlined.Delete, "Tirar esta fotografia") }
    }
    @Composable fun <T> options(title: String, all: List<T>, now: T, label: (T) -> String, set: (T) -> Unit) {
        Text(title, style = MaterialTheme.typography.titleSmall)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { all.forEach { x -> FilterChip(selected = x == now, onClick = { set(x) }, label = { Text(label(x)) }) } }
    }
    if (m.photos.size > 1) options("Disposição", MontageLayout.entries, spec.layout, { it.label }) { m.spec = m.spec.copy(layout = it) }
    options("Formato", MontageFormat.entries, spec.format, { it.label }) { m.spec = m.spec.copy(format = it) }
    Text("Moldura", style = MaterialTheme.typography.titleSmall)
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
        COLORS.forEachIndexed { i, c ->
            Box(Modifier.size(40.dp).clip(CircleShape).background(Color(c)).border(if (c == spec.color) 3.dp else 1.dp, if (c == spec.color) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, CircleShape)
                .clickable { m.spec = m.spec.copy(color = c) }.semantics { contentDescription = COLOR_NAMES[i] })
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically) { Text("Largura", Modifier.width(72.dp), style = MaterialTheme.typography.bodyMedium); Slider(spec.gap, { m.spec = m.spec.copy(gap = it) }, valueRange = 0f..0.08f) }
    Row(verticalAlignment = Alignment.CenterVertically) { Text("Cantos", Modifier.width(72.dp), style = MaterialTheme.typography.bodyMedium); Slider(spec.corner, { m.spec = m.spec.copy(corner = it) }, valueRange = 0f..0.08f) }
    OutlinedTextField(spec.text, { m.spec = m.spec.copy(text = it.take(90)) }, label = { Text("Texto (opcional)") }, placeholder = { Text("Ex.: Feliz Natal!") }, modifier = Modifier.fillMaxWidth(), maxLines = 2)
    if (spec.text.isNotBlank()) {
        options("Letra", MontageFont.entries, spec.font, { it.label }) { m.spec = m.spec.copy(font = it) }
        options("Lugar do texto", listOf(true, false), spec.textOnTop, { if (it) "Em cima" else "Em baixo" }) { m.spec = m.spec.copy(textOnTop = it) }
    }
}
