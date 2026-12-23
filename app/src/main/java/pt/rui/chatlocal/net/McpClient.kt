package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Ferramenta oferecida por um servidor MCP. */
data class McpTool(
    val name: String,
    val title: String,
    val description: String,
    val schema: JSONObject,
    val readOnly: Boolean,
    /** Conector de onde vem a ferramenta, e o nome original no servidor. */
    val connectorId: String = "",
    val connectorName: String = "",
    val callName: String = name,
)

/**
 * Cliente MCP minimo (transporte "Streamable HTTP", JSON-RPC 2.0).
 * Fala com o servidor "Conectores do Rui" que corre no portatil.
 */
class McpClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .callTimeout(120, TimeUnit.SECONDS)
        .build()
    private val json = "application/json".toMediaType()
    private var sessionId: String? = null
    private var sessionUrl: String? = null
    private var nextId = 1

    /** Compilar no GitHub demora minutos e a resposta so vem no fim. */
    private val slow = http.newBuilder().readTimeout(15, TimeUnit.MINUTES).callTimeout(15, TimeUnit.MINUTES).build()

    private class Current { @Volatile var call: okhttp3.Call? = null; @Volatile var gone = false }
    private val current = ThreadLocal<Current>()

    /** Ao carregar em Parar larga logo a ligacao, em vez de esperar pelo fim da ferramenta. */
    private suspend fun <T> cancellable(block: () -> T): T = kotlinx.coroutines.suspendCancellableCoroutine { cont ->
        val c = Current()
        cont.invokeOnCancellation { c.gone = true; c.call?.cancel() }
        Dispatchers.IO.dispatch(cont.context, Runnable {
            current.set(c)
            val r = try { runCatching(block) } finally { current.remove() }
            cont.resumeWith(r)
        })
    }

    private fun post(url: String, key: String, body: JSONObject): JSONObject? {
        // Ferramentas que podem demorar. Com 90 segundos para todas, a app desistia mas o comando continuava no portatil, e o modelo repetia-o
        val long = body.optJSONObject("params")?.optString("name").orEmpty().let { n -> n.startsWith("github_") || n.startsWith("chrome_") || n.startsWith("gerar_") || n in setOf("pc_executar", "pc_python") }
        val req = Request.Builder()
            .url(url)
            .header("Accept", "application/json, text/event-stream")
            .header("MCP-Protocol-Version", "2025-06-18")
            .apply {
                val k = key.trim()
                if (k.isNotEmpty()) {
                    val colon = k.indexOf(':')
                    val isHeader = colon > 0 && !k.startsWith("Bearer ", true) &&
                        k.substring(0, colon).all { it.isLetterOrDigit() || it == '-' || it == '_' }
                    when {
                        isHeader -> header(k.substring(0, colon).trim(), k.substring(colon + 1).trim())
                        k.startsWith("Bearer ", true) -> header("Authorization", k)
                        else -> header("Authorization", "Bearer $k")
                    }
                }
                sessionId?.takeIf { sessionUrl == url }?.let { header("Mcp-Session-Id", it) }
            }
            .post(body.toString().toRequestBody(json))
            .build()
        val call = (if (long) slow else http).newCall(req)
        current.get()?.let { c -> c.call = call; if (c.gone) throw IOException("Parado") }
        call.execute().use { r ->
            r.header("Mcp-Session-Id")?.let { sessionId = it; sessionUrl = url }
            val text = r.body?.string().orEmpty()
            if (r.code == 401) throw McpAuthRequired(r.header("WWW-Authenticate"))
            if (r.code == 403) throw IOException("Sem permissão no servidor de conectores (403). Confirma a chave nas Definições.")
            if (r.code == 404 && sessionId != null) { sessionId = null; throw IOException("Sessão expirada") }
            if (!r.isSuccessful) throw IOException("O servidor de conectores respondeu ${r.code}: ${text.take(200)}")
            if (text.isBlank()) return null
            val type = r.header("Content-Type").orEmpty()
            val payload = if (type.contains("event-stream")) {
                // Le a ultima mensagem "data:" do stream SSE
                text.lines().filter { it.startsWith("data:") }.map { it.removePrefix("data:").trim() }
                    .lastOrNull { it.startsWith("{") } ?: return null
            } else text
            return JSONObject(payload)
        }
    }

    private fun rpc(url: String, key: String, method: String, params: JSONObject): JSONObject {
        val body = JSONObject().put("jsonrpc", "2.0").put("id", nextId++).put("method", method).put("params", params)
        val res = post(url, key, body) ?: throw IOException("Resposta vazia do servidor de conectores")
        res.optJSONObject("error")?.let { e -> throw IOException(e.optString("message", "erro do servidor")) }
        return res.optJSONObject("result") ?: JSONObject()
    }

    private fun initialize(url: String, key: String) {
        sessionId = null
        rpc(
            url, key, "initialize",
            JSONObject()
                .put("protocolVersion", "2025-06-18")
                .put("capabilities", JSONObject())
                .put("clientInfo", JSONObject().put("name", "Chat Local").put("version", "3.0")),
        )
        runCatching {
            post(url, key, JSONObject().put("jsonrpc", "2.0").put("method", "notifications/initialized"))
        }
    }

    private fun <T> withSession(url: String, key: String, block: () -> T): T {
        if (sessionUrl != url) initialize(url, key)
        return try {
            block()
        } catch (e: IOException) {
            if (e.message == "Sessão expirada") { initialize(url, key); block() } else throw e
        }
    }

    suspend fun listTools(url: String, key: String): List<McpTool> = withContext(Dispatchers.IO) {
        initialize(url, key)
        val res = withSession(url, key) { rpc(url, key, "tools/list", JSONObject()) }
        val arr = res.optJSONArray("tools") ?: JSONArray()
        (0 until arr.length()).map {
            val t = arr.getJSONObject(it)
            val ann = t.optJSONObject("annotations")
            McpTool(
                name = t.optString("name"),
                title = t.optString("title").ifBlank { ann?.optString("title").orEmpty() }.ifBlank { t.optString("name") },
                description = t.optString("description"),
                schema = t.optJSONObject("inputSchema") ?: JSONObject().put("type", "object").put("properties", JSONObject()),
                readOnly = ann?.optBoolean("readOnlyHint", false) ?: false,
            )
        }
    }

    /** Executa uma ferramenta. Devolve (texto do resultado, correu bem). */
    suspend fun callTool(url: String, key: String, name: String, args: JSONObject): Pair<String, Boolean> =
        cancellable {
            val res = withSession(url, key) {
                rpc(url, key, "tools/call", JSONObject().put("name", name).put("arguments", args))
            }
            val content = res.optJSONArray("content") ?: JSONArray()
            val text = buildString {
                for (i in 0 until content.length()) {
                    val c = content.getJSONObject(i)
                    if (c.optString("type") == "text") append(c.optString("text")).append('\n')
                }
                if (isEmpty()) res.optJSONObject("structuredContent")?.let { append(it.toString()) }
            }.trim()
            text.ifBlank { "(sem resultado)" } to !res.optBoolean("isError", false)
        }
}
