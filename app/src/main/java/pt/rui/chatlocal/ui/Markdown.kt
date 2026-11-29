package pt.rui.chatlocal.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.ui.text.SpanStyle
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
)

val LocalCodeActions = staticCompositionLocalOf<CodeActions?> { null }

/** Bloco de Markdown: texto normal, codigo ou tabela. */
sealed class MdBlock {
    data class Code(val lang: String, val code: String) : MdBlock()
    data class Text(val text: String) : MdBlock()
    data class Table(val text: String) : MdBlock()
}

fun parseBlocks(md: String): List<MdBlock> {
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
        if (t.startsWith("|")) { flushText(); table.append(t).append('\n'); continue }
        flushTable()
        buf.append(line).append('\n')
    }
    if (inCode) out.add(MdBlock.Code(lang, code.toString().trimEnd('\n'))) // ainda a chegar
    flushTable(); flushText()
    return out
}

private val DETAILS_RE = Regex("<details[^>]*type=\"reasoning\"[^>]*>([\\s\\S]*?)(</details>|\$)")
private val SUMMARY_RE = Regex("<summary>[\\s\\S]*?</summary>")

/** Separa o raciocinio (<think>...</think> ou <details type="reasoning">) do texto da resposta. */
fun splitThinking(content: String): Pair<String, String> {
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
                    withStyle(SpanStyle(color = link, textDecoration = TextDecoration.Underline)) {
                        append(text.substring(i + 1, mid))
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
                is MdBlock.Code -> CodeBlock(b.lang, b.code)
                is MdBlock.Table -> TableBlock(b.text)
                is MdBlock.Text -> TextBlock(b.text, style)
            }
        }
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
