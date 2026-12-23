package pt.rui.chatlocal

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.core.content.FileProvider
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Registo da app: o que ia fazendo, os erros, os bloqueios do ecra e porque e que se fechou da ultima vez.
 * Nunca guarda o texto das conversas, e as chaves e palavras-passe sao tapadas antes de escrever.
 */
object AppLog {
    private const val MAX = 400_000L
    private val disk = Executors.newSingleThreadExecutor { r -> Thread(r, "registo").apply { isDaemon = true } }
    private val lock = Any()
    @Volatile private var dir: File? = null
    @Volatile var screen = "a abrir"
        private set

    /** Preenchido ao abrir se a app se fechou sozinha da ultima vez (para perguntar se se quer enviar o registo). */
    @Volatile var lastCrash: String? = null

    private val SECRETS = listOf(
        Regex("(?i)(bearer|basic)\\s+[A-Za-z0-9._~+/=-]{6,}") to "$1 ***",
        Regex("\\b(sk-|ghp_|gho_|github_pat_|hf_|tskey-|eyJ)[A-Za-z0-9._-]{6,}") to "$1***",
        Regex("(?i)([?&](?:k|key|token|api_key|apikey|code|password|senha|access_token|refresh_token)=)[^&\\s\"']+") to "$1***",
        Regex("(?i)(\"?(?:api_?key|token|password|senha|palavra-passe|secret|authorization|access_token|refresh_token)\"?\\s*[:=]\\s*\"?)[^\\s\",}&]{4,}") to "$1***",
        Regex("data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]{40,}") to "(imagem)",
        Regex("[A-Za-z0-9+/]{200,}={0,2}") to "(dados)",
    )

    fun mask(t: String): String = SECRETS.fold(t) { a, (re, by) -> re.replace(a, by) }

    private fun now() = SimpleDateFormat("dd/MM HH:mm:ss.SSS", Locale.ROOT).format(Date())
    private fun memory(): String = Runtime.getRuntime().let { "memória ${(it.totalMemory() - it.freeMemory()) shr 20} de ${it.maxMemory() shr 20} MB" }

    private fun append(line: String) {
        val d = dir ?: return
        synchronized(lock) {
            runCatching {
                val f = File(d, "app.log")
                if (f.length() > MAX) { File(d, "app.1.log").delete(); f.renameTo(File(d, "app.1.log")) }
                File(d, "app.log").appendText(line + "\n")
            }
        }
    }

    fun i(what: String) {
        if (dir == null) return
        val t = now()
        runCatching { disk.execute { append("$t  ${mask(what.take(1500))}") } }
    }

    fun e(what: String, err: Throwable? = null) = i("ERRO $what" + (err?.let { ": " + stack(it, 12) } ?: ""))

    fun screen(name: String) {
        if (name == screen) return
        screen = name
        i("ecrã: $name (${memory()})")
    }

    fun stack(err: Throwable, lines: Int = 200): String =
        runCatching { android.util.Log.getStackTraceString(err).ifBlank { err.toString() }.lines().take(lines).joinToString("\n") }.getOrDefault(err.toString())

    /** Chamar uma vez, o mais cedo possivel. */
    fun start(ctx: Context) {
        if (dir != null) return
        dir = File(ctx.noBackupFilesDir, "registo").apply { mkdirs() }
        val before = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, err ->
            // Escrito ja aqui: a seguir o processo acaba
            runCatching { append("${now()}  === A APP FECHOU-SE === no ecrã «$screen», tarefa ${t.name}, ${memory()}\n${mask(stack(err))}") }
            before?.uncaughtException(t, err)
        }
        val v = runCatching { ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName }.getOrNull()
        i("=== app aberta: versão $v, Android ${Build.VERSION.RELEASE} (${Build.VERSION.SDK_INT}), ${Build.MANUFACTURER} ${Build.MODEL}, ${memory()} ===")
        disk.execute { runCatching { exits(ctx) } }
    }

    /** O Android sabe porque acabou cada processo anterior: tambem quando foi ele a fecha-lo (memoria, bloqueio, erro nativo). */
    private fun exits(ctx: Context) {
        if (Build.VERSION.SDK_INT < 30) return
        val prefs = ctx.getSharedPreferences("registo", Context.MODE_PRIVATE)
        val seen = prefs.getLong("visto", 0L)
        val list = ctx.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(null, 0, 15).filter { it.timestamp > seen }
        if (list.isEmpty()) return
        prefs.edit().putLong("visto", list.maxOf { it.timestamp }).apply()
        list.sortedBy { it.timestamp }.forEach { x ->
            val bad = x.reason in BAD || (x.reason == ApplicationExitInfo.REASON_SIGNALED && x.importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND_SERVICE)
            val at = SimpleDateFormat("dd/MM HH:mm:ss", Locale.ROOT).format(Date(x.timestamp))
            append("${now()}  sessão anterior acabou às $at: ${reason(x.reason)} (estado ${x.status}, importância ${x.importance}, ${x.rss / 1024} MB) ${mask(x.description.orEmpty())}")
            if (x.reason == ApplicationExitInfo.REASON_ANR) runCatching {
                val all = x.traceInputStream?.bufferedReader()?.use { r -> r.lineSequence().take(4000).toList() }.orEmpty()
                val i = all.indexOfFirst { it.startsWith("\"main\"") }
                if (i >= 0) append(mask(all.drop(i).take(70).joinToString("\n")))
            }
            // Antes da primeira vez que se liga o registo nao interessa perguntar por falhas antigas
            if (bad && seen > 0) lastCrash = "${reason(x.reason)} às ${at.substringAfter(' ')}"
        }
    }

    private val BAD = setOf(ApplicationExitInfo.REASON_CRASH, ApplicationExitInfo.REASON_CRASH_NATIVE, ApplicationExitInfo.REASON_ANR, ApplicationExitInfo.REASON_INITIALIZATION_FAILURE, ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE)

    private fun reason(r: Int): String = when (r) {
        ApplicationExitInfo.REASON_CRASH -> "erro na app"
        ApplicationExitInfo.REASON_CRASH_NATIVE -> "erro nativo"
        ApplicationExitInfo.REASON_ANR -> "ecrã bloqueado (ANR)"
        ApplicationExitInfo.REASON_LOW_MEMORY -> "o Android precisou de memória"
        ApplicationExitInfo.REASON_USER_REQUESTED -> "fechada por ti ou por atualização"
        ApplicationExitInfo.REASON_USER_STOPPED -> "utilizador parado"
        ApplicationExitInfo.REASON_EXIT_SELF -> "a app terminou"
        ApplicationExitInfo.REASON_SIGNALED -> "morta por sinal"
        ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE -> "gasto excessivo de recursos"
        ApplicationExitInfo.REASON_INITIALIZATION_FAILURE -> "falhou ao arrancar"
        ApplicationExitInfo.REASON_PERMISSION_CHANGE -> "mudança de permissões"
        ApplicationExitInfo.REASON_DEPENDENCY_DIED -> "outro processo de que dependia fechou"
        else -> "motivo $r"
    }

    // ---------------- Bloqueios do ecra ----------------
    private var watcher: Thread? = null

    /** Com a app a frente, ve se o fio do ecra responde; se parar mais de [limitMs], guarda o que ele estava a fazer. */
    @Synchronized
    fun watchScreen(limitMs: Long = 1500) {
        if (watcher?.isAlive == true) return
        val main = Handler(Looper.getMainLooper())
        watcher = Thread({
            while (ChatLocalApp.inForeground) {
                val answered = java.util.concurrent.CountDownLatch(1)
                val t0 = SystemClock.elapsedRealtime()
                main.post { answered.countDown() }
                if (!answered.await(limitMs, java.util.concurrent.TimeUnit.MILLISECONDS)) {
                    val where = Looper.getMainLooper().thread.stackTrace.take(30).joinToString("\n") { "    em $it" }
                    answered.await(60, java.util.concurrent.TimeUnit.SECONDS)
                    val ms = SystemClock.elapsedRealtime() - t0
                    // Com o telemovel a dormir o tempo tambem passa: isso nao e bloqueio
                    if (ChatLocalApp.inForeground) i("BLOQUEIO do ecrã de $ms ms em «$screen» (${memory()}). Estava em:\n$where".take(4000))
                }
                Thread.sleep(700)
            }
        }, "vigia-ecra").apply { isDaemon = true; start() }
    }

    // ---------------- Ver e enviar ----------------
    fun text(): String {
        val d = dir ?: return ""
        return synchronized(lock) {
            listOf("app.1.log", "app.log").map { File(d, it) }.filter { it.isFile }.joinToString("") { it.readText() }
        }
    }

    fun clear() { synchronized(lock) { dir?.listFiles()?.forEach { it.delete() } }; lastCrash = null }

    /** Espera que o que esta na fila fique escrito. */
    fun flush() { runCatching { disk.submit {}.get() } }

    /** Ficheiro com o registo todo e as ultimas linhas do registo do Android sobre esta app. Fora do fio do ecra. */
    fun export(ctx: Context): File {
        flush()
        val f = File(File(ctx.cacheDir, "partilha").apply { mkdirs() }, "registo-chat-local-" + SimpleDateFormat("yyyy-MM-dd-HHmm", Locale.ROOT).format(Date()) + ".txt")
        val android = runCatching {
            Runtime.getRuntime().exec(arrayOf("logcat", "-d", "-v", "time", "-t", "1500", "*:W")).inputStream.bufferedReader().use { it.readText() }
        }.getOrElse { "(não disponível: ${it.message})" }
        f.writeText(text() + "\n\n===== Registo do Android =====\n" + mask(android))
        return f
    }

    fun share(ctx: Context, f: File) {
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fotos", f)
        val i = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        i.clipData = android.content.ClipData.newRawUri("registo", uri)
        ctx.startActivity(Intent.createChooser(i, "Enviar registo").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
