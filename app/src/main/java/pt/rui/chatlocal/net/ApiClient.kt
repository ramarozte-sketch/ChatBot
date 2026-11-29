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
)

/**
 * Fala com o servidor local usando a API compativel com OpenAI:
 *  - Open WebUI: /api/models e /api/chat/completions (com chave API)
 *  - Ollama:     /v1/models  e /v1/chat/completions
 */
class ApiClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.MINUTES) // modelos grandes podem demorar a comecar
        .writeTimeout(2, TimeUnit.MINUTES)
        .build()

    private fun base(s: Settings): String {
        var u = s.baseUrl.trim().trimEnd('/')
        if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://$u"
        return u
    }

    private fun modelsPath(s: Settings) =
        if (s.serverType == ServerType.OLLAMA) "/v1/models" else "/api/models"

    private fun chatPath(s: Settings) =
        if (s.serverType == ServerType.OLLAMA) "/v1/chat/completions" else "/api/chat/completions"

    private fun Request.Builder.auth(s: Settings): Request.Builder {
        if (s.apiKey.isNotBlank()) header("Authorization", "Bearer ${s.apiKey.trim()}")
        return this
    }

    suspend fun listModels(s: Settings): List<String> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(base(s) + modelsPath(s)).auth(s).get().build()
        http.newCall(req).execute().use { r ->
            val body = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(httpError(r.code, body))
            val arr = runCatching { JSONObject(body).optJSONArray("data") }.getOrNull() ?: JSONArray()
            (0 until arr.length())
                .map { arr.getJSONObject(it).optString("id") }
                .filter { it.isNotBlank() }
                .sorted()
        }
    }

    fun newChatCall(s: Settings, model: String, messages: JSONArray, thinking: Boolean): Call {
        val body = JSONObject()
            .put("model", model)
            .put("messages", messages)
            .put("stream", true)
            .put("temperature", s.temperature.toDouble())
            .put("stream_options", JSONObject().put("include_usage", true))
        // Pedido para desligar o raciocinio (respostas mais rapidas). Ignorado se o servidor nao suportar.
        if (!thinking) body.put("think", false)
        val req = Request.Builder()
            .url(base(s) + chatPath(s))
            .auth(s)
            .header("Accept", "text/event-stream")
            .post(body.toString().toRequestBody("application/json".toMediaType()))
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
                val delta = choices.getJSONObject(0).optJSONObject("delta") ?: continue
                val content = delta.str("content")
                val reasoning = delta.str("reasoning_content").ifEmpty { delta.str("reasoning") }
                if (content.isNotEmpty() || reasoning.isNotEmpty()) onDelta(Delta(content, reasoning))
            }
        }
    }

    private fun JSONObject.str(key: String): String = if (isNull(key)) "" else optString(key, "")

    private fun httpError(code: Int, body: String): String {
        val detail = runCatching { JSONObject(body).let { it.optString("detail").ifBlank { it.toString() } } }
            .getOrDefault(body)
            .take(300)
        return when (code) {
            401, 403 -> "Sem autorização ($code). Verifica a chave API nas Definições. $detail"
            404 -> "Endereço não encontrado (404). Confirma o tipo de servidor e o endereço. $detail"
            else -> "Erro do servidor ($code): $detail"
        }
    }
}
