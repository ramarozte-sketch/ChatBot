@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)

package pt.rui.chatlocal.ui

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.speech.RecognizerIntent
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.automirrored.outlined.InsertDriveFile
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.launch
import pt.rui.chatlocal.data.Alt
import pt.rui.chatlocal.data.Attachment
import pt.rui.chatlocal.data.CLOUD_PREFIX
import pt.rui.chatlocal.data.Conversation
import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.Project
import pt.rui.chatlocal.data.ResponseStyle
import pt.rui.chatlocal.data.Source
import pt.rui.chatlocal.data.ToolUse
import pt.rui.chatlocal.data.modelLabel
import pt.rui.chatlocal.ui.theme.RespostaStyle
import java.util.Locale

private val SUGESTOES = listOf(
    "Explica-me este erro do GitHub Actions",
    "Revê este código Kotlin e sugere melhorias",
    "Cria uma página HTML com um relógio animado",
    "Quais são as novidades do Android esta semana?",
)

private data class CodeRequest(val code: String, val lang: String)

const val ACTION_NEW = "pt.rui.chatlocal.NOVA"
const val ACTION_VOICE = "pt.rui.chatlocal.VOZ"
const val ACTION_IMAGE = "pt.rui.chatlocal.IMAGEM"

@Composable
fun ChatApp(vm: ChatViewModel, sharedText: String?) {
    val st by vm.ui.collectAsState()
    // Abre sempre no ecra inicial; se faltar a configuracao, o ecra inicial indica-o
    var screen by rememberSaveable { mutableStateOf("chat") }
    LaunchedEffect(st.pendingAction) {
        when (st.pendingAction) {
            ACTION_NEW -> { vm.consumeAction(); vm.newChat(); screen = "chat" }
            ACTION_IMAGE -> { vm.consumeAction(); screen = "images" }
            ACTION_VOICE -> screen = "chat" // o modo de voz arranca no ecra de chat
        }
    }

    LaunchedEffect(screen, st.current?.id) { pt.rui.chatlocal.AppLog.screen(screen + if (screen == "chat" && st.current != null) " (conversa com ${st.current?.messages?.size} mensagens)" else "") }
    CrashNotice(vm)
    if (st.locked) {
        LockScreen(onUnlocked = { vm.setLocked(false) })
        return
    }
    when (screen) {
        "settings" -> {
            BackHandler { screen = "chat" }
            SettingsScreen(vm, st, onBack = { screen = "chat" })
        }
        "laptop" -> {
            BackHandler { screen = "chat" }
            LaptopScreen(vm, st, onBack = { screen = "chat" })
        }
        "images" -> {
            BackHandler { screen = "chat" }
            ImagesScreen(vm, st, onBack = { screen = "chat" })
        }
        "montage" -> {
            BackHandler { screen = "chat" }
            MontageScreen(vm, onBack = { screen = "chat" }, onAttached = { screen = "chat" })
        }
        "videos" -> {
            BackHandler { screen = "chat" }
            VideoScreen(vm, st, onBack = { screen = "chat" })
        }
        else -> ChatScreen(
            vm, st, sharedText,
            openSettings = { screen = "settings" },
            openImages = { screen = "images" },
            openVideos = { screen = "videos" },
            openMontage = { screen = "montage" },
            openLaptop = { screen = "laptop" },
        )
    }
}

@Composable
private fun ChatScreen(
    vm: ChatViewModel,
    st: UiState,
    sharedText: String?,
    openSettings: () -> Unit,
    openImages: () -> Unit,
    openVideos: () -> Unit,
    openMontage: () -> Unit,
    openLaptop: () -> Unit,
) {
    val ctx = LocalContext.current
    LaptopLinks.context = ctx.applicationContext
    val scope = rememberCoroutineScope()
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val snack = remember { SnackbarHostState() }
    var input by rememberSaveable { mutableStateOf(sharedText.orEmpty()) }
    val draft by vm.draft.collectAsState()
    LaunchedEffect(draft) {
        draft?.let { d -> input = if (input.isBlank()) d else input + "\n\n" + d; vm.clearDraft() }
    }

    var filesDialog by remember { mutableStateOf(false) }
    if (filesDialog) st.current?.let { FilesDialog(vm, it) { filesDialog = false } }
    var renameTarget by remember { mutableStateOf<Conversation?>(null) }
    var deleteTarget by remember { mutableStateOf<Conversation?>(null) }
    var projectEdit by remember { mutableStateOf<Project?>(null) }
    var preview by remember { mutableStateOf<CodeRequest?>(null) }
    var pendingSave by remember { mutableStateOf<String?>(null) }
    var pendingExport by remember { mutableStateOf<String?>(null) }
    var githubDialog by remember { mutableStateOf(false) }

    val saveCode = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val text = pendingSave
        if (uri != null && text != null) vm.writeText(uri, text)
        pendingSave = null
    }
    val exportChat = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/markdown")) { uri ->
        val text = pendingExport
        if (uri != null && text != null) vm.writeText(uri, text)
        pendingExport = null
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) vm.startVoice() else vm.toast("Sem acesso ao microfone não é possível usar o modo de voz")
    }

    val codeActions = remember {
        CodeActions(
            preview = { code, lang -> preview = CodeRequest(code, lang) },
            save = { code, lang ->
                pendingSave = code
                saveCode.launch("codigo.${extensionFor(lang)}")
            },
            share = { code, lang -> shareFile(ctx, "codigo.${extensionFor(lang)}", code) },
        )
    }

    LaunchedEffect(st.draft) {
        st.draft?.let { d -> input = listOf(d, input).filter { it.isNotBlank() }.joinToString("\n\n"); vm.consumeDraft() }
    }
    LaunchedEffect(st.toast) {
        st.toast?.let { snack.showSnackbar(it); vm.consumeToast() }
    }
    BackHandler(enabled = drawer.isOpen) { scope.launch { drawer.close() } }

    fun startVoiceMode() {
        val granted = ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (granted) vm.startVoice() else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }
    LaunchedEffect(st.pendingAction) {
        if (st.pendingAction == ACTION_VOICE) {
            vm.consumeAction()
            startVoiceMode()
        }
    }

    CompositionLocalProvider(LocalCodeActions provides codeActions) {
        ModalNavigationDrawer(
            drawerState = drawer,
            gesturesEnabled = drawer.isOpen,
            drawerContent = {
                // O menu so se refaz quando muda algo que ele mostra (e nao a cada palavra de uma resposta)
                val side = remember(st.conversations, st.projects, st.current?.id, st.current?.remoteId, st.activeProject, st.remoteChats, st.remoteLoading, st.settings) { st }
                DrawerContent(
                    st = side,
                    onNew = { vm.newChat(); scope.launch { drawer.close() } },
                    onOpen = { vm.openChat(it); scope.launch { drawer.close() } },
                    onProject = { vm.newChat(it.id); scope.launch { drawer.close() } },
                    onEditProject = { projectEdit = it },
                    onNewProject = { projectEdit = Project(name = "", instructions = "") },
                    onRename = { renameTarget = it },
                    onDelete = { deleteTarget = it },
                    onPin = { vm.togglePin(it.id) },
                    onSettings = { scope.launch { drawer.close() }; openSettings() },
                    onImages = { scope.launch { drawer.close() }; openImages() },
                    onVideos = { scope.launch { drawer.close() }; openVideos() },
                    onLaptop = { scope.launch { drawer.close() }; openLaptop() },
                    onLoadRemote = vm::loadRemoteChats,
                    onOpenRemote = { vm.openRemoteChat(it); scope.launch { drawer.close() } },
                )
            },
        ) {
            Scaffold(
                snackbarHost = { SnackbarHost(snack) },
                containerColor = MaterialTheme.colorScheme.background,
                topBar = {
                    TopBar(
                        st = st,
                        onMenu = { scope.launch { drawer.open() } },
                        onNew = { vm.newChat() },
                        onSelectModel = vm::selectModel,
                        onRefreshModels = vm::refreshModels,
                        onToggleTemporary = vm::toggleTemporary,
                        onShare = { st.current?.let { shareText(ctx, it.title, pt.rui.chatlocal.data.Media.strip(vm.conversationMarkdown(it))) } },
                        onExport = {
                            st.current?.let {
                                pendingExport = vm.conversationMarkdown(it)
                                exportChat.launch(safeFileName(it.title) + ".md")
                            }
                        },
                        onRename = { st.current?.let { c -> renameTarget = c } },
                        onDelete = { st.current?.let { deleteTarget = it } },
                        onFiles = { filesDialog = true },
                    )
                },
                bottomBar = {
                  Column(Modifier.navigationBarsPadding().imePadding()) {
                    if (st.streamingElsewhere) {
                        Surface(color = MaterialTheme.colorScheme.secondaryContainer, modifier = Modifier.fillMaxWidth()) {
                            Row(Modifier.padding(horizontal = 16.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                                Text("A gerar resposta noutra conversa…", style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                TextButton(onClick = { st.genConvId?.let(vm::openChat) }) { Text("Ver") }
                                TextButton(onClick = vm::stop) { Text("Parar") }
                            }
                        }
                    }
                    if (st.streamingHere && st.queued.isNotEmpty()) QueuedMessages(st.queued, onEdit = vm::editQueued, onRemove = { vm.removeQueued(it.id) }, onNow = vm::deliverNow)
                    Composer(
                        vm = vm,
                        st = st,
                        input = input,
                        onInput = { input = it },
                        onSend = { if (vm.send(input)) input = "" },
                        onVoiceMode = { startVoiceMode() },
                        onGitHub = { githubDialog = true },
                        onImage = { vm.setImagePrompt(input); openImages() },
                        onMontage = openMontage,
                        modifier = Modifier,
                    )
                  }
                },
            ) { pad ->
                Box(Modifier.padding(pad).fillMaxSize()) {
                    val conv = st.current
                    if (conv == null || conv.messages.isEmpty()) {
                        EmptyState(
                            st, openSettings,
                            onRetry = vm::refreshModels,
                            onWake = vm::wakeAndRetry,
                            onSuggestion = { input = it },
                            onScan = {
                                scanQr(ctx, onResult = { raw -> vm.toast(vm.importConfig(raw)) }, onError = { vm.toast(it) })
                            },
                        )
                    } else {
                        MessageList(
                            vm = vm,
                            st = st,
                            conv = conv,
                            onEdit = { id -> vm.editMessage(id)?.let { input = it } },
                            onFollowup = { q -> vm.send(q) },
                        )
                    }
                }
            }
        }
    }

    renameTarget?.let { c ->
        TextInputDialog(
            title = "Renomear conversa",
            initial = c.title,
            onDismiss = { renameTarget = null },
            onConfirm = { vm.renameChat(c.id, it); renameTarget = null },
        )
    }
    deleteTarget?.let { c ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            title = { Text("Eliminar conversa?") },
            text = { Text("\"${c.title}\" vai ser apagada deste telemóvel." + if (c.remoteId != null && st.settings.syncOpenWebUI) " No portátil fica arquivada, e podes recuperá-la lá." else "") },
            confirmButton = {
                TextButton(onClick = { vm.deleteChat(c.id); deleteTarget = null }) {
                    Text("Eliminar", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { deleteTarget = null }) { Text("Cancelar") } },
        )
    }
    projectEdit?.let { p ->
        ProjectDialog(
            vm = vm,
            project = p,
            isNew = st.projects.none { it.id == p.id },
            onDismiss = { projectEdit = null },
            onSave = { vm.saveProject(it); projectEdit = null },
            onDelete = { vm.deleteProject(p.id); projectEdit = null },
        )
    }
    preview?.let { r -> ArtifactPreview(r.code, r.lang, onClose = { preview = null }) }
    if (githubDialog) GitHubDialog(vm, st, onDismiss = { githubDialog = false })
    if (st.voice != VoiceState.OFF) VoiceOverlay(vm, st)
    st.confirm?.let { c ->
        AlertDialog(
            onDismissRequest = { vm.answerConfirm(false) },
            icon = { Icon(Icons.Outlined.Extension, null) },
            title = { Text("Permitir esta ação?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(c.title, style = MaterialTheme.typography.titleMedium)
                    if (c.details.isNotBlank()) {
                        Text(c.details, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    if (st.settings.lockActions) {
                        authenticate(ctx, "Confirmar ação", c.title, onOk = { vm.answerConfirm(true) }, onFail = { vm.answerConfirm(false) })
                    } else vm.answerConfirm(true)
                }) { Text("Permitir") }
            },
            dismissButton = { TextButton(onClick = { vm.answerConfirm(false) }) { Text("Recusar") } },
        )
    }
}

// ------------------------------------------------------------------ Barra de topo

@Composable
private fun TopBar(
    st: UiState,
    onMenu: () -> Unit,
    onNew: () -> Unit,
    onSelectModel: (String) -> Unit,
    onRefreshModels: () -> Unit,
    onToggleTemporary: () -> Unit,
    onShare: () -> Unit,
    onExport: () -> Unit,
    onRename: () -> Unit,
    onDelete: () -> Unit,
    onFiles: () -> Unit,
) {
    var modelsOpen by remember { mutableStateOf(false) }
    var moreOpen by remember { mutableStateOf(false) }
    val isEmpty = st.current?.messages.isNullOrEmpty()
    TopAppBar(
        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
        navigationIcon = {
            IconButton(onClick = onMenu) { Icon(Icons.Filled.Menu, contentDescription = "Menu") }
        },
        title = {
            Box {
                Row(
                    Modifier
                        .clip(RoundedCornerShape(10.dp))
                        .clickable { modelsOpen = true }
                        .padding(horizontal = 8.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column {
                        Text(
                            modelLabel(st.selectedModel).ifBlank { "Escolher modelo" },
                            style = MaterialTheme.typography.titleMedium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        val first = when {
                            st.current?.temporary == true || (isEmpty && st.temporary) -> "Conversa temporária"
                            else -> st.activeProject?.name
                        }
                        val sub = listOfNotNull(first, st.connection?.let { "Ligado: $it" }).joinToString(" · ").ifBlank { null }
                        sub?.let {
                            Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                        }
                    }
                    Icon(Icons.Filled.ArrowDropDown, contentDescription = null)
                }
                DropdownMenu(expanded = modelsOpen, onDismissRequest = { modelsOpen = false }) {
                    if (st.models.isEmpty()) {
                        DropdownMenuItem(
                            text = { Text(if (st.loadingModels) "A carregar…" else "Sem modelos (toca para atualizar)") },
                            onClick = { onRefreshModels() },
                        )
                    }
                    st.models.forEach { m ->
                        DropdownMenuItem(
                            text = { Text(modelLabel(m)) },
                            leadingIcon = {
                                if (m == st.selectedModel) Icon(Icons.Filled.Check, null, tint = MaterialTheme.colorScheme.primary)
                                else Spacer(Modifier.size(24.dp))
                            },
                            onClick = { onSelectModel(m); modelsOpen = false },
                        )
                    }
                    HorizontalDivider()
                    DropdownMenuItem(
                        text = { Text("Atualizar lista") },
                        leadingIcon = { Icon(Icons.Filled.Refresh, null) },
                        onClick = { onRefreshModels(); modelsOpen = false },
                    )
                }
            }
        },
        actions = {
            if (isEmpty) {
                IconButton(onClick = onToggleTemporary) {
                    Icon(
                        Icons.Outlined.VisibilityOff,
                        contentDescription = "Conversa temporária",
                        tint = if (st.temporary) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            IconButton(onClick = onNew) { Icon(Icons.Outlined.AddComment, contentDescription = "Nova conversa") }
            if (!isEmpty) {
                Box {
                    IconButton(onClick = { moreOpen = true }) { Icon(Icons.Filled.MoreVert, contentDescription = "Mais") }
                    DropdownMenu(expanded = moreOpen, onDismissRequest = { moreOpen = false }) {
                        DropdownMenuItem(text = { Text("Partilhar conversa") }, leadingIcon = { Icon(Icons.Outlined.Share, null) },
                            onClick = { moreOpen = false; onShare() })
                        DropdownMenuItem(text = { Text("Ficheiros da conversa") }, leadingIcon = { Icon(Icons.Outlined.FileDownload, null) },
                            onClick = { moreOpen = false; onFiles() })
                        DropdownMenuItem(text = { Text("Exportar (.md)") }, leadingIcon = { Icon(Icons.Outlined.FileDownload, null) },
                            onClick = { moreOpen = false; onExport() })
                        if (st.current?.temporary != true) {
                            DropdownMenuItem(text = { Text("Renomear") }, leadingIcon = { Icon(Icons.Outlined.Edit, null) },
                                onClick = { moreOpen = false; onRename() })
                        }
                        DropdownMenuItem(text = { Text("Eliminar") }, leadingIcon = { Icon(Icons.Outlined.Delete, null) },
                            onClick = { moreOpen = false; onDelete() })
                    }
                }
            }
        },
    )
}

// ------------------------------------------------------------------ Gaveta lateral

@Composable
private fun DrawerContent(
    st: UiState,
    onNew: () -> Unit,
    onOpen: (String) -> Unit,
    onProject: (Project) -> Unit,
    onEditProject: (Project) -> Unit,
    onNewProject: () -> Unit,
    onRename: (Conversation) -> Unit,
    onDelete: (Conversation) -> Unit,
    onPin: (Conversation) -> Unit,
    onSettings: () -> Unit,
    onImages: () -> Unit,
    onVideos: () -> Unit,
    onLaptop: () -> Unit,
    onLoadRemote: () -> Unit,
    onOpenRemote: (pt.rui.chatlocal.net.RemoteChat) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }
    val list = remember(st.conversations, query) {
        if (query.isBlank()) st.conversations
        else st.conversations.filter { c ->
            c.title.contains(query, true) || c.messages.any { it.content.contains(query, true) }
        }
    }
    ModalDrawerSheet(
        drawerContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        modifier = Modifier.width(310.dp),
    ) {
        Column(Modifier.fillMaxHeight().statusBarsPadding()) {
            Text(
                "Chat Local",
                style = MaterialTheme.typography.titleLarge.copy(fontFamily = FontFamily.Serif),
                modifier = Modifier.padding(start = 20.dp, top = 16.dp, bottom = 8.dp),
            )
            NavigationDrawerItem(
                label = { Text("Nova conversa") },
                icon = { Icon(Icons.Outlined.AddComment, null) },
                selected = false,
                onClick = onNew,
                modifier = Modifier.padding(horizontal = 8.dp),
            )
            NavigationDrawerItem(
                label = { Text("Imagens") },
                icon = { Icon(Icons.Outlined.Image, null) },
                selected = false,
                onClick = onImages,
                modifier = Modifier.padding(horizontal = 8.dp),
            )
            NavigationDrawerItem(
                label = { Text("Vídeos") },
                icon = { Icon(Icons.Filled.PlayArrow, null) },
                selected = false,
                onClick = onVideos,
                modifier = Modifier.padding(horizontal = 8.dp),
            )
            NavigationDrawerItem(
                label = { Text("Portátil") },
                icon = { Icon(Icons.Outlined.Computer, null) },
                selected = false,
                onClick = onLaptop,
                modifier = Modifier.padding(horizontal = 8.dp),
            )
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Procurar conversas") },
                leadingIcon = { Icon(Icons.Filled.Search, null) },
                singleLine = true,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            )

            LazyColumn(Modifier.weight(1f)) {
                item {
                    Row(
                        Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, top = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        SectionLabel("Projetos", Modifier.weight(1f))
                        IconButton(onClick = onNewProject) { Icon(Icons.Filled.Add, contentDescription = "Novo projeto") }
                    }
                }
                if (st.projects.isEmpty()) {
                    item {
                        Text(
                            "Cria um projeto com instruções e ficheiros fixos (ex.: Cockpit, apps Android).",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
                        )
                    }
                }
                items(st.projects, key = { "p" + it.id }) { p ->
                    NavigationDrawerItem(
                        label = { Text(p.name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        icon = { Icon(Icons.Outlined.Folder, null) },
                        badge = {
                            IconButton(onClick = { onEditProject(p) }, modifier = Modifier.size(32.dp)) {
                                Icon(Icons.Outlined.Edit, contentDescription = "Editar projeto", modifier = Modifier.size(18.dp))
                            }
                        },
                        selected = st.activeProject?.id == p.id && st.current == null,
                        onClick = { onProject(p) },
                        modifier = Modifier.padding(horizontal = 8.dp),
                    )
                }
                item { SectionLabel("Recentes", Modifier.padding(start = 20.dp, top = 14.dp, bottom = 4.dp)) }
                if (list.isEmpty()) {
                    item {
                        Text(
                            if (query.isBlank()) "Ainda não há conversas." else "Nada encontrado.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
                        )
                    }
                }
                items(list, key = { it.id }) { c ->
                    ConversationItem(
                        c = c,
                        selected = st.current?.id == c.id,
                        onOpen = { onOpen(c.id) },
                        onRename = { onRename(c) },
                        onDelete = { onDelete(c) },
                        onPin = { onPin(c) },
                    )
                }
                if (st.settings.isConfigured && st.settings.serverType == pt.rui.chatlocal.data.ServerType.OPEN_WEBUI) {
                    item {
                        Row(
                            Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, top = 14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            SectionLabel("No portátil (Open WebUI)", Modifier.weight(1f))
                            if (st.remoteLoading) {
                                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                                Spacer(Modifier.width(12.dp))
                            } else {
                                IconButton(onClick = onLoadRemote) {
                                    Icon(Icons.Filled.Refresh, contentDescription = "Carregar conversas do portátil")
                                }
                            }
                        }
                    }
                    if (st.remoteChats.isEmpty()) {
                        item {
                            Text(
                                "Toca em ↻ para ver as conversas do \"IA Local\" do portátil.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
                            )
                        }
                    }
                    items(st.remoteChats, key = { "r" + it.id }) { r ->
                        NavigationDrawerItem(
                            label = { Text(r.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                            icon = { Icon(Icons.Outlined.Computer, null, modifier = Modifier.size(18.dp)) },
                            selected = st.current?.remoteId == r.id,
                            onClick = { onOpenRemote(r) },
                            modifier = Modifier.padding(horizontal = 8.dp),
                        )
                    }
                }
            }
            HorizontalDivider()
            NavigationDrawerItem(
                label = { Text("Definições") },
                icon = { Icon(Icons.Outlined.Settings, null) },
                selected = false,
                onClick = onSettings,
                modifier = Modifier.padding(8.dp).navigationBarsPadding(),
            )
        }
    }
}

@Composable
private fun SectionLabel(text: String, modifier: Modifier = Modifier) {
    Text(
        text,
        style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier,
    )
}

@Composable
private fun ConversationItem(
    c: Conversation,
    selected: Boolean,
    onOpen: () -> Unit,
    onRename: () -> Unit,
    onDelete: () -> Unit,
    onPin: () -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    Box(Modifier.padding(horizontal = 8.dp)) {
        NavigationDrawerItem(
            label = { Text(c.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
            icon = if (c.pinned) ({ Icon(Icons.Filled.PushPin, null, modifier = Modifier.size(16.dp)) }) else null,
            badge = {
                IconButton(onClick = { menu = true }, modifier = Modifier.size(32.dp)) {
                    Icon(Icons.Filled.MoreHoriz, contentDescription = "Opções", modifier = Modifier.size(18.dp))
                }
            },
            selected = selected,
            onClick = onOpen,
        )
        Box(Modifier.align(Alignment.TopEnd)) {
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                DropdownMenuItem(text = { Text(if (c.pinned) "Desafixar" else "Fixar") },
                    leadingIcon = { Icon(Icons.Outlined.PushPin, null) }, onClick = { menu = false; onPin() })
                DropdownMenuItem(text = { Text("Renomear") },
                    leadingIcon = { Icon(Icons.Outlined.Edit, null) }, onClick = { menu = false; onRename() })
                DropdownMenuItem(text = { Text("Eliminar") },
                    leadingIcon = { Icon(Icons.Outlined.Delete, null) }, onClick = { menu = false; onDelete() })
            }
        }
    }
}

// ------------------------------------------------------------------ Ecra vazio

@Composable
private fun EmptyState(
    st: UiState,
    openSettings: () -> Unit,
    onRetry: () -> Unit,
    onWake: () -> Unit,
    onSuggestion: (String) -> Unit,
    onScan: () -> Unit,
) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        if (st.temporary) {
            Icon(Icons.Outlined.VisibilityOff, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(40.dp))
            Spacer(Modifier.height(14.dp))
            Text(
                "Conversa temporária",
                style = MaterialTheme.typography.headlineSmall.copy(fontFamily = FontFamily.Serif),
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                "Não fica no histórico nem é guardada no telemóvel.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
        } else {
            Icon(Icons.Filled.AutoAwesome, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(40.dp))
            Spacer(Modifier.height(14.dp))
            Text(
                st.activeProject?.let { "Nova conversa em ${it.name}" } ?: "Como posso ajudar hoje?",
                style = MaterialTheme.typography.headlineSmall.copy(fontFamily = FontFamily.Serif),
                textAlign = TextAlign.Center,
            )
        }
        Spacer(Modifier.height(20.dp))
        when {
            !st.settings.isConfigured && !st.settings.hasCloud -> Surface(
                onClick = openSettings,
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.primary.copy(alpha = 0.10f),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.5f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Outlined.Settings, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(28.dp))
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text("Falta a configuração inicial", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Toca aqui para abrir as Definições e ligar a app ao teu portátil (podes ler o código QR do script).",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.primary)
                }
            }
            st.modelsError != null -> InfoCard(
                "Não consegui ligar ao portátil:\n${st.modelsError}\n\nConfirma que o portátil está ligado e com o \"IA Local\" a correr. Se correste o instalador, usa \"Reparar IA Local\" no portátil. Fora de casa, ativa o Tailscale no telemóvel.",
                "Tentar de novo", onRetry,
                "Acordar portátil", onWake,
            )
            else -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                SUGESTOES.forEach { s ->
                    Surface(
                        onClick = { onSuggestion(s) },
                        shape = RoundedCornerShape(12.dp),
                        color = MaterialTheme.colorScheme.surfaceContainer,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(s, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(14.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun InfoCard(text: String, action: String, onClick: () -> Unit, action2: String? = null, onClick2: (() -> Unit)? = null) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = MaterialTheme.colorScheme.surfaceContainer,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
    ) {
        Column(Modifier.padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(text, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
            Spacer(Modifier.height(12.dp))
            Button(onClick = onClick) { Text(action) }
            if (action2 != null && onClick2 != null) {
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = onClick2) { Text(action2) }
            }
        }
    }
}

// ------------------------------------------------------------------ Mensagens

@Composable
private fun MessageList(
    vm: ChatViewModel,
    st: UiState,
    conv: Conversation,
    onEdit: (String) -> Unit,
    onFollowup: (String) -> Unit,
) {
    val list = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val streaming = st.streamingHere
    val last = conv.messages.lastOrNull()
    // Dois ids iguais na mesma lista fechavam a app
    val msgs = remember(conv.messages) { conv.messages.distinctBy { it.id } }
    val lastLen = (last?.content?.length ?: 0) + (last?.thinking?.length ?: 0)

    LaunchedEffect(conv.id, conv.messages.size) {
        if (conv.messages.isNotEmpty()) list.scrollToItem(msgs.lastIndex, Int.MAX_VALUE / 2)
    }
    LaunchedEffect(lastLen) {
        if (streaming && !list.isScrollInProgress && conv.messages.isNotEmpty()) {
            list.scrollToItem(msgs.lastIndex, Int.MAX_VALUE / 2)
        }
    }

    Box(Modifier.fillMaxSize()) {
        LazyColumn(
            state = list,
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            itemsIndexed(msgs, key = { _, m -> m.id }) { i, m ->
                val isLast = i == msgs.lastIndex
                if (m.role == "user") {
                    UserMessage(
                        m,
                        canEdit = !streaming,
                        onEdit = { onEdit(m.id) },
                        onRemember = { vm.addMemory(m.content) },
                    )
                } else {
                    val sources = msgs.getOrNull(i - 1)?.takeIf { it.role == "user" }?.sources.orEmpty()
                    Column {
                    AssistantMessage(
                        m = m,
                        sources = sources,
                        streaming = streaming && isLast,
                        status = if (isLast) st.status else null,
                        work = if (isLast && streaming) st.work else null,
                        canRegenerate = isLast && !streaming,
                        canCloud = isLast && !streaming && st.settings.hasCloud && !m.displayed().model.startsWith(CLOUD_PREFIX),
                        speaking = st.speakingId == m.id,
                        onRegenerate = { vm.regenerate() },
                        onCloud = { vm.retryWithCloud() },
                        onVersion = { d -> vm.showVersion(m.id, d) },
                        onSpeak = { vm.speakMessage(m.id, m.displayed().content) },
                    )
                    if (m.images.isNotEmpty()) ChatImages(vm, m.images)
                    if (m.files.isNotEmpty()) PhoneFileCards(vm, conv.id, m.files)
                    else if (m.toolUses.isNotEmpty()) LaptopFileCards(vm, m.toolUses)
                    if (m.toolUses.any { it.ok && CHANGE_MARK.containsMatchIn(it.result) } || m.files.isNotEmpty()) {
                        var changes by remember { mutableStateOf(false) }
                        TextButton(onClick = { changes = true }) { Text("Ver e anular alterações") }
                        if (changes) LaptopPageDialog(vm, "Alterações", "alteracoes", "c=" + changesFolder(conv)) { changes = false }
                    }
                    }
                }
            }
            val busy = st.laptopBusy
            if (streaming && busy != null) {
                item(key = "ocupado") {
                    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceContainer, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                        Column(Modifier.padding(start = 14.dp, end = 6.dp, top = 10.dp)) {
                            Text("O portátil está a responder a ${busy.second}. A tua pergunta vem a seguir.", style = MaterialTheme.typography.bodyMedium)
                            TextButton(onClick = { vm.stopLaptopJob(busy.first) }, modifier = Modifier.align(Alignment.End)) { Text("Parar esse pedido") }
                        }
                    }
                }
            }
            if (!streaming && conv.followups.isNotEmpty()) {
                item(key = "sugestoes") {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        conv.followups.forEach { q ->
                            Surface(
                                onClick = { onFollowup(q) },
                                shape = RoundedCornerShape(12.dp),
                                color = MaterialTheme.colorScheme.surfaceContainer,
                                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                            ) {
                                Row(Modifier.padding(horizontal = 12.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                                    Icon(
                                        Icons.AutoMirrored.Filled.KeyboardArrowRight, null,
                                        tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(18.dp),
                                    )
                                    Spacer(Modifier.width(6.dp))
                                    Text(q, style = MaterialTheme.typography.bodyMedium)
                                }
                            }
                        }
                    }
                }
            }
        }
        if (list.canScrollForward) {
            SmallFloatingActionButton(
                onClick = { scope.launch { list.animateScrollToItem(msgs.lastIndex, Int.MAX_VALUE / 2) } },
                containerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
                modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 8.dp),
            ) { Icon(Icons.Filled.KeyboardArrowDown, contentDescription = "Ir para o fim") }
        }
    }
}

@Composable
private fun UserMessage(m: Message, canEdit: Boolean, onEdit: () -> Unit, onRemember: () -> Unit) {
    val clipboard = LocalClipboardManager.current
    var menu by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        if (m.attachments.isNotEmpty()) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                modifier = Modifier.padding(bottom = 6.dp).horizontalScroll(rememberScrollState()),
            ) {
                m.attachments.forEach { AttachmentPreview(it, onRemove = null) }
            }
        }
        if (m.content.isNotBlank()) {
            Box {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    modifier = Modifier
                        .widthIn(max = 320.dp)
                        .clip(RoundedCornerShape(18.dp))
                        .combinedClickable(onClick = {}, onLongClick = { menu = true }),
                ) {
                    Text(m.content, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp))
                }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Copiar") }, leadingIcon = { Icon(Icons.Outlined.ContentCopy, null) },
                        onClick = { clipboard.setText(AnnotatedString(m.content)); menu = false })
                    if (canEdit) {
                        DropdownMenuItem(text = { Text("Editar e reenviar") }, leadingIcon = { Icon(Icons.Outlined.Edit, null) },
                            onClick = { menu = false; onEdit() })
                    }
                    DropdownMenuItem(text = { Text("Guardar na memória") }, leadingIcon = { Icon(Icons.Outlined.BookmarkAdd, null) },
                        onClick = { menu = false; onRemember() })
                }
            }
        }
        if (m.sources.isNotEmpty()) {
            Text(
                "${m.sources.size} fonte(s) consultada(s)",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 4.dp, end = 6.dp),
            )
        }
    }
}

@Composable
private fun AssistantMessage(
    m: Message,
    sources: List<Source>,
    streaming: Boolean,
    status: String?,
    work: WorkStep? = null,
    canRegenerate: Boolean,
    canCloud: Boolean,
    speaking: Boolean,
    onRegenerate: () -> Unit,
    onCloud: () -> Unit,
    onVersion: (Int) -> Unit,
    onSpeak: () -> Unit,
) {
    val ctx = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val d = m.displayed()
    val (inlineThink, answer) = remember(d.content) { splitThinking(d.content) }
    val thinking = (d.thinking + "\n" + inlineThink).trim()
    var showThink by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxWidth()) {
        if (thinking.isNotEmpty()) {
            Row(
                Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { showThink = !showThink }
                    .padding(vertical = 4.dp, horizontal = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Outlined.Lightbulb, null, modifier = Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.width(6.dp))
                val words = remember(thinking) { thinking.split(Regex("\\s+")).count { it.isNotBlank() } }
                val live = streaming && answer.isBlank()
                val resumo = remember(thinking, live) { thinkingSummary(thinking, live) }
                Text(
                    when {
                        resumo.isNotBlank() && live -> "A raciocinar · $resumo"
                        resumo.isNotBlank() -> "Raciocínio · $resumo"
                        live -> "A raciocinar… $words palavras"
                        else -> "Raciocínio · $words palavras"
                    },
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                Icon(
                    if (showThink) Icons.Filled.KeyboardArrowDown else Icons.AutoMirrored.Filled.KeyboardArrowRight,
                    null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (streaming && answer.isBlank()) {
                LinearProgressIndicator(
                    Modifier.fillMaxWidth().padding(start = 18.dp, end = 8.dp, bottom = 4.dp),
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            AnimatedVisibility(showThink) {
                Text(
                    "(${thinking.split(Regex("\\s+")).count { it.isNotBlank() }} palavras)\n" + thinking,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 18.dp, top = 4.dp, bottom = 8.dp),
                )
            }
        }

        if (m.shown == -1 && m.toolUses.isNotEmpty()) {
            ToolUsesView(m.toolUses)
        }

        work?.let { WorkStages(it) }

        if (answer.isBlank() && streaming) {
            if (thinking.isEmpty() || status != null) {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 6.dp)) {
                    ThinkingOrb(Modifier.size(34.dp))
                    Spacer(Modifier.width(10.dp))
                    ThinkingText(status, drawing = m.model.startsWith("ia_local_media."))
                }
            }
        } else if (d.error) {
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = MaterialTheme.colorScheme.error.copy(alpha = 0.10f),
            ) {
                Text(answer, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(12.dp))
            }
        } else {
            SelectionContainer {
                MarkdownView(answer, RespostaStyle.copy(color = MaterialTheme.colorScheme.onBackground))
            }
        }

        if (streaming && answer.isNotBlank()) ThinkingOrb(Modifier.padding(top = 6.dp).size(22.dp))

        if (sources.isNotEmpty() && !streaming) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                modifier = Modifier.padding(top = 8.dp).horizontalScroll(rememberScrollState()),
            ) {
                sources.forEachIndexed { i, s ->
                    AssistChip(
                        onClick = { openUrl(ctx, s.url) },
                        label = {
                            Text(
                                "${i + 1}  ${domainOf(s.url)}",
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                            )
                        },
                        leadingIcon = { Icon(Icons.Outlined.Language, null, modifier = Modifier.size(16.dp)) },
                    )
                }
            }
        }

        if (!streaming && (answer.isNotBlank() || d.error)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(top = 4.dp).horizontalScroll(rememberScrollState()),
            ) {
                if (m.versions.isNotEmpty()) {
                    IconButton(onClick = { onVersion(-1) }, enabled = m.versionPosition > 1, modifier = Modifier.size(32.dp)) {
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, contentDescription = "Versão anterior", modifier = Modifier.size(18.dp))
                    }
                    Text(
                        "${m.versionPosition}/${m.versionCount}",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    IconButton(onClick = { onVersion(1) }, enabled = m.versionPosition < m.versionCount, modifier = Modifier.size(32.dp)) {
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = "Versão seguinte", modifier = Modifier.size(18.dp))
                    }
                }
                IconButton(onClick = { clipboard.setText(AnnotatedString(pt.rui.chatlocal.data.Media.strip(answer))) }, modifier = Modifier.size(36.dp)) {
                    Icon(Icons.Outlined.ContentCopy, contentDescription = "Copiar", modifier = Modifier.size(18.dp))
                }
                if (!d.error) {
                    IconButton(onClick = onSpeak, modifier = Modifier.size(36.dp)) {
                        Icon(
                            if (speaking) Icons.Filled.Stop else Icons.AutoMirrored.Filled.VolumeUp,
                            contentDescription = if (speaking) "Parar leitura" else "Ler em voz alta",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
                if (canRegenerate) {
                    IconButton(onClick = onRegenerate, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Filled.Refresh, contentDescription = "Gerar de novo", modifier = Modifier.size(18.dp))
                    }
                }
                if (canCloud) {
                    IconButton(onClick = onCloud, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Outlined.Cloud, contentDescription = "Tentar com o modelo da nuvem", modifier = Modifier.size(18.dp))
                    }
                }
                Text(
                    statsText(d),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    modifier = Modifier.padding(start = 6.dp),
                )
            }
        }
    }
}

@Composable
private fun ToolUsesView(uses: List<ToolUse>) {
    var open by remember { mutableStateOf(false) }
    Column(Modifier.padding(bottom = 6.dp)) {
        Row(
            Modifier
                .clip(RoundedCornerShape(8.dp))
                .clickable { open = !open }
                .padding(vertical = 4.dp, horizontal = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(Icons.Outlined.Extension, null, modifier = Modifier.size(16.dp), tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(6.dp))
            Text(
                if (uses.size == 1) "Usou: ${uses[0].name}" else "Usou ${uses.size} conectores",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Icon(
                if (open) Icons.Filled.KeyboardArrowDown else Icons.AutoMirrored.Filled.KeyboardArrowRight,
                null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        AnimatedVisibility(open) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(start = 8.dp, top = 4.dp)) {
                uses.forEach { u ->
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(10.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Icon(
                                    if (u.ok) Icons.Filled.Check else Icons.Filled.Close, null,
                                    tint = if (u.ok) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                                    modifier = Modifier.size(14.dp),
                                )
                                Spacer(Modifier.width(6.dp))
                                Text(u.name, style = MaterialTheme.typography.labelLarge)
                            }
                            if (u.args.length > 2) {
                                Text(u.args, style = MaterialTheme.typography.labelSmall, fontFamily = FontFamily.Monospace,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 3, overflow = TextOverflow.Ellipsis)
                            }
                            Text(u.result, style = MaterialTheme.typography.bodySmall, maxLines = 8, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
        }
    }
}

private fun statsText(m: Alt): String {
    val parts = mutableListOf<String>()
    if (m.model.isNotBlank()) parts += modelLabel(m.model)
    if (m.durationMs > 0 && m.tokens > 0) {
        val secs = m.durationMs / 1000.0
        val tps = m.tokens / secs.coerceAtLeast(0.1)
        val pt = Locale.forLanguageTag("pt-PT")
        // Imagens e videos: os "tokens" eram o tamanho do ficheiro
        if (!m.model.startsWith("ia_local_media.")) parts += (if (m.tokensEstimated) "~" else "") + String.format(pt, "%.1f tok/s", tps)
        parts += String.format(pt, "%.1f s", secs)
    }
    return parts.joinToString(" · ")
}

/** Resultados de ferramentas que mudaram ficheiros: tem "anular" na pagina Alteracoes do portatil. */
private val CHANGE_MARK = Regex("Commit [0-9a-f]{7} feito|^Guardado: |^Ficheiro criado: ")

private fun domainOf(url: String): String =
    runCatching { Uri.parse(url).host?.removePrefix("www.") }.getOrNull() ?: url.take(30)

private fun openUrl(ctx: Context, url: String) {
    try {
        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    } catch (e: ActivityNotFoundException) {
        android.widget.Toast.makeText(ctx, "Não há nenhuma app para abrir o link", android.widget.Toast.LENGTH_SHORT).show()
    }
}

@Composable
private fun AttachmentPreview(a: Attachment, onRemove: (() -> Unit)?) {
    // Miniatura lida fora do ecra: abrir uma foto inteira aqui parava a app ao entrar na conversa
    val bmp = a.base64?.let { b -> pictureBitmap(remember(b) { ChatPicture(a.name, a.mime, b64 = b) }, 192) }
    Box {
        if (bmp != null) {
            Image(
                bitmap = bmp,
                contentDescription = a.name,
                contentScale = ContentScale.Crop,
                modifier = Modifier.size(64.dp).clip(RoundedCornerShape(10.dp)),
            )
        } else {
            Surface(
                shape = RoundedCornerShape(10.dp),
                color = MaterialTheme.colorScheme.surfaceContainer,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.height(64.dp).widthIn(min = 120.dp, max = 180.dp),
            ) {
                Row(Modifier.padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(
                        if (a.mime == "text/html") Icons.Outlined.Language else Icons.AutoMirrored.Outlined.InsertDriveFile,
                        null,
                        modifier = Modifier.size(20.dp),
                    )
                    Spacer(Modifier.width(8.dp))
                    Column {
                        Text(a.name, style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val lines = a.text?.lines()?.size ?: 0
                        Text(
                            if (lines > 1) "$lines linhas" else "${a.text?.length ?: 0} caracteres",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
        if (onRemove != null) {
            Surface(
                onClick = onRemove,
                shape = CircleShape,
                color = MaterialTheme.colorScheme.onBackground.copy(alpha = 0.75f),
                modifier = Modifier.align(Alignment.TopEnd).padding(3.dp).size(20.dp),
            ) {
                Icon(Icons.Filled.Close, contentDescription = "Remover", tint = MaterialTheme.colorScheme.background, modifier = Modifier.padding(3.dp))
            }
        }
    }
}

// ------------------------------------------------------------------ Mensagens a meio da resposta

@Composable
internal fun QueuedMessages(items: List<Queued>, onEdit: (Queued) -> Unit, onRemove: (Queued) -> Unit, onNow: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(start = 16.dp, end = 4.dp, top = 4.dp, bottom = 4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Entra no próximo passo da resposta", style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
                TextButton(onClick = onNow) { Text("Enviar já") }
            }
            items.forEach { q ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        q.text.ifBlank { "${q.attachments.size} anexo(s)" },
                        style = MaterialTheme.typography.bodyMedium,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f).clickable { onEdit(q) },
                    )
                    IconButton(onClick = { onRemove(q) }) { Icon(Icons.Filled.Close, contentDescription = "Tirar da fila") }
                }
            }
        }
    }
}

// ------------------------------------------------------------------ Caixa de escrita

@Composable
private fun Composer(
    vm: ChatViewModel,
    st: UiState,
    input: String,
    onInput: (String) -> Unit,
    onSend: () -> Unit,
    onVoiceMode: () -> Unit,
    onGitHub: () -> Unit,
    onImage: () -> Unit,
    onMontage: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val ctx = LocalContext.current
    var attachMenu by remember { mutableStateOf(false) }
    var optionsMenu by remember { mutableStateOf(false) }
    var promptsMenu by remember { mutableStateOf(false) }
    var linkDialog by remember { mutableStateOf(false) }
    var photoUri by rememberSaveable { mutableStateOf<Uri?>(null) }
    val s = st.settings

    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(3)) { uris ->
        uris.take(3).forEach(vm::addImage)   // o editor junta até 3 fotos
    }
    val pickFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let(vm::addTextFile)
    }
    val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val u = photoUri
        if (ok && u != null) vm.addImage(u)
    }
    val speech = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        val txt = r.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
        if (!txt.isNullOrBlank()) onInput(if (input.isBlank()) txt else "$input $txt")
    }
    // Ditado pelo portatil (Whisper)
    val scope = rememberCoroutineScope()
    val recorder = remember { DictationRecorder(ctx) }
    var recording by remember { mutableStateOf(false) }
    var transcribing by remember { mutableStateOf(false) }
    val currentInput by rememberUpdatedState(input)
    fun startWhisper() {
        runCatching { recorder.start(); recording = true }.onFailure { vm.toast("Não consegui gravar: ${it.message}") }
    }
    fun stopWhisper() {
        recording = false
        val audio = recorder.stop() ?: return
        transcribing = true
        scope.launch {
            vm.transcribe(audio)
                .onSuccess { t -> if (t.isNotBlank()) onInput(if (currentInput.isBlank()) t else "$currentInput $t") }
                .onFailure { vm.toast("Ditado: ${it.message}") }
            transcribing = false
        }
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) startWhisper() else vm.toast("Sem autorização para o microfone")
    }

    // Atalho "/" para prompts guardados
    val slashQuery = if (input.startsWith("/") && !input.contains('\n')) input.drop(1).trim() else null
    val slashMatches = if (slashQuery == null) emptyList() else st.prompts.filter {
        slashQuery.isEmpty() || it.title.contains(slashQuery, true)
    }.take(5)

    Surface(
        color = MaterialTheme.colorScheme.background,
        modifier = modifier.fillMaxWidth(),
    ) {
        Surface(
            shape = RoundedCornerShape(24.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline),
            shadowElevation = 2.dp,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
        ) {
            Column(Modifier.padding(horizontal = 6.dp, vertical = 6.dp)) {
                if (slashMatches.isNotEmpty()) {
                    Column(Modifier.padding(horizontal = 8.dp, vertical = 4.dp)) {
                        slashMatches.forEach { p ->
                            Row(
                                Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(8.dp))
                                    .clickable { onInput(p.text) }
                                    .padding(horizontal = 8.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(Icons.Outlined.Bookmarks, null, modifier = Modifier.size(16.dp), tint = MaterialTheme.colorScheme.primary)
                                Spacer(Modifier.width(8.dp))
                                Text(p.title, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                    HorizontalDivider()
                }
                if (st.attachments.isNotEmpty() || st.addingAttachment) {
                    LazyRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        items(st.attachments) { a -> AttachmentPreview(a, onRemove = { vm.removeAttachment(a) }) }
                        if (st.addingAttachment) {
                            item { CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) }
                        }
                    }
                }
                // Opcoes ativas (como no Claude)
                val chips = buildList {
                    if (s.webSearch) add("web")
                    if (s.style != ResponseStyle.NORMAL) add("style")
                    if (!s.thinking) add("think")
                    if (s.connectorsEnabled) add("tools")
                    if (s.connectorsEnabled && !s.confirmActions) add("auto")
                }
                if (chips.isNotEmpty()) {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.padding(horizontal = 8.dp).horizontalScroll(rememberScrollState()),
                    ) {
                        chips.forEach { c ->
                            when (c) {
                                "web" -> OptionChip("Pesquisa web", Icons.Outlined.Language) { vm.updateSettings { it.copy(webSearch = false) } }
                                "style" -> OptionChip(s.style.label, Icons.Outlined.Style) { vm.updateSettings { it.copy(style = ResponseStyle.NORMAL) } }
                                "think" -> OptionChip("Rápido", Icons.Outlined.Bolt) { vm.updateSettings { it.copy(thinking = true) } }
                                "tools" -> OptionChip("Conectores", Icons.Outlined.Extension) { vm.updateSettings { it.copy(connectorsEnabled = false) } }
                                "auto" -> OptionChip("Ações automáticas", Icons.Outlined.Bolt) { vm.updateSettings { it.copy(confirmActions = true) } }
                            }
                        }
                    }
                }
                TextField(
                    value = input,
                    onValueChange = onInput,
                    placeholder = { Text(if (st.streamingHere) "Acrescenta ou corrige, sem parar…" else if (st.current == null) "Como posso ajudar?  (/ para prompts)" else "Responder…") },
                    maxLines = 7,
                    textStyle = MaterialTheme.typography.bodyLarge,
                    colors = TextFieldDefaults.colors(
                        focusedContainerColor = Color.Transparent,
                        unfocusedContainerColor = Color.Transparent,
                        disabledContainerColor = Color.Transparent,
                        focusedIndicatorColor = Color.Transparent,
                        unfocusedIndicatorColor = Color.Transparent,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    // Anexos
                    Box {
                        IconButton(onClick = { attachMenu = true }) { Icon(Icons.Filled.Add, contentDescription = "Anexar") }
                        DropdownMenu(expanded = attachMenu, onDismissRequest = { attachMenu = false }) {
                            DropdownMenuItem(
                                text = { Text("Tirar foto") },
                                leadingIcon = { Icon(Icons.Outlined.PhotoCamera, null) },
                                onClick = {
                                    attachMenu = false
                                    try {
                                        val u = vm.newPhotoUri()
                                        photoUri = u
                                        takePhoto.launch(u)
                                    } catch (e: Exception) {
                                        vm.toast("Não foi possível abrir a câmara")
                                    }
                                },
                            )
                            DropdownMenuItem(
                                text = { Text("Fotos ou capturas (até 3)") },
                                leadingIcon = { Icon(Icons.Outlined.Image, null) },
                                onClick = {
                                    attachMenu = false
                                    pickImage.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                                },
                            )
                            DropdownMenuItem(
                                text = { Text("Ficheiro de código / texto") },
                                leadingIcon = { Icon(Icons.Outlined.AttachFile, null) },
                                onClick = { attachMenu = false; pickFile.launch(arrayOf("*/*")) },
                            )
                            DropdownMenuItem(
                                text = { Text("Do GitHub (ficheiro ou erro)") },
                                leadingIcon = { Icon(Icons.Outlined.Code, null) },
                                onClick = { attachMenu = false; onGitHub() },
                            )
                            DropdownMenuItem(
                                text = { Text("Gerar imagem") },
                                leadingIcon = { Icon(Icons.Outlined.Brush, null) },
                                onClick = { attachMenu = false; onImage() },
                            )
                            DropdownMenuItem(
                                text = { Text("Montagem de fotografias") },
                                leadingIcon = { Icon(Icons.Outlined.GridView, null) },
                                onClick = { attachMenu = false; onMontage() },
                            )
                            DropdownMenuItem(
                                text = { Text("Página web (link)") },
                                leadingIcon = { Icon(Icons.Outlined.Link, null) },
                                onClick = { attachMenu = false; linkDialog = true },
                            )
                            DropdownMenuItem(
                                text = { Text("Prompts guardados") },
                                leadingIcon = { Icon(Icons.Outlined.Bookmarks, null) },
                                onClick = { attachMenu = false; promptsMenu = true },
                            )
                        }
                        DropdownMenu(expanded = promptsMenu, onDismissRequest = { promptsMenu = false }) {
                            if (st.prompts.isEmpty()) {
                                DropdownMenuItem(text = { Text("Ainda não tens prompts. Cria-os nas Definições.") }, onClick = { promptsMenu = false })
                            }
                            st.prompts.forEach { p ->
                                DropdownMenuItem(text = { Text(p.title) }, onClick = { promptsMenu = false; onInput(p.text) })
                            }
                        }
                    }
                    // Opcoes: pesquisa web, raciocinio, estilo
                    Box {
                        IconButton(onClick = { optionsMenu = true }) { Icon(Icons.Filled.Tune, contentDescription = "Opções") }
                        DropdownMenu(expanded = optionsMenu, onDismissRequest = { optionsMenu = false }) {
                            DropdownMenuItem(
                                text = { Text("Pesquisa na web") },
                                leadingIcon = { Icon(Icons.Outlined.Language, null) },
                                trailingIcon = { Switch(checked = s.webSearch, onCheckedChange = null) },
                                onClick = { vm.updateSettings { it.copy(webSearch = !it.webSearch) } },
                            )
                            DropdownMenuItem(
                                text = { Text("Conectores") },
                                leadingIcon = { Icon(Icons.Outlined.Extension, null) },
                                trailingIcon = { Switch(checked = s.connectorsEnabled, onCheckedChange = null) },
                                onClick = { vm.updateSettings { it.copy(connectorsEnabled = !it.connectorsEnabled) } },
                            )
                            if (s.connectorsEnabled) {
                                st.connectors.forEach { c ->
                                    DropdownMenuItem(
                                        text = { Text(c.name, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                                        leadingIcon = { Spacer(Modifier.size(24.dp)) },
                                        trailingIcon = { Checkbox(checked = c.enabled, onCheckedChange = null) },
                                        onClick = { vm.toggleConnector(c.id) },
                                    )
                                }
                            }
                            if (s.connectorsEnabled) {
                                DropdownMenuItem(
                                    text = { Text("Aceitar ações automaticamente") },
                                    leadingIcon = { Icon(Icons.Outlined.Bolt, null) },
                                    trailingIcon = { Switch(checked = !s.confirmActions, onCheckedChange = null) },
                                    onClick = { vm.updateSettings { it.copy(confirmActions = !it.confirmActions) } },
                                )
                            }
                            DropdownMenuItem(
                                text = { Text("Raciocínio alargado") },
                                leadingIcon = { Icon(Icons.Outlined.Psychology, null) },
                                trailingIcon = { Switch(checked = s.thinking, onCheckedChange = null) },
                                onClick = { vm.updateSettings { it.copy(thinking = !it.thinking) } },
                            )
                            HorizontalDivider()
                            Text(
                                "Estilo de resposta",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                            )
                            ResponseStyle.entries.forEach { style ->
                                DropdownMenuItem(
                                    text = { Text(style.label) },
                                    leadingIcon = {
                                        if (style == s.style) Icon(Icons.Filled.Check, null, tint = MaterialTheme.colorScheme.primary)
                                        else Spacer(Modifier.size(24.dp))
                                    },
                                    onClick = { vm.updateSettings { it.copy(style = style) }; optionsMenu = false },
                                )
                            }
                            HorizontalDivider()
                            Text(
                                "Perfil",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                            )
                            pt.rui.chatlocal.data.Profile.entries.forEach { pr ->
                                DropdownMenuItem(
                                    text = { Text(pr.label) },
                                    leadingIcon = {
                                        if (pr == s.profile) Icon(Icons.Filled.Check, null, tint = MaterialTheme.colorScheme.primary)
                                        else Spacer(Modifier.size(24.dp))
                                    },
                                    onClick = { vm.updateSettings { it.copy(profile = pr) }; optionsMenu = false },
                                )
                            }
                        }
                    }
                    IconButton(onClick = {
                        when {
                            !s.whisperDictation -> startDictation(ctx) { speech.launch(it) }
                            recording -> stopWhisper()
                            transcribing -> Unit
                            androidx.core.content.ContextCompat.checkSelfPermission(ctx, android.Manifest.permission.RECORD_AUDIO) ==
                                android.content.pm.PackageManager.PERMISSION_GRANTED -> startWhisper()
                            else -> micPermission.launch(android.Manifest.permission.RECORD_AUDIO)
                        }
                    }) {
                        when {
                            transcribing -> CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                            recording -> Icon(Icons.Filled.Stop, contentDescription = "Parar o ditado", tint = MaterialTheme.colorScheme.error)
                            else -> Icon(Icons.Outlined.Mic, contentDescription = "Ditar")
                        }
                    }
                    Spacer(Modifier.weight(1f))
                    val canSend = input.isNotBlank() || st.attachments.isNotEmpty()
                    if (st.streamingHere && canSend) {
                        FilledIconButton(
                            onClick = onSend,
                            colors = IconButtonDefaults.filledIconButtonColors(containerColor = MaterialTheme.colorScheme.primary),
                        ) { Icon(Icons.Filled.ArrowUpward, contentDescription = "Enviar a meio da resposta") }
                    }
                    when {
                        st.streaming -> FilledIconButton(
                            onClick = vm::stop,
                            colors = IconButtonDefaults.filledIconButtonColors(containerColor = MaterialTheme.colorScheme.onBackground),
                        ) { Icon(Icons.Filled.Stop, contentDescription = "Parar", tint = MaterialTheme.colorScheme.background) }
                        canSend -> FilledIconButton(
                            onClick = onSend,
                            colors = IconButtonDefaults.filledIconButtonColors(containerColor = MaterialTheme.colorScheme.primary),
                        ) { Icon(Icons.Filled.ArrowUpward, contentDescription = "Enviar") }
                        else -> FilledIconButton(
                            onClick = onVoiceMode,
                            colors = IconButtonDefaults.filledIconButtonColors(containerColor = MaterialTheme.colorScheme.primary),
                        ) { Icon(Icons.Filled.GraphicEq, contentDescription = "Modo de voz") }
                    }
                }
            }
        }
    }

    if (linkDialog) {
        TextInputDialog(
            title = "Ler página web",
            initial = "https://",
            confirmLabel = "Ler",
            onDismiss = { linkDialog = false },
            onConfirm = { vm.addLink(it); linkDialog = false },
        )
    }
}

@Composable
private fun OptionChip(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onRemove: () -> Unit) {
    InputChip(
        selected = true,
        onClick = onRemove,
        label = { Text(label, style = MaterialTheme.typography.labelMedium) },
        leadingIcon = { Icon(icon, null, modifier = Modifier.size(16.dp)) },
        trailingIcon = { Icon(Icons.Filled.Close, contentDescription = "Desligar", modifier = Modifier.size(14.dp)) },
    )
}

private fun startDictation(ctx: Context, launch: (Intent) -> Unit) {
    val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-PT")
        putExtra(RecognizerIntent.EXTRA_PROMPT, "Fala agora…")
    }
    try {
        launch(intent)
    } catch (e: ActivityNotFoundException) {
        android.widget.Toast.makeText(ctx, "Reconhecimento de voz não disponível neste telemóvel", android.widget.Toast.LENGTH_SHORT).show()
    }
}

/** Partilha o ficheiro inteiro (anexo), e nao o texto linha a linha. */
private fun shareFile(ctx: Context, name: String, text: String) {
    try {
        val dir = java.io.File(ctx.cacheDir, "partilha").apply { mkdirs() }
        val f = java.io.File(dir, name)
        f.writeText(text, Charsets.UTF_8)
        val uri = androidx.core.content.FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", f)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/octet-stream"
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = android.content.ClipData.newRawUri(name, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        ctx.startActivity(Intent.createChooser(send, "Partilhar ficheiro"))
    } catch (e: Exception) {
        android.widget.Toast.makeText(ctx, "Não foi possível partilhar o ficheiro", android.widget.Toast.LENGTH_SHORT).show()
    }
}

private fun shareText(ctx: Context, title: String, text: String) {
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_SUBJECT, title)
        putExtra(Intent.EXTRA_TEXT, text)
    }
    ctx.startActivity(Intent.createChooser(send, "Partilhar conversa"))
}

private fun safeFileName(title: String): String =
    title.replace(Regex("[\\\\/:*?\"<>|]"), "").trim().take(40).ifBlank { "conversa" }

// ------------------------------------------------------------------ Dialogos

@Composable
fun TextInputDialog(
    title: String,
    initial: String,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
    confirmLabel: String = "Guardar",
) {
    var v by remember { mutableStateOf(initial) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { OutlinedTextField(value = v, onValueChange = { v = it }, singleLine = true, modifier = Modifier.fillMaxWidth()) },
        confirmButton = { TextButton(onClick = { onConfirm(v) }) { Text(confirmLabel) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}

@Composable
private fun ProjectDialog(
    vm: ChatViewModel,
    project: Project,
    isNew: Boolean,
    onDismiss: () -> Unit,
    onSave: (Project) -> Unit,
    onDelete: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf(project.name) }
    var instr by remember { mutableStateOf(project.instructions) }
    var files by remember { mutableStateOf(project.files) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) scope.launch { vm.readProjectFile(uri)?.let { f -> files = files + f } }
    }
    val totalChars = files.sumOf { it.text.length } + instr.length

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isNew) "Novo projeto" else "Editar projeto") },
        text = {
            Column(
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.verticalScroll(rememberScrollState()),
            ) {
                OutlinedTextField(
                    value = name, onValueChange = { name = it },
                    label = { Text("Nome") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = instr, onValueChange = { instr = it },
                    label = { Text("Instruções e contexto") },
                    placeholder = { Text("Ex.: App Android em Kotlin/Compose, compilada no GitHub Actions. Responde sempre com o ficheiro completo alterado.") },
                    minLines = 4, maxLines = 8,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text("Ficheiros de conhecimento", style = MaterialTheme.typography.titleSmall)
                if (files.isEmpty()) {
                    Text(
                        "Os ficheiros que juntares aqui são enviados ao modelo em todas as conversas deste projeto.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                files.forEach { f ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.AutoMirrored.Outlined.InsertDriveFile, null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Column(Modifier.weight(1f)) {
                            Text(f.name, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text("${f.text.lines().size} linhas", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        IconButton(onClick = { files = files - f }) {
                            Icon(Icons.Outlined.Delete, contentDescription = "Remover", modifier = Modifier.size(18.dp))
                        }
                    }
                }
                TextButton(onClick = { pick.launch(arrayOf("*/*")) }) {
                    Icon(Icons.Filled.Add, null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Adicionar ficheiro")
                }
                if (totalChars > 60_000) {
                    Text(
                        "Atenção: este projeto tem muito texto (~${totalChars / 4000} mil tokens). Pode ultrapassar a memória do modelo (32 mil tokens) e deixar as respostas lentas.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                if (!isNew) {
                    TextButton(onClick = onDelete) {
                        Text("Eliminar projeto", color = MaterialTheme.colorScheme.error)
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = name.isNotBlank(),
                onClick = { onSave(project.copy(name = name.trim(), instructions = instr.trim(), files = files)) },
            ) { Text("Guardar") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}


/** Resumo curto do raciocinio para o cabecalho: enquanto pensa, a ideia mais recente; no fim, a primeira ideia. */
private fun thinkingSummary(raw: String, live: Boolean): String {
    val limpo = raw.replace(Regex("[*#`>_]+"), " ")
    val partes = limpo.split(Regex("(?<=[.!?:])\\s+|\\n+"))
        .map { it.trim() }
        .filter { it.length >= 12 }
    if (partes.isEmpty()) return ""
    var frase = if (live) partes.last() else partes.first()
    frase = frase.replace(Regex("^(?i)(ok(ay)?|hmm+|bem|certo|vamos ver|let me|well)[,.!]?\\s+"), "").trim()
    frase = frase.replace(Regex("\\s+"), " ").trimEnd('.', ':', ',', ' ')
    if (frase.length < 8) return ""
    return if (frase.length > 90) frase.take(90).trimEnd() + "…" else frase
}
