package pt.rui.chatlocal

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.content.IntentCompat
import pt.rui.chatlocal.ui.ChatApp
import pt.rui.chatlocal.ui.ChatViewModel
import pt.rui.chatlocal.ui.theme.ChatLocalTheme

class MainActivity : ComponentActivity() {
    private val vm: ChatViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        // Conteudo partilhado de outra app: texto (ex.: um erro copiado), imagem ou ficheiro
        var shared: String? = null
        if (savedInstanceState == null && intent?.action == Intent.ACTION_SEND) {
            shared = intent.getStringExtra(Intent.EXTRA_TEXT)
            val uri = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            if (uri != null) {
                val type = intent.type ?: contentResolver.getType(uri).orEmpty()
                if (type.startsWith("image/")) vm.addImage(uri) else vm.addTextFile(uri)
            }
        }

        setContent {
            val st by vm.ui.collectAsState()
            ChatLocalTheme(st.settings.theme) {
                ChatApp(vm, shared)
            }
        }
    }
}
