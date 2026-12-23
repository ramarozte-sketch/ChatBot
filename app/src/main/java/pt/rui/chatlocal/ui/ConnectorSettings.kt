package pt.rui.chatlocal.ui

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings as AndroidSettings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.PhoneTools
import pt.rui.chatlocal.data.Settings

@Composable
private fun ToolRow(title: String, subtitle: String, checked: Boolean, warning: String? = null, onEdit: (() -> Unit)? = null, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 8.dp)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (warning != null) Text(warning, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }
        if (onEdit != null) TextButton(onClick = onEdit) { Text("Dados") }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

/** Conectores do proprio telemovel: agenda, lembretes e localizacao. */
@Composable
fun PhoneConnectors(s: Settings, onChange: ((Settings) -> Settings) -> Unit) {
    val ctx = LocalContext.current
    var tick by remember { mutableStateOf(0) }
    val calendar = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r -> tick++; if (r.values.any { it }) onChange { it.copy(phoneCalendar = true) } }
    val location = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r -> tick++; if (r.values.any { it }) onChange { it.copy(phoneLocation = true) } }
    val hasCalendar = remember(tick, s.phoneCalendar) { PhoneTools.granted(ctx, PhoneTools.CALENDAR) }
    val hasLocation = remember(tick, s.phoneLocation) { PhoneTools.granted(ctx, PhoneTools.LOCATION) }
    val always = remember(tick, s.phoneLocation) { Build.VERSION.SDK_INT < 29 || PhoneTools.granted(ctx, arrayOf(Manifest.permission.ACCESS_BACKGROUND_LOCATION)) }

    Text("Neste telemóvel", style = MaterialTheme.typography.labelLarge)
    ToolRow("Agenda", "Ver e marcar compromissos. «O que tenho amanhã?»", s.phoneCalendar && hasCalendar) { on ->
        if (on && !hasCalendar) calendar.launch(PhoneTools.CALENDAR) else onChange { it.copy(phoneCalendar = on) }
    }
    ToolRow("Lembretes", "«Lembra-me às 18h de ligar ao João». Tocam mesmo com a app fechada.", s.phoneReminders) { on -> onChange { it.copy(phoneReminders = on) } }
    ToolRow("Localização", "Onde estás, sítios perto e tempo de viagem. A zona é enviada ao OpenStreetMap só quando perguntas.", s.phoneLocation && hasLocation) { on ->
        if (on && !hasLocation) location.launch(PhoneTools.LOCATION) else onChange { it.copy(phoneLocation = on) }
    }
    if (s.phoneLocation && hasLocation && !always) {
        OutlinedButton(onClick = {
            runCatching { ctx.startActivity(Intent(AndroidSettings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + ctx.packageName)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }) { Text("Permitir sempre (lembretes ao chegar a um sítio)") }
        Text("No ecrã que abre: Permissões › Localização › Permitir sempre.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Conectores do portatil: os mesmos no telemovel e no chat do PC. */
@Composable
fun LaptopConnectors(vm: ChatViewModel) {
    val scope = rememberCoroutineScope()
    var list by remember { mutableStateOf<JSONArray?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var edit by remember { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(Unit) { vm.laptopConnectors().onSuccess { list = it }.onFailure { error = it.message } }

    Text("No portátil", style = MaterialTheme.typography.labelLarge)
    val l = remember(list) { list?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } } }
    if (l == null) {
        Text(if (error == null) "A ler os conectores do portátil…" else "Não consegui ler os conectores do portátil: $error", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    } else l.forEach { g ->
        val on = g.optBoolean("ligado")
        ToolRow(
            g.optString("nome"), g.optString("descricao"), on,
            warning = if (on && !g.optBoolean("configurado")) "Falta preencher os dados" else null,
            onEdit = if ((g.optJSONArray("campos")?.length() ?: 0) > 0) ({ edit = g }) else null,
        ) { v ->
            if (v && !g.optBoolean("configurado")) edit = g
            scope.launch {
                vm.laptopConnectors(JSONObject().put("id", g.optString("id")).put("ligado", v)).onSuccess { list = it }.onFailure { vm.toast("Não consegui mudar: ${it.message}") }
            }
        }
    }
    edit?.let { g -> ConnectorDataDialog(vm, g, onDone = { list = it }, onClose = { edit = null }) }
}

@Composable
private fun ConnectorDataDialog(vm: ChatViewModel, g: JSONObject, onDone: (JSONArray) -> Unit, onClose: () -> Unit) {
    val scope = rememberCoroutineScope()
    val fields = remember(g) { g.optJSONArray("campos")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.orEmpty() }
    val values = remember(g) {
        mutableStateMapOf<String, String>().apply {
            fields.forEach { f ->
                val first = f.optJSONArray("opcoes")?.optString(0).orEmpty()
                put(f.getString("chave"), f.optString("valor").ifBlank { first })
            }
        }
    }
    var msg by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(g.optString("nome")) },
        text = {
            Column(Modifier.heightIn(max = 480.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                fields.forEach { f ->
                    val k = f.getString("chave")
                    val secret = f.optBoolean("segredo")
                    val options = f.optJSONArray("opcoes")?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
                    if (options.isNotEmpty()) {
                        Text(f.optString("nome"), style = MaterialTheme.typography.labelLarge)
                        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            options.forEach { o -> FilterChip(selected = values[k] == o, onClick = { values[k] = o }, label = { Text(o) }) }
                        }
                    } else {
                        OutlinedTextField(
                            value = values[k].orEmpty(), onValueChange = { values[k] = it }, label = { Text(f.optString("nome")) }, singleLine = true,
                            visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
                            supportingText = {
                                Text(listOfNotNull("Já preenchido; em branco mantém.".takeIf { secret && f.optBoolean("preenchido") }, f.optString("ajuda").ifBlank { null }).joinToString(" "))
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                Text("Ficam guardados só no teu portátil.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                msg?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary) }
            }
        },
        confirmButton = {
            TextButton(enabled = !busy, onClick = {
                busy = true
                msg = "A guardar…"
                scope.launch {
                    val id = g.optString("id")
                    vm.laptopConnectors(JSONObject().put("id", id).put("ligado", true).put("campos", JSONObject(values.toMap()))).onSuccess {
                        onDone(it)
                        msg = "Guardado. A testar…"
                        msg = vm.testLaptopConnector(id).fold({ r -> "Funciona. $r" }, { e -> "Guardado, mas o teste falhou: ${e.message}" })
                    }.onFailure { msg = "Não consegui guardar: ${it.message}" }
                    busy = false
                }
            }) { Text("Guardar e testar") }
        },
        dismissButton = { TextButton(onClick = onClose) { Text("Fechar") } },
    )
}
