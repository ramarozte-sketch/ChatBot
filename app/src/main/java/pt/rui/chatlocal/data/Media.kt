package pt.rui.chatlocal.data

import android.util.Base64
import java.io.File
import java.security.MessageDigest

/**
 * Imagens e videos que vem dentro do texto das respostas (2 a 3 MB cada um). Ficam em ficheiros e no texto fica so uma
 * referencia: `![alt](midia:abc.png)`. Com tudo na memoria, a app chegava aos 400 MB e o Android fechava-a.
 */
object Media {
    @Volatile var dir: File? = null
    private const val REF = "](midia:"
    private const val DATA = "](data:image/"
    val LINE = Regex("^!\\[([^\\]]*)]\\(midia:([a-f0-9]{24}\\.[a-z]{3,4})\\)$")
    private val REFS = Regex("]\\(midia:([a-f0-9]{24}\\.[a-z]{3,4})\\)")

    fun has(t: String): Boolean = t.contains(REF) || t.contains(DATA)
    fun mime(name: String): String = when (name.substringAfterLast('.')) { "png" -> "image/png"; "webp" -> "image/webp"; "gif" -> "image/gif"; else -> "image/jpeg" }
    fun file(name: String): File? = dir?.let { File(it, name) }?.takeIf { it.isFile }
    fun names(t: String): List<String> = if (t.contains(REF)) REFS.findAll(t).map { it.groupValues[1] }.toList() else emptyList()

    /** Passa as imagens do texto para ficheiros. Le e escreve no disco: chamar fora do fio do ecra. */
    fun store(t: String): String {
        val d = dir ?: return t
        if (!t.contains(DATA)) return t
        val out = StringBuilder()
        var from = 0
        while (true) {
            val i = t.indexOf(DATA, from)
            if (i < 0) break
            val end = t.indexOf(')', i)
            val comma = t.indexOf(";base64,", i)
            if (end < 0) break
            val name = if (comma in 0 until end) runCatching { save(d, t.substring(i + 7, comma), t.substring(comma + 8, end)) }.getOrNull() else null
            out.append(t, from, i)
            if (name == null) out.append(t, i, end + 1) else out.append(REF).append(name).append(')')
            from = end + 1
        }
        return out.append(t, from, t.length).toString()
    }

    private fun save(d: File, mime: String, b64: String): String? {
        val bytes = Base64.decode(b64, Base64.NO_WRAP)
        // So se o texto voltar a ficar exatamente igual: a sincronizacao compara-o com o do portatil
        if (bytes.size < 200 || Base64.encodeToString(bytes, Base64.NO_WRAP) != b64) return null
        val ext = when (mime) { "image/png" -> "png"; "image/jpeg" -> "jpg"; "image/webp" -> "webp"; "image/gif" -> "gif"; else -> return null }
        val name = MessageDigest.getInstance("SHA-1").digest(bytes).take(12).joinToString("") { "%02x".format(it) } + "." + ext
        val f = File(d, name)
        if (f.length() != bytes.size.toLong()) {
            d.mkdirs()
            val tmp = File(d, "$name.${System.nanoTime()}.tmp")
            tmp.writeBytes(bytes)
            if (!tmp.renameTo(f)) { tmp.delete(); return null }
        }
        return name
    }

    /** O texto com as imagens la dentro outra vez, como o portatil o guarda. */
    fun expand(t: String): String = if (!t.contains(REF)) t else REFS.replace(t) { m ->
        val f = file(m.groupValues[1])
        if (f == null) m.value else "](data:${mime(f.name)};base64,${Base64.encodeToString(f.readBytes(), Base64.NO_WRAP)})"
    }

    /** Sem as imagens: para copiar, partilhar ou mandar a um modelo de texto. */
    fun strip(t: String): String = if (!has(t)) t else
        t.lines().joinToString("\n") { l -> if (has(l)) l.substringBefore("![") + "(imagem)" else l }

    fun of(m: Message): List<String> = names(m.content) + m.versions.flatMap { names(it.content) }

    fun store(m: Message): Message {
        val c = store(m.content)
        val v = if (m.versions.any { it.content.contains(DATA) }) m.versions.map { it.copy(content = store(it.content)) } else m.versions
        return if (c === m.content && v === m.versions) m else m.copy(content = c, versions = v)
    }
}
