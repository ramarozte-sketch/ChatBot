package pt.rui.chatlocal

import android.Manifest
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import pt.rui.chatlocal.ui.ChatViewModel

/** Aplicacao: guarda o "cerebro" da app, que continua a trabalhar com a app em segundo plano. */
class ChatLocalApp : Application() {

    val controller: ChatViewModel by lazy { ChatViewModel(this) }

    override fun onCreate() {
        super.onCreate()
        AppLog.start(this)
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CH_WORK, "A gerar resposta", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Mostrada enquanto o modelo está a responder"
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CH_DONE, "Respostas prontas", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Avisa quando uma resposta termina com a app em segundo plano"
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CH_ROUTINE, "Rotinas", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Resultados das rotinas automáticas (resumo da manhã, alertas do carro…)"
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(Reminders.CHANNEL, "Lembretes", NotificationManager.IMPORTANCE_HIGH).apply { description = "Lembretes que pediste à IA" }
        )
        runCatching { Routines.scheduleAll(this) }
        runCatching { Reminders.scheduleAll(this) }
        runCatching { ServiceAlertWorker.schedule(this, pt.rui.chatlocal.data.Store(this).loadSettings().serviceAlerts) }
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        // Pouca memoria: larga o que se pode voltar a calcular, antes que o Android feche a app
        AppLog.i("o Android pediu memória (nível $level)")
        if (level >= TRIM_MEMORY_RUNNING_LOW) pt.rui.chatlocal.ui.clearTextCache()
    }

    companion object {
        const val CH_WORK = "a_gerar"
        const val CH_DONE = "prontas"
        const val CH_ROUTINE = "rotinas"
        private const val DONE_ID = 2

        /** Verdadeiro quando a app esta visivel no ecra. */
        @Volatile
        var inForeground: Boolean = false
        /** Ja se decidiu bloquear neste processo? Rodar o ecra recria a Activity e nao deve voltar a pedir a impressao digital. */
        @Volatile var lockDecided = false

        const val EXTRA_CONV = "conversa"

        /** Abre a app; com [convId], logo na conversa de que o aviso fala. */
        fun openAppIntent(ctx: Context, convId: String? = null): PendingIntent {
            val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            if (convId != null) i.putExtra(EXTRA_CONV, convId)
            return PendingIntent.getActivity(ctx, if (convId == null) 0 else 1, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }

        /** Notificacao "resposta pronta" (so quando a app nao esta visivel). */
        fun notifyDone(ctx: Context, title: String, text: String, convId: String? = null, apk: java.io.File? = null) {
            if (inForeground) return
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) return
            val n = NotificationCompat.Builder(ctx, CH_DONE)
                .setSmallIcon(R.drawable.ic_stat_chat)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(openAppIntent(ctx, convId))
                .setAutoCancel(true)
                .apply {
                    if (apk != null) runCatching {
                        val u = androidx.core.content.FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", apk)
                        val i = Intent(Intent.ACTION_VIEW).setDataAndType(u, "application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                        addAction(0, "Instalar", PendingIntent.getActivity(ctx, 2, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
                    }
                }
                .build()
            runCatching { NotificationManagerCompat.from(ctx).notify(DONE_ID, n) }
        }

        /** Notificacao de uma rotina (aparece sempre). */
        fun notifyRoutine(ctx: Context, id: Int, title: String, text: String) {
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) return
            val n = NotificationCompat.Builder(ctx, CH_ROUTINE)
                .setSmallIcon(R.drawable.ic_stat_chat)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(openAppIntent(ctx))
                .setAutoCancel(true)
                .build()
            runCatching { NotificationManagerCompat.from(ctx).notify(1000 + (id and 0xFFFF), n) }
        }
    }
}
