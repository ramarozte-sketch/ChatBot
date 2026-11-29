package pt.rui.chatlocal.ui

import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Call
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.data.Attachment
import pt.rui.chatlocal.data.Conversation
import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.Project
import pt.rui.chatlocal.data.ProjectFile
import pt.rui.chatlocal.data.SavedPrompt
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.Source
import pt.rui.chatlocal.data.Store
import pt.rui.chatlocal.net.ApiClient
import pt.rui.chatlocal.net.Speaker
import pt.rui.chatlocal.net.WebTools
import java.io.ByteArrayOutputStream
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class VoiceState { OFF, LISTENING, PAUSED, THINKING, SPEAKING }

data class UiState(
    val conversations: List<Conversation> = emptyList(),
    val projects: List<Project> = emptyList(),
    val current: Conversation? = null,
    val pendingProjectId: String? = null,
    val models: List<String> = emptyList(),
    val selectedModel: String = "",
    val settings: Settings = Settings(),
    val streaming: Boolean = false,
    val status: String? = null,
    val attachments: List<Attachment> = emptyList(),
    val addingAttachment: Boolean = false,
    val loadingModels: Boolean = false,
    val modelsError: String? = null,
    val toast: String? = null,
    val memory: List<String> = emptyList(),
    val prompts: List<SavedPrompt> = emptyList(),
    val temporary: Boolean = false,
    val voice: VoiceState = VoiceState.OFF,
    val listenTick: Int = 0,
    val voiceInfo: String? = null,
    val speakingId: String? = null,
) {
    val activeProject: Project?
        get() = (current?.projectId ?: pendingProjectId)?.let { id -> projects.firstOrNull { it.id == id } }
}

class ChatViewModel(app: Application) : AndroidViewModel(app) {
    private val store = Store(app)
    private val api = ApiClient()
    private val web = WebTools()
    private val speaker = Speaker(app)

    private val _ui = MutableStateFlow(UiState())
    val ui: StateFlow<UiState> = _ui.asStateFlow()

    private var job: Job? = null
    private var call: Call? = null
    private var silentCount = 0

    init {
        val s = store.loadSettings()
        speaker.rate = s.speechRate
        _ui.value = UiState(
            settings = s,
            conversations = store.loadConversations(),
            projects = store.loadProjects(),
            memory = store.loadMemory(),
            prompts = store.loadPrompts(),
            selectedModel = s.defaultModel,
        )
        if (s.isConfigured) refreshModels()
    }

    fun consumeToast() = _ui.update { it.copy(toast = null) }
    fun toast(msg: String) = _ui.update { it.copy(toast = msg) }
    private fun setStatus(s: String?) = _ui.update { it.copy(status = s) }

    // ---------------- Modelos e definicoes ----------------
    fun refreshModels() {
        val s = _ui.value.settings
        if (!s.isConfigured) return
        _ui.update { it.copy(loadingModels = true, modelsError = null) }
        viewModelScope.launch {
            try {
                val list = api.listModels(s)
                _ui.update { st ->
                    val keep = st.selectedModel.takeIf { it in list }
                        ?: s.defaultModel.takeIf { it in list }
                        ?: list.firstOrNull { it.startsWith("qwen3.6") }
                        ?: list.firstOrNull().orEmpty()
                    st.copy(models = list, selectedModel = keep, loadingModels = false)
                }
            } catch (e: Exception) {
                _ui.update { it.copy(loadingModels = false, modelsError = e.message ?: e.toString()) }
            }
        }
    }

    fun selectModel(m: String) = _ui.update { it.copy(selectedModel = m) }

    /** Testa a ligacao com definicoes ainda nao guardadas. */
    suspend fun testConnection(s: Settings): Result<List<String>> =
        runCatching { api.listModels(s) }

    fun saveSettings(s: Settings) {
        store.saveSettings(s)
        speaker.rate = s.speechRate
        _ui.update { it.copy(settings = s, selectedModel = it.selectedModel.ifBlank { s.defaultModel }) }
        refreshModels()
    }

    /** Altera uma definicao rapida (estilo, pesquisa web, raciocinio) e guarda logo. */
    fun updateSettings(f: (Settings) -> Settings) {
        val n = f(_ui.value.settings)
        store.saveSettings(n)
        speaker.rate = n.speechRate
        _ui.update { it.copy(settings = n) }
    }

    // ---------------- Memoria ----------------
    fun addMemory(text: String) {
        val t = text.trim().removeSuffix(".")
        if (t.isBlank()) return
        val list = (_ui.value.memory.filterNot { it.equals(t, true) } + t)
        store.saveMemory(list)
        _ui.update { it.copy(memory = list) }
        toast("Guardado na memória")
    }

    fun removeMemory(index: Int) {
        val list = _ui.value.memory.toMutableList()
        if (index !in list.indices) return
        list.removeAt(index)
        store.saveMemory(list)
        _ui.update { it.copy(memory = list) }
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
    fun newChat(projectId: String? = null) {
        if (_ui.value.streaming) stop()
        _ui.update { it.copy(current = null, pendingProjectId = projectId, attachments = emptyList(), temporary = false) }
    }

    fun toggleTemporary() {
        if (_ui.value.current?.messages?.isNotEmpty() == true) return
        _ui.update { it.copy(temporary = !it.temporary) }
    }

    fun openChat(id: String) {
        if (_ui.value.streaming) stop()
        val c = _ui.value.conversations.firstOrNull { it.id == id } ?: return
        _ui.update { st ->
            st.copy(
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
        store.deleteConversation(id)
        _ui.update { st ->
            st.copy(
                conversations = st.conversations.filterNot { it.id == id },
                current = if (st.current?.id == id) null else st.current,
            )
        }
    }

    fun renameChat(id: String, title: String) = modifyChat(id) { it.copy(title = title.trim().ifBlank { it.title }) }

    fun togglePin(id: String) = modifyChat(id) { it.copy(pinned = !it.pinned) }

    private fun modifyChat(id: String, f: (Conversation) -> Conversation) {
        val cur = _ui.value.current
        val c = _ui.value.conversations.firstOrNull { it.id == id } ?: cur?.takeIf { it.id == id } ?: return
        val n = f(c)
        store.saveConversation(n)
        _ui.update { st ->
            st.copy(
                conversations = store.loadConversations(),
                current = if (st.current?.id == id) n else st.current,
            )
        }
    }

    fun conversationMarkdown(c: Conversation): String = buildString {
        append("# ").append(c.title).append("\n\n")
        c.messages.forEach { m ->
            append(if (m.role == "user") "## Eu\n\n" else "## Assistente (${m.model})\n\n")
            append(splitThinking(m.content).second).append("\n\n")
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
                    getApplication<Application>().contentResolver.openOutputStream(uri)?.use {
                        it.write(text.toByteArray(Charsets.UTF_8))
                    }
                }.isSuccess
            }
            toast(if (ok) "Ficheiro guardado" else "Não foi possível guardar o ficheiro")
        }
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
        val app = getApplication<Application>()
        val dir = File(app.cacheDir, "fotos").apply { mkdirs() }
        val file = File(dir, "foto_${System.currentTimeMillis()}.jpg")
        return FileProvider.getUriForFile(app, "${app.packageName}.fotos", file)
    }

    private fun displayName(uri: Uri): String {
        val cr = getApplication<Application>().contentResolver
        runCatching {
            cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    val n = c.getString(0)
                    if (!n.isNullOrBlank()) return n
                }
            }
        }
        return uri.lastPathSegment ?: "ficheiro"
    }

    private fun loadImage(uri: Uri): Attachment {
        val cr = getApplication<Application>().contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        val maxSide = 1280
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= maxSide || bounds.outHeight / (sample * 2) >= maxSide) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        var bmp = cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            ?: throw IllegalStateException("imagem inválida")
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
        val cr = getApplication<Application>().contentResolver
        val bytes = cr.openInputStream(uri)?.use { it.readBytes() } ?: error("Não foi possível ler o ficheiro")
        if (bytes.size > 600_000) error("Ficheiro demasiado grande (máximo ~600 KB). Envia só a parte relevante.")
        if (bytes.take(4000).any { it == 0.toByte() }) error("Este ficheiro não é de texto")
        return Attachment(name = displayName(uri), mime = "text/plain", text = String(bytes, Charsets.UTF_8))
    }

    // ---------------- Leitura em voz alta ----------------
    fun speakMessage(id: String, text: String) {
        if (_ui.value.speakingId == id) { stopSpeaking(); return }
        speaker.stop()
        _ui.update { it.copy(speakingId = id) }
        speaker.speak(speakable(text)) {
            if (_ui.value.speakingId == id) _ui.update { it.copy(speakingId = null) }
        }
    }

    fun stopSpeaking() {
        speaker.stop()
        _ui.update { it.copy(speakingId = null) }
    }

    fun testVoice(rate: Float) {
        speaker.rate = rate
        speaker.speak("Olá Rui! Esta é a voz do Chat Local.") {}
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
            if (silentCount >= 2) _ui.update { it.copy(voice = VoiceState.PAUSED) }
            else _ui.update { it.copy(listenTick = it.listenTick + 1) }
            return
        }
        silentCount = 0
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
        speaker.speak(speakable(text)) {
            if (_ui.value.voice == VoiceState.SPEAKING) {
                silentCount = 0
                _ui.update { it.copy(voice = VoiceState.LISTENING, listenTick = it.listenTick + 1) }
            }
        }
    }

    // ---------------- Enviar / receber ----------------
    fun send(text: String): Boolean {
        val st = _ui.value
        if (st.streaming) return false
        if (text.isBlank() && st.attachments.isEmpty()) return false
        if (!st.settings.isConfigured) {
            toast("Configura o endereço do servidor nas Definições"); return false
        }
        val model = st.selectedModel.ifBlank { st.settings.defaultModel }
        if (model.isBlank()) {
            toast("Escolhe um modelo no topo do ecrã"); refreshModels(); return false
        }
        // "Lembra-te que ..." guarda na memoria
        if (st.settings.memoryEnabled) {
            MEMORY_RE.find(text.trim())?.groupValues?.get(2)?.takeIf { it.length > 3 }?.let { addMemory(it) }
        }
        val user = Message(role = "user", content = text.trim(), attachments = st.attachments)
        val base = st.current ?: Conversation(
            title = makeTitle(user),
            projectId = st.pendingProjectId,
            model = model,
            temporary = st.temporary,
        )
        val conv = base.copy(messages = base.messages + user, model = model, updatedAt = System.currentTimeMillis())
        _ui.update { it.copy(current = conv, attachments = emptyList(), pendingProjectId = null) }
        runAssistant(conv, model)
        return true
    }

    fun stop() {
        call?.cancel()
        job?.cancel()
    }

    fun regenerate() {
        val st = _ui.value
        if (st.streaming) return
        val c = st.current ?: return
        val idx = c.messages.indexOfLast { it.role == "user" }
        if (idx < 0) return
        val model = st.selectedModel.ifBlank { c.model }
        val trimmed = c.copy(messages = c.messages.subList(0, idx + 1), model = model)
        _ui.update { it.copy(current = trimmed) }
        runAssistant(trimmed, model)
    }

    /** Volta a por a mensagem na caixa de texto e apaga o que veio depois. Devolve o texto. */
    fun editMessage(messageId: String): String? {
        val st = _ui.value
        if (st.streaming) return null
        val c = st.current ?: return null
        val idx = c.messages.indexOfFirst { it.id == messageId }
        if (idx < 0) return null
        val msg = c.messages[idx]
        val trimmed = c.copy(messages = c.messages.subList(0, idx), updatedAt = System.currentTimeMillis())
        persist(trimmed)
        _ui.update { it.copy(current = trimmed, attachments = msg.attachments) }
        return msg.content
    }

    private fun runAssistant(conv: Conversation, model: String) {
        val assistant = Message(role = "assistant", content = "", model = model)
        _ui.update { it.copy(current = conv.copy(messages = conv.messages + assistant), streaming = true, status = null) }

        job = viewModelScope.launch {
            val text = StringBuilder()
            val think = StringBuilder()
            var lastUi = 0L
            var firstAt = 0L
            var usage = 0
            var err: String? = null
            try {
                prepareContext()
                setStatus(null)
                val cur = _ui.value.current ?: return@launch
                val history = cur.messages.filter { it.id != assistant.id }
                val s = _ui.value.settings
                val c = api.newChatCall(s, model, buildPayload(history, cur.projectId), s.thinking)
                call = c
                api.stream(c) { d ->
                    if (d.completionTokens > 0) usage = d.completionTokens
                    if (d.content.isEmpty() && d.reasoning.isEmpty()) return@stream
                    val now = System.currentTimeMillis()
                    val snap = synchronized(text) {
                        if (firstAt == 0L) firstAt = now
                        text.append(d.content)
                        think.append(d.reasoning)
                        if (now - lastUi > 50) text.toString() to think.toString() else null
                    }
                    if (snap != null) {
                        lastUi = now
                        updateAssistant(assistant.id) { it.copy(content = snap.first, thinking = snap.second) }
                    }
                }
            } catch (e: CancellationException) {
                // parado pelo utilizador
            } catch (e: Exception) {
                if (call?.isCanceled() != true) err = e.message ?: e.toString()
            } finally {
                val finalText = synchronized(text) { text.toString() }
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
                if (err != null && !failed) toast("Resposta interrompida: $err")
                _ui.update { it.copy(streaming = false, status = null) }
                _ui.value.current?.let { persist(it.copy(updatedAt = System.currentTimeMillis())) }
                call = null
                if (_ui.value.voice == VoiceState.THINKING) {
                    speakForVoice(if (failed) "Ocorreu um erro: $err" else finalText)
                }
            }
        }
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
        val doSearch = st.settings.webSearch && user.content.isNotBlank()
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
            val cur = st.current ?: return@update st
            st.copy(current = cur.copy(messages = cur.messages.map { if (it.id == id) f(it) else it }))
        }
    }

    private fun persist(c: Conversation) {
        if (c.temporary) {
            _ui.update { st -> st.copy(current = if (st.current?.id == c.id) c else st.current) }
            return
        }
        store.saveConversation(c)
        _ui.update { st ->
            st.copy(
                conversations = store.loadConversations(),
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

    private fun buildPayload(messages: List<Message>, projectId: String?): JSONArray {
        val st = _ui.value
        val s = st.settings
        val arr = JSONArray()
        val system = buildString {
            append(BASE_PROMPT)
            append("\nData de hoje: ").append(today()).append('.')
            if (s.style.instruction.isNotBlank()) append("\n\nEstilo de resposta: ").append(s.style.instruction)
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
            if (!s.thinking) append("\n\n/no_think")
        }
        arr.put(JSONObject().put("role", "system").put("content", system))

        messages.forEach { m ->
            if (m.role == "assistant" && (m.error || m.content.isBlank())) return@forEach
            val textPart = buildString {
                append(if (m.role == "assistant") splitThinking(m.content).second else m.content)
                m.attachments.filter { !it.isImage && it.text != null }.forEach { a ->
                    val ext = a.name.substringAfterLast('.', "")
                    append("\n\nFicheiro anexado: ").append(a.name).append("\n```").append(ext).append('\n')
                    append(a.text).append("\n```")
                }
                if (m.context.isNotBlank()) append("\n\n---\n").append(m.context)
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

    override fun onCleared() {
        call?.cancel()
        speaker.shutdown()
        super.onCleared()
    }

    companion object {
        private val LINK_RE = Regex("https?://[^\\s<>\"'\\]]+")
        private val MEMORY_RE = Regex(
            "^(lembra-te|lembra te|lembra-te sempre|memoriza|guarda na memória|guarda na memoria)\\s*(?:que|de que|:)?\\s+(.+)",
            RegexOption.IGNORE_CASE,
        )

        const val BASE_PROMPT =
            "És um assistente prestável, honesto e direto. Responde em português de Portugal, " +
                "salvo se o utilizador escrever noutra língua. Usa Markdown quando ajudar " +
                "(listas, títulos curtos, blocos de código com a linguagem indicada). " +
                "Quando alterares código, mostra o código completo das partes alteradas e explica em poucas frases o que mudou. " +
                "Quando criares uma página web, um componente visual ou um SVG, coloca-o num único bloco de código html ou svg completo, " +
                "para o utilizador o poder pré-visualizar."
    }
}
