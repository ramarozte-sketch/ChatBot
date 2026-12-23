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
fun SettingsScreen(vm: ChatViewModel, st: UiState, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var s by remember { mutableStateOf(st.settings) }
    var showKey by remember { mutableStateOf(false) }
    var testing by remember { mutableStateOf(false) }
    var testMsg by remember { mutableStateOf<String?>(null) }
    var testOk by remember { mutableStateOf(false) }
    var models by remember { mutableStateOf(st.models) }
    var modelMenu by remember { mutableStateOf(false) }
    var newMemory by remember { mutableStateOf("") }
    var promptEdit by remember { mutableStateOf<SavedPrompt?>(null) }
    var remoteMsg by remember { mutableStateOf<String?>(null) }
    var cloudMsg by remember { mutableStateOf<String?>(null) }
    var cloudModels by remember { mutableStateOf<List<String>>(emptyList()) }
    var cloudMenu by remember { mutableStateOf(false) }
    var connectorEdit by remember { mutableStateOf<Connector?>(null) }
    var imgMsg by remember { mutableStateOf<String?>(null) }
    var routineEdit by remember { mutableStateOf<Routine?>(null) }
    var pairDialog by remember { mutableStateOf(false) }
    var accountDialog by remember { mutableStateOf(false) }
    var fastMenu by remember { mutableStateOf(false) }
    var backupImages by remember { mutableStateOf(false) }
    var backupMsg by remember { mutableStateOf<String?>(null) }
    var restoreUri by remember { mutableStateOf<android.net.Uri?>(null) }
    val pt = Locale.forLanguageTag("pt-PT")
    val ctx = androidx.compose.ui.platform.LocalContext.current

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

    fun save() {
        vm.saveSettings(s)
        onBack()
    }

    /** Voltar atras tambem guarda (antes, as alteracoes perdiam-se sem carregar em "Guardar"). */
    fun back() {
        if (s != st.settings && (s.baseUrl.isNotBlank() || s.hasCloud || !st.settings.isConfigured)) vm.saveSettings(s)
        onBack()
    }
    androidx.activity.compose.BackHandler { back() }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Definições") },
                navigationIcon = {
                    IconButton(onClick = { back() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar") }
                },
                actions = {
                    TextButton(onClick = { save() }, enabled = s.baseUrl.isNotBlank() || s.hasCloud) { Text("Guardar") }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(
            Modifier
                .padding(pad)
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // ---------------- Configuracao automatica ----------------
            Button(
                onClick = {
                    scanQr(
                        ctx,
                        onResult = { raw ->
                            val msg = vm.importConfig(raw)
                            vm.toast(msg)
                            if (msg.startsWith("Configurado")) {
                                s = vm.ui.value.settings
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
            Hint("Duas formas fáceis: lê a imagem \"Ligar telemovel.png\" do portátil, ou abre o \"Painel IA Local\" no portátil e escreve aqui o código de 6 dígitos (na rede de casa). Fica tudo configurado: endereços de casa e de fora, chave, modelos e conectores.")

            // ---------------- Servidor ----------------
            Section("Servidor")
            Hint("Liga a app ao \"IA Local\" no teu portátil. O telemóvel tem de estar no mesmo Wi-Fi.")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(
                    selected = s.serverType == ServerType.OPEN_WEBUI,
                    onClick = { s = s.copy(serverType = ServerType.OPEN_WEBUI) },
                    label = { Text("Open WebUI (recomendado)") },
                )
                FilterChip(
                    selected = s.serverType == ServerType.OLLAMA,
                    onClick = { s = s.copy(serverType = ServerType.OLLAMA) },
                    label = { Text("Ollama direto") },
                )
            }
            OutlinedTextField(
                value = s.baseUrl,
                onValueChange = { s = s.copy(baseUrl = it.trim()) },
                label = { Text("Endereço") },
                placeholder = { Text(if (s.serverType == ServerType.OLLAMA) "http://192.168.1.50:11434" else "http://192.168.1.50:8080") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
            if (s.serverType == ServerType.OPEN_WEBUI) {
                OutlinedTextField(
                    value = s.apiKey,
                    onValueChange = { s = s.copy(apiKey = it.trim()) },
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
                    enabled = s.baseUrl.isNotBlank() && !testing,
                    onClick = {
                        testing = true; testMsg = null
                        scope.launch {
                            val r = vm.testConnection(s)
                            testing = false
                            r.onSuccess {
                                models = it
                                testOk = true
                                testMsg = "Ligação OK · ${it.size} modelo(s) disponível(eis)"
                                if (s.defaultModel.isBlank() || s.defaultModel !in it) {
                                    s = s.copy(defaultModel = it.firstOrNull { m -> m.startsWith("qwen3.6") } ?: it.firstOrNull().orEmpty())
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

            // ---------------- Fora de casa ----------------
            Section("Fora de casa")
            Hint("Endereço do portátil quando não estás no Wi-Fi de casa (ex.: o IP do Tailscale, http://100.x.y.z:8080). A app escolhe sozinha o que funcionar.")
            OutlinedTextField(
                value = s.remoteUrl,
                onValueChange = { s = s.copy(remoteUrl = it.trim()) },
                label = { Text("Endereço fora de casa") },
                placeholder = { Text("http://100.64.0.10:8080") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedButton(
                enabled = s.remoteUrl.isNotBlank(),
                onClick = {
                    remoteMsg = "A testar…"
                    scope.launch {
                        remoteMsg = vm.testConnection(s, remote = true).fold(
                            { "Ligação OK · ${it.size} modelo(s)" }, { "Falhou: ${it.message}" },
                        )
                    }
                },
            ) { Text("Testar endereço de fora") }
            remoteMsg?.let { Hint(it) }

            // ---------------- Modelo ----------------
            Section("Modelo")
            ExposedDropdownMenuBox(expanded = modelMenu, onExpandedChange = { modelMenu = it }) {
                OutlinedTextField(
                    value = s.defaultModel,
                    onValueChange = { s = s.copy(defaultModel = it) },
                    label = { Text("Modelo por defeito") },
                    singleLine = true,
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = modelMenu) },
                    modifier = Modifier.menuAnchor().fillMaxWidth(),
                )
                ExposedDropdownMenu(expanded = modelMenu && models.isNotEmpty(), onDismissRequest = { modelMenu = false }) {
                    models.forEach { m ->
                        DropdownMenuItem(text = { Text(m) }, onClick = { s = s.copy(defaultModel = m); modelMenu = false })
                    }
                }
            }
            Text(
                "Criatividade: " + String.format(pt, "%.1f", s.temperature) + "  (baixo = mais preciso, bom para código)",
                style = MaterialTheme.typography.bodyMedium,
            )
            Slider(
                value = s.temperature,
                onValueChange = { s = s.copy(temperature = (it * 10).toInt() / 10f) },
                valueRange = 0f..1.5f,
            )
            SwitchRow(
                title = "Raciocínio alargado",
                subtitle = "O modelo pensa antes de responder. Desliga para respostas mais rápidas.",
                checked = s.thinking,
                onChange = { s = s.copy(thinking = it) },
            )
            ExposedDropdownMenuBox(expanded = fastMenu, onExpandedChange = { fastMenu = it }) {
                OutlinedTextField(
                    value = s.fastModel.ifBlank { "Automático (" + (vm.fastModelName() ?: "o mais pequeno") + ")" },
                    onValueChange = {},
                    readOnly = true,
                    label = { Text("Modelo rápido") },
                    supportingText = { Text("Usado nos títulos, sugestões, rotinas, imagens e no modo ✦ Automático para perguntas simples.") },
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = fastMenu) },
                    modifier = Modifier.menuAnchor().fillMaxWidth(),
                )
                ExposedDropdownMenu(expanded = fastMenu, onDismissRequest = { fastMenu = false }) {
                    DropdownMenuItem(text = { Text("Automático") }, onClick = { s = s.copy(fastModel = ""); fastMenu = false })
                    models.filter { !it.startsWith(CLOUD_PREFIX) && it != AUTO_MODEL }.forEach { m ->
                        DropdownMenuItem(text = { Text(m) }, onClick = { s = s.copy(fastModel = m); fastMenu = false })
                    }
                }
            }
            Hint("No seletor de modelos do chat, «✦ Automático» escolhe sozinho: o rápido para conversa, o grande para código, erros e análises. No botão de opções do chat tens também os perfis (Programação, Rápido, Carro).")

            // ---------------- Web ----------------
            Section("Web")
            SwitchRow(
                title = "Pesquisa na web",
                subtitle = "Pesquisa no DuckDuckGo antes de responder e mostra as fontes. Também podes ligar e desligar no botão de opções.",
                checked = s.webSearch,
                onChange = { s = s.copy(webSearch = it) },
            )
            SwitchRow(
                title = "Ler links automaticamente",
                subtitle = "Quando colas um link numa mensagem, a app abre a página e envia o conteúdo ao modelo.",
                checked = s.autoReadLinks,
                onChange = { s = s.copy(autoReadLinks = it) },
            )

            // ---------------- Memoria ----------------
            Section("Memória")
            SwitchRow(
                title = "Usar memória",
                subtitle = "O modelo recebe estes factos em todas as conversas, aqui e no portátil. Diz \"lembra-te que…\" no chat para acrescentar.",
                checked = s.memoryEnabled,
                onChange = { s = s.copy(memoryEnabled = it) },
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

            // ---------------- Instrucoes ----------------
            Section("Instruções personalizadas")
            OutlinedTextField(
                value = s.globalInstructions,
                onValueChange = { s = s.copy(globalInstructions = it) },
                placeholder = { Text("Ex.: Chamo-me Rui. Faço apps Android em Kotlin compiladas no GitHub Actions. Prefiro respostas curtas.") },
                minLines = 4,
                maxLines = 10,
                modifier = Modifier.fillMaxWidth(),
            )
            Hint("Aplicam-se a todas as conversas. Para instruções de um projeto específico, cria um Projeto no menu lateral.")

            // ---------------- Prompts ----------------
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

            // ---------------- Voz ----------------
            Section("Voz")
            Text(
                "Velocidade da voz: " + String.format(pt, "%.1f", s.speechRate) + "×",
                style = MaterialTheme.typography.bodyMedium,
            )
            Slider(
                value = s.speechRate,
                onValueChange = { s = s.copy(speechRate = (it * 10).toInt() / 10f) },
                valueRange = 0.5f..2f,
            )
            SwitchRow(
                "Ditado pelo portátil (Whisper)",
                "O botão do microfone grava e o portátil transcreve (melhor em português de Portugal). Toca outra vez para parar.",
                s.whisperDictation,
            ) { s = s.copy(whisperDictation = it) }
            SwitchRow(
                "Voz natural do portátil",
                "Usa a voz portuguesa (Piper) que corre no portátil; se não estiver disponível, usa a do Android.",
                s.naturalVoice,
            ) { s = s.copy(naturalVoice = it) }
            OutlinedButton(onClick = { val nv = s.naturalVoice; vm.updateSettings { it.copy(naturalVoice = nv) }; vm.testVoice(s.speechRate) }) { Text("Testar voz") }
            Hint("Sem a voz natural, é usado o motor de texto para fala do Android (definições do telemóvel › Acessibilidade › Texto para voz).")

            // ---------------- Seguranca e assistente ----------------
            Section("Segurança")
            SwitchRow("Bloquear a app", "Pede a impressão digital, o rosto ou o PIN ao abrir a app e sempre que voltas a ela (depois de 10 s fora).", s.lockApp) { on ->
                if (!on) {
                    s = s.copy(lockApp = false)
                    vm.updateSettings { it.copy(lockApp = false) }
                } else if (!canAuthenticate(ctx)) {
                    vm.toast("O telemóvel não tem impressão digital, rosto nem PIN configurados.")
                } else {
                    // Confirma ja a biometria e guarda logo a opcao
                    authenticate(ctx, "Ativar o bloqueio", "Confirma a tua impressão digital", onOk = {
                        s = s.copy(lockApp = true)
                        vm.updateSettings { it.copy(lockApp = true) }
                        vm.toast("Bloqueio ativado")
                    }, onFail = { vm.toast("Bloqueio não ativado") })
                }
            }
            SwitchRow("Confirmar ações com biometria", "Ao permitir uma ação de um conector (carro, casa, comandos no portátil) pede a impressão digital.", s.lockActions) { on ->
                s = s.copy(lockActions = on)
                vm.updateSettings { it.copy(lockActions = on) }
            }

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

            // ---------------- Extras ----------------
            Section("Conversa")
            SwitchRow("Títulos automáticos", "O modelo dá um título curto a cada conversa nova.", s.autoTitles) { s = s.copy(autoTitles = it) }
            SwitchRow("Sugestões de melhoria", "No fim de cada resposta aparecem 3 melhorias; toca numa para a pedir.", s.followups) { s = s.copy(followups = it) }
            SwitchRow("Notificação quando acabar", "Avisa quando uma resposta ou imagem fica pronta com a app em segundo plano.", s.notifications) { s = s.copy(notifications = it) }
            SwitchRow(
                "Sincronizar com o portátil",
                "As mesmas conversas e a mesma memória nos dois lados: começas num e continuas no outro. Se escreveres nos dois ao mesmo tempo, ficam as duas partes.",
                s.syncOpenWebUI,
            ) { s = s.copy(syncOpenWebUI = it) }

            // ---------------- Nuvem ----------------
            Section("Modelo de reforço na nuvem")
            Hint("Opcional. Um serviço compatível com a API da OpenAI (ex.: DeepSeek ou OpenRouter), pago por uso. Aparece no seletor de modelos com ☁ e no botão de nuvem de cada resposta.")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(
                    selected = s.cloudUrl.contains("deepseek"),
                    onClick = { s = s.copy(cloudUrl = "https://api.deepseek.com", cloudModel = s.cloudModel.ifBlank { "deepseek-chat" }) },
                    label = { Text("DeepSeek") },
                )
                FilterChip(
                    selected = s.cloudUrl.contains("openrouter"),
                    onClick = { s = s.copy(cloudUrl = "https://openrouter.ai/api/v1") },
                    label = { Text("OpenRouter (tem modelos grátis)") },
                )
            }
            OutlinedTextField(
                value = s.cloudUrl, onValueChange = { s = s.copy(cloudUrl = it.trim()) },
                label = { Text("Endereço da API") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = s.cloudKey, onValueChange = { s = s.copy(cloudKey = it.trim()) },
                label = { Text("Chave API") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
            )
            ExposedDropdownMenuBox(expanded = cloudMenu, onExpandedChange = { cloudMenu = it }) {
                OutlinedTextField(
                    value = s.cloudModel,
                    onValueChange = { s = s.copy(cloudModel = it.trim()) },
                    label = { Text("Modelo") },
                    singleLine = true,
                    trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = cloudMenu) },
                    modifier = Modifier.menuAnchor().fillMaxWidth(),
                )
                ExposedDropdownMenu(expanded = cloudMenu && cloudModels.isNotEmpty(), onDismissRequest = { cloudMenu = false }) {
                    cloudModels.sortedBy { if (it.endsWith(":free")) 0 else 1 }.take(120).forEach { m ->
                        DropdownMenuItem(text = { Text(m) }, onClick = { s = s.copy(cloudModel = m); cloudMenu = false })
                    }
                }
            }
            OutlinedButton(
                enabled = s.cloudUrl.isNotBlank(),
                onClick = {
                    cloudMsg = "A testar…"
                    scope.launch {
                        vm.testCloud(s).onSuccess {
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
                s.cloudFallback,
            ) { s = s.copy(cloudFallback = it) }

            // ---------------- Conectores ----------------
            Section("Conectores")
            Hint("O que a IA pode ver e fazer por ti. Liga só o que usas: com menos conectores as respostas são mais rápidas.")
            SwitchRow("Usar conectores", "Também podes ligar e desligar no botão de opções do chat.", s.connectorsEnabled) { s = s.copy(connectorsEnabled = it) }
            SwitchRow("Pedir confirmação para ações (modo manual)", "Ligado = Manual: cada ação que muda coisas (trancar o carro, ligar a TV, escrever ficheiros…) pede o teu OK. Desligado = Automático: as ações são aceites sem perguntar. Também podes mudar no botão de opções do chat.", s.confirmActions) { s = s.copy(confirmActions = it) }
            SwitchRow(
                "Comandos rápidos",
                "Frases simples vão direto ao conector, sem esperar pelo modelo: «tranca o carro», «liga o ar a 21 graus», «estado do carro», «onde está o carro», «liga a TV», «volume da TV a 20», «produção solar», «acorda o portátil», «põe o portátil a dormir».",
                s.quickCommands,
            ) { s = s.copy(quickCommands = it) }
            PhoneConnectors(s) { f -> s = f(s); vm.updateSettings(f) }
            LaptopConnectors(vm)
            Text("Servidores", style = MaterialTheme.typography.labelLarge)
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

            // ---------------- Portatil ----------------
            Section("Portátil")
            SwitchRow(
                "Avisar se um serviço do portátil parar",
                "Verifica de 15 em 15 minutos (quando o portátil está ligado) e mostra uma notificação.",
                s.serviceAlerts,
            ) { s = s.copy(serviceAlerts = it) }
            Hint("Preenchido pelo código QR do instalador. Serve para o botão «Acordar» (no menu › Portátil) e para o comando «acorda o portátil».")
            OutlinedTextField(
                value = s.laptopMacs, onValueChange = { s = s.copy(laptopMacs = it) },
                label = { Text("Endereço(s) MAC") }, placeholder = { Text("AA:BB:CC:DD:EE:FF") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = s.laptopBroadcast, onValueChange = { s = s.copy(laptopBroadcast = it.trim()) },
                label = { Text("Endereço de difusão da rede (opcional)") }, placeholder = { Text("192.168.1.255") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
            )

            // ---------------- Rotinas ----------------
            Section("Rotinas")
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

            // ---------------- Copia de seguranca ----------------
            Section("Cópia de segurança")
            Hint("Guarda num ficheiro as conversas, projetos, memória, prompts, conectores, rotinas e definições (inclui chaves e tokens: guarda o ficheiro num sítio seguro).")
            SwitchRow("Incluir as imagens geradas", "O ficheiro fica maior.", backupImages) { backupImages = it }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = {
                    vm.saveSettings(s)
                    val d = java.text.SimpleDateFormat("yyyy-MM-dd", pt).format(java.util.Date())
                    exportBackup.launch("chat-local-$d.zip")
                }) { Text("Exportar") }
                OutlinedButton(onClick = { importBackup.launch(arrayOf("application/zip", "application/octet-stream", "*/*")) }) { Text("Importar") }
            }
            backupMsg?.let { Hint(it) }

            // ---------------- GitHub ----------------
            Section("GitHub")
            Hint("Token pessoal (github.com › Settings › Developer settings › Fine-grained tokens) com leitura de Contents e Actions. Serve para anexar ficheiros e erros do Actions no botão +.")
            OutlinedTextField(
                value = s.githubToken, onValueChange = { s = s.copy(githubToken = it.trim()) },
                label = { Text("Token do GitHub") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
            )

            // ---------------- Imagens ----------------
            Section("Imagens")
            SwitchRow(
                "Imagens no chat",
                "Quando pedires uma imagem na conversa, o modelo gera-a e mostra-a logo (também podes escrever /imagem e a descrição).",
                s.imagesInChat,
            ) { s = s.copy(imagesInChat = it) }
            OutlinedTextField(
                value = s.comfyUrl, onValueChange = { s = s.copy(comfyUrl = it.trim()) },
                label = { Text("Endereço do ComfyUI (opcional)") },
                placeholder = { Text("Automático: portátil, porta 8188") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = s.imageCheckpoint, onValueChange = { s = s.copy(imageCheckpoint = it.trim()) },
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
                value = s.pollinationsKey, onValueChange = { s = s.copy(pollinationsKey = it.trim()) },
                label = { Text("Chave Pollinations (opcional)") },
                supportingText = { Text("Sem chave: até 768×768 px e uma imagem a cada ~45 s.") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
            )

            // ---------------- Aspeto ----------------
            Section("Aspeto")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(ThemeMode.SYSTEM to "Sistema", ThemeMode.LIGHT to "Claro", ThemeMode.DARK to "Escuro").forEach { (mode, label) ->
                    FilterChip(selected = s.theme == mode, onClick = { s = s.copy(theme = mode) }, label = { Text(label) })
                }
            }

            Spacer(Modifier.height(8.dp))
            Button(
                onClick = { save() },
                enabled = s.baseUrl.isNotBlank() || s.hasCloud,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Guardar") }
            Spacer(Modifier.height(24.dp))
        }
    }

    if (accountDialog) AccountDialog(vm, onDismiss = { accountDialog = false })
    if (pairDialog) PairDialog(vm, onDismiss = { pairDialog = false }, onDone = { pairDialog = false; s = vm.ui.value.settings; onBack() })
    routineEdit?.let { r ->
        RoutineDialog(
            vm, r, isNew = st.routines.none { it.id == r.id },
            onDismiss = { routineEdit = null },
            onSave = { vm.saveRoutine(it); routineEdit = null },
            onDelete = { vm.deleteRoutine(r.id); routineEdit = null },
        )
    }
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
    promptEdit?.let { p ->
        PromptDialog(
            prompt = p,
            onDismiss = { promptEdit = null },
            onSave = { vm.savePrompt(it); promptEdit = null },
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

@Composable
private fun PromptDialog(prompt: SavedPrompt, onDismiss: () -> Unit, onSave: (SavedPrompt) -> Unit) {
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
private fun ConnectorDialog(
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

private val DIAS = listOf("S", "T", "Q", "Q", "S", "S", "D")

private fun routineWhen(r: Routine): String {
    val dias = when {
        r.days.size == 7 || r.days.isEmpty() -> "todos os dias"
        r.days == setOf(1, 2, 3, 4, 5) -> "dias úteis"
        r.days == setOf(6, 7) -> "fins de semana"
        else -> r.days.sorted().joinToString(" ") { listOf("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[it - 1] }
    }
    return if (r.everyHours > 0) "De ${r.everyHours} em ${r.everyHours} h, $dias" else "%02d:%02d, %s".format(r.hour, r.minute, dias)
}

private val ROUTINE_TEMPLATES = listOf(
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
private fun RoutineDialog(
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
private fun PairDialog(vm: ChatViewModel, onDismiss: () -> Unit, onDone: () -> Unit) {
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
private fun AccountDialog(vm: ChatViewModel, onDismiss: () -> Unit) {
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
