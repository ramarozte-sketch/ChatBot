package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.data.ServerType
import pt.rui.chatlocal.data.Settings
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Pedaco de resposta recebido em streaming. */
data class Delta(
    val content: String = "",
    val reasoning: String = "",
    val completionTokens: Int = 0,
    val toolCalls: List<ToolCallDelta> = emptyList(),
    /** Porque acabou: stop, tool_calls, length. */
    val finish: String = "",
)

/** Pedaco de um pedido de ferramenta feito pelo modelo (chega aos bocados no streaming). */
data class ToolCallDelta(val index: Int, val id: String, val name: String, val arguments: String)

/** Servidor de chat: o portatil (Open WebUI / Ollama) ou um servico na nuvem compativel com OpenAI. */
data class Endpoint(
    val base: String,
    val key: String,
    val chatPath: String,
    val modelsPath: String,
    val local: Boolean,
    val openWebUI: Boolean,
) {
    companion object {
        fun normalize(url: String): String {
            var u = url.trim().trimEnd('/')
            if (u.isNotEmpty() && !u.startsWith("http://") && !u.startsWith("https://")) u = "http://$u"
            return u
        }

        /** IP privado ou do Tailscale (100.64/10) escrito como https://100.x.y.z: o portatil serve em http na porta 8080. */
        fun lanFix(u: String): String {
            val m = Regex("^(https?)://(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})(:(\\d+))?(/.*)?$").matchEntire(u) ?: return u
            val a = m.groupValues[2].toInt(); val b = m.groupValues[3].toInt()
            val privado = a == 10 || (a == 192 && b == 168) || (a == 172 && b in 16..31) || (a == 100 && b in 64..127)
            if (!privado) return u
            val ip = "${m.groupValues[2]}.${m.groupValues[3]}.${m.groupValues[4]}.${m.groupValues[5]}"
            val porta = m.groupValues[7].ifEmpty { "8080" }
            return "http://$ip:$porta" + m.groupValues[8]
        }

        fun local(s: Settings, url: String): Endpoint {
            val owui = s.serverType == ServerType.OPEN_WEBUI
            return Endpoint(
                base = lanFix(normalize(url)),
                key = s.apiKey.trim(),
                chatPath = if (owui) "/api/chat/completions" else "/v1/chat/completions",
                modelsPath = if (owui) "/api/models" else "/v1/models",
                local = true,
                openWebUI = owui,
            )
        }

        fun cloud(s: Settings): Endpoint {
            var base = normalize(s.cloudUrl)
            if (base.startsWith("http://")) base = "https://" + base.removePrefix("http://")
            return Endpoint(
                base = base.removeSuffix("/chat/completions"),
                key = s.cloudKey.trim(),
                chatPath = "/chat/completions",
                modelsPath = "/models",
                local = false,
                openWebUI = false,
            )
        }
    }
}

data class RemoteChat(val id: String, val title: String, val updatedAt: Long)

class ApiClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.MINUTES) // modelos grandes podem demorar a comecar
        .writeTimeout(2, TimeUnit.MINUTES)
        .build()

    private val quick = http.newBuilder()
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .callTimeout(10, TimeUnit.SECONDS)
        .build()

    private val medium = http.newBuilder()
        .readTimeout(3, TimeUnit.MINUTES)
        .callTimeout(4, TimeUnit.MINUTES)
        .build()

    private fun Request.Builder.auth(ep: Endpoint): Request.Builder {
        if (ep.key.isNotBlank()) header("Authorization", "Bearer ${ep.key}")
        return this
    }

    private val json = "application/json".toMediaType()

    // ---------------- Modelos ----------------
    suspend fun listModels(ep: Endpoint, fast: Boolean = false): List<String> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(ep.base + ep.modelsPath).auth(ep).get().build()
        (if (fast) quick else http).newCall(req).execute().use { r ->
            val body = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(httpError(r.code, body))
            val arr = runCatching { JSONObject(body).optJSONArray("data") }.getOrNull() ?: JSONArray()
            (0 until arr.length())
                .map { arr.getJSONObject(it).optString("id") }
                .filter { it.isNotBlank() }
                .sorted()
        }
    }

    // ---------------- Chat ----------------
    fun newChatCall(
        ep: Endpoint,
        model: String,
        messages: JSONArray,
        temperature: Float,
        thinking: Boolean,
        tools: JSONArray? = null,
        viaProxy: Boolean = true,
        /** Identifica a conversa no portatil, para os ficheiros criados ficarem na pasta dela. */
        convId: String = "",
    ): Call {
        val body = JSONObject()
            .put("model", model)
            .put("messages", messages)
            .put("stream", true)
            .put("temperature", temperature.toDouble())
            .put("stream_options", JSONObject().put("include_usage", true))
        // Pedido para desligar o raciocinio (respostas mais rapidas). Ignorado se o servidor nao suportar.
        if (ep.local && !thinking) body.put("think", false)
        // Os modelos "Imagem" e "Video" do Open WebUI (funcao ia_local_media) nao sao do Ollama: nao levam ferramentas
        // e tem de passar pelo Open WebUI, nao pelo atalho direto ao Ollama.
        val isPipe = model.startsWith("ia_local_media.")
        if (!isPipe && tools != null && tools.length() > 0) body.put("tools", tools)
        // Com ferramentas, os modelos do Ollama ("nome:etiqueta") usam o atalho direto. O Automatico e o Qwen4 nao existem no Ollama:
        // pelo atalho davam "model was not found" e a app respondia com o modelo pequeno, sem os filtros do portatil
        val path = if (!isPipe && ':' in model && viaProxy && tools != null && tools.length() > 0 && ep.openWebUI) "/ollama/v1/chat/completions" else ep.chatPath
        val req = Request.Builder()
            .url(ep.base + path)
            .auth(ep)
            .header("Accept", "text/event-stream")
            .apply { if (convId.isNotBlank() && ep.local) header("X-IA-Local-Conversa", convId) }
            .post(body.toString().toRequestBody(json))
            .build()
        return http.newCall(req)
    }

    /** Le a resposta em streaming (Server-Sent Events) e chama onDelta para cada pedaco. */
    suspend fun stream(call: Call, onDelta: (Delta) -> Unit) = withContext(Dispatchers.IO) {
        call.execute().use { r ->
            if (!r.isSuccessful) throw IOException(httpError(r.code, r.body?.string().orEmpty()))
            val source = r.body?.source() ?: throw IOException("Resposta vazia do servidor")
            while (true) {
                val line = source.readUtf8Line() ?: break
                if (!line.startsWith("data:")) continue
                val data = line.removePrefix("data:").trim()
                if (data.isEmpty()) continue
                if (data == "[DONE]") break
                val obj = runCatching { JSONObject(data) }.getOrNull() ?: continue
                obj.optJSONObject("error")?.let { e ->
                    throw IOException(e.str("message").ifBlank { e.toString() })
                }
                obj.optJSONObject("usage")?.let { u ->
                    val ct = u.optInt("completion_tokens", 0)
                    if (ct > 0) onDelta(Delta(completionTokens = ct))
                }
                val choices = obj.optJSONArray("choices") ?: continue
                if (choices.length() == 0) continue
                choices.getJSONObject(0).str("finish_reason").takeIf { it.isNotBlank() }?.let { onDelta(Delta(finish = it)) }
                val delta = choices.getJSONObject(0).optJSONObject("delta") ?: continue
                val content = delta.str("content")
                val reasoning = delta.str("reasoning_content").ifEmpty { delta.str("reasoning") }
                val calls = delta.optJSONArray("tool_calls")?.let { arr ->
                    (0 until arr.length()).map { i ->
                        val tc = arr.getJSONObject(i)
                        val fn = tc.optJSONObject("function")
                        ToolCallDelta(
                            index = tc.optInt("index", i),
                            id = tc.str("id"),
                            name = fn?.str("name").orEmpty(),
                            arguments = fn?.let { f ->
                                if (f.isNull("arguments")) "" else f.opt("arguments")?.let { a -> if (a is JSONObject) a.toString() else a.toString() }.orEmpty()
                            }.orEmpty(),
                        )
                    }
                }.orEmpty()
                if (content.isNotEmpty() || reasoning.isNotEmpty() || calls.isNotEmpty()) {
                    onDelta(Delta(content, reasoning, toolCalls = calls))
                }
            }
        }
    }

    /** Pedido curto sem streaming (titulos, sugestoes, melhorar descricoes de imagens). */
    suspend fun complete(ep: Endpoint, model: String, system: String, user: String, maxTokens: Int = 300): String =
        withContext(Dispatchers.IO) {
            val messages = JSONArray()
                .put(JSONObject().put("role", "system").put("content", if (ep.local) "$system\n/no_think" else system))
                .put(JSONObject().put("role", "user").put("content", user))
            val body = JSONObject()
                .put("model", model)
                .put("messages", messages)
                .put("stream", false)
                .put("temperature", 0.4)
                .put("max_tokens", maxTokens)
            if (ep.local) body.put("think", false)
            val req = Request.Builder()
                .url(ep.base + ep.chatPath)
                .auth(ep)
                // Titulos e afins: o filtro do portatil nao pode trata-los como mensagens do utilizador
                .apply { if (ep.local) header("X-IA-Local-Tarefa", "1") }
                .post(body.toString().toRequestBody(json))
                .build()
            medium.newCall(req).execute().use { r ->
                val txt = r.body?.string().orEmpty()
                if (!r.isSuccessful) throw IOException(httpError(r.code, txt))
                val msg = JSONObject(txt).optJSONArray("choices")?.optJSONObject(0)?.optJSONObject("message")
                val content = msg?.str("content").orEmpty()
                // Retira raciocinio que venha no texto
                content.replace(Regex("<think>[\\s\\S]*?</think>"), "")
                    .replace(Regex("<details[\\s\\S]*?</details>"), "")
                    .trim()
            }
        }

    // ---------------- Open WebUI: conversas (sincronizacao) ----------------
    suspend fun listRemoteChats(ep: Endpoint): List<RemoteChat> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(ep.base + "/api/v1/chats/?page=1&include_pinned=true&include_folders=true").auth(ep).get().build()
        http.newCall(req).execute().use { r ->
            val body = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(httpError(r.code, body))
            val arr = JSONArray(body)
            (0 until arr.length()).map {
                val o = arr.getJSONObject(it)
                RemoteChat(o.optString("id"), o.optString("title", "Conversa"), o.optLong("updated_at", 0L))
            }.filter { it.id.isNotBlank() }.distinctBy { it.id }   // fixadas e pastas podem vir repetidas: ids iguais fechavam a app no menu
        }
    }

    /** Conversa do portatil, ou null se ja la nao existir (o Open WebUI responde 401 "could not find" nesse caso). */
    suspend fun getRemoteChat(ep: Endpoint, id: String): JSONObject? = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(ep.base + "/api/v1/chats/$id").auth(ep).get().build()
        http.newCall(req).execute().use { r ->
            val body = r.body?.string().orEmpty()
            if (!r.isSuccessful && body.contains("could not find", true)) return@withContext null
            if (!r.isSuccessful) throw IOException(httpError(r.code, body))
            JSONObject(body)
        }
    }

    /** Arquiva no portatil (sai da lista, mas pode ser recuperada em Definicoes > Arquivadas). */
    suspend fun archiveRemoteChat(ep: Endpoint, id: String) = withContext(Dispatchers.IO) {
        val cur = getRemoteChat(ep, id) ?: return@withContext
        if (cur.optBoolean("archived")) return@withContext   // o pedido alterna: nao a voltar a por na lista
        val req = Request.Builder().url(ep.base + "/api/v1/chats/$id/archive").auth(ep).post(ByteArray(0).toRequestBody()).build()
        http.newCall(req).execute().use { r -> if (!r.isSuccessful) throw IOException(httpError(r.code, r.body?.string().orEmpty())) }
    }

    /** Imagem de uma mensagem do portatil: "data:..." ou um ficheiro do Open WebUI. */
    suspend fun remoteImage(ep: Endpoint, url: String): ByteArray? = withContext(Dispatchers.IO) {
        if (url.startsWith("data:")) return@withContext runCatching { android.util.Base64.decode(url.substringAfter("base64,"), android.util.Base64.DEFAULT) }.getOrNull()
        val path = if (url.startsWith("/api/v1/files/")) url else if (Regex("^[0-9a-f-]{36}$").matches(url)) "/api/v1/files/$url/content" else return@withContext null
        runCatching {
            medium.newCall(Request.Builder().url(ep.base + path).auth(ep).get().build()).execute().use { r ->
                if (!r.isSuccessful || (r.body?.contentLength() ?: 0) > 20_000_000) null else r.body?.bytes()
            }
        }.getOrNull()
    }

    /** Cria (id nulo) ou atualiza uma conversa no Open WebUI. Devolve a resposta (id, updated_at...). */
    suspend fun saveRemoteChat(ep: Endpoint, id: String?, chat: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        val url = ep.base + if (id == null) "/api/v1/chats/new" else "/api/v1/chats/$id"
        val body = JSONObject().put("chat", chat).toString().toRequestBody(json)
        val req = Request.Builder().url(url).auth(ep).post(body).build()
        http.newCall(req).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(httpError(r.code, txt))
            JSONObject(txt).also { if (it.optString("id").isBlank()) throw IOException("O servidor não devolveu o id") }
        }
    }

    // ---------------- Conta do chat (Open WebUI) ----------------
    /** Muda o nome e/ou a palavra-passe da conta do chat. Usa a chave API; a palavra-passe atual e obrigatoria para mudar a palavra-passe. */
    suspend fun changeAccount(ep: Endpoint, senhaAtual: String, novaSenha: String?, novoNome: String?): String = withContext(Dispatchers.IO) {
        val msgs = mutableListOf<String>()
        if (!novoNome.isNullOrBlank()) {
            // (/api/v1/auths/ so aceita sessoes com palavra-passe; com a chave API le-se a conta de administrador na lista)
            val perfil = Request.Builder().url(ep.base + "/api/v1/users/").auth(ep).get().build()
            val atual = medium.newCall(perfil).execute().use { r ->
                if (!r.isSuccessful) throw IOException(httpError(r.code, r.body?.string().orEmpty()))
                val lista = JSONObject(r.body?.string().orEmpty()).getJSONArray("users")
                (0 until lista.length()).map { lista.getJSONObject(it) }.firstOrNull { it.optString("role") == "admin" }
                    ?: throw IOException("Não encontrei a tua conta no portátil")
            }
            val corpo = JSONObject()
                .put("name", novoNome.trim())
                .put("profile_image_url", atual.optString("profile_image_url", ""))
                .put("bio", if (atual.isNull("bio")) JSONObject.NULL else atual.optString("bio"))
                .put("gender", if (atual.isNull("gender")) JSONObject.NULL else atual.optString("gender"))
                .put("date_of_birth", if (atual.isNull("date_of_birth")) JSONObject.NULL else atual.optString("date_of_birth"))
            val req = Request.Builder().url(ep.base + "/api/v1/auths/update/profile").auth(ep)
                .post(corpo.toString().toRequestBody(json)).build()
            medium.newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw IOException(httpError(r.code, r.body?.string().orEmpty()))
            }
            msgs += "nome"
        }
        if (!novaSenha.isNullOrBlank()) {
            val corpo = JSONObject().put("password", senhaAtual).put("new_password", novaSenha)
            val req = Request.Builder().url(ep.base + "/api/v1/auths/update/password").auth(ep)
                .post(corpo.toString().toRequestBody(json)).build()
            medium.newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw IOException(httpError(r.code, r.body?.string().orEmpty()))
            }
            msgs += "palavra-passe"
        }
        if (msgs.isEmpty()) "Nada para alterar" else "Alterado: " + msgs.joinToString(" e ")
    }

    // ---------------- Libertar a placa grafica ----------------
    /** Pede ao Ollama para descarregar os modelos de texto da memoria (antes de gerar imagens). */
    suspend fun unloadTextModels(ep: Endpoint) = withContext(Dispatchers.IO) {
        val prefix = if (ep.openWebUI) "/ollama" else ""
        runCatching {
            val req = Request.Builder().url(ep.base + "$prefix/api/ps").auth(ep).get().build()
            val names = quick.newCall(req).execute().use { r ->
                val o = JSONObject(r.body?.string().orEmpty())
                val arr = o.optJSONArray("models") ?: JSONArray()
                (0 until arr.length()).map { arr.getJSONObject(it).optString("name") }.filter { it.isNotBlank() }
            }
            names.forEach { name ->
                val body = JSONObject().put("model", name).put("keep_alive", 0).toString().toRequestBody(json)
                val r2 = Request.Builder().url(ep.base + "$prefix/api/generate").auth(ep).post(body).build()
                runCatching { medium.newCall(r2).execute().close() }
            }
        }
    }

    private fun JSONObject.str(key: String): String = if (isNull(key)) "" else optString(key, "")

    private fun httpError(code: Int, body: String): String {
        val detail = runCatching {
            val o = JSONObject(body)
            o.optString("detail").ifBlank { o.optJSONObject("error")?.optString("message").orEmpty() }.ifBlank { o.toString() }
        }.getOrDefault(body).take(300)
        return when (code) {
            401, 403 -> "Sem autorização ($code). Verifica a chave API nas Definições. $detail"
            402 -> "Sem saldo ou limite atingido (402). $detail"
            404 -> "Endereço não encontrado (404). Confirma o endereço e o tipo de servidor. $detail"
            else -> "Erro do servidor ($code): $detail"
        }
    }
}
