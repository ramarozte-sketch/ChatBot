package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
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

    suspend fun logs(base: String, key: String, name: String, lines: Int = 300): JSONObject = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/registos?f=$name&n=$lines").header("Authorization", "Bearer $key").get().build()
        http.newCall(req).execute().use { r ->
            if (r.code == 404) throw IOException("O servidor de conectores é antigo: corre «Reparar IA Local» no portátil")
            if (!r.isSuccessful) throw IOException("O portátil respondeu ${r.code}")
            JSONObject(r.body?.string().orEmpty())
        }
    }

    suspend fun action(base: String, key: String, action: String, service: String = ""): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$base/estado/acao?a=$action&s=$service")
            .header("Authorization", "Bearer $key").post(ByteArray(0).toRequestBody()).build()
        http.newCall(req).execute().use { r ->
            val o = runCatching { JSONObject(r.body?.string().orEmpty()) }.getOrElse { JSONObject() }
            if (!r.isSuccessful) throw IOException(o.optString("error").ifBlank { "O portátil respondeu ${r.code}" })
            o.optString("resultado", "Feito.")
        }
    }
}
