package pt.rui.chatlocal.ui

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import java.io.File

/** Grava o ditado em AAC (m4a) para ser transcrito pelo Whisper no portatil. */
class DictationRecorder(private val ctx: Context) {
    private var rec: MediaRecorder? = null
    private var file: File? = null
    val recording: Boolean get() = rec != null

    fun start() {
        val f = File(ctx.cacheDir, "ditado.m4a").also { it.delete() }
        val r = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(ctx) else @Suppress("DEPRECATION") MediaRecorder()
        r.setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
        r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
        r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
        r.setAudioSamplingRate(16_000)
        r.setAudioEncodingBitRate(48_000)
        r.setAudioChannels(1)
        r.setOutputFile(f.absolutePath)
        r.prepare()
        r.start()
        rec = r
        file = f
    }

    /** Para e devolve o audio (ou null se a gravacao for curta demais). */
    fun stop(): ByteArray? {
        val r = rec ?: return null
        rec = null
        return try {
            r.stop()
            file?.readBytes()?.takeIf { it.size > 2_000 }
        } catch (e: RuntimeException) {
            null
        } finally {
            r.release()
        }
    }
}
