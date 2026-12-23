package pt.rui.chatlocal.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pt.rui.chatlocal.data.Conversation
import java.security.MessageDigest
import org.json.JSONObject

private fun slug(t: String): String = t.replace(Regex("[^A-Za-z0-9._-]+"), "-").trim('-', '.', '_').ifBlank { "x" }.take(40)

/**
 * Pastas do portatil onde podem estar os ficheiros desta conversa: criados por um conector ("telemovel-"), pelo filtro do chat
 * ("web-app-"; antes da versao 5.2 "web-tel-" + hash da primeira mensagem) ou no chat do PC, se a conversa estiver sincronizada.
 */
private fun foldersFor(c: Conversation): Set<String> = phoneFoldersFor(c) + setOfNotNull(c.remoteId?.let { "web-" + slug(it) })

/** Pasta que identifica esta conversa no historico de alteracoes do portatil. */
internal fun changesFolder(c: Conversation): String = "web-" + slug(if (c.fromLaptop && c.remoteId != null) c.remoteId else "app-" + c.id)

/** So as pastas criadas a partir da app do telemovel. */
internal fun phoneFoldersFor(c: Conversation): Set<String> {
    val sha = { t: String -> MessageDigest.getInstance("SHA-1").digest(t.toByteArray()).joinToString("") { "%02x".format(it) }.take(12) }
    val first = c.messages.firstOrNull { it.role == "user" }?.content.orEmpty()
    return setOfNotNull("telemovel-" + slug(c.id), "web-" + slug("app-" + c.id),
        first.takeIf { it.isNotBlank() }?.let { "web-tel-" + sha(it.trim()) })
}

/** Aba "Ficheiros": os que a IA criou no portatil. Com [convId], so os desta conversa. */
@Composable
fun FilesDialog(vm: ChatViewModel, conv: Conversation?, onClose: () -> Unit) {
    val convId = conv?.id
    val onPhone = conv != null && !conv.fromLaptop && !conv.temporary
    var phone by remember { mutableStateOf(if (onPhone) vm.phoneFiles(conv!!.id) else emptyList()) }
    var openPhone by remember { mutableStateOf<java.io.File?>(null) }
    val pics by produceState(emptyList<ChatPicture>(), conv) { value = conv?.let { c -> withContext(Dispatchers.Default) { picturesOf(c, vm.imagesDir) } }.orEmpty() }
    var viewing by remember { mutableStateOf<ChatPicture?>(null) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val clip = LocalClipboardManager.current
    var groups by remember { mutableStateOf<List<JSONObject>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var open by remember { mutableStateOf<Pair<String, String>?>(null) }
    var text by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        if (onPhone) {
            // Conversa do telemovel: mostra ja o que esta guardado e traz o que faltar
            if (phone.isNotEmpty()) groups = emptyList()
            vm.pullFiles(conv!!.id).onFailure { if (phone.isEmpty()) error = it.message }
            phone = vm.phoneFiles(conv.id)
            groups = emptyList()
            return@LaunchedEffect
        }
        vm.laptopFiles().onSuccess { arr ->
            val all = (0 until arr.length()).map { arr.getJSONObject(it) }
            groups = if (convId == null) all else foldersFor(conv!!).let { ps -> all.filter { it.optString("pasta") in ps } }
        }.onFailure { error = it.message }
    }
    LaunchedEffect(openPhone) {
        val f = openPhone ?: return@LaunchedEffect
        text = null
        if (!isBinary(f.name)) text = withContext(Dispatchers.IO) { runCatching { if (f.length() > 400_000) "(ficheiro grande: usa o botão Abrir)" else f.readText() }.getOrElse { "Não consegui abrir: ${it.message}" } }
    }
    LaunchedEffect(open) {
        text = null
        open?.takeIf { !isBinary(it.second) }?.let { (f, n) -> vm.laptopFileText(f, n).onSuccess { text = it }.onFailure { text = "Não consegui abrir: ${it.message}" } }
    }

    viewing?.let { p -> PictureViewer(p) { viewing = null } }
    AlertDialog(
        onDismissRequest = { if (openPhone != null) openPhone = null else if (open != null) open = null else onClose() },
        title = { Text(openPhone?.name ?: open?.second ?: if (convId == null) "Ficheiros no portátil" else "Ficheiros desta conversa") },
        text = {
            val o = open
            val p = openPhone
            if (p != null) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    PhoneFileCard(p)
                    if (!isBinary(p.name)) {
                        OutlinedButton(onClick = { text?.let { clip.setText(AnnotatedString(it)) } }) { Text("Copiar") }
                        Box(Modifier.heightIn(max = 340.dp).verticalScroll(rememberScrollState())) {
                            SelectionContainer { Text(text ?: "A abrir…", fontFamily = FontFamily.Monospace, fontSize = 12.sp) }
                        }
                    }
                }
            } else if (o != null) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (isBinary(o.second)) LaptopFileCard(vm, o.first, o.second)
                    else Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                        FilledTonalButton(onClick = {
                            scope.launch { vm.laptopFileUrl(o.first, o.second, false)?.let { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) } }
                        }) { Text("Abrir no navegador") }
                        OutlinedButton(onClick = {
                            scope.launch { vm.laptopFileUrl(o.first, o.second, true)?.let { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it))) } }
                        }) { Text("Descarregar") }
                        OutlinedButton(onClick = { text?.let { clip.setText(AnnotatedString(it)) } }) { Text("Copiar") }
                    }
                    if (!isBinary(o.second)) Box(Modifier.heightIn(max = 380.dp).verticalScroll(rememberScrollState())) {
                        SelectionContainer {
                            Text(text ?: "A abrir…", fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                        }
                    }
                }
            } else {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (pics.isNotEmpty()) {
                        Text("Imagens (${pics.size})", style = MaterialTheme.typography.titleSmall)
                        pics.forEach { p ->
                            Row(
                                Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable { viewing = p }.padding(4.dp),
                                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(Modifier.size(72.dp).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
                                    pictureBitmap(p, 256)?.let { Image(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
                                }
                                Text(p.label, maxLines = 2, modifier = Modifier.weight(1f))
                            }
                        }
                        if (error != null || !groups.isNullOrEmpty()) Text("Ficheiros", style = MaterialTheme.typography.titleSmall)
                    }
                    if (phone.isNotEmpty()) {
                        Text("Guardados no telemóvel (${phone.size})", style = MaterialTheme.typography.titleSmall)
                        phone.forEach { f ->
                            TextButton(onClick = { openPhone = f }, modifier = Modifier.fillMaxWidth()) {
                                Text(f.name + "  ·  %.1f KB".format(f.length() / 1024.0), modifier = Modifier.weight(1f))
                            }
                        }
                        Text("Também em Transferências › Chat Local.", style = MaterialTheme.typography.bodySmall)
                    }
                    when {
                        phone.isNotEmpty() -> {}
                        error != null -> Text(error!!, color = MaterialTheme.colorScheme.error)
                        groups == null -> Text("A procurar no portátil…")
                        groups!!.isEmpty() -> if (pics.isEmpty()) Text("Ainda não há ficheiros" + if (convId != null) " nesta conversa. Pede à IA para criar um (ex.: \"cria o ficheiro snake.html\")." else ".")
                        else -> groups!!.forEach { g ->
                            if (convId == null) Text(g.optString("titulo"), style = MaterialTheme.typography.titleSmall)
                            val fs = g.optJSONArray("ficheiros")
                            if (fs != null) for (i in 0 until fs.length()) {
                                val f = fs.getJSONObject(i)
                                TextButton(onClick = { open = g.optString("pasta") to f.optString("nome") }, modifier = Modifier.fillMaxWidth()) {
                                    Text(f.optString("nome") + "  ·  %.1f KB".format(f.optLong("tamanho") / 1024.0), modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { if (openPhone != null) openPhone = null else if (open != null) open = null else onClose() }) { Text(if (open != null || openPhone != null) "Voltar" else "Fechar") } },
    )
}
