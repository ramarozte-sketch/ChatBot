@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package pt.rui.chatlocal.ui

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.outlined.AddComment
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.runtime.collectAsState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.outlined.AutoFixHigh
import androidx.compose.material.icons.outlined.ZoomOutMap
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import java.io.ByteArrayOutputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pt.rui.chatlocal.data.GeneratedImage
import pt.rui.chatlocal.data.ImageEngine

private data class ImgFormat(val label: String, val w: Int, val h: Int)
private data class ImgStyle(val label: String, val suffix: String)

private val FORMATS = listOf(
    ImgFormat("Quadrado 1:1", 1024, 1024),
    ImgFormat("YouTube 16:9", 1344, 768),
    ImgFormat("TikTok 9:16", 768, 1344),
    ImgFormat("Retrato 3:4", 896, 1152),
    ImgFormat("Paisagem 4:3", 1152, 896),
)

private val STYLES = listOf(
    ImgStyle("Nenhum", ""),
    ImgStyle("Animação infantil", "cute children's cartoon illustration, soft pastel colors, friendly rounded characters, clean lines, warm and cheerful"),
    ImgStyle("Animação 3D", "3D animated movie style, soft studio lighting, expressive characters, highly detailed render"),
    ImgStyle("Miniatura YouTube", "eye-catching YouTube thumbnail, vibrant saturated colors, high contrast, bold dramatic composition, sharp focus"),
    ImgStyle("Videojogo", "cinematic video game screenshot style, open world city, dramatic lighting, highly detailed"),
    ImgStyle("Ícone de app", "app icon, single centered symbol, flat design, rounded square background, simple bold shapes, no text"),
    ImgStyle("Ilustração plana", "flat vector illustration, simple shapes, bold colors, minimal, clean background"),
    ImgStyle("Realista", "photorealistic, natural lighting, highly detailed, 35mm photograph"),
    ImgStyle("Aguarela", "watercolor painting, soft textures, gentle color washes"),
    ImgStyle("Pixel art", "pixel art, 16-bit retro video game style"),
)

@Composable
fun ImagesScreen(vm: ChatViewModel, st: UiState, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    var upload by remember { mutableStateOf<Pair<String, ByteArray>?>(null) }
    var uploadInstr by rememberSaveable { mutableStateOf("") }
    var uploadStrength by remember { mutableStateOf(0.55f) }
    var videoPrompt by rememberSaveable { mutableStateOf("") }
    val pickUpload = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) upload = readScaledImage(ctx, uri)
            ?: run { vm.toast("Não foi possível ler a imagem"); null }
    }
    var prompt by rememberSaveable { mutableStateOf(st.imagePrompt) }
    var formatIdx by rememberSaveable { mutableStateOf(0) }
    var styleIdx by rememberSaveable { mutableStateOf(0) }
    var enhancing by remember { mutableStateOf(false) }
    var viewing by remember { mutableStateOf<GeneratedImage?>(null) }
    val engine = st.settings.imageEngine

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Imagens") },
                navigationIcon = {
                    IconButton(onClick = { vm.setImagePrompt(prompt); onBack() }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            contentPadding = PaddingValues(16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            modifier = Modifier.padding(pad).fillMaxSize().imePadding(),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedTextField(
                        value = prompt,
                        onValueChange = { prompt = it },
                        label = { Text("O que queres na imagem?") },
                        placeholder = { Text("Ex.: uma caturra a ensinar matemática a crianças numa sala de aula colorida") },
                        minLines = 3,
                        maxLines = 6,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedButton(
                            enabled = prompt.isNotBlank() && !enhancing && !st.imageBusy,
                            onClick = {
                                enhancing = true
                                scope.launch {
                                    vm.enhanceImagePrompt(prompt)
                                        .onSuccess { prompt = it }
                                        .onFailure { vm.toast("Não foi possível melhorar: ${it.message}") }
                                    enhancing = false
                                }
                            },
                        ) {
                            if (enhancing) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                            else Icon(Icons.Filled.AutoAwesome, null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(8.dp))
                            Text("Melhorar com IA")
                        }
                        Text(
                            "Escreve em português; a IA traduz e detalha.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                        )
                    }

                    Text("Formato", style = MaterialTheme.typography.titleSmall)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FORMATS.forEachIndexed { i, f ->
                            FilterChip(selected = formatIdx == i, onClick = { formatIdx = i }, label = { Text(f.label) })
                        }
                    }
                    Text("Estilo", style = MaterialTheme.typography.titleSmall)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        STYLES.forEachIndexed { i, s ->
                            FilterChip(selected = styleIdx == i, onClick = { styleIdx = i }, label = { Text(s.label) })
                        }
                    }
                    Text("Onde gerar", style = MaterialTheme.typography.titleSmall)
                    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                        SegmentedButton(
                            selected = engine == ImageEngine.LOCAL,
                            onClick = { vm.updateSettings { it.copy(imageEngine = ImageEngine.LOCAL) } },
                            shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
                        ) { Text("Portátil") }
                        SegmentedButton(
                            selected = engine == ImageEngine.CLOUD,
                            onClick = { vm.updateSettings { it.copy(imageEngine = ImageEngine.CLOUD) } },
                            shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
                        ) { Text("Nuvem grátis") }
                    }
                    if (engine == ImageEngine.LOCAL) {
                        var ckpts by remember { mutableStateOf<List<String>>(emptyList()) }
                        LaunchedEffect(Unit) { ckpts = vm.comfyCheckpoints().getOrDefault(emptyList()) }
                        if (ckpts.size > 1) {
                            Text("Modelo de imagem", style = MaterialTheme.typography.titleSmall)
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                val atual = st.settings.imageCheckpoint.ifBlank { ckpts.firstOrNull { it.contains("dreamshaper", true) } ?: ckpts.first() }
                                ckpts.forEach { c ->
                                    val nome = when {
                                        c.contains("realvis", true) -> "Fotorrealista (RealVis)"
                                        c.contains("dreamshaper", true) -> "Criativo (DreamShaper)"
                                        else -> c.substringBeforeLast('.').take(28)
                                    }
                                    FilterChip(
                                        selected = c == atual,
                                        onClick = { vm.updateSettings { it.copy(imageCheckpoint = c) } },
                                        label = { Text(nome) },
                                    )
                                }
                            }
                        }
                    }
                    Text(
                        if (engine == ImageEngine.LOCAL)
                            "ComfyUI no portátil: grátis e privado, cerca de 20–60 s. O modelo de texto é pausado enquanto gera."
                        else
                            "Pollinations: sem conta, mas com limites (até 768×768 px, uma imagem a cada ~45 s, pequeno logótipo).",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )

                    // Gerar um video curto (Wan 2.2 5B, no portatil)
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("Gerar um vídeo curto", style = MaterialTheme.typography.titleSmall)
                            Text(
                                "Wan 2.2 no portátil: cerca de 3 segundos, 640×352. Demora vários minutos e fica na galeria, em Imagens › Chat Local.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            OutlinedTextField(
                                value = videoPrompt,
                                onValueChange = { videoPrompt = it },
                                label = { Text("Descreve o vídeo") },
                                placeholder = { Text("Ex.: uma caturra a saltar entre flores ao sol") },
                                minLines = 2,
                                maxLines = 4,
                                modifier = Modifier.fillMaxWidth(),
                            )
                            Button(
                                enabled = videoPrompt.isNotBlank() && !st.imageBusy && engine == ImageEngine.LOCAL,
                                onClick = { vm.generateVideo(videoPrompt) },
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) { Text("Gerar vídeo") }
                            if (engine != ImageEngine.LOCAL) {
                                Text(
                                    "Disponível só com o gerador «Portátil» selecionado.",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }

                    // Transformar uma imagem tua (ficheiro do telemovel)
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("Transformar uma imagem tua", style = MaterialTheme.typography.titleSmall)
                            Text(
                                "Escolhe uma foto ou imagem do telemóvel e diz o que queres mudar. Usa o portátil (ComfyUI).",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            OutlinedButton(
                                enabled = !st.imageBusy,
                                onClick = { pickUpload.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                            ) {
                                Icon(Icons.Outlined.AutoFixHigh, null, modifier = Modifier.size(16.dp))
                                Spacer(Modifier.width(8.dp))
                                Text(upload?.first ?: "Escolher imagem")
                            }
                            if (upload != null) {
                                OutlinedTextField(
                                    value = uploadInstr,
                                    onValueChange = { uploadInstr = it },
                                    label = { Text("O que queres mudar?") },
                                    placeholder = { Text("Ex.: transforma em pintura a aguarela") },
                                    minLines = 2,
                                    maxLines = 4,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                Text("Intensidade da mudança: ${(uploadStrength * 100).toInt()}%", style = MaterialTheme.typography.bodySmall)
                                Slider(value = uploadStrength, onValueChange = { uploadStrength = it }, valueRange = 0.2f..0.9f)
                                Button(
                                    enabled = uploadInstr.isNotBlank() && !st.imageBusy,
                                    onClick = {
                                        upload?.let { (name, bytes) -> vm.transformUpload(bytes, name, uploadInstr, uploadStrength) }
                                    },
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier.fillMaxWidth(),
                                ) { Text("Transformar imagem") }
                            }
                        }
                    }

                    Button(
                        enabled = prompt.isNotBlank() && !st.imageBusy,
                        onClick = {
                            val f = FORMATS[formatIdx]
                            vm.setImagePrompt(prompt)
                            vm.generateImage(prompt, STYLES[styleIdx].suffix, f.w, f.h, engine)
                        },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                    ) {
                        if (st.imageBusy) {
                            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                            Spacer(Modifier.width(10.dp))
                            Text(st.imageStatus ?: "A gerar…")
                        } else {
                            Text("Gerar imagem")
                        }
                    }
                    st.imageError?.let { e ->
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = MaterialTheme.colorScheme.error.copy(alpha = 0.10f),
                            onClick = vm::clearImageError,
                        ) {
                            Text(e, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(12.dp))
                        }
                    }
                    if (st.images.isNotEmpty()) {
                        Text("Galeria", style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                    }
                }
            }
            items(st.images, key = { it.id }) { img ->
                Thumb(vm, img, onClick = { viewing = img })
            }
        }
    }

    viewing?.let { img ->
        ImageViewer(
            vm = vm,
            img = img,
            onClose = { viewing = null },
            onVariation = {
                viewing = null
                prompt = img.prompt
                vm.generateImage(img.prompt, STYLES[styleIdx].suffix, img.width, img.height, engine)
            },
            onUseInChat = { vm.useImageInChat(img); viewing = null; onBack() },
        )
    }
}

@Composable
private fun Thumb(vm: ChatViewModel, img: GeneratedImage, onClick: () -> Unit) {
    val bmp by produceBitmap(vm, img, 400)
    Box(
        Modifier
            .fillMaxWidth()
            .aspectRatio(if (img.height > 0) img.width.toFloat() / img.height else 1f)
            .clip(RoundedCornerShape(10.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .clickable(onClick = onClick),
    ) {
        bmp?.let {
            Image(bitmap = it, contentDescription = img.prompt, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        }
    }
}

@Composable
private fun produceBitmap(vm: ChatViewModel, img: GeneratedImage, maxSide: Int) =
    androidx.compose.runtime.produceState<androidx.compose.ui.graphics.ImageBitmap?>(null, img.id, maxSide) {
        value = withContext(Dispatchers.IO) {
            runCatching {
                val f = vm.imageFile(img)
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeFile(f.path, bounds)
                var sample = 1
                while (bounds.outWidth / (sample * 2) >= maxSide || bounds.outHeight / (sample * 2) >= maxSide) sample *= 2
                BitmapFactory.decodeFile(f.path, BitmapFactory.Options().apply { inSampleSize = sample })?.asImageBitmap()
            }.getOrNull()
        }
    }

/** Imagens geradas numa resposta do chat (toca para abrir). */
@Composable
fun ChatImages(vm: ChatViewModel, files: List<String>) {
    val all = vm.ui.collectAsState().value.images
    val imgs = files.mapNotNull { f -> all.firstOrNull { it.file == f } }
    if (imgs.isEmpty()) return
    var viewing by remember { mutableStateOf<GeneratedImage?>(null) }
    Row(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.padding(vertical = 6.dp).horizontalScroll(rememberScrollState()),
    ) {
        imgs.forEach { img ->
            val bmp by produceBitmap(vm, img, 768)
            Box(
                Modifier
                    .size(if (imgs.size == 1) 260.dp else 180.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(MaterialTheme.colorScheme.surfaceVariant)
                    .clickable { viewing = img },
                contentAlignment = Alignment.Center,
            ) {
                val b = bmp
                if (b != null) Image(bitmap = b, contentDescription = img.prompt, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                else CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
            }
        }
    }
    viewing?.let { img ->
        ImageViewer(
            vm = vm, img = img,
            onClose = { viewing = null },
            onVariation = { viewing = null; vm.generateImage(img.prompt, "", img.width, img.height, vm.ui.value.settings.imageEngine) },
            onUseInChat = { vm.useImageInChat(img); viewing = null },
        )
    }
}

@Composable
private fun ImageViewer(
    vm: ChatViewModel,
    img: GeneratedImage,
    onClose: () -> Unit,
    onVariation: () -> Unit,
    onUseInChat: () -> Unit,
) {
    val ctx = LocalContext.current
    val bmp by produceBitmap(vm, img, 2048)
    var confirmDelete by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf(false) }
    val busy = vm.ui.collectAsState().value.imageBusy
    val status = vm.ui.collectAsState().value.imageStatus
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(color = Color(0xFF111111), modifier = Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "${img.width}×${img.height} · ${img.engine}",
                        color = Color.White.copy(alpha = 0.7f),
                        style = MaterialTheme.typography.labelLarge,
                        modifier = Modifier.weight(1f).padding(start = 8.dp),
                    )
                    IconButton(onClick = onClose) { Icon(Icons.Filled.Close, contentDescription = "Fechar", tint = Color.White) }
                }
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    val b = bmp
                    if (b != null) {
                        Image(bitmap = b, contentDescription = img.prompt, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                    } else {
                        CircularProgressIndicator()
                    }
                }
                if (busy) {
                    Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                        Spacer(Modifier.width(8.dp))
                        Text(status ?: "A trabalhar…", color = Color.White, style = MaterialTheme.typography.bodySmall)
                    }
                }
                Text(
                    img.prompt,
                    color = Color.White.copy(alpha = 0.8f),
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                    modifier = Modifier.fillMaxWidth().padding(12.dp),
                ) {
                    ViewerButton("Galeria", Icons.Outlined.Download) { vm.saveImageToGallery(img) }
                    ViewerButton("Partilhar", Icons.Outlined.Share) {
                        val uri = vm.shareUri(img)
                        val send = Intent(Intent.ACTION_SEND).apply {
                            type = if (img.file.endsWith(".png")) "image/png" else "image/jpeg"
                            putExtra(Intent.EXTRA_STREAM, uri)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        ctx.startActivity(Intent.createChooser(send, "Partilhar imagem"))
                    }
                    ViewerButton("Usar no chat", Icons.Outlined.AddComment, onUseInChat)
                    ViewerButton("Variação", Icons.Filled.Refresh, onVariation)
                    ViewerButton("Editar", Icons.Outlined.AutoFixHigh) { editing = true }
                    ViewerButton("Aumentar 2×", Icons.Outlined.ZoomOutMap) { vm.upscaleImage(img) }
                    ViewerButton("Apagar", Icons.Outlined.Delete) { confirmDelete = true }
                }
            }
        }
    }
    if (editing) {
        var instr by remember { mutableStateOf("") }
        var strength by remember { mutableStateOf(0.55f) }
        AlertDialog(
            onDismissRequest = { editing = false },
            title = { Text("Editar imagem") },
            text = {
                Column {
                    OutlinedTextField(
                        value = instr, onValueChange = { instr = it },
                        label = { Text("O que mudar?") },
                        placeholder = { Text("ex.: ao pôr do sol, estilo aguarela, com neve") },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(10.dp))
                    Text("Intensidade da mudança: ${(strength * 100).toInt()}%", style = MaterialTheme.typography.bodySmall)
                    Slider(value = strength, onValueChange = { strength = it }, valueRange = 0.2f..0.9f)
                    Text(
                        "Baixa mantém a imagem quase igual; alta muda mais. Corre no portátil (ComfyUI).",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            },
            confirmButton = {
                TextButton(enabled = instr.isNotBlank(), onClick = { vm.editImage(img, instr, strength); editing = false }) { Text("Editar") }
            },
            dismissButton = { TextButton(onClick = { editing = false }) { Text("Cancelar") } },
        )
    }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Apagar imagem?") },
            confirmButton = {
                TextButton(onClick = { vm.deleteImage(img); confirmDelete = false; onClose() }) {
                    Text("Apagar", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun ViewerButton(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, border = BorderStroke(1.dp, Color.White.copy(alpha = 0.4f))) {
        Icon(icon, null, tint = Color.White, modifier = Modifier.size(16.dp))
        Spacer(Modifier.width(6.dp))
        Text(label, color = Color.White)
    }
}

/** Le uma imagem do telemovel, reduz para no maximo 1536 px e devolve JPEG (nome + bytes). */
private fun readScaledImage(ctx: Context, uri: Uri): Pair<String, ByteArray>? {
    return try {
        val cr = ctx.contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        var sample = 1
        val maxSide = 1536
        while (bounds.outWidth / (sample * 2) >= maxSide || bounds.outHeight / (sample * 2) >= maxSide) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val decoded: Bitmap = cr.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) } ?: return null
        val scale = maxSide.toFloat() / maxOf(decoded.width, decoded.height)
        val bmp = if (scale < 1f) Bitmap.createScaledBitmap(decoded, (decoded.width * scale).toInt(), (decoded.height * scale).toInt(), true) else decoded
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 90, out)
        val nome = (uri.lastPathSegment ?: "imagem").substringAfterLast('/').substringBeforeLast('.') + ".jpg"
        nome to out.toByteArray()
    } catch (e: Exception) {
        null
    }
}
