@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package pt.rui.chatlocal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.PhoneStorage
import java.util.Locale

// Uma cor fixa por tipo (claro, escuro); as mesmas da pagina do portatil. Validadas para daltonismo nesta ordem
private val DISK_COLORS = mapOf(
    "ia" to (0xFF257DE0 to 0xFF338CED), "ia_prog" to (0xFFF47230 to 0xFFE76624), "apps" to (0xFF00B894 to 0xFF00A888),
    "jogos" to (0xFF6A4CE2 to 0xFF9887EF), "pessoais" to (0xFFF2A600 to 0xFFD28E05), "fotos" to (0xFFF2A600 to 0xFFD28E05), "sistema" to (0xFFEE7FAC to 0xFFE24D8B),
    "caches" to (0xFF008A17 to 0xFF0AAC23), "videos" to (0xFFEC4647 to 0xFFEB6263), "outros" to (0xFF8F8D86 to 0xFF8F8D86),
)
private val LAPTOP_NAMES = linkedMapOf(
    "ia" to "Modelos de IA", "ia_prog" to "Programas da IA", "apps" to "Aplicações", "jogos" to "Jogos", "pessoais" to "Ficheiros pessoais",
    "sistema" to "Windows", "caches" to "Temporários e caches", "outros" to "Outros",
)
private val PHONE_NAMES = linkedMapOf(
    "videos" to "Vídeos", "apps" to "Aplicações", "jogos" to "Jogos", "fotos" to "Fotografias", "sistema" to "Android e outros",
    "caches" to "Caches das aplicações", "outros" to "Áudio e outros ficheiros",
)

fun diskSize(b: Long): String {
    val pt = Locale("pt", "PT")
    return when {
        b >= 1_000_000_000_000 -> String.format(pt, "%.2f TB", b / 1e12)
        b >= 100_000_000_000 -> String.format(pt, "%.0f GB", b / 1e9)
        b >= 1_000_000_000 -> String.format(pt, "%.1f GB", b / 1e9)
        else -> String.format(pt, "%.0f MB", b / 1e6)
    }
}

@Composable
private fun diskColor(k: String): Color {
    val (l, d) = DISK_COLORS[k] ?: DISK_COLORS.getValue("outros")
    return Color(if (MaterialTheme.colorScheme.surface.luminance() < 0.3f) d else l)
}

/** Um disco: espaco livre em grande, barra por tipos e a lista com os valores. */
@Composable
private fun DiskCard(title: String, total: Long, free: Long, cats: Map<String, Long>, names: Map<String, String>, note: String? = null, extra: @Composable ColumnScope.() -> Unit = {}) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Text("${diskSize(free)} livres", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold)
            Text("de ${diskSize(total)} · ${if (total > 0) (total - free) * 100 / total else 0}% ocupado", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            val parts = names.keys.mapNotNull { k -> cats[k]?.takeIf { it > 0 }?.let { k to it } }
            Row(
                Modifier.fillMaxWidth().padding(vertical = 6.dp).height(28.dp).semantics { contentDescription = parts.joinToString { "${names[it.first]} ${diskSize(it.second)}" } + ", livre ${diskSize(free)}" },
                horizontalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                // Uma parte minima para as fatias pequenas nao desaparecerem
                parts.forEach { (k, b) -> Box(Modifier.weight(b.toFloat().coerceAtLeast(total * 0.006f)).fillMaxHeight().clip(RoundedCornerShape(4.dp)).background(diskColor(k))) }
                if (free > 0) Box(Modifier.weight(free.toFloat().coerceAtLeast(total * 0.006f)).fillMaxHeight().clip(RoundedCornerShape(4.dp)).background(MaterialTheme.colorScheme.outline))
            }
            parts.forEach { (k, b) ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(12.dp).clip(RoundedCornerShape(3.dp)).background(diskColor(k)))
                    Spacer(Modifier.width(10.dp))
                    Text(names.getValue(k), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    Text(diskSize(b), style = MaterialTheme.typography.bodyMedium)
                    val p = if (total > 0) b * 100.0 / total else 0.0
                    Text(if (p < 1) "<1%" else "${Math.round(p)}%", Modifier.width(48.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.End)
                }
            }
            note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            extra()
        }
    }
}

private data class DiskRow(val name: String, val bytes: Long, val detail: String? = null, val onClick: (() -> Unit)? = null)

/** Lista com barras: comprimento em relacao ao maior. */
@Composable
private fun DiskRows(rows: List<DiskRow>) {
    val max = rows.maxOfOrNull { it.bytes }?.coerceAtLeast(1) ?: return
    rows.forEach { r ->
        Column(Modifier.fillMaxWidth().then(if (r.onClick != null) Modifier.clickable(onClick = r.onClick) else Modifier).padding(vertical = 7.dp)) {
            Row {
                Text(r.name + if (r.onClick != null) "  ›" else "", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.width(10.dp))
                Text(diskSize(r.bytes), style = MaterialTheme.typography.bodyMedium)
            }
            Box(Modifier.padding(top = 5.dp).fillMaxWidth((r.bytes.toFloat() / max).coerceAtLeast(0.006f)).height(6.dp).clip(RoundedCornerShape(topEnd = 3.dp, bottomEnd = 3.dp)).background(MaterialTheme.colorScheme.onSurfaceVariant))
            r.detail?.let { Text(it, Modifier.padding(top = 3.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis) }
        }
    }
}

private fun JSONArray?.objects(): List<JSONObject> = if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

@Composable
private fun PhoneCleaner() {
    val ctx = LocalContext.current
    var own by remember { mutableStateOf(runCatching { PhoneStorage.ownCache(ctx) }.getOrDefault(0L)) }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { PhoneStorage.openCleaner(ctx) }) { Text("Limpar…") }
        if (own > 1_000_000) OutlinedButton(onClick = { runCatching { PhoneStorage.clearOwnCache(ctx) }; own = runCatching { PhoneStorage.ownCache(ctx) }.getOrDefault(0L) }) { Text("Cache da Chat Local: ${diskSize(own)}") }
    }
    Text("«Limpar» abre a limpeza do Android: só ele pode apagar dados de outras aplicações.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** Limpar o portatil: mostra o que se pode apagar e so apaga o que ficar escolhido. */
@Composable
internal fun LaptopCleaner(items: List<JSONObject>?, message: String?, working: Boolean, onClean: (List<String>) -> Unit, onClose: () -> Unit) {
    var chosen by remember(items) { mutableStateOf(items.orEmpty().filter { it.optBoolean("sim") && it.optLong("b") > 0 }.map { it.optString("k") }.toSet()) }
    val sum = items.orEmpty().filter { it.optString("k") in chosen }.sumOf { it.optLong("b") }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Limpar o portátil") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(message ?: if (items == null) "A ver o que se pode limpar…" else "Escolhe o que queres apagar. Os teus documentos, fotografias e modelos de IA não estão nesta lista.")
                if (working || items == null && message == null) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = 12.dp))
                if (message == null) items?.forEach { x ->
                    val k = x.optString("k")
                    val on = x.optLong("b") > 0
                    Row(Modifier.fillMaxWidth().clickable(enabled = on && !working) { chosen = if (k in chosen) chosen - k else chosen + k }.padding(vertical = 8.dp), verticalAlignment = Alignment.Top) {
                        Checkbox(checked = k in chosen, onCheckedChange = null, enabled = on && !working)
                        Column(Modifier.weight(1f).padding(horizontal = 10.dp)) {
                            Text(x.optString("n"), style = MaterialTheme.typography.bodyLarge)
                            Text(x.optString("d"), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Text(diskSize(x.optLong("b")), style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        },
        confirmButton = { if (message == null) TextButton(enabled = chosen.isNotEmpty() && !working, onClick = { onClean(chosen.toList()) }) { Text(if (sum > 0) "Limpar ${diskSize(sum)}" else "Limpar") } },
        dismissButton = { TextButton(onClick = onClose) { Text("Fechar") } },
    )
}

@Composable
internal fun PhoneDisk(i: PhoneStorage.Info) {
    val ctx = LocalContext.current
    var all by remember { mutableStateOf(false) }
    if (!i.access) {
        DiskCard("Telemóvel", i.total, i.free, i.cats, mapOf("outros" to "Ocupado")) {
            Text("Para veres o espaço por tipo e por aplicação, liga o «Acesso a dados de utilização» para a Chat Local. A app só lê tamanhos.", style = MaterialTheme.typography.bodyMedium)
            Button(onClick = { PhoneStorage.askAccess(ctx) }) { Text("Dar acesso") }
            Text("Se o Android disser «Definição restrita»: Definições › Aplicações › Chat Local › ⋮ › Permitir definições restritas.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        return
    }
    DiskCard("Telemóvel", i.total, i.free, i.cats, PHONE_NAMES) { PhoneCleaner() }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Text("Aplicações maiores", style = MaterialTheme.typography.titleMedium)
            Text("Carrega numa para limpar a cache ou desinstalar, nas definições do Android.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            DiskRows(i.apps.take(if (all) 40 else 8).map { a -> DiskRow(a.name, a.bytes, if (a.cache > 50_000_000) "Cache: ${diskSize(a.cache)}" else null) { PhoneStorage.openApp(ctx, a.pkg) } })
            if (i.apps.size > 8) TextButton(onClick = { all = !all }) { Text(if (all) "Mostrar menos" else "Mostrar mais") }
        }
    }
}

@Composable
internal fun LaptopDisk(d: JSONObject) {
    val done = d.optDouble("quando", 0.0) > 0
    d.optJSONArray("discos").objects().forEach { x ->
        val root = x.optString("raiz")
        val c = x.optJSONObject("categorias") ?: JSONObject()
        val hidden = x.optLong("nao_medido")
        val cats = c.keys().asSequence().associateWith { c.optLong(it) }.toMutableMap().apply { put("outros", (get("outros") ?: 0) + hidden) }
        DiskCard(
            "Portátil · disco $root", x.optLong("total"), x.optLong("livre"), cats, if (done) LAPTOP_NAMES else mapOf("outros" to "Ocupado (ainda por medir)"),
            if (done && hidden > 2_000_000_000) "«Outros» inclui ${diskSize(hidden)} que o Windows não deixa ler, como pontos de restauro." else null,
        )
        if (!done) return@forEach
        var path by remember(root, d.optDouble("quando")) { mutableStateOf(listOf<String>()) }
        var level = x.optJSONArray("pastas").objects()
        path.forEach { n -> level = level.firstOrNull { it.optString("n") == n }?.optJSONArray("f").objects() }
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp)) {
                Text("Pastas maiores em $root", style = MaterialTheme.typography.titleMedium)
                if (path.isEmpty()) Text("Carrega numa pasta para ver o que tem dentro.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                else FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    (listOf(root) + path).forEachIndexed { k, n -> AssistChip(onClick = { path = path.take(k) }, label = { Text(n) }) }
                }
                if (level.isEmpty()) Text("Aqui não há pastas com mais de 150 MB.", Modifier.padding(top = 8.dp), style = MaterialTheme.typography.bodyMedium)
                DiskRows(level.map { f ->
                    DiskRow(f.optString("n"), f.optLong("b"), LAPTOP_NAMES[f.optString("c")]?.takeIf { it != "Outros" }, if ((f.optJSONArray("f")?.length() ?: 0) > 0) ({ path = path + f.optString("n") }) else null)
                })
            }
        }
        val big = x.optJSONArray("maiores").objects()
        if (big.isNotEmpty()) Card(Modifier.fillMaxWidth()) {
            var all by remember { mutableStateOf(false) }
            Column(Modifier.padding(16.dp)) {
                Text("Ficheiros maiores em $root", style = MaterialTheme.typography.titleMedium)
                DiskRows(big.take(if (all) 25 else 6).map { f -> f.optString("p").let { p -> DiskRow(p.substringAfterLast('\\').substringAfterLast('/'), f.optLong("b"), p.substringBeforeLast('\\')) } })
                if (big.size > 6) TextButton(onClick = { all = !all }) { Text(if (all) "Mostrar menos" else "Mostrar mais") }
            }
        }
    }
}

/** Para onde vai o espaco em disco do portatil e do telemovel. */
@Composable
fun DiskDialog(vm: ChatViewModel, onClose: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var phone by remember { mutableStateOf<PhoneStorage.Info?>(null) }
    var phoneError by remember { mutableStateOf<String?>(null) }
    var laptop by remember { mutableStateOf<JSONObject?>(null) }
    var laptopError by remember { mutableStateOf<String?>(null) }
    var tab by remember { mutableIntStateOf(0) }
    var tick by remember { mutableIntStateOf(0) }
    var cleaning by remember { mutableStateOf(false) }
    if (cleaning) {
        var items by remember { mutableStateOf<List<JSONObject>?>(null) }
        var message by remember { mutableStateOf<String?>(null) }
        var working by remember { mutableStateOf(false) }
        LaunchedEffect(Unit) { vm.laptopCleanable().onSuccess { items = it }.onFailure { if (it is kotlinx.coroutines.CancellationException) throw it; message = "Não consegui ver: ${it.message}" } }
        LaptopCleaner(items, message, working, onClean = { ks ->
            working = true
            scope.launch {
                message = vm.laptopAction("limpar", ks.joinToString(",")).getOrElse { "O portátil não respondeu a tempo. Pode estar ainda a limpar; vê o espaço daqui a um minuto." }
                working = false; tick++
            }
        }, onClose = { cleaning = false })
    }
    // Ao voltar das definicoes do Android (acesso dado, cache limpa) le outra vez
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { tick++ }
    LaunchedEffect(tick) {
        withContext(Dispatchers.IO) { runCatching { PhoneStorage.read(ctx) } }.onSuccess {
            phone = it; phoneError = null
            if (it.access) vm.sendPhoneStorage(PhoneStorage.toJson(it))
        }.onFailure { if (it is kotlinx.coroutines.CancellationException) throw it; phoneError = it.message ?: it.toString() }
    }
    LaunchedEffect(tick) {
        while (true) {
            vm.laptopDisk().onSuccess { laptop = it; laptopError = null }.onFailure { if (it is kotlinx.coroutines.CancellationException) throw it; laptopError = it.message ?: it.toString() }
            delay(if (laptop?.optJSONObject("a_medir") != null) 4_000 else 60_000)
        }
    }
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = { Text("Espaço em disco") },
                    navigationIcon = { IconButton(onClick = onClose) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Voltar") } },
                    actions = { IconButton(onClick = { tick++ }) { Icon(Icons.Filled.Refresh, "Atualizar") } },
                )
            },
        ) { pad ->
            Column(Modifier.padding(pad).fillMaxSize()) {
                TabRow(selectedTabIndex = tab) {
                    Tab(tab == 0, { tab = 0 }, text = { Text("Portátil" + laptop?.optJSONArray("discos").objects().firstOrNull()?.let { "\n${diskSize(it.optLong("livre"))} livres" }.orEmpty(), textAlign = androidx.compose.ui.text.style.TextAlign.Center) })
                    Tab(tab == 1, { tab = 1 }, text = { Text("Telemóvel" + phone?.let { "\n${diskSize(it.free)} livres" }.orEmpty(), textAlign = androidx.compose.ui.text.style.TextAlign.Center) })
                }
                key(tab) {
                    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        if (tab == 1) {
                            phoneError?.let { Text("Não consegui ler o espaço do telemóvel: $it", color = MaterialTheme.colorScheme.error) }
                            phone?.let { PhoneDisk(it) } ?: if (phoneError == null) Text("A ler o telemóvel…") else Unit
                        } else {
                            laptopError?.let { Text("Sem dados do portátil: $it", color = MaterialTheme.colorScheme.error) }
                            laptop?.let { d ->
                                val m = d.optJSONObject("a_medir")
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(
                                        if (m != null) "A medir ${m.optString("disco")}… ${m.optInt("ficheiros")} ficheiros vistos. Podes fechar a app."
                                        else if (d.optDouble("quando", 0.0) > 0) "Medido em " + java.text.SimpleDateFormat("d/M 'às' HH:mm", Locale("pt", "PT")).format(java.util.Date((d.optDouble("quando") * 1000).toLong()))
                                        else "Ainda por medir",
                                        Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                    if (m == null) TextButton(onClick = { cleaning = true }) { Text("Limpar…") }
                                    if (m == null) TextButton(onClick = { scope.launch { vm.laptopAction("disco").onFailure { laptopError = it.message }; delay(800); tick++ } }) { Text("Medir de novo") }
                                }
                                LaptopDisk(d)
                            } ?: if (laptopError == null) Text("A perguntar ao portátil…") else Unit
                        }
                    }
                }
            }
        }
    }
}
