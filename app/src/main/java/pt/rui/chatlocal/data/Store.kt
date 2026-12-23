package pt.rui.chatlocal.data

import android.content.Context
import kotlinx.coroutines.asCoroutineDispatcher
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Guarda definicoes, projetos, memoria, prompts, imagens e conversas no telemovel. */
class Store(context: Context) {
    private val chatsDir = File(context.filesDir, "chats").apply { mkdirs() }
    val imagesDir = File(context.filesDir, "imagens").apply { mkdirs() }
    /** Ficheiros criados nas conversas do telemovel: uma pasta por conversa. */
    val filesDir = File(context.filesDir, "ficheiros").apply { mkdirs() }
    private val mediaDir = File(context.filesDir, "midia").apply { mkdirs() }.also { Media.dir = it }
    private val imagesFile = File(context.filesDir, "imagens.json")
    private val projectsFile = File(context.filesDir, "projects.json")
    private val memoryFile = File(context.filesDir, "memory.json")
    private val promptsFile = File(context.filesDir, "prompts.json")
    private val prefs = context.getSharedPreferences("definicoes", Context.MODE_PRIVATE)

    // ---------- Definicoes ----------
    fun loadSettings(): Settings = Settings(
        baseUrl = str("baseUrl"),
        remoteUrl = str("remoteUrl"),
        apiKey = str("apiKey"),
        serverType = enumOr(prefs.getString("serverType", null), ServerType.OPEN_WEBUI),
        defaultModel = str("defaultModel"),
        temperature = prefs.getFloat("temperature", 0.6f),
        globalInstructions = str("globalInstructions"),
        theme = enumOr(prefs.getString("theme", null), ThemeMode.SYSTEM),
        style = enumOr(prefs.getString("style", null), ResponseStyle.NORMAL),
        thinking = prefs.getBoolean("thinking", true),
        webSearch = prefs.getBoolean("webSearch", false),
        autoReadLinks = prefs.getBoolean("autoReadLinks", true),
        memoryEnabled = prefs.getBoolean("memoryEnabled", true),
        speechRate = prefs.getFloat("speechRate", 1.0f),
        autoTitles = prefs.getBoolean("autoTitles", true),
        followups = prefs.getBoolean("followups", true),
        notifications = prefs.getBoolean("notifications", true),
        // Passou a vir ligada por defeito: quem a tinha desligada sem nunca a ter escolhido passa a ter ligada (uma vez)
        syncOpenWebUI = if (!prefs.getBoolean("syncPadrao2", false)) { prefs.edit().putBoolean("syncPadrao2", true).putBoolean("syncOpenWebUI", true).apply(); true } else prefs.getBoolean("syncOpenWebUI", true),
        cloudUrl = str("cloudUrl"),
        cloudKey = str("cloudKey"),
        cloudModel = str("cloudModel"),
        githubToken = str("githubToken"),
        githubRepo = str("githubRepo"),
        imageEngine = enumOr(prefs.getString("imageEngine", null), ImageEngine.LOCAL),
        comfyUrl = str("comfyUrl"),
        imageCheckpoint = str("imageCheckpoint"),
        pollinationsKey = str("pollinationsKey"),
        connectorsEnabled = prefs.getBoolean("connectorsEnabled", false),
        connectorsUrl = str("connectorsUrl"),
        connectorsKey = str("connectorsKey"),
        confirmActions = prefs.getBoolean("confirmActions", true),
        lockApp = prefs.getBoolean("lockApp", false),
        lockActions = prefs.getBoolean("lockActions", true),
        naturalVoice = prefs.getBoolean("naturalVoice", false),
        imagesInChat = prefs.getBoolean("imagesInChat", true),
        tailscaleIp = str("tailscaleIp"),
        laptopMacs = str("laptopMacs"),
        laptopBroadcast = str("laptopBroadcast"),
        quickCommands = prefs.getBoolean("quickCommands", true),
        fastModel = str("fastModel"),
        profile = enumOr(prefs.getString("profile", null), Profile.NORMAL),
        cloudFallback = prefs.getBoolean("cloudFallback", true),
        whisperDictation = prefs.getBoolean("whisperDictation", false),
        serviceAlerts = prefs.getBoolean("serviceAlerts", false),
        phoneCalendar = prefs.getBoolean("phoneCalendar", false),
        phoneReminders = prefs.getBoolean("phoneReminders", true),
        phoneLocation = prefs.getBoolean("phoneLocation", false),
    )

    private fun str(key: String): String = prefs.getString(key, "") ?: ""

    fun saveSettings(s: Settings) {
        prefs.edit()
            .putString("baseUrl", s.baseUrl.trim())
            .putString("remoteUrl", s.remoteUrl.trim())
            .putString("apiKey", s.apiKey.trim())
            .putString("serverType", s.serverType.name)
            .putString("defaultModel", s.defaultModel)
            .putFloat("temperature", s.temperature)
            .putString("globalInstructions", s.globalInstructions)
            .putString("theme", s.theme.name)
            .putString("style", s.style.name)
            .putBoolean("thinking", s.thinking)
            .putBoolean("webSearch", s.webSearch)
            .putBoolean("autoReadLinks", s.autoReadLinks)
            .putBoolean("memoryEnabled", s.memoryEnabled)
            .putFloat("speechRate", s.speechRate)
            .putBoolean("autoTitles", s.autoTitles)
            .putBoolean("followups", s.followups)
            .putBoolean("notifications", s.notifications)
            .putBoolean("syncOpenWebUI", s.syncOpenWebUI)
            .putString("cloudUrl", s.cloudUrl.trim())
            .putString("cloudKey", s.cloudKey.trim())
            .putString("cloudModel", s.cloudModel.trim())
            .putString("githubToken", s.githubToken.trim())
            .putString("githubRepo", s.githubRepo.trim())
            .putString("imageEngine", s.imageEngine.name)
            .putString("comfyUrl", s.comfyUrl.trim())
            .putString("imageCheckpoint", s.imageCheckpoint.trim())
            .putString("pollinationsKey", s.pollinationsKey.trim())
            .putBoolean("connectorsEnabled", s.connectorsEnabled)
            .putString("connectorsUrl", s.connectorsUrl.trim())
            .putString("connectorsKey", s.connectorsKey.trim())
            .putBoolean("confirmActions", s.confirmActions)
            .putBoolean("lockApp", s.lockApp)
            .putBoolean("lockActions", s.lockActions)
            .putBoolean("naturalVoice", s.naturalVoice)
            .putBoolean("imagesInChat", s.imagesInChat)
            .putString("tailscaleIp", s.tailscaleIp.trim())
            .putString("laptopMacs", s.laptopMacs.trim())
            .putString("laptopBroadcast", s.laptopBroadcast.trim())
            .putBoolean("quickCommands", s.quickCommands)
            .putString("fastModel", s.fastModel)
            .putString("profile", s.profile.name)
            .putBoolean("cloudFallback", s.cloudFallback)
            .putBoolean("whisperDictation", s.whisperDictation)
            .putBoolean("serviceAlerts", s.serviceAlerts)
            .putBoolean("phoneCalendar", s.phoneCalendar)
            .putBoolean("phoneReminders", s.phoneReminders)
            .putBoolean("phoneLocation", s.phoneLocation)
            .apply()
    }

    // ---------- Rotinas ----------
    private val routinesFile = File(context.filesDir, "rotinas.json")

    fun loadRoutines(): List<Routine> = runCatching {
        val arr = JSONArray(routinesFile.readText())
        (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            val d = o.optJSONArray("days")
            Routine(
                id = o.getString("id"),
                name = o.optString("name"),
                prompt = o.optString("prompt"),
                hour = o.optInt("hour", 8),
                minute = o.optInt("minute", 0),
                days = if (d == null) (1..7).toSet() else (0 until d.length()).map { d.getInt(it) }.toSet(),
                everyHours = o.optInt("everyHours", 0),
                onlyImportant = o.optBoolean("onlyImportant", false),
                enabled = o.optBoolean("enabled", true),
                lastRun = o.optLong("lastRun", 0),
                lastResult = o.optString("lastResult"),
            )
        }
    }.getOrDefault(emptyList())

    @Synchronized
    fun saveRoutines(list: List<Routine>) {
        val arr = JSONArray()
        list.forEach { r ->
            arr.put(
                JSONObject().put("id", r.id).put("name", r.name).put("prompt", r.prompt)
                    .put("hour", r.hour).put("minute", r.minute).put("days", JSONArray(r.days.sorted()))
                    .put("everyHours", r.everyHours).put("onlyImportant", r.onlyImportant).put("enabled", r.enabled)
                    .put("lastRun", r.lastRun).put("lastResult", r.lastResult)
            )
        }
        routinesFile.writeText(arr.toString())
    }

    private inline fun <reified T : Enum<T>> enumOr(v: String?, def: T): T =
        enumValues<T>().firstOrNull { it.name == v } ?: def

    // ---------- Conversas ----------
    fun loadConversations(): List<Conversation> {
        val files = chatsDir.listFiles { f -> f.extension == "json" } ?: emptyArray()
        val list = files.mapNotNull { f ->
            runCatching {
                val c = convFromJson(JSONObject(f.readText()))
                // Conversas de versoes antigas, com as imagens dentro do texto: passam para ficheiros (uma vez)
                val m = c.messages.map { Media.store(it) }
                if (m.indices.all { m[it] === c.messages[it] }) c else c.copy(messages = m).also { saveConversation(it) }
            }.onFailure { e -> pt.rui.chatlocal.AppLog.e("abrir a conversa ${f.name}", e) }.getOrNull()
        }
        // Imagens de conversas apagadas. Se alguma conversa nao abriu, nao se apaga nada: podia ser dela
        if (list.size == files.size) runCatching {
            val used = list.flatMap { c -> c.messages.flatMap { Media.of(it) } }.toSet()
            val old = System.currentTimeMillis() - 2 * 86_400_000L
            mediaDir.listFiles()?.filter { it.name !in used && it.lastModified() < old }?.forEach { it.delete() }
        }
        return list.sortedWith(ORDER)
    }

    /** Ainda ha conversas com as imagens dentro do texto? (a primeira abertura demora mais) */
    fun needsTidy(): Boolean = (chatsDir.listFiles() ?: emptyArray()).sumOf { it.length() } > 30_000_000L && mediaDir.list().isNullOrEmpty()

    companion object {
        /** Fixadas primeiro, depois as mais recentes. */
        val ORDER: Comparator<Conversation> = compareByDescending<Conversation> { it.pinned }.thenByDescending { it.updatedAt }

        /** Uma so fila para o disco: as gravacoes ficam por ordem e nunca param o ecra. */
        private val queue = java.util.concurrent.Executors.newSingleThreadExecutor { r -> Thread(r, "disco") }
        val disk = queue.asCoroutineDispatcher()

        /** Espera que fique tudo gravado (nao chamar no fio do ecra). */
        fun flush() { queue.submit {}.get() }
    }

    private val waiting = java.util.concurrent.ConcurrentHashMap<String, Conversation>()

    /** Grava em segundo plano; se houver varias versoes a espera, so grava a ultima. */
    fun saveLater(c: Conversation) {
        if (c.temporary) return
        waiting[c.id] = c
        queue.execute {
            waiting.remove(c.id)?.let { runCatching { saveConversation(it) }.onFailure { e -> pt.rui.chatlocal.AppLog.e("gravar conversa", e) } }
        }
    }

    fun deleteLater(id: String) {
        waiting.remove(id)
        queue.execute { runCatching { deleteConversation(id) } }
    }

    fun saveConversation(c: Conversation) {
        if (c.temporary) return
        val tmp = File(chatsDir, "${c.id}.tmp")
        tmp.writeText(convToJson(c).toString())
        tmp.renameTo(File(chatsDir, "${c.id}.json"))
    }

    fun deleteConversation(id: String) {
        File(chatsDir, "$id.json").delete()
        File(filesDir, id).deleteRecursively()
    }

    // ---------- Projetos ----------
    fun loadProjects(): List<Project> = runCatching {
        val arr = JSONArray(projectsFile.readText())
        (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            val files = o.optJSONArray("files") ?: JSONArray()
            Project(
                id = o.getString("id"),
                name = o.getString("name"),
                instructions = o.optString("instructions", ""),
                files = (0 until files.length()).map { i ->
                    val f = files.getJSONObject(i)
                    ProjectFile(f.optString("name", "ficheiro"), f.optString("text", ""))
                },
            )
        }
    }.getOrDefault(emptyList())

    fun saveProjects(list: List<Project>) {
        val arr = JSONArray()
        list.forEach { p ->
            val files = JSONArray()
            p.files.forEach { f -> files.put(JSONObject().put("name", f.name).put("text", f.text)) }
            arr.put(
                JSONObject()
                    .put("id", p.id)
                    .put("name", p.name)
                    .put("instructions", p.instructions)
                    .put("files", files)
            )
        }
        projectsFile.writeText(arr.toString())
    }

    // ---------- Memoria ----------
    /** Inclui os factos apagados, para que o portatil tambem os apague. As versoes antigas guardavam so os textos. */
    fun loadMemory(): List<MemoryItem> = runCatching {
        val arr = JSONArray(memoryFile.readText())
        (0 until arr.length()).map { i ->
            val o = arr.optJSONObject(i)
            if (o == null) MemoryItem(arr.getString(i), 1) else MemoryItem(o.getString("texto"), o.optLong("t", 1), o.optBoolean("apagado", false))
        }
    }.getOrDefault(emptyList())

    fun saveMemory(list: List<MemoryItem>) {
        val tmp = File(memoryFile.path + ".tmp")
        tmp.writeText(memoryToJson(list).toString())
        tmp.renameTo(memoryFile)
    }

    fun memoryToJson(list: List<MemoryItem>): JSONArray =
        JSONArray().apply { list.forEach { put(JSONObject().put("texto", it.text).put("t", it.t).put("apagado", it.deleted)) } }

    fun memoryFromJson(arr: JSONArray): List<MemoryItem> =
        (0 until arr.length()).map { arr.getJSONObject(it) }.map { MemoryItem(it.getString("texto"), it.optLong("t", 1), it.optBoolean("apagado", false)) }

    /** Conversas eliminadas aqui que ainda faltam arquivar no portatil (sem ligacao na altura). */
    fun pendingArchive(): Set<String> = prefs.getStringSet("porArquivar", emptySet()).orEmpty().toSet()
    fun setPendingArchive(ids: Set<String>) = prefs.edit().putStringSet("porArquivar", ids).apply()

    // ---------- Prompts guardados ----------
    fun loadPrompts(): List<SavedPrompt> = runCatching {
        val arr = JSONArray(promptsFile.readText())
        (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            SavedPrompt(o.getString("id"), o.optString("title", ""), o.optString("text", ""))
        }
    }.getOrDefault(emptyList())

    fun savePrompts(list: List<SavedPrompt>) {
        val arr = JSONArray()
        list.forEach { arr.put(JSONObject().put("id", it.id).put("title", it.title).put("text", it.text)) }
        promptsFile.writeText(arr.toString())
    }

    // ---------- Conectores ----------
    private val connectorsFile = File(context.filesDir, "connectors.json")

    fun loadConnectors(): List<Connector> {
        if (!connectorsFile.exists()) {
            // Primeira vez: cria o conector do portatil (com o URL/chave antigos, se existirem)
            val s = loadSettings()
            val list = listOf(
                Connector(name = "Conectores do Rui (portátil)", url = s.connectorsUrl, auth = s.connectorsKey, builtIn = true)
            )
            saveConnectors(list)
            return list
        }
        return runCatching {
            val arr = JSONArray(connectorsFile.readText())
            (0 until arr.length()).map {
                val o = arr.getJSONObject(it)
                Connector(
                    id = o.getString("id"),
                    name = o.optString("name", "Conector"),
                    url = o.optString("url", ""),
                    auth = o.optString("auth", ""),
                    enabled = o.optBoolean("enabled", true),
                    builtIn = o.optBoolean("builtIn", false),
                    oauthClientId = o.optString("oauthClientId", ""),
                    oauthTokenUrl = o.optString("oauthTokenUrl", ""),
                    oauthAccess = o.optString("oauthAccess", ""),
                    oauthRefresh = o.optString("oauthRefresh", ""),
                    oauthExpires = o.optLong("oauthExpires", 0L),
                )
            }
        }.getOrDefault(emptyList())
    }

    fun saveConnectors(list: List<Connector>) {
        val arr = JSONArray()
        list.forEach {
            arr.put(
                JSONObject().put("id", it.id).put("name", it.name).put("url", it.url)
                    .put("auth", it.auth).put("enabled", it.enabled).put("builtIn", it.builtIn)
                    .put("oauthClientId", it.oauthClientId).put("oauthTokenUrl", it.oauthTokenUrl)
                    .put("oauthAccess", it.oauthAccess).put("oauthRefresh", it.oauthRefresh)
                    .put("oauthExpires", it.oauthExpires)
            )
        }
        connectorsFile.writeText(arr.toString())
    }

    // ---------- Imagens ----------
    fun loadImages(): List<GeneratedImage> = runCatching {
        val arr = JSONArray(imagesFile.readText())
        (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            GeneratedImage(
                id = o.getString("id"),
                file = o.getString("file"),
                prompt = o.optString("prompt", ""),
                engine = o.optString("engine", ""),
                width = o.optInt("width", 0),
                height = o.optInt("height", 0),
                seed = o.optLong("seed", 0L),
                createdAt = o.optLong("createdAt", 0L),
            )
        }.filter { File(imagesDir, it.file).exists() }
    }.getOrDefault(emptyList())

    fun saveImages(list: List<GeneratedImage>) {
        val arr = JSONArray()
        list.forEach {
            arr.put(
                JSONObject()
                    .put("id", it.id)
                    .put("file", it.file)
                    .put("prompt", it.prompt)
                    .put("engine", it.engine)
                    .put("width", it.width)
                    .put("height", it.height)
                    .put("seed", it.seed)
                    .put("createdAt", it.createdAt)
            )
        }
        imagesFile.writeText(arr.toString())
    }

    // ---------- JSON ----------
    private fun convToJson(c: Conversation): JSONObject = JSONObject()
        .put("id", c.id)
        .put("title", c.title)
        .put("projectId", c.projectId ?: JSONObject.NULL)
        .put("model", c.model)
        .put("pinned", c.pinned)
        .put("updatedAt", c.updatedAt)
        .put("titled", c.titled)
        .put("remoteId", c.remoteId ?: JSONObject.NULL)
        .put("fromLaptop", c.fromLaptop)
        .put("syncedLeaf", c.syncedLeaf ?: JSONObject.NULL)
        .put("syncedTitle", c.syncedTitle)
        .put("syncedAt", c.syncedAt)
        .put("detached", c.detached)
        .put("followups", JSONArray().apply { c.followups.forEach { put(it) } })
        .put("messages", JSONArray().apply { c.messages.forEach { put(msgToJson(it)) } })

    private fun convFromJson(o: JSONObject): Conversation {
        val arr = o.optJSONArray("messages") ?: JSONArray()
        val fu = o.optJSONArray("followups") ?: JSONArray()
        return Conversation(
            id = o.getString("id"),
            title = o.optString("title", "Conversa"),
            projectId = if (o.isNull("projectId")) null else o.optString("projectId"),
            model = o.optString("model", ""),
            pinned = o.optBoolean("pinned", false),
            updatedAt = o.optLong("updatedAt", 0L),
            titled = o.optBoolean("titled", false),
            remoteId = if (o.isNull("remoteId")) null else o.optString("remoteId").ifBlank { null },
            fromLaptop = o.optBoolean("fromLaptop", false),
            syncedLeaf = if (o.isNull("syncedLeaf")) null else o.optString("syncedLeaf").ifBlank { null },
            syncedTitle = o.optString("syncedTitle"),
            syncedAt = o.optLong("syncedAt", 0L),
            detached = o.optBoolean("detached", false),
            followups = (0 until fu.length()).map { fu.getString(it) },
            messages = (0 until arr.length()).map { msgFromJson(arr.getJSONObject(it)) },
        )
    }

    private fun altToJson(a: Alt): JSONObject = JSONObject()
        .put("content", a.content)
        .put("thinking", a.thinking)
        .put("model", a.model)
        .put("durationMs", a.durationMs)
        .put("tokens", a.tokens)
        .put("tokensEstimated", a.tokensEstimated)
        .put("error", a.error)

    private fun altFromJson(o: JSONObject): Alt = Alt(
        content = o.optString("content", ""),
        thinking = o.optString("thinking", ""),
        model = o.optString("model", ""),
        durationMs = o.optLong("durationMs", 0L),
        tokens = o.optInt("tokens", 0),
        tokensEstimated = o.optBoolean("tokensEstimated", true),
        error = o.optBoolean("error", false),
    )

    private fun msgToJson(m: Message): JSONObject = JSONObject()
        .put("id", m.id)
        .put("role", m.role)
        .put("content", m.content)
        .put("thinking", m.thinking)
        .put("model", m.model)
        .put("error", m.error)
        .put("createdAt", m.createdAt)
        .put("context", m.context)
        .put("durationMs", m.durationMs)
        .put("tokens", m.tokens)
        .put("tokensEstimated", m.tokensEstimated)
        .put("shown", m.shown)
        .put("versions", JSONArray().apply { m.versions.forEach { put(altToJson(it)) } })
        .put("images", JSONArray().apply { m.images.forEach { put(it) } })
        .put("files", JSONArray().apply { m.files.forEach { put(it) } })
        .put("toolUses", JSONArray().apply {
            m.toolUses.forEach {
                put(JSONObject().put("name", it.name).put("args", it.args).put("result", it.result).put("ok", it.ok))
            }
        })
        .put("sources", JSONArray().apply {
            m.sources.forEach { put(JSONObject().put("title", it.title).put("url", it.url)) }
        })
        .put("attachments", JSONArray().apply {
            m.attachments.forEach { a ->
                put(
                    JSONObject()
                        .put("name", a.name)
                        .put("mime", a.mime)
                        .put("base64", a.base64 ?: JSONObject.NULL)
                        .put("text", a.text ?: JSONObject.NULL)
                )
            }
        })

    private fun msgFromJson(o: JSONObject): Message {
        val arr = o.optJSONArray("attachments") ?: JSONArray()
        val src = o.optJSONArray("sources") ?: JSONArray()
        val ver = o.optJSONArray("versions") ?: JSONArray()
        val tu = o.optJSONArray("toolUses") ?: JSONArray()
        val im = o.optJSONArray("images") ?: JSONArray()
        return Message(
            images = (0 until im.length()).map { im.getString(it) },
            files = o.optJSONArray("files")?.let { f -> (0 until f.length()).map { f.getString(it) } }.orEmpty(),
            toolUses = (0 until tu.length()).map {
                val t = tu.getJSONObject(it)
                ToolUse(t.optString("name"), t.optString("args"), t.optString("result"), t.optBoolean("ok", true))
            },
            id = o.optString("id", newId()),
            role = o.optString("role", "user"),
            content = o.optString("content", ""),
            thinking = o.optString("thinking", ""),
            model = o.optString("model", ""),
            error = o.optBoolean("error", false),
            createdAt = o.optLong("createdAt", 0L),
            context = o.optString("context", ""),
            durationMs = o.optLong("durationMs", 0L),
            tokens = o.optInt("tokens", 0),
            tokensEstimated = o.optBoolean("tokensEstimated", true),
            shown = o.optInt("shown", -1),
            versions = (0 until ver.length()).map { altFromJson(ver.getJSONObject(it)) },
            sources = (0 until src.length()).map {
                val s = src.getJSONObject(it)
                Source(s.optString("title", ""), s.optString("url", ""))
            },
            attachments = (0 until arr.length()).map {
                val a = arr.getJSONObject(it)
                Attachment(
                    name = a.optString("name", "anexo"),
                    mime = a.optString("mime", ""),
                    base64 = if (a.isNull("base64")) null else a.optString("base64"),
                    text = if (a.isNull("text")) null else a.optString("text"),
                )
            },
        )
    }
}
