package pt.rui.chatlocal

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import pt.rui.chatlocal.ui.ACTION_IMAGE
import pt.rui.chatlocal.ui.ACTION_NEW
import pt.rui.chatlocal.ui.ACTION_VOICE

/** Widget do ecra inicial: nova conversa, modo de voz e gerar imagem. */
class ChatWidget : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, mgr: AppWidgetManager, ids: IntArray) {
        val views = RemoteViews(ctx.packageName, R.layout.widget_chat).apply {
            setOnClickPendingIntent(R.id.widget_root, open(ctx, Intent.ACTION_MAIN, 0))
            setOnClickPendingIntent(R.id.w_new, open(ctx, ACTION_NEW, 1))
            setOnClickPendingIntent(R.id.w_voice, open(ctx, ACTION_VOICE, 2))
            setOnClickPendingIntent(R.id.w_image, open(ctx, ACTION_IMAGE, 3))
        }
        ids.forEach { mgr.updateAppWidget(it, views) }
    }

    companion object {
        fun open(ctx: Context, action: String, code: Int): PendingIntent {
            val i = Intent(ctx, MainActivity::class.java).setAction(action)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            return PendingIntent.getActivity(ctx, code, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }
    }
}
