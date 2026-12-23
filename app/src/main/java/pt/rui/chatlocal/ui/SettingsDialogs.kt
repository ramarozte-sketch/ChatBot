@file:OptIn(ExperimentalMaterial3Api::class)

package pt.rui.chatlocal.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.QrCodeScanner
import androidx.compose.material.icons.filled.Dialpad
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import android.content.Intent
import android.net.Uri
import android.provider.Settings as AndroidSettings
import androidx.compose.ui.platform.LocalContext
import pt.rui.chatlocal.data.Connector
import pt.rui.chatlocal.data.Routine
import pt.rui.chatlocal.data.newId
import pt.rui.chatlocal.data.CLOUD_PREFIX
import pt.rui.chatlocal.data.AUTO_MODEL
import pt.rui.chatlocal.Backup
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import pt.rui.chatlocal.data.SavedPrompt
import pt.rui.chatlocal.data.ServerType
import pt.rui.chatlocal.data.ThemeMode
import java.util.Locale
@Composable
internal fun PromptDialog(prompt: SavedPrompt, onDismiss: () -> Unit, onSave: (SavedPrompt) -> Unit) {
    var title by remember { mutableStateOf(prompt.title) }
    var text by remember { mutableStateOf(prompt.text) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (prompt.title.isBlank()) "Novo prompt" else "Editar prompt") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = title, onValueChange = { title = it },
                    label = { Text("Nome curto") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = text, onValueChange = { text = it },
                    label = { Text("Texto") },
                    placeholder = { Text("Ex.: Revê este código Kotlin, encontra erros e devolve o ficheiro completo corrigido.") },
                    minLines = 4, maxLines = 10,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            TextButton(
                enabled = title.isNotBlank() && text.isNotBlank(),
                onClick = { onSave(prompt.copy(title = title.trim(), text = text.trim())) },
            ) { Text("Guardar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}

@Composable
internal fun ConnectorDialog(
    vm: ChatViewModel,
    connector: Connector,
    isNew: Boolean,
    onDismiss: () -> Unit,
    onSave: (Connector) -> Unit,
    onDelete: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf(connector.name) }
    var url by remember { mutableStateOf(connector.url) }
    var auth by remember { mutableStateOf(connector.auth) }
    var showAuth by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }
    var ok by remember { mutableStateOf(false) }
    var testing by remember { mutableStateOf(false) }
    val live = vm.ui.collectAsState().value.connectors.firstOrNull { it.id == connector.id } ?: connector
    val ctx = LocalContext.current
    fun current() = live.copy(name = name.trim().ifBlank { "Conector" }, url = url.trim(), auth = auth.trim())

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isNew) "Adicionar conector" else "Editar conector") },
        text = {
            Column(
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.verticalScroll(rememberScrollState()),
            ) {
                OutlinedTextField(
                    value = name, onValueChange = { name = it },
                    label = { Text("Nome") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = url, onValueChange = { url = it.trim() },
                    label = { Text("URL do servidor MCP") },
                    placeholder = { Text(if (connector.builtIn) "Automático: portátil, porta 8765" else "https://exemplo.com/mcp") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = auth, onValueChange = { auth = it },
                    label = { Text("Chave (opcional)") },
                    singleLine = true,
                    visualTransformation = if (showAuth) VisualTransformation.None else PasswordVisualTransformation(),
                    trailingIcon = {
                        IconButton(onClick = { showAuth = !showAuth }) {
                            Icon(if (showAuth) Icons.Filled.VisibilityOff else Icons.Filled.Visibility, contentDescription = null)
                        }
                    },
                    supportingText = { Text("Um token é enviado como \"Authorization: Bearer …\". Para outro cabeçalho escreve, por exemplo, \"X-API-Key: abc123\".") },
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    "Funciona com servidores MCP de transporte \"Streamable HTTP\" (o endereço costuma acabar em /mcp). Se o servidor pedir início de sessão (OAuth), usa o botão abaixo.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (!connector.builtIn) {
                    if (live.hasOAuth) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Sessão iniciada (OAuth)", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary, modifier = Modifier.weight(1f))
                            TextButton(onClick = { vm.signOutConnector(live.id) }) { Text("Terminar sessão") }
                        }
                    } else {
                        OutlinedButton(
                            enabled = url.isNotBlank(),
                            onClick = {
                                msg = "A preparar o início de sessão…"
                                ok = true
                                scope.launch {
                                    vm.beginOAuth(current())
                                        .onSuccess { link ->
                                            msg = "Inicia sessão no browser; depois voltas aqui automaticamente."
                                            runCatching {
                                                ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                                            }.onFailure { ok = false; msg = "Não consegui abrir o browser" }
                                        }
                                        .onFailure { ok = false; msg = "Falhou: ${it.message}" }
                                }
                            },
                        ) { Text("Iniciar sessão (OAuth)") }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedButton(
                        enabled = !testing && (url.isNotBlank() || connector.builtIn),
                        onClick = {
                            testing = true
                            msg = null
                            scope.launch {
                                vm.testConnector(current())
                                    .onSuccess { list ->
                                        ok = true
                                        msg = "Ligação OK · ${list.size} ferramenta(s): " + list.joinToString(", ") { it.title }.take(400)
                                    }
                                    .onFailure { ok = false; msg = "Falhou: ${it.message}" }
                                testing = false
                            }
                        },
                    ) { Text(if (testing) "A testar…" else "Testar") }
                    if (testing) {
                        Spacer(Modifier.width(10.dp))
                        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    }
                }
                msg?.let {
                    Text(
                        it,
                        style = MaterialTheme.typography.bodySmall,
                        color = if (ok) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                    )
                }
                if (!isNew && !connector.builtIn) {
                    TextButton(onClick = onDelete) { Text("Remover conector", color = MaterialTheme.colorScheme.error) }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = name.isNotBlank() && (url.isNotBlank() || connector.builtIn),
                onClick = { onSave(current()) },
            ) { Text("Guardar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}

internal val DIAS = listOf("S", "T", "Q", "Q", "S", "S", "D")

internal fun routineWhen(r: Routine): String {
    val dias = when {
        r.days.size == 7 || r.days.isEmpty() -> "todos os dias"
        r.days == setOf(1, 2, 3, 4, 5) -> "dias úteis"
        r.days == setOf(6, 7) -> "fins de semana"
        else -> r.days.sorted().joinToString(" ") { listOf("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[it - 1] }
    }
    return if (r.everyHours > 0) "De ${r.everyHours} em ${r.everyHours} h, $dias" else "%02d:%02d, %s".format(r.hour, r.minute, dias)
}

internal val ROUTINE_TEMPLATES = listOf(
    Routine(
        name = "Resumo da manhã", hour = 8, minute = 0, days = setOf(1, 2, 3, 4, 5),
        prompt = "Dá-me o resumo da manhã: a bateria e a autonomia do Tesla, se está a carregar, e quanto produziram os painéis solares ontem e hoje até agora.",
    ),
    Routine(
        name = "Alerta de bateria", hour = 21, minute = 30,
        prompt = "Vê o estado do Tesla. Se a bateria estiver abaixo de 30% e não estiver a carregar, avisa-me para o ligar ao carregador.",
        onlyImportant = true,
    ),
    Routine(
        name = "Carro destrancado", everyHours = 2, hour = 0,
        prompt = "Vê o estado do Tesla. Se estiver destrancado e parado (sem estar a conduzir), avisa-me.",
        onlyImportant = true,
    ),
    Routine(
        name = "Produção solar do dia", hour = 20, minute = 0,
        prompt = "Quanto produziram hoje os painéis solares? Diz o total do dia numa frase.",
    ),
)

@Composable
internal fun RoutineDialog(
    vm: ChatViewModel,
    routine: Routine,
    isNew: Boolean,
    onDismiss: () -> Unit,
    onSave: (Routine) -> Unit,
    onDelete: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf(routine.name) }
    var prompt by remember { mutableStateOf(routine.prompt) }
    var interval by remember { mutableStateOf(routine.everyHours > 0) }
    var hours by remember { mutableStateOf(routine.everyHours.coerceAtLeast(1).toString()) }
    var time by remember { mutableStateOf("%02d:%02d".format(routine.hour, routine.minute)) }
    var days by remember { mutableStateOf(routine.days) }
    var onlyImportant by remember { mutableStateOf(routine.onlyImportant) }
    var testMsg by remember { mutableStateOf<String?>(null) }
    var testing by remember { mutableStateOf(false) }
    fun build(): Routine? {
        val m = Regex("^(\\d{1,2})[:h.](\\d{2})$").matchEntire(time.trim())
        val h = m?.groupValues?.get(1)?.toIntOrNull()
        val mi = m?.groupValues?.get(2)?.toIntOrNull()
        if (!interval && (h == null || mi == null || h > 23 || mi > 59)) return null
        val every = if (interval) (hours.toIntOrNull() ?: 0).coerceIn(1, 24) else 0
        return routine.copy(
            name = name.trim().ifBlank { "Rotina" }, prompt = prompt.trim(),
            hour = h ?: routine.hour, minute = mi ?: routine.minute, everyHours = every,
            days = days, onlyImportant = onlyImportant,
        )
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isNew) "Nova rotina" else "Editar rotina") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.verticalScroll(rememberScrollState())) {
                OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Nome") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(
                    value = prompt, onValueChange = { prompt = it }, label = { Text("O que pedir") },
                    minLines = 3, modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = !interval, onClick = { interval = false }, label = { Text("A uma hora") })
                    FilterChip(selected = interval, onClick = { interval = true }, label = { Text("De X em X horas") })
                }
                if (interval) {
                    OutlinedTextField(
                        value = hours, onValueChange = { hours = it.filter(Char::isDigit).take(2) }, label = { Text("De quantas em quantas horas") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth(),
                    )
                } else {
                    OutlinedTextField(
                        value = time, onValueChange = { time = it.take(5) }, label = { Text("Hora (HH:MM)") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth(),
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    DIAS.forEachIndexed { i, d ->
                        val day = i + 1
                        FilterChip(
                            selected = day in days,
                            onClick = { days = if (day in days) days - day else days + day },
                            label = { Text(d) },
                        )
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Só avisar se for importante", style = MaterialTheme.typography.bodyMedium)
                        Text("Se a resposta for «OK», não aparece notificação.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(checked = onlyImportant, onCheckedChange = { onlyImportant = it })
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedButton(enabled = !testing && prompt.isNotBlank(), onClick = {
                        val r = build() ?: return@OutlinedButton
                        testing = true
                        testMsg = null
                        scope.launch {
                            testMsg = runCatching { vm.runRoutine(r) }.fold({ it }, { "Falhou: ${it.message}" })
                            testing = false
                        }
                    }) { Text(if (testing) "A correr…" else "Experimentar agora") }
                    if (testing) { Spacer(Modifier.width(10.dp)); CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) }
                }
                testMsg?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary) }
                if (!isNew) TextButton(onClick = onDelete) { Text("Apagar rotina", color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(enabled = prompt.isNotBlank() && build() != null, onClick = { build()?.let(onSave) }) { Text("Guardar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}

/** Ligar ao portatil com o codigo de 6 digitos do Painel IA Local. */
@Composable
internal fun PairDialog(vm: ChatViewModel, onDismiss: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var ip by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var searching by remember { mutableStateOf(true) }
    var msg by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        val found = vm.discoverLaptop()
        searching = false
        if (found != null) ip = found else msg = "Não encontrei o portátil automaticamente. Confirma que estás no Wi-Fi de casa e que o Painel mostra o código, ou escreve o IP do portátil."
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Ligar ao portátil") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (searching) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        Spacer(Modifier.width(10.dp))
                        Text("A procurar o portátil na rede de casa…")
                    }
                } else if (ip.isNotBlank() && msg == null) {
                    Text("Portátil encontrado em $ip", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
                }
                OutlinedTextField(
                    value = code, onValueChange = { code = it.filter(Char::isDigit).take(6) },
                    label = { Text("Código de 6 dígitos") },
                    supportingText = { Text("Está no Painel IA Local do portátil.") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    textStyle = MaterialTheme.typography.headlineSmall,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (!searching && (ip.isBlank() || msg != null)) {
                    OutlinedTextField(
                        value = ip, onValueChange = { ip = it.trim() },
                        label = { Text("IP do portátil (opcional)") }, placeholder = { Text("192.168.1.65") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                msg?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(enabled = !busy && code.length == 6 && ip.isNotBlank(), onClick = {
                busy = true
                msg = null
                scope.launch {
                    vm.pairWithCode(ip, code)
                        .onSuccess { r -> vm.toast(r); if (r.startsWith("Configurado")) onDone() else msg = r }
                        .onFailure { msg = it.message ?: "Falhou" }
                    busy = false
                }
            }) { Text(if (busy) "A ligar…" else "Ligar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}

@Composable
internal fun AccountDialog(vm: ChatViewModel, onDismiss: () -> Unit) {
    val scope = rememberCoroutineScope()
    var nome by remember { mutableStateOf("") }
    var senhaAtual by remember { mutableStateOf("") }
    var novaSenha by remember { mutableStateOf("") }
    var confirma by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }
    val mudaSenha = novaSenha.isNotBlank()
    val valido = senhaAtual.isNotBlank() && (nome.isNotBlank() || mudaSenha) &&
        (!mudaSenha || novaSenha == confirma)
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("Conta do chat") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Para alterar, confirma a palavra-passe atual. Deixa a nova em branco se só queres mudar o nome.", style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(
                    value = senhaAtual, onValueChange = { senhaAtual = it }, label = { Text("Palavra-passe atual") },
                    singleLine = true, visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = nome, onValueChange = { nome = it }, label = { Text("Novo nome (opcional)") },
                    singleLine = true, modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = novaSenha, onValueChange = { novaSenha = it }, label = { Text("Nova palavra-passe (opcional)") },
                                        singleLine = true, visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth(),
                )
                if (mudaSenha) {
                    OutlinedTextField(
                        value = confirma, onValueChange = { confirma = it }, label = { Text("Confirma a nova palavra-passe") },
                        singleLine = true, visualTransformation = PasswordVisualTransformation(),
                        isError = confirma.isNotEmpty() && confirma != novaSenha,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth(),
                    )
                }
                msg?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(enabled = !busy && valido, onClick = {
                busy = true
                msg = null
                scope.launch {
                    vm.changeChatAccount(senhaAtual, novaSenha.ifBlank { null }, nome.ifBlank { null })
                        .onSuccess { r -> vm.toast(r); onDismiss() }
                        .onFailure { msg = it.message ?: "Não consegui alterar" }
                    busy = false
                }
            }) { Text(if (busy) "A guardar…" else "Guardar") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("Cancelar") } },
    )
}
