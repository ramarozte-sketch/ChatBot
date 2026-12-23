package pt.rui.chatlocal.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.webkit.MimeTypeMap
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.launch
import pt.rui.chatlocal.data.ToolUse
import java.io.File

/** Marca que os conectores deixam no resultado quando entregam um ficheiro: [ficheiro:pasta/nome]. */
val FILE_MARK = Regex("\\s*\\[ficheiro:([^/\\]\\s]+)/([^\\]]+)\\]")

private val BINARY = setOf("apk", "zip", "xlsx", "docx", "pptx", "pdf", "png", "jpg", "jpeg", "webp", "mp4", "mp3")
fun isBinary(name: String): Boolean = name.substringAfterLast('.', "").lowercase() in BINARY

internal fun mimeOf(name: String): String = when (val e = name.substringAfterLast('.', "").lowercase()) {
    "apk" -> "application/vnd.android.package-archive"
    else -> MimeTypeMap.getSingleton().getMimeTypeFromExtension(e) ?: "application/octet-stream"
}

internal fun openFile(ctx: Context, f: File, share: Boolean): String? {
    val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", f)
    val i = if (share) Intent.createChooser(
        Intent(Intent.ACTION_SEND).setType(mimeOf(f.name)).putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "Guardar ou partilhar")
    else Intent(Intent.ACTION_VIEW).setDataAndType(uri, mimeOf(f.name)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    return try { ctx.startActivity(i); null } catch (e: ActivityNotFoundException) { "Não há nenhuma app para abrir este ficheiro" }
}

/** Ficheiros entregues pelos conectores nesta resposta. */
@Composable
fun LaptopFileCards(vm: ChatViewModel, uses: List<ToolUse>) {
    val files = remember(uses) { uses.flatMap { u -> FILE_MARK.findAll(u.result).map { it.groupValues[1] to it.groupValues[2] } }.distinct() }
    if (files.isEmpty()) return
    Column(Modifier.padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        files.forEach { (folder, name) -> LaptopFileCard(vm, folder, name) }
    }
}

/** Ficheiros desta resposta ja guardados no telemovel: abrem sem o portatil. */
@Composable
fun PhoneFileCards(vm: ChatViewModel, convId: String, names: List<String>) {
    Column(Modifier.padding(vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        names.forEach { PhoneFileCard(vm.phoneFile(convId, it)) }
    }
}

@Composable
fun PhoneFileCard(f: File) {
    val ctx = LocalContext.current
    var error by remember(f.path) { mutableStateOf<String?>(null) }
    Surface(shape = RoundedCornerShape(14.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(f.name, style = MaterialTheme.typography.titleSmall)
            Text(if (f.isFile) "Guardado no telemóvel · %.1f KB".format(f.length() / 1024.0) else "Já não está no telemóvel", style = MaterialTheme.typography.bodySmall)
            if (f.isFile) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { error = openFile(ctx, f, false) }) { Text(if (f.name.endsWith(".apk", true)) "Instalar" else "Abrir") }
                OutlinedButton(onClick = { error = openFile(ctx, f, true) }) { Text("Partilhar") }
            }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        }
    }
}

/** Cartao de um ficheiro do portatil: descarrega para a app e abre (num APK, abre o instalador do Android). */
@Composable
fun LaptopFileCard(vm: ChatViewModel, folder: String, name: String) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var progress by remember(folder, name) { mutableStateOf<Int?>(null) }
    var error by remember(folder, name) { mutableStateOf<String?>(null) }
    fun get(share: Boolean) {
        if (progress != null) return
        progress = 0; error = null
        scope.launch {
            vm.fetchLaptopFile(folder, name) { progress = it }
                .onSuccess { error = openFile(ctx, it, share) }
                .onFailure { error = it.message ?: "Não consegui descarregar" }
            progress = null
        }
    }
    Surface(shape = RoundedCornerShape(14.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(name, style = MaterialTheme.typography.titleSmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { get(false) }, enabled = progress == null) { Text(if (name.endsWith(".apk", true)) "Instalar" else "Abrir") }
                OutlinedButton(onClick = { get(true) }, enabled = progress == null) { Text("Partilhar") }
            }
            progress?.let { p ->
                LinearProgressIndicator(progress = { p / 100f }, modifier = Modifier.fillMaxWidth())
                Text("A descarregar… $p %", style = MaterialTheme.typography.bodySmall)
            }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        }
    }
}
