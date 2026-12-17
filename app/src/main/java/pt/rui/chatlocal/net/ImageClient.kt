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

        runWorkflow(comfy, wf, onProgress)
    }

    /** Envia um fluxo ao ComfyUI e espera pela imagem do no "9" (SaveImage). */
    private suspend fun runWorkflow(
        comfy: String, wf: JSONObject, onProgress: (String) -> Unit,
        outNode: String = "9", maxSegundos: Long = 600,
    ): ByteArray {
        val body = JSONObject().put("prompt", wf).put("client_id", UUID.randomUUID().toString())
        val promptId = http.newCall(
            Request.Builder().url("$comfy/prompt").post(body.toString().toRequestBody(json)).build()
        ).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val err = runCatching { JSONObject(txt).optJSONObject("error")?.optString("message") }.getOrNull()
                throw IOException("O ComfyUI recusou o pedido (${r.code}). ${err.orEmpty()} ${txt.take(300)}")
            }
            JSONObject(txt).optString("prompt_id")
        }
        if (promptId.isBlank()) throw IOException("O ComfyUI não devolveu um pedido válido")

        onProgress("A gerar no portátil…")
        val started = System.currentTimeMillis()
        var voltas = 0
        var perdido = 0
        var terminou = false
        try {
        while (true) {
            delay(1500)
            voltas++
            val secs = (System.currentTimeMillis() - started) / 1000
            if (secs > maxSegundos) throw IOException("O ComfyUI demorou demasiado (mais de ${maxSegundos / 60} minutos). A placa gráfica pode estar ocupada por outro modelo: usa \"Libertar a placa\" e tenta de novo.")
            val hist = http.newCall(Request.Builder().url("$comfy/history/$promptId").get().build())
                .execute().use { r -> JSONObject(r.body?.string().orEmpty().ifBlank { "{}" }) }
            val entry = hist.optJSONObject(promptId)
            if (entry == null) {
                // Ainda na fila ou a correr? Se o ComfyUI ja nao o conhece (reiniciou, ficou sem memoria), para de esperar.
                if (voltas % 4 == 0) {
                    val fila = estadoFila(comfy, promptId)
                    when {
                        fila == null -> {}
                        fila < 0 -> { perdido++; if (perdido >= 2) throw IOException("O ComfyUI deixou de ter o pedido (reiniciou ou ficou sem memória). Tenta de novo.") }
                        fila > 0 -> { perdido = 0; onProgress("Na fila do ComfyUI ($fila à frente)… ${secs}s"); continue }
                        else -> perdido = 0
                    }
                }
                onProgress("A gerar no portátil… ${secs}s")
                continue
            }
            onProgress("A gerar no portátil… ${secs}s")
            val status = entry.optJSONObject("status")
            if (status?.optString("status_str") == "error") {
                val msgs = status.optJSONArray("messages")?.toString()?.take(400).orEmpty()
                throw IOException("O ComfyUI deu erro: $msgs")
            }
            val outputs = entry.optJSONObject("outputs") ?: continue
            val images = outputs.optJSONObject(outNode)?.optJSONArray("images") ?: continue
            if (images.length() == 0) continue
            val img = images.getJSONObject(0)
            val url = "$comfy/view?filename=" + enc(img.optString("filename")) +
                "&subfolder=" + enc(img.optString("subfolder")) + "&type=" + enc(img.optString("type", "output"))
            terminou = true
            return withContext(Dispatchers.IO) {
                http.newCall(Request.Builder().url(url).get().build()).execute().use { r ->
                    if (!r.isSuccessful) throw IOException("Não foi possível descarregar a imagem (${r.code})")
                    r.body?.bytes() ?: throw IOException("Imagem vazia")
                }
            }
        }
        } finally {
            // Cancelado, erro ou tempo esgotado: tira o pedido da fila e interrompe-o, para nao ficar a ocupar a placa
            if (!terminou) withContext(kotlinx.coroutines.NonCancellable + Dispatchers.IO) { cancelarNoComfy(comfy, promptId) }
        }
    }

    /** Posicao na fila: 0 = a correr, n = n pedidos a frente, -1 = o ComfyUI nao o conhece, null = nao foi possivel ver. */
    private fun estadoFila(comfy: String, promptId: String): Int? = runCatching {
        http.newCall(Request.Builder().url("$comfy/queue").get().build()).execute().use { r ->
            if (!r.isSuccessful) return@use null
            val q = JSONObject(r.body?.string().orEmpty())
            fun ids(a: org.json.JSONArray?) = (0 until (a?.length() ?: 0)).map { a!!.optJSONArray(it)?.optString(1).orEmpty() }
            val running = ids(q.optJSONArray("queue_running"))
            val pending = q.optJSONArray("queue_pending")
            if (promptId in running) return@use 0
            // queue_pending: [numero, id, ...]; os de numero menor correm primeiro
            val lista = (0 until (pending?.length() ?: 0)).mapNotNull { pending!!.optJSONArray(it) }
            val meu = lista.firstOrNull { it.optString(1) == promptId } ?: return@use -1
            running.size + lista.count { it.optDouble(0) < meu.optDouble(0) }
        }
    }.getOrNull()

    private fun cancelarNoComfy(comfy: String, promptId: String) {
        runCatching {
            val del = JSONObject().put("delete", org.json.JSONArray().put(promptId))
            http.newCall(Request.Builder().url("$comfy/queue").post(del.toString().toRequestBody(json)).build()).execute().close()
        }
        runCatching {
            if (estadoFila(comfy, promptId) == 0) {
                val body = JSONObject().put("prompt_id", promptId)
                http.newCall(Request.Builder().url("$comfy/interrupt").post(body.toString().toRequestBody(json)).build()).execute().close()
            }
        }
    }

    /** Envia uma imagem para o ComfyUI e devolve o nome com que ficou guardada. */
    private suspend fun upload(comfy: String, bytes: ByteArray, name: String): String = withContext(Dispatchers.IO) {
        val type = if (name.endsWith(".png")) "image/png" else "image/jpeg"
        val body = okhttp3.MultipartBody.Builder().setType(okhttp3.MultipartBody.FORM)
            .addFormDataPart("image", name, bytes.toRequestBody(type.toMediaType()))
            .addFormDataPart("overwrite", "true")
            .build()
        http.newCall(Request.Builder().url("$comfy/upload/image").post(body).build()).execute().use { r ->
            val txt = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw IOException("Não foi possível enviar a imagem ao ComfyUI (${r.code})")
            val o = JSONObject(txt)
            val sub = o.optString("subfolder")
            if (sub.isNotBlank()) "$sub/${o.optString("name")}" else o.optString("name", name)
        }
    }

    /** Opcoes de um campo de um no do ComfyUI (ex.: UnetLoaderGGUF/unet_name). Vazio se o no nao existe. */
    private fun opcoes(comfy: String, no: String, campo: String): List<String> = runCatching {
        http.newCall(Request.Builder().url("$comfy/object_info/$no").get().build()).execute().use { r ->
            if (!r.isSuccessful) return@use emptyList<String>()
            val a = JSONObject(r.body?.string().orEmpty()).optJSONObject(no)
                ?.optJSONObject("input")?.optJSONObject("required")?.optJSONArray(campo)?.optJSONArray(0)
                ?: return@use emptyList<String>()
            (0 until a.length()).map { a.getString(it) }
        }
    }.getOrDefault(emptyList())

    /** Procura no ComfyUI os ficheiros do Qwen-Image-Edit (editor por instrucoes). null se nao estiver instalado. */
    suspend fun qwenEditConfig(comfy: String): Map<String, String>? = withContext(Dispatchers.IO) {
        val unet = opcoes(comfy, "UnetLoaderGGUF", "unet_name").firstOrNull { it.contains("Qwen-Image-Edit", true) }
        val lora = opcoes(comfy, "LoraLoaderModelOnly", "lora_name").firstOrNull { it.contains("Qwen-Image-Edit", true) }
        val clip = opcoes(comfy, "CLIPLoader", "clip_name").firstOrNull { it.contains("qwen_2.5_vl", true) }
        val vae = opcoes(comfy, "VAELoader", "vae_name").firstOrNull { it.contains("qwen_image_vae", true) }
        if (unet == null || lora == null || clip == null || vae == null) null
        else mapOf("unet" to unet, "lora" to lora, "clip" to clip, "vae" to vae)
    }

    /** Edita por instrucao com o Qwen-Image-Edit 2511 (segue o que se pede: "muda o fundo para...", "poe um chapeu"). */
    suspend fun editQwen(
        comfy: String, cfg: Map<String, String>, source: ByteArray, sourceName: String,
        instruction: String, strength: Double, seed: Long, onProgress: (String) -> Unit,
    ): ByteArray = withContext(Dispatchers.IO) {
        val name = upload(comfy, source, sourceName)
        // Intensidade: 100% = edicao completa; valores baixos mantem mais da imagem original
        val denoise = (0.5 + 0.5 * strength).coerceIn(0.55, 1.0)
        val wf = JSONObject()
            .put("1", node("UnetLoaderGGUF", JSONObject().put("unet_name", cfg.getValue("unet"))))
            .put("2", node("LoraLoaderModelOnly", JSONObject().put("model", link("1", 0)).put("lora_name", cfg.getValue("lora")).put("strength_model", 1.0)))
            .put("3", node("ModelSamplingAuraFlow", JSONObject().put("model", link("2", 0)).put("shift", 3.0)))
            .put("4", node("CFGNorm", JSONObject().put("model", link("3", 0)).put("strength", 1.0)))
            .put("5", node("CLIPLoader", JSONObject().put("clip_name", cfg.getValue("clip")).put("type", "qwen_image").put("device", "default")))
            .put("6", node("VAELoader", JSONObject().put("vae_name", cfg.getValue("vae"))))
            .put("11", node("LoadImage", JSONObject().put("image", name)))
            .put("21", node("ImageScaleToTotalPixels", JSONObject()
                .put("image", link("11", 0)).put("upscale_method", "lanczos").put("megapixels", 1.0).put("resolution_steps", 1)))
            .put("7", node("TextEncodeQwenImageEditPlus", JSONObject()
                .put("clip", link("5", 0)).put("prompt", instruction).put("vae", link("6", 0)).put("image1", link("21", 0))))
            .put("8", node("TextEncodeQwenImageEditPlus", JSONObject()
                .put("clip", link("5", 0)).put("prompt", "").put("vae", link("6", 0)).put("image1", link("21", 0))))
            .put("9", node("VAEEncode", JSONObject().put("pixels", link("21", 0)).put("vae", link("6", 0))))
            .put("10", node("KSampler", JSONObject()
                .put("model", link("4", 0)).put("positive", link("7", 0)).put("negative", link("8", 0)).put("latent_image", link("9", 0))
                .put("seed", seed).put("steps", 4).put("cfg", 1.0).put("sampler_name", "euler").put("scheduler", "simple").put("denoise", denoise)))
            .put("30", node("VAEDecode", JSONObject().put("samples", link("10", 0)).put("vae", link("6", 0))))
            .put("31", node("SaveImage", JSONObject().put("filename_prefix", "ChatLocal_edit").put("images", link("30", 0))))
        runWorkflow(comfy, wf, onProgress, outNode = "31", maxSegundos = 900)
    }

    /** Edita uma imagem a partir de uma descricao (img2img). strength 0.2 = pouco, 0.8 = muito. */
    suspend fun edit(
        comfy: String, checkpoint: String, source: ByteArray, sourceName: String,
        prompt: String, negative: String, strength: Double, seed: Long, onProgress: (String) -> Unit,
    ): ByteArray = withContext(Dispatchers.IO) {
        val name = upload(comfy, source, sourceName)
        val fast = Regex("(?i)lightning|turbo|lcm|hyper").containsMatchIn(checkpoint)
        val wf = JSONObject()
            .put("1", node("LoadImage", JSONObject().put("image", name)))
            .put("2", node("VAEEncode", JSONObject().put("pixels", link("1", 0)).put("vae", link("4", 2))))
            .put("3", node("KSampler", JSONObject()
                .put("seed", seed).put("steps", if (fast) 8 else 30).put("cfg", if (fast) 2.0 else 6.5)
                .put("sampler_name", if (fast) "dpmpp_sde" else "dpmpp_2m").put("scheduler", "karras")
                .put("denoise", strength.coerceIn(0.35, 0.95))
                .put("model", link("4", 0)).put("positive", link("6", 0))
                .put("negative", link("7", 0)).put("latent_image", link("2", 0))))
            .put("4", node("CheckpointLoaderSimple", JSONObject().put("ckpt_name", checkpoint)))
            .put("6", node("CLIPTextEncode", JSONObject().put("text", prompt).put("clip", link("4", 1))))
            .put("7", node("CLIPTextEncode", JSONObject().put("text", negative).put("clip", link("4", 1))))
            .put("8", node("VAEDecode", JSONObject().put("samples", link("3", 0)).put("vae", link("4", 2))))
            .put("9", node("SaveImage", JSONObject().put("filename_prefix", "ChatLocal_edit").put("images", link("8", 0))))
        runWorkflow(comfy, wf, onProgress)
    }

    /** Gera um video curto com o Wan 2.2 TI2V-5B (instalado pelo instalador). Devolve um WebP animado. */
    suspend fun video(comfy: String, prompt: String, onProgress: (String) -> Unit): ByteArray {
        val wf = JSONObject()
            .put("1", node("UNETLoader", JSONObject().put("unet_name", "wan2.2_ti2v_5B_fp16.safetensors").put("weight_dtype", "default")))
            .put("2", node("CLIPLoader", JSONObject().put("clip_name", "umt5_xxl_fp8_e4m3fn_scaled.safetensors").put("type", "wan").put("device", "default")))
            .put("3", node("VAELoader", JSONObject().put("vae_name", "wan2.2_vae.safetensors")))
            .put("4", node("CLIPTextEncode", JSONObject().put("text", prompt).put("clip", link("2", 0))))
            .put("5", node("CLIPTextEncode", JSONObject().put("text", "blurry, low quality, distorted, watermark, text").put("clip", link("2", 0))))
            .put("6", node("ModelSamplingSD3", JSONObject().put("model", link("1", 0)).put("shift", 8)))
            .put("7", node("Wan22ImageToVideoLatent", JSONObject().put("vae", link("3", 0)).put("width", 640).put("height", 352).put("length", 81).put("batch_size", 1)))
            .put("8", node("KSampler", JSONObject()
                .put("model", link("6", 0)).put("positive", link("4", 0)).put("negative", link("5", 0))
                .put("latent_image", link("7", 0)).put("seed", (1..Int.MAX_VALUE).random())
                .put("steps", 20).put("cfg", 5.0).put("sampler_name", "uni_pc").put("scheduler", "simple").put("denoise", 1.0)))
            .put("9", node("VAEDecode", JSONObject().put("samples", link("8", 0)).put("vae", link("3", 0))))
            .put("10", node("SaveAnimatedWEBP", JSONObject()
                .put("images", link("9", 0)).put("filename_prefix", "Wan22").put("fps", 24)
                .put("lossless", false).put("quality", 85).put("method", "default")))
        return runWorkflow(comfy, wf, onProgress, outNode = "10", maxSegundos = 2400)
    }

    /** Duplica a resolucao com o modelo RealESRGAN (x4 e depois reduz para x2). */
    suspend fun upscale(comfy: String, source: ByteArray, sourceName: String, onProgress: (String) -> Unit): ByteArray =
        withContext(Dispatchers.IO) {
            val name = upload(comfy, source, sourceName)
            val wf = JSONObject()
                .put("1", node("LoadImage", JSONObject().put("image", name)))
                .put("2", node("UpscaleModelLoader", JSONObject().put("model_name", "RealESRGAN_x4plus.pth")))
                .put("3", node("ImageUpscaleWithModel", JSONObject().put("upscale_model", link("2", 0)).put("image", link("1", 0))))
                .put("4", node("ImageScaleBy", JSONObject().put("image", link("3", 0)).put("upscale_method", "lanczos").put("scale_by", 0.5)))
                .put("9", node("SaveImage", JSONObject().put("filename_prefix", "ChatLocal_2x").put("images", link("4", 0))))
            runWorkflow(comfy, wf, onProgress)
        }

    /** Responde depressa se o ComfyUI estiver acessivel neste endereco. */
    suspend fun ping(comfy: String): Boolean = withContext(Dispatchers.IO) {
        runCatching {
            http.newBuilder().callTimeout(4, TimeUnit.SECONDS).build()
                .newCall(Request.Builder().url("$comfy/system_stats").get().build()).execute().use { it.isSuccessful }
        }.getOrDefault(false)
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
    suspend fun pollinations(prompt: String, width: Int, height: Int, seed: Long, key: String, onStatus: (String) -> Unit = {}): Triple<ByteArray, Int, Int> =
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
            // O servico gratuito fica muitas vezes sobrecarregado (502/503/504): tenta ate 4 vezes, com pausas crescentes
            val waits = longArrayOf(0, 6, 15, 30)
            var last: IOException? = null
            for ((i, wait) in waits.withIndex()) {
                if (wait > 0) {
                    onStatus("O Pollinations está ocupado, a tentar de novo (${i + 1}/${waits.size})…")
                    delay(wait * 1000)
                }
                try {
                    http.newCall(req).execute().use { r ->
                        if (r.code == 402 || r.code == 429) {
                            val after = r.header("Retry-After") ?: "45"
                            throw IOException("Limite gratuito atingido: espera cerca de $after segundos e tenta de novo.")
                        }
                        if (r.code in 500..599) throw BusyException("O Pollinations está sobrecarregado (erro ${r.code}).")
                        if (!r.isSuccessful) throw IOException("O Pollinations respondeu ${r.code}")
                        val type = r.header("Content-Type").orEmpty()
                        if (!type.startsWith("image/")) throw BusyException("O Pollinations não devolveu uma imagem")
                        return@withContext Triple(r.body?.bytes() ?: throw IOException("Imagem vazia"), w, h)
                    }
                } catch (e: BusyException) {
                    last = e
                } catch (e: java.net.SocketTimeoutException) {
                    last = BusyException("O Pollinations demorou demasiado a responder.")
                }
            }
            throw last ?: BusyException("O Pollinations não respondeu.")
        }

    /** Erro temporario do servico na nuvem (vale a pena tentar de novo ou usar o portatil). */
    class BusyException(msg: String) : IOException(msg)

    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}
