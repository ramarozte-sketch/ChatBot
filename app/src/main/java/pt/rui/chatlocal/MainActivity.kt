package pt.rui.chatlocal

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.fragment.app.FragmentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.content.ContextCompat
import androidx.core.content.IntentCompat
import pt.rui.chatlocal.ui.ACTION_IMAGE
import pt.rui.chatlocal.ui.ACTION_NEW
import pt.rui.chatlocal.ui.ACTION_VOICE
import pt.rui.chatlocal.ui.ChatApp
import pt.rui.chatlocal.ui.ChatViewModel
import pt.rui.chatlocal.ui.theme.ChatLocalTheme

class MainActivity : FragmentActivity() {
    /** Momento em que a app foi para segundo plano (0 = acabou de abrir). */
    private var backgroundAt = 0L
    private val vm: ChatViewModel get() = (application as ChatLocalApp).controller

    private val notifPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        // So bloqueia ao abrir a app (arranque novo ou processo novo); rodar o ecra recria a Activity e nao volta a bloquear
        if (vm.ui.value.settings.lockApp && (savedInstanceState == null || !ChatLocalApp.lockDecided)) vm.setLocked(true)
        ChatLocalApp.lockDecided = true
        var shared: String? = null
        if (savedInstanceState == null) shared = handleIntent(intent)

        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            runCatching { notifPermission.launch(Manifest.permission.POST_NOTIFICATIONS) }
        }

        val initialText = shared
        setContent {
            val st by vm.ui.collectAsState()
            ChatLocalTheme(st.settings.theme) {
                ChatApp(vm, initialText)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)?.let { text -> vm.setDraft(text) }
    }

    override fun onStart() {
        super.onStart()
        ChatLocalApp.inForeground = true
        if (backgroundAt > 0 && vm.ui.value.settings.lockApp &&
            System.currentTimeMillis() - backgroundAt > LOCK_AFTER_MS
        ) vm.setLocked(true)
        backgroundAt = 0L
        AppLog.i("app à frente")
        AppLog.watchScreen()
        vm.onForeground()
    }

    override fun onStop() {
        ChatLocalApp.inForeground = false
        AppLog.i("app em segundo plano")
        if (!isChangingConfigurations) backgroundAt = System.currentTimeMillis()
        super.onStop()
    }

    /** Atalhos do ecra inicial e conteudo partilhado de outras apps. Devolve texto partilhado, se houver. */
    private fun handleIntent(i: Intent?): String? {
        i?.getStringExtra(ChatLocalApp.EXTRA_CONV)?.let { id -> i.removeExtra(ChatLocalApp.EXTRA_CONV); vm.openFromNotice(id) }
        when (i?.action) {
            ACTION_NEW, ACTION_VOICE, ACTION_IMAGE -> vm.setPendingAction(i.action)
            // Tecla lateral / gesto de assistente: abre logo o modo de voz
            Intent.ACTION_ASSIST, Intent.ACTION_VOICE_COMMAND, "android.intent.action.SEARCH_LONG_PRESS" ->
                vm.setPendingAction(ACTION_VOICE)
            Intent.ACTION_VIEW -> {
                val u = i.data
                if (u != null && u.scheme == "pt.rui.chatlocal") vm.finishOAuth(u)
            }
            Intent.ACTION_SEND -> {
                val uri = IntentCompat.getParcelableExtra(i, Intent.EXTRA_STREAM, Uri::class.java)
                var pedido: String? = null
                if (uri != null) {
                    val type = i.type ?: contentResolver.getType(uri).orEmpty()
                    if (type.startsWith("image/")) {
                        vm.addImage(uri)
                        pedido = "O que vês nesta imagem?"
                    } else vm.addTextFile(uri)
                }
                return vm.receiveShared(i.getStringExtra(Intent.EXTRA_TEXT)) ?: pedido
            }
            // Varias fotos ou ficheiros de uma vez (ex.: galeria)
            Intent.ACTION_SEND_MULTIPLE -> {
                val uris = IntentCompat.getParcelableArrayListExtra(i, Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
                var imagens = 0
                uris.take(8).forEach { uri ->
                    val type = contentResolver.getType(uri) ?: i.type.orEmpty()
                    if (type.startsWith("image/")) { vm.addImage(uri); imagens++ } else vm.addTextFile(uri)
                }
                return vm.receiveShared(i.getStringExtra(Intent.EXTRA_TEXT))
                    ?: if (imagens > 1) "Compara estas imagens." else null
            }
        }
        return null
    }

    companion object {
        private const val LOCK_AFTER_MS = 10_000L
    }

    private fun copyToClipboard(text: String) {
        val cm = getSystemService(android.content.ClipboardManager::class.java)
        cm?.setPrimaryClip(android.content.ClipData.newPlainText("Chat Local", text))
    }
}
