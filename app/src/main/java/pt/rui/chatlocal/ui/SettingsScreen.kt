@file:OptIn(ExperimentalMaterial3Api::class)

package pt.rui.chatlocal.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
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
    val pt = Locale.forLanguageTag("pt-PT")

    fun save() {
        vm.saveSettings(s)
        onBack()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Definições") },
                navigationIcon = {
                    if (st.settings.isConfigured) {
                        IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar") }
                    }
                },
                actions = {
                    TextButton(onClick = { save() }, enabled = s.baseUrl.isNotBlank()) { Text("Guardar") }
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
                subtitle = "O modelo recebe estes factos em todas as conversas. Diz \"lembra-te que…\" no chat para acrescentar.",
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
            OutlinedButton(onClick = { vm.testVoice(s.speechRate) }) { Text("Testar voz") }
            Hint("A voz usa o motor de texto para fala do Android. Para mudar a voz, vai às definições do telemóvel › Acessibilidade › Texto para voz.")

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
                enabled = s.baseUrl.isNotBlank(),
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Guardar") }
            Spacer(Modifier.height(24.dp))
        }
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
