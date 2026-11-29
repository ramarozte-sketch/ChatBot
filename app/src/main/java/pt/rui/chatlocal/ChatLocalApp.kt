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
    }

    companion object {
        const val CH_WORK = "a_gerar"
        const val CH_DONE = "prontas"
        private const val DONE_ID = 2

        /** Verdadeiro quando a app esta visivel no ecra. */
        @Volatile
        var inForeground: Boolean = false

        fun openAppIntent(ctx: Context): PendingIntent {
            val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            return PendingIntent.getActivity(ctx, 0, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }

        /** Notificacao "resposta pronta" (so quando a app nao esta visivel). */
        fun notifyDone(ctx: Context, title: String, text: String) {
            if (inForeground) return
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) return
            val n = NotificationCompat.Builder(ctx, CH_DONE)
                .setSmallIcon(R.drawable.ic_stat_chat)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(openAppIntent(ctx))
                .setAutoCancel(true)
                .build()
            runCatching { NotificationManagerCompat.from(ctx).notify(DONE_ID, n) }
        }
    }
}
