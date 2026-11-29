package pt.rui.chatlocal.net

import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

data class GhRepo(val fullName: String, val defaultBranch: String, val private: Boolean)
data class GhEntry(val name: String, val path: String, val isDir: Boolean, val size: Long)
data class GhLog(val title: String, val text: String)

/** Acesso ao GitHub com um token pessoal (so leitura). */
class GitHubClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    private fun req(token: String, url: String, accept: String = "application/vnd.github+json"): Request =
        Request.Builder()
            .url(url)
            .header("Accept", accept)
            .header("X-GitHub-Api-Version", "2022-11-28")
            .apply { if (token.isNotBlank()) header("Authorization", "Bearer ${token.trim()}") }
            .build()

    private fun get(token: String, url: String): String =
        http.newCall(req(token, url)).execute().use { r ->
            val body = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val msg = runCatching { JSONObject(body).optString("message") }.getOrDefault("")
                throw IOException(
                    when (r.code) {
                        401 -> "Token do GitHub inválido ou expirado (401)."
                        403 -> "Sem permissão no GitHub (403). $msg"
                        404 -> "Não encontrado no GitHub (404). Confirma o repositório e as permissões do token."
                        else -> "GitHub devolveu ${r.code}: $msg"
                    }
                )
            }
            body
        }

    suspend fun repos(token: String): List<GhRepo> = withContext(Dispatchers.IO) {
        val arr = JSONArray(get(token, "$API/user/repos?per_page=100&sort=pushed"))
        (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            GhRepo(o.optString("full_name"), o.optString("default_branch", "main"), o.optBoolean("private"))
        }
    }

    suspend fun list(token: String, repo: String, path: String): List<GhEntry> = withContext(Dispatchers.IO) {
        val body = get(token, "$API/repos/$repo/contents/${encodePath(path)}")
        val arr = JSONArray(body)
        (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            GhEntry(o.optString("name"), o.optString("path"), o.optString("type") == "dir", o.optLong("size"))
        }.sortedWith(compareByDescending<GhEntry> { it.isDir }.thenBy { it.name.lowercase() })
    }

    suspend fun file(token: String, repo: String, path: String): String = withContext(Dispatchers.IO) {
        val o = JSONObject(get(token, "$API/repos/$repo/contents/${encodePath(path)}"))
        val size = o.optLong("size")
        if (size > 1_000_000) throw IOException("Ficheiro demasiado grande (${size / 1024} KB).")
        val content = o.optString("content")
        if (content.isNotBlank()) {
            String(Base64.decode(content.replace("\n", ""), Base64.DEFAULT), Charsets.UTF_8)
        } else {
            // Ficheiros maiores: descarregar em bruto
            http.newCall(req(token, "$API/repos/$repo/contents/${encodePath(path)}", "application/vnd.github.raw"))
                .execute().use { r -> r.body?.string().orEmpty() }
        }
    }

    /** Log do ultimo build falhado no GitHub Actions (so as partes com erros). */
    suspend fun lastFailedLog(token: String, repo: String): GhLog = withContext(Dispatchers.IO) {
        val runs = JSONObject(get(token, "$API/repos/$repo/actions/runs?status=failure&per_page=1"))
            .optJSONArray("workflow_runs") ?: JSONArray()
        if (runs.length() == 0) throw IOException("Não há compilações falhadas em $repo.")
        val run = runs.getJSONObject(0)
        val runId = run.optLong("id")
        val title = "${run.optString("name")} #${run.optInt("run_number")} (${run.optString("display_title").take(60)})"
        val jobs = JSONObject(get(token, "$API/repos/$repo/actions/runs/$runId/jobs"))
            .optJSONArray("jobs") ?: JSONArray()
        val failed = (0 until jobs.length()).map { jobs.getJSONObject(it) }
            .firstOrNull { it.optString("conclusion") == "failure" }
            ?: throw IOException("Não encontrei o passo que falhou.")
        val log = http.newCall(req(token, "$API/repos/$repo/actions/jobs/${failed.optLong("id")}/logs"))
            .execute().use { r ->
                if (!r.isSuccessful) throw IOException("Não foi possível descarregar o log (${r.code}).")
                r.body?.string().orEmpty()
            }
        GhLog(title, trimLog(log))
    }

    /** Fica com as linhas a volta dos erros e com o fim do log. */
    private fun trimLog(log: String): String {
        val lines = log.lines().map { it.replace(Regex("^\\d{4}-\\d\\d-\\d\\dT[\\d:.]+Z\\s"), "") }
        val keep = sortedSetOf<Int>()
        val err = Regex("(?i)(error|exception|failed|e: |unresolved|cannot find|FAILURE)")
        lines.forEachIndexed { i, l ->
            if (err.containsMatchIn(l)) for (j in (i - 3)..(i + 6)) if (j in lines.indices) keep.add(j)
        }
        for (j in (lines.size - 40).coerceAtLeast(0) until lines.size) keep.add(j)
        val out = StringBuilder()
        var last = -2
        for (i in keep) {
            if (i != last + 1) out.append("…\n")
            out.append(lines[i]).append('\n')
            last = i
        }
        return out.toString().takeLast(20_000)
    }

    private fun encodePath(path: String): String =
        path.split('/').filter { it.isNotEmpty() }.joinToString("/") { java.net.URLEncoder.encode(it, "UTF-8").replace("+", "%20") }

    companion object {
        private const val API = "https://api.github.com"
    }
}
