package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Painel de estado do portatil (servidor de conectores: /estado/json e /estado/acao). */
class LaptopClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    suspend fun status(base: String, key: String): JSONObject = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/json").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (r.code == 401) throw IOException("Chave dos conectores errada")
            if (r.code == 404) throw IOException("O servidor de conectores é antigo: volta a correr o instalador no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            JSONObject(t)
        }
    }

    /** Pedido simples ao servidor de conectores (/estado/...): GET, ou POST se houver corpo. Devolve o JSON em texto. */
    suspend fun call(base: String, key: String, path: String, body: String? = null): String = withContext(Dispatchers.IO) {
        val b = Request.Builder().url("$base/estado/$path").header("Authorization", "Bearer $key")
        if (body != null) b.post(body.toRequestBody("application/json".toMediaType())) else b.get()
        http.newBuilder().readTimeout(60, TimeUnit.SECONDS).build().newCall(b.build()).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (r.isSuccessful && t.trimStart().firstOrNull() in listOf('{', '[')) return@withContext t
            val err = runCatching { JSONObject(t).optString("error") }.getOrNull().orEmpty()
            throw IOException(if (r.code == 401) "Chave dos conectores errada" else err.ifBlank {
                if (r.code == 404 || r.isSuccessful) "Corre o instalador novo no portátil para teres isto" else "O portátil não respondeu a tempo (${r.code}). Tenta outra vez."
            })
        }
    }

    /** Versao instalada, versao nova no GitHub e progresso de uma atualizacao em curso. */
    suspend fun update(base: String, key: String, force: Boolean): JSONObject = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/atualizacao?f=${if (force) 1 else 0}").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O servidor de conectores ainda não sabe atualizar: corre o instalador novo uma vez no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            JSONObject(r.body?.string().orEmpty())
        }
    }

    /** Catalogo de modelos, os instalados no portatil e as escolhas da ultima instalacao. */
    suspend fun models(base: String, key: String): JSONObject = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/modelos").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O servidor de conectores ainda não sabe isto: corre o instalador novo uma vez no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            JSONObject(r.body?.string().orEmpty())
        }
    }

    /** Pede ao portatil para voltar a correr a instalacao com estes modelos. */
    suspend fun installModels(base: String, key: String, choice: JSONObject): String = withContext(Dispatchers.IO) {
        val body = choice.toString().toRequestBody("application/json".toMediaType())
        val req = Request.Builder().url("$base/estado/instalar-modelos").header("Authorization", "Bearer $key").post(body).build()
        http.newCall(req).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(runCatching { JSONObject(t).optString("error") }.getOrNull().orEmpty().ifBlank { "O portátil respondeu ${r.code}" })
            JSONObject(t).optString("resultado")
        }
    }

    /** Ficheiros que a IA criou no portatil, agrupados por conversa. */
    suspend fun files(base: String, key: String): org.json.JSONArray = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/ficheiros?todos=1").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O servidor de conectores ainda não tem os ficheiros: corre o instalador novo uma vez no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            org.json.JSONArray(r.body?.string().orEmpty())
        }
    }

    suspend fun fileText(base: String, key: String, folder: String, name: String): String = withContext(Dispatchers.IO) {
        val u = "$base/estado/ficheiro".toHttpUrl().newBuilder().addQueryParameter("c", folder).addQueryParameter("n", name).build()
        val req = Request.Builder().url(u).header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            val b = r.body?.bytes() ?: ByteArray(0)
            if (b.size > 400_000) "(ficheiro grande: abre-o no navegador)" else String(b, Charsets.UTF_8)
        }
    }

    /** Descarrega um ficheiro do portatil para [dest], a dizer a percentagem. */
    suspend fun download(base: String, key: String, folder: String, name: String, dest: java.io.File, progress: (Int) -> Unit) = withContext(Dispatchers.IO) {
        val u = "$base/estado/ficheiro".toHttpUrl().newBuilder().addQueryParameter("c", folder).addQueryParameter("n", name).build()
        val req = Request.Builder().url(u).header("Authorization", "Bearer $key").get().build()
        http.newBuilder().readTimeout(120, TimeUnit.SECONDS).callTimeout(0, TimeUnit.SECONDS).build().newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O ficheiro já não está no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            val body = r.body ?: throw IOException("Resposta vazia")
            val total = body.contentLength()
            var done = 0L
            var last = -1
            val part = java.io.File(dest.path + ".parte")
            body.byteStream().use { i -> part.outputStream().use { o ->
                val buf = ByteArray(1 shl 16)
                while (true) {
                    val n = i.read(buf); if (n < 0) break
                    o.write(buf, 0, n); done += n
                    val p = if (total > 0) (done * 100 / total).toInt() else 0
                    if (p != last) { last = p; progress(p) }
                }
            } }
            if (total > 0 && done != total) { part.delete(); throw IOException("O download ficou a meio; tenta outra vez") }
            dest.delete(); part.renameTo(dest)
        }
    }

    /** Diz ao portatil que o ficheiro ja esta guardado no telemovel (deixa de aparecer no painel do PC). */
    suspend fun received(base: String, key: String, folder: String, name: String, mtime: Long) = withContext(Dispatchers.IO) {
        val u = "$base/estado/ficheiro-recebido".toHttpUrl().newBuilder().addQueryParameter("c", folder).addQueryParameter("n", name).addQueryParameter("t", mtime.toString()).build()
        http.newCall(Request.Builder().url(u).header("Authorization", "Bearer $key").post("{}".toRequestBody("application/json".toMediaType())).build()).execute().close()
    }

    suspend fun logs(base: String, key: String, name: String, lines: Int = 300): JSONObject = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/registos?f=$name&n=$lines").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O servidor de conectores é antigo: corre «Reparar IA Local» no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            JSONObject(r.body?.string().orEmpty())
        }
    }

    /** Emparelhar com o codigo de 6 digitos: devolve o JSON de configuracao (o mesmo do QR). */
    suspend fun pair(ip: String, code: String): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("http://$ip:8765/ligar?codigo=${code.filter(Char::isDigit)}").post(ByteArray(0).toRequestBody()).build()
        http.newCall(req).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException(runCatching { JSONObject(t).optString("erro") }.getOrNull().orEmpty().ifBlank { "O portátil respondeu ${r.code}" })
            t
        }
    }

    /** Ditado: envia o audio e devolve o texto (Whisper no portatil). */
    suspend fun transcribe(base: String, key: String, audio: ByteArray): String = withContext(Dispatchers.IO) {
        val slow = http.newBuilder().readTimeout(120, TimeUnit.SECONDS).build()
        val req = Request.Builder().url("$base/stt").header("Authorization", "Bearer $key")
            .post(audio.toRequestBody("audio/mp4".toMediaType())).build()
        slow.newCall(req).execute().use { r ->
            val o = runCatching { JSONObject(r.body?.string().orEmpty()) }.getOrElse { JSONObject() }
            if (r.code == 404) throw IOException("O servidor de conectores é antigo: corre «Reparar IA Local» no portátil")
            if (!r.isSuccessful) throw IOException(o.optString("error").ifBlank { "O portátil respondeu ${r.code}" })
            o.optString("texto")
        }
    }

    suspend fun action(base: String, key: String, action: String, service: String = ""): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/acao?a=$action&s=$service")
            .header("Authorization", "Bearer $key").post(ByteArray(0).toRequestBody()).build()
        val cli = if (action == "atualizar" || action == "limpar") http.newBuilder().readTimeout(120, TimeUnit.SECONDS).build() else http
        cli.newCall(req).execute().use { r ->
            val o = runCatching { JSONObject(r.body?.string().orEmpty()) }.getOrElse { JSONObject() }
            if (!r.isSuccessful) throw IOException(o.optString("error").ifBlank { "O portátil respondeu ${r.code}" })
            o.optString("resultado", "Feito.")
        }
    }
}
