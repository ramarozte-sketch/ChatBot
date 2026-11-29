package pt.rui.chatlocal

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat

/**
 * Servico em primeiro plano enquanto o modelo responde (ou gera uma imagem):
 * a resposta continua mesmo que saias da app ou o ecra se apague.
 */
class GenerationService : Service() {
    private var wake: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val text = intent?.getStringExtra(EXTRA_TEXT) ?: "A gerar resposta…"
        val n = NotificationCompat.Builder(this, ChatLocalApp.CH_WORK)
            .setSmallIcon(R.drawable.ic_stat_chat)
            .setContentTitle("Chat Local")
            .setContentText(text)
            .setOngoing(true)
            .setProgress(0, 0, true)
            .setContentIntent(ChatLocalApp.openAppIntent(this))
            .build()
        val type = if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0
        try {
            ServiceCompat.startForeground(this, NOTIF_ID, n, type)
        } catch (e: Exception) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (wake == null) {
            val pm = getSystemService(PowerManager::class.java)
            wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ChatLocal:resposta").apply {
                setReferenceCounted(false)
                acquire(30 * 60 * 1000L)
            }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        runCatching { wake?.release() }
        wake = null
        super.onDestroy()
    }

    companion object {
        private const val NOTIF_ID = 1
        private const val EXTRA_TEXT = "texto"

        fun start(ctx: Context, text: String) {
            runCatching {
                ContextCompat.startForegroundService(
                    ctx,
                    Intent(ctx, GenerationService::class.java).putExtra(EXTRA_TEXT, text),
                )
            }
        }

        fun stop(ctx: Context) {
            runCatching { ctx.stopService(Intent(ctx, GenerationService::class.java)) }
        }
    }
}
