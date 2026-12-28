package pt.rui.chatlocal.ui

import android.app.Application
import android.content.ContentValues
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Base64
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.Call
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.ChatLocalApp
import pt.rui.chatlocal.GenerationService
import pt.rui.chatlocal.PendingJob
import pt.rui.chatlocal.Routines
import pt.rui.chatlocal.data.Routine
import pt.rui.chatlocal.data.MemoryItem
import pt.rui.chatlocal.PhoneTools
import pt.rui.chatlocal.net.LaptopClient
import pt.rui.chatlocal.net.LanScan
import pt.rui.chatlocal.net.WakeOnLan
import pt.rui.chatlocal.data.Alt
import pt.rui.chatlocal.data.Attachment
import pt.rui.chatlocal.data.CLOUD_PREFIX
import pt.rui.chatlocal.AppLog
import pt.rui.chatlocal.data.AUTO_MODEL
import pt.rui.chatlocal.data.EDIT_MODEL
import pt.rui.chatlocal.data.FLUX3_MODEL
import pt.rui.chatlocal.data.IMAGE_MODEL
import pt.rui.chatlocal.data.VIDEO_MODEL
import pt.rui.chatlocal.data.Profile
import pt.rui.chatlocal.data.Connector
import pt.rui.chatlocal.data.Conversation
import pt.rui.chatlocal.data.GeneratedImage
import pt.rui.chatlocal.data.ImageEngine
import pt.rui.chatlocal.data.Media
import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.Project
import pt.rui.chatlocal.data.ProjectFile
import pt.rui.chatlocal.data.SavedPrompt
import pt.rui.chatlocal.data.ServerType
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.Source
import pt.rui.chatlocal.data.Store
import pt.rui.chatlocal.data.ToolUse
import pt.rui.chatlocal.net.ApiClient
import pt.rui.chatlocal.net.Endpoint
import pt.rui.chatlocal.net.GhEntry
import pt.rui.chatlocal.net.GhRepo
import pt.rui.chatlocal.net.GitHubClient
import pt.rui.chatlocal.net.ImageClient
import pt.rui.chatlocal.net.McpClient
import pt.rui.chatlocal.net.McpTool
import pt.rui.chatlocal.net.McpAuthRequired
import pt.rui.chatlocal.net.OAuthClient
import pt.rui.chatlocal.net.OAuthPending
import pt.rui.chatlocal.net.RemoteChat
import pt.rui.chatlocal.net.Speaker
import pt.rui.chatlocal.net.WebTools
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.random.Random

enum class VoiceState { OFF, LISTENING, PAUSED, THINKING, SPEAKING }

/** Pedido de confirmacao antes de um conector fazer uma acao. */
data class ToolConfirm(val title: String, val details: String)

/** Mensagem escrita enquanto a resposta ainda esta a ser feita. */
data class Queued(val text: String, val attachments: List<Attachment> = emptyList(), val id: Long = System.nanoTime())

/** O que o utilizador acrescentou a meio, junto ao pedido original: assim nunca se perde e o portatil continua o mesmo trabalho. */
internal fun addToRequest(payload: JSONArray, extra: String) {
    val nota = "\n\n[Já depois de começares, acrescentei isto; cumpre-o a partir de agora, sem perder o resto do pedido: $extra]"
    for (i in payload.length() - 1 downTo 0) {
        val m = payload.getJSONObject(i)
        if (m.optString("role") != "user") continue
        when (val c = m.opt("content")) {
            is JSONArray -> c.put(JSONObject().put("type", "text").put("text", nota.trim()))
            else -> m.put("content", (c?.toString() ?: "") + nota)
        }
        break
    }
    val last = payload.optJSONObject(payload.length() - 1) ?: return
    if (last.optString("role") == "tool") last.put("content", last.optString("content") + "\n\n[O utilizador acabou de acrescentar ao pedido: $extra]")
}

/** Como a mensagem escrita a meio aparece dentro da resposta. */
internal fun quoteMine(t: String) = "\n\n> **Tu, a meio:** " + t.trim().replace("\n", "\n> ") + "\n\n"

data class UiState(
    val routines: List<Routine> = emptyList(),
    val conversations: List<Conversation> = emptyList(),
    val projects: List<Project> = emptyList(),
    val current: Conversation? = null,
    val pendingProjectId: String? = null,
    val models: List<String> = emptyList(),
    val selectedModel: String = "",
    val settings: Settings = Settings(),
    val streaming: Boolean = false,
    /** Mensagens escritas durante a resposta em curso, por entregar. */
    val queued: List<Queued> = emptyList(),
    /** Texto a repor na caixa de escrita (mensagens que nao chegaram a seguir). */
    val draft: String? = null,
    /** Conversa a que pertence a resposta em curso (pode nao ser a que esta no ecra). */
    val genConvId: String? = null,
    /** Copia da conversa em geracao enquanto o utilizador esta noutra conversa. */
    val bg: Conversation? = null,
    val status: String? = null,
    /** Trabalho num projeto do GitHub: em que passo vai. */
    val work: WorkStep? = null,
    val attachments: List<Attachment> = emptyList(),
    val addingAttachment: Boolean = false,
    val loadingModels: Boolean = false,
    val modelsError: String? = null,
    val connection: String? = null,
    val toast: String? = null,
    val memory: List<String> = emptyList(),
    val prompts: List<SavedPrompt> = emptyList(),
    val temporary: Boolean = false,
    val voice: VoiceState = VoiceState.OFF,
    val listenTick: Int = 0,
    val voiceInfo: String? = null,
    val speakingId: String? = null,
    val pendingAction: String? = null,
    // Sincronizacao com o portatil
    val remoteChats: List<RemoteChat> = emptyList(),
    val remoteLoading: Boolean = false,
    // Imagens
    val images: List<GeneratedImage> = emptyList(),
    val imageBusy: Boolean = false,
    val imageStatus: String? = null,
    val imageError: String? = null,
    val imagePrompt: String = "",
    // Conectores
    val confirm: ToolConfirm? = null,
    /** Enquanto se espera pela resposta: o outro pedido que o portatil esta a tratar (id, descricao). */
    val laptopBusy: Pair<String, String>? = null,
    val connectors: List<Connector> = emptyList(),
    val locked: Boolean = false,
) {
    val activeProject: Project?
        get() = (current?.projectId ?: pendingProjectId)?.let { id -> projects.firstOrNull { it.id == id } }
    /** A resposta em curso e da conversa que esta no ecra. */
    val streamingHere: Boolean get() = streaming && current != null && current.id == genConvId
    /** A gerar noutra conversa (nao a do ecra). */
    val streamingElsewhere: Boolean get() = streaming && !streamingHere
}

/** Quanto se espera pelo portatil quando a ligacao cai a meio de um trabalho. */
internal const val LAPTOP_WAIT_MS = 6 * 60_000L

/** Repeti-las nao estraga nada: se ja tinham sido feitas, dizem-no ou continuam de onde iam. */
internal val SAFE_TO_REPEAT = setOf("github_rever", "github_compilar", "github_editar", "github_escrever", "github_apagar")
internal const val LOST_MSG = "o portátil deixou de responder e não voltou em 6 minutos. O que já foi feito está guardado: quando ele estiver ligado, escreve «continua»."
internal const val RAM_MSG = "o portátil está com pouca memória livre. Fecha programas pesados nele (jogos, browser com muitos separadores) e escreve «continua»."
internal const val GPU_MSG = "a placa gráfica do portátil está cheia com outro trabalho. Espera um minuto e toca em ↻ para tentar outra vez."

/** O motor do portatil fechou-se por falta de memoria na placa grafica? */
internal fun gpuFull(msg: String): Boolean =
    Regex("(?i)cuda error|cuda out of memory|out of memory|llama-server process has terminated|llama runner process has terminated|0xc0000409|requires more system memory").containsMatchIn(msg)

/**
 * "Cerebro" da app. Vive na aplicacao (nao no ecra), por isso as respostas continuam
 * quando sais da app; o servico em primeiro plano impede o Android de a fechar.
 */
class ChatViewModel(private val app: Application) {
    private val viewModelScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate + kotlinx.coroutines.CoroutineExceptionHandler { _, e ->
        // Um erro inesperado numa tarefa fechava a app inteira: fica registado e a app continua
        AppLog.e("tarefa falhou em «${AppLog.screen}»", e)
        toast("Algo falhou: ${e.message ?: e.javaClass.simpleName}. Ficou no registo da app.")
    })
    private val store = Store(app)
    private val api = ApiClient()
    private val web = WebTools()
    private val github = GitHubClient()
    private val imageApi = ImageClient()
    private val mcpClients = HashMap<String, McpClient>()
    private fun mcpFor(url: String): McpClient = mcpClients.getOrPut(url) { McpClient() }
    private var toolsCache: List<McpTool>? = null
    private var toolsCacheKey = ""
    private var confirmDeferred: CompletableDeferred<Boolean>? = null
    private val oauth = OAuthClient()
    private var oauthPending: OAuthPending? = null
    private val speaker = Speaker(app)
    private val laptop = LaptopClient()

    private val _ui = MutableStateFlow(UiState())
    val ui: StateFlow<UiState> = _ui.asStateFlow()

    /** Texto partilhado por outra app com a Chat Local ja aberta: vai direto para a caixa de mensagem. */
    private val _draft = MutableStateFlow<String?>(null)
    val draft: StateFlow<String?> = _draft.asStateFlow()
    fun setDraft(text: String?) { _draft.value = text }
    fun clearDraft() { _draft.value = null }

    /** Partilha de outra app: um link sozinho vira anexo (a pagina) com o pedido de resumo; o resto vai para a caixa. */
    fun receiveShared(text: String?): String? {
        val t = text?.trim().orEmpty()
        if (t.isEmpty()) return null
        val link = Regex("^https?://\\S+$").matchEntire(t)
        if (link != null) {
            addLink(t)
            return "Resume esta página em português, com os pontos principais."
        }
        return t
    }

    private var job: Job? = null
    private var call: Call? = null
    private var silentCount = 0
    @Volatile private var activeBase: String = ""

    /** As conversas leem-se em segundo plano ao abrir; a sincronizacao espera por elas (senao importava tudo outra vez). */
    private val loaded: Job
    /** Chats vazios do portatil (id, data): nao vale a pena pedi-los de 30 em 30 segundos. */
    private val emptyRemote = HashMap<String, Long>()

    /** Troca (ou junta) uma conversa na lista em memoria. Antes liam-se todas do disco outra vez, com as imagens, e o ecra parava. */
    private fun List<Conversation>.with(c: Conversation): List<Conversation> = (filterNot { it.id == c.id } + c).sortedWith(Store.ORDER)

    init {
        val s = store.loadSettings()
        speaker.rate = s.speechRate
        viewModelScope.launch { delay(10_000); syncAllFiles() }
        _ui.value = UiState(
            settings = s,
            projects = store.loadProjects(),
            memory = store.loadMemory().filterNot { it.deleted }.map { it.text },
            prompts = store.loadPrompts(),
            images = store.loadImages(),
            connectors = store.loadConnectors(),
            routines = store.loadRoutines(),
            selectedModel = s.defaultModel,
        )
        loaded = viewModelScope.launch {
            if (withContext(Dispatchers.IO) { store.needsTidy() }) toast("A arrumar as imagens das conversas (só desta vez). Pode demorar uns segundos…")
            val t0 = android.os.SystemClock.elapsedRealtime()
            val saved = withContext(Store.disk) { store.loadConversations() }
            AppLog.i("${saved.size} conversas lidas em ${android.os.SystemClock.elapsedRealtime() - t0} ms")
            // O que ja se fez entretanto nesta sessao vale mais do que o que estava no disco
            _ui.update { st -> val now = st.conversations.map { it.id }.toSet(); st.copy(conversations = (saved.filterNot { it.id in now } + st.conversations).sortedWith(Store.ORDER)) }
        }
        if (s.isConfigured || s.hasCloud) refreshModels()
        viewModelScope.launch { loaded.join(); resumeJob() }
    }

    fun consumeToast() = _ui.update { it.copy(toast = null) }
    fun toast(msg: String) = _ui.update { it.copy(toast = msg) }
    private fun setStatus(s: String?) = _ui.update { it.copy(status = s) }

    fun setPendingAction(a: String?) = _ui.update { it.copy(pendingAction = a) }
    fun setLocked(v: Boolean) = _ui.update { it.copy(locked = v) }
    fun consumeAction() = _ui.update { it.copy(pendingAction = null) }

    // ---------------- Ligacao: casa / fora / nuvem ----------------
    private fun localEndpoint(): Endpoint {
        val s = _ui.value.settings
        return Endpoint.local(s, activeBase.ifBlank { s.baseUrl })
    }

    /** Experimenta o endereco de casa e depois o de fora; fica com o primeiro que responde. */
    private suspend fun resolveLocal(): Pair<Endpoint, List<String>>? {
        val s = _ui.value.settings
        val candidates = listOf(s.baseUrl to "Casa", s.remoteUrl to "Fora").filter { it.first.isNotBlank() }
        var lastError: Exception? = null
        val errors = mutableListOf<String>()
        for ((url, label) in candidates) {
            val ep = Endpoint.local(s, url)
            try {
                val list = api.listModels(ep, fast = true)
                activeBase = url
                LaptopLinks.activeBase = url
                _ui.update { it.copy(connection = if (candidates.size > 1) label else null) }
                return ep to list
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                lastError = e
                errors += "$label (${Uri.parse(Endpoint.normalize(url)).host}): " + shortError(e)
            }
        }
        // O endereco de casa pode ter mudado (cabo/Wi-Fi, router): procura o portatil na rede
        if (s.baseUrl.isNotBlank() && System.currentTimeMillis() - lastScan > 120_000) {
            lastScan = System.currentTimeMillis()
            _ui.update { it.copy(status = "A procurar o portátil na rede de casa…") }
            val found = runCatching { LanScan.find(app) }.getOrNull()
            _ui.update { it.copy(status = null) }
            if (found != null && Endpoint.normalize(found) != Endpoint.normalize(s.baseUrl)) {
                val ep = Endpoint.local(s, found)
                val list = runCatching { api.listModels(ep, fast = true) }.getOrNull()
                if (list != null) {
                    val n = _ui.value.settings.copy(baseUrl = found)
                    store.saveSettings(n)
                    activeBase = found
                    toolsCacheKey = ""
                    _ui.update { it.copy(settings = n, connection = if (n.remoteUrl.isNotBlank()) "Casa" else null) }
                    toast("Encontrei o portátil num endereço novo: $found (guardado)")
                    return ep to list
                }
            }
        }
        val err = lastError
        if (err != null) _ui.update { it.copy(modelsError = errors.joinToString("\n"), connection = null) }
        return null
    }

    private var lastScan = 0L

    /** Texto do erro com as causas (o Android poe ECONNREFUSED / EHOSTUNREACH na causa, nao na mensagem). */
    private fun errorChain(e: Throwable): String {
        val sb = StringBuilder()
        var c: Throwable? = e
        var n = 0
        while (c != null && n < 6) { sb.append(c.javaClass.simpleName).append(' ').append(c.message.orEmpty()).append(" | "); c = c.cause; n++ }
        e.suppressed.forEach { sb.append(it.message.orEmpty()).append(" | ") }
        return sb.toString()
    }

    private fun shortError(e: Exception): String {
        val t = errorChain(e)
        return when {
            // O portatil respondeu "nao ha nada nesta porta": esta ligado, mas a IA Local nao esta a correr
            t.contains("ECONNREFUSED") || t.contains("Connection refused", true) -> "o portátil está ligado, mas a IA Local está parada"
            // Ninguem responde a esse endereco na rede: a dormir, desligado ou noutra rede
            t.contains("EHOSTUNREACH") || t.contains("No route to host", true) || t.contains("NoRouteToHost") || t.contains("ENETUNREACH") -> "não encontrado na rede (a dormir ou desligado)"
            e is java.net.SocketTimeoutException || t.contains("timeout", true) || t.contains("after", true) -> "sem resposta"
            e is ConnectException -> "ligação recusada"
            e is UnknownHostException -> "endereço desconhecido"
            else -> e.message ?: e.toString()
        }
    }

    /** Estado do portatil na rede de casa, sem HTTP: 1 = ligado mas IA parada, 2 = a IA responde, 0 = nao encontrado. */
    private suspend fun probeHome(host: String): Int = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        try {
            java.net.Socket().use { it.connect(java.net.InetSocketAddress(host, 8080), 1500) }
            2
        } catch (e: Exception) {
            val t = errorChain(e)
            if (t.contains("ECONNREFUSED") || t.contains("Connection refused", true)) 1 else 0
        }
    }

    fun refreshModels() {
        val s = _ui.value.settings
        if (!s.isConfigured && !s.hasCloud) return
        _ui.update { it.copy(loadingModels = true, modelsError = null) }
        viewModelScope.launch {
            val local = (if (s.isConfigured) resolveLocal()?.second.orEmpty() else emptyList())
                .filterNot { it.contains("embed", ignoreCase = true) }
            val cloud = if (s.hasCloud) listOf(CLOUD_PREFIX + s.cloudModel.trim()) else emptyList()
            val auto = if (local.size >= 2) listOf(AUTO_MODEL) else emptyList()
            val list = auto + local + cloud
            _ui.update { st ->
                val keep = st.selectedModel.takeIf { it in list }
                    ?: s.defaultModel.takeIf { it in list }
                    ?: (if (auto.isNotEmpty()) AUTO_MODEL else null)
                    ?: local.firstOrNull { it.startsWith("qwen3.6") }
                    ?: list.firstOrNull().orEmpty()
                st.copy(
                    models = list,
                    selectedModel = keep,
                    loadingModels = false,
                    modelsError = if (local.isNotEmpty() || !s.isConfigured) null else st.modelsError,
                )
            }
        }
    }

    fun selectModel(m: String) = _ui.update { it.copy(selectedModel = m) }

    /** Testa a ligacao com definicoes ainda nao guardadas. */
    suspend fun testConnection(s: Settings, remote: Boolean = false): Result<List<String>> =
        runCatching { api.listModels(Endpoint.local(s, if (remote) s.remoteUrl else s.baseUrl), fast = true) }

    suspend fun testCloud(s: Settings): Result<List<String>> =
        runCatching { api.listModels(Endpoint.cloud(s)) }

    fun saveSettings(s: Settings, refresh: Boolean = true) {
        if (s.syncOpenWebUI && !_ui.value.settings.syncOpenWebUI) viewModelScope.launch { delay(500); syncNow() }
        if (s.serviceAlerts != _ui.value.settings.serviceAlerts) runCatching { pt.rui.chatlocal.ServiceAlertWorker.schedule(app, s.serviceAlerts) }
        store.saveSettings(s)
        speaker.rate = s.speechRate
        _ui.update { it.copy(settings = s, selectedModel = it.selectedModel.ifBlank { s.defaultModel }) }
        // So se procura outra vez o portatil quando mudou a ligacao: mudar o tema nao precisa disso
        if (refresh) { activeBase = ""; refreshModels() }
    }

    /** Altera uma definicao rapida (estilo, pesquisa web, raciocinio) e guarda logo. */
    fun updateSettings(f: (Settings) -> Settings) {
        val n = f(_ui.value.settings)
        store.saveSettings(n)
        speaker.rate = n.speechRate
        _ui.update { it.copy(settings = n) }
    }

    // ---------------- Conectores (servidores MCP) ----------------
    /** URL de um conector. O incorporado sem URL usa o portatil na porta 8765. */
    private suspend fun connectorUrl(c: Connector): String? {
        val s = _ui.value.settings
        if (c.url.isNotBlank()) {
            val u = Endpoint.normalize(c.url)
            val path = Uri.parse(u).path
            return if (c.builtIn && (path.isNullOrBlank() || path == "/")) u.trimEnd('/') + "/mcp" else u
        }
        if (!c.builtIn) return null
        if (activeBase.isBlank() && s.isConfigured) resolveLocal()
        val base = Endpoint.normalize(activeBase.ifBlank { s.baseUrl })
        if (base.isBlank()) return null
        // Endereco publico (Tailscale Funnel, https): os conectores estao em /mcp
        if (base.startsWith("https://")) return base.trimEnd('/') + "/mcp"
        val host = Uri.parse(base).host ?: return null
        return "http://$host:8765/mcp"
    }

    /** Chave a enviar: o token OAuth (renovado se for preciso) ou a chave escrita. */
    private suspend fun authFor(c: Connector): String {
        if (!c.hasOAuth) return c.auth
        if (c.oauthExpires > System.currentTimeMillis() + 60_000 || c.oauthRefresh.isBlank()) return c.oauthAccess
        val t = oauth.refresh(c.oauthTokenUrl, c.oauthClientId, c.oauthRefresh)
        saveConnector(c.copy(oauthAccess = t.access, oauthRefresh = t.refresh, oauthExpires = t.expiresAt))
        return t.access
    }

    /** Comeca o inicio de sessao OAuth de um conector. Devolve o endereco a abrir no browser. */
    suspend fun beginOAuth(c: Connector): Result<String> = safely {
        if (_ui.value.connectors.none { it.id == c.id }) saveConnector(c)
        val url = connectorUrl(c) ?: throw IOException("Falta o URL do conector")
        var header: String? = null
        try {
            mcpFor(url).listTools(url, "")
        } catch (e: McpAuthRequired) {
            header = e.wwwAuthenticate
        } catch (e: Exception) {
            // continua: tenta a descoberta pelos enderecos habituais
        }
        val (authUrl, pending) = oauth.begin(c.id, url, header, OAUTH_REDIRECT)
        oauthPending = pending
        authUrl
    }

    /** O browser voltou a app com o codigo de autorizacao. */
    fun finishOAuth(uri: Uri) {
        val p = oauthPending
        val code = uri.getQueryParameter("code")
        val err = uri.getQueryParameter("error")
        if (p == null || code == null || uri.getQueryParameter("state") != p.state) {
            toast(if (err != null) "Início de sessão cancelado ($err)" else "Resposta de início de sessão inválida")
            return
        }
        viewModelScope.launch {
            try {
                val t = oauth.exchange(p, code)
                val c = _ui.value.connectors.firstOrNull { it.id == p.connectorId } ?: return@launch
                saveConnector(
                    c.copy(
                        oauthClientId = p.clientId, oauthTokenUrl = p.tokenUrl,
                        oauthAccess = t.access, oauthRefresh = t.refresh, oauthExpires = t.expiresAt, enabled = true,
                    )
                )
                oauthPending = null
                toast("Sessão iniciada em ${c.name}")
            } catch (e: Exception) {
                toast("O início de sessão falhou: ${e.message}")
            }
        }
    }

    fun signOutConnector(id: String) {
        val c = _ui.value.connectors.firstOrNull { it.id == id } ?: return
        saveConnector(c.copy(oauthAccess = "", oauthRefresh = "", oauthExpires = 0))
    }

    private fun slug(s: String): String =
        s.lowercase().replace(Regex("[^a-z0-9]+"), "_").trim('_').take(16).ifBlank { "c" }

    /** Junta as ferramentas de todos os conectores ligados. Devolve (ferramentas, conectores que falharam). */
    private suspend fun loadTools(force: Boolean = false): Pair<List<McpTool>, List<String>> {
        val enabled = _ui.value.connectors.filter { it.enabled }
        val urls = enabled.map { it to connectorUrl(it) }
        val cacheKey = urls.joinToString("|") { (c, u) -> "${c.id}=$u=${c.auth.hashCode()}" }
        val phone = PhoneTools.tools(app, _ui.value.settings)
        if (!force && toolsCacheKey == cacheKey) toolsCache?.let { return it + phone to emptyList() }
        val all = mutableListOf<McpTool>()
        val failed = mutableListOf<String>()
        val used = HashSet<String>()
        for ((c, url) in urls) {
            if (url == null) { failed += c.name; continue }
            try {
                mcpFor(url).listTools(url, authFor(c)).forEach { t ->
                    var exposed = t.name.replace(Regex("[^A-Za-z0-9_-]"), "_").take(64)
                    if (!used.add(exposed)) {
                        exposed = (slug(c.name) + "_" + exposed).take(64)
                        used.add(exposed)
                    }
                    all += t.copy(name = exposed, callName = t.name, connectorId = c.id, connectorName = c.name)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: McpAuthRequired) {
                failed += "${c.name} (inicia sessão em Definições › Conectores)"
            } catch (e: Exception) {
                failed += "${c.name} (${e.message})"
            }
        }
        if (failed.isEmpty()) {
            toolsCache = all
            toolsCacheKey = cacheKey
        }
        return all + phone to failed
    }

    private suspend fun saveJob(j: PendingJob) = withContext(Store.disk) { runCatching { j.save(app) }.onFailure { AppLog.e("guardar o trabalho", it) } }

    /** O Android fechou a app a meio de um trabalho: quando ela volta ao ecra, continua-se de onde ia. */
    private suspend fun resumeJob() {
        val j = withContext(Store.disk) { PendingJob.load(app) } ?: return
        while (!ChatLocalApp.inForeground) delay(1000)
        val st = _ui.value
        if (st.streaming) return     // entretanto ja se pediu outra coisa
        val conv = st.conversations.firstOrNull { it.id == j.convId }
        val old = System.currentTimeMillis() - j.at > 12 * 3_600_000L
        if (conv == null || old || j.tries >= 2 || conv.messages.lastOrNull()?.role != "user") {
            AppLog.i("trabalho a meio largado (tentativas ${j.tries}, antigo $old)")
            withContext(Store.disk) { PendingJob.clear(app) }
            if (conv != null && conv.messages.lastOrNull()?.role == "user") {
                // O que ja estava feito nao se perde: fica escrito na conversa
                if (j.uses.isNotEmpty()) persist(conv.copy(messages = conv.messages + Message(id = j.assistantId, role = "assistant", content = j.text.ifBlank { "O Android fechou a app a meio. Escreve «continua» para seguir de onde ia." }, model = j.model, toolUses = j.uses)))
                toast("Um trabalho ficou a meio em «${conv.title}». Escreve «continua» nessa conversa.")
            }
            return
        }
        AppLog.i("a retomar o trabalho de antes: volta ${j.round}, ${j.uses.size} ferramentas, tentativa ${j.tries + 1}")
        toast("O Android tinha fechado a app a meio: a continuar de onde ia")
        val back = st.current?.id?.takeIf { it != conv.id }
        val next = j.copy(tries = j.tries + 1)
        runAssistant(conv, j.model, resume = next.takeIf { it.payload.isNotBlank() })
        if (next.payload.isBlank()) viewModelScope.launch { saveJob(PendingJob(conv.id, j.model, j.assistantId, tries = next.tries)) }
        if (back != null) openChat(back)
    }

    /** As esperas longas (compilar, rever) largam-se quando se escreve uma mensagem: o trabalho continua no GitHub e no portatil, e retoma-se depois. */
    private suspend fun callOrMessage(tool: McpTool, args: JSONObject): Pair<String, Boolean> {
        if (tool.callName != "github_rever" && tool.callName != "github_compilar") return callConnectorTool(tool, args)
        return coroutineScope {
            val work = async { callConnectorTool(tool, args) }
            val mine = async { _ui.first { st -> st.queued.any { it.attachments.isEmpty() } } }
            val wrote = kotlinx.coroutines.selects.select<Boolean> {
                work.onAwait { false }
                mine.onAwait { true }
            }
            mine.cancel()
            if (!wrote) return@coroutineScope work.await()
            work.cancel()
            AppLog.i("ferramenta ${tool.callName}: espera largada para atender a tua mensagem")
            if (tool.callName == "github_rever") viewModelScope.launch { laptopAction("pausar-revisao") }
            ("AINDA A ${if (tool.callName == "github_rever") "REVER" else "COMPILAR"}: larguei a espera porque o utilizador escreveu. Atende primeiro a mensagem dele, que vem a seguir. " +
                "O que já estava feito ficou guardado: depois, se ainda fizer falta, chama esta ferramenta outra vez e ela continua de onde ia.") to true
        }
    }

    private suspend fun callConnectorTool(tool: McpTool, args: JSONObject): Pair<String, Boolean> {
        val laptop = _ui.value.connectors.firstOrNull { it.id == tool.connectorId }?.builtIn == true
        var drops = 0
        while (true) {
            try {
                return callConnectorOnce(tool, args)
            } catch (e: IOException) {
                // O Wi-Fi ou o portatil falhou a meio: espera que volte e retoma, em vez de deitar fora o trabalho todo
                if (!laptop || !isDropped(e) || ++drops > 3) throw e
                AppLog.i("ferramenta ${tool.callName}: ligação perdida (${e.message}), à espera do portátil")
                if (waitForLaptop() == null) throw IOException(LOST_MSG)
                if (!tool.readOnly && tool.callName !in SAFE_TO_REPEAT) {
                    return "A ligação ao portátil caiu a meio desta ação e já voltou. Não sei se chegou a ser feita: confirma primeiro o estado e só a repitas se não foi." to false
                }
                setStatus("A usar: ${tool.title}…")
            }
        }
    }

    /** Espera ate 6 minutos que o portatil volte a responder (em casa ou fora). */
    private suspend fun waitForLaptop(): Endpoint? {
        val until = android.os.SystemClock.elapsedRealtime() + LAPTOP_WAIT_MS
        while (true) {
            setStatus("Perdi a ligação ao portátil. À espera que volte para continuar…")
            activeBase = ""
            val ep = resolveLocal()?.first
            if (ep != null) {
                AppLog.i("ligação ao portátil recuperada")
                setStatus(null)
                return ep
            }
            if (android.os.SystemClock.elapsedRealtime() > until) { setStatus(null); return null }
            delay(8000)
        }
    }

    private suspend fun callConnectorOnce(tool: McpTool, args: JSONObject): Pair<String, Boolean> {
        if (tool.connectorId == PhoneTools.ID) return PhoneTools.call(app, tool.callName, args)
        val c = _ui.value.connectors.firstOrNull { it.id == tool.connectorId } ?: return "Conector removido" to false
        var url = connectorUrl(c) ?: return "Sem endereço para ${c.name}" to false
        if (c.builtIn) {
            // O portatil guarda os ficheiros criados pela IA numa pasta por conversa
            val st = _ui.value
            val conv = st.current?.takeIf { it.id == st.genConvId } ?: st.bg
            if (conv != null) {
                url += (if ('?' in url) "&" else "?") + (if (conv.fromLaptop && conv.remoteId != null) "conversa=${conv.remoteId}&pc=1" else "conversa=${conv.id}") + "&titulo=" + java.net.URLEncoder.encode(conv.title.take(60), "UTF-8")
            }
        }
        return mcpFor(url).callTool(url, authFor(c), tool.callName, args)
    }

    /** Testa um conector (ainda que nao esteja guardado). */
    suspend fun testConnector(c: Connector): Result<List<McpTool>> = safely {
        val url = connectorUrl(c) ?: throw IOException(
            if (c.builtIn) "Configura primeiro o endereço do portátil" else "Falta o URL do conector"
        )
        mcpFor(url).listTools(url, authFor(c))
    }

    fun saveConnector(c: Connector) {
        val list = _ui.value.connectors.let { l ->
            if (l.any { it.id == c.id }) l.map { if (it.id == c.id) c else it } else l + c
        }
        store.saveConnectors(list)
        toolsCacheKey = ""
        _ui.update { it.copy(connectors = list) }
    }

    fun toggleConnector(id: String) {
        val c = _ui.value.connectors.firstOrNull { it.id == id } ?: return
        saveConnector(c.copy(enabled = !c.enabled))
    }

    fun deleteConnector(id: String) {
        val list = _ui.value.connectors.filterNot { it.id == id }
        store.saveConnectors(list)
        toolsCacheKey = ""
        _ui.update { it.copy(connectors = list) }
    }

    fun answerConfirm(ok: Boolean) {
        confirmDeferred?.complete(ok)
    }

    private suspend fun askConfirm(tool: McpTool, args: JSONObject): Boolean {
        val d = CompletableDeferred<Boolean>()
        confirmDeferred = d
        if (_ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "À espera da tua autorização", tool.title, _ui.value.genConvId)
        val details = args.keys().asSequence().joinToString("\n") { k -> "$k: ${args.opt(k)}" }
        _ui.update { it.copy(confirm = ToolConfirm(tool.title, details)) }
        return try {
            d.await()
        } finally {
            confirmDeferred = null
            _ui.update { it.copy(confirm = null) }
        }
    }

    private fun toolsToJson(tools: List<McpTool>): JSONArray {
        val arr = JSONArray()
        tools.forEach { t ->
            arr.put(
                JSONObject().put("type", "function").put(
                    "function",
                    JSONObject()
                        .put("name", t.name)
                        .put(
                            "description",
                            "[${t.connectorName}] " + (if (t.title != t.callName) "${t.title}. " else "") + t.description.take(900),
                        )
                        .put("parameters", simplifySchema(t.schema)),
                )
            )
        }
        return arr
    }

    /** Simplifica o esquema (anyOf com null -> tipo simples), que o Ollama le melhor. */
    private fun simplifySchema(schema: JSONObject): JSONObject {
        val out = JSONObject().put("type", "object")
        val props = schema.optJSONObject("properties") ?: JSONObject()
        val newProps = JSONObject()
        props.keys().forEach { k ->
            val p = props.optJSONObject(k) ?: JSONObject()
            val np = JSONObject()
            var type = p.optString("type")
            if (type.isBlank()) {
                val any = p.optJSONArray("anyOf")
                if (any != null) {
                    for (i in 0 until any.length()) {
                        val t = any.optJSONObject(i)?.optString("type").orEmpty()
                        if (t.isNotBlank() && t != "null") { type = t; break }
                    }
                }
            }
            np.put("type", type.ifBlank { "string" })
            val desc = p.optString("description").ifBlank { p.optString("title") }
            if (desc.isNotBlank()) np.put("description", desc)
            p.optJSONArray("enum")?.let { np.put("enum", it) }
            // Uma lista sem dizer o que leva dentro deixava o modelo a adivinhar os campos (as alteracoes do github_editar)
            if (type == "array") (p.optJSONObject("items") ?: p.optJSONArray("anyOf")?.let { a -> (0 until a.length()).firstNotNullOfOrNull { i -> a.optJSONObject(i)?.optJSONObject("items") } })
                ?.let { items -> np.put("items", if (items.has("properties")) simplifySchema(items) else JSONObject().put("type", items.optString("type").ifBlank { "string" })) }
            newProps.put(k, np)
        }
        out.put("properties", newProps)
        schema.optJSONArray("required")?.let { out.put("required", it) }
        return out
    }

    /** Pedido de ferramenta em construcao (chega aos bocados). */
    private class PendingCall(var id: String, var name: String, val args: StringBuilder = StringBuilder())

    // ---------------- Configurar pelo codigo QR do portatil ----------------
    /** Importa a configuracao do QR gerado pelo script do portatil. Devolve uma mensagem. */
    fun importConfig(raw: String): String {
        val o = runCatching { JSONObject(raw.trim()) }.getOrNull()
        if (o == null || o.optString("t") != "chatlocal") return "Este código QR não é do script do portátil."
        val url = o.optString("url")
        if (url.isBlank()) return "O código QR não tem o endereço do portátil."
        val cur = _ui.value.settings
        val ck = o.optString("ck")
        val n = cur.copy(
            baseUrl = url,
            remoteUrl = o.optString("remote").ifBlank { cur.remoteUrl },
            // Chave mascarada ("sk-…abcd", de instaladores antigos) nao serve: fica a anterior
            apiKey = o.optString("key").takeIf { k -> k.isNotBlank() && k.all { it.code in 33..126 } } ?: cur.apiKey,
            serverType = ServerType.OPEN_WEBUI,
            defaultModel = o.optString("model").ifBlank { cur.defaultModel },
            connectorsEnabled = if (ck.isNotBlank()) true else cur.connectorsEnabled,
            tailscaleIp = o.optString("tsip").ifBlank { cur.tailscaleIp },
            naturalVoice = if (ck.isNotBlank()) true else cur.naturalVoice,
            laptopMacs = (listOf(o.optString("mac")) + (o.optJSONArray("macs")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()))
                .filter { it.isNotBlank() }.distinct().joinToString(", ").ifBlank { cur.laptopMacs },
            laptopBroadcast = o.optString("bc").ifBlank { cur.laptopBroadcast },
        )
        if (ck.isNotBlank()) {
            val builtIn = _ui.value.connectors.firstOrNull { it.builtIn }
            if (builtIn != null) saveConnector(builtIn.copy(auth = ck, enabled = true))
            else saveConnector(Connector(name = "Conectores do Rui (portátil)", url = "", auth = ck, builtIn = true))
        }
        _ui.update { it.copy(selectedModel = n.defaultModel) }
        saveSettings(n)
        return "Configurado! Ligado ao portátil" + (if (n.remoteUrl.isNotBlank()) " (casa e fora)" else "") +
            (if (ck.isNotBlank()) ", com conectores." else ".")
    }

    // ---------------- Memoria ----------------
    private fun setMemory(items: List<MemoryItem>) {
        store.saveMemory(items)
        _ui.update { it.copy(memory = items.filterNot { m -> m.deleted }.map { m -> m.text }) }
    }

    fun addMemory(text: String) {
        val t = text.trim().removeSuffix(".")
        if (t.isBlank()) return
        setMemory(store.loadMemory().filterNot { it.text.equals(t, true) } + MemoryItem(t, System.currentTimeMillis()))
        toast("Guardado na memória")
        viewModelScope.launch { syncSafe { syncMemory() } }
    }

    fun removeMemory(index: Int) {
        val text = _ui.value.memory.getOrNull(index) ?: return
        setMemory(store.loadMemory().map { if (it.text == text) MemoryItem(it.text, System.currentTimeMillis(), true) else it })
        viewModelScope.launch { syncSafe { syncMemory() } }
    }

    // ---------------- Prompts guardados ----------------
    fun savePrompt(p: SavedPrompt) {
        val list = _ui.value.prompts.let { l ->
            if (l.any { it.id == p.id }) l.map { if (it.id == p.id) p else it } else l + p
        }
        store.savePrompts(list)
        _ui.update { it.copy(prompts = list) }
    }

    fun deletePrompt(id: String) {
        val list = _ui.value.prompts.filterNot { it.id == id }
        store.savePrompts(list)
        _ui.update { it.copy(prompts = list) }
    }

    // ---------------- Conversas ----------------
    /** Ao sair de uma conversa que esta a gerar, guarda-a em memoria: a resposta continua em segundo plano. */
    private fun stash(st: UiState): Conversation? =
        if (st.streaming && st.current != null && st.current.id == st.genConvId) st.current else st.bg

    fun newChat(projectId: String? = null) {
        _ui.update { it.copy(bg = stash(it), current = null, pendingProjectId = projectId, attachments = emptyList(), temporary = false) }
    }

    fun toggleTemporary() {
        if (_ui.value.current?.messages?.isNotEmpty() == true) return
        _ui.update { it.copy(temporary = !it.temporary) }
    }

    val montage = MontageState()

    /** Carregaram num aviso: abre a conversa dele, mesmo que a app ainda esteja a ler as conversas guardadas. */
    fun openFromNotice(id: String) { viewModelScope.launch { loaded.join(); openChat(id) } }

    /** Mostra em que passo vai o trabalho, no ecra e na notificacao. */
    private fun setWork(w: WorkStep?) {
        if (w == _ui.value.work) return
        _ui.update { it.copy(work = w) }
        if (w != null) GenerationService.update(app, "${WorkStep.NAMES[w.stage]}: ${w.text}")
    }

    /** Enquanto uma ferramenta do GitHub trabalha, pergunta ao portatil em que passo vai. */
    private suspend fun followWork(convId: String) {
        val t0 = android.os.SystemClock.elapsedRealtime()
        while (true) {
            delay(4000)
            val (base, key) = laptopTarget() ?: return
            val j = safely { JSONObject(laptop.call(base, key, "passo?c=" + java.net.URLEncoder.encode(convId, "UTF-8"))) }.getOrElse { return }   // portatil antigo
            WorkStep.fromLaptop(j, (android.os.SystemClock.elapsedRealtime() - t0) / 1000 + 3)?.let { setWork(it) }
        }
    }

    fun openChat(id: String) {
        _ui.update { st ->
            val c = (if (st.streaming && id == st.genConvId) (st.current?.takeIf { it.id == id } ?: st.bg) else null)
                ?: st.conversations.firstOrNull { it.id == id } ?: return@update st
            st.copy(
                bg = if (c.id == st.genConvId) null else stash(st),
                current = c,
                pendingProjectId = null,
                attachments = emptyList(),
                temporary = false,
                selectedModel = c.model.takeIf { m -> m.isNotBlank() && (st.models.isEmpty() || m in st.models) }
                    ?: st.selectedModel,
            )
        }
    }

    fun deleteChat(id: String) {
        if (_ui.value.streaming && _ui.value.genConvId == id) stop()
        conversationNow(id)?.remoteId?.takeIf { _ui.value.settings.syncOpenWebUI }?.let { store.setPendingArchive(store.pendingArchive() + it) }
        store.deleteLater(id)
        viewModelScope.launch { syncJob?.join(); syncNow() }
        _ui.update { st ->
            st.copy(
                conversations = st.conversations.filterNot { it.id == id },
                current = if (st.current?.id == id) null else st.current,
            )
        }
    }

    fun renameChat(id: String, title: String) =
        modifyChat(id) { it.copy(title = title.trim().ifBlank { it.title }, titled = true) }.also { conversationNow(id)?.let(::pushRemote) }

    fun togglePin(id: String) = modifyChat(id) { it.copy(pinned = !it.pinned) }

    private fun modifyChat(id: String, f: (Conversation) -> Conversation) {
        val cur = _ui.value.current
        val c = _ui.value.conversations.firstOrNull { it.id == id } ?: cur?.takeIf { it.id == id } ?: return
        val n = f(c)
        store.saveLater(n)
        _ui.update { st ->
            st.copy(
                conversations = st.conversations.with(n),
                current = if (st.current?.id == id) n else st.current,
            )
        }
    }

    /** Muda a versao mostrada de uma resposta (‹ 1/3 ›). */
    fun showVersion(messageId: String, delta: Int) {
        val c = _ui.value.current ?: return
        val n = c.copy(messages = c.messages.map { m ->
            if (m.id != messageId || m.versions.isEmpty()) m
            else {
                val pos = (m.versionPosition - 1 + delta).coerceIn(0, m.versions.size)
                m.copy(shown = if (pos == m.versions.size) -1 else pos)
            }
        })
        persist(n)
    }

    fun conversationMarkdown(c: Conversation): String = buildString {
        append("# ").append(c.title).append("\n\n")
        c.messages.forEach { m ->
            val d = m.displayed()
            append(if (m.role == "user") "## Eu\n\n" else "## Assistente (${d.model})\n\n")
            append(if (m.role == "user") m.content else splitThinking(d.content).second).append("\n\n")
            if (m.sources.isNotEmpty()) {
                append("Fontes:\n")
                m.sources.forEachIndexed { i, s -> append("${i + 1}. [${s.title}](${s.url})\n") }
                append('\n')
            }
        }
    }

    fun writeText(uri: Uri, text: String) {
        viewModelScope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching {
                    app.contentResolver.openOutputStream(uri)?.use { it.write(Media.expand(text).toByteArray(Charsets.UTF_8)) }
                }.isSuccess
            }
            toast(if (ok) "Ficheiro guardado" else "Não foi possível guardar o ficheiro")
        }
    }

    // ---------------- Sincronizacao com o Open WebUI do portatil ----------------
    private fun canSync(): Boolean {
        val s = _ui.value.settings
        return s.isConfigured && s.serverType == ServerType.OPEN_WEBUI
    }

    fun loadRemoteChats() {
        if (!canSync()) { toast("A sincronização precisa do Open WebUI configurado"); return }
        _ui.update { it.copy(remoteLoading = true) }
        viewModelScope.launch {
            try {
                if (activeBase.isBlank()) resolveLocal()
                val list = api.listRemoteChats(localEndpoint())
                _ui.update { it.copy(remoteChats = list, remoteLoading = false) }
            } catch (e: Exception) {
                _ui.update { it.copy(remoteLoading = false) }
                toast("Não foi possível ler as conversas do portátil: ${e.message}")
            }
        }
    }

    fun openRemoteChat(remote: RemoteChat) {
        viewModelScope.launch {
            try {
                loaded.join()
                val id = _ui.value.conversations.firstOrNull { it.remoteId == remote.id }?.id ?: importRemote(remote)
                if (id == null) { toast("Esta conversa está vazia"); return@launch }
                openChat(id)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                toast("Não foi possível abrir a conversa: ${e.message}")
            }
        }
    }

    // ---- As mesmas conversas nos dois lados. A regra: nunca apagar uma mensagem; se os dois mudaram, ficam as duas partes ----
    private val syncMutex = Mutex()
    private val conversationNow = { id: String -> _ui.value.let { st -> st.current?.takeIf { it.id == id } ?: st.bg?.takeIf { it.id == id } ?: st.conversations.firstOrNull { it.id == id } } }

    /** Mensagens da conversa visivel no portatil, por ordem. */
    private fun remotePath(chat: JSONObject): List<JSONObject> {
        val hist = chat.optJSONObject("history")
        val map = hist?.optJSONObject("messages")
        val currentId = if (hist == null || hist.isNull("currentId")) "" else hist.optString("currentId")
        val ordered = ArrayDeque<JSONObject>()
        if (map != null && currentId.isNotBlank() && map.has(currentId)) {
            val seen = HashSet<String>()
            var id: String? = currentId
            while (id != null && map.has(id) && seen.add(id)) {
                val m = map.getJSONObject(id)
                ordered.addFirst(m)
                id = if (m.isNull("parentId")) null else m.optString("parentId").ifBlank { null }
            }
        } else {
            val arr = chat.optJSONArray("messages") ?: JSONArray()
            for (i in 0 until arr.length()) ordered.add(arr.getJSONObject(i))
        }
        return ordered.filter { it.optString("id").isNotBlank() && it.optString("role") in setOf("user", "assistant") }
    }

    /** O texto de uma mensagem tal como vai para o portatil. */
    private fun remoteText(m: Message): String = buildString {
        append(if (m.role == "assistant") splitThinking(m.displayed().content).second else m.content)
        m.attachments.filter { !it.isImage && it.text != null }.forEach { a ->
            append("\n\nFicheiro anexado: ").append(a.name).append("\n```").append(a.name.substringAfterLast('.', "")).append('\n').append(a.text).append("\n```")
        }
    }

    private fun cleanRemote(o: JSONObject): Pair<String, String> {
        val raw = if (o.isNull("content")) "" else o.optString("content")
        if (o.optString("role") == "user") return "" to raw
        val (think, text) = splitThinking(raw)
        return think to Media.store(text).replace(Regex("\\n*\uD83D\uDCC1 \\[Abrir os ficheiros desta conversa\\][^\\n]*"), "").trim()   // endereco que so abre no PC
    }

    /** Mensagem nova do portatil, com as imagens. */
    private suspend fun fromRemote(ep: Endpoint, o: JSONObject): Message {
        val role = o.optString("role")
        var (think, text) = cleanRemote(o)
        val urls = LinkedHashSet<String>()
        o.optJSONArray("files")?.let { f ->
            for (i in 0 until f.length()) f.optJSONObject(i)?.takeIf { it.optString("type") == "image" || it.optString("content_type").startsWith("image/") }
                ?.let { x -> urls += x.optString("url").ifBlank { x.optString("id") } }
        }
        val inline = Regex("!\\[[^\\]]*\\]\\((/api/v1/files/[^)\\s]+)\\)")
        inline.findAll(text).forEach { urls += it.groupValues[1] }
        val attachments = mutableListOf<Attachment>()
        val images = mutableListOf<String>()
        for (u in urls.filter { it.isNotBlank() }.take(8)) {
            val b = api.remoteImage(ep, u) ?: continue
            if (role == "user") attachments += Attachment("imagem.jpg", if (b.size > 4 && b[0] == 0x89.toByte()) "image/png" else "image/jpeg", base64 = Base64.encodeToString(b, Base64.NO_WRAP))
            else {
                val (w, h) = imageSize(b)
                images += withContext(Dispatchers.Main) { saveGenerated(b, "Imagem do portátil", "Portátil", w, h, 0) }.file
                text = text.replace(Regex("!\\[[^\\]]*\\]\\(" + Regex.escape(u) + "\\)"), "").trim()
            }
        }
        val ts = o.optDouble("timestamp", 0.0)
        return Message(
            id = o.optString("id"), role = role, content = text, thinking = think, model = if (o.isNull("model")) "" else o.optString("model"),
            createdAt = if (ts > 0) (ts * 1000).toLong() else System.currentTimeMillis(), attachments = attachments, images = images,
        )
    }

    /** Imagem de uma mensagem do telemovel, reduzida para nao encher a base de dados do portatil. */
    private fun imageForRemote(bytes: ByteArray): JSONObject? = runCatching {
        val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, b)
        var sample = 1
        while (maxOf(b.outWidth, b.outHeight) / (sample * 2) >= 1280) sample *= 2
        val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
        val out = java.io.ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 85, out)
        JSONObject().put("type", "image").put("url", "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP))
    }.getOrNull()

    private fun toRemote(m: Message, parent: String?, models: JSONArray): JSONObject {
        val d = m.displayed()
        val files = JSONArray()
        m.attachments.filter { it.isImage }.forEach { a -> runCatching { Base64.decode(a.base64.orEmpty(), Base64.NO_WRAP) }.getOrNull()?.let(::imageForRemote)?.let { files.put(it) } }
        m.images.forEach { n -> File(store.imagesDir, n).takeIf { it.isFile }?.let { imageForRemote(it.readBytes()) }?.let { files.put(it) } }
        val o = JSONObject().put("id", m.id).put("parentId", parent ?: JSONObject.NULL).put("childrenIds", JSONArray())
            .put("role", m.role).put("content", Media.expand(remoteText(m))).put("timestamp", m.createdAt / 1000)
        if (files.length() > 0) o.put("files", files)
        if (m.role == "user") o.put("models", models)
        else o.put("model", d.model.removePrefix(CLOUD_PREFIX)).put("modelName", d.model).put("done", true)
        return o
    }

    /** Poe esta conversa igual nos dois lados. Devolve false se nao deu (sem rede, ou mudou a meio: fica para a proxima). */
    private suspend fun syncOne(convId: String, importing: Boolean = false): Boolean = syncMutex.withLock {
        withContext(Dispatchers.Default) { mergeOne(convId, importing) }   // comparar conversas com imagens e pesado: fora do ecra
    }

    private suspend fun mergeOne(convId: String, importing: Boolean): Boolean {
        val c = conversationNow(convId) ?: return true
        if (c.temporary || c.detached || (c.messages.isEmpty() && !importing)) return true
        if (_ui.value.streaming && _ui.value.genConvId == convId) return false
        if (activeBase.isBlank()) resolveLocal() ?: return false
        val ep = localEndpoint()
        val models = JSONArray().put(c.model.removePrefix(CLOUD_PREFIX))
        val remote = c.remoteId?.let { id ->
            api.getRemoteChat(ep, id) ?: run {
                // Apagada no portatil: aqui fica guardada, mas ja nao se envia (senao voltava a aparecer la).
                // Se nao ha la nenhuma das nossas, o chat do portatil foi reinstalado: volta a enviar-se tudo
                val ours = _ui.value.conversations.mapNotNull { it.remoteId }.toSet()
                val reinstalled = api.listRemoteChats(ep).none { it.id in ours }
                applySync(c, c.copy(remoteId = null, syncedLeaf = null, syncedTitle = "", detached = !reinstalled))
                return true
            }
        }
        val chat = remote?.optJSONObject("chat") ?: JSONObject()
        val path = remotePath(chat)
        // O portatil ainda esta a escrever a resposta: espera pelo fim
        path.lastOrNull()?.let { l -> if (l.optString("role") == "assistant" && !l.optBoolean("done", true) && System.currentTimeMillis() / 1000 - l.optDouble("timestamp", 0.0) < 900) return false }
        val map = chat.optJSONObject("history")?.optJSONObject("messages") ?: JSONObject()
        val known = map.keys().asSequence().toSet() + path.map { it.optString("id") }
        val plan = pt.rui.chatlocal.data.SyncMerge.plan(c.messages.map { it.id }, path.map { it.optString("id") }, known, c.syncedLeaf)
        // Mensagem posta outra vez na caixa para corrigir: o corte so conta quando a enviares
        if (plan.push.isEmpty() && plan.moved && c.messages.size < path.size) return true
        val byId = c.messages.associateBy { it.id }
        val pathById = path.associateBy { it.optString("id") }
        val merged = plan.order.mapNotNull { id ->
            val mine = byId[id]
            val theirs = pathById[id]
            when {
                mine == null -> theirs?.let { fromRemote(ep, it) }
                // Texto corrigido a mao no portatil
                theirs != null && mine.versions.isEmpty() && !mine.error -> cleanRemote(theirs).second.let { t ->
                    if (t.isNotBlank() && t.trim() != remoteText(mine).trim() && mine.images.isEmpty()) mine.copy(content = t, attachments = mine.attachments.filter { it.isImage }) else mine
                }
                else -> mine
            }
        }
        if (merged.isEmpty()) return true
        val remoteTitle = remote?.optString("title").orEmpty()
        val myTitleWins = remote == null || (c.title != c.syncedTitle && c.titled)
        val title = if (myTitleWins || remoteTitle.isBlank()) c.title else remoteTitle
        var at = remote?.optLong("updated_at") ?: 0L
        var rid = c.remoteId
        if (remote == null || plan.push.isNotEmpty() || plan.moved || (myTitleWins && title != remoteTitle)) {
            plan.push.forEach { (id, parent) -> byId[id]?.let { map.put(id, withContext(Dispatchers.Default) { toRemote(it, parent, models) }) } }
            // As ligacoes entre mensagens (cada uma sabe as seguintes)
            map.keys().forEach { k -> map.getJSONObject(k).put("childrenIds", JSONArray()) }
            map.keys().forEach { k -> map.getJSONObject(k).let { m -> if (!m.isNull("parentId")) map.optJSONObject(m.optString("parentId"))?.getJSONArray("childrenIds")?.put(k) } }
            val body = JSONObject().put("title", title).put("history", JSONObject().put("messages", map).put("currentId", plan.leaf ?: JSONObject.NULL))
            if (remote == null) body.put("models", models).put("params", JSONObject()).put("messages", JSONArray()).put("tags", JSONArray()).put("timestamp", c.updatedAt)
            val saved = api.saveRemoteChat(ep, rid, body)
            rid = saved.optString("id")
            at = saved.optLong("updated_at")
            if (remote == null && !c.fromLaptop) runCatching { laptopPost("conversa-par", JSONObject().put(rid, c.id)) }
        }
        val pulled = merged.size > c.messages.size || merged.lastOrNull()?.id != c.messages.lastOrNull()?.id
        return applySync(
            c,
            c.copy(
                messages = merged, title = title, titled = c.titled || remote != null, remoteId = rid,
                model = c.model.ifBlank { chat.optJSONArray("models")?.optString(0).orEmpty() },
                updatedAt = if (pulled && at > 0) maxOf(c.updatedAt, at * 1000) else c.updatedAt,
                followups = if (pulled) emptyList() else c.followups,
                syncedLeaf = plan.leaf, syncedTitle = title, syncedAt = at,
            ),
        )
    }

    /** Grava o resultado, a menos que a conversa tenha mudado entretanto (nesse caso junta-se da proxima vez). */
    private suspend fun applySync(before: Conversation, after: Conversation): Boolean = withContext(Dispatchers.Main) { applyNow(before, after) }

    private fun applyNow(before: Conversation, after: Conversation): Boolean {
        val now = conversationNow(before.id) ?: return false
        if (_ui.value.streaming && _ui.value.genConvId == before.id || now.messages.map { it.id } != before.messages.map { it.id }) {
            // So o que nao mexe nas mensagens
            if (now.remoteId == null && after.remoteId != null) _ui.update { st ->
                val f = { x: Conversation -> if (x.id == before.id) x.copy(remoteId = after.remoteId) else x }
                st.copy(current = st.current?.let(f), bg = st.bg?.let(f), conversations = st.conversations.map(f))
            }
            return false
        }
        // As mensagens que ja ca estavam ficam como estao agora (podem ter recebido ficheiros enquanto se falava com o portatil)
        val mine = now.messages.associateBy { it.id }
        val old = before.messages.associateBy { it.id }
        val n = after.copy(messages = after.messages.map { m -> if (old[m.id] == m) mine[m.id] ?: m else m }, pinned = now.pinned, followups = if (after.followups.isEmpty()) after.followups else now.followups,
            title = if (now.title != before.title) now.title else after.title)
        if (n == now) return true
        store.saveLater(n)
        _ui.update { st -> st.copy(conversations = st.conversations.with(n), current = if (st.current?.id == n.id) n else st.current) }
        return true
    }

    /** Traz uma conversa do portatil que ainda nao esta no telemovel. Devolve o id local, ou null se estiver vazia. */
    private suspend fun importRemote(r: RemoteChat): String? {
        val shell = Conversation(title = r.title, remoteId = r.id, fromLaptop = true, titled = true, updatedAt = r.updatedAt * 1000)
        _ui.update { it.copy(conversations = it.conversations + shell) }
        try {
            val done = syncOne(shell.id, importing = true)
            if (done && conversationNow(shell.id)?.messages.isNullOrEmpty()) emptyRemote[r.id] = r.updatedAt
        } finally {
            _ui.update { st -> st.copy(conversations = st.conversations.filterNot { it.id == shell.id && it.messages.isEmpty() }) }
        }
        return conversationNow(shell.id)?.id
    }

    private var syncJob: Job? = null
    private var syncPausedUntil = 0L

    /** Conversas e memoria iguais nos dois lados: ao abrir a app, ao voltar a ela e de 30 em 30 segundos com ela aberta. */
    fun syncNow() {
        val s = _ui.value.settings
        if (!s.syncOpenWebUI || !canSync() || syncJob?.isActive == true || System.currentTimeMillis() < syncPausedUntil) return
        syncJob = viewModelScope.launch {
            loaded.join()
            val t0 = android.os.SystemClock.elapsedRealtime()
            try {
                if (activeBase.isBlank()) resolveLocal() ?: run { syncPausedUntil = System.currentTimeMillis() + 300_000; return@launch }
                store.pendingArchive().forEach { id ->
                    api.archiveRemoteChat(localEndpoint(), id)
                    store.setPendingArchive(store.pendingArchive() - id)
                }
                val list = api.listRemoteChats(localEndpoint()).filterNot { it.title.startsWith("[Teste]") }
                val seen = list.associateBy { it.id }
                val mine = _ui.value.conversations
                for (c in mine) {
                    if (c.temporary || c.detached || c.messages.isEmpty()) continue
                    val r = c.remoteId?.let { seen[it] }
                    if (c.remoteId == null || (r != null && r.updatedAt != c.syncedAt) || c.syncedLeaf != c.messages.last().id || (c.titled && c.title != c.syncedTitle)) syncSafe { syncOne(c.id) }
                }
                val have = mine.mapNotNull { it.remoteId }.toSet()
                list.filter { it.id !in have && emptyRemote[it.id] != it.updatedAt }.sortedByDescending { it.updatedAt }.take(30).forEach { r -> syncSafe { importRemote(r) } }
                _ui.update { it.copy(remoteChats = list) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // sem rede ou portatil desligado: tenta outra vez mais tarde
                if (isConnectionError(e)) { activeBase = ""; return@launch }
            }
            syncSafe { syncMemory() }
            (android.os.SystemClock.elapsedRealtime() - t0).let { if (it > 3000) AppLog.i("sincronização: $it ms, ${_ui.value.conversations.size} conversas") }
        }
    }

    /** Uma conversa com problemas nao pode impedir as outras. */
    private suspend fun syncSafe(block: suspend () -> Unit) {
        try { block() } catch (e: CancellationException) { throw e } catch (e: Exception) { if (!isConnectionError(e)) AppLog.e("sincronizar", e) }
    }

    private suspend fun syncMemory() {
        if (_ui.value.connectors.none { it.builtIn && it.enabled }) return
        val sent = store.loadMemory()
        val (base, key) = laptopTarget() ?: return
        val back = store.memoryFromJson(JSONArray(laptop.call(base, key, "memoria", JSONObject().put("itens", store.memoryToJson(sent)).toString())))
        if (store.loadMemory() != sent) return   // mudou entretanto: fica para a proxima
        if (back != sent) setMemory(back)
    }

    private var foregroundJob: Job? = null

    fun onForeground() {
        foregroundJob?.cancel()
        syncPausedUntil = 0
        foregroundJob = viewModelScope.launch {
            delay(1500)
            while (ChatLocalApp.inForeground) {
                syncNow()
                delay(30_000)
            }
        }
    }

    private fun pushRemote(c: Conversation) {
        val s = _ui.value.settings
        if (!s.syncOpenWebUI || !canSync() || c.temporary) return
        viewModelScope.launch { syncSafe { syncOne(c.id) } }
    }

    // ---------------- Projetos ----------------
    fun saveProject(p: Project) {
        val list = _ui.value.projects.let { l ->
            if (l.any { it.id == p.id }) l.map { if (it.id == p.id) p else it } else l + p
        }
        store.saveProjects(list)
        _ui.update { it.copy(projects = list) }
    }

    fun deleteProject(id: String) {
        val list = _ui.value.projects.filterNot { it.id == id }
        store.saveProjects(list)
        _ui.update { it.copy(projects = list, pendingProjectId = it.pendingProjectId.takeIf { p -> p != id }) }
    }

    suspend fun readProjectFile(uri: Uri): ProjectFile? = withContext(Dispatchers.IO) {
        runCatching { loadText(uri) }
            .map { ProjectFile(it.name, it.text.orEmpty()) }
            .onFailure { toast(it.message ?: "Não foi possível ler o ficheiro") }
            .getOrNull()
    }

    // ---------------- GitHub ----------------
    suspend fun ghRepos(): Result<List<GhRepo>> = runCatching { github.repos(_ui.value.settings.githubToken) }

    suspend fun ghList(repo: String, path: String): Result<List<GhEntry>> =
        runCatching { github.list(_ui.value.settings.githubToken, repo, path) }

    fun ghAttachFile(repo: String, path: String) {
        updateSettings { it.copy(githubRepo = repo) }
        _ui.update { it.copy(addingAttachment = true) }
        viewModelScope.launch {
            try {
                val text = github.file(_ui.value.settings.githubToken, repo, path)
                val att = Attachment(name = path.substringAfterLast('/'), mime = "text/plain", text = "Repositório: $repo\nFicheiro: $path\n\n$text")
                _ui.update { it.copy(attachments = it.attachments + att) }
            } catch (e: Exception) {
                toast(e.message ?: "Erro no GitHub")
            } finally {
                _ui.update { it.copy(addingAttachment = false) }
            }
        }
    }

    fun ghAttachLastError(repo: String) {
        updateSettings { it.copy(githubRepo = repo) }
        _ui.update { it.copy(addingAttachment = true) }
        viewModelScope.launch {
            try {
                val log = github.lastFailedLog(_ui.value.settings.githubToken, repo)
                val att = Attachment(
                    name = "Erro Actions: ${repo.substringAfter('/')}",
                    mime = "text/plain",
                    text = "Log da compilação falhada no GitHub Actions — $repo — ${log.title}\n\n${log.text}",
                )
                _ui.update { it.copy(attachments = it.attachments + att) }
            } catch (e: Exception) {
                toast(e.message ?: "Erro no GitHub")
            } finally {
                _ui.update { it.copy(addingAttachment = false) }
            }
        }
    }

    // ---------------- Anexos ----------------
    fun addImage(uri: Uri) {
        viewModelScope.launch {
            val att = withContext(Dispatchers.IO) { runCatching { loadImage(uri) }.getOrNull() }
            if (att == null) toast("Não foi possível abrir a imagem")
            else _ui.update { it.copy(attachments = it.attachments + att) }
        }
    }

    fun addTextFile(uri: Uri) {
        viewModelScope.launch {
            val res = withContext(Dispatchers.IO) { runCatching { loadText(uri) } }
            res.onSuccess { att -> _ui.update { it.copy(attachments = it.attachments + att) } }
                .onFailure { toast(it.message ?: "Não foi possível ler o ficheiro") }
        }
    }

    fun addLink(url: String) {
        val u = url.trim()
        if (u.isBlank() || u == "https://") return
        _ui.update { it.copy(addingAttachment = true) }
        viewModelScope.launch {
            try {
                val p = web.fetchPage(u, 12_000)
                val att = Attachment(
                    name = p.title.ifBlank { p.url }.take(60),
                    mime = "text/html",
                    text = "Página: ${p.url}\n\n${p.text}",
                )
                _ui.update { it.copy(attachments = it.attachments + att) }
            } catch (e: Exception) {
                toast("Não foi possível abrir a página: ${e.message}")
            } finally {
                _ui.update { it.copy(addingAttachment = false) }
            }
        }
    }

    fun removeAttachment(a: Attachment) = _ui.update { it.copy(attachments = it.attachments - a) }

    fun newPhotoUri(): Uri {
        val dir = File(app.cacheDir, "fotos").apply { mkdirs() }
        val file = File(dir, "foto_${System.currentTimeMillis()}.jpg")
        return FileProvider.getUriForFile(app, "${app.packageName}.fotos", file)
    }

    private fun displayName(uri: Uri): String {
        runCatching {
            app.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    val n = c.getString(0)
                    if (!n.isNullOrBlank()) return n
                }
            }
        }
        return uri.lastPathSegment ?: "ficheiro"
    }

    private fun loadImage(uri: Uri): Attachment {
        val cr = app.contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        val maxSide = 1280
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= maxSide || bounds.outHeight / (sample * 2) >= maxSide) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        var bmp = cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            ?: throw IllegalStateException("imagem inválida")
        // As camaras gravam a foto deitada e dizem a parte como a rodar: sem isto chegava de lado a IA
        val turn = runCatching {
            cr.openInputStream(uri)?.use { android.media.ExifInterface(it).getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1) }
        }.getOrNull() ?: 1
        val mx = android.graphics.Matrix()
        when (turn) {
            2 -> mx.setScale(-1f, 1f)
            3 -> mx.setRotate(180f)
            4 -> mx.setScale(1f, -1f)
            5 -> { mx.setRotate(90f); mx.postScale(-1f, 1f) }
            6 -> mx.setRotate(90f)
            7 -> { mx.setRotate(-90f); mx.postScale(-1f, 1f) }
            8 -> mx.setRotate(-90f)
        }
        if (!mx.isIdentity) bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, mx, true)
        val scale = maxSide.toFloat() / maxOf(bmp.width, bmp.height)
        if (scale < 1f) {
            bmp = Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt(), (bmp.height * scale).toInt(), true)
        }
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 85, out)
        return Attachment(
            name = displayName(uri),
            mime = "image/jpeg",
            base64 = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP),
        )
    }

    private fun loadText(uri: Uri): Attachment {
        val bytes = app.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: error("Não foi possível ler o ficheiro")
        if (bytes.size > 600_000) error("Ficheiro demasiado grande (máximo ~600 KB). Envia só a parte relevante.")
        if (bytes.take(4000).any { it == 0.toByte() }) error("Este ficheiro não é de texto")
        return Attachment(name = displayName(uri), mime = "text/plain", text = String(bytes, Charsets.UTF_8))
    }

    // ---------------- Leitura em voz alta ----------------
    /** Endereco da voz natural do portatil (/tts no servidor de conectores) e a chave. */
    private suspend fun ttsTarget(): Pair<String, String>? {
        val c = _ui.value.connectors.firstOrNull { it.builtIn } ?: return null
        val mcpUrl = connectorUrl(c) ?: return null
        return mcpUrl.removeSuffix("/").removeSuffix("/mcp") + "/tts" to c.auth
    }

    /** Fala com a voz natural do portatil (se ligada) ou com a voz do Android. */
    private fun say(text: String, onDone: () -> Unit) {
        if (!_ui.value.settings.naturalVoice) { speaker.speak(text, onDone); return }
        viewModelScope.launch {
            val t = runCatching { ttsTarget() }.getOrNull()
            if (t == null) speaker.speak(text, onDone) else speaker.speakRemote(t.first, t.second, text, onDone)
        }
    }

    fun speakMessage(id: String, text: String) {
        if (_ui.value.speakingId == id) { stopSpeaking(); return }
        speaker.stop()
        _ui.update { it.copy(speakingId = id) }
        say(speakable(text)) {
            if (_ui.value.speakingId == id) _ui.update { it.copy(speakingId = null) }
        }
    }

    fun stopSpeaking() {
        speaker.stop()
        _ui.update { it.copy(speakingId = null) }
    }

    fun testVoice(rate: Float) {
        speaker.rate = rate
        say("Olá Rui! Esta é a voz do Chat Local.") {}
    }

    // ---------------- Modo de voz ----------------
    fun startVoice() {
        speaker.stop()
        silentCount = 0
        _ui.update { it.copy(voice = VoiceState.LISTENING, listenTick = it.listenTick + 1, voiceInfo = null, speakingId = null) }
    }

    fun resumeListening() {
        speaker.stop()
        silentCount = 0
        _ui.update { it.copy(voice = VoiceState.LISTENING, listenTick = it.listenTick + 1, voiceInfo = null) }
    }

    fun stopVoice() {
        speaker.stop()
        if (_ui.value.streaming) stop()
        _ui.update { it.copy(voice = VoiceState.OFF, voiceInfo = null) }
    }

    fun onVoiceResult(text: String) {
        if (_ui.value.voice != VoiceState.LISTENING) return
        if (text.isBlank()) {
            silentCount++
            if (silentCount >= 3) _ui.update { it.copy(voice = VoiceState.PAUSED) }
            else _ui.update { it.copy(listenTick = it.listenTick + 1) }
            return
        }
        silentCount = 0
        // Comandos de voz (maos-livres): sair, repetir a ultima resposta
        val cmd = text.lowercase().trim().trimEnd('.', '!', '?')
        if (Regex("^(parar|para|sair|sai|termina|terminar|fecha|adeus|obrigado,? (é|e) tudo|obrigada,? (é|e) tudo|chega|acabou)$").matches(cmd)) {
            say("Até já.") {}
            _ui.update { it.copy(voice = VoiceState.OFF, voiceInfo = null) }
            return
        }
        if (Regex("^(repete|repete isso|podes repetir|outra vez|o que disseste)$").matches(cmd)) {
            val ultima = _ui.value.current?.messages?.lastOrNull { it.role == "assistant" }?.displayed()?.content.orEmpty()
            if (ultima.isNotBlank()) { speakForVoice(ultima); return }
        }
        if (send(text)) _ui.update { it.copy(voice = VoiceState.THINKING) }
        else _ui.update { it.copy(voice = VoiceState.PAUSED, voiceInfo = _ui.value.toast) }
    }

    fun onVoiceError(code: Int) {
        _ui.update { it.copy(voice = VoiceState.PAUSED, voiceInfo = "O reconhecimento de voz falhou (código $code). Toca para tentar de novo.") }
    }

    fun voiceUnavailable() {
        _ui.update { it.copy(voice = VoiceState.PAUSED, voiceInfo = "Este telemóvel não tem reconhecimento de voz disponível.") }
    }

    private fun speakForVoice(text: String) {
        _ui.update { it.copy(voice = VoiceState.SPEAKING) }
        say(speakable(text)) {
            if (_ui.value.voice == VoiceState.SPEAKING) {
                silentCount = 0
                _ui.update { it.copy(voice = VoiceState.LISTENING, listenTick = it.listenTick + 1) }
            }
        }
    }

    // ---------------- Escolha do modelo ----------------
    private fun localModels(): List<String> =
        _ui.value.models.filter { it != AUTO_MODEL && !it.startsWith(CLOUD_PREFIX) && !it.contains("embed", true) }

    /** Modelo rapido (tarefas pequenas): o escolhido nas Definicoes ou o mais pequeno instalado. */
    fun fastModelName(): String? {
        val s = _ui.value.settings
        val local = localModels()
        if (s.fastModel.isNotBlank() && s.fastModel in local) return s.fastModel
        return local.firstOrNull { Regex("(?i)[:\\-_](0\\.\\d+b|1b|2b|3b|4b|7b|8b|9b|mini|small)").containsMatchIn(it) }
            ?: local.minByOrNull { Regex("(\\d+)b").find(it)?.groupValues?.get(1)?.toIntOrNull() ?: 999 }
    }

    /** Titulos, rotinas e perguntas simples: o Qwen4 ja esta carregado; chamar tambem o modelo pequeno enchia a RAM e parava tudo. */
    private fun helperModelName(): String? = localModels().firstOrNull { it.startsWith("qwen4") && ':' !in it } ?: fastModelName()

    /** Modelo grande (codigo e analise). */
    fun bigModelName(): String? {
        val s = _ui.value.settings
        val local = localModels()
        return s.defaultModel.takeIf { it in local }
            ?: local.firstOrNull { it.startsWith("qwen3.6") }
            ?: local.maxByOrNull { Regex("(\\d+)b").find(it)?.groupValues?.get(1)?.toIntOrNull() ?: 0 }
    }

    private val CODE_HINT = Regex(
        "(?i)(c[oó]digo|kotlin|java|javascript|\\bjs\\b|html|css|python|script|fun[cç][aã]o|classe|compil|gradle|erro|exception|bug|" +
            "app\\b|apk|cockpit|github|commit|refator|implement|analisa|explica(-me)? (em detalhe|porqu)|compara|plano|resum[eo] (este|o) (documento|ficheiro)|```)"
    )

    /** Modo Automatico: decide entre o modelo rapido e o grande. */
    private fun resolveModel(selected: String, text: String, attachments: List<Attachment>): String {
        if (selected != AUTO_MODEL) return selected
        val fast = fastModelName()
        val big = bigModelName() ?: fast ?: return selected
        val prefer = _ui.value.settings.profile.prefer
        val pick = when {
            prefer == "BIG" -> big
            prefer == "FAST" -> fast ?: big
            attachments.any { !it.isImage } -> big
            attachments.any { it.isImage } -> fast ?: big // o qwen3.5 ve imagens e e mais rapido
            text.length > 350 || CODE_HINT.containsMatchIn(text) -> big
            else -> helperModelName() ?: big
        }
        return pick
    }

    // ---------------- Enviar / receber ----------------
    fun send(text: String, files: List<Attachment>? = null): Boolean {
        val st = _ui.value
        val anexos = files ?: st.attachments
        if (st.streaming) {
            if (st.streamingElsewhere) toast("Ainda há uma resposta a ser gerada noutra conversa. Espera que acabe ou pára-a.")
            else if (text.isNotBlank() || anexos.isNotEmpty()) {
                _ui.update { it.copy(queued = it.queued + Queued(text.trim(), anexos), attachments = emptyList()) }
                AppLog.i("mensagem a meio da resposta: ${text.length} caracteres, ${anexos.size} anexo(s)")
                return true
            }
            return false
        }
        if (text.isBlank() && anexos.isEmpty()) return false
        if (!st.settings.isConfigured && !st.settings.hasCloud) {
            toast("Configura o endereço do servidor nas Definições"); return false
        }
        val chosen = st.selectedModel.ifBlank { st.settings.defaultModel }
        if (chosen.isBlank()) {
            toast("Escolhe um modelo no topo do ecrã"); refreshModels(); return false
        }
        val model = resolveModel(chosen, text, anexos)
        // "Lembra-te que ..." guarda na memoria
        if (st.settings.memoryEnabled) {
            MEMORY_RE.find(text.trim())?.groupValues?.get(2)?.takeIf { it.length > 3 }?.let { addMemory(it) }
        }
        AppLog.i("pergunta: ${text.length} caracteres, ${anexos.size} anexo(s), modelo $model")
        val user = Message(role = "user", content = text.trim(), attachments = anexos)
        val base = st.current ?: Conversation(
            title = makeTitle(user),
            projectId = st.pendingProjectId,
            model = model,
            temporary = st.temporary,
        )
        val conv = base.copy(
            messages = base.messages + user,
            model = model,
            followups = emptyList(),
            updatedAt = System.currentTimeMillis(),
        )
        _ui.update { it.copy(current = conv, attachments = if (files == null) emptyList() else it.attachments, pendingProjectId = null) }
        val quick = if (st.settings.quickCommands && user.attachments.isEmpty()) QuickCommands.match(user.content) else null
        if (quick != null && (quick is QuickAction.WakeLaptop || (quick is QuickAction.Tool && quick.name == "lembrete_criar" && st.settings.phoneReminders) || _ui.value.connectors.any { it.builtIn && it.enabled })) {
            runQuick(conv, quick)
        } else {
            runAssistant(conv, model)
        }
        return true
    }

    // ---------------- Mensagens a meio de uma resposta ----------------
    @Volatile private var cutRound = false      // "Enviar já": corta o que o modelo esta a escrever
    @Volatile private var stopAsked = false     // "Parar": o que esta em espera volta para a caixa de escrita
    @Volatile private var writing = false       // o modelo esta a escrever (e nao uma ferramenta a trabalhar)

    fun removeQueued(id: Long) = _ui.update { it.copy(queued = it.queued.filter { q -> q.id != id }) }

    /** Volta a por a mensagem na caixa de escrita. */
    fun editQueued(q: Queued) = _ui.update { it.copy(queued = it.queued.filter { x -> x.id != q.id }, draft = q.text, attachments = it.attachments + q.attachments) }

    fun consumeDraft() = _ui.update { it.copy(draft = null) }

    /** Nao espera que o modelo acabe a frase. Uma ferramenta a meio (uma compilacao, por exemplo) acaba sempre primeiro. */
    fun deliverNow() {
        if (_ui.value.queued.isEmpty()) return
        if (writing) { cutRound = true; call?.cancel() }
        else toast("Segue assim que este passo acabar")
    }

    /** Tira da fila as mensagens so de texto, para as entregar ja ao modelo. */
    private fun takeQueued(): String {
        var out = ""
        _ui.update { st ->
            out = st.queued.filter { it.attachments.isEmpty() }.joinToString("\n\n") { it.text }
            st.copy(queued = st.queued.filter { it.attachments.isNotEmpty() })
        }
        return out
    }

    /** A resposta acabou: o que ficou na fila segue como mensagem nova; se foi parada ou falhou, volta para a caixa de escrita. */
    private fun flushQueued(convId: String, ok: Boolean) {
        val q = _ui.value.queued
        if (q.isEmpty()) return
        _ui.update { it.copy(queued = emptyList()) }
        val text = q.joinToString("\n\n") { it.text }.trim()
        val files = q.flatMap { it.attachments }
        if (ok && _ui.value.current?.id == convId && send(text, files)) return
        _ui.update { it.copy(draft = text, attachments = it.attachments + files) }
    }

    // ---------------- Comandos rapidos (sem modelo) ----------------
    private fun runQuick(conv: Conversation, action: QuickAction) {
        val assistant = Message(role = "assistant", content = "", model = "Comando rápido")
        stopAsked = false
        _ui.update { it.copy(current = conv.copy(messages = conv.messages + assistant), streaming = true, genConvId = conv.id, bg = null, status = "A executar…") }
        job = viewModelScope.launch {
            var text: String
            var ok = true
            val uses = mutableListOf<ToolUse>()
            try {
                text = when (action) {
                    is QuickAction.WakeLaptop -> wakeLaptop()
                    is QuickAction.Tool -> {
                        val tools = PhoneTools.tools(app, _ui.value.settings).filter { it.name == action.name }.ifEmpty { loadTools().first }
                        val tool = tools.firstOrNull { it.callName == action.name && it.connectorId == PhoneTools.ID || it.callName == action.name && _ui.value.connectors.firstOrNull { c -> c.id == it.connectorId }?.builtIn == true }
                            ?: throw IOException("O conector \"${action.name}\" não está disponível. Vê em Definições › Conectores se está ligado e com os dados preenchidos, e se o portátil está ligado.")
                        val allowed = tool.readOnly || !_ui.value.settings.confirmActions || askConfirm(tool.copy(title = action.label), action.args)
                        if (!allowed) {
                            ok = false
                            "Cancelado."
                        } else {
                            setStatus(action.label + "…")
                            val (res, good) = callConnectorTool(tool, action.args)
                            ok = good
                            uses += ToolUse(tool.title, action.args.toString(), res.take(4000), good)
                            if (good) QuickCommands.format(action.name, res) else "Não correu bem: ${res.take(400)}"
                        }
                    }
                }
            } catch (e: CancellationException) {
                text = "Parado."
            } catch (e: Exception) {
                ok = false
                text = "Não consegui: ${e.message ?: e}"
            }
            updateAssistant(assistant.id) { it.copy(content = text, toolUses = uses, error = false) }
            val quickDone = _ui.value.let { st -> st.current?.takeIf { it.id == conv.id } ?: st.bg?.takeIf { it.id == conv.id } }
            _ui.update { it.copy(streaming = false, genConvId = null, bg = null, status = null, work = null) }
            quickDone?.let { persist(it.copy(updatedAt = System.currentTimeMillis())) }
            if (uses.any { FILE_MARK.containsMatchIn(it.result) }) syncFiles(conv.id, assistant.id)
            if (_ui.value.voice == VoiceState.THINKING) speakForVoice(text)
            flushQueued(conv.id, !stopAsked)
        }
    }

    // ---------------- Portatil: estado, acordar, dormir ----------------
    /** Endereco base do servidor de conectores (sem /mcp) e a chave. */
    private suspend fun laptopTarget(): Pair<String, String>? {
        val c = _ui.value.connectors.firstOrNull { it.builtIn } ?: return null
        val url = connectorUrl(c) ?: return null
        return url.removeSuffix("/").removeSuffix("/mcp") to c.auth
    }

    suspend fun laptopStatus(): Result<JSONObject> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil (lê o código QR do instalador)")
        try {
            laptop.status(base, key)
        } catch (e: IOException) {
            // Se o endereco ativo falhou, volta a escolher entre casa e fora
            activeBase = ""
            resolveLocal()
            val (b2, k2) = laptopTarget() ?: throw e
            if (b2 == base) throw e
            laptop.status(b2, k2)
        }
    }

    suspend fun laptopAction(action: String, service: String = ""): Result<String> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.action(base, key, action, service)
    }

    /** O que se pode limpar no portatil, com os tamanhos. */
    suspend fun laptopCleanable(): Result<List<JSONObject>> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        JSONArray(laptop.call(base, key, "limpar")).let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
    }

    /** Espaco em disco do portatil (medido la; ver espaco.py). */
    suspend fun laptopDisk(): Result<JSONObject> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        JSONObject(laptop.call(base, key, "disco"))
    }

    /** O resumo do telemovel, para a pagina do portatil mostrar os dois. Sem portatil, nao faz falta. */
    suspend fun sendPhoneStorage(info: JSONObject) { safely { laptopPost("disco-telemovel", info) } }

    suspend fun laptopFiles(): Result<org.json.JSONArray> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.files(base, key)
    }

    suspend fun laptopFileText(folder: String, name: String): Result<String> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.fileText(base, key, folder, name)
    }

    // ---------------- Ficheiros das conversas do telemovel ----------------
    private val filesMutex = Mutex()
    private val filePrefs by lazy { app.getSharedPreferences("ficheiros", android.content.Context.MODE_PRIVATE) }

    fun phoneFile(convId: String, name: String): File = File(File(store.filesDir, convId), name)

    fun phoneFiles(convId: String): List<File> =
        File(store.filesDir, convId).listFiles()?.filter { it.isFile && !it.name.endsWith(".parte") }?.sortedByDescending { it.lastModified() }.orEmpty()

    /** Depois de uma resposta: traz para o telemovel os ficheiros novos e mostra-os nessa mensagem. */
    private fun syncFiles(convId: String, messageId: String) {
        viewModelScope.launch {
            pullFiles(convId).onSuccess { names ->
                if (names.isEmpty()) return@onSuccess
                _ui.update { st ->
                    val f = { c: Conversation -> c.copy(messages = c.messages.map { m -> if (m.id == messageId) m.copy(files = (m.files + names).distinct()) else m }) }
                    st.copy(
                        current = st.current?.let { if (it.id == convId) f(it) else it },
                        bg = st.bg?.let { if (it.id == convId) f(it) else it },
                        conversations = st.conversations.map { if (it.id == convId) f(it) else it },
                    )
                }
                val latest = _ui.value.let { st -> st.current?.takeIf { it.id == convId } ?: st.bg?.takeIf { it.id == convId } ?: st.conversations.firstOrNull { it.id == convId } }
                if (latest != null && !latest.temporary && _ui.value.genConvId != convId) store.saveLater(latest)
                val apk = names.lastOrNull { it.endsWith(".apk", true) }?.let { phoneFile(convId, it) }?.takeIf { it.isFile }
                if (apk != null && _ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "APK pronto", "${apk.name}\nEstá em Transferências › Chat Local. ${latest?.title.orEmpty()}", convId)
                toast(if (names.size == 1) "${names[0]} guardado no telemóvel" else "${names.size} ficheiros guardados no telemóvel")
            }.onFailure { toast("O ficheiro ficou no portátil; passa para o telemóvel quando houver ligação") }
        }
    }

    /** Ao abrir a app: traz o que tenha ficado por trazer (rede em baixo, app fechada a meio). */
    private fun syncAllFiles() {
        if (_ui.value.connectors.none { it.builtIn && it.enabled }) return
        viewModelScope.launch {
            loaded.join()
            val all = runCatching { listLaptop() }.getOrNull() ?: return@launch
            _ui.value.conversations.filter { !it.fromLaptop && !it.temporary }.forEach { pullFiles(it.id, all) }
        }
    }

    private suspend fun listLaptop(): List<JSONObject> = laptopFiles().getOrThrow().let { a -> (0 until a.length()).map { a.getJSONObject(it) } }

    /** Guarda na app (e em Transferências › Chat Local) os ficheiros desta conversa que mudaram. Devolve os nomes. */
    suspend fun pullFiles(convId: String, listing: List<JSONObject>? = null): Result<List<String>> = safely {
        val st = _ui.value
        val conv = st.current?.takeIf { it.id == convId } ?: st.bg?.takeIf { it.id == convId } ?: st.conversations.firstOrNull { it.id == convId }
        if (conv == null || conv.temporary || conv.fromLaptop) return@safely emptyList()
        val (base, key) = laptopTarget() ?: return@safely emptyList()
        filesMutex.withLock {
            val folders = phoneFoldersFor(conv)
            val newest = LinkedHashMap<String, Pair<String, Long>>()
            (listing ?: listLaptop()).filter { it.optString("pasta") in folders }.forEach { g ->
                val fs = g.optJSONArray("ficheiros") ?: return@forEach
                for (i in 0 until fs.length()) {
                    val f = fs.getJSONObject(i)
                    val n = f.optString("nome")
                    val t = f.optLong("mtime")
                    if (n.isNotBlank() && '/' !in n && '\\' !in n && !n.startsWith("..") && t > (newest[n]?.second ?: 0L)) newest[n] = g.optString("pasta") to t
                }
            }
            val saved = mutableListOf<String>()
            for ((name, src) in newest) {
                val dest = phoneFile(convId, name)
                if (dest.isFile && dest.lastModified() / 1000 == src.second) continue
                dest.parentFile?.mkdirs()
                laptop.download(base, key, src.first, name, dest) { }
                dest.setLastModified(src.second * 1000)
                withContext(Dispatchers.IO) { publish(convId, dest) }
                runCatching { laptop.received(base, key, src.first, name, src.second) }
                saved += name
            }
            saved
        }
    }

    /** Copia visivel fora da app, em Transferências › Chat Local. Uma versao nova substitui a anterior. */
    private fun publish(convId: String, f: File) {
        if (Build.VERSION.SDK_INT < 29) return
        val k = "$convId/${f.name}"
        val write = { u: Uri -> app.contentResolver.openOutputStream(u, "wt")?.use { o -> f.inputStream().use { it.copyTo(o) } } != null }
        val old = filePrefs.getString(k, null)
        if (old != null && runCatching { write(Uri.parse(old)) }.getOrDefault(false)) return
        runCatching {
            val v = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, f.name)
                put(MediaStore.Downloads.MIME_TYPE, mimeOf(f.name))
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Chat Local")
            }
            val u = app.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v) ?: return
            if (write(u)) filePrefs.edit().putString(k, u.toString()).apply()
        }
    }

    /** Poe um ficheiro em Transferencias > Chat Local, para se abrir fora da app. */
    suspend fun toDownloads(f: File) = withContext(Dispatchers.IO) { publish("portatil", f) }

    /** Traz um ficheiro do portatil para a app (pasta temporaria partilhavel). */
    suspend fun fetchLaptopFile(folder: String, name: String, progress: (Int) -> Unit): Result<File> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        val f = File(File(app.cacheDir, "partilha").apply { mkdirs() }, name.replace(Regex("[^A-Za-z0-9._-]"), "_"))
        laptop.download(base, key, folder, name, f, progress)
        f
    }

    /** Endereco da pagina do Monitor (recursos do portatil e velocidade dos modelos). */
    suspend fun laptopPageUrl(page: String, query: String = ""): String? {
        val (base, key) = laptopTarget() ?: return null
        return "$base/estado/$page?k=${java.net.URLEncoder.encode(key, "UTF-8")}" + if (query.isBlank()) "" else "&$query"
    }

    private suspend fun laptopPost(path: String, body: JSONObject): String {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        return laptop.call(base, key, path, body.toString())
    }

    /** Conectores do portatil: quais estao ligados e o que falta preencher. */
    suspend fun laptopConnectors(change: JSONObject? = null): Result<JSONArray> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        JSONArray(laptop.call(base, key, "conectores", change?.toString())).also { if (change != null) toolsCacheKey = "" }
    }

    suspend fun testLaptopConnector(id: String): Result<String> = safely { JSONObject(laptopPost("conector-testar", JSONObject().put("id", id))).optString("resultado") }

    /** O que o portatil esta a fazer agora (respostas e imagens). */
    suspend fun laptopQueue(): Result<List<JSONObject>> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        JSONArray(laptop.call(base, key, "fila")).let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
    }

    fun stopLaptopJob(id: String) {
        viewModelScope.launch { toast(safely { JSONObject(laptopPost("parar", JSONObject().put("id", id))).optString("resultado") }.getOrElse { "Não consegui parar: ${it.message}" }) }
    }

    suspend fun laptopFilesTabUrl(): String? {
        val (base, key) = laptopTarget() ?: return null
        return "$base/estado/aba-ficheiros?k=${java.net.URLEncoder.encode(key, "UTF-8")}"
    }

    /** Endereco para abrir o ficheiro no navegador (as paginas HTML correm isoladas). */
    suspend fun laptopFileUrl(folder: String, name: String, download: Boolean): String? {
        val (base, key) = laptopTarget() ?: return null
        val enc = { t: String -> java.net.URLEncoder.encode(t, "UTF-8") }
        return "$base/estado/ficheiro?k=${enc(key)}&c=${enc(folder)}&n=${enc(name)}" + if (download) "&dl=1" else ""
    }

    suspend fun laptopModels(): Result<JSONObject> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.models(base, key)
    }

    suspend fun laptopInstallModels(choice: JSONObject): Result<String> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.installModels(base, key, choice)
    }

    suspend fun laptopUpdateInfo(force: Boolean = false): Result<JSONObject> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.update(base, key, force)
    }

    /** Registos do portatil: nome vazio = lista; senao, as ultimas linhas. */
    suspend fun laptopLogs(name: String = "", lines: Int = 300): Result<JSONObject> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.logs(base, key, name, lines)
    }

    /** Procura o portatil na rede de casa (para emparelhar com o codigo). */
    suspend fun discoverLaptop(): String? = LanScan.findLaptop(app)

    /** Muda o nome e/ou a palavra-passe da conta do chat no portatil (ou em casa / fora). */
    suspend fun changeChatAccount(senhaAtual: String, novaSenha: String?, novoNome: String?): Result<String> = safely {
        val ep = localEndpoint()
        api.changeAccount(ep, senhaAtual, novaSenha, novoNome)
    }

    /** Emparelha com o codigo de 6 digitos mostrado no Painel IA Local. */
    suspend fun pairWithCode(ip: String, code: String): Result<String> = safely {
        val json = laptop.pair(ip.trim(), code)
        withContext(Dispatchers.Main) { importConfig(json) }
    }

    /** Ditado pelo portatil (Whisper). */
    suspend fun transcribe(audio: ByteArray): Result<String> = safely {
        val (base, key) = laptopTarget() ?: throw IOException("Configura primeiro o portátil")
        laptop.transcribe(base, key, audio)
    }

    /** Para os avisos: devolve um problema do portatil, ou null se esta tudo bem (ou se o portatil esta desligado). */
    suspend fun laptopProblem(): String? {
        if (!_ui.value.settings.isConfigured) return null
        val st = laptopStatus().getOrNull()
        if (st == null) {
            // Os conectores nao respondem: so e problema se o chat do portatil responder (portatil ligado)
            activeBase = ""
            return if (resolveLocal() != null) "Os conectores do portátil não respondem." else null
        }
        val sv = st.optJSONObject("servicos") ?: return null
        val off = sv.keys().asSequence().filter { k -> !sv.getJSONObject(k).optBoolean("ativo") }
            .map { k -> sv.getJSONObject(k).optString("nome", k) }.toList()
        return if (off.isEmpty()) null else "Parado no portátil: " + off.joinToString(", ")
    }

    /** Endereco do painel no browser (com a chave). */
    suspend fun laptopPanelUrl(): String? = laptopTarget()?.let { (b, k) -> "$b/estado?k=${Uri.encode(k)}" }

    /** Ecra inicial sem ligacao: tenta acordar o portatil (Wake-on-LAN) e volta a procurar os modelos. */
    fun wakeAndRetry() {
        toast("A acordar o portátil… pode demorar até 1 minuto")
        viewModelScope.launch {
            val r = runCatching { wakeLaptop() }.getOrElse { "Falhou: ${it.message}" }
            toast(r)
            refreshModels()
        }
    }

    suspend fun wakeLaptop(): String {
        val s = _ui.value.settings
        val macs = WakeOnLan.parseMacs(s.laptopMacs)
        // IP do portatil na rede de casa (do endereco da ligacao "Casa"): envia tambem diretamente para ele
        val ipCasa = runCatching { java.net.URI(s.baseUrl.trim()).host.orEmpty() }.getOrDefault("")
        val diretos = listOf(ipCasa).filter { Regex("^(10\\.|192\\.168\\.|172\\.(1[6-9]|2\\d|3[01])\\.)").containsMatchIn(it) }
        // A direcao da rede (ex.: 192.168.1.255) calcula-se a partir do IP se o QR nao a trouxe
        val bc = s.laptopBroadcast.ifBlank { diretos.firstOrNull()?.substringBeforeLast('.')?.plus(".255").orEmpty() }
        // O portatil ja esta acordado mas a IA esta parada (ex.: o Windows reiniciou): nao adianta acordar, espera que a IA arranque
        val casa = diretos.firstOrNull()
        if (casa != null && probeHome(casa) == 1) {
            _ui.update { it.copy(status = "O portátil está ligado; a IA Local está a arrancar…") }
            try {
                for (i in 0 until 36) {   // ate 3 minutos (a tarefa do instalador religa a IA a cada 2 minutos)
                    kotlinx.coroutines.delay(5_000)
                    if (probeHome(casa) == 2) return "A IA Local já está a responder."
                }
            } finally { _ui.update { it.copy(status = null) } }
            return "O portátil está ligado, mas a IA Local não arrancou em 3 minutos. Se o Windows reiniciou e o instalador ainda não foi atualizado, entra na conta do Windows ou abre \"IA Local\" no portátil."
        }
        WakeOnLan.send(macs, bc, diretos)
        // Confirma se acordou (ate 90 s) e volta a enviar o sinal a meio
        for (i in 0 until 18) {
            kotlinx.coroutines.delay(5_000)
            if (laptopStatus().isSuccess) return "O portátil acordou e está a responder."
            if (casa != null && probeHome(casa) >= 1) return "O portátil acordou; a IA Local está a ficar pronta."
            if (i == 3 || i == 7 || i == 12) runCatching { WakeOnLan.send(macs, bc, diretos) }
        }
        return "Enviei o sinal, mas o portátil não respondeu em 90 segundos. Só funciona com o telemóvel no Wi-Fi de casa (fora de casa o sinal não chega). Se o portátil estava hibernado, desligado ou sem bateria, tens de carregar no botão."
    }

    // ---------------- Rotinas ----------------
    fun routineById(id: String): Routine? = _ui.value.routines.firstOrNull { it.id == id } ?: store.loadRoutines().firstOrNull { it.id == id }

    fun saveRoutine(r: Routine) {
        val list = _ui.value.routines.let { l -> if (l.any { it.id == r.id }) l.map { if (it.id == r.id) r else it } else l + r }
        store.saveRoutines(list)
        _ui.update { it.copy(routines = list) }
        Routines.schedule(app, r)
    }

    fun deleteRoutine(id: String) {
        val list = _ui.value.routines.filterNot { it.id == id }
        store.saveRoutines(list)
        _ui.update { it.copy(routines = list) }
        Routines.cancel(app, id)
    }

    /** Guarda o resultado e agenda a proxima vez. */
    fun markRoutineRun(r: Routine, result: String) {
        val cur = routineById(r.id) ?: r
        val upd = cur.copy(lastRun = System.currentTimeMillis(), lastResult = result.take(2000))
        val list = _ui.value.routines.map { if (it.id == upd.id) upd else it }
        store.saveRoutines(list)
        _ui.update { it.copy(routines = list) }
        Routines.schedule(app, upd)
    }

    /** Corre uma rotina: o modelo responde ao pedido, podendo usar so ferramentas de leitura. */
    suspend fun runRoutine(r: Routine): String {
        val s = _ui.value.settings
        if (!s.isConfigured) throw IOException("Configura primeiro o portátil e o modelo")
        if (activeBase.isBlank()) resolveLocal() ?: throw IOException("O portátil não está a responder")
        if (_ui.value.models.isEmpty()) {
            // Em segundo plano (rotina) a lista de modelos pode ainda nao existir
            val avail = resolveLocal()?.second.orEmpty().filterNot { it.contains("embed", true) }
            if (avail.isNotEmpty()) _ui.update { it.copy(models = avail) }
        }
        val model = (helperModelName() ?: s.defaultModel.ifBlank { _ui.value.selectedModel }).removePrefix(CLOUD_PREFIX)
        if (model.isBlank() || model == AUTO_MODEL) throw IOException("Escolhe o modelo rápido nas Definições")
        val ep = localEndpoint()
        val tools = if (_ui.value.connectors.any { it.enabled }) runCatching { loadTools().first }.getOrDefault(emptyList()).filter { it.readOnly && it.name !in PhoneTools.NOT_IN_ROUTINES } else PhoneTools.tools(app, s).filter { it.readOnly && it.name !in PhoneTools.NOT_IN_ROUTINES }
        val toolsJson = if (tools.isEmpty()) null else toolsToJson(tools)
        val now = java.text.SimpleDateFormat("EEEE, d 'de' MMMM 'de' yyyy, HH:mm", java.util.Locale.forLanguageTag("pt-PT")).format(java.util.Date())
        val msgs = JSONArray()
            .put(JSONObject().put("role", "system").put("content",
                "És o assistente pessoal do Rui. Esta é a rotina automática \"${r.name}\" e a resposta vai aparecer numa notificação do telemóvel. " +
                    "Agora é $now. Responde em português de Portugal, em texto simples (sem markdown), no máximo 4 frases curtas. " +
                    "Usa as ferramentas para obter dados reais; nunca inventes valores. " +
                    (if (r.onlyImportant) "Se não houver nada importante a avisar segundo o pedido, responde apenas: OK. " else "") +
                    "/no_think"))
            .put(JSONObject().put("role", "user").put("content", r.prompt))
        repeat(5) { round ->
            val calls = sortedMapOf<Int, PendingCall>()
            val out = StringBuilder()
            val c = api.newChatCall(ep, model, msgs, 0.3f, false, if (round < 4) toolsJson else null)
            api.stream(c) { d ->
                synchronized(out) {
                    out.append(d.content)
                    d.toolCalls.forEach { tc ->
                        val pc = calls.getOrPut(tc.index) { PendingCall(tc.id, tc.name) }
                        if (tc.id.isNotBlank()) pc.id = tc.id
                        if (tc.name.isNotBlank()) pc.name = tc.name
                        pc.args.append(tc.arguments)
                    }
                }
            }
            if (calls.isEmpty()) return speakable(out.toString()).trim().ifBlank { "OK" }
            val tc = JSONArray()
            calls.values.forEach { pc ->
                if (pc.id.isBlank()) pc.id = "call_" + newIdShort()
                tc.put(JSONObject().put("id", pc.id).put("type", "function")
                    .put("function", JSONObject().put("name", pc.name).put("arguments", pc.args.toString().ifBlank { "{}" })))
            }
            msgs.put(JSONObject().put("role", "assistant").put("content", out.toString()).put("tool_calls", tc))
            for (pc in calls.values) {
                val tool = tools.firstOrNull { it.name == pc.name }
                val res = if (tool == null) "Ferramenta não disponível nas rotinas (só leitura)." else {
                    val args = runCatching { JSONObject(pc.args.toString().ifBlank { "{}" }) }.getOrElse { JSONObject() }
                    runCatching { callConnectorTool(tool, args).first }.getOrElse { "Falhou: ${it.message}" }
                }
                msgs.put(JSONObject().put("role", "tool").put("tool_call_id", pc.id).put("content", res.take(6000)))
            }
        }
        return "A rotina não chegou a uma resposta."
    }

    private fun newIdShort() = java.util.UUID.randomUUID().toString().take(8)

    fun stop() {
        stopAsked = true
        call?.cancel()
        job?.cancel()
    }

    /** Gera de novo a ultima resposta (guarda a anterior como versao). Pode usar outro modelo. */
    fun regenerate(model: String? = null) {
        val st = _ui.value
        if (st.streaming) return
        val c = st.current ?: return
        val idx = c.messages.indexOfLast { it.role == "user" }
        if (idx < 0) return
        val old = c.messages.getOrNull(idx + 1)?.takeIf { it.role == "assistant" }
        val versions = old?.let { m -> m.versions + m.current() }.orEmpty()
        val useModel = model ?: resolveModel(
            st.selectedModel.ifBlank { c.model },
            c.messages[idx].content,
            c.messages[idx].attachments,
        )
        val trimmed = c.copy(messages = c.messages.subList(0, idx + 1), model = useModel, followups = emptyList())
        _ui.update { it.copy(current = trimmed) }
        runAssistant(trimmed, useModel, versions)
    }

    fun retryWithCloud() {
        val s = _ui.value.settings
        if (!s.hasCloud) { toast("Configura o modelo da nuvem nas Definições"); return }
        regenerate(CLOUD_PREFIX + s.cloudModel.trim())
    }

    /** Volta a por a mensagem na caixa de texto e apaga o que veio depois. Devolve o texto. */
    fun editMessage(messageId: String): String? {
        val st = _ui.value
        if (st.streaming) return null
        val c = st.current ?: return null
        val idx = c.messages.indexOfFirst { it.id == messageId }
        if (idx < 0) return null
        val msg = c.messages[idx]
        val trimmed = c.copy(messages = c.messages.subList(0, idx), updatedAt = System.currentTimeMillis(), followups = emptyList())
        persist(trimmed)
        _ui.update { it.copy(current = trimmed, attachments = msg.attachments) }
        return msg.content
    }

    private fun emptyAnswer(stopped: Boolean, uses: List<ToolUse>): String {
        val done = if (uses.isEmpty()) "" else "\n\nO que já foi feito:\n" + uses.groupBy { it.name }.entries.joinToString("\n") { (n, l) ->
            "- $n" + (if (l.size > 1) " (${l.size} vezes)" else "") + (l.count { !it.ok }.takeIf { it > 0 }?.let { ", $it com erro" } ?: "")
        }
        return (if (stopped) "*Resposta parada.*" else "O modelo acabou sem escrever a resposta.") + done + (if (stopped) "" else "\n\nEscreve «continua» para seguir a partir daqui.")
    }

    /** O portatil tem outro pedido a meio? Na duvida (nao se consegue saber), considera-se que sim. */
    private suspend fun laptopIsBusy(): Boolean = runCatching {
        val (base, key) = laptopTarget() ?: return true
        JSONArray(laptop.call(base, key, "fila")).length() > 0
    }.getOrDefault(true)

    /** A ligacao caiu (nao e o servidor a responder com um erro, nem uma ferramenta que demorou de mais). */
    private fun isDropped(e: Throwable): Boolean =
        e is java.net.SocketException || e is UnknownHostException || e is java.io.EOFException ||
            (e is SocketTimeoutException && e.message.orEmpty().contains("connect")) ||
            e.message.orEmpty().contains("unexpected end of stream") || (e.cause?.let { isDropped(it) } ?: false)

    private fun isConnectionError(e: Throwable): Boolean =
        e is ConnectException || e is SocketTimeoutException || e is UnknownHostException || e is NoRouteToHostException ||
            (e.cause?.let { isConnectionError(it) } ?: false)

    private fun runAssistant(conv: Conversation, model: String, versions: List<Alt> = emptyList(), resume: PendingJob? = null) {
        val assistant = if (resume != null) Message(id = resume.assistantId, role = "assistant", content = resume.text, model = model, toolUses = resume.uses)
            else Message(role = "assistant", content = "", model = model, versions = versions)
        stopAsked = false
        // Guarda ja a pergunta e o ponto de partida: antes, se o Android fechasse a app a meio, perdia-se tudo, ate a mensagem
        val keep = !conv.temporary
        if (keep) {
            if (versions.isEmpty()) store.saveLater(conv)     // ao gerar de novo, a resposta antiga so sai do disco quando houver outra
            PendingJob.running = true
            val first = resume ?: PendingJob(conv.id, model, assistant.id)
            viewModelScope.launch(Store.disk) { runCatching { first.save(app) }.onFailure { AppLog.e("guardar o trabalho", it) } }
            PendingJob.watch(app)
        }
        _ui.update { it.copy(current = conv.copy(messages = conv.messages + assistant), streaming = true, genConvId = conv.id, bg = null, status = null) }
        GenerationService.start(app, "A gerar resposta…")

        job = viewModelScope.launch {
            val text = StringBuilder(resume?.text.orEmpty())
            val think = StringBuilder()
            var qwenPaused = false
            var stopped = false
            val toolUses = resume?.uses.orEmpty().toMutableList()
            var saved = resume ?: PendingJob(conv.id, model, assistant.id)
            var lastUi = 0L
            var aliveAt = android.os.SystemClock.elapsedRealtime()
            var inTool = false
            // Se nada acontece ha muito tempo, avisa em vez de deixar o telemovel calado
            val stall = viewModelScope.launch {
                var told = false
                while (true) {
                    delay(30_000)
                    val quiet = (android.os.SystemClock.elapsedRealtime() - aliveAt) / 60_000
                    if (quiet < (if (inTool) 14 else 8)) { told = false; continue }
                    if (told) continue
                    told = true
                    AppLog.i("sem novidades ha $quiet minutos")
                    if (_ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "Parece encravado", "Há $quiet minutos sem novidades. Abre a app para veres ou parares.", conv.id)
                }
            }
            var firstAt = 0L
            var usage = 0
            var err: String? = null
            var isCloud = model.startsWith(CLOUD_PREFIX)
            var realModel = model.removePrefix(CLOUD_PREFIX)
            // O portatil responde a um pedido de cada vez: se ha outro a frente, mostra qual e deixa para-lo
            val watcher = viewModelScope.launch {
                delay(5000)
                while (firstAt == 0L && !isCloud) {
                    val mine = setOfNotNull("app-${conv.id}", conv.remoteId)
                    val other = laptopQueue().getOrNull()?.firstOrNull { it.optString("conversa") !in mine && it.optString("fase").startsWith("a ") }
                    _ui.update { st ->
                        st.copy(laptopBusy = other?.let { o ->
                            val s = if (o.isNull("segundos")) 0 else o.optInt("segundos")
                            o.optString("id") to "«${o.optString("pedido").ifBlank { "outro pedido" }}»" + (if (s >= 90) " (há ${s / 60} min)" else if (s > 0) " (há $s s)" else "")
                        })
                    }
                    delay(4000)
                }
                _ui.update { it.copy(laptopBusy = null) }
            }
            try {
                if (resume == null) prepareContext()
                setStatus(null)
                val cur = _ui.value.current ?: return@launch
                val history = cur.messages.filter { it.id != assistant.id }
                val s = _ui.value.settings
                var ep = if (isCloud) Endpoint.cloud(s) else {
                    val ok = activeBase.isNotBlank() || resolveLocal() != null
                    if (!ok && s.hasCloud && s.cloudFallback) {
                        // Portatil indisponivel: usa o modelo da nuvem
                        isCloud = true
                        realModel = s.cloudModel.trim()
                        updateAssistant(assistant.id) { it.copy(model = CLOUD_PREFIX + realModel) }
                        toast("Portátil indisponível: a responder com o modelo da nuvem")
                        Endpoint.cloud(s)
                    } else localEndpoint()
                }
                // Editar fotos: com uma foto anexada (ou a continuar a imagem anterior) o pedido vai para o editor do portatil,
                // mesmo que o modelo escolhido seja o Flux, que so cria imagens novas e ignorava a foto
                val aAnimar = if (isCloud || resume != null) null else withContext(Dispatchers.IO) { imagemAAnimar(history, realModel) }
                val aEditar = if (aAnimar != null) listOf(aAnimar) else if (isCloud || resume != null) emptyList() else withContext(Dispatchers.IO) { imagensAEditar(history, realModel) }
                if (aAnimar != null) {
                    realModel = VIDEO_MODEL
                    updateAssistant(assistant.id) { it.copy(model = realModel) }
                } else if (aEditar.isNotEmpty()) {
                    // O FLUX 3, se estiver instalado; o Qwen-Image-Edit quando e escolhido no seletor
                    if (realModel != EDIT_MODEL && FLUX3_MODEL in _ui.value.models) realModel = FLUX3_MODEL else realModel = EDIT_MODEL
                    updateAssistant(assistant.id) { it.copy(model = realModel) }
                }
                // Pedir uma imagem nova no chat normal: vai logo para o portatil com as palavras do utilizador. Antes o modelo de texto
                // resumia-as numa descricao dele, e perdiam-se pormenores, o texto e o formato
                val pedidoImagem = if (isCloud || resume != null || aEditar.isNotEmpty()) "" else imagemNova(history, realModel)
                if (pedidoImagem.isNotEmpty()) {
                    if (!realModel.startsWith("ia_local_media.")) realModel = IMAGE_MODEL
                    updateAssistant(assistant.id) { it.copy(model = realModel) }
                }
                // Conectores disponiveis (servidor MCP no portatil)
                val tools: List<McpTool> = if (aEditar.isEmpty() && pedidoImagem.isEmpty() && s.connectorsEnabled && (_ui.value.connectors.any { it.enabled } || PhoneTools.tools(app, s).isNotEmpty())) {
                    setStatus("A ligar aos conectores…")
                    val (list, failed) = loadTools()
                    setStatus(null)
                    if (failed.isNotEmpty()) toast("Conectores indisponíveis: " + failed.joinToString("; ").take(200))
                    list
                } else emptyList()
                // /imagem descricao: gera logo a imagem, sem passar pelo modelo de texto
                val lastUser = history.lastOrNull { it.role == "user" }?.content.orEmpty()
                if (resume == null && pedidoImagem.isEmpty() && lastUser.startsWith("/imagem", ignoreCase = true)) {
                    val desc = lastUser.substringAfter(' ', "").trim()
                    // Com uma imagem anexada, /imagem <instrução> transforma essa imagem em vez de gerar uma nova
                    val anexo = history.lastOrNull { it.role == "user" }?.attachments?.firstOrNull { it.isImage }
                    if (anexo != null) {
                        if (desc.isBlank()) throw IOException("Escreve o que queres mudar na imagem depois de /imagem")
                        setStatus("A transformar a imagem…")
                        val bytes = Base64.decode(anexo.base64.orEmpty(), Base64.NO_WRAP)
                        val (w, h) = imageSize(bytes)
                        val img = transformWith(bytes, "anexo.jpg", "", w, h, desc, 0.55f) { m -> setStatus(m) }
                        updateAssistant(assistant.id) { it.copy(images = it.images + img.file) }
                        synchronized(text) { text.append("Aqui está a imagem transformada.") }
                        return@launch
                    }
                    if (desc.isBlank()) throw IOException("Escreve a descrição depois de /imagem")
                    setStatus("A gerar a imagem…")
                    val img = produceImage(desc, "", 1024, 1024, imageEngineFor(), null) { m -> setStatus(m) }
                    updateAssistant(assistant.id) { it.copy(images = it.images + img.file) }
                    synchronized(text) { text.append("Aqui está a imagem.") }
                    return@launch
                }
                // Imagem anexada + pedido para a alterar ("adiciona ovelhas...", "tira o fundo"): edita mesmo essa imagem no portatil
                run {
                    if (aEditar.isNotEmpty() || resume != null) return@run
                    val ultimo = history.lastOrNull { it.role == "user" } ?: return@run
                    val anexo = ultimo.attachments.firstOrNull { it.isImage } ?: return@run
                    if (!pedidoEditarImagem(ultimo.content)) return@run
                    if (!s.isConfigured || comfyBase() == null) return@run
                    setStatus("A editar a imagem no portátil…")
                    val bytes = Base64.decode(anexo.base64.orEmpty(), Base64.NO_WRAP)
                    val (w, h) = imageSize(bytes)
                    // O editor segue melhor instrucoes com contexto: mantem a pessoa e o enquadramento e aplica o pedido (incluindo estilos)
                    val instr = "Edit this photo as requested, keeping the same people, faces and composition. Request (Portuguese): " + ultimo.content.trim()
                    val img = transformWith(bytes, "anexo.jpg", "", w, h, instr, 0.7f) { m -> setStatus(m) }
                    updateAssistant(assistant.id) { it.copy(images = it.images + img.file) }
                    synchronized(text) { text.append("Aqui está a tua imagem editada. Fica também guardada em Imagens, na app.") }
                    return@launch
                }
                val imageTool = aEditar.isEmpty() && pedidoImagem.isEmpty() && s.imagesInChat && (s.isConfigured || s.imageEngine == ImageEngine.CLOUD)
                val toolsJson = toolsToJson(tools).also { if (imageTool) it.put(IMAGE_TOOL_JSON) }
                val payload = if (resume != null) JSONArray(resume.payload) else if (aEditar.isNotEmpty()) editPayload(lastUser, aEditar, history) else if (pedidoImagem.isNotEmpty()) editPayload(pedidoImagem, emptyList(), history) else buildPayload(history, cur.projectId, isCloud, tools.isNotEmpty(), imageTool)
                if (resume != null) payload.put(JSONObject().put("role", "user").put("content", "[A app fechou-se a meio e voltou a abrir. Continua o trabalho de onde ias, sem repetir o que já está feito." +
                    (if (resume.doing.isBlank()) "" else " Estavas a meio de: ${resume.doing}. Não se sabe se chegou a ser feito: confirma antes de repetir.") + "]"))
                var leuEmail = history.any { m -> m.toolUses.any { it.name.startsWith("E-mail") } } || toolUses.any { it.name.startsWith("E-mail") }
                var viaProxy = true
                var attempt = 0
                var round = resume?.round ?: 0
                var emptyTries = 0
                var pushed = false           // ja se lhe disse uma vez para comecar
                var checks = 0               // quantas vezes se conferiu a lista do pedido
                var usesAtCheck = 0
                val steps = WorkRules.list(history)
                val canCode = tools.any { it.callName == "github_editar" }
                var noTools = false          // ja so falta a resposta em texto
                val repeats = WorkRules.Repeats()
                val asked = WorkRules.request(history)
                var buildAsked = false       // ja se lhe disse que o APK ficou atrasado
                var lastSteps = false        // ja se deram os passos extra para compilar
                // Um projeto criado de raiz gasta ~20 passos so a escrever os ficheiros
                var maxRounds = if (toolUses.any { it.name == WorkRules.CREATE && it.ok }) MAX_NEW_PROJECT_ROUNDS else MAX_TOOL_ROUNDS
                if (round >= maxRounds) maxRounds = round + 1
                var lastCalls = ""
                var sameCalls = 0
                var waiting = false     // a ultima ferramenta pediu para ser chamada outra vez
                var repeated = false
                var modelFallback = false
                var modelRetry = false
                var gpuTry = 0
                var ramTry = 0
                var linkDrops = 0
                while (true) {
                    val calls = sortedMapOf<Int, PendingCall>()
                    val roundText = StringBuilder()
                    val offerTools = (tools.isNotEmpty() || imageTool) && round < maxRounds && !noTools
                    var finish = ""
                    val roundAt = android.os.SystemClock.elapsedRealtime()
                    val c = api.newChatCall(ep, realModel, payload, s.profile.temperature ?: s.temperature, s.thinking && emptyTries == 0, if (offerTools) toolsJson else null, viaProxy, if (conv.fromLaptop && conv.remoteId != null) conv.remoteId else "app-${conv.id}")
                    call = c
                    cutRound = false
                    writing = true
                    try {
                        api.stream(c) { d ->
                            if (d.completionTokens > 0) usage = d.completionTokens
                            if (d.finish.isNotBlank()) finish = d.finish
                            if (d.toolCalls.isNotEmpty()) synchronized(text) {
                                d.toolCalls.forEach { tc ->
                                    val pc = calls.getOrPut(tc.index) { PendingCall(tc.id, tc.name) }
                                    if (tc.id.isNotBlank()) pc.id = tc.id
                                    if (tc.name.isNotBlank()) pc.name = tc.name
                                    pc.args.append(tc.arguments)
                                }
                            }
                            if (d.content.isEmpty() && d.reasoning.isEmpty()) return@stream
                            val now = System.currentTimeMillis()
                            val snap = synchronized(text) {
                                if (firstAt == 0L) firstAt = now
                                text.append(d.content)
                                roundText.append(d.content)
                                think.append(d.reasoning)
                                if (now - lastUi > 50) text.toString() to think.toString() else null
                            }
                            if (snap != null) {
                                aliveAt = android.os.SystemClock.elapsedRealtime()
                                lastUi = now
                                updateAssistant(assistant.id) { it.copy(content = snap.first, thinking = snap.second) }
                            }
                        }
                        writing = false
                        ramTry = 0
                    } catch (e: IOException) {
                        writing = false
                        if (cutRound) {
                            // "Enviar já": o que estava a ser escrito fica por ali e o pedido segue com o que se acrescentou
                            cutRound = false
                            val partial = synchronized(text) { roundText.isNotBlank() }
                            if (round == 0 && partial && _ui.value.current?.id == conv.id) break   // resposta normal: segue como mensagem nova
                            val extra = takeQueued()
                            if (extra.isBlank()) break
                            AppLog.i("mensagem entregue a meio (resposta cortada), volta ${round + 1}")
                            addToRequest(payload, extra)
                            synchronized(text) {
                                text.setLength((text.length - roundText.length).coerceAtLeast(0))
                                text.append(quoteMine(extra))
                            }
                            updateAssistant(assistant.id) { it.copy(content = text.toString()) }
                            noTools = false; lastCalls = ""; sameCalls = 0; emptyTries = 0
                            continue
                        }
                        val msg = e.message.orEmpty()
                        // O Open WebUI nao deixou usar o atalho direto para o Ollama: tenta pelo caminho normal
                        if (offerTools && viaProxy && ep.openWebUI && firstAt == 0L &&
                            listOf("(401)", "(403)", "(404)", "(405)").any { msg.contains(it) }
                        ) {
                            viaProxy = false
                            continue
                        }
                        // O Qwen4 para a meio quando a RAM do portatil fica curta: largam-se os outros modelos e o Chrome dos testes, e repete-se so este passo
                        if (!isCloud && Regex("RAM (low|critical)").containsMatchIn(msg)) {
                            ramTry++
                            AppLog.i("pouca memória no portátil: tentativa $ramTry, volta ${round + 1}")
                            if (ramTry > 3) throw IOException(RAM_MSG)
                            setStatus("Pouca memória no portátil: a libertar e a repetir…")
                            laptopAction("gpu")
                            delay(5000L * ramTry)
                            // O que ja estava feito nos passos anteriores fica: so se deita fora o bocado que se ia a escrever agora
                            synchronized(text) {
                                text.setLength((text.length - roundText.length).coerceAtLeast(0))
                                if (text.isEmpty()) { think.clear(); firstAt = 0L }
                            }
                            updateAssistant(assistant.id) { it.copy(content = text.toString(), thinking = think.toString()) }
                            setStatus(null)
                            continue
                        }
                        // O Ollama fecha-se a arrancar quando a placa grafica esta cheia (depois de uma imagem, ou com o Qwen4 ligado):
                        // primeiro larga-se o que o ComfyUI guarda; se nao chegar, o Qwen4 faz uma pausa ate ao fim desta resposta
                        if (!isCloud && firstAt == 0L && gpuTry < 2 && !realModel.startsWith("ia_local_media.") && gpuFull(msg)) {
                            gpuTry++
                            setStatus("A libertar a placa gráfica do portátil…")
                            val heavy = gpuTry == 2
                            // Nunca se para o Qwen4 se for ele a responder, ou se estiver a tratar de outro pedido
                            if (heavy && (realModel.startsWith("qwen4") || realModel.startsWith("ia_local_auto") || laptopIsBusy())) throw IOException(GPU_MSG)
                            if (heavy) qwenPaused = true
                            laptopAction(if (heavy) "gpu-pesado" else "gpu")
                            delay(if (heavy) 5000 else 3000)
                            setStatus(null)
                            continue
                        }
                        if (gpuFull(msg)) throw IOException(GPU_MSG)
                        // O modelo escolhido nao esta disponivel agora (ex.: Qwen4 rapido do llama.cpp parado ou em pausa
                        // durante uma edicao de imagem): responde com o Automatico ou outro modelo local, em vez de dar erro
                        if (!isCloud && firstAt == 0L && !modelFallback && Regex("(?i)model .*(not found|was not found)|modelo .*n[aã]o encontrado").containsMatchIn(msg)) {
                            if (!modelRetry) {
                                // O chat do portatil pode ter acabado de arrancar: da-lhe uns segundos antes de trocar de modelo
                                modelRetry = true
                                setStatus("O portátil está a preparar o modelo…")
                                delay(5000)
                                setStatus(null)
                                continue
                            }
                            val alt = _ui.value.models.firstOrNull { it == "ia_local_auto.auto" && it != realModel }
                                ?: _ui.value.models.firstOrNull { it.startsWith("qwen4") && it != realModel }
                                ?: _ui.value.models.firstOrNull { it != realModel && it != AUTO_MODEL && !it.startsWith(CLOUD_PREFIX) && !it.contains("embed", true) && !it.startsWith("ia_local_media") }
                            if (alt != null) {
                                modelFallback = true
                                toast("O $realModel não está disponível agora: respondi com $alt")
                                realModel = alt
                                continue
                            }
                        }
                        // A meio de um trabalho com ferramentas: espera pelo portatil e repete so esta volta
                        if (!isCloud && round > 0 && linkDrops < 4 && !c.isCanceled() && isDropped(e)) {
                            linkDrops++
                            AppLog.i("volta ${round + 1}: ligação perdida (${e.message}), à espera do portátil")
                            ep = waitForLaptop() ?: throw IOException(LOST_MSG)
                            synchronized(text) { text.setLength((text.length - roundText.length).coerceAtLeast(0)) }
                            updateAssistant(assistant.id) { it.copy(content = text.toString()) }
                            continue
                        }
                        // Mudou de rede (casa <-> fora)? Tenta o outro endereco uma vez.
                        val retry = !isCloud && attempt == 0 && firstAt == 0L && !c.isCanceled() && isConnectionError(e)
                        if (!retry) throw e
                        attempt++
                        setStatus("A procurar o portátil…")
                        activeBase = ""
                        ep = resolveLocal()?.first ?: throw e
                        setStatus(null)
                        continue
                    }
                    // O modelo acabou sem escrever resposta (so raciocinou, ou parou depois de uma ferramenta):
                    // repete uma vez sem raciocinio e com um empurrao, em vez de obrigar a perguntar de novo
                    if (round > 0 || calls.isNotEmpty() || roundText.isBlank()) AppLog.i("volta ${round + 1}: ${android.os.SystemClock.elapsedRealtime() - roundAt} ms, ${roundText.length} caracteres, " +
                        "ferramentas ${calls.values.joinToString { it.name }.ifBlank { "nenhuma" }}, fim «$finish», pedido com ${payload.length()} mensagens")
                    if (calls.isEmpty() && roundText.isBlank() && emptyTries < 2 && !c.isCanceled()) {
                        emptyTries++
                        // A segunda vez vai sem ferramentas: so pode mesmo escrever
                        if (emptyTries == 2) noTools = true
                        payload.put(JSONObject().put("role", "user").put("content", if (toolUses.isEmpty()) "Responde agora, de forma direta, ao que te pedi." else "Responde agora em texto: diz o que já fizeste, o resultado, e o que falta para acabar o que te pedi."))
                        setStatus("A pedir a resposta…")
                        continue
                    }
                    // A mesma resposta palavra por palavra (chegou a da-la tres vezes, a pedidos diferentes): pede-se outra, uma vez
                    val dito = roundText.toString().trim()
                    if (calls.isEmpty() && !repeated && !c.isCanceled() && dito.length > 300 &&
                        history.any { it.role == "assistant" && it.id != assistant.id && it.content.contains(dito) }) {
                        repeated = true
                        AppLog.i("resposta igual a uma anterior: pedida outra")
                        synchronized(text) { text.setLength((text.length - roundText.length).coerceAtLeast(0)) }
                        payload.put(JSONObject().put("role", "assistant").put("content", dito))
                        payload.put(JSONObject().put("role", "user").put("content", "Essa resposta é igual a uma que já me deste. Responde ao meu último pedido: o que mudou desde então, o que ficou mesmo por fazer e porquê. Não digas que fizeste o que as ferramentas não confirmaram."))
                        setStatus("A pedir a resposta…")
                        continue
                    }
                    // So disse o que ia fazer, ou pediu licenca para o que ja lhe tinham pedido: comeca ja
                    if (calls.isEmpty() && canCode && offerTools && !pushed && toolUses.isEmpty() && _ui.value.queued.isEmpty() && !c.isCanceled() && WorkRules.holdsBack(history, dito)) {
                        pushed = true
                        AppLog.i("so disse o que ia fazer: pedido para comecar")
                        payload.put(JSONObject().put("role", "assistant").put("content", dito))
                        payload.put(JSONObject().put("role", "user").put("content", WorkRules.START))
                        synchronized(text) { text.append("\n\n") }
                        setStatus("A começar o trabalho…")
                        continue
                    }
                    // O pedido tinha varios pontos: confere-se antes de acabar, e outra vez enquanto for avancando
                    if (calls.isEmpty() && offerTools && steps.size >= 2 && checks < 3 && toolUses.any { it.name.startsWith("GitHub") } && !c.isCanceled() &&
                        (checks == 0 || (toolUses.size > usesAtCheck && Regex("\\bFALTA\\b").containsMatchIn(dito)))) {
                        checks++
                        usesAtCheck = toolUses.size
                        AppLog.i("lista de ${steps.size} pontos: conferir ($checks)")
                        synchronized(text) { text.setLength((text.length - roundText.length).coerceAtLeast(0)) }
                        payload.put(JSONObject().put("role", "assistant").put("content", dito))
                        payload.put(JSONObject().put("role", "user").put("content", WorkRules.check(steps)))
                        lastCalls = ""; sameCalls = 0
                        setStatus("A conferir os ${steps.size} pontos do pedido…")
                        continue
                    }
                    // Mudou codigo e ia acabar sem compilar: entregava um APK que nao tem o que diz ter feito
                    if (calls.isEmpty() && offerTools && canCode && !buildAsked && !c.isCanceled() && WorkRules.needsBuild(toolUses, asked)) {
                        buildAsked = true
                        AppLog.i("codigo mudado depois da ultima compilacao: pedido para compilar")
                        synchronized(text) { text.setLength((text.length - roundText.length).coerceAtLeast(0)) }
                        payload.put(JSONObject().put("role", "assistant").put("content", dito))
                        payload.put(JSONObject().put("role", "user").put("content", WorkRules.COMPILE))
                        lastCalls = ""; sameCalls = 0
                        setStatus("A compilar as últimas alterações…")
                        continue
                    }
                    if (calls.isEmpty() && _ui.value.current?.id != conv.id) {
                        // O utilizador ja esta noutra conversa: o que deixou escrito aqui responde-se nesta mesma resposta
                        val extra = takeQueued()
                        if (extra.isNotBlank()) {
                            payload.put(JSONObject().put("role", "assistant").put("content", roundText.toString()))
                            payload.put(JSONObject().put("role", "user").put("content", extra))
                            synchronized(text) { text.append(quoteMine(extra)) }
                            noTools = false; lastCalls = ""; sameCalls = 0; emptyTries = 0
                            continue
                        }
                    }
                    if (calls.isEmpty() || !offerTools) break

                    // O modelo pediu ferramentas: executa-as e volta a perguntar
                    round++
                    emptyTries = 0
                    val pending = calls.values.toList()
                    // A repetir exatamente o mesmo pedido (chegou a faze-lo centenas de vezes): corta-se, e responde com o que ja tem
                    val sig = pending.joinToString("|") { it.name + it.args }
                    // Compilar e rever pedem para ser chamadas outra vez enquanto o GitHub trabalha: ai repetir e o certo
                    sameCalls = if (sig == lastCalls && !waiting) sameCalls + 1 else 1
                    waiting = false
                    lastCalls = sig
                    if (sameCalls >= 3) { noTools = true; AppLog.i("ferramentas cortadas: a mesma chamada $sameCalls vezes (${pending.first().name})") }
                    val tcArr = JSONArray()
                    pending.forEachIndexed { k, pc ->
                        if (pc.id.isBlank()) pc.id = "call_${round}_$k"
                        tcArr.put(
                            JSONObject().put("id", pc.id).put("type", "function").put(
                                "function",
                                JSONObject().put("name", pc.name).put("arguments", pc.args.toString().ifBlank { "{}" }),
                            )
                        )
                    }
                    payload.put(JSONObject().put("role", "assistant").put("content", roundText.toString()).put("tool_calls", tcArr))
                    var onlyImages = true
                    for (pc in pending) {
                        if (pc.name == IMAGE_TOOL) {
                            val a = runCatching { JSONObject(pc.args.toString().ifBlank { "{}" }) }.getOrElse { JSONObject() }
                            val (w, h) = formatSize(a.optString("formato"))
                            val res = try {
                                setStatus("A gerar a imagem…")
                                val img = produceImage(a.optString("descricao").ifBlank { lastUser }, "", w, h, imageEngineFor(), null) { m -> setStatus(m) }
                                updateAssistant(assistant.id) { it.copy(images = it.images + img.file) }
                                "Imagem gerada e já mostrada ao utilizador." to true
                            } catch (e: CancellationException) {
                                throw e
                            } catch (e: Exception) {
                                onlyImages = false
                                "Não foi possível gerar a imagem: ${e.message}" to false
                            }
                            toolUses += ToolUse("Gerar imagem", a.toString(), res.first, res.second)
                            updateAssistant(assistant.id) { it.copy(toolUses = toolUses.toList()) }
                            payload.put(JSONObject().put("role", "tool").put("tool_call_id", pc.id).put("content", res.first))
                            continue
                        }
                        onlyImages = false
                        val tool = tools.firstOrNull { it.name == pc.name }
                        val args = runCatching { JSONObject(pc.args.toString().ifBlank { "{}" }) }.getOrElse { JSONObject() }
                        val outcome: Pair<String, Boolean> = when {
                            tool == null -> "Ferramenta desconhecida: ${pc.name}" to false
                            // Ler o mesmo duas vezes seguidas nao traz nada de novo: da-se-lhe o empurrao em vez de o deixar as voltas
                            sameCalls == 2 && tool.readOnly && tool.callName.endsWith("_ler") ->
                                "Acabaste de ler exatamente isto e não mudou: está no resultado anterior. Passa à ação: se é para alterar, usa já a ferramenta de editar, com todas as alterações juntas; se não, responde." to true
                            repeats.again(tool.callName, args.toString()) -> WorkRules.AGAIN to true
                            // Depois de ler e-mails confirma-se sempre: um e-mail pode trazer ordens escondidas
                            (s.confirmActions || leuEmail) && !tool.readOnly && !askConfirm(tool, args) ->
                                "O utilizador recusou esta ação. Não a repitas sem ele pedir." to false
                            else -> {
                                setStatus("A usar: ${tool.title}…")
                                aliveAt = android.os.SystemClock.elapsedRealtime(); inTool = true
                                WorkStep.start(tool.callName, tool.title)?.let { setWork(it) }
                                val follow = if (tool.callName == "github_compilar" || tool.callName == "github_rever") viewModelScope.launch { followWork(conv.remoteId?.takeIf { conv.fromLaptop } ?: conv.id) } else null
                                if (tool.callName.startsWith("email_")) leuEmail = true
                                val toolAt = android.os.SystemClock.elapsedRealtime()
                                if (keep && !tool.readOnly && tool.callName !in SAFE_TO_REPEAT) {
                                    saved = saved.copy(doing = listOf(saved.doing, tool.title).filter { it.isNotBlank() }.joinToString(", "))
                                    saveJob(saved)
                                }
                                try {
                                    callOrMessage(tool, args).also { (r, good) ->
                                        AppLog.i("ferramenta ${tool.callName}: ${android.os.SystemClock.elapsedRealtime() - toolAt} ms, ${if (good) "ok" else "ERRO"}, ${r.length} caracteres" +
                                            (if (tool.callName == "pc_executar") ", comando: ${args.optString("comando").replace('\n', ' ').take(160)}" else "") + (if (good) "" else ", ${r.take(200)}"))
                                    }
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (e: Exception) {
                                    AppLog.e("ferramenta ${tool.callName} ao fim de ${android.os.SystemClock.elapsedRealtime() - toolAt} ms: ${e.message}")
                                    ("Erro ao usar o conector: ${e.message}") to false
                                } finally {
                                    follow?.cancel()
                                    inTool = false; aliveAt = android.os.SystemClock.elapsedRealtime()
                                }
                            }
                        }
                        if (outcome.first.startsWith("AINDA A ")) waiting = true
                        if (tool != null) WorkStep.end(tool.callName, outcome.first)?.let { setWork(it) }
                        toolUses += ToolUse(tool?.title ?: pc.name, args.toString(), outcome.first.take(3000), outcome.second)
                        if (WorkRules.changed(toolUses.last())) repeats.clear()
                        if (outcome.second && tool?.title == WorkRules.CREATE) maxRounds = maxOf(maxRounds, MAX_NEW_PROJECT_ROUNDS)
                        updateAssistant(assistant.id) { it.copy(toolUses = toolUses.toList()) }
                        payload.put(JSONObject().put("role", "tool").put("tool_call_id", pc.id).put("content", outcome.first.take(28000)))
                    }
                    setStatus(null)
                    if (onlyImages) {
                        // So imagens: termina ja (evita voltar a carregar o modelo de texto)
                        synchronized(text) { if (text.isBlank()) text.append("Aqui está a imagem.") }
                        break
                    }
                    // O que o utilizador escreveu enquanto se trabalhava entra ja no passo seguinte
                    val extra = takeQueued()
                    if (extra.isNotBlank()) {
                        AppLog.i("mensagem entregue a meio, depois da volta $round")
                        addToRequest(payload, extra)
                        noTools = false; lastCalls = ""; sameCalls = 0
                    }
                    val stuck = repeats.strikes >= 4
                    if ((noTools || stuck || round >= maxRounds) && !lastSteps && canCode && WorkRules.needsBuild(toolUses, asked)) {
                        // Nao acaba com codigo por compilar: mais uns passos, so para isso
                        lastSteps = true; buildAsked = true
                        maxRounds = round + 8
                        noTools = false; lastCalls = ""; sameCalls = 0; repeats.clear()
                        AppLog.i("passos extra para compilar, depois da volta $round")
                        payload.put(JSONObject().put("role", "user").put("content", WorkRules.LAST_STEPS))
                    } else if (stuck && !noTools) {
                        noTools = true
                        AppLog.i("ferramentas cortadas: a repetir leituras e medidas sem mudar nada")
                    }
                    if (noTools || round >= maxRounds) payload.put(JSONObject().put("role", "user").put("content", "Já não podes usar mais ferramentas nesta resposta. Responde em texto: o que fizeste, o resultado, e o que falta."))
                    synchronized(text) {
                        if (text.isNotBlank() && !text.endsWith("\n")) text.append("\n\n")
                        if (extra.isNotBlank()) text.append(quoteMine(extra))
                    }
                    if (extra.isNotBlank()) updateAssistant(assistant.id) { it.copy(content = text.toString()) }
                    if (keep) {
                        saved = saved.copy(text = synchronized(text) { text.toString() }, uses = toolUses.toList(), payload = withContext(Dispatchers.Default) { payload.toString() }, round = round, doing = "", tries = 0, at = System.currentTimeMillis())
                        saveJob(saved)
                    }
                }
            } catch (e: CancellationException) {
                stopped = true   // parado pelo utilizador
            } catch (e: Exception) {
                if (call?.isCanceled() != true) err = e.message ?: e.toString()
            } finally {
                if (stopAsked) stopped = true
                if (keep) {
                    PendingJob.running = false
                    // (sem esperar: num trabalho parado, mudar de fio aqui interrompia o resto do fecho)
                    viewModelScope.launch(Store.disk) { PendingJob.clear(app) }
                }
                stall.cancel()
                watcher.cancel()
                if (qwenPaused) viewModelScope.launch { laptopAction("retomar-llama") }
                _ui.update { it.copy(laptopBusy = null) }
                val finalText = synchronized(text) { text.toString() }
                    .replace(Regex("\\n*\\[Conectores usados nesta resposta:[^\\]]*\\]"), "").trim()
                    .replace(FILE_MARK, "")
                    .replace(Regex("\\n*\uD83D\uDCC1 \\[Abrir os ficheiros desta conversa\\][^\\n]*"), "")   // endereco que so abre no PC
                    .let { t -> if (realModel.startsWith("ia_local_media.") && t.contains("](data:image/")) limparProgresso(t) else t }
                    // As imagens vao para ficheiros: na memoria, 2 a 3 MB cada uma, acabavam por fechar a app
                    .let { t -> if (Media.has(t)) withContext(kotlinx.coroutines.NonCancellable) { withContext(Dispatchers.IO) { Media.store(t) } } else t }
                    // Nunca uma resposta vazia: diz-se o que aconteceu e o que chegou a ser feito
                    .ifBlank { if (err != null || _ui.value.let { st -> (st.current?.messages.orEmpty() + st.bg?.messages.orEmpty()).any { it.id == assistant.id && it.images.isNotEmpty() } }) "" else emptyAnswer(stopped, toolUses) }
                val finalThink = synchronized(text) { think.toString() }
                val genMs = if (firstAt > 0) System.currentTimeMillis() - firstAt else 0L
                val tokens = if (usage > 0) usage else (finalText.length + finalThink.length) / 4
                val failed = err != null && finalText.isBlank()
                updateAssistant(assistant.id) {
                    it.copy(
                        content = if (failed) "Erro: $err" else finalText,
                        thinking = finalThink,
                        error = failed,
                        durationMs = genMs,
                        tokens = tokens,
                        tokensEstimated = usage == 0,
                    )
                }
                AppLog.i("resposta: ${finalText.length} caracteres em $genMs ms, modelo $realModel" + (if (stopped) ", parada por ti" else "") + (if (toolUses.isEmpty()) "" else ", ${toolUses.size} ferramentas") + (err?.let { ", erro: $it" } ?: ""))
                if (err != null && !failed) toast("Resposta interrompida: $err")
                val done = _ui.value.let { st -> st.current?.takeIf { it.id == conv.id } ?: st.bg?.takeIf { it.id == conv.id } }
                _ui.update { it.copy(streaming = false, genConvId = null, bg = null, status = null, work = null) }
                done?.let { persist(it.copy(updatedAt = System.currentTimeMillis())) }
                call = null
                GenerationService.stop(app)
                val s = _ui.value.settings
                if (s.notifications && finalText.isNotBlank() && done != null && !stopped) {
                    val what = WorkStep.summary(toolUses)
                    ChatLocalApp.notifyDone(app, what ?: done.title, (if (what != null) done.title + "\n" else "") + speakable(finalText).take(300), conv.id)
                } else if (s.notifications && failed && !stopped) {
                    ChatLocalApp.notifyDone(app, "A resposta falhou", (err ?: "Erro desconhecido").take(200), conv.id)
                }
                if (_ui.value.voice == VoiceState.THINKING) {
                    speakForVoice(if (failed) "Ocorreu um erro: $err" else finalText)
                }
                if (!failed && finalText.isNotBlank() && !finalText.startsWith("*Resposta parada.*") && done != null) {
                    syncFiles(done.id, assistant.id)
                    pushRemote(_ui.value.current?.takeIf { it.id == done.id } ?: done)
                    postProcess(done.id, model)
                }
                writing = false
                flushQueued(conv.id, !stopped && !failed)
            }
        }
    }

    /** Titulo automatico e perguntas sugeridas, num pedido curto ao mesmo modelo. */
    private fun postProcess(convId: String, model: String) {
        val st = _ui.value
        val s = st.settings
        val c = st.current?.takeIf { it.id == convId } ?: return
        val needTitle = s.autoTitles && !c.titled && c.messages.count { it.role == "user" } == 1
        val needFollow = s.followups && st.voice == VoiceState.OFF
        if (!needTitle && !needFollow) return
        val q = c.messages.lastOrNull { it.role == "user" }?.content.orEmpty().take(800)
        val a = speakable(c.messages.lastOrNull { it.role == "assistant" }?.displayed()?.content.orEmpty()).take(1500)
        val prompt = buildString {
            append("Conversa:\nUtilizador: ").append(q).append("\nAssistente: ").append(a).append("\n\n")
            if (needTitle) append("Cria um título curto para esta conversa (no máximo 6 palavras, em português). ")
            if (needFollow) append("Sugere 3 melhorias concretas ao que o assistente acabou de fazer ou responder, da mais útil para a menos útil (no máximo 14 palavras cada), em português de Portugal, ")
                .append("escritas como se fosse o utilizador a pedir e a começar por um verbo (\"Adiciona…\", \"Melhora…\", \"Corrige…\", \"Muda…\"). Não repitas o que já está feito. ")
            append("Responde só com JSON neste formato: {\"title\": \"...\", \"followups\": [\"...\", \"...\", \"...\"]}")
        }
        viewModelScope.launch {
            val isCloud = model.startsWith(CLOUD_PREFIX)
            val ep = if (isCloud) Endpoint.cloud(s) else localEndpoint()
            // Titulos e sugestoes com o modelo rapido (nao obriga a carregar o grande)
            val useModel = if (isCloud) model.removePrefix(CLOUD_PREFIX) else helperModelName() ?: model
            val txt = try {
                api.complete(ep, useModel, "Respondes apenas com JSON válido, sem mais texto.", prompt, 350)
            } catch (e: Exception) {
                return@launch
            }
            val obj = runCatching {
                JSONObject(txt.substring(txt.indexOf('{'), txt.lastIndexOf('}') + 1))
            }.getOrNull() ?: return@launch
            val title = obj.optString("title").trim().trim('"').take(60)
            val fu = obj.optJSONArray("followups")?.let { arr ->
                (0 until arr.length()).map { arr.optString(it).trim() }.filter { it.isNotBlank() }.take(3)
            }.orEmpty()
            val cur = _ui.value.current?.takeIf { it.id == convId } ?: return@launch
            if (_ui.value.streaming) return@launch
            val n = cur.copy(
                title = if (needTitle && title.isNotBlank()) title else cur.title,
                titled = cur.titled || (needTitle && title.isNotBlank()),
                followups = if (needFollow) fu else cur.followups,
            )
            persist(n)
            if (needTitle && title.isNotBlank()) pushRemote(n)
        }
    }

    /** Com a pesquisa web ligada, "já está?", "continua" ou "cria um jogo" não são coisas para pesquisar. */
    private fun worthSearching(t: String): Boolean {
        val n = QuickCommands.normalize(t)
        if (n.isBlank()) return false
        if (Regex("\\b(pesquisa\\w*|procura na (web|internet|net)|na internet|na web|online)\\b").containsMatchIn(n)) return true
        val vazias = setOf("ja", "esta", "estao", "sim", "nao", "ok", "okay", "certo", "obrigado", "obrigada", "continua", "continuar", "entao", "e", "agora", "pronto", "feito",
            "acabaste", "terminaste", "consegues", "conseguiste", "ola", "bom", "boa", "dia", "tarde", "noite", "isso", "isto", "mais", "faz", "outra", "vez", "podes", "a", "o", "tudo", "bem", "que", "tal",
            "corrige", "tenta", "tentar", "de", "novo", "novamente", "repete", "fiz", "deu", "erro", "outro", "avanca", "segue", "fixe", "perfeito", "otimo", "excelente", "onde", "ficheiro", "ficheiros", "mostra", "da", "me", "falta", "quanto", "tempo")
        if (n.split(' ').all { it in vazias }) return false
        // Isto ve-se com os conectores: a pesquisa so trazia sites que baralhavam a resposta
        if (Regex("\\b(conector\\w*|repositorio\\w*|repo|github|commit\\w*|branch|apk|compila\\w*)\\b").containsMatchIn(n)) return false
        // Pedidos para criar ou mudar um ficheiro, um jogo, uma pagina ou um projeto
        return !Regex("^(quero que |podes |consegues )?(me )?(cri[ae]\\w*|faz\\w*|gera\\w*|desenh\\w*|escrev\\w*|corrig\\w*|alter\\w*|mud\\w*|adicion\\w*|acrescent\\w*|melhor\\w*|compil\\w*|poe|tira|remove|troca|ajusta|traduz\\w*)\\b.*\\b(jogo|pagina|site|app|aplicacao|ficheiro|codigo|botao|botoes|cor|script|html|apk|projeto|repositorio|quiz|texto|erro|erros)\\b").containsMatchIn(n)
    }

    /** Pesquisa na web e/ou le os links da ultima mensagem, e guarda o resultado na mensagem. */
    private suspend fun prepareContext() {
        val st = _ui.value
        val cur = st.current ?: return
        val idx = cur.messages.indexOfLast { it.role == "user" }
        if (idx < 0) return
        val user = cur.messages[idx]
        if (user.context.isNotBlank()) return

        val links = if (st.settings.autoReadLinks) {
            LINK_RE.findAll(user.content).map { it.value.trimEnd('.', ',', ')', ';', '!', '?') }.distinct().take(2).toList()
        } else emptyList()
        // Fotografias e imagens nao precisam da web (atrasava, e mostrava sites de cartoes de Natal), a nao ser que se peca mesmo
        val before = cur.messages.take(idx).lastOrNull { it.role == "assistant" }
        val aboutPicture = user.attachments.any { it.isImage } || imagemNova(cur.messages.take(idx + 1), cur.model).isNotEmpty() ||
            (before != null && (before.images.isNotEmpty() || Media.has(before.displayed().content)) && pedidoEditarImagem(user.content))
        val asksWeb = Regex("(?i)\\b(pesquisa\\w*|na internet|na web|na net|online)\\b").containsMatchIn(user.content)
        val doSearch = st.settings.webSearch && worthSearching(user.content) && !cur.model.startsWith("ia_local_media.") && (!aboutPicture || asksWeb)
        if (links.isEmpty() && !doSearch) return

        val ctx = StringBuilder()
        val sources = mutableListOf<Source>()

        if (links.isNotEmpty()) {
            setStatus("A ler o link…")
            for (url in links) {
                try {
                    val p = web.fetchPage(url, 6000)
                    sources += Source(p.title.ifBlank { url }, url)
                    ctx.append("[${sources.size}] Conteúdo da página ").append(url).append('\n')
                    if (p.title.isNotBlank()) ctx.append("Título: ").append(p.title).append('\n')
                    ctx.append(p.text).append("\n\n")
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    ctx.append("[Não foi possível abrir ").append(url).append(": ").append(e.message).append("]\n\n")
                }
            }
        }

        if (doSearch) {
            setStatus("A pesquisar na web…")
            try {
                val results = web.search(user.content.take(200), 6)
                if (results.isEmpty()) {
                    ctx.append("[A pesquisa na web não devolveu resultados.]\n")
                } else {
                    setStatus("A ler ${minOf(3, results.size)} páginas…")
                    val pages = coroutineScope {
                        results.take(3).map { r ->
                            async { runCatching { web.fetchPage(r.url, 2500) }.getOrNull() }
                        }.awaitAll()
                    }
                    ctx.append("Resultados da pesquisa na web (").append(today()).append("):\n")
                    results.forEachIndexed { i, r ->
                        sources += Source(r.title, r.url)
                        ctx.append("[${sources.size}] ").append(r.title).append(" — ").append(r.url).append('\n')
                        if (r.snippet.isNotBlank()) ctx.append("Resumo: ").append(r.snippet).append('\n')
                        pages.getOrNull(i)?.text?.takeIf { it.isNotBlank() }?.let { ctx.append("Conteúdo: ").append(it).append('\n') }
                        ctx.append('\n')
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                ctx.append("[A pesquisa na web falhou: ").append(e.message)
                    .append(". Responde com o que sabes e avisa que não foi possível pesquisar.]\n")
            }
        }
        if (sources.isNotEmpty()) {
            ctx.append("Usa esta informação para responder e indica as fontes com [número]. Se não chegar, diz isso.\n")
        }

        val context = ctx.toString().trim()
        _ui.update { s ->
            val c = s.current ?: return@update s
            s.copy(current = c.copy(messages = c.messages.map {
                if (it.id == user.id) it.copy(context = context, sources = sources.toList()) else it
            }))
        }
    }

    private fun updateAssistant(id: String, f: (Message) -> Message) {
        _ui.update { st ->
            val cur = st.current
            val bgc = st.bg
            when {
                cur != null && cur.messages.any { it.id == id } ->
                    st.copy(current = cur.copy(messages = cur.messages.map { if (it.id == id) f(it) else it }))
                // o utilizador esta noutra conversa: a resposta vai sendo escrita em segundo plano
                bgc != null && bgc.messages.any { it.id == id } ->
                    st.copy(bg = bgc.copy(messages = bgc.messages.map { if (it.id == id) f(it) else it }))
                else -> st
            }
        }
    }

    private fun persist(c: Conversation) {
        if (c.temporary) {
            _ui.update { st -> st.copy(current = if (st.current?.id == c.id) c else st.current) }
            return
        }
        store.saveLater(c)
        _ui.update { st ->
            st.copy(
                conversations = st.conversations.with(c),
                current = if (st.current?.id == c.id) c else st.current,
            )
        }
    }

    private fun makeTitle(m: Message): String {
        val t = m.content.lineSequence().firstOrNull { it.isNotBlank() }?.trim()
            ?: m.attachments.firstOrNull()?.name
            ?: "Nova conversa"
        return if (t.length > 48) t.take(45).trimEnd() + "..." else t
    }

    private fun today(): String =
        SimpleDateFormat("EEEE, d 'de' MMMM 'de' yyyy", Locale.forLanguageTag("pt-PT")).format(Date())

    private fun buildPayload(
        messages: List<Message>,
        projectId: String?,
        cloud: Boolean,
        withTools: Boolean = false,
        withImages: Boolean = false,
    ): JSONArray {
        val st = _ui.value
        val s = st.settings
        val arr = JSONArray()
        val system = buildString {
            append(BASE_PROMPT)
            append("\nData de hoje: ").append(today()).append('.')
            if (s.style.instruction.isNotBlank()) append("\n\nEstilo de resposta: ").append(s.style.instruction)
            if (s.profile.instruction.isNotBlank()) append("\n\n").append(s.profile.instruction)
            if (s.memoryEnabled && st.memory.isNotEmpty()) {
                append("\n\nO que sabes sobre o utilizador (memória):\n")
                st.memory.forEach { append("- ").append(it).append('\n') }
            }
            if (s.globalInstructions.isNotBlank()) {
                append("\n\nInstruções do utilizador:\n").append(s.globalInstructions)
            }
            projectId?.let { pid -> st.projects.firstOrNull { it.id == pid } }?.let { p ->
                append("\n\nProjeto \"").append(p.name).append("\":\n").append(p.instructions)
                if (p.files.isNotEmpty()) {
                    append("\n\nFicheiros do projeto:\n")
                    p.files.forEach { f ->
                        append("\n### ").append(f.name).append("\n```").append(f.name.substringAfterLast('.', ""))
                            .append('\n').append(f.text).append("\n```\n")
                    }
                }
            }
            if (withTools) {
                val phone = PhoneTools.tools(app, s)
                val names = (st.connectors.filter { it.enabled }.map { it.name } + listOfNotNull("Telemóvel".takeIf { phone.isNotEmpty() })).joinToString(", ")
                append("\n\nTens acesso a conectores (ferramentas): ").append(names).append(". ")
                append("O conector do portátil pode incluir Tesla, solar, TV, soundbar, GitHub, ficheiros do PC, notas e listas, luz e meteorologia, e-mail e Home Assistant. ")
                if (phone.isNotEmpty()) append("Do telemóvel: agenda, lembretes e localização, conforme o que estiver ligado. ")
                append("Usa-os sempre que o pedido precisar de dados reais ou de uma ação; nunca inventes resultados. ")
                append("Depois de usares um conector, responde com base no resultado, de forma curta. ")
                append("Um projeto novo leva um repositório novo (github_criar_repositorio), nunca uma pasta noutro. Para mudar o código de um projeto do GitHub: github_listar, github_ler, github_editar (com todas as alterações juntas numa só chamada) e, no fim, github_compilar, que devolve o APK ou os erros a corrigir. Se num jogo ou app em HTML algo não aparece, aparece cortado, no sítio errado ou parado, não adivinhes: usa primeiro github_experimentar, que o abre, começa a jogar e calcula os valores que pedires em «medir»; corrige a causa e confirma com ela antes de compilar. Se o pedido é claro, começa logo, sem pedires licença; se tem vários pontos, faz todos antes de acabar.")
            }
            if (withImages) {
                append("\n\nQuando o utilizador pedir uma imagem, um desenho ou uma ilustração, usa a ferramenta gerar_imagem ")
                append("com uma descrição detalhada em inglês; a imagem aparece logo no chat.")
            }
            if (!s.thinking && !cloud) append("\n\n/no_think")
        }
        arr.put(JSONObject().put("role", "system").put("content", system))

        messages.forEach { m ->
            val d = m.displayed()
            if (m.role == "assistant" && (d.error || d.content.isBlank())) return@forEach
            val textPart = buildString {
                append(if (m.role == "assistant") Media.strip(splitThinking(d.content).second) else m.content)
                m.attachments.filter { !it.isImage && it.text != null }.forEach { a ->
                    val ext = a.name.substringAfterLast('.', "")
                    append("\n\nFicheiro anexado: ").append(a.name).append("\n```").append(ext).append('\n')
                    append(a.text).append("\n```")
                }
                if (m.context.isNotBlank()) append("\n\n---\n").append(m.context)
                if (m.role == "assistant" && m.toolUses.isNotEmpty() && m.shown == -1) {
                    append("\n\n[Conectores usados nesta resposta: ")
                    append(m.toolUses.joinToString("; ") { "${it.name} → ${it.result.take(300)}" })
                    append("]")
                }
            }
            val images = m.attachments.filter { it.isImage }
            if (m.role == "user" && images.isNotEmpty()) {
                val parts = JSONArray()
                parts.put(JSONObject().put("type", "text").put("text", textPart.ifBlank { "Analisa esta imagem." }))
                images.forEach { img ->
                    parts.put(
                        JSONObject().put("type", "image_url")
                            .put("image_url", JSONObject().put("url", "data:${img.mime};base64,${img.base64}"))
                    )
                }
                arr.put(JSONObject().put("role", "user").put("content", parts))
            } else {
                arr.put(JSONObject().put("role", m.role).put("content", textPart))
            }
        }
        return arr
    }

    // ---------------- Imagens ----------------
    fun setImagePrompt(p: String) = _ui.update { it.copy(imagePrompt = p) }
    fun clearImageError() = _ui.update { it.copy(imageError = null) }

    val imagesDir: File get() = store.imagesDir
    fun imageFile(img: GeneratedImage): File = File(store.imagesDir, img.file)

    /** Endereco do ComfyUI: o configurado, ou o do portatil na porta 8188. */
    private suspend fun comfyBase(): String? {
        val s = _ui.value.settings
        if (s.comfyUrl.isNotBlank()) return Endpoint.normalize(s.comfyUrl)
        if (activeBase.isBlank() && s.isConfigured) resolveLocal()
        val hosts = listOf(activeBase, s.baseUrl, s.remoteUrl)
            .filter { it.isNotBlank() && !Endpoint.normalize(it).startsWith("https://") }
            .mapNotNull { Uri.parse(Endpoint.normalize(it)).host } + listOf(s.tailscaleIp).filter { it.isNotBlank() }
        val candidates = hosts.distinct().map { "http://$it:8188" }
        for (c in candidates) if (imageApi.ping(c)) return c
        return candidates.firstOrNull()
    }

    suspend fun comfyCheckpoints(): Result<List<String>> = safely {
        val comfy = comfyBase() ?: throw IOException("Configura primeiro o endereço do portátil")
        imageApi.checkpoints(comfy)
    }

    private fun imageEngineFor(): ImageEngine {
        val s = _ui.value.settings
        return if (s.isConfigured) s.imageEngine else ImageEngine.CLOUD
    }

    private fun formatSize(f: String): Pair<Int, Int> = when (f.lowercase()) {
        "youtube", "paisagem_16_9", "16:9", "horizontal" -> 1344 to 768
        "tiktok", "vertical", "9:16" -> 768 to 1344
        "retrato", "3:4" -> 896 to 1152
        "paisagem", "4:3" -> 1152 to 896
        else -> 1024 to 1024
    }

    private suspend fun localCheckpoint(comfy: String): String {
        val s = _ui.value.settings
        val list = try {
            imageApi.checkpoints(comfy)
        } catch (e: IOException) {
            throw IOException("Não consegui ligar ao ComfyUI em $comfy. Confirma que o \"IA Local\" está a correr no portátil.")
        }
        // O modelo guardado nas definições só vale se este portátil o tiver (senão o ComfyUI recusa com 400)
        list.firstOrNull { it.equals(s.imageCheckpoint.trim(), true) }?.let { return it }
        return list.firstOrNull { it.contains("dreamshaper", true) } ?: list.firstOrNull()
            ?: throw IOException("O ComfyUI não tem nenhum modelo de imagem instalado")
    }

    private suspend fun saveGenerated(bytes: ByteArray, prompt: String, label: String, w: Int, h: Int, seed: Long): GeneratedImage {
        val ext = if (bytes.size > 4 && bytes[0] == 0x89.toByte() && bytes[1] == 'P'.code.toByte()) "png" else "jpg"
        val name = "img_${System.currentTimeMillis()}.$ext"
        withContext(Dispatchers.IO) { File(store.imagesDir, name).writeBytes(bytes) }
        val img = GeneratedImage(file = name, prompt = prompt.trim(), engine = label, width = w, height = h, seed = seed)
        val list = listOf(img) + _ui.value.images
        store.saveImages(list)
        _ui.update { it.copy(images = list) }
        return img
    }

    /** Gera uma imagem e guarda-a na galeria. */
    private suspend fun produceImage(
        prompt: String, styleSuffix: String, width: Int, height: Int, engine: ImageEngine, seed: Long?,
        onStatus: (String) -> Unit,
    ): GeneratedImage {
        val s = _ui.value.settings
        val useSeed = seed ?: Random.nextLong(1, Int.MAX_VALUE.toLong())
        val full = listOf(prompt.trim(), styleSuffix).filter { it.isNotBlank() }.joinToString(", ")
        return if (engine == ImageEngine.LOCAL) {
            val comfy = comfyBase() ?: throw IOException("Configura primeiro o endereço do portátil")
            onStatus("A libertar a placa gráfica…")
            if (s.isConfigured) api.unloadTextModels(localEndpoint())
            onStatus("A preparar o modelo de imagem…")
            val ckpt = localCheckpoint(comfy)
            val bytes = imageApi.comfy(comfy, ckpt, full, NEGATIVE, width, height, useSeed, onStatus)
            imageApi.free(comfy)
            saveGenerated(bytes, prompt, "Local", width, height, useSeed)
        } else {
            onStatus("A gerar na nuvem…")
            try {
                val r = imageApi.pollinations(full, width, height, useSeed, s.pollinationsKey) { m -> onStatus(m) }
                saveGenerated(r.first, prompt, "Nuvem", r.second, r.third, useSeed)
            } catch (e: ImageClient.BusyException) {
                // Nuvem em baixo: se o portatil estiver ligado, gera la
                val comfy = if (s.isConfigured) comfyBase()?.takeIf { imageApi.ping(it) } else null
                if (comfy == null) throw IOException("${e.message} Tenta daqui a um minuto, ou muda para «Portátil» se ele estiver ligado.")
                onStatus("Nuvem ocupada: a gerar no portátil…")
                produceImage(prompt, styleSuffix, width, height, ImageEngine.LOCAL, useSeed, onStatus)
            }
        }
    }

    /** Corre uma tarefa de imagem com o indicador de progresso e a notificacao. */
    private var imageJobHandle: kotlinx.coroutines.Job? = null

    /** Cancela a imagem em curso (o ComfyUI tambem e interrompido). */
    fun cancelImage() {
        imageJobHandle?.cancel()
        toast("Imagem cancelada")
    }

    private fun imageJob(title: String, block: suspend () -> GeneratedImage) {
        if (_ui.value.imageBusy) return
        _ui.update { it.copy(imageBusy = true, imageError = null, imageStatus = "A preparar…") }
        GenerationService.start(app, title)
        imageJobHandle = viewModelScope.launch {
            var ok = false
            try {
                block()
                ok = true
            } catch (e: CancellationException) {
                // cancelado
            } catch (e: Exception) {
                _ui.update { it.copy(imageError = e.message ?: e.toString()) }
                toast("Imagem: ${e.message ?: e}")
                if (_ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "A imagem não foi gerada", (e.message ?: e.toString()).take(200))
            } finally {
                _ui.update { it.copy(imageBusy = false, imageStatus = null) }
                GenerationService.stop(app)
                if (ok && _ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "Imagem pronta", "Toca para a ver na Chat Local.")
            }
        }
    }

    fun generateImage(prompt: String, styleSuffix: String, width: Int, height: Int, engine: ImageEngine, seed: Long? = null) {
        if (prompt.isBlank()) { _ui.update { it.copy(imageError = "Escreve o que queres na imagem") }; return }
        imageJob("A gerar imagem…") {
            produceImage(prompt, styleSuffix, width, height, engine, seed) { m -> _ui.update { it.copy(imageStatus = m) } }
        }
    }

    /** Gera um video curto no portatil (Wan 2.2 5B) e guarda-o na galeria (so no portatil). */
    fun generateVideo(prompt: String) {
        if (prompt.isBlank()) { _ui.update { it.copy(imageError = "Escreve o que queres no vídeo") }; return }
        if (_ui.value.imageBusy) return
        _ui.update { it.copy(imageBusy = true, imageError = null, imageStatus = "A preparar o vídeo…") }
        GenerationService.start(app, "A gerar vídeo…")
        viewModelScope.launch {
            try {
                val comfy = comfyBase() ?: throw IOException("O vídeo precisa do portátil (ComfyUI)")
                if (_ui.value.settings.isConfigured) api.unloadTextModels(localEndpoint())
                val bytes = imageApi.video(comfy, prompt.trim()) { m -> _ui.update { it.copy(imageStatus = m) } }
                imageApi.free(comfy)
                saveVideoToGallery(bytes)
                toast("Vídeo guardado na galeria (Pictures/Chat Local)")
                if (_ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "Vídeo pronto", "Guardado na galeria (Pictures/Chat Local).")
            } catch (e: CancellationException) {
                // cancelado
            } catch (e: Exception) {
                _ui.update { it.copy(imageError = e.message ?: e.toString()) }
                toast("Vídeo: ${e.message ?: e}")
                if (_ui.value.settings.notifications) ChatLocalApp.notifyDone(app, "O vídeo não foi gerado", (e.message ?: e.toString()).take(200))
            } finally {
                _ui.update { it.copy(imageBusy = false, imageStatus = null) }
                GenerationService.stop(app)
            }
        }
    }

    private suspend fun saveVideoToGallery(bytes: ByteArray) = withContext(Dispatchers.IO) {
        val name = "video_${System.currentTimeMillis()}.webp"
        if (Build.VERSION.SDK_INT >= 29) {
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, name)
                put(MediaStore.Images.Media.MIME_TYPE, "image/webp")
                put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/Chat Local")
            }
            val uri = app.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: error("Sem acesso à galeria")
            app.contentResolver.openOutputStream(uri)?.use { it.write(bytes) } ?: error("Sem acesso à galeria")
        } else {
            File(store.imagesDir, name).writeBytes(bytes)
        }
    }

    /** Altera uma imagem com uma instrucao (so no portatil). */
    fun editImage(img: GeneratedImage, instruction: String, strength: Float) {
        if (instruction.isBlank()) return
        imageJob("A editar imagem…") {
            transformWith(
                imageFile(img).readBytes(), img.file, img.prompt, img.width, img.height,
                instruction, strength,
            ) { m -> _ui.update { it.copy(imageStatus = m) } }
        }
    }

    /** Transforma uma imagem tua (ficheiro do telemóvel) com uma instrução (só no portátil). */
    fun transformUpload(bytes: ByteArray, name: String, instruction: String, strength: Float) {
        if (instruction.isBlank()) { _ui.update { it.copy(imageError = "Escreve o que queres mudar na imagem") }; return }
        val (w, h) = imageSize(bytes)
        imageJob("A transformar imagem…") {
            transformWith(bytes, name, "", w, h, instruction, strength) { m -> _ui.update { it.copy(imageStatus = m) } }
        }
    }

    private fun imageSize(bytes: ByteArray): Pair<Int, Int> {
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
        return (o.outWidth.takeIf { it > 0 } ?: 1024) to (o.outHeight.takeIf { it > 0 } ?: 1024)
    }

    /** Fotos a enviar ao editor do portatil: as anexadas agora ou, a continuar a edicao, a ultima imagem da conversa. Vazio = nao e edicao. */
    private fun imagensAEditar(history: List<Message>, model: String): List<Attachment> {
        if (EDIT_MODEL !in _ui.value.models && FLUX3_MODEL !in _ui.value.models) return emptyList()
        val user = history.lastOrNull { it.role == "user" } ?: return emptyList()
        val txt = user.content.trim()
        if (txt.isBlank() || txt.startsWith("/") || model == "ia_local_media.video") return emptyList()
        val fotos = user.attachments.filter { it.isImage }.take(3)
        if (fotos.isNotEmpty()) return if (model.startsWith("ia_local_media.") || pedidoEditarImagem(txt)) fotos else emptyList()
        val anterior = history.lastOrNull { it.role == "assistant" } ?: return emptyList()
        val temImagem = anterior.images.isNotEmpty() || Media.has(anterior.displayed().content)
        val continua = temImagem && !CRIAR_NOVA.containsMatchIn(txt) && !OUTRA_VEZ.containsMatchIn(txt) && (pedidoEditarImagem(txt) || (txt.length <= 120 && !txt.endsWith("?") && CORRECAO.containsMatchIn(txt)))
        return if (model == EDIT_MODEL || continua) listOfNotNull(ultimaImagem(history)) else emptyList()
    }

    /** Imagem a por em movimento: a anexada ou, em "anima esta imagem", a ultima da conversa. null = nao e para animar. */
    private fun imagemAAnimar(history: List<Message>, model: String): Attachment? {
        if (VIDEO_MODEL !in _ui.value.models) return null
        val user = history.lastOrNull { it.role == "user" } ?: return null
        val foto = user.attachments.firstOrNull { it.isImage }
        if (foto != null && user.content.isNotBlank() && (model == VIDEO_MODEL || WorkRules.animates(user.content))) return foto
        return if (foto == null && WorkRules.animates(user.content)) ultimaImagem(history) else null
    }

    /** A imagem mais recente da conversa, gerada ou anexada (os videos sao webp e ficam de fora). */
    private fun ultimaImagem(history: List<Message>): Attachment? {
        for (m in history.asReversed()) {
            val c = m.displayed().content
            if (m.role == "assistant") Media.names(c).lastOrNull { !it.endsWith(".webp") }?.let(Media::file)?.let { return Attachment("imagem", Media.mime(it.name), base64 = Base64.encodeToString(it.readBytes(), Base64.NO_WRAP)) }
            val i = c.lastIndexOf("](data:image/")
            if (m.role == "assistant" && i >= 0) {
                val uri = c.substring(i + 2).substringBefore(')')
                val mime = uri.substringAfter("data:").substringBefore(';')
                if (mime != "image/webp") return Attachment("imagem", mime, base64 = uri.substringAfter("base64,").filterNot { it.isWhitespace() })
            }
            m.images.lastOrNull()?.let { n ->
                val f = File(store.imagesDir, n)
                if (f.isFile) return Attachment(n, if (n.endsWith(".png")) "image/png" else "image/jpeg", base64 = Base64.encodeToString(f.readBytes(), Base64.NO_WRAP))
            }
            if (m.role == "user") m.attachments.lastOrNull { it.isImage }?.let { return it }
        }
        return null
    }

    /** O editor so precisa da instrucao e das fotos (sem historico nem instrucoes de sistema). */
    /** Pedido de uma imagem nova para o portatil, ou "" se a mensagem nao for isso. */
    private fun imagemNova(history: List<Message>, model: String): String {
        if (IMAGE_MODEL !in _ui.value.models || model == EDIT_MODEL || model == "ia_local_media.video") return ""
        val user = history.lastOrNull { it.role == "user" } ?: return ""
        if (user.attachments.isNotEmpty()) return ""
        val t = user.content.trim()
        if (model.startsWith("ia_local_media.")) return t.takeIf { !it.startsWith("/") }.orEmpty()
        if (imageEngineFor() != ImageEngine.LOCAL) return ""
        if (t.startsWith("/imagem", ignoreCase = true)) return t.substringAfter(' ', "").trim()
        if (!_ui.value.settings.imagesInChat || t.length > 1500) return ""
        val ultima = history.lastOrNull { it.role == "assistant" }
        if (OUTRA_VEZ.containsMatchIn(t) && ultima != null && (ultima.images.isNotEmpty() || Media.has(ultima.displayed().content))) return t
        val n = QuickCommands.normalize(t)
        // Um documento, uma pagina ou um jogo "com imagens" nao e um pedido de imagem
        if (Regex("\\b(html|pagina|site|pdf|word|powerpoint|apresentacao|diapositivos|slides|excel|documento|relatorio|jogo|app|aplicacao|codigo|programa|svg|video|como (se )?(faz|cria|gera)\\w*|prompt)\\b").containsMatchIn(n)) return ""
        return t.takeIf { Regex("^(ok |agora |entao |podes |consegues |quero que (me )?|preciso que (me )?)?(cri[ae]\\w*|faz\\w*|ger[ae]\\w*|desenh\\w*|quero|queria|preciso de|da me|mostra me|imagina|pinta\\w*|ilustra\\w*)( me)?( so| ai| la)?( (um|uma|o|a|outra|outro|mais uma|duas|umas))?( nova| novo| bonita| bonito| pequena| linda)? (imagem|imagens|foto|fotografia|desenho|ilustracao|cartaz|poster|convite|postal|logotipo|logo|icone|banner|capa|papel de parede|fundo de ecra|retrato|caricatura|pintura|miniatura)\\b").containsMatchIn(n) || Regex("^desenha( me)? ").containsMatchIn(n) }.orEmpty()
    }

    private fun editPayload(instrucao: String, fotos: List<Attachment>, history: List<Message>): JSONArray {
        val parts = JSONArray().put(JSONObject().put("type", "text").put("text", instrucao.trim()))
        fotos.forEach { f ->
            parts.put(JSONObject().put("type", "image_url").put("image_url", JSONObject().put("url", "data:${f.mime};base64,${f.base64}")))
        }
        // Os pedidos anteriores (so o texto): sem eles "mais pequeno" ou "agora de noite" nao se percebiam
        val out = JSONArray()
        history.filter { it.role == "user" }.dropLast(1).takeLast(5).map { it.content.trim() }.filter { it.isNotBlank() }.forEach { q ->
            out.put(JSONObject().put("role", "user").put("content", q.take(600)))
            out.put(JSONObject().put("role", "assistant").put("content", "Feito."))
        }
        return out.put(JSONObject().put("role", "user").put("content", if (fotos.isEmpty()) instrucao.trim() else parts))
    }

    /** Com a imagem pronta, tira as linhas de andamento ("A processar... 42s", instrucao em ingles, pausa do Qwen4). */
    private fun limparProgresso(t: String): String = t.lines().filterNot { l ->
        val x = l.trim()
        !x.startsWith("![") && (x.startsWith("A editar ") || x.startsWith("A processar") || x.startsWith("A gerar ") || x.startsWith("A animar ") || x.startsWith("A preparar ") || x.startsWith("A perceber ") ||
            x.startsWith("Sem imagem anexada") || x.startsWith("*Instrucao usada") || x.startsWith("*Desenho:") || x.startsWith("*Pedido usado") || x.startsWith("*(O Qwen4"))
    }.joinToString("\n").replace(Regex("\\n{3,}"), "\n\n").trim()

    /** Depois de uma imagem: "agora de noite", "mais escuro", "sem o chapéu", "ficou grande demais", "não era esse". */
    private val CORRECAO = Regex("(?i)^\\W*(agora|mas|mais|menos|sem|com|igual|s[oó]|ficou|est[aá] (muito|demasiado|t[aã]o)|falta|n[aã]o era|o outro|a outra pessoa|um pouco|quero (o|a|os|as|mais|menos|que))\\b")
    private val OUTRA_VEZ = Regex("(?i)^\\W*(outra|mais uma|tenta (outra vez|de novo)|de novo|outra vez|outra vers[aã]o)\\W*$")
    private val CRIAR_NOVA = Regex("(?i)\\b(cria|criar|gera|gerar|desenha|desenhar|nova imagem|outra imagem|imagem nova|faz(er)? (um|uma|outra?)|make a|create|draw)\\b")

    /** Verdadeiro se o texto pede para ALTERAR a imagem anexada (e nao para a descrever ou analisar). */
    private fun pedidoEditarImagem(t: String): Boolean {
        val x = t.trim()
        if (x.length < 4 || x.startsWith("/")) return false
        if (Regex("(?i)\\b(descreve|descri[cç][aã]o|analisa|an[aá]lise|explica|que\\s+\\w+\\s+(?:é|e)\\b|o\\s+que\\s+(?:é|e|vês|ves)|identifica|quantos|quantas|l[êe]\\s+o\\s+texto|traduz|resume|diz-?me|who|what|describe)\\b").containsMatchIn(x)) return false
        // Pedido de estilo ("quero a fotografia ao estilo GTA 6", "em desenho animado", "como se fosse uma pintura")
        if (Regex("(?i)\\b(ao\\s+estilo|em\\s+estilo|no\\s+estilo|estilo|style|ao\\s+jeito|[àa]\\s+maneira|como\\s+se\\s+fosse|vers[aã]o\\s+(em|de|ao|estilo)|em\\s+(desenho|cartoon|anime|pintura|aguarela|banda\\s+desenhada|pixel|lego|3d)|cartoon|anime|pixar|ghibli|gta|caricatura|aguarela)\\b").containsMatchIn(x)) return true
        // Escrever texto na foto: escreve "Feliz Natal" / escreve Feliz Natal em baixo
        if (Regex("(?i)\\bescrev\\w*\\b.*([\"“”«»]|\\b(na|no|em cima|em baixo|por cima|por baixo|ao centro)\\b)").containsMatchIn(x)) return true
        return Regex("(?i)\\b(adiciona|adicionar|acrescenta|acrescentar|p[õo]e|p[õo]r|coloca|colocar|insere|inserir|remove|remover|tira|tirar|retira|apaga|elimina|muda|mudar|altera|alterar|troca|trocar|substitui|transforma|converte|edita|editar|aplica|torna|junta|juntar|combina|combinar|mistura|decora|pinta|ilumina|veste|limpa|faz|fazer|add|remove|change|replace|make|turn)\\b").containsMatchIn(x)
    }

    /** Núcleo img2img: envia a imagem ao ComfyUI com a instrução e guarda o resultado. */
    private suspend fun transformWith(
        source: ByteArray, sourceName: String, basePrompt: String, w: Int, h: Int,
        instruction: String, strength: Float, status: (String) -> Unit,
    ): GeneratedImage {
        val comfy = comfyBase() ?: throw IOException("A transformação de imagens precisa do portátil (ComfyUI)")
        status("A libertar a placa gráfica…")
        if (_ui.value.settings.isConfigured) api.unloadTextModels(localEndpoint())
        val seed = Random.nextLong(1, Int.MAX_VALUE.toLong())
        // Preferido: Qwen-Image-Edit (segue instrucoes). Senao img2img classico com a instrucao em primeiro lugar.
        val qwen = runCatching { imageApi.qwenEditConfig(comfy) }.getOrNull()
        val bytes = if (qwen != null) {
            // O Qwen4 rapido (llama.cpp) fica com a placa ocupada: em pausa durante a edicao, senao o ComfyUI passa
            // o modelo de 20B para a RAM e a edicao nunca mais acaba. Retoma sempre no fim (mesmo com erro ou cancelamento).
            status("A libertar a placa gráfica para a edição…")
            val pausou = runCatching { laptopTarget()?.let { (b, k) -> laptop.action(b, k, "gpu-pesado") } }.isSuccess
            try {
                status("A editar com o Qwen-Image-Edit (1–3 min)…")
                imageApi.editQwen(comfy, qwen, source, sourceName, instruction, strength.toDouble(), seed, status)
            } finally {
                if (pausou) kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) {
                    runCatching { laptopTarget()?.let { (b, k) -> laptop.action(b, k, "retomar-llama") } }
                }
            }
        } else {
            val ckpt = localCheckpoint(comfy)
            val prompt = "($instruction:1.4)" + if (basePrompt.isNotBlank()) ", $basePrompt" else ""
            imageApi.edit(comfy, ckpt, source, sourceName, prompt, NEGATIVE, strength.toDouble(), seed, status)
        }
        imageApi.free(comfy)
        return saveGenerated(bytes, "$instruction (transformada)", "Local", w, h, seed)
    }

    /** Duplica a resolucao de uma imagem (so no portatil). */
    fun upscaleImage(img: GeneratedImage) {
        imageJob("A aumentar a resolução…") {
            val comfy = comfyBase() ?: throw IOException("Aumentar a resolução precisa do portátil (ComfyUI)")
            val status: (String) -> Unit = { m -> _ui.update { it.copy(imageStatus = m) } }
            if (_ui.value.settings.isConfigured) api.unloadTextModels(localEndpoint())
            val bytes = imageApi.upscale(comfy, imageFile(img).readBytes(), img.file, status)
            imageApi.free(comfy)
            saveGenerated(bytes, img.prompt + " (2×)", "Local", img.width * 2, img.height * 2, img.seed)
        }
    }

    fun imageByFile(file: String): GeneratedImage? = _ui.value.images.firstOrNull { it.file == file }

    /** Usa o modelo de texto para transformar uma ideia num bom prompt de imagem (em ingles). */
    suspend fun enhanceImagePrompt(idea: String): Result<String> = safely {
        val s = _ui.value.settings
        val sel = _ui.value.selectedModel.ifBlank { s.defaultModel }
        val model = if (sel.startsWith(CLOUD_PREFIX)) sel else helperModelName() ?: sel
        val isCloud = model.startsWith(CLOUD_PREFIX)
        if (!isCloud && activeBase.isBlank()) resolveLocal()
        val ep = if (isCloud) Endpoint.cloud(s) else localEndpoint()
        val out = api.complete(
            ep,
            model.removePrefix(CLOUD_PREFIX),
            "You write prompts for the Stable Diffusion XL image generator.",
            "Turn this idea into one detailed English image prompt (subject, setting, style, lighting, colors, composition), " +
                "max 70 words, comma-separated, no explanations, no quotes:\n\n$idea",
            200,
        )
        out.lines().firstOrNull { it.isNotBlank() }?.trim()?.trim('"') ?: throw IOException("O modelo não devolveu nada")
    }

    fun deleteImage(img: GeneratedImage) {
        imageFile(img).delete()
        val list = _ui.value.images.filterNot { it.id == img.id }
        store.saveImages(list)
        _ui.update { it.copy(images = list) }
    }

    fun saveImageToGallery(img: GeneratedImage) {
        viewModelScope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching {
                    if (Build.VERSION.SDK_INT < 29) error("Android antigo")
                    val mime = if (img.file.endsWith(".png")) "image/png" else "image/jpeg"
                    val values = ContentValues().apply {
                        put(MediaStore.Images.Media.DISPLAY_NAME, img.file)
                        put(MediaStore.Images.Media.MIME_TYPE, mime)
                        put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/Chat Local")
                    }
                    val uri = app.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                        ?: error("Sem acesso à galeria")
                    app.contentResolver.openOutputStream(uri)?.use { it.write(imageFile(img).readBytes()) }
                }.isSuccess
            }
            toast(if (ok) "Guardada na galeria (Imagens › Chat Local)" else "Não foi possível guardar na galeria")
        }
    }

    /** Uri partilhavel de uma imagem gerada. */
    fun shareUri(img: GeneratedImage): Uri {
        val dir = File(app.cacheDir, "partilha").apply { mkdirs() }
        val f = File(dir, img.file)
        imageFile(img).copyTo(f, overwrite = true)
        return FileProvider.getUriForFile(app, "${app.packageName}.fotos", f)
    }

    /** Abre uma conversa nova a pedir ao modelo que analise um registo do portatil. */
    fun analyzeLog(name: String, text: String) {
        newChat()
        val att = Attachment(name = "registo-$name.txt", mime = "text/plain", text = text.takeLast(24_000))
        _ui.update { it.copy(attachments = listOf(att)) }
        if (!send(
                "Analisa este registo do serviço \"$name\" da minha IA local (Windows, Ollama, Open WebUI, ComfyUI, conectores MCP). " +
                    "Diz-me qual é o problema, a causa mais provável e os passos exatos para o corrigir."
            )
        ) toast("Não consegui enviar: o chat precisa de um modelo disponível (podes usar o da nuvem ou partilhar o registo).")
    }

    fun useImageInChat(img: GeneratedImage) {
        addImage(Uri.fromFile(imageFile(img)))
    }

    /** Como runCatching, mas deixa passar o cancelamento (sair do ecra nao e um erro). */
    private inline fun <T> safely(block: () -> T): Result<T> = try {
        Result.success(block())
    } catch (e: CancellationException) {
        throw e
    } catch (e: Throwable) {
        Result.failure(e)
    }

    companion object {
        private val LINK_RE = Regex("https?://[^\\s<>\"'\\]]+")
        private val MEMORY_RE = Regex(
            "^(lembra-te|lembra te|memoriza|guarda na memória|guarda na memoria)\\s*(?:que|de que|:)?\\s+(.+)",
            RegexOption.IGNORE_CASE,
        )
        private const val MAX_NEW_PROJECT_ROUNDS = 80
        private const val MAX_TOOL_ROUNDS = 45   // um projeto novo: ~20 ficheiros, um a um, mais compilar e corrigir erros
        const val OAUTH_REDIRECT = "pt.rui.chatlocal:/oauth"
        private const val IMAGE_TOOL = "gerar_imagem"
        private val IMAGE_TOOL_JSON: JSONObject
            get() = JSONObject().put("type", "function").put(
                "function",
                JSONObject()
                    .put("name", IMAGE_TOOL)
                    .put("description", "Gera uma imagem e mostra-a no chat. Usa quando o utilizador pedir uma imagem, desenho, ilustração, miniatura ou ícone.")
                    .put(
                        "parameters",
                        JSONObject().put("type", "object").put(
                            "properties",
                            JSONObject()
                                .put("descricao", JSONObject().put("type", "string").put("description", "Descrição detalhada da imagem, em inglês"))
                                .put(
                                    "formato",
                                    JSONObject().put("type", "string")
                                        .put("enum", JSONArray().put("quadrado").put("youtube").put("tiktok").put("retrato").put("paisagem"))
                                        .put("description", "Formato da imagem"),
                                ),
                        ).put("required", JSONArray().put("descricao")),
                    ),
            )
        private const val NEGATIVE =
            "blurry, low quality, worst quality, deformed, disfigured, extra fingers, bad anatomy, watermark, signature, jpeg artifacts"

        const val BASE_PROMPT =
            "És um assistente prestável, honesto e direto. Responde em português de Portugal, " +
                "salvo se o utilizador escrever noutra língua. Usa Markdown quando ajudar " +
                "(listas, títulos curtos, blocos de código com a linguagem indicada). " +
                "Quando alterares código, mostra o código completo das partes alteradas e explica em poucas frases o que mudou. " +
                "Quando criares uma página web, um componente visual ou um SVG, coloca-o num único bloco de código html ou svg completo, " +
                "para o utilizador o poder pré-visualizar."
    }
}
