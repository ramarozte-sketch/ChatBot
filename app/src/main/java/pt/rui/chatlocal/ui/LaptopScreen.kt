@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package pt.rui.chatlocal.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.outlined.Bedtime
import androidx.compose.material.icons.outlined.Article
import androidx.compose.material.icons.outlined.CleaningServices
import androidx.compose.material.icons.outlined.OpenInBrowser
import androidx.compose.material.icons.outlined.PowerSettingsNew
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Estado do portatil: servicos, placa grafica, acordar, dormir e reiniciar. */
@Composable
fun LaptopScreen(vm: ChatViewModel, st: UiState, onBack: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var info by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }
    var confirmSleep by remember { mutableStateOf(false) }
    var showLogs by remember { mutableStateOf(false) }
    var tick by remember { mutableStateOf(0) }
    var upd by remember { mutableStateOf<JSONObject?>(null) }
    var updError by remember { mutableStateOf<String?>(null) }
    var confirmUpdate by remember { mutableStateOf(false) }
    var updTick by remember { mutableStateOf(0) }
    var modelsInfo by remember { mutableStateOf<JSONObject?>(null) }
    var showModels by remember { mutableStateOf(false) }
    var showFiles by remember { mutableStateOf(false) }
    var showMonitor by remember { mutableStateOf(false) }
    var showDisk by remember { mutableStateOf(false) }
    var page by remember { mutableStateOf<Pair<String, String>?>(null) }

    suspend fun load() {
        loading = true
        vm.laptopStatus().onSuccess { info = it; error = null }.onFailure {
            if (it !is kotlinx.coroutines.CancellationException) error = it.message ?: it.toString()
        }
        loading = false
    }
    LaunchedEffect(tick) {
        while (true) {
            load()
            delay(15_000)
        }
    }
    // Versao do instalador: verifica ao abrir e, enquanto uma atualizacao corre, de 5 em 5 segundos
    // (o servidor reinicia durante a atualizacao, por isso as falhas passageiras sao normais)
    LaunchedEffect(updTick) {
        var primeira = true
        while (true) {
            vm.laptopUpdateInfo(force = primeira).onSuccess { upd = it; updError = null }.onFailure {
                if (it !is kotlinx.coroutines.CancellationException) updError = it.message ?: it.toString()
            }
            primeira = false
            val ativa = upd?.optBoolean("a_correr") == true || (upd?.optBoolean("disponivel") == true && (upd?.optJSONArray("linhas")?.length() ?: 0) > 0)
            delay(if (ativa) 5_000 else 60_000)
        }
    }
    fun act(a: String, s: String = "") {
        msg = "A enviar…"
        scope.launch {
            msg = vm.laptopAction(a, s).fold({ it }, { "Falhou: ${it.message}" })
            delay(4000)
            tick++
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Portátil") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar") } },
                actions = {
                    if (loading) CircularProgressIndicator(Modifier.size(20.dp).padding(end = 4.dp), strokeWidth = 2.dp)
                    IconButton(onClick = { tick++ }) { Icon(Icons.Filled.Refresh, "Atualizar") }
                },
            )
        },
    ) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            val i = info
            if (error != null) {
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Sem ligação ao portátil", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Pode estar desligado, a dormir ou sem o \"IA Local\" a correr. ($error)",
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }
            if (i != null && error == null) {
                Card {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Serviços", style = MaterialTheme.typography.titleMedium)
                        val sv = i.optJSONObject("servicos") ?: JSONObject()
                        sv.keys().forEach { k ->
                            val s = sv.getJSONObject(k)
                            val on = s.optBoolean("ativo")
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Box(Modifier.size(10.dp).clip(CircleShape).background(if (on) Color(0xFF2E7D32) else Color(0xFFC62828)))
                                Spacer(Modifier.width(10.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(s.optString("nome", k), style = MaterialTheme.typography.bodyLarge)
                                    Text(
                                        if (on) "A funcionar" else "Parado",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (s.optBoolean("pode_reiniciar")) {
                                    TextButton(onClick = { act("reiniciar", k) }) { Text(if (on) "Reiniciar" else "Iniciar") }
                                }
                            }
                        }
                    }
                }
                Card {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Máquina", style = MaterialTheme.typography.titleMedium)
                        i.optJSONObject("gpu")?.let { g ->
                            val used = g.optInt("memoria_mb")
                            val total = g.optInt("memoria_total_mb").coerceAtLeast(1)
                            Text("${g.optString("nome")} · ${g.optInt("uso_%")} % · ${g.optInt("temperatura_c")} °C", style = MaterialTheme.typography.bodyMedium)
                            LinearProgressIndicator(
                                progress = { used.toFloat() / total },
                                modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)),
                            )
                            Text("Memória da placa: $used / $total MB", style = MaterialTheme.typography.bodySmall)
                        }
                        val models = i.optJSONArray("modelos_carregados")
                        val names = if (models == null) "" else (0 until models.length()).joinToString(", ") { models.optString(it) }
                        Text("Modelos carregados: ${names.ifBlank { "nenhum" }}", style = MaterialTheme.typography.bodySmall)
                        if (i.has("cpu_%")) {
                            Text(
                                "CPU ${i.optDouble("cpu_%").toInt()} % · RAM ${i.optDouble("ram_gb")} / ${i.optDouble("ram_total_gb")} GB",
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        if (i.has("bateria_%")) {
                            Text(
                                "Bateria ${i.optInt("bateria_%")} %" + if (i.optBoolean("a_corrente")) " (à corrente)" else " (sem corrente)",
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                        if (i.has("ligado_ha_h")) Text("Ligado há ${i.optDouble("ligado_ha_h")} h", style = MaterialTheme.typography.bodySmall)
                        Text(
                            "Endereço público (Funnel): " + if (i.optBoolean("funnel")) "ativo" else "desligado",
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }

            if (error == null) i?.optJSONObject("energia")?.let { e ->
                Card {
                    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Modo de energia", style = MaterialTheme.typography.titleMedium)
                        val atual = e.optString("modo")
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            listOf("economico" to "Económico", "equilibrado" to "Equilibrado", "desempenho" to "Desempenho").forEach { (id, nome) ->
                                FilterChip(selected = atual == id, onClick = { act("energia", id) }, label = { Text(nome) })
                            }
                        }
                        val w = e.optInt("placa_w")
                        Text(
                            when {
                                !e.optBoolean("legion") -> "Só muda o modo do Windows. Para mudar também o do Legion (Fn+Q), corre o instalador no portátil e aceita o pedido de administrador."
                                atual.isBlank() -> "Está num modo personalizado do Legion."
                                atual == "economico" -> "Silencioso e gasta menos, mas as respostas e as imagens demoram mais."
                                atual == "desempenho" -> "Mais rápido a responder e a criar imagens. Faz mais ruído."
                                else -> "O portátil ajusta-se ao que está a fazer."
                            } + (if (w > 0) " Placa gráfica até $w W." else "") + (if (!e.optBoolean("a_corrente", true)) " O Desempenho só funciona com o carregador ligado." else ""),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            UpdateCard(upd, updError, onInstall = { confirmUpdate = true })
            Button(onClick = { showDisk = true }, modifier = Modifier.fillMaxWidth()) { Text("Espaço em disco (portátil e telemóvel)") }
            Button(onClick = { showMonitor = true }, modifier = Modifier.fillMaxWidth()) { Text("Monitor IA Local (recursos e velocidade dos modelos)") }
            Button(
                onClick = {
                    scope.launch {
                        vm.laptopFilesTabUrl()?.let { u -> runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(u))) } }
                            ?: run { msg = "Configura primeiro o portátil" }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Ficheiros gerados pela IA (Excel, Word, páginas…)") }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("Atividade" to "atividade", "Alterações" to "alteracoes", "Notas e listas" to "notas").forEach { (t, p) ->
                    OutlinedButton(onClick = { page = t to p }) { Text(t) }
                }
            }
            OutlinedButton(onClick = { showFiles = true }, modifier = Modifier.fillMaxWidth()) { Text("Ficheiros por conversa (lista na app)") }
            OutlinedButton(
                onClick = {
                    msg = "A ler os modelos do portátil…"
                    scope.launch {
                        vm.laptopModels().onSuccess { modelsInfo = it; showModels = true; msg = null }
                            .onFailure { msg = "Falhou: ${it.message}" }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Escolher modelos a instalar no portátil") }

            Text("Ações", style = MaterialTheme.typography.titleMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FilledTonalButton(onClick = {
                    msg = "A acordar…"
                    scope.launch {
                        msg = runCatching { vm.wakeLaptop() }.getOrElse { "Falhou: ${it.message}" }
                        delay(20_000)
                        tick++
                    }
                }) {
                    Icon(Icons.Outlined.PowerSettingsNew, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Acordar")
                }
                FilledTonalButton(enabled = error == null, onClick = { confirmSleep = true }) {
                    Icon(Icons.Outlined.Bedtime, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Pôr a dormir")
                }
                FilledTonalButton(enabled = error == null, onClick = { act("gpu") }) {
                    Icon(Icons.Outlined.CleaningServices, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Libertar a placa")
                }
                OutlinedButton(enabled = error == null, onClick = { showLogs = true }) {
                    Icon(Icons.Outlined.Article, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Registos")
                }
                OutlinedButton(onClick = {
                    scope.launch {
                        vm.laptopPanelUrl()?.let { u -> runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(u))) } }
                    }
                }) {
                    Icon(Icons.Outlined.OpenInBrowser, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Painel no browser")
                }
            }
            msg?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary) }
            Text(
                "Acordar só funciona na rede de casa e se a placa de rede do portátil o permitir (com cabo de rede é mais fiável; " +
                    "pelo Wi-Fi depende do modelo). " +
                    if (st.settings.laptopMacs.isBlank()) "Falta o endereço MAC: lê de novo o código QR do instalador." else "MAC: ${st.settings.laptopMacs}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }

    if (showLogs) LogsDialog(vm, onClose = { showLogs = false })
    if (showFiles) FilesDialog(vm, null) { showFiles = false }
    if (showMonitor) MonitorDialog(vm) { showMonitor = false }
    if (showDisk) DiskDialog(vm) { showDisk = false }
    page?.let { (t, p) -> LaptopPageDialog(vm, t, p) { page = null } }
    if (showModels) modelsInfo?.let { info ->
        ModelsDialog(
            info,
            onClose = { showModels = false },
            onInstall = { choice ->
                showModels = false
                msg = "A pedir ao portátil…"
                scope.launch {
                    msg = vm.laptopInstallModels(choice).fold({ it }, { "Falhou: ${it.message}" })
                    updTick++
                }
            },
        )
    }
    if (confirmUpdate) {
        AlertDialog(
            onDismissRequest = { confirmUpdate = false },
            title = { Text("Instalar a versão nova no portátil?") },
            text = {
                Text(
                    "O portátil descarrega o instalador mais recente e atualiza-se sozinho, sem janelas. Demora alguns minutos (mais se houver " +
                        "modelos novos para descarregar) e durante esse tempo o chat, as imagens e os conectores reiniciam e podem não responder. " +
                        "Os teus dados e modelos ficam. Se o Windows pedir permissão de administrador no portátil, a atualização espera até alguém aceitar.",
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmUpdate = false
                    msg = "A pedir ao portátil…"
                    scope.launch {
                        msg = vm.laptopAction("atualizar").fold({ it }, { "Falhou: ${it.message}" })
                        updTick++
                    }
                }) { Text("Instalar") }
            },
            dismissButton = { TextButton(onClick = { confirmUpdate = false }) { Text("Cancelar") } },
        )
    }
    if (confirmSleep) {
        AlertDialog(
            onDismissRequest = { confirmSleep = false },
            title = { Text("Pôr o portátil a dormir?") },
            text = { Text("Ligado à corrente: só desliga o ecrã e liberta a placa gráfica (a IA continua a responder). Na bateria: adormece, e o chat, as imagens e os conectores deixam de responder até o acordares.") },
            confirmButton = { TextButton(onClick = { confirmSleep = false; act("dormir") }) { Text("Pôr a dormir") } },
            dismissButton = { TextButton(onClick = { confirmSleep = false }) { Text("Cancelar") } },
        )
    }
}

private val LOG_NAMES = mapOf(
    "openwebui" to "Chat", "comfyui" to "Imagens", "conectores" to "Conectores", "ollama" to "Ollama", "instalador" to "Instalador",
)

/** Mostra os registos do portatil, para perceber e corrigir problemas. */
@Composable
private fun LogsDialog(vm: ChatViewModel, onClose: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var names by remember { mutableStateOf<List<String>>(emptyList()) }
    var sel by remember { mutableStateOf("openwebui") }
    var text by remember { mutableStateOf("A carregar…") }
    var errorsOnly by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        vm.laptopLogs().onSuccess { o ->
            val a = o.optJSONArray("registos")
            names = if (a == null) emptyList() else (0 until a.length()).map { a.getString(it) }
            if (sel !in names) names.firstOrNull()?.let { sel = it }
        }.onFailure { text = "Falhou: ${it.message}" }
    }
    LaunchedEffect(sel) {
        text = "A carregar…"
        text = vm.laptopLogs(sel, 400).fold(
            { it.optString("texto").ifBlank { it.optString("erro", "(vazio)") } },
            { "Falhou: ${it.message}" },
        )
    }
    val shown = if (!errorsOnly) text else text.lines()
        .filter { Regex("(?i)error|erro|exception|traceback|fail|falh|warn|denied|refused|parou").containsMatchIn(it) }
        .joinToString("\n").ifBlank { "Sem erros nas últimas linhas." }
    androidx.compose.ui.window.Dialog(
        onDismissRequest = onClose,
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().padding(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Registos do portátil", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                    TextButton(onClick = onClose) { Text("Fechar") }
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    names.forEach { n -> FilterChip(selected = n == sel, onClick = { sel = n }, label = { Text(LOG_NAMES[n] ?: n) }) }
                    FilterChip(selected = errorsOnly, onClick = { errorsOnly = !errorsOnly }, label = { Text("Só erros") })
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(onClick = {
                        scope.launch {
                            text = "A carregar…"
                            text = vm.laptopLogs(sel, 400).fold({ it.optString("texto") }, { "Falhou: ${it.message}" })
                        }
                    }) { Text("Atualizar") }
                    TextButton(onClick = {
                        val send = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_SUBJECT, "Registo ${LOG_NAMES[sel] ?: sel} da IA local")
                            putExtra(Intent.EXTRA_TEXT, shown.takeLast(60_000))
                        }
                        ctx.startActivity(Intent.createChooser(send, "Partilhar registo"))
                    }) { Text("Partilhar") }
                    TextButton(onClick = { vm.analyzeLog(LOG_NAMES[sel] ?: sel, shown); onClose() }) { Text("Analisar no chat") }
                }
                androidx.compose.foundation.text.selection.SelectionContainer(Modifier.weight(1f)) {
                    val vs = rememberScrollState()
                    LaunchedEffect(shown) { vs.scrollTo(vs.maxValue) }
                    Text(
                        shown,
                        style = MaterialTheme.typography.bodySmall.copy(fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace),
                        modifier = Modifier.fillMaxSize().verticalScroll(vs).horizontalScroll(rememberScrollState()),
                        softWrap = false,
                    )
                }
            }
        }
    }
}

@Composable
private fun UpdateCard(upd: JSONObject?, error: String?, onInstall: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Atualização do portátil", style = MaterialTheme.typography.titleMedium)
            when {
                upd == null -> Text(error ?: "A verificar…", style = MaterialTheme.typography.bodySmall)
                else -> {
                    val inst = upd.optString("instalada").ifBlank { "desconhecida" }
                    val nova = upd.optString("nova")
                    val running = upd.optBoolean("a_correr")
                    val disp = upd.optBoolean("disponivel")
                    Text("Instalada: $inst" + if (nova.isNotBlank()) " · Mais recente: $nova" else "", style = MaterialTheme.typography.bodyMedium)
                    upd.optString("erro").takeIf { it.isNotBlank() }?.let {
                        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                    }
                    val lines = upd.optJSONArray("linhas")
                    if (running || (disp && lines != null && lines.length() > 0)) {
                        if (running) LinearProgressIndicator(Modifier.fillMaxWidth())
                        if (lines != null) for (i in maxOf(0, lines.length() - 5) until lines.length()) {
                            val l = lines.optString(i)
                            val tipo = l.substringBefore('|')
                            Text(
                                l.substringAfter('|'),
                                style = MaterialTheme.typography.bodySmall,
                                color = if (tipo == "FALHA") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    when {
                        running -> Text("A instalar no portátil… podes fechar a app.", style = MaterialTheme.typography.bodySmall)
                        disp -> FilledTonalButton(onClick = onInstall) { Text("Instalar versão $nova") }
                        nova.isNotBlank() -> Text("Está atualizado.", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }
    }
}

@Composable
private fun ModelsDialog(info: JSONObject, onClose: () -> Unit, onInstall: (JSONObject) -> Unit) {
    val cat = info.optJSONArray("catalogo") ?: org.json.JSONArray()
    val items = (0 until cat.length()).map { cat.getJSONObject(it) }
    val installed = (info.optJSONArray("instalados") ?: org.json.JSONArray()).let { a -> (0 until a.length()).map { a.optString(it) } }.toSet()
    fun has(tag: String) = tag in installed || installed.any { it.removeSuffix(":latest") == tag }
    var grande by remember { mutableStateOf(info.optString("grande").ifBlank { items.firstOrNull { has(it.optString("tag")) }?.optString("tag").orEmpty() }) }
    var rapido by remember { mutableStateOf(info.optString("rapido").ifBlank { items.lastOrNull { has(it.optString("tag")) }?.optString("tag").orEmpty() }) }
    val wanted = remember {
        mutableStateListOf<String>().apply {
            addAll(items.map { it.optString("tag") }.filter { has(it) })
            if (grande.isNotBlank() && grande !in this) add(grande)
            if (rapido.isNotBlank() && rapido !in this) add(rapido)
        }
    }
    var ctx by remember { mutableStateOf(info.optInt("contexto", 0)) }
    val newGb = items.filter { it.optString("tag") in wanted && !has(it.optString("tag")) }.sumOf { it.optDouble("gb") }
    val free = info.optDouble("disco_livre_gb", 0.0)
    val toRemove = items.map { it.optString("tag") }.filter { has(it) && it !in wanted }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Modelos do portátil") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Marca os que queres ter. Toca em Principal/Rápido para escolher qual o chat usa.", style = MaterialTheme.typography.bodySmall)
                items.forEach { m ->
                    val tag = m.optString("tag")
                    Column {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(
                                checked = tag in wanted,
                                onCheckedChange = { on ->
                                    if (on) wanted.add(tag) else { wanted.remove(tag); if (grande == tag) grande = ""; if (rapido == tag) rapido = "" }
                                },
                            )
                            Column(Modifier.weight(1f)) {
                                Text(tag, style = MaterialTheme.typography.bodyMedium)
                                Text(
                                    "${m.optDouble("gb")} GB" + if (has(tag)) " · instalado" else "",
                                    style = MaterialTheme.typography.labelSmall,
                                )
                            }
                        }
                        if (tag in wanted) Row(Modifier.padding(start = 40.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(selected = grande == tag, onClick = { grande = tag }, label = { Text("Principal") })
                            FilterChip(selected = rapido == tag, onClick = { rapido = tag }, label = { Text("Rápido") })
                        }
                    }
                }
                HorizontalDivider()
                Text("Memória da conversa (contexto)", style = MaterialTheme.typography.titleSmall)
                Text(
                    "Um token é um pedaço de texto, cerca de ¾ de uma palavra: 16k tokens são uns 12 mil palavras (≈ 25 páginas). " +
                        "Mais contexto deixa a IA lembrar-se de conversas e ficheiros maiores, mas usa mais memória e fica mais lenta.",
                    style = MaterialTheme.typography.bodySmall,
                )
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(8192, 16384, 32768, 65536, 131072).forEach { v ->
                        FilterChip(selected = ctx == v, onClick = { ctx = v }, label = { Text("${v / 1024}k") })
                    }
                }
                Text(
                    "A descarregar: %.1f GB · livre no portátil: %.0f GB".format(newGb, free),
                    style = MaterialTheme.typography.bodySmall,
                    color = if (newGb > free - 5) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
                )
                if (toRemove.isNotEmpty()) Text("Vão ser removidos: ${toRemove.joinToString()}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                if (!info.optBoolean("tem_respostas")) Text("Nunca correste o instalador neste portátil com a janela; as outras opções ficam por defeito.", style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            TextButton(
                enabled = grande.isNotBlank() && rapido.isNotBlank() && newGb <= free,
                onClick = {
                    onInstall(
                        JSONObject()
                            .put("grande", grande).put("rapido", rapido).put("contexto", ctx)
                            .put("extras", org.json.JSONArray(wanted.filter { it != grande && it != rapido }))
                            .put("remover", org.json.JSONArray(toRemove)),
                    )
                },
            ) { Text("Instalar no portátil") }
        },
        dismissButton = { TextButton(onClick = onClose) { Text("Cancelar") } },
    )
}
