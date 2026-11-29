package pt.rui.chatlocal

import android.annotation.SuppressLint
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import pt.rui.chatlocal.ui.ACTION_VOICE

/** Botao nas Definicoes rapidas: abre o Chat Local no modo de voz. */
class VoiceTileService : TileService() {
    override fun onStartListening() {
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
            if (Build.VERSION.SDK_INT >= 29) subtitle = "Falar"
            updateTile()
        }
    }

    @SuppressLint("StartActivityAndCollapseDeprecated")
    override fun onClick() {
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(ChatWidget.open(this, ACTION_VOICE, 10))
        } else {
            val i = Intent(this, MainActivity::class.java).setAction(ACTION_VOICE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            @Suppress("DEPRECATION")
            startActivityAndCollapse(i)
        }
    }
}
