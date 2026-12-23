package pt.rui.chatlocal.ui

import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.drawable.AnimatedImageDrawable
import android.os.Build
import android.util.Base64
import android.widget.ImageView
import androidx.compose.foundation.Image
import androidx.compose.runtime.produceState
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.nio.ByteBuffer
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.height
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Save
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.LinkInteractionListener
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/** Acoes dos blocos de codigo (pre-visualizar e guardar), fornecidas pelo ecra de chat. */
class CodeActions(
    val preview: (code: String, lang: String) -> Unit,
    val save: (code: String, lang: String) -> Unit,
    val share: (code: String, lang: String) -> Unit = { _, _ -> },
)

val LocalCodeActions = staticCompositionLocalOf<CodeActions?> { null }

/** Blocos de codigo com este numero de linhas (ou mais) aparecem como cartao de ficheiro, nao linha a linha. */
const val FILE_CARD_MIN_LINES = 12

/** Bloco de Markdown: texto normal, codigo ou tabela. */
sealed class MdBlock {
    data class Code(val lang: String, val code: String, val complete: Boolean = true) : MdBlock()
    data class Text(val text: String) : MdBlock()
    data class Table(val text: String) : MdBlock()
    /** Imagem ou video (webp animado) embutido como ![alt](data:image/...;base64,...), vindo das funcoes do Open WebUI. */
    data class Media(val alt: String, val mime: String, val b64: String, val complete: Boolean, val file: java.io.File? = null) : MdBlock()
}

private val MEDIA_RE = Regex("^!\\[([^\\]]*)]\\(data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\\r\\n]*)(\\)?)$")

/** Textos grandes ja separados (ate ~8 MB): voltar ao chat ou deslizar para tras nao repete o trabalho. */
private val parsed = object : android.util.LruCache<String, List<MdBlock>>(8_000_000) { override fun sizeOf(key: String, value: List<MdBlock>) = key.length }
private val split = object : android.util.LruCache<String, Pair<String, String>>(8_000_000) { override fun sizeOf(key: String, value: Pair<String, String>) = key.length }

/** Pouca memoria: volta a calcular-se quando for preciso. */
fun clearTextCache() { parsed.evictAll(); split.evictAll() }

fun parseBlocks(md: String): List<MdBlock> =
    if (md.length < 2000) parseNow(md) else parsed.get(md) ?: parseNow(md).also { parsed.put(md, it) }

private fun parseNow(md: String): List<MdBlock> {
    val out = mutableListOf<MdBlock>()
    val buf = StringBuilder()
    var inCode = false
    var lang = ""
    val code = StringBuilder()
    val table = StringBuilder()

    fun flushText() {
        if (buf.isNotBlank()) out.add(MdBlock.Text(buf.toString().trimEnd('\n')))
        buf.clear()
    }
    fun flushTable() {
        if (table.isNotBlank()) out.add(MdBlock.Table(table.toString().trimEnd('\n')))
        table.clear()
    }

    for (line in md.split('\n')) {
        val t = line.trimStart()
        if (t.startsWith("```")) {
            if (!inCode) {
                flushText(); flushTable()
                inCode = true
                lang = t.removePrefix("```").trim()
            } else {
                out.add(MdBlock.Code(lang, code.toString().trimEnd('\n')))
                code.clear(); inCode = false; lang = ""
            }
            continue
        }
        if (inCode) { code.append(line).append('\n'); continue }
        if (t.startsWith("![") && t.contains("](midia:")) {
            val m = pt.rui.chatlocal.data.Media.LINE.find(t.trimEnd())
            if (m != null) {
                flushText(); flushTable()
                val f = pt.rui.chatlocal.data.Media.file(m.groupValues[2])
                if (f == null) buf.append("*(imagem que já não está no telemóvel)*\n")
                else out.add(MdBlock.Media(m.groupValues[1], pt.rui.chatlocal.data.Media.mime(f.name), "", true, f))
                continue
            }
        }
        if (t.startsWith("![") && t.contains("](data:image/")) {
            val m = MEDIA_RE.find(t.trimEnd())
            if (m != null) {
                flushText(); flushTable()
                out.add(MdBlock.Media(m.groupValues[1], m.groupValues[2], m.groupValues[3], m.groupValues[4] == ")"))
                continue
            }
        }
        if (t.startsWith("|")) { flushText(); table.append(t).append('\n'); continue }
        flushTable()
        buf.append(line).append('\n')
    }
    if (inCode) out.add(MdBlock.Code(lang, code.toString().trimEnd('\n'), complete = false)) // ainda a chegar
    flushTable(); flushText()
    return out
}

private val DETAILS_RE = Regex("<details[^>]*type=\"reasoning\"[^>]*>([\\s\\S]*?)(</details>|\$)")
private val SUMMARY_RE = Regex("<summary>[\\s\\S]*?</summary>")

/** Separa o raciocinio (<think>...</think> ou <details type="reasoning">) do texto da resposta. */
fun splitThinking(content: String): Pair<String, String> =
    if (content.length < 2000) splitNow(content) else split.get(content) ?: splitNow(content).also { split.put(content, it) }

private fun splitNow(content: String): Pair<String, String> {
    var text = content
    val think = StringBuilder()
    DETAILS_RE.find(text)?.let { m ->
        think.append(m.groupValues[1].replace(SUMMARY_RE, "").trim())
        text = text.removeRange(m.range)
    }
    val start = text.indexOf("<think>")
    if (start >= 0) {
        val end = text.indexOf("</think>", start)
        if (end < 0) {
            think.append(text.substring(start + 7))
            text = text.substring(0, start)
        } else {
            think.append(text.substring(start + 7, end))
            text = text.substring(0, start) + text.substring(end + 8)
        }
    }
    return think.toString().trim() to text.trim()
}

/** Texto limpo para ler em voz alta (sem codigo nem simbolos de Markdown). */
fun speakable(md: String): String {
    var t = splitThinking(md).second
    t = t.replace(Regex("!\\[[^\\]]*]\\((data|midia):[^)]*\\)"), "")
    t = t.replace(Regex("```[\\s\\S]*?(```|$)"), " (segue código no ecrã.) ")
    t = t.replace(Regex("\\[([^\\]]+)]\\([^)]*\\)"), "\$1")
    t = t.replace(Regex("https?://\\S+"), "")
    t = t.replace(Regex("\\[\\d+]"), "")
    t = t.replace(Regex("[#*_`>|~]+"), " ")
    t = t.replace(Regex("(?m)^\\s*[-•]\\s+"), "")
    return t.replace(Regex("[ \\t]+"), " ").trim()
}

fun isPreviewable(lang: String, code: String): Boolean {
    val l = lang.lowercase()
    val c = code.trimStart()
    return l in setOf("html", "htm", "xhtml", "svg") ||
        c.startsWith("<!DOCTYPE html", true) || c.startsWith("<html", true) || c.startsWith("<svg", true)
}

fun extensionFor(lang: String): String = when (lang.lowercase()) {
    "kotlin", "kt" -> "kt"
    "java" -> "java"
    "javascript", "js" -> "js"
    "typescript", "ts" -> "ts"
    "html", "htm" -> "html"
    "css" -> "css"
    "json" -> "json"
    "xml" -> "xml"
    "python", "py" -> "py"
    "yaml", "yml" -> "yml"
    "bash", "sh", "shell" -> "sh"
    "powershell", "ps1" -> "ps1"
    "svg" -> "svg"
    "markdown", "md" -> "md"
    "sql" -> "sql"
    "gradle", "kts" -> "kts"
    else -> "txt"
}

fun inlineMd(text: String, codeBg: Color, link: Color): AnnotatedString = buildAnnotatedString {
    var i = 0
    while (i < text.length) {
        val c = text[i]
        when {
            text.startsWith("**", i) -> {
                val end = text.indexOf("**", i + 2)
                if (end > i + 2) {
                    withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(inlineMd(text.substring(i + 2, end), codeBg, link)) }
                    i = end + 2
                } else { append("**"); i += 2 }
            }
            c == '`' -> {
                val end = text.indexOf('`', i + 1)
                if (end > i) {
                    withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBg, fontSize = 14.sp)) {
                        append(" " + text.substring(i + 1, end) + " ")
                    }
                    i = end + 1
                } else { append(c); i++ }
            }
            (c == '*' || c == '_') && i + 1 < text.length && text[i + 1] != ' ' &&
                (i == 0 || !text[i - 1].isLetterOrDigit()) -> {
                val end = text.indexOf(c, i + 1)
                if (end > i + 1) {
                    withStyle(SpanStyle(fontStyle = FontStyle.Italic)) { append(inlineMd(text.substring(i + 1, end), codeBg, link)) }
                    i = end + 1
                } else { append(c); i++ }
            }
            c == '[' -> {
                val mid = text.indexOf("](", i)
                val end = if (mid > 0) text.indexOf(')', mid) else -1
                if (mid > i && end > mid) {
                    val alvo = text.substring(mid + 2, end).trim()
                    val rotulo = text.substring(i + 1, mid)
                    if (alvo.startsWith("http://") || alvo.startsWith("https://")) {
                        withLink(LinkAnnotation.Url(alvo, TextLinkStyles(SpanStyle(color = link, textDecoration = TextDecoration.Underline)),
                            LinkInteractionListener { a -> LaptopLinks.open((a as LinkAnnotation.Url).url) })) { append(rotulo) }
                    } else {
                        withStyle(SpanStyle(color = link, textDecoration = TextDecoration.Underline)) { append(rotulo) }
                    }
                    i = end + 1
                } else { append(c); i++ }
            }
            else -> { append(c); i++ }
        }
    }
}

// ------------------------------------------------------------------ Realce de sintaxe

private val KEYWORDS = hashSetOf(
    "fun", "val", "var", "class", "object", "interface", "if", "else", "when", "for", "while", "do", "return",
    "import", "package", "private", "public", "protected", "internal", "override", "suspend", "data", "enum",
    "sealed", "const", "null", "true", "false", "this", "super", "new", "function", "let", "async", "await",
    "try", "catch", "finally", "throw", "throws", "def", "self", "None", "True", "False", "in", "is", "as",
    "static", "void", "lambda", "from", "yield", "break", "continue", "switch", "case", "default", "export",
    "extends", "implements", "typeof", "instanceof", "then", "fi", "elif", "not", "and", "or", "with", "pass",
    "struct", "impl", "pub", "mut", "use", "match", "fn", "abstract", "open", "lateinit", "companion", "init",
    "echo", "function", "param", "foreach", "elseif", "global", "nonlocal", "assert", "del", "raise", "except",
)

private val HASH_LANGS = setOf(
    "python", "py", "sh", "bash", "shell", "zsh", "yaml", "yml", "toml", "ini", "powershell", "ps1",
    "ruby", "rb", "r", "dockerfile", "conf", "properties", "makefile",
)

private const val C_COMMENT = """//[^\n]*|/\*[\s\S]*?\*/|<!--[\s\S]*?-->"""
private const val STRINGS = """"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`[^`]*`"""
private const val REST = """|(</?[A-Za-z][\w-]*)|(\b\d+(?:\.\d+)?\b)|(\b[A-Za-z_][A-Za-z0-9_]*\b)"""

private val RE_C = Regex("($C_COMMENT)|($STRINGS)$REST")
private val RE_HASH = Regex("(#[^\\n]*|$C_COMMENT)|($STRINGS)$REST")

fun highlightCode(code: String, lang: String, dark: Boolean): AnnotatedString {
    if (code.length > 30_000) return AnnotatedString(code)
    val comment = if (dark) Color(0xFF8B8A84) else Color(0xFF8A877E)
    val string = if (dark) Color(0xFF98C379) else Color(0xFF2E7D32)
    val tag = if (dark) Color(0xFF61AFEF) else Color(0xFF1565C0)
    val number = if (dark) Color(0xFFD19A66) else Color(0xFFB35C00)
    val keyword = if (dark) Color(0xFFC678DD) else Color(0xFF8E3FB0)
    val re = if (lang.lowercase() in HASH_LANGS) RE_HASH else RE_C
    return buildAnnotatedString {
        var last = 0
        for (m in re.findAll(code)) {
            if (m.range.first > last) append(code.substring(last, m.range.first))
            val style = when {
                m.groups[1] != null -> SpanStyle(color = comment, fontStyle = FontStyle.Italic)
                m.groups[2] != null -> SpanStyle(color = string)
                m.groups[3] != null -> SpanStyle(color = tag)
                m.groups[4] != null -> SpanStyle(color = number)
                m.value in KEYWORDS -> SpanStyle(color = keyword, fontWeight = FontWeight.SemiBold)
                else -> null
            }
            if (style != null) {
                withStyle(style) { append(m.value) }
            } else {
                append(m.value)
            }
            last = m.range.last + 1
        }
        if (last < code.length) append(code.substring(last))
    }
}

// ------------------------------------------------------------------ Componentes

@Composable
fun MarkdownView(md: String, style: TextStyle, modifier: Modifier = Modifier) {
    val blocks = remember(md) { parseBlocks(md) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        blocks.forEach { b ->
            when (b) {
                is MdBlock.Code ->
                    if (b.code.lines().size >= FILE_CARD_MIN_LINES || !b.complete) FileCard(b.lang, b.code, b.complete)
                    else CodeBlock(b.lang, b.code)
                is MdBlock.Table -> TableBlock(b.text)
                is MdBlock.Media -> MediaBlock(b.alt, b.mime, b.b64, b.complete, b.file)
                is MdBlock.Text -> TextBlock(b.text, style)
            }
        }
    }
}

@Composable
private fun MediaBlock(alt: String, mime: String, b64: String, complete: Boolean, file: java.io.File? = null) {
    if (!complete) {
        Text(
            if (mime.contains("webp")) "A receber o vídeo…" else "A receber a imagem…",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        return
    }
    val shape = RoundedCornerShape(12.dp)
    if (mime.contains("webp") && Build.VERSION.SDK_INT >= 28) {
        val video by produceState<android.graphics.drawable.Drawable?>(null, b64, file) {
            value = withContext(Dispatchers.Default) { runCatching { ImageDecoder.decodeDrawable(if (file != null) ImageDecoder.createSource(file) else ImageDecoder.createSource(ByteBuffer.wrap(Base64.decode(b64, Base64.DEFAULT)))) }.getOrNull() }
        }
        val d = video ?: return
        AndroidView(
            factory = { ctx ->
                ImageView(ctx).apply {
                    adjustViewBounds = true
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    setImageDrawable(d)
                    (d as? AnimatedImageDrawable)?.apply { repeatCount = AnimatedImageDrawable.REPEAT_INFINITE; start() }
                }
            },
            modifier = Modifier.fillMaxWidth().clip(shape),
        )
    } else {
        val picture = remember(b64, file) { ChatPicture(alt.ifBlank { "Imagem" }, mime, b64 = b64.ifEmpty { null }, file = file) }
        val bmp = pictureBitmap(picture, 1280)
        var aberta by remember { mutableStateOf(false) }
        // O tamanho esta no inicio do ficheiro: reserva-se logo o espaco, para a conversa abrir mesmo no fim
        val ratio = remember(b64, file) {
            runCatching {
                if (file != null) return@runCatching BitmapFactory.Options().apply { inJustDecodeBounds = true; BitmapFactory.decodeFile(file.path, this) }.let { if (it.outWidth > 0 && it.outHeight > 0) it.outWidth.toFloat() / it.outHeight else null }
                val head = Base64.decode(b64.take(64_000).filterNot { it == '\n' || it == '\r' }.let { it.take(it.length / 4 * 4) }, Base64.DEFAULT)
                val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(head, 0, head.size, o)
                if (o.outWidth > 0 && o.outHeight > 0) o.outWidth.toFloat() / o.outHeight else null
            }.getOrNull()
        }
        val space = if (ratio != null) Modifier.fillMaxWidth().aspectRatio(ratio) else Modifier.fillMaxWidth()
        if (bmp != null) Image(bmp, alt, space.clip(shape).clickable { aberta = true }, contentScale = ContentScale.FillWidth)
        else if (ratio != null) Spacer(space.clip(shape).background(MaterialTheme.colorScheme.surfaceVariant))
        if (aberta) PictureViewer(picture) { aberta = false }
    }
}

@Composable
private fun TextBlock(text: String, style: TextStyle) {
    val codeBg = MaterialTheme.colorScheme.surfaceVariant
    val link = MaterialTheme.colorScheme.primary
    val paragraphs = text.split(Regex("\n\\s*\n"))
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        paragraphs.forEach { p ->
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                p.split('\n').filter { it.isNotBlank() }.forEach { raw ->
                    val line = raw.trimEnd()
                    val t = line.trimStart()
                    val indent = (line.length - t.length).coerceAtMost(8) / 2
                    when {
                        t.startsWith("### ") -> Text(inlineMd(t.drop(4), codeBg, link), style = style.copy(fontWeight = FontWeight.SemiBold, fontSize = 17.sp, fontFamily = FontFamily.Default))
                        t.startsWith("## ") -> Text(inlineMd(t.drop(3), codeBg, link), style = style.copy(fontWeight = FontWeight.SemiBold, fontSize = 19.sp, fontFamily = FontFamily.Default))
                        t.startsWith("# ") -> Text(inlineMd(t.drop(2), codeBg, link), style = style.copy(fontWeight = FontWeight.Bold, fontSize = 21.sp, fontFamily = FontFamily.Default))
                        t == "---" || t == "***" -> HorizontalDivider(Modifier.padding(vertical = 4.dp))
                        t.startsWith("> ") -> Row {
                            Spacer(Modifier.size(3.dp, 22.dp).background(MaterialTheme.colorScheme.outline))
                            Text(inlineMd(t.drop(2), codeBg, link), style = style.copy(fontStyle = FontStyle.Italic), modifier = Modifier.padding(start = 10.dp))
                        }
                        t.startsWith("- ") || t.startsWith("* ") || t.startsWith("+ ") -> Row(Modifier.padding(start = (indent * 14).dp)) {
                            Text("•", style = style, modifier = Modifier.width(18.dp))
                            Text(inlineMd(t.drop(2), codeBg, link), style = style)
                        }
                        Regex("^\\d+[.)] ").containsMatchIn(t) -> {
                            val num = t.substringBefore(' ')
                            Row(Modifier.padding(start = (indent * 14).dp)) {
                                Text(num, style = style, modifier = Modifier.width(26.dp))
                                Text(inlineMd(t.substringAfter(' '), codeBg, link), style = style)
                            }
                        }
                        else -> Text(inlineMd(line, codeBg, link), style = style)
                    }
                }
            }
        }
    }
}

/**
 * Ficheiro gerado pelo modelo: mostra um cartao com o ficheiro inteiro (guardar / partilhar),
 * em vez de ir escrevendo o codigo linha a linha no ecra.
 */
@Composable
fun FileCard(lang: String, code: String, complete: Boolean) {
    val actions = LocalCodeActions.current
    var showCode by remember { mutableStateOf(false) }
    val name = "codigo.${extensionFor(lang)}"
    val lines = remember(code) { if (code.isEmpty()) 0 else code.count { it == '\n' } + 1 }
    val kb = remember(code) { (code.toByteArray(Charsets.UTF_8).size / 1024.0) }
    val sizeText = String.format(java.util.Locale("pt", "PT"), "%.1f KB", kb)

    Surface(
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Description, null, modifier = Modifier.size(28.dp), tint = MaterialTheme.colorScheme.primary)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                    Text(
                        if (complete) "Pronto · $lines linhas · $sizeText"
                        else "A gerar… $lines linhas",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (!complete) {
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(Modifier.fillMaxWidth())
            } else if (actions != null) {
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { actions.save(code, lang) }) {
                        Icon(Icons.Outlined.Save, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Guardar")
                    }
                    TextButton(onClick = { actions.share(code, lang) }) {
                        Icon(Icons.Outlined.Share, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Partilhar")
                    }
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = { showCode = !showCode }) {
                        Icon(Icons.Outlined.Code, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text(if (showCode) "Ocultar" else "Ver código")
                    }
                }
            }
            AnimatedVisibility(showCode && complete) {
                Column {
                    Spacer(Modifier.height(8.dp))
                    CodeBlock(lang, code)
                }
            }
        }
    }
}

@Composable
fun CodeBlock(lang: String, code: String) {
    val clipboard = LocalClipboardManager.current
    val actions = LocalCodeActions.current
    var copied by remember { mutableStateOf(false) }
    LaunchedEffect(copied) { if (copied) { delay(1500); copied = false } }
    val dark = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val highlighted = remember(code, lang, dark) { highlightCode(code, lang, dark) }
    val previewable = remember(code, lang) { isPreviewable(lang, code) }

    Surface(
        shape = RoundedCornerShape(10.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column {
            Row(
                Modifier
                    .fillMaxWidth()
                    .background(MaterialTheme.colorScheme.surfaceVariant)
                    .padding(start = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    lang.ifBlank { "código" },
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                if (actions != null && previewable) {
                    IconButton(onClick = { actions.preview(code, lang) }, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Filled.PlayArrow, contentDescription = "Pré-visualizar", modifier = Modifier.size(20.dp))
                    }
                }
                if (actions != null) {
                    IconButton(onClick = { actions.save(code, lang) }, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Outlined.Save, contentDescription = "Guardar ficheiro", modifier = Modifier.size(18.dp))
                    }
                }
                TextButton(onClick = { clipboard.setText(AnnotatedString(code)); copied = true }) {
                    Icon(
                        if (copied) Icons.Filled.Check else Icons.Outlined.ContentCopy,
                        contentDescription = null,
                        modifier = Modifier.size(16.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(if (copied) "Copiado" else "Copiar", style = MaterialTheme.typography.labelMedium)
                }
            }
            Text(
                highlighted,
                fontFamily = FontFamily.Monospace,
                fontSize = 13.sp,
                lineHeight = 19.sp,
                softWrap = false,
                color = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier
                    .horizontalScroll(rememberScrollState())
                    .padding(12.dp),
            )
        }
    }
}

@Composable
private fun TableBlock(text: String) {
    // Tabelas mostradas como texto alinhado, com deslocamento horizontal
    val rows = text.lines().filter { it.isNotBlank() && !Regex("^\\|?\\s*:?-{2,}").containsMatchIn(it.trim()) }
        .map { r -> r.trim().trim('|').split('|').map { it.trim() } }
    if (rows.isEmpty()) return
    val cols = rows.maxOf { it.size }
    val widths = (0 until cols).map { c -> rows.maxOf { it.getOrNull(c)?.length ?: 0 } }
    val rendered = rows.mapIndexed { i, r ->
        val line = (0 until cols).joinToString("  │  ") { c -> (r.getOrNull(c) ?: "").padEnd(widths[c]) }
        if (i == 0) line + "\n" + widths.joinToString("──┼──") { "─".repeat(it) } else line
    }.joinToString("\n")
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(
            rendered,
            fontFamily = FontFamily.Monospace,
            fontSize = 13.sp,
            softWrap = false,
            modifier = Modifier.horizontalScroll(rememberScrollState()).padding(12.dp),
        )
    }
}


/** Links das respostas: os que apontam para o portatil (localhost:8765) abrem no endereco do portatil que a app esta a usar. */
object LaptopLinks {
    @Volatile var activeBase: String = ""
    @Volatile var context: android.content.Context? = null

    fun resolve(url: String): String {
        val m = Regex("^https?://(localhost|127\\.0\\.0\\.1):8765(/.*)?$").matchEntire(url) ?: return url
        val host = runCatching { android.net.Uri.parse(activeBase).host }.getOrNull().orEmpty()
        if (host.isBlank() || host == "localhost" || host == "127.0.0.1") return url
        return "http://$host:8765" + m.groupValues[2]
    }

    fun open(url: String) {
        val ctx = context ?: return
        runCatching {
            ctx.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(resolve(url))).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}
