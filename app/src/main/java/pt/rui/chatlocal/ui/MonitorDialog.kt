package pt.rui.chatlocal.ui

import android.annotation.SuppressLint
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

/** Monitor do portatil (o mesmo do ecra do portatil): CPU, memoria, placa grafica, velocidade e comparativo dos modelos. */
@SuppressLint("SetJavaScriptEnabled")
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MonitorDialog(vm: ChatViewModel, onClose: () -> Unit) = LaptopPageDialog(vm, "Monitor IA Local", "monitor", onClose = onClose)

/** Uma pagina do portatil (/estado/[page]) dentro da app: monitor, notas, alteracoes, atividade. */
@SuppressLint("SetJavaScriptEnabled")
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LaptopPageDialog(vm: ChatViewModel, title: String, page: String, query: String = "", onClose: () -> Unit) {
    var url by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    LaunchedEffect(Unit) { url = vm.laptopPageUrl(page, query) }
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().statusBarsPadding()) {
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                    IconButton(onClick = { reload++ }) { Icon(Icons.Filled.Refresh, contentDescription = "Recarregar") }
                    IconButton(onClick = onClose) { Icon(Icons.Filled.Close, contentDescription = "Fechar") }
                }
                HorizontalDivider()
                val u = url
                if (u == null) {
                    Text("A preparar…", Modifier.padding(16.dp))
                } else {
                    AndroidView(
                        factory = { ctx ->
                            WebView(ctx).apply {
                                settings.javaScriptEnabled = true
                                settings.domStorageEnabled = true
                                webViewClient = WebViewClient()
                            }
                        },
                        update = { wv ->
                            if (wv.tag != reload) {
                                wv.tag = reload
                                wv.loadUrl(u)
                            }
                        },
                        onRelease = { it.destroy() },
                        modifier = Modifier.fillMaxSize(),
                    )
                }
            }
        }
    }
}
