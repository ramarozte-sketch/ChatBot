package pt.rui.chatlocal.net

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

/** Leitura em voz alta (TextToSpeech do Android). */
class Speaker(context: Context) {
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

    fun stop() {
        pending = null
        callbacks.clear()
        if (ready) tts.stop()
    }

    fun shutdown() {
        stop()
        tts.shutdown()
    }
}
