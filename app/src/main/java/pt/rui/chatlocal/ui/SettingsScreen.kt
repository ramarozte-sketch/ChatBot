@file:OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.ExperimentalFoundationApi::class)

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
import androidx.compose.foundation.LocalOverscrollConfiguration
import androidx.compose.foundation.clickable
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.BugReport
import androidx.compose.material.icons.outlined.Cloud
import androidx.compose.material.icons.outlined.Extension
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Laptop
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.Save
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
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
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.ThemeMode
import java.util.Locale

/** As definicoes a serem alteradas. Guardam-se ao sair de cada pagina ou da app; nao ha botao "Guardar". */
@Stable
internal class Draft(private val vm: ChatViewModel) {
    private var base = vm.ui.value.settings
    var s by mutableStateOf(base)

    fun commit() {
        val n = s
        val old = vm.ui.value.settings
        if (n == base) return
        // Sem endereco nem nuvem a app deixava de funcionar: nao guarda enquanto estiver a meio
        if (n.baseUrl.isBlank() && !n.hasCloud && old.isConfigured) return
        val link = n.baseUrl != old.baseUrl || n.remoteUrl != old.remoteUrl || n.apiKey != old.apiKey || n.serverType != old.serverType ||
            n.cloudUrl != old.cloudUrl || n.cloudKey != old.cloudKey || n.cloudModel != old.cloudModel
        vm.saveSettings(n, refresh = link)
        base = n
    }

    /** As definicoes mudaram noutro lado (ex.: a app encontrou o portatil noutro endereco). */
    fun external(n: Settings) { if (s == base || s == n) { s = n; base = n } }
    fun reload() { base = vm.ui.value.settings; s = base }
}

private class Page(val id: String, val title: String, val icon: ImageVector, val summary: (Settings, UiState) -> String)

private val PAGES = listOf(
    "Ligação" to listOf(
        Page("portatil", "Portátil", Icons.Outlined.Laptop) { s, st -> if (!s.isConfigured) "Por configurar" else if (st.modelsError != null) "Sem ligação" else if (st.models.isEmpty()) "Código QR, endereços e sincronização" else "Ligado" + (st.connection?.let { " · $it" } ?: "") },
        Page("nuvem", "Modelo na nuvem", Icons.Outlined.Cloud) { s, _ -> if (s.hasCloud) s.cloudModel else "Opcional, para quando o portátil está desligado" },
    ),
    "Assistente" to listOf(
        Page("modelo", "Modelo e respostas", Icons.Outlined.AutoAwesome) { s, _ -> s.defaultModel.ifBlank { "Modelo, raciocínio, web e sugestões" }.let { if (it == AUTO_MODEL) "Automático" else it } },
        Page("memoria", "Memória e instruções", Icons.Outlined.Psychology) { s, st -> (if (s.memoryEnabled) "${st.memory.size} memória(s)" else "Memória desligada") + " · ${st.prompts.size} prompt(s)" },
        Page("conectores", "Conectores", Icons.Outlined.Extension) { s, _ -> if (s.connectorsEnabled) "Agenda, casa, carro, e-mail, GitHub…" else "Desligados" },
        Page("rotinas", "Rotinas", Icons.Outlined.Schedule) { _, st -> if (st.routines.isEmpty()) "Pedidos que a app faz sozinha" else "${st.routines.count { it.enabled }} de ${st.routines.size} ligada(s)" },
        Page("imagens", "Imagens", Icons.Outlined.Image) { s, _ -> if (s.imagesInChat) "Ligadas no chat" else "Só no ecrã Imagens" },
        Page("voz", "Voz e assistente", Icons.Outlined.Mic) { _, _ -> "Ditado, leitura e tecla lateral" },
    ),
    "App" to listOf(
        Page("aspeto", "Aspeto e notificações", Icons.Outlined.Palette) { s, _ -> "Tema " + when (s.theme) { ThemeMode.SYSTEM -> "do sistema"; ThemeMode.LIGHT -> "claro"; ThemeMode.DARK -> "escuro" } },
        Page("seguranca", "Segurança", Icons.Outlined.Lock) { s, _ -> if (s.lockApp) "App bloqueada com biometria" else "Bloqueio desligado" },
        Page("registo", "Registo e erros", Icons.Outlined.BugReport) { _, _ -> pt.rui.chatlocal.AppLog.lastCrash?.let { "Fechou-se: $it" } ?: "Para perceber falhas e bloqueios" },
        Page("copia", "Cópia de segurança", Icons.Outlined.Save) { _, _ -> "Exportar e importar tudo" },
    ),
)

/**
 * Lista de paginas; cada uma so e criada quando se abre. Antes era tudo um unico ecra: cada letra ou
 * interruptor obrigava a refazer as vinte seccoes.
 */
@Composable
fun SettingsScreen(vm: ChatViewModel, st: UiState, onBack: () -> Unit) {
    val d = remember { Draft(vm) }
    var page by rememberSaveable { mutableStateOf(if (st.settings.isConfigured || st.settings.hasCloud) "" else "portatil") }
    LaunchedEffect(page) { pt.rui.chatlocal.AppLog.screen("definições" + if (page.isBlank()) "" else " › $page") }
    LaunchedEffect(st.settings) { d.external(st.settings) }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { d.commit() }
    fun back() {
        d.commit()
        if (page.isBlank()) onBack() else page = ""
    }
    androidx.activity.compose.BackHandler { back() }
    val list = androidx.compose.foundation.lazy.rememberLazyListState()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(PAGES.flatMap { it.second }.firstOrNull { it.id == page }?.title ?: "Definições") },
                navigationIcon = {
                    IconButton(onClick = { back() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar") }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        // Sem o efeito de esticar nas pontas: em listas curtas era ele que gastava quase todo o tempo ao deslizar
        CompositionLocalProvider(LocalOverscrollConfiguration provides null) { if (page.isBlank()) {
            LazyColumn(Modifier.padding(pad).fillMaxSize(), state = list, contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp)) {
                items(PAGES, key = { it.first }) { (group, pages) -> Group(group, pages, d.s, st) { page = it } }
            }
        } else key(page) {
            Column(
                Modifier.padding(pad).fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                when (page) {
                    "portatil" -> LaptopPage(d, vm, onBack)
                    "nuvem" -> CloudPage(d, vm)
                    "modelo" -> ModelPage(d, vm, st)
                    "memoria" -> MemoryPage(d, vm, st)
                    "conectores" -> ConnectorsPage(d, vm, st)
                    "rotinas" -> RoutinesPage(vm, st)
                    "imagens" -> ImagesPage(d, vm)
                    "voz" -> VoicePage(d, vm)
                    "aspeto" -> LookPage(d)
                    "seguranca" -> SecurityPage(d, vm)
                    "copia" -> BackupPage(d)
                    "registo" -> LogPage(vm)
                }
                Spacer(Modifier.height(24.dp))
            }
        } }
    }
}

@Composable
private fun Group(name: String, pages: List<Page>, s: Settings, st: UiState, open: (String) -> Unit) {
    Column {
        Text(name, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(start = 4.dp, top = 10.dp, bottom = 6.dp))
        Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceContainer) {
            Column {
                pages.forEachIndexed { i, p ->
                    if (i > 0) HorizontalDivider(Modifier.padding(start = 56.dp), color = MaterialTheme.colorScheme.outlineVariant)
                    Row(
                        Modifier.fillMaxWidth().clickable { open(p.id) }.padding(horizontal = 16.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(p.icon, null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(24.dp))
                        Column(Modifier.weight(1f).padding(horizontal = 16.dp)) {
                            Text(p.title, style = MaterialTheme.typography.bodyLarge)
                            Text(p.summary(s, st), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(20.dp))
                    }
                }
            }
        }
    }
}

/** Opcoes que quase nunca se mexem: fechadas ate se tocar. */
@Composable
private fun Expandable(title: String, initial: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    var open by rememberSaveable(title) { mutableStateOf(initial) }
    Row(Modifier.fillMaxWidth().clickable { open = !open }.padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.primary, modifier = Modifier.weight(1f))
        Icon(if (open) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore, contentDescription = if (open) "Fechar" else "Abrir", tint = MaterialTheme.colorScheme.primary)
    }
    if (open) Column(verticalArrangement = Arrangement.spacedBy(14.dp), content = content)
}

@Composable
private fun LaptopPage(d: Draft, vm: ChatViewModel, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    var showKey by remember { mutableStateOf(false) }
    var testing by remember { mutableStateOf(false) }
    var testMsg by remember { mutableStateOf<String?>(null) }
    var testOk by remember { mutableStateOf(false) }
    var remoteMsg by remember { mutableStateOf<String?>(null) }
    var pairDialog by remember { mutableStateOf(false) }
    var accountDialog by remember { mutableStateOf(false) }

    Button(
        onClick = {
            scanQr(
                ctx,
                onResult = { raw ->
                    val msg = vm.importConfig(raw)
                    vm.toast(msg)
                    if (msg.startsWith("Configurado")) {
                        d.reload()
                        onBack()
                    }
                },
                onError = { vm.toast(it) },
            )
        },
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Icon(Icons.Filled.QrCodeScanner, null, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(8.dp))
        Text("Ler código QR do portátil")
    }
    OutlinedButton(onClick = { accountDialog = true }, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
        Icon(Icons.Filled.Person, null, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(8.dp))
        Text("Conta do chat (nome e palavra-passe)")
    }
    OutlinedButton(onClick = { pairDialog = true }, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
        Icon(Icons.Filled.Dialpad, null, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(8.dp))
        Text("Ligar ao portátil com código")
    }
    Hint("Lê a imagem \"Ligar telemovel.png\" do portátil, ou abre o \"Painel IA Local\" no portátil e escreve aqui o código de 6 dígitos (na rede de casa). Fica tudo configurado: endereços de casa e de fora, chave, modelos e conectores.")
    SwitchRow(
        "Sincronizar com o portátil",
        "As mesmas conversas e a mesma memória nos dois lados: começas num e continuas no outro. Se escreveres nos dois ao mesmo tempo, ficam as duas partes.",
        d.s.syncOpenWebUI,
    ) { d.s = d.s.copy(syncOpenWebUI = it) }
    Expandable("Endereços e chave", initial = !vm.ui.value.settings.isConfigured) {
        Hint("Liga a app ao \"IA Local\" no teu portátil. O telemóvel tem de estar no mesmo Wi-Fi.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = d.s.serverType == ServerType.OPEN_WEBUI,
                onClick = { d.s = d.s.copy(serverType = ServerType.OPEN_WEBUI) },
                label = { Text("Open WebUI (recomendado)") },
            )
            FilterChip(
                selected = d.s.serverType == ServerType.OLLAMA,
                onClick = { d.s = d.s.copy(serverType = ServerType.OLLAMA) },
                label = { Text("Ollama direto") },
            )
        }
        OutlinedTextField(
            value = d.s.baseUrl,
            onValueChange = { d.s = d.s.copy(baseUrl = it.trim()) },
            label = { Text("Endereço") },
            placeholder = { Text(if (d.s.serverType == ServerType.OLLAMA) "http://192.168.1.50:11434" else "http://192.168.1.50:8080") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth(),
        )
        if (d.s.serverType == ServerType.OPEN_WEBUI) {
            OutlinedTextField(
                value = d.s.apiKey,
                onValueChange = { d.s = d.s.copy(apiKey = it.trim()) },
                label = { Text("Chave API") },
                singleLine = true,
                visualTransformation = if (showKey) VisualTransformation.None else PasswordVisualTransformation(),
                trailingIcon = {
                    IconButton(onClick = { showKey = !showKey }) {
                        Icon(if (showKey) Icons.Filled.VisibilityOff else Icons.Filled.Visibility, contentDescription = null)
                    }
                },
                supportingText = { Text("No Open WebUI: foto de perfil › Definições › Conta › Chaves API › Criar nova chave.") },
                modifier = Modifier.fillMaxWidth(),
            )
        } else {
            Hint("O Ollama direto não tem palavra-passe: só funciona se o portátil aceitar ligações da rede (OLLAMA_HOST=0.0.0.0). O Open WebUI é mais seguro.")
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedButton(
                enabled = d.s.baseUrl.isNotBlank() && !testing,
                onClick = {
                    testing = true; testMsg = null
                    scope.launch {
                        val r = vm.testConnection(d.s)
                        testing = false
                        r.onSuccess {
                            testOk = true
                            testMsg = "Ligação OK · ${it.size} modelo(s) disponível(eis)"
                            if (d.s.defaultModel.isBlank() || d.s.defaultModel !in it) {
                                d.s = d.s.copy(defaultModel = it.firstOrNull { m -> m.startsWith("qwen3.6") } ?: it.firstOrNull().orEmpty())
                            }
                        }.onFailure {
                            testOk = false
                            testMsg = "Falhou: ${it.message ?: it}"
                        }
                    }
                },
            ) { Text(if (testing) "A testar…" else "Testar ligação") }
            if (testing) {
                Spacer(Modifier.width(12.dp))
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
            }
        }
        testMsg?.let {
            Text(
                it,
                style = MaterialTheme.typography.bodySmall,
                color = if (testOk) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
            )
        }
        Section("Fora de casa")
        Hint("Endereço do portátil quando não estás no Wi-Fi de casa (ex.: o IP do Tailscale, http://100.x.y.z:8080). A app escolhe sozinha o que funcionar.")
        OutlinedTextField(
            value = d.s.remoteUrl,
            onValueChange = { d.s = d.s.copy(remoteUrl = it.trim()) },
            label = { Text("Endereço fora de casa") },
            placeholder = { Text("http://100.64.0.10:8080") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedButton(
            enabled = d.s.remoteUrl.isNotBlank(),
            onClick = {
                remoteMsg = "A testar…"
                scope.launch {
                    remoteMsg = vm.testConnection(d.s, remote = true).fold(
                        { "Ligação OK · ${it.size} modelo(s)" }, { "Falhou: ${it.message}" },
                    )
                }
            },
        ) { Text("Testar endereço de fora") }
        remoteMsg?.let { Hint(it) }
    }
    Expandable("Acordar o portátil") {
        Hint("Preenchido pelo código QR do instalador. Serve para o botão «Acordar» (no menu › Portátil) e para o comando «acorda o portátil».")
        OutlinedTextField(
            value = d.s.laptopMacs, onValueChange = { d.s = d.s.copy(laptopMacs = it) },
            label = { Text("Endereço(s) MAC") }, placeholder = { Text("AA:BB:CC:DD:EE:FF") },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = d.s.laptopBroadcast, onValueChange = { d.s = d.s.copy(laptopBroadcast = it.trim()) },
            label = { Text("Endereço de difusão da rede (opcional)") }, placeholder = { Text("192.168.1.255") },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
        )
    }

    if (accountDialog) AccountDialog(vm, onDismiss = { accountDialog = false })
    if (pairDialog) PairDialog(vm, onDismiss = { pairDialog = false }, onDone = { pairDialog = false; d.reload(); onBack() })
}

@Composable
private fun CloudPage(d: Draft, vm: ChatViewModel) {
    val scope = rememberCoroutineScope()
    var cloudMsg by remember { mutableStateOf<String?>(null) }
    var cloudModels by remember { mutableStateOf<List<String>>(emptyList()) }
    var cloudMenu by remember { mutableStateOf(false) }

    Hint("Opcional. Um serviço compatível com a API da OpenAI (ex.: DeepSeek ou OpenRouter), pago por uso. Aparece no seletor de modelos com ☁ e no botão de nuvem de cada resposta.")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(
            selected = d.s.cloudUrl.contains("deepseek"),
            onClick = { d.s = d.s.copy(cloudUrl = "https://api.deepseek.com", cloudModel = d.s.cloudModel.ifBlank { "deepseek-chat" }) },
            label = { Text("DeepSeek") },
        )
        FilterChip(
            selected = d.s.cloudUrl.contains("openrouter"),
            onClick = { d.s = d.s.copy(cloudUrl = "https://openrouter.ai/api/v1") },
            label = { Text("OpenRouter (tem modelos grátis)") },
        )
    }
    OutlinedTextField(
        value = d.s.cloudUrl, onValueChange = { d.s = d.s.copy(cloudUrl = it.trim()) },
        label = { Text("Endereço da API") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
    )
    OutlinedTextField(
        value = d.s.cloudKey, onValueChange = { d.s = d.s.copy(cloudKey = it.trim()) },
        label = { Text("Chave API") }, singleLine = true,
        visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
    )
    ExposedDropdownMenuBox(expanded = cloudMenu, onExpandedChange = { cloudMenu = it }) {
        OutlinedTextField(
            value = d.s.cloudModel,
            onValueChange = { d.s = d.s.copy(cloudModel = it.trim()) },
            label = { Text("Modelo") },
            singleLine = true,
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = cloudMenu) },
            modifier = Modifier.menuAnchor().fillMaxWidth(),
        )
        ExposedDropdownMenu(expanded = cloudMenu && cloudModels.isNotEmpty(), onDismissRequest = { cloudMenu = false }) {
            cloudModels.sortedBy { if (it.endsWith(":free")) 0 else 1 }.take(120).forEach { m ->
                DropdownMenuItem(text = { Text(m) }, onClick = { d.s = d.s.copy(cloudModel = m); cloudMenu = false })
            }
        }
    }
    OutlinedButton(
        enabled = d.s.cloudUrl.isNotBlank(),
        onClick = {
            cloudMsg = "A testar…"
            scope.launch {
                vm.testCloud(d.s).onSuccess {
                    cloudModels = it
                    cloudMsg = "Ligação OK · ${it.size} modelo(s). Escolhe um na lista."
                }.onFailure { cloudMsg = "Falhou: ${it.message}" }
            }
        },
    ) { Text("Testar e listar modelos") }
    cloudMsg?.let { Hint(it) }
    Hint("No OpenRouter, cria uma conta grátis em openrouter.ai › Keys, cola a chave e escolhe um modelo que acabe em «:free» (gratuito, com limites diários).")
    SwitchRow(
        "Usar a nuvem quando o portátil não responder",
        "Se o portátil estiver desligado ou longe, a resposta vem do modelo da nuvem (avisa quando acontece).",
        d.s.cloudFallback,
    ) { d.s = d.s.copy(cloudFallback = it) }
}

@Composable
private fun ModelPage(d: Draft, vm: ChatViewModel, st: UiState) {
    val pt = Locale.forLanguageTag("pt-PT")
    var modelMenu by remember { mutableStateOf(false) }
    var fastMenu by remember { mutableStateOf(false) }
    val models = st.models

    ExposedDropdownMenuBox(expanded = modelMenu, onExpandedChange = { modelMenu = it }) {
        OutlinedTextField(
            value = d.s.defaultModel,
            onValueChange = { d.s = d.s.copy(defaultModel = it) },
            label = { Text("Modelo por defeito") },
            singleLine = true,
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = modelMenu) },
            modifier = Modifier.menuAnchor().fillMaxWidth(),
        )
        ExposedDropdownMenu(expanded = modelMenu && models.isNotEmpty(), onDismissRequest = { modelMenu = false }) {
            models.forEach { m ->
                DropdownMenuItem(text = { Text(m) }, onClick = { d.s = d.s.copy(defaultModel = m); modelMenu = false })
            }
        }
    }
    Text(
        "Criatividade: " + String.format(pt, "%.1f", d.s.temperature) + "  (baixo = mais preciso, bom para código)",
        style = MaterialTheme.typography.bodyMedium,
    )
    Slider(
        value = d.s.temperature,
        onValueChange = { d.s = d.s.copy(temperature = (it * 10).toInt() / 10f) },
        valueRange = 0f..1.5f,
    )
    SwitchRow(
        title = "Raciocínio alargado",
        subtitle = "O modelo pensa antes de responder. Desliga para respostas mais rápidas.",
        checked = d.s.thinking,
        onChange = { d.s = d.s.copy(thinking = it) },
    )
    ExposedDropdownMenuBox(expanded = fastMenu, onExpandedChange = { fastMenu = it }) {
        OutlinedTextField(
            value = d.s.fastModel.ifBlank { "Automático (" + (vm.fastModelName() ?: "o mais pequeno") + ")" },
            onValueChange = {},
            readOnly = true,
            label = { Text("Modelo rápido") },
            supportingText = { Text("Usado nos títulos, sugestões, rotinas, imagens e no modo ✦ Automático para perguntas simples.") },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = fastMenu) },
            modifier = Modifier.menuAnchor().fillMaxWidth(),
        )
        ExposedDropdownMenu(expanded = fastMenu, onDismissRequest = { fastMenu = false }) {
            DropdownMenuItem(text = { Text("Automático") }, onClick = { d.s = d.s.copy(fastModel = ""); fastMenu = false })
            models.filter { !it.startsWith(CLOUD_PREFIX) && it != AUTO_MODEL }.forEach { m ->
                DropdownMenuItem(text = { Text(m) }, onClick = { d.s = d.s.copy(fastModel = m); fastMenu = false })
            }
        }
    }
    Hint("No seletor de modelos do chat, «✦ Automático» escolhe sozinho: o rápido para conversa, o grande para código, erros e análises. No botão de opções do chat tens também os perfis (Programação, Rápido, Carro).")
    Section("Respostas")
    SwitchRow("Títulos automáticos", "O modelo dá um título curto a cada conversa nova.", d.s.autoTitles) { d.s = d.s.copy(autoTitles = it) }
    SwitchRow("Sugestões de melhoria", "No fim de cada resposta aparecem 3 melhorias; toca numa para a pedir.", d.s.followups) { d.s = d.s.copy(followups = it) }
    Section("Web")
    SwitchRow(
        title = "Pesquisa na web",
        subtitle = "Pesquisa no DuckDuckGo antes de responder e mostra as fontes. Também podes ligar e desligar no botão de opções.",
        checked = d.s.webSearch,
        onChange = { d.s = d.s.copy(webSearch = it) },
    )
    SwitchRow(
        title = "Ler links automaticamente",
        subtitle = "Quando colas um link numa mensagem, a app abre a página e envia o conteúdo ao modelo.",
        checked = d.s.autoReadLinks,
        onChange = { d.s = d.s.copy(autoReadLinks = it) },
    )
}

@Composable
private fun MemoryPage(d: Draft, vm: ChatViewModel, st: UiState) {
    var newMemory by remember { mutableStateOf("") }
    var promptEdit by remember { mutableStateOf<SavedPrompt?>(null) }

    SwitchRow(
        title = "Usar memória",
        subtitle = "O modelo recebe estes factos em todas as conversas, aqui e no portátil. Diz \"lembra-te que…\" no chat para acrescentar.",
        checked = d.s.memoryEnabled,
        onChange = { d.s = d.s.copy(memoryEnabled = it) },
    )
    if (st.memory.isEmpty()) Hint("Ainda não há nada na memória.")
    st.memory.forEachIndexed { i, m ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("• $m", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            IconButton(onClick = { vm.removeMemory(i) }) {
                Icon(Icons.Outlined.Delete, contentDescription = "Apagar", modifier = Modifier.size(18.dp))
            }
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        OutlinedTextField(
            value = newMemory,
            onValueChange = { newMemory = it },
            placeholder = { Text("Ex.: As minhas apps compilam no GitHub Actions") },
            singleLine = true,
            modifier = Modifier.weight(1f),
        )
        IconButton(
            enabled = newMemory.isNotBlank(),
            onClick = { vm.addMemory(newMemory); newMemory = "" },
        ) { Icon(Icons.Filled.Add, contentDescription = "Acrescentar") }
    }
    Section("Instruções personalizadas")
    OutlinedTextField(
        value = d.s.globalInstructions,
        onValueChange = { d.s = d.s.copy(globalInstructions = it) },
        placeholder = { Text("Ex.: Chamo-me Rui. Faço apps Android em Kotlin compiladas no GitHub Actions. Prefiro respostas curtas.") },
        minLines = 4,
        maxLines = 10,
        modifier = Modifier.fillMaxWidth(),
    )
    Hint("Aplicam-se a todas as conversas. Para instruções de um projeto específico, cria um Projeto no menu lateral.")
    Section("Prompts guardados")
    Hint("Textos que usas muitas vezes. No chat, escreve / para os escolher.")
    st.prompts.forEach { p ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(p.title, style = MaterialTheme.typography.bodyMedium)
                Text(
                    p.text,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            IconButton(onClick = { promptEdit = p }) {
                Icon(Icons.Outlined.Edit, contentDescription = "Editar", modifier = Modifier.size(18.dp))
            }
            IconButton(onClick = { vm.deletePrompt(p.id) }) {
                Icon(Icons.Outlined.Delete, contentDescription = "Apagar", modifier = Modifier.size(18.dp))
            }
        }
    }
    OutlinedButton(onClick = { promptEdit = SavedPrompt(title = "", text = "") }) {
        Icon(Icons.Filled.Add, null, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(6.dp))
        Text("Novo prompt")
    }
    promptEdit?.let { p ->
        PromptDialog(prompt = p, onDismiss = { promptEdit = null }, onSave = { vm.savePrompt(it); promptEdit = null })
    }
}

@Composable
private fun ConnectorsPage(d: Draft, vm: ChatViewModel, st: UiState) {
    var connectorEdit by remember { mutableStateOf<Connector?>(null) }

    Hint("O que a IA pode ver e fazer por ti. Liga só o que usas: com menos conectores as respostas são mais rápidas.")
    SwitchRow("Usar conectores", "Também podes ligar e desligar no botão de opções do chat.", d.s.connectorsEnabled) { d.s = d.s.copy(connectorsEnabled = it) }
    SwitchRow("Pedir confirmação para ações", "Cada ação que muda alguma coisa (carro, casa, ficheiros) pede o teu OK. Desligado, são aceites sem perguntar.", d.s.confirmActions) { d.s = d.s.copy(confirmActions = it) }
    SwitchRow(
        "Comandos rápidos",
        "«Tranca o carro», «liga a TV», «produção solar» ou «acorda o portátil» vão direto, sem esperar pelo modelo.",
        d.s.quickCommands,
    ) { d.s = d.s.copy(quickCommands = it) }
    PhoneConnectors(d.s) { f -> d.s = f(d.s); vm.updateSettings(f) }
    LaptopConnectors(vm)
    Expandable("GitHub") {
        Hint("Token pessoal (github.com › Settings › Developer settings › Fine-grained tokens) com leitura de Contents e Actions. Serve para anexar ficheiros e erros do Actions no botão +.")
        OutlinedTextField(
            value = d.s.githubToken, onValueChange = { d.s = d.s.copy(githubToken = it.trim()) },
            label = { Text("Token do GitHub") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
        )
    }
    Expandable("Servidores MCP") {
        Hint("Os do portátil vêm todos do primeiro. Podes juntar outros servidores MCP pelo endereço.")
        st.connectors.forEach { c ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(c.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(
                        c.url.ifBlank { "Automático: portátil, porta 8765" },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                IconButton(onClick = { connectorEdit = c }) {
                    Icon(Icons.Outlined.Edit, contentDescription = "Editar", modifier = Modifier.size(18.dp))
                }
                Switch(checked = c.enabled, onCheckedChange = { vm.toggleConnector(c.id) })
            }
        }
        OutlinedButton(onClick = { connectorEdit = Connector(name = "", url = "") }) {
            Icon(Icons.Filled.Add, null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
            Text("Adicionar conector personalizado")
        }
    }

    connectorEdit?.let { c ->
        ConnectorDialog(
            vm = vm,
            connector = c,
            isNew = st.connectors.none { it.id == c.id },
            onDismiss = { connectorEdit = null },
            onSave = { vm.saveConnector(it); connectorEdit = null },
            onDelete = { vm.deleteConnector(c.id); connectorEdit = null },
        )
    }
}

@Composable
private fun RoutinesPage(vm: ChatViewModel, st: UiState) {
    val pt = Locale.forLanguageTag("pt-PT")
    var routineEdit by remember { mutableStateOf<Routine?>(null) }

    Hint("Pedidos que a app faz sozinha, a uma hora ou de X em X horas, e cujo resultado aparece numa notificação. Nas rotinas, o modelo só pode ler dados (nunca tranca, liga ou escreve nada).")
    st.routines.forEach { r ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(r.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    routineWhen(r) + if (r.lastRun > 0) " · última: " + java.text.SimpleDateFormat("d/MM HH:mm", pt).format(java.util.Date(r.lastRun)) else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = { routineEdit = r }) { Icon(Icons.Outlined.Edit, contentDescription = "Editar", modifier = Modifier.size(18.dp)) }
            Switch(checked = r.enabled, onCheckedChange = { vm.saveRoutine(r.copy(enabled = it)) })
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
        OutlinedButton(onClick = { routineEdit = Routine(name = "", prompt = "") }) {
            Icon(Icons.Filled.Add, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Nova rotina")
        }
        ROUTINE_TEMPLATES.forEach { t ->
            AssistChip(onClick = { routineEdit = t.copy(id = newId()) }, label = { Text(t.name) })
        }
    }
    routineEdit?.let { r ->
        RoutineDialog(
            vm, r, isNew = st.routines.none { it.id == r.id },
            onDismiss = { routineEdit = null },
            onSave = { vm.saveRoutine(it); routineEdit = null },
            onDelete = { vm.deleteRoutine(r.id); routineEdit = null },
        )
    }
}

@Composable
private fun ImagesPage(d: Draft, vm: ChatViewModel) {
    val scope = rememberCoroutineScope()
    var imgMsg by remember { mutableStateOf<String?>(null) }

    SwitchRow(
        "Imagens no chat",
        "Quando pedires uma imagem na conversa, o modelo gera-a e mostra-a logo (também podes escrever /imagem e a descrição).",
        d.s.imagesInChat,
    ) { d.s = d.s.copy(imagesInChat = it) }
    Expandable("Avançado") {
        OutlinedTextField(
            value = d.s.comfyUrl, onValueChange = { d.s = d.s.copy(comfyUrl = it.trim()) },
            label = { Text("Endereço do ComfyUI (opcional)") },
            placeholder = { Text("Automático: portátil, porta 8188") },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = d.s.imageCheckpoint, onValueChange = { d.s = d.s.copy(imageCheckpoint = it.trim()) },
            label = { Text("Modelo de imagem (opcional)") },
            placeholder = { Text("Automático: DreamShaper XL") },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
        )
        OutlinedButton(onClick = {
            imgMsg = "A testar…"
            scope.launch {
                imgMsg = vm.comfyCheckpoints().fold(
                    { if (it.isEmpty()) "ComfyUI ligado, mas sem modelos instalados." else "ComfyUI OK · modelos: " + it.joinToString(", ") },
                    { "Falhou: ${it.message}" },
                )
            }
        }) { Text("Testar ComfyUI") }
        imgMsg?.let { Hint(it) }
        OutlinedTextField(
            value = d.s.pollinationsKey, onValueChange = { d.s = d.s.copy(pollinationsKey = it.trim()) },
            label = { Text("Chave Pollinations (opcional)") },
            supportingText = { Text("Sem chave: até 768×768 px e uma imagem a cada ~45 s.") },
            singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
private fun VoicePage(d: Draft, vm: ChatViewModel) {
    val ctx = LocalContext.current
    val pt = Locale.forLanguageTag("pt-PT")

    Text(
        "Velocidade da voz: " + String.format(pt, "%.1f", d.s.speechRate) + "×",
        style = MaterialTheme.typography.bodyMedium,
    )
    Slider(
        value = d.s.speechRate,
        onValueChange = { d.s = d.s.copy(speechRate = (it * 10).toInt() / 10f) },
        valueRange = 0.5f..2f,
    )
    SwitchRow(
        "Ditado pelo portátil (Whisper)",
        "O botão do microfone grava e o portátil transcreve (melhor em português de Portugal). Toca outra vez para parar.",
        d.s.whisperDictation,
    ) { d.s = d.s.copy(whisperDictation = it) }
    SwitchRow(
        "Voz natural do portátil",
        "Usa a voz portuguesa (Piper) que corre no portátil; se não estiver disponível, usa a do Android.",
        d.s.naturalVoice,
    ) { d.s = d.s.copy(naturalVoice = it) }
    OutlinedButton(onClick = { val nv = d.s.naturalVoice; vm.updateSettings { it.copy(naturalVoice = nv) }; vm.testVoice(d.s.speechRate) }) { Text("Testar voz") }
    Hint("Sem a voz natural, é usado o motor de texto para fala do Android (definições do telemóvel › Acessibilidade › Texto para voz).")
    Section("Assistente do telemóvel")
    Hint("Escolhe o Chat Local como \"App de assistente digital\". Depois, ao manter premida a tecla lateral (ou ao deslizar de um canto), abre logo o modo de voz. Também tens o widget no ecrã inicial e o botão nas Definições rápidas.")
    OutlinedButton(onClick = {
        val tries = listOf(
            Intent(AndroidSettings.ACTION_VOICE_INPUT_SETTINGS),
            Intent(AndroidSettings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS),
            Intent(AndroidSettings.ACTION_SETTINGS),
        )
        for (i in tries) {
            if (runCatching { ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.isSuccess) break
        }
    }) { Text("Definir como assistente") }
    Hint("No Samsung: Definições › Funcionalidades avançadas › Tecla lateral › Premir sem soltar › Assistente digital.")
}

@Composable
private fun LookPage(d: Draft) {
    Section("Tema")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf(ThemeMode.SYSTEM to "Sistema", ThemeMode.LIGHT to "Claro", ThemeMode.DARK to "Escuro").forEach { (mode, label) ->
            FilterChip(selected = d.s.theme == mode, onClick = { d.s = d.s.copy(theme = mode); d.commit() }, label = { Text(label) })
        }
    }
    Section("Notificações")
    SwitchRow("Notificação quando acabar", "Avisa quando uma resposta ou imagem fica pronta com a app em segundo plano.", d.s.notifications) { d.s = d.s.copy(notifications = it) }
    SwitchRow(
        "Avisar se um serviço do portátil parar",
        "Verifica de 15 em 15 minutos (quando o portátil está ligado) e mostra uma notificação.",
        d.s.serviceAlerts,
    ) { d.s = d.s.copy(serviceAlerts = it) }
}

@Composable
private fun SecurityPage(d: Draft, vm: ChatViewModel) {
    val ctx = LocalContext.current

    SwitchRow("Bloquear a app", "Pede a impressão digital, o rosto ou o PIN ao abrir a app e sempre que voltas a ela (depois de 10 s fora).", d.s.lockApp) { on ->
        if (!on) {
            d.s = d.s.copy(lockApp = false)
            vm.updateSettings { it.copy(lockApp = false) }
        } else if (!canAuthenticate(ctx)) {
            vm.toast("O telemóvel não tem impressão digital, rosto nem PIN configurados.")
        } else {
            // Confirma ja a biometria e guarda logo a opcao
            authenticate(ctx, "Ativar o bloqueio", "Confirma a tua impressão digital", onOk = {
                d.s = d.s.copy(lockApp = true)
                vm.updateSettings { it.copy(lockApp = true) }
                vm.toast("Bloqueio ativado")
            }, onFail = { vm.toast("Bloqueio não ativado") })
        }
    }
    SwitchRow("Confirmar ações com biometria", "Ao permitir uma ação de um conector (carro, casa, comandos no portátil) pede a impressão digital.", d.s.lockActions) { on ->
        d.s = d.s.copy(lockActions = on)
        vm.updateSettings { it.copy(lockActions = on) }
    }
}

@Composable
private fun BackupPage(d: Draft) {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val pt = Locale.forLanguageTag("pt-PT")
    var backupImages by remember { mutableStateOf(false) }
    var backupMsg by remember { mutableStateOf<String?>(null) }
    var restoreUri by remember { mutableStateOf<Uri?>(null) }

    val exportBackup = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        if (uri != null) {
            backupMsg = "A exportar…"
            scope.launch {
                backupMsg = runCatching { withContext(Dispatchers.IO) { Backup.export(ctx, uri, backupImages) } }
                    .fold({ "Cópia guardada ($it ficheiros)." }, { "Falhou: ${it.message}" })
            }
        }
    }
    val importBackup = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> restoreUri = uri }

    Hint("Guarda num ficheiro as conversas, projetos, memória, prompts, conectores, rotinas e definições (inclui chaves e tokens: guarda o ficheiro num sítio seguro).")
    SwitchRow("Incluir as imagens geradas", "O ficheiro fica maior.", backupImages) { backupImages = it }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = {
            d.commit()
            val day = java.text.SimpleDateFormat("yyyy-MM-dd", pt).format(java.util.Date())
            exportBackup.launch("chat-local-$day.zip")
        }) { Text("Exportar") }
        OutlinedButton(onClick = { importBackup.launch(arrayOf("application/zip", "application/octet-stream", "*/*")) }) { Text("Importar") }
    }
    backupMsg?.let { Hint(it) }
    restoreUri?.let { uri ->
        AlertDialog(
            onDismissRequest = { restoreUri = null },
            title = { Text("Repor a cópia de segurança?") },
            text = { Text("As conversas da cópia juntam-se às que já tens; as definições, a memória, os conectores e as rotinas são substituídos. A app reabre no fim.") },
            confirmButton = {
                TextButton(onClick = {
                    restoreUri = null
                    backupMsg = "A repor…"
                    scope.launch {
                        runCatching { withContext(Dispatchers.IO) { Backup.import(ctx, uri) } }
                            .onSuccess { Backup.restart(ctx) }
                            .onFailure { backupMsg = "Falhou: ${it.message}" }
                    }
                }) { Text("Repor") }
            },
            dismissButton = { TextButton(onClick = { restoreUri = null }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun Section(title: String) {
    Text(
        title,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 8.dp),
    )
}

@Composable
private fun Hint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun SwitchRow(title: String, subtitle: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}
