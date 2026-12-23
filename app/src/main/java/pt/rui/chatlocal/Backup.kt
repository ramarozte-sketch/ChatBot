package pt.rui.chatlocal

import android.content.Context
import android.content.Intent
import android.net.Uri
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/** Copia de seguranca: conversas, projetos, memoria, prompts, conectores, rotinas, definicoes (e imagens, se quiseres). */
object Backup {
    private const val MANIFEST = "chatlocal-backup.json"
    private const val PREFS = "definicoes.xml"

    fun export(ctx: Context, uri: Uri, includeImages: Boolean): Int {
        pt.rui.chatlocal.data.Store.flush()
        var count = 0
        val files = ctx.filesDir
        val prefs = File(ctx.applicationInfo.dataDir, "shared_prefs/$PREFS")
        ctx.contentResolver.openOutputStream(uri)?.use { os ->
            ZipOutputStream(os.buffered()).use { zip ->
                zip.putNextEntry(ZipEntry(MANIFEST))
                zip.write(JSONObject().put("app", "Chat Local").put("versao", 1).put("data", System.currentTimeMillis()).toString().toByteArray())
                zip.closeEntry()
                files.walkTopDown().filter { it.isFile }.forEach { f ->
                    val rel = f.relativeTo(files).invariantSeparatorsPath
                    if (!includeImages && (rel.startsWith("imagens/") || rel.startsWith("ficheiros/"))) return@forEach
                    if (rel.endsWith(".tmp")) return@forEach
                    zip.putNextEntry(ZipEntry("files/$rel"))
                    f.inputStream().use { it.copyTo(zip) }
                    zip.closeEntry()
                    count++
                }
                if (prefs.exists()) {
                    zip.putNextEntry(ZipEntry("prefs/$PREFS"))
                    prefs.inputStream().use { it.copyTo(zip) }
                    zip.closeEntry()
                }
            }
        } ?: throw IOException("Não consegui criar o ficheiro")
        return count
    }

    /** Repoe a copia (junta as conversas as que ja existem; substitui definicoes, memoria, etc.). */
    fun import(ctx: Context, uri: Uri): Int {
        pt.rui.chatlocal.data.Store.flush()   // uma gravacao atrasada nao pode ficar por cima da copia
        val files = ctx.filesDir.canonicalFile
        val prefsDir = File(ctx.applicationInfo.dataDir, "shared_prefs").canonicalFile
        var ok = false
        var count = 0
        val staged = File(ctx.cacheDir, "restauro").apply { deleteRecursively(); mkdirs() }
        ctx.contentResolver.openInputStream(uri)?.use { ins ->
            ZipInputStream(ins.buffered()).use { zip ->
                while (true) {
                    val e = zip.nextEntry ?: break
                    if (e.isDirectory) continue
                    if (e.name == MANIFEST) { ok = true; continue }
                    val out = File(staged, e.name).canonicalFile
                    if (!out.path.startsWith(staged.canonicalPath + File.separator)) continue // protecao contra caminhos maliciosos
                    out.parentFile?.mkdirs()
                    out.outputStream().use { zip.copyTo(it) }
                }
            }
        } ?: throw IOException("Não consegui abrir o ficheiro")
        if (!ok) { staged.deleteRecursively(); throw IOException("Este ficheiro não é uma cópia de segurança do Chat Local") }
        File(staged, "files").takeIf { it.exists() }?.walkTopDown()?.filter { it.isFile }?.forEach { f ->
            val dest = File(files, f.relativeTo(File(staged, "files")).path)
            dest.parentFile?.mkdirs()
            f.copyTo(dest, overwrite = true)
            count++
        }
        File(staged, "prefs/$PREFS").takeIf { it.exists() }?.let { prefsDir.mkdirs(); it.copyTo(File(prefsDir, PREFS), overwrite = true) }
        staged.deleteRecursively()
        return count
    }

    /** Reabre a app para carregar os dados repostos. */
    fun restart(ctx: Context) {
        val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        ctx.startActivity(i)
        Runtime.getRuntime().exit(0)
    }
}
