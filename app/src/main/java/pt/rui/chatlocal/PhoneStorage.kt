package pt.rui.chatlocal

import android.app.AppOpsManager
import android.app.usage.StorageStatsManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Process
import android.os.storage.StorageManager
import android.provider.Settings
import org.json.JSONArray
import org.json.JSONObject

/** Espaco do telemovel: totais, por tipo e por aplicacao. So le tamanhos; nunca ve o conteudo nem apaga nada. */
object PhoneStorage {
    data class App(val pkg: String, val name: String, val bytes: Long, val cache: Long)
    data class Info(val total: Long, val free: Long, val access: Boolean, val cats: Map<String, Long>, val apps: List<App>)

    /** Os tamanhos por aplicacao pedem o "Acesso a dados de utilizacao", que so o dono pode dar nas definicoes do Android. */
    fun hasAccess(c: Context): Boolean {
        val m = c.getSystemService(AppOpsManager::class.java)
        @Suppress("DEPRECATION")
        val r = m.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), c.packageName)
        return r == AppOpsManager.MODE_ALLOWED
    }

    /** Parte cada tipo sem contar nada duas vezes. [extApp] sao os dados das apps no armazenamento partilhado, ja contados nas apps. */
    fun split(used: Long, appCode: Long, appData: Long, appCache: Long, ext: Long, audio: Long, video: Long, image: Long, extApp: Long, games: Long = 0): Map<String, Long> {
        val all = (appCode + appData - appCache).coerceAtLeast(0)
        val play = games.coerceIn(0, all)
        val apps = all - play
        val others = (ext - audio - video - image - extApp).coerceAtLeast(0)
        val system = (used - all - appCache - audio - video - image - others).coerceAtLeast(0)
        return linkedMapOf("videos" to video, "apps" to apps, "jogos" to play, "fotos" to image, "sistema" to system, "caches" to appCache, "outros" to others + audio)
    }

    fun read(c: Context): Info {
        val s = c.getSystemService(StorageStatsManager::class.java)
        val id = StorageManager.UUID_DEFAULT
        val total = s.getTotalBytes(id)
        val free = s.getFreeBytes(id)
        if (!hasAccess(c)) return Info(total, free, false, mapOf("outros" to total - free), emptyList())
        val pm = c.packageManager
        val me = Process.myUserHandle()
        // Os totais vem do proprio Android; a lista so tem as apps que se podem abrir (nao se pede para ver todas)
        val u = s.queryStatsForUser(id, me)
        var games = 0L
        val apps = pm.getInstalledApplications(0).mapNotNull { a ->
            runCatching {
                val x = s.queryStatsForPackage(id, a.packageName, me)
                if (a.category == android.content.pm.ApplicationInfo.CATEGORY_GAME) games += x.appBytes + x.dataBytes - x.cacheBytes
                App(a.packageName, a.loadLabel(pm).toString(), x.appBytes + x.dataBytes, x.cacheBytes)
            }.getOrNull()
        }.sortedByDescending { it.bytes }
        val e = s.queryExternalStatsForUser(id, me)
        return Info(total, free, true, split(total - free, u.appBytes, u.dataBytes, u.cacheBytes, e.totalBytes, e.audioBytes, e.videoBytes, e.imageBytes, e.appBytes, games), apps)
    }

    /** Resumo para a pagina do portatil. */
    fun toJson(i: Info): JSONObject = JSONObject().put("nome", "Telemóvel ${Build.MODEL}").put("total", i.total).put("livre", i.free)
        .put("categorias", JSONObject().apply { i.cats.forEach { (k, v) -> put(k, v) } })
        .put("apps", JSONArray().apply { i.apps.take(25).forEach { put(JSONObject().put("n", it.name).put("b", it.bytes).put("k", it.cache)) } })

    fun askAccess(c: Context) {
        val flags = Intent.FLAG_ACTIVITY_NEW_TASK
        runCatching { c.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS, Uri.parse("package:${c.packageName}")).addFlags(flags)) }
            .onFailure { runCatching { c.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).addFlags(flags)) } }
    }

    /** A limpeza do proprio Android (ficheiros grandes, apps que nao se usam). Numa app normal, so ele pode limpar as outras. */
    fun openCleaner(c: Context): Boolean {
        val f = Intent.FLAG_ACTIVITY_NEW_TASK
        return runCatching { c.startActivity(Intent(StorageManager.ACTION_MANAGE_STORAGE).addFlags(f)) }.recoverCatching { c.startActivity(Intent(Settings.ACTION_INTERNAL_STORAGE_SETTINGS).addFlags(f)) }.isSuccess
    }

    /** O que a propria Chat Local pode largar: copias temporarias que se voltam a criar. */
    fun ownCache(c: Context): Long = c.cacheDir.walkTopDown().filter { it.isFile }.sumOf { it.length() }
    fun clearOwnCache(c: Context): Long = ownCache(c).also { c.cacheDir.listFiles()?.forEach { it.deleteRecursively() } } - ownCache(c)

    fun openApp(c: Context, pkg: String) {
        runCatching { c.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }
}
