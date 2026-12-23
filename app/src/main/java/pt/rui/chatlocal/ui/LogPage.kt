package pt.rui.chatlocal.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pt.rui.chatlocal.AppLog

/** Definicoes › Registo e erros. */
@Composable
fun LogPage(vm: ChatViewModel) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var text by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(tick) {
        text = withContext(Dispatchers.IO) { AppLog.flush(); AppLog.text().lines().takeLast(150).joinToString("\n") }
    }
    Text(
        "A app regista o que ia fazendo, os erros, os bloqueios do ecrã e o motivo de cada vez que se fechou. Não guarda o texto das conversas, e as chaves e palavras-passe ficam tapadas.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    Button(enabled = !busy, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp), onClick = {
        busy = true
        scope.launch {
            runCatching { AppLog.share(ctx, withContext(Dispatchers.IO) { AppLog.export(ctx) }) }.onFailure { vm.toast("Não consegui preparar o registo: ${it.message}") }
            busy = false
        }
    }) { Text(if (busy) "A preparar…" else "Enviar registo") }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = { tick++ }) { Text("Atualizar") }
        OutlinedButton(onClick = { scope.launch { withContext(Dispatchers.IO) { AppLog.flush(); AppLog.clear() }; tick++ } }) { Text("Apagar registo") }
    }
    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth()) {
        SelectionContainer {
            Text(
                text?.ifBlank { "Ainda não há nada registado." } ?: "A ler…",
                fontFamily = FontFamily.Monospace, fontSize = 11.sp, lineHeight = 15.sp, softWrap = false,
                modifier = Modifier.horizontalScroll(rememberScrollState()).padding(12.dp),
            )
        }
    }
}

/** Ao abrir depois de a app se ter fechado sozinha: propoe enviar o registo (uma vez). */
@Composable
fun CrashNotice(vm: ChatViewModel) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var show by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) {
        withContext(Dispatchers.IO) { AppLog.flush() }
        delay(600)
        show = AppLog.lastCrash
    }
    val why = show ?: return
    fun close() { show = null; AppLog.lastCrash = null }
    AlertDialog(
        onDismissRequest = { close() },
        title = { Text("A app fechou-se da última vez") },
        text = { Text("Motivo: $why. Queres enviar o registo para se perceber o que aconteceu? Não leva o texto das conversas.") },
        confirmButton = {
            TextButton(onClick = {
                close()
                scope.launch { runCatching { AppLog.share(ctx, withContext(Dispatchers.IO) { AppLog.export(ctx) }) }.onFailure { vm.toast("Não consegui preparar o registo: ${it.message}") } }
            }) { Text("Enviar registo") }
        },
        dismissButton = { TextButton(onClick = { close() }) { Text("Agora não") } },
    )
}
