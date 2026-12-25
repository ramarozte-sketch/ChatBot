package pt.rui.chatlocal

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.data.ToolUse
import java.io.File
import java.util.concurrent.TimeUnit

/** O trabalho que esta a ser feito, guardado a cada passo: se o Android fechar a app a meio, continua-se dali. */
data class PendingJob(
    val convId: String,
    val model: String,
    val assistantId: String,
    val text: String = "",
    val uses: List<ToolUse> = emptyList(),
    /** O pedido como ia para o modelo; vazio se ainda nao tinha acabado nenhum passo. */
    val payload: String = "",
    val round: Int = 0,
    /** Acoes que nao se podem repetir as cegas e que ja tinham comecado neste passo. */
    val doing: String = "",
    val tries: Int = 0,
    val at: Long = System.currentTimeMillis(),
) {
    fun save(ctx: Context) {
        val o = JSONObject().put("conv", convId).put("model", model).put("assistant", assistantId).put("text", text).put("payload", payload)
            .put("round", round).put("doing", doing).put("tries", tries).put("at", at)
            .put("uses", JSONArray().apply { uses.forEach { put(JSONObject().put("n", it.name).put("a", it.args).put("r", it.result).put("ok", it.ok)) } })
        val tmp = File(ctx.filesDir, "$NAME.tmp")
        tmp.writeText(o.toString())
        tmp.renameTo(file(ctx))
    }

    companion object {
        private const val NAME = "trabalho.json"
        private const val WORK = "trabalho_a_meio"
        /** Ha uma resposta a ser feita neste processo (o ficheiro existe porque o trabalho esta vivo, e nao porque morreu). */
        @Volatile var running = false

        private fun file(ctx: Context) = File(ctx.filesDir, NAME)

        fun load(ctx: Context): PendingJob? = runCatching {
            val o = JSONObject(file(ctx).takeIf { it.exists() }?.readText() ?: return null)
            val u = o.getJSONArray("uses")
            PendingJob(
                o.getString("conv"), o.getString("model"), o.getString("assistant"), o.optString("text"),
                (0 until u.length()).map { i -> u.getJSONObject(i).let { ToolUse(it.optString("n"), it.optString("a"), it.optString("r"), it.optBoolean("ok")) } },
                o.optString("payload"), o.optInt("round"), o.optString("doing"), o.optInt("tries"), o.optLong("at"),
            )
        }.getOrNull()

        fun clear(ctx: Context) {
            file(ctx).delete()
            runCatching { WorkManager.getInstance(ctx).cancelUniqueWork(WORK) }
        }

        /** Se o Android fechar a app, esta tarefa ainda corre e avisa que o trabalho ficou a meio. */
        fun watch(ctx: Context) {
            runCatching {
                WorkManager.getInstance(ctx).enqueueUniqueWork(
                    WORK, ExistingWorkPolicy.REPLACE,
                    OneTimeWorkRequestBuilder<JobWatchWorker>().setInitialDelay(10, TimeUnit.MINUTES).setBackoffCriteria(BackoffPolicy.LINEAR, 10, TimeUnit.MINUTES).build(),
                )
            }
        }
    }
}

class JobWatchWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val j = PendingJob.load(applicationContext) ?: return Result.success()
        if (PendingJob.running) return Result.retry()
        ChatLocalApp.notifyDone(applicationContext, "O trabalho ficou a meio", "O Android fechou a app. Toca aqui para continuar de onde ia.", j.convId)
        return Result.success()
    }
}
