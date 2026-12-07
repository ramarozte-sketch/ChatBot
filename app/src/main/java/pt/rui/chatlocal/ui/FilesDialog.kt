package pt.rui.chatlocal.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Mesmo calculo da pasta que o portatil usa (server.py: _slug). */
private fun folderFor(convId: String): String =
    "telemovel-" + (convId.replace(Regex("[^A-Za-z0-9._-]+"), "-").trim('-', '.', '_').ifBlank { "x" }).take(40)

/** Aba "Ficheiros": os que a IA criou no portatil. Com [convId], so os desta conversa. */
@Composable
fun FilesDialog(vm: ChatViewModel, convId: String?, onClose: () -> Unit) {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val clip = LocalClipboardManager.current
    var groups by remember { mutableStateOf<List<JSONObject>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var open by remember { mutableStateOf<Pair<String, String>?>(null) }
    var text by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        vm.laptopFiles().onSuccess { arr ->
            val all = (0 until arr.length()).map { arr.getJSONObject(it) }
            groups = if (convId == null) all else all.filter { it.optString("pasta") == folderFor(convId) }
        }.onFailure { error = it.message }
    }
    LaunchedEffect(open) {
        text = null
        open?.let { (f, n) -> vm.laptopFileText(f, n).onSuccess { text = it }.onFailure { text = "Não consegui abrir: ${it.message}" } }
    }

    AlertDialog(
        onDismissRequest = { if (open != null) open = null else onClose() },
        title = { Text(open?.second ?: if (convId == null) "Ficheiros no portátil" else "Ficheiros desta conversa") },
        text = {
            val o = open
            if (o != null) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                        FilledTonalButton(onClick = {
                            scope.launch { vm.laptopFileUrl(o.first, o.second, false)?.let { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) } }
                        }) { Text("Abrir no navegador") }
                        OutlinedButton(onClick = {
                            scope.launch { vm.laptopFileUrl(o.first, o.second, true)?.let { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) } }
                        }) { Text("Descarregar") }
                        OutlinedButton(onClick = { text?.let { clip.setText(AnnotatedString(it)) } }) { Text("Copiar") }
                    }
                    Box(Modifier.heightIn(max = 380.dp).verticalScroll(rememberScrollState())) {
                        SelectionContainer {
                            Text(text ?: "A abrir…", fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                        }
                    }
                }
            } else {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    when {
                        error != null -> Text(error!!, color = MaterialTheme.colorScheme.error)
                        groups == null -> Text("A procurar no portátil…")
                        groups!!.isEmpty() -> Text("Ainda não há ficheiros" + if (convId != null) " nesta conversa. Pede à IA para criar um (ex.: \"cria o ficheiro snake.html\")." else ".")
                        else -> groups!!.forEach { g ->
                            if (convId == null) Text(g.optString("titulo"), style = MaterialTheme.typography.titleSmall)
                            val fs = g.optJSONArray("ficheiros")
                            if (fs != null) for (i in 0 until fs.length()) {
                                val f = fs.getJSONObject(i)
                                TextButton(onClick = { open = g.optString("pasta") to f.optString("nome") }, modifier = Modifier.fillMaxWidth()) {
                                    Text(f.optString("nome") + "  ·  %.1f KB".format(f.optLong("tamanho") / 1024.0), modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { if (open != null) open = null else onClose() }) { Text(if (open != null) "Voltar" else "Fechar") } },
    )
}
