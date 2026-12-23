package pt.rui.chatlocal

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import pt.rui.chatlocal.data.Routine
import pt.rui.chatlocal.data.Store
import java.util.Calendar
import java.util.concurrent.TimeUnit

/** Agenda as rotinas (WorkManager: sobrevive a reinicios do telemovel). */
object Routines {
    private fun workName(id: String) = "rotina_$id"

    /** Proxima vez que a rotina deve correr (em milissegundos). */
    fun nextRun(r: Routine, now: Long = System.currentTimeMillis()): Long {
        if (r.everyHours > 0) {
            val step = r.everyHours * 3_600_000L
            val base = if (r.lastRun > 0) r.lastRun + step else now + 60_000L
            return maxOf(base, now + 60_000L)
        }
        val c = Calendar.getInstance().apply {
            timeInMillis = now
            set(Calendar.HOUR_OF_DAY, r.hour)
            set(Calendar.MINUTE, r.minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        if (c.timeInMillis <= now + 30_000L) c.add(Calendar.DAY_OF_MONTH, 1)
        repeat(8) {
            if (r.days.isEmpty() || dayOf(c) in r.days) return c.timeInMillis
            c.add(Calendar.DAY_OF_MONTH, 1)
        }
        return c.timeInMillis
    }

    /** 1 = segunda ... 7 = domingo */
    fun dayOf(c: Calendar): Int = ((c.get(Calendar.DAY_OF_WEEK) + 5) % 7) + 1

    fun schedule(ctx: Context, r: Routine) {
        val wm = WorkManager.getInstance(ctx)
        if (!r.enabled) {
            wm.cancelUniqueWork(workName(r.id))
            return
        }
        val delay = (nextRun(r) - System.currentTimeMillis()).coerceAtLeast(0)
        val req = OneTimeWorkRequestBuilder<RoutineWorker>()
            .setInitialDelay(delay, TimeUnit.MILLISECONDS)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setInputData(workDataOf("id" to r.id))
            .addTag("rotina")
            .build()
        wm.enqueueUniqueWork(workName(r.id), ExistingWorkPolicy.REPLACE, req)
    }

    fun cancel(ctx: Context, id: String) = WorkManager.getInstance(ctx).cancelUniqueWork(workName(id))

    fun scheduleAll(ctx: Context) {
        Store(ctx).loadRoutines().forEach { schedule(ctx, it) }
    }

    fun isAnswerOk(text: String): Boolean =
        text.trim().trim('.', '!', '"', '*', ' ').equals("OK", ignoreCase = true)
}

class RoutineWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val app = applicationContext as ChatLocalApp
        val id = inputData.getString("id") ?: return Result.success()
        val vm = app.controller
        val r = vm.routineById(id) ?: return Result.success()
        if (!r.enabled) return Result.success()
        val today = Routines.dayOf(Calendar.getInstance())
        if (r.everyHours > 0 && r.days.isNotEmpty() && today !in r.days) {
            vm.markRoutineRun(r.copy(lastRun = System.currentTimeMillis()), r.lastResult)
            return Result.success()
        }
        val (text, ok) = try {
            vm.runRoutine(r) to true
        } catch (e: Exception) {
            AppLog.e("rotina", e)
            ("Não consegui correr a rotina: ${e.message ?: e}") to false
        }
        vm.markRoutineRun(r, text)
        if (!(r.onlyImportant && ok && Routines.isAnswerOk(text))) {
            ChatLocalApp.notifyRoutine(app, id.hashCode(), r.name, text.take(1500))
        }
        return Result.success()
    }
}

/** Verifica de 15 em 15 minutos se algum servico do portatil parou, e avisa (so quando o estado muda). */
class ServiceAlertWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val app = applicationContext as ChatLocalApp
        val vm = app.controller
        if (!vm.ui.value.settings.serviceAlerts) return Result.success()
        val prefs = app.getSharedPreferences("alertas", Context.MODE_PRIVATE)
        val problem = runCatching { vm.laptopProblem() }.getOrNull()
        val last = prefs.getString("ultimo", null)
        if (problem != last) {
            prefs.edit().putString("ultimo", problem).apply()
            if (problem != null) ChatLocalApp.notifyRoutine(app, 77, "IA Local: atenção", "$problem Abre o menu › Portátil para reiniciar.")
            else if (last != null) ChatLocalApp.notifyRoutine(app, 77, "IA Local", "Os serviços do portátil voltaram a funcionar.")
        }
        return Result.success()
    }

    companion object {
        fun schedule(ctx: Context, on: Boolean) {
            val wm = WorkManager.getInstance(ctx)
            if (!on) { wm.cancelUniqueWork("alertas_servicos"); return }
            val req = androidx.work.PeriodicWorkRequestBuilder<ServiceAlertWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            wm.enqueueUniquePeriodicWork("alertas_servicos", androidx.work.ExistingPeriodicWorkPolicy.KEEP, req)
        }
    }
}
