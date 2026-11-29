package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URLEncoder
import java.util.UUID
import java.util.concurrent.TimeUnit
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Geracao de imagens: ComfyUI no portatil ou Pollinations na nuvem. */
class ImageClient {
    private val http = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(5, TimeUnit.MINUTES)
        .build()
    private val json = "application/json".toMediaType()

    // ---------------- ComfyUI (local) ----------------
    suspend fun checkpoints(comfy: String): List<String> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$comfy/object_info/CheckpointLoaderSimple").get().build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("O ComfyUI respondeu ${r.code}")
            val o = JSONObject(r.body?.string().orEmpty())
            val names = o.optJSONObject("CheckpointLoaderSimple")
                ?.optJSONObject("input")?.optJSONObject("required")
                ?.optJSONArray("ckpt_name")?.optJSONArray(0) ?: JSONArray()
            (0 until names.length()).map { names.getString(it) }
        }
    }

    suspend fun comfy(
        comfy: String,
        checkpoint: String,
        prompt: String,
        negative: String,
        width: Int,
        height: Int,
        seed: Long,
        onProgress: (String) -> Unit,
    ): ByteArray = withContext(Dispatchers.IO) {
        val fast = Regex("(?i)lightning|turbo|lcm|hyper").containsMatchIn(checkpoint)
        val steps = if (fast) 6 else 28
        val cfg = if (fast) 2.0 else 6.5
        val sampler = if (fast) "dpmpp_sde" else "dpmpp_2m"
        val wf = JSONObject()
            .put("3", node("KSampler", JSONObject()
                .put("seed", seed).put("steps", steps).put("cfg", cfg)
                .put("sampler_name", sampler).put("scheduler", "karras").put("denoise", 1.0)
                .put("model", link("4", 0)).put("positive", link("6", 0))
                .put("negative", link("7", 0)).put("latent_image", link("5", 0))))
            .put("4", node("CheckpointLoaderSimple", JSONObject().put("ckpt_name", checkpoint)))
            .put("5", node("EmptyLatentImage", JSONObject().put("width", width).put("height", height).put("batch_size", 1)))
            .put("6", node("CLIPTextEncode", JSONObject().put("text", prompt).put("clip", link("4", 1))))
            .put("7", node("CLIPTextEncode", JSONObject().put("text", negative).put("clip", link("4", 1))))
            .put("8", node("VAEDecode", JSONObject().put("samples", link("3", 0)).put("vae", link("4", 2))))
            .put("9", node("SaveImage", JSONObject().put("filename_prefix", "ChatLocal").put("images", link("8", 0))))

        val body = JSONObject().put("prompt", wf).put("client_id", UUID.randomUUID().toString())
        val promptId = http.newCall(
            Request.Builder().url("$comfy/prompt").post(body.toString().toRequestBody(json)).build()
        ).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val err = runCatching { JSONObject(txt).optJSONObject("error")?.optString("message") }.getOrNull()
                throw IOException("O ComfyUI recusou o pedido (${r.code}). ${err.orEmpty()}")
            }
            JSONObject(txt).optString("prompt_id")
        }
        if (promptId.isBlank()) throw IOException("O ComfyUI não devolveu um pedido válido")

        onProgress("A gerar no portátil…")
        val started = System.currentTimeMillis()
        while (true) {
            delay(1500)
            val secs = (System.currentTimeMillis() - started) / 1000
            onProgress("A gerar no portátil… ${secs}s")
            if (secs > 300) throw IOException("O ComfyUI demorou demasiado (mais de 5 minutos)")
            val hist = http.newCall(Request.Builder().url("$comfy/history/$promptId").get().build())
                .execute().use { r -> JSONObject(r.body?.string().orEmpty().ifBlank { "{}" }) }
            val entry = hist.optJSONObject(promptId) ?: continue
            val status = entry.optJSONObject("status")
            if (status?.optString("status_str") == "error") {
                val msgs = status.optJSONArray("messages")?.toString()?.take(400).orEmpty()
                throw IOException("O ComfyUI deu erro: $msgs")
            }
            val outputs = entry.optJSONObject("outputs") ?: continue
            val images = outputs.optJSONObject("9")?.optJSONArray("images") ?: continue
            if (images.length() == 0) continue
            val img = images.getJSONObject(0)
            val url = "$comfy/view?filename=" + enc(img.optString("filename")) +
                "&subfolder=" + enc(img.optString("subfolder")) + "&type=" + enc(img.optString("type", "output"))
            return@withContext http.newCall(Request.Builder().url(url).get().build()).execute().use { r ->
                if (!r.isSuccessful) throw IOException("Não foi possível descarregar a imagem (${r.code})")
                r.body?.bytes() ?: throw IOException("Imagem vazia")
            }
        }
        @Suppress("UNREACHABLE_CODE")
        ByteArray(0)
    }

    /** Liberta a placa grafica no ComfyUI (para o modelo de texto voltar a caber). */
    suspend fun free(comfy: String) = withContext(Dispatchers.IO) {
        runCatching {
            val body = JSONObject().put("unload_models", true).put("free_memory", true).toString().toRequestBody(json)
            http.newCall(Request.Builder().url("$comfy/free").post(body).build()).execute().close()
        }
    }

    private fun node(type: String, inputs: JSONObject) = JSONObject().put("class_type", type).put("inputs", inputs)
    private fun link(id: String, index: Int) = JSONArray().put(id).put(index)

    // ---------------- Pollinations (nuvem) ----------------
    suspend fun pollinations(prompt: String, width: Int, height: Int, seed: Long, key: String): Triple<ByteArray, Int, Int> =
        withContext(Dispatchers.IO) {
            var w = width
            var h = height
            if (key.isBlank()) {
                // Sem chave: no maximo 768x768 de area, mantendo a proporcao
                val max = 768.0 * 768.0
                val area = w.toDouble() * h
                if (area > max) {
                    val k = sqrt(max / area)
                    w = ((w * k) / 8).roundToInt() * 8
                    h = ((h * k) / 8).roundToInt() * 8
                }
            }
            val url = "https://image.pollinations.ai/prompt/" + enc(prompt) +
                "?width=$w&height=$h&seed=${seed % 1_000_000_000}" + (if (key.isNotBlank()) "&nologo=true" else "")
            val req = Request.Builder().url(url).get()
                .apply { if (key.isNotBlank()) header("Authorization", "Bearer ${key.trim()}") }
                .build()
            http.newCall(req).execute().use { r ->
                if (r.code == 402 || r.code == 429) {
                    val wait = r.header("Retry-After") ?: "45"
                    throw IOException("Limite gratuito atingido: espera cerca de $wait segundos e tenta de novo.")
                }
                if (!r.isSuccessful) throw IOException("O Pollinations respondeu ${r.code}")
                val type = r.header("Content-Type").orEmpty()
                if (!type.startsWith("image/")) throw IOException("O Pollinations não devolveu uma imagem")
                Triple(r.body?.bytes() ?: throw IOException("Imagem vazia"), w, h)
            }
        }

    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}
