package pt.rui.chatlocal.net

import android.content.Context
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.TimeUnit
import java.util.concurrent.ConcurrentHashMap

/** Leitura em voz alta (TextToSpeech do Android). */
class Speaker(context: Context) {
    private val cacheDir = context.applicationContext.cacheDir
    private val http = OkHttpClient.Builder().connectTimeout(5, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS).build()
    private var player: MediaPlayer? = null
    @Volatile private var remoteGen = 0
    private val main = Handler(Looper.getMainLooper())
    private val callbacks = ConcurrentHashMap<String, () -> Unit>()
    private lateinit var tts: TextToSpeech
    private var ready = false
    private var pending: Pair<String, () -> Unit>? = null
    private var counter = 0

    var rate: Float = 1.0f

    init {
        tts = TextToSpeech(context.applicationContext) { status -> onInit(status) }
    }

    private fun onInit(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        val pt = Locale.forLanguageTag("pt-PT")
        if (tts.isLanguageAvailable(pt) >= TextToSpeech.LANG_AVAILABLE) tts.language = pt
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {}
            override fun onDone(utteranceId: String?) = finish(utteranceId)
            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) = finish(utteranceId)
            override fun onError(utteranceId: String?, errorCode: Int) = finish(utteranceId)
        })
        ready = true
        pending?.let { (text, done) -> pending = null; speak(text, done) }
    }

    private fun finish(id: String?) {
        if (id == null) return
        callbacks.remove(id)?.let { cb -> main.post { cb() } }
    }

    /** Fala o texto; chama onDone no fim (no fio principal). */
    fun speak(text: String, onDone: () -> Unit) {
        if (text.isBlank()) { main.post { onDone() }; return }
        if (!ready) { pending = text to onDone; return }
        tts.setSpeechRate(rate)
        val chunks = text.chunked(3500)
        chunks.forEachIndexed { i, chunk ->
            val id = "u${counter++}"
            if (i == chunks.lastIndex) callbacks[id] = onDone
            val mode = if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD
            tts.speak(chunk, mode, null, id)
        }
    }

    /** Voz natural gerada no portatil (Piper). Se falhar, usa a voz do Android. */
    fun speakRemote(url: String, key: String, text: String, onDone: () -> Unit) {
        stop()
        if (text.isBlank()) { main.post { onDone() }; return }
        val gen = ++remoteGen
        Thread {
            try {
                val body = JSONObject().put("texto", text.take(4000)).put("velocidade", rate.toDouble()).toString()
                val req = Request.Builder().url(url)
                    .apply { if (key.isNotBlank()) header("Authorization", "Bearer ${key.trim()}") }
                    .post(body.toRequestBody("application/json".toMediaType()))
                    .build()
                val bytes = http.newCall(req).execute().use { r ->
                    if (!r.isSuccessful) throw IllegalStateException("voz ${r.code}")
                    r.body?.bytes() ?: throw IllegalStateException("voz vazia")
                }
                val f = File(cacheDir, "voz.wav")
                f.writeBytes(bytes)
                main.post {
                    if (gen != remoteGen) return@post
                    try {
                        val mp = MediaPlayer()
                        player = mp
                        mp.setDataSource(f.path)
                        mp.setOnCompletionListener {
                            it.release()
                            if (player === it) player = null
                            if (gen == remoteGen) onDone()
                        }
                        mp.setOnErrorListener { p, _, _ ->
                            p.release()
                            if (player === p) player = null
                            if (gen == remoteGen) speak(text, onDone)
                            true
                        }
                        mp.prepare()
                        mp.start()
                    } catch (e: Exception) {
                        if (gen == remoteGen) speak(text, onDone)
                    }
                }
            } catch (e: Exception) {
                main.post { if (gen == remoteGen) speak(text, onDone) }
            }
        }.start()
    }

    fun stop() {
        pending = null
        callbacks.clear()
        remoteGen++
        player?.let { p -> runCatching { p.stop() }; runCatching { p.release() } }
        player = null
        if (ready) tts.stop()
    }

    fun shutdown() {
        stop()
        tts.shutdown()
    }
}
