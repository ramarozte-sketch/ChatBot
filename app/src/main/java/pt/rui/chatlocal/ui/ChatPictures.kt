package pt.rui.chatlocal.ui

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.widget.Toast
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pt.rui.chatlocal.data.Conversation
import java.io.File

/** Imagem ou video que a IA fez numa conversa: dentro da propria mensagem (base64) ou guardada na app (ficheiro). */
data class ChatPicture(val label: String, val mime: String, val b64: String? = null, val file: File? = null) {
    val ext: String get() = when { mime.contains("webp") -> "webp"; mime.contains("jpeg") -> "jpg"; else -> "png" }
    fun bytes(): ByteArray? = runCatching { b64?.let { Base64.decode(it, Base64.DEFAULT) } ?: file?.readBytes() }.getOrNull()
}

/** As imagens geradas ou editadas nesta conversa, da mais recente para a mais antiga. */
fun picturesOf(conv: Conversation, imagesDir: File): List<ChatPicture> {
    val out = mutableListOf<ChatPicture>()
    var pedido = ""
    conv.messages.forEach { m ->
        if (m.role == "user") pedido = m.content.trim()
        if (m.role != "assistant") return@forEach
        val label = pedido.replace('\n', ' ').take(60).ifBlank { "Imagem" }
        parseBlocks(m.displayed().content).filterIsInstance<MdBlock.Media>().filter { it.complete }.forEach { out += ChatPicture(label, it.mime, b64 = it.b64.ifEmpty { null }, file = it.file) }
        m.images.forEach { n ->
            val f = File(imagesDir, n)
            if (f.isFile) out += ChatPicture(label, if (n.endsWith(".png")) "image/png" else if (n.endsWith(".webp")) "image/webp" else "image/jpeg", file = f)
        }
    }
    return out.asReversed()
}

/** Miniatura (ou imagem ate [maxSide] pontos) lida fora do ecra principal. */
@Composable
fun pictureBitmap(p: ChatPicture, maxSide: Int): ImageBitmap? {
    val bmp by produceState<ImageBitmap?>(null, p, maxSide) {
        value = withContext(Dispatchers.Default) {
            runCatching {
                val data = p.bytes() ?: return@runCatching null
                val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(data, 0, data.size, b)
                var sample = 1
                while (maxOf(b.outWidth, b.outHeight) / (sample * 2) >= maxSide) sample *= 2
                BitmapFactory.decodeByteArray(data, 0, data.size, BitmapFactory.Options().apply { inSampleSize = sample })?.asImageBitmap()
            }.getOrNull()
        }
    }
    return bmp
}

internal suspend fun savePicture(ctx: Context, p: ChatPicture): Boolean = withContext(Dispatchers.IO) {
    runCatching {
        if (Build.VERSION.SDK_INT < 29) error("Android antigo")
        val data = p.bytes() ?: error("sem dados")
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, "ia_${System.currentTimeMillis()}.${p.ext}")
            put(MediaStore.Images.Media.MIME_TYPE, p.mime)
            put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/Chat Local")
        }
        val uri = ctx.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: error("Sem acesso à galeria")
        ctx.contentResolver.openOutputStream(uri)?.use { it.write(data) } ?: error("Sem acesso à galeria")
    }.isSuccess
}

internal suspend fun sharePicture(ctx: Context, p: ChatPicture) {
    val uri = withContext(Dispatchers.IO) {
        runCatching {
            val f = File(File(ctx.cacheDir, "partilha").apply { mkdirs() }, "imagem_${System.currentTimeMillis()}.${p.ext}")
            f.writeBytes(p.bytes() ?: error("sem dados"))
            FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", f)
        }.getOrNull()
    }
    if (uri == null) { Toast.makeText(ctx, "Não foi possível partilhar", Toast.LENGTH_SHORT).show(); return }
    val i = Intent(Intent.ACTION_SEND).setType(p.mime).putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    ctx.startActivity(Intent.createChooser(i, "Partilhar"))
}

/** Imagem em ecra inteiro, com guardar e partilhar. */
@Composable
fun PictureViewer(p: ChatPicture, onClose: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val bmp = pictureBitmap(p, 2048)
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(color = Color(0xFF111111), modifier = Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(p.label, color = Color.White, maxLines = 2, modifier = Modifier.weight(1f))
                    TextButton(onClick = onClose) { Text("Fechar") }
                }
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    if (bmp != null) Image(bmp, p.label, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                    else Text("A abrir…", color = Color.White)
                }
                Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Button(modifier = Modifier.weight(1f), onClick = {
                        scope.launch {
                            val ok = savePicture(ctx, p)
                            Toast.makeText(ctx, if (ok) "Guardada na galeria (Imagens › Chat Local)" else "Não foi possível guardar", Toast.LENGTH_SHORT).show()
                        }
                    }) { Text("Guardar") }
                    OutlinedButton(modifier = Modifier.weight(1f), onClick = { scope.launch { sharePicture(ctx, p) } }) { Text("Partilhar") }
                }
            }
        }
    }
}
