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
    private var wifi: android.net.wifi.WifiManager.WifiLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val text = intent?.getStringExtra(EXTRA_TEXT) ?: "A gerar resposta…"
        val n = build(this, text)
        if (pending > 0) pending--
        val type = if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0
        try {
            ServiceCompat.startForeground(this, NOTIF_ID, n, type)
        } catch (e: Exception) {
            AppLog.e("serviço em segundo plano", e)
            stopSelf()
            return START_NOT_STICKY
        }
        if (stopWanted && pending == 0) {   // a resposta acabou antes de o servico arrancar
            stopWanted = false
            stopSelf()
            return START_NOT_STICKY
        }
        if (wake == null) {
            val pm = getSystemService(PowerManager::class.java)
            wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ChatLocal:resposta").apply {
                setReferenceCounted(false)
                acquire(3 * 60 * 60 * 1000L)   // um projeto grande passa facilmente de meia hora
            }
            // Com o ecra apagado o Android poe o Wi-Fi a dormir, e a ligacao ao portatil caia a meio
            runCatching {
                @Suppress("DEPRECATION")
                wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as android.net.wifi.WifiManager)
                    .createWifiLock(android.net.wifi.WifiManager.WIFI_MODE_FULL_HIGH_PERF, "ChatLocal:resposta").apply {
                        setReferenceCounted(false)
                        acquire()
                    }
            }
        }
        return START_NOT_STICKY
    }

    /** O Android 15 so deixa estes servicos correr 6 horas por dia; quem nao para quando ele avisa e fechado a forca. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        AppLog.i("serviço em segundo plano: tempo esgotado")
        stopSelf()
    }

    override fun onDestroy() {
        runCatching { wake?.release() }
        wake = null
        runCatching { wifi?.release() }
        wifi = null
        super.onDestroy()
    }

    companion object {
        /** Muda o texto da notificacao em curso (em que passo vai o trabalho), sem som nem vibracao. */
        fun update(ctx: Context, text: String) {
            val nm = ctx.getSystemService(android.app.NotificationManager::class.java)
            if (nm.activeNotifications.none { it.id == NOTIF_ID }) return
            runCatching { nm.notify(NOTIF_ID, build(ctx, text)) }
        }

        private fun build(ctx: Context, text: String) = NotificationCompat.Builder(ctx, ChatLocalApp.CH_WORK)
            .setSmallIcon(R.drawable.ic_stat_chat)
            .setContentTitle("Chat Local")
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setProgress(0, 0, true)
            .setContentIntent(ChatLocalApp.openAppIntent(ctx))
            .build()

        private const val NOTIF_ID = 1
        private const val EXTRA_TEXT = "texto"

        /** Pedido o arranque, o servico tem mesmo de aparecer: para-lo antes disso faz o Android fechar a app. */
        private var pending = 0
        private var stopWanted = false

        fun start(ctx: Context, text: String) {
            stopWanted = false
            pending++
            runCatching {
                ContextCompat.startForegroundService(
                    ctx,
                    Intent(ctx, GenerationService::class.java).putExtra(EXTRA_TEXT, text),
                )
            }.onFailure { pending--; AppLog.e("arrancar o serviço em segundo plano", it) }
        }

        fun stop(ctx: Context) {
            if (pending > 0) { stopWanted = true; return }
            runCatching { ctx.stopService(Intent(ctx, GenerationService::class.java)) }
        }
    }
}
