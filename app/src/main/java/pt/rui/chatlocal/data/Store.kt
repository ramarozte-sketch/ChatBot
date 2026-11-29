package pt.rui.chatlocal.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Guarda definicoes, projetos, memoria, prompts e conversas no telemovel. */
class Store(context: Context) {
    private val chatsDir = File(context.filesDir, "chats").apply { mkdirs() }
    private val projectsFile = File(context.filesDir, "projects.json")
    private val memoryFile = File(context.filesDir, "memory.json")
    private val promptsFile = File(context.filesDir, "prompts.json")
    private val prefs = context.getSharedPreferences("definicoes", Context.MODE_PRIVATE)

    // ---------- Definicoes ----------
    fun loadSettings(): Settings = Settings(
        baseUrl = prefs.getString("baseUrl", "") ?: "",
        apiKey = prefs.getString("apiKey", "") ?: "",
        serverType = enumOr(prefs.getString("serverType", null), ServerType.OPEN_WEBUI),
        defaultModel = prefs.getString("defaultModel", "") ?: "",
        temperature = prefs.getFloat("temperature", 0.6f),
        globalInstructions = prefs.getString("globalInstructions", "") ?: "",
        theme = enumOr(prefs.getString("theme", null), ThemeMode.SYSTEM),
        style = enumOr(prefs.getString("style", null), ResponseStyle.NORMAL),
        thinking = prefs.getBoolean("thinking", true),
        webSearch = prefs.getBoolean("webSearch", false),
        autoReadLinks = prefs.getBoolean("autoReadLinks", true),
        memoryEnabled = prefs.getBoolean("memoryEnabled", true),
        speechRate = prefs.getFloat("speechRate", 1.0f),
    )

    fun saveSettings(s: Settings) {
        prefs.edit()
            .putString("baseUrl", s.baseUrl.trim())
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
            .apply()
    }

    private inline fun <reified T : Enum<T>> enumOr(v: String?, def: T): T =
        enumValues<T>().firstOrNull { it.name == v } ?: def

    // ---------- Conversas ----------
    fun loadConversations(): List<Conversation> =
        (chatsDir.listFiles { f -> f.extension == "json" } ?: emptyArray())
            .mapNotNull { f -> runCatching { convFromJson(JSONObject(f.readText())) }.getOrNull() }
            .sortedWith(compareByDescending<Conversation> { it.pinned }.thenByDescending { it.updatedAt })

    fun saveConversation(c: Conversation) {
        if (c.temporary) return
        val tmp = File(chatsDir, "${c.id}.tmp")
        tmp.writeText(convToJson(c).toString())
        tmp.renameTo(File(chatsDir, "${c.id}.json"))
    }

    fun deleteConversation(id: String) {
        File(chatsDir, "$id.json").delete()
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
    fun loadMemory(): List<String> = runCatching {
        val arr = JSONArray(memoryFile.readText())
        (0 until arr.length()).map { arr.getString(it) }
    }.getOrDefault(emptyList())

    fun saveMemory(list: List<String>) {
        memoryFile.writeText(JSONArray().apply { list.forEach { put(it) } }.toString())
    }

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

    // ---------- JSON ----------
    private fun convToJson(c: Conversation): JSONObject = JSONObject()
        .put("id", c.id)
        .put("title", c.title)
        .put("projectId", c.projectId ?: JSONObject.NULL)
        .put("model", c.model)
        .put("pinned", c.pinned)
        .put("updatedAt", c.updatedAt)
        .put("messages", JSONArray().apply { c.messages.forEach { put(msgToJson(it)) } })

    private fun convFromJson(o: JSONObject): Conversation {
        val arr = o.optJSONArray("messages") ?: JSONArray()
        return Conversation(
            id = o.getString("id"),
            title = o.optString("title", "Conversa"),
            projectId = if (o.isNull("projectId")) null else o.optString("projectId"),
            model = o.optString("model", ""),
            pinned = o.optBoolean("pinned", false),
            updatedAt = o.optLong("updatedAt", 0L),
            messages = (0 until arr.length()).map { msgFromJson(arr.getJSONObject(it)) },
        )
    }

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
        return Message(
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
