package pt.rui.chatlocal.net

import android.net.Uri
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.TimeUnit

/** Pedido de inicio de sessao a decorrer (guardado ate o browser voltar a app). */
data class OAuthPending(
    val connectorId: String,
    val state: String,
    val verifier: String,
    val clientId: String,
    val tokenUrl: String,
    val redirect: String,
    val resource: String,
)

data class OAuthTokens(val access: String, val refresh: String, val expiresAt: Long)

/** O servidor MCP pediu inicio de sessao (HTTP 401). */
class McpAuthRequired(val wwwAuthenticate: String?) : IOException("Este conector pede início de sessão (OAuth).")

/**
 * OAuth 2.1 para servidores MCP (descoberta, registo dinamico do cliente e PKCE), como no protocolo MCP.
 */
class OAuthClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    private fun getJson(url: String): JSONObject? = runCatching {
        http.newCall(Request.Builder().url(url).header("Accept", "application/json").build()).execute().use { r ->
            if (!r.isSuccessful) null else JSONObject(r.body?.string().orEmpty())
        }
    }.getOrNull()

    private fun origin(url: String): String {
        val u = Uri.parse(url)
        val port = if (u.port > 0) ":${u.port}" else ""
        return "${u.scheme}://${u.host}$port"
    }

    private fun b64url(bytes: ByteArray): String =
        Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)

    private fun random(n: Int): String = b64url(ByteArray(n).also { SecureRandom().nextBytes(it) })

    /** Prepara o inicio de sessao. Devolve (URL para abrir no browser, pedido pendente). */
    suspend fun begin(connectorId: String, mcpUrl: String, wwwAuthenticate: String?, redirect: String): Pair<String, OAuthPending> =
        withContext(Dispatchers.IO) {
            // 1) Metadados do recurso protegido
            val metaUrl = wwwAuthenticate?.let { Regex("resource_metadata=\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
            val path = Uri.parse(mcpUrl).path.orEmpty().trimEnd('/')
            val prm = (metaUrl?.let { getJson(it) })
                ?: getJson(origin(mcpUrl) + "/.well-known/oauth-protected-resource" + path)
                ?: getJson(origin(mcpUrl) + "/.well-known/oauth-protected-resource")
            val issuer = prm?.optJSONArray("authorization_servers")?.optString(0)?.trimEnd('/') ?: origin(mcpUrl)
            val resource = prm?.optString("resource").orEmpty().ifBlank { mcpUrl }

            // 2) Metadados do servidor de autorizacao
            val ip = Uri.parse(issuer).path.orEmpty().trimEnd('/')
            val io = origin(issuer)
            val asm = getJson("$io/.well-known/oauth-authorization-server$ip")
                ?: getJson("$io/.well-known/openid-configuration$ip")
                ?: getJson("$issuer/.well-known/openid-configuration")
                ?: getJson("$io/.well-known/oauth-authorization-server")
                ?: throw IOException("Não encontrei o servidor de início de sessão deste conector.")
            val authUrl = asm.optString("authorization_endpoint").ifBlank { throw IOException("O servidor não indica onde iniciar sessão.") }
            val tokenUrl = asm.optString("token_endpoint").ifBlank { throw IOException("O servidor não indica onde obter o token.") }
            val regUrl = asm.optString("registration_endpoint")
            if (regUrl.isBlank()) throw IOException("Este servidor não permite registar a app automaticamente (falta o registo dinâmico).")

            // 3) Registo dinamico do cliente
            val reg = JSONObject()
                .put("client_name", "Chat Local")
                .put("redirect_uris", JSONArray().put(redirect))
                .put("grant_types", JSONArray().put("authorization_code").put("refresh_token"))
                .put("response_types", JSONArray().put("code"))
                .put("token_endpoint_auth_method", "none")
            val clientId = http.newCall(
                Request.Builder().url(regUrl).post(reg.toString().toRequestBody("application/json".toMediaType())).build()
            ).execute().use { r ->
                val txt = r.body?.string().orEmpty()
                if (!r.isSuccessful) throw IOException("O registo da app falhou (${r.code}): ${txt.take(200)}")
                JSONObject(txt).optString("client_id").ifBlank { throw IOException("O servidor não devolveu o client_id") }
            }

            // 4) PKCE e URL de autorizacao
            val verifier = random(48)
            val challenge = b64url(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray()))
            val state = random(16)
            val scopes = (prm?.optJSONArray("scopes_supported") ?: asm.optJSONArray("scopes_supported"))
                ?.let { a -> (0 until a.length()).joinToString(" ") { a.getString(it) } }.orEmpty()
            val url = Uri.parse(authUrl).buildUpon()
                .appendQueryParameter("response_type", "code")
                .appendQueryParameter("client_id", clientId)
                .appendQueryParameter("redirect_uri", redirect)
                .appendQueryParameter("code_challenge", challenge)
                .appendQueryParameter("code_challenge_method", "S256")
                .appendQueryParameter("state", state)
                .appendQueryParameter("resource", resource)
                .apply { if (scopes.isNotBlank()) appendQueryParameter("scope", scopes) }
                .build().toString()
            url to OAuthPending(connectorId, state, verifier, clientId, tokenUrl, redirect, resource)
        }

    private fun parseTokens(txt: String, oldRefresh: String): OAuthTokens {
        val o = JSONObject(txt)
        val access = o.optString("access_token").ifBlank { throw IOException("O servidor não devolveu o token") }
        val exp = o.optLong("expires_in", 3600L)
        return OAuthTokens(access, o.optString("refresh_token").ifBlank { oldRefresh }, System.currentTimeMillis() + exp * 1000)
    }

    suspend fun exchange(p: OAuthPending, code: String): OAuthTokens = withContext(Dispatchers.IO) {
        val form = FormBody.Builder()
            .add("grant_type", "authorization_code")
            .add("code", code)
            .add("redirect_uri", p.redirect)
            .add("client_id", p.clientId)
            .add("code_verifier", p.verifier)
            .add("resource", p.resource)
            .build()
        http.newCall(Request.Builder().url(p.tokenUrl).post(form).build()).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException("A troca do código falhou (${r.code}): ${txt.take(200)}")
            parseTokens(txt, "")
        }
    }

    suspend fun refresh(tokenUrl: String, clientId: String, refresh: String): OAuthTokens = withContext(Dispatchers.IO) {
        val form = FormBody.Builder()
            .add("grant_type", "refresh_token")
            .add("refresh_token", refresh)
            .add("client_id", clientId)
            .build()
        http.newCall(Request.Builder().url(tokenUrl).post(form).build()).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException("A sessão expirou (${r.code}). Inicia sessão outra vez nas Definições.")
            parseTokens(txt, refresh)
        }
    }
}
