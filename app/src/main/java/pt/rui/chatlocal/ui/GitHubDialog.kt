@file:OptIn(ExperimentalMaterial3Api::class)

package pt.rui.chatlocal.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.InsertDriveFile
import androidx.compose.material.icons.outlined.BugReport
import androidx.compose.material.icons.outlined.Folder
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import pt.rui.chatlocal.net.GhEntry

/** Escolher um ficheiro de um repositorio, ou o erro da ultima compilacao falhada. */
@Composable
fun GitHubDialog(vm: ChatViewModel, st: UiState, onDismiss: () -> Unit) {
    val token = st.settings.githubToken
    if (token.isBlank()) {
        AlertDialog(
            onDismissRequest = onDismiss,
            title = { Text("Ligar ao GitHub") },
            text = {
                Text(
                    "Para ler os teus repositórios, cria um token em github.com › Settings › Developer settings › " +
                        "Personal access tokens › Fine-grained tokens, com acesso de leitura a \"Contents\" e \"Actions\". " +
                        "Depois cola-o em Definições › GitHub."
                )
            },
            confirmButton = { TextButton(onClick = onDismiss) { Text("Fechar") } },
        )
        return
    }

    var repos by remember { mutableStateOf<List<String>>(emptyList()) }
    var repo by remember { mutableStateOf(st.settings.githubRepo) }
    var repoMenu by remember { mutableStateOf(false) }
    var mode by remember { mutableIntStateOf(0) } // 0 = ficheiro, 1 = erro do Actions
    var path by remember { mutableStateOf("") }
    var entries by remember { mutableStateOf<List<GhEntry>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        loading = true
        vm.ghRepos()
            .onSuccess { list ->
                repos = list.map { it.fullName }
                if (repo.isBlank() || repo !in repos) repo = repos.firstOrNull().orEmpty()
            }
            .onFailure { error = it.message }
        loading = false
    }
    LaunchedEffect(repo, path, mode) {
        if (repo.isBlank() || mode != 0) return@LaunchedEffect
        loading = true
        error = null
        vm.ghList(repo, path)
            .onSuccess { entries = it }
            .onFailure { error = it.message; entries = emptyList() }
        loading = false
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("GitHub") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                ExposedDropdownMenuBox(expanded = repoMenu, onExpandedChange = { repoMenu = it }) {
                    OutlinedTextField(
                        value = repo,
                        onValueChange = {},
                        readOnly = true,
                        label = { Text("Repositório") },
                        singleLine = true,
                        trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = repoMenu) },
                        modifier = Modifier.menuAnchor().fillMaxWidth(),
                    )
                    ExposedDropdownMenu(expanded = repoMenu && repos.isNotEmpty(), onDismissRequest = { repoMenu = false }) {
                        repos.forEach { r ->
                            DropdownMenuItem(text = { Text(r) }, onClick = { repo = r; path = ""; repoMenu = false })
                        }
                    }
                }
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    SegmentedButton(
                        selected = mode == 0,
                        onClick = { mode = 0 },
                        shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
                    ) { Text("Ficheiro") }
                    SegmentedButton(
                        selected = mode == 1,
                        onClick = { mode = 1 },
                        shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
                    ) { Text("Erro do Actions") }
                }
                error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }

                if (mode == 0) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (path.isNotEmpty()) {
                            IconButton(onClick = { path = path.substringBeforeLast('/', "") }) {
                                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Pasta anterior")
                            }
                        }
                        Text(
                            "/" + path,
                            style = MaterialTheme.typography.labelLarge,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        if (loading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    }
                    HorizontalDivider()
                    LazyColumn(Modifier.fillMaxWidth().heightIn(max = 340.dp)) {
                        items(entries, key = { it.path }) { e ->
                            Row(
                                Modifier
                                    .fillMaxWidth()
                                    .clickable {
                                        if (e.isDir) path = e.path
                                        else { vm.ghAttachFile(repo, e.path); onDismiss() }
                                    }
                                    .padding(vertical = 10.dp, horizontal = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    if (e.isDir) Icons.Outlined.Folder else Icons.AutoMirrored.Outlined.InsertDriveFile,
                                    null,
                                    tint = if (e.isDir) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(20.dp),
                                )
                                Spacer(Modifier.width(10.dp))
                                Text(e.name, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                                if (!e.isDir) {
                                    Text(
                                        if (e.size > 1024) "${e.size / 1024} KB" else "${e.size} B",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            }
                        }
                    }
                } else {
                    Text(
                        "Anexa à conversa as partes com erros do log da última compilação falhada deste repositório, para o modelo explicar e corrigir.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Button(
                            enabled = repo.isNotBlank(),
                            onClick = { vm.ghAttachLastError(repo); onDismiss() },
                        ) {
                            Icon(Icons.Outlined.BugReport, null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text("Anexar último erro")
                        }
                    }
                    Spacer(Modifier.height(4.dp))
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Fechar") } },
    )
}
