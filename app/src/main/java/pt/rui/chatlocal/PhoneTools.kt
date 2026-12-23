package pt.rui.chatlocal

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Address
import android.location.Geocoder
import android.location.Location
import android.location.LocationManager
import android.os.Build
import android.provider.CalendarContract
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.WhenParser
import pt.rui.chatlocal.data.newId
import pt.rui.chatlocal.net.McpTool
import java.io.File
import java.io.IOException
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume

/** Conectores que vivem no telemovel: agenda, lembretes e localizacao. Nada disto passa pelo portatil, so a resposta ao modelo. */
object PhoneTools {
    const val ID = "telemovel"
    private const val NAME = "Telemóvel"
    private val PT = Locale.forLanguageTag("pt-PT")
    private val SHOW = DateTimeFormatter.ofPattern("EEE d/MM HH:mm", PT)
    private val http = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).callTimeout(30, TimeUnit.SECONDS).build()

    val CALENDAR = arrayOf(Manifest.permission.READ_CALENDAR, Manifest.permission.WRITE_CALENDAR)
    val LOCATION = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)

    /** Ferramentas que mudam alguma coisa no telemovel: as rotinas (que correm sozinhas) nao as podem usar. */
    val NOT_IN_ROUTINES = setOf("lembrete_criar", "lembrete_apagar")

    fun granted(ctx: Context, perms: Array<String>): Boolean =
        perms.any { ContextCompat.checkSelfPermission(ctx, it) == PackageManager.PERMISSION_GRANTED }

    private fun tool(name: String, title: String, description: String, readOnly: Boolean, vararg fields: Triple<String, String, String>, required: List<String> = emptyList()): McpTool {
        val props = JSONObject()
        fields.forEach { (n, type, d) -> props.put(n, JSONObject().put("type", type).put("description", d)) }
        return McpTool(name, title, description, JSONObject().put("type", "object").put("properties", props).put("required", JSONArray(required)), readOnly, ID, NAME, name)
    }

    private const val WHEN = "AAAA-MM-DD HH:MM; também aceita \"18:30\", \"amanhã às 9h\" ou \"daqui a 20 minutos\""

    fun tools(ctx: Context, s: Settings): List<McpTool> = buildList {
        if (s.phoneCalendar && granted(ctx, CALENDAR)) {
            add(tool("agenda_ver", "Agenda: ver", "Compromissos da agenda do telemóvel do Rui, e a hora atual. Sem datas mostra os próximos 7 dias.", true,
                Triple("de", "string", "Primeiro dia, AAAA-MM-DD"), Triple("dias", "integer", "Quantos dias (1 a 60)"), Triple("procurar", "string", "Só os que têm este texto")))
            add(tool("agenda_criar", "Agenda: marcar", "Marca um compromisso na agenda do telemóvel.", false,
                Triple("titulo", "string", "Título"), Triple("inicio", "string", WHEN), Triple("duracao_min", "integer", "Duração em minutos (60 se não souberes)"),
                Triple("dia_inteiro", "boolean", "Evento de dia inteiro"), Triple("local", "string", "Local"), Triple("notas", "string", "Notas"), required = listOf("titulo", "inicio")))
        }
        if (s.phoneReminders) {
            add(tool("lembrete_criar", "Lembrete: criar", "Cria um lembrete que toca no telemóvel do Rui: a uma hora (quando) ou ao chegar a um sítio (lugar).", true,
                Triple("texto", "string", "O que lembrar"), Triple("quando", "string", WHEN), Triple("lugar", "string", "Morada ou nome do sítio, para lembrar ao chegar lá"), required = listOf("texto")))
            add(tool("lembrete_listar", "Lembretes: ver", "Lembretes por tocar.", true))
            add(tool("lembrete_apagar", "Lembrete: apagar", "Apaga um lembrete.", true, Triple("texto", "string", "Texto do lembrete, ou parte dele"), required = listOf("texto")))
        }
        if (s.phoneLocation && granted(ctx, LOCATION)) {
            add(tool("local_atual", "Localização: onde estou", "Onde está o telemóvel do Rui agora (morada e coordenadas).", true))
            add(tool("local_perto", "Localização: perto de mim", "Sítios perto do Rui, do mais próximo ao mais longe (dados do OpenStreetMap).", true,
                Triple("tipo", "string", "ex.: restaurante, café, farmácia, supermercado, bomba, carregador, multibanco, hospital, praia, ou um nome"), Triple("raio_km", "number", "Raio em km (5 se não souberes)"), required = listOf("tipo")))
            add(tool("local_viagem", "Localização: tempo de viagem", "Distância e tempo de carro daqui até um destino, sem contar com o trânsito.", true,
                Triple("destino", "string", "Morada ou nome do sítio"), required = listOf("destino")))
        }
    }

    suspend fun call(ctx: Context, name: String, a: JSONObject): Pair<String, Boolean> = withContext(Dispatchers.IO) {
        try {
            when (name) {
                "agenda_ver" -> calendarList(ctx, a)
                "agenda_criar" -> calendarAdd(ctx, a)
                "lembrete_criar" -> reminderAdd(ctx, a)
                "lembrete_listar" -> Reminders.load(ctx).sortedBy { it.at }.joinToString("\n") { "- " + it.describe() }.ifBlank { "Não há lembretes por tocar." }
                "lembrete_apagar" -> reminderDelete(ctx, a.optString("texto"))
                "local_atual" -> where(ctx)
                "local_perto" -> near(ctx, a.optString("tipo"), a.optDouble("raio_km", 5.0))
                "local_viagem" -> trip(ctx, a.optString("destino"))
                else -> throw IOException("Ferramenta desconhecida")
            } to true
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: SecurityException) {
            "Falta a permissão do Android. Dá-a em Definições › Conectores › Neste telemóvel." to false
        } catch (e: Exception) {
            (e.message ?: e.toString()) to false
        }
    }

    // ---------------- Agenda ----------------
    private fun calendarList(ctx: Context, a: JSONObject): String {
        val zone = ZoneId.systemDefault()
        val now = LocalDateTime.now()
        val from = (WhenParser.parse(a.optString("de"), now) ?: now).toLocalDate().atStartOfDay()
        val days = a.optInt("dias", 7).coerceIn(1, 60)
        val b = CalendarContract.Instances.CONTENT_URI.buildUpon()
        ContentUris.appendId(b, from.atZone(zone).toInstant().toEpochMilli())
        ContentUris.appendId(b, from.plusDays(days.toLong()).atZone(zone).toInstant().toEpochMilli())
        val q = a.optString("procurar").trim()
        val cols = arrayOf(CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN, CalendarContract.Instances.END, CalendarContract.Instances.ALL_DAY,
            CalendarContract.Instances.EVENT_LOCATION, CalendarContract.Instances.CALENDAR_DISPLAY_NAME)
        val out = mutableListOf<String>()
        ctx.contentResolver.query(b.build(), cols, null, null, CalendarContract.Instances.BEGIN + " ASC")?.use { c ->
            while (c.moveToNext() && out.size < 100) {
                val title = c.getString(0).orEmpty().ifBlank { "(sem título)" }
                if (q.isNotEmpty() && !title.contains(q, true)) continue
                val allDay = c.getInt(3) == 1
                // Os de dia inteiro estao guardados em UTC
                val begin = Instant.ofEpochMilli(c.getLong(1)).atZone(if (allDay) ZoneOffset.UTC else zone).toLocalDateTime()
                val end = Instant.ofEpochMilli(c.getLong(2)).atZone(zone).toLocalDateTime()
                val time = if (allDay) begin.format(DateTimeFormatter.ofPattern("EEE d/MM", PT)) + " (dia inteiro)" else begin.format(SHOW) + "–" + end.format(DateTimeFormatter.ofPattern("HH:mm"))
                out += "- $time: $title" + c.getString(4).orEmpty().let { if (it.isBlank()) "" else " @ $it" } + " [${c.getString(5).orEmpty()}]"
            }
        } ?: throw IOException("A agenda do telemóvel não respondeu")
        return "Agora são ${now.format(SHOW)}. " + if (out.isEmpty()) "Nada marcado nesse período." else "Compromissos:\n" + out.joinToString("\n")
    }

    private fun calendarAdd(ctx: Context, a: JSONObject): String {
        val title = a.optString("titulo").trim().ifBlank { throw IOException("Falta o título") }
        val start = WhenParser.parse(a.optString("inicio"), LocalDateTime.now()) ?: throw IOException("Não percebi a data \"${a.optString("inicio")}\". Usa AAAA-MM-DD HH:MM.")
        val allDay = a.optBoolean("dia_inteiro")
        var id = -1L
        var calName = ""
        ctx.contentResolver.query(CalendarContract.Calendars.CONTENT_URI,
            arrayOf(CalendarContract.Calendars._ID, CalendarContract.Calendars.CALENDAR_DISPLAY_NAME, CalendarContract.Calendars.IS_PRIMARY, CalendarContract.Calendars.ACCOUNT_TYPE),
            "${CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL} >= ${CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR} AND ${CalendarContract.Calendars.VISIBLE} = 1", null, null)?.use { c ->
            var best = -1
            while (c.moveToNext()) {
                val score = (if (c.getInt(2) == 1) 2 else 0) + (if (c.getString(3) == "com.google") 1 else 0)
                if (score > best) { best = score; id = c.getLong(0); calName = c.getString(1).orEmpty() }
            }
        }
        if (id < 0) throw IOException("Não há nenhuma agenda onde possa escrever neste telemóvel.")
        val minutes = a.optInt("duracao_min", 60).coerceIn(5, 60 * 24 * 14)
        val v = ContentValues().apply {
            put(CalendarContract.Events.CALENDAR_ID, id)
            put(CalendarContract.Events.TITLE, title)
            a.optString("local").takeIf { it.isNotBlank() }?.let { put(CalendarContract.Events.EVENT_LOCATION, it) }
            a.optString("notas").takeIf { it.isNotBlank() }?.let { put(CalendarContract.Events.DESCRIPTION, it) }
            if (allDay) {
                val d = start.toLocalDate()
                put(CalendarContract.Events.ALL_DAY, 1)
                put(CalendarContract.Events.EVENT_TIMEZONE, "UTC")
                put(CalendarContract.Events.DTSTART, d.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
                put(CalendarContract.Events.DTEND, d.plusDays(1).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
            } else {
                val ms = start.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
                put(CalendarContract.Events.EVENT_TIMEZONE, ZoneId.systemDefault().id)
                put(CalendarContract.Events.DTSTART, ms)
                put(CalendarContract.Events.DTEND, ms + minutes * 60_000L)
            }
        }
        ctx.contentResolver.insert(CalendarContract.Events.CONTENT_URI, v) ?: throw IOException("A agenda recusou o compromisso")
        return "Marcado em \"$calName\": $title, " + if (allDay) start.format(DateTimeFormatter.ofPattern("EEEE d/MM", PT)) + " (dia inteiro)." else start.format(SHOW) + ", $minutes min."
    }

    // ---------------- Lembretes ----------------
    private fun reminderAdd(ctx: Context, a: JSONObject): String {
        val text = a.optString("texto").trim().take(300).ifBlank { throw IOException("Falta o texto do lembrete") }
        val place = a.optString("lugar").trim()
        val whenText = a.optString("quando").trim()
        if (whenText.isNotEmpty()) {
            val q = WhenParser.parse(whenText, LocalDateTime.now()) ?: throw IOException("Não percebi quando: \"$whenText\". Usa AAAA-MM-DD HH:MM.")
            if (q <= LocalDateTime.now()) throw IOException("Essa hora já passou (${q.format(SHOW)}).")
            val r = Reminder(newId(), text, q.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli())
            Reminders.add(ctx, r)
            return "Lembrete criado: " + r.describe()
        }
        if (place.isEmpty()) throw IOException("Diz quando ou em que sítio.")
        if (!granted(ctx, LOCATION) || (Build.VERSION.SDK_INT >= 29 && !granted(ctx, arrayOf(Manifest.permission.ACCESS_BACKGROUND_LOCATION))))
            throw IOException("Para lembretes ao chegar a um sítio, liga a localização em Definições › Conectores e escolhe \"Permitir sempre\".")
        val d = geocode(ctx, place) ?: throw IOException("Não encontrei \"$place\".")
        val r = Reminder(newId(), text, 0, d.latitude, d.longitude, place)
        Reminders.add(ctx, r)
        return "Lembrete criado: " + r.describe() + " (${d.getAddressLine(0) ?: ""})"
    }

    private fun reminderDelete(ctx: Context, text: String): String {
        val hits = Reminders.load(ctx).filter { it.text.contains(text.trim(), true) }
        if (text.isBlank() || hits.isEmpty()) throw IOException("Não encontrei esse lembrete.")
        if (hits.size > 1) throw IOException("Há vários: " + hits.joinToString("; ") { it.text })
        Reminders.remove(ctx, hits[0].id)
        return "Apagado: ${hits[0].text}"
    }

    // ---------------- Localizacao ----------------
    @SuppressLint("MissingPermission")
    private suspend fun position(ctx: Context): Location {
        if (!granted(ctx, LOCATION)) throw SecurityException()
        val lm = ctx.getSystemService(LocationManager::class.java)
        val on = lm.getProviders(true).filter { it != LocationManager.PASSIVE_PROVIDER }
        val last = lm.getProviders(true).mapNotNull { p -> runCatching { lm.getLastKnownLocation(p) }.getOrNull() }.maxByOrNull { it.time }
        if (last != null && System.currentTimeMillis() - last.time < 120_000) return last
        if (on.isEmpty()) return last ?: throw IOException("A localização do telemóvel está desligada.")
        val provider = listOf("fused", LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER).firstOrNull { it in on } ?: on[0]
        val fresh = withTimeoutOrNull(15_000) {
            suspendCancellableCoroutine<Location?> { k ->
                if (Build.VERSION.SDK_INT >= 30) {
                    val signal = android.os.CancellationSignal()
                    k.invokeOnCancellation { signal.cancel() }
                    lm.getCurrentLocation(provider, signal, ctx.mainExecutor) { l: Location? -> if (k.isActive) k.resume(l) }
                } else {
                    val listener = object : android.location.LocationListener {
                        override fun onLocationChanged(l: Location) { if (k.isActive) k.resume(l) }
                        @Deprecated("Android antigo") override fun onStatusChanged(p: String?, s: Int, e: android.os.Bundle?) {}
                        override fun onProviderEnabled(p: String) {}
                        override fun onProviderDisabled(p: String) {}
                    }
                    k.invokeOnCancellation { lm.removeUpdates(listener) }
                    @Suppress("DEPRECATION")
                    lm.requestSingleUpdate(provider, listener, android.os.Looper.getMainLooper())
                }
            }
        }
        return fresh ?: last ?: throw IOException("Não consegui obter a localização. Tenta na rua ou perto de uma janela.")
    }

    @Suppress("DEPRECATION")
    private fun geocode(ctx: Context, text: String): Address? =
        runCatching { Geocoder(ctx, PT).getFromLocationName(text, 1)?.firstOrNull() }.getOrNull()

    @Suppress("DEPRECATION")
    private suspend fun where(ctx: Context): String {
        val l = position(ctx)
        val addr = runCatching { Geocoder(ctx, PT).getFromLocation(l.latitude, l.longitude, 1)?.firstOrNull()?.getAddressLine(0) }.getOrNull()
        val age = (System.currentTimeMillis() - l.time) / 60_000
        return (addr ?: "Morada desconhecida") + " (%.5f, %.5f; margem de %d m".format(Locale.US, l.latitude, l.longitude, l.accuracy.toInt()) + (if (age > 5) "; de há $age min" else "") + ")"
    }

    private val KINDS = listOf(
        "restaurante" to "amenity=restaurant", "caf" to "amenity=cafe", "farm" to "amenity=pharmacy", "supermercado" to "shop=supermarket", "bomba" to "amenity=fuel", "gasolin" to "amenity=fuel",
        "carregador" to "amenity=charging_station", "multibanco" to "amenity=atm", "hospital" to "amenity=hospital", "estacionamento" to "amenity=parking", "parque de estacionamento" to "amenity=parking",
        "praia" to "natural=beach", "padaria" to "shop=bakery", "hotel" to "tourism=hotel", "banco" to "amenity=bank", "escola" to "amenity=school", "bar" to "amenity=bar", "correios" to "amenity=post_office",
    )

    private suspend fun near(ctx: Context, kind: String, radiusKm: Double): String {
        val l = position(ctx)
        val k = kind.trim().lowercase()
        val filter = KINDS.firstOrNull { k.startsWith(it.first) }?.second?.split("=")?.let { "[\"${it[0]}\"=\"${it[1]}\"]" }
            ?: ("[\"name\"~\"" + k.replace(Regex("[^\\p{L}\\p{N} ]"), "") + "\",i]")
        val r = ((if (radiusKm.isNaN()) 5.0 else radiusKm).coerceIn(0.3, 30.0) * 1000).toInt()
        // Coordenadas arredondadas (~100 m): chega para procurar a volta e nao diz a porta exata a um servico de fora
        val at = "%.3f,%.3f".format(Locale.US, l.latitude, l.longitude)
        val q = "[out:json][timeout:20];nwr$filter(around:$r,$at);out center 60;"
        val req = Request.Builder().url("https://overpass-api.de/api/interpreter").header("User-Agent", "ChatLocal/${ctx.packageName}")
            .post(FormBody.Builder().add("data", q).build()).build()
        val arr = http.newCall(req).execute().use { res ->
            if (!res.isSuccessful) throw IOException("O OpenStreetMap respondeu ${res.code}. Tenta daqui a um minuto.")
            JSONObject(res.body?.string().orEmpty()).optJSONArray("elements") ?: JSONArray()
        }
        val hits = (0 until arr.length()).mapNotNull { i ->
            val o = arr.getJSONObject(i)
            val c = o.optJSONObject("center") ?: o
            val t = o.optJSONObject("tags") ?: return@mapNotNull null
            val d = FloatArray(1)
            Location.distanceBetween(l.latitude, l.longitude, c.optDouble("lat"), c.optDouble("lon"), d)
            val street = listOf(t.optString("addr:street"), t.optString("addr:housenumber")).filter { it.isNotBlank() }.joinToString(" ")
            d[0] to "- " + t.optString("name").ifBlank { t.optString("operator").ifBlank { kind } } + ": %.1f km".format(PT, d[0] / 1000) +
                (if (street.isNotBlank()) ", $street" else "") + t.optString("opening_hours").let { if (it.isBlank()) "" else " (horário: $it)" }
        }.sortedBy { it.first }.take(12)
        return if (hits.isEmpty()) "Não encontrei \"$kind\" a menos de ${r / 1000.0} km." else "Em linha reta, do mais perto ao mais longe:\n" + hits.joinToString("\n") { it.second }
    }

    private suspend fun trip(ctx: Context, dest: String): String {
        if (dest.isBlank()) throw IOException("Falta o destino")
        val l = position(ctx)
        val d = geocode(ctx, dest) ?: throw IOException("Não encontrei \"$dest\".")
        val u = "https://router.project-osrm.org/route/v1/driving/%.5f,%.5f;%.5f,%.5f?overview=false".format(Locale.US, l.longitude, l.latitude, d.longitude, d.latitude)
        val o = http.newCall(Request.Builder().url(u).header("User-Agent", "ChatLocal/${ctx.packageName}").build()).execute().use { res ->
            if (!res.isSuccessful) throw IOException("O serviço de rotas respondeu ${res.code}")
            JSONObject(res.body?.string().orEmpty())
        }
        val r = o.optJSONArray("routes")?.optJSONObject(0) ?: throw IOException("Não há caminho de carro até lá")
        val min = Math.round(r.optDouble("duration") / 60)
        return "Até ${d.getAddressLine(0) ?: dest}: %.0f km, cerca de ".format(PT, r.optDouble("distance") / 1000) + (if (min >= 60) "${min / 60} h ${min % 60} min" else "$min min") + " de carro, sem contar com o trânsito."
    }
}

/** Lembrete: a uma hora ([at] > 0) ou ao chegar a um sitio ([lat], [lon]). */
data class Reminder(val id: String, val text: String, val at: Long, val lat: Double = 0.0, val lon: Double = 0.0, val place: String = "") {
    fun describe(): String = text + if (at > 0) ", " + Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("EEEE d/MM 'às' HH:mm", Locale.forLanguageTag("pt-PT"))) else ", ao chegar a $place"
}

object Reminders {
    const val CHANNEL = "lembretes"
    private fun file(ctx: Context) = File(ctx.filesDir, "lembretes.json")

    @Synchronized
    fun load(ctx: Context): List<Reminder> = runCatching {
        val a = JSONArray(file(ctx).readText())
        (0 until a.length()).map { i -> a.getJSONObject(i).let { Reminder(it.getString("id"), it.getString("text"), it.optLong("at"), it.optDouble("lat", 0.0), it.optDouble("lon", 0.0), it.optString("place")) } }
    }.getOrDefault(emptyList())

    @Synchronized
    private fun save(ctx: Context, list: List<Reminder>) {
        val a = JSONArray()
        list.forEach { a.put(JSONObject().put("id", it.id).put("text", it.text).put("at", it.at).put("lat", it.lat).put("lon", it.lon).put("place", it.place)) }
        val tmp = File(ctx.filesDir, "lembretes.json.tmp")
        tmp.writeText(a.toString())
        tmp.renameTo(file(ctx))
    }

    fun add(ctx: Context, r: Reminder) { save(ctx, load(ctx) + r); schedule(ctx, r) }

    fun remove(ctx: Context, id: String) {
        load(ctx).firstOrNull { it.id == id }?.let { cancel(ctx, it) }
        save(ctx, load(ctx).filterNot { it.id == id })
        NotificationManagerCompat.from(ctx).cancel(id.hashCode())
    }

    private fun intent(ctx: Context, r: Reminder): PendingIntent {
        val i = Intent(ctx, ReminderReceiver::class.java).setAction("pt.rui.chatlocal.LEMBRETE").setData(android.net.Uri.parse("lembrete:${r.id}"))
        // O aviso de proximidade acrescenta dados ao intent, por isso esse tem de ser mutavel (e explicito, so para esta app)
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or if (r.at > 0) PendingIntent.FLAG_IMMUTABLE else if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        return PendingIntent.getBroadcast(ctx, 0, i, flags)
    }

    @SuppressLint("MissingPermission")
    fun schedule(ctx: Context, r: Reminder) {
        if (r.at > 0) {
            val am = ctx.getSystemService(AlarmManager::class.java)
            val t = maxOf(r.at, System.currentTimeMillis() + 1000)
            if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, t, intent(ctx, r))
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, t, intent(ctx, r))
        } else runCatching {
            ctx.getSystemService(LocationManager::class.java).addProximityAlert(r.lat, r.lon, 200f, -1, intent(ctx, r))
        }
    }

    private fun cancel(ctx: Context, r: Reminder) {
        if (r.at > 0) ctx.getSystemService(AlarmManager::class.java).cancel(intent(ctx, r))
        else runCatching { ctx.getSystemService(LocationManager::class.java).removeProximityAlert(intent(ctx, r)) }
    }

    /** Depois de reiniciar o telemovel ou de atualizar a app, o Android esquece os alarmes. */
    fun scheduleAll(ctx: Context) = load(ctx).forEach { schedule(ctx, it) }

    fun show(ctx: Context, r: Reminder) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        fun action(a: String) = PendingIntent.getBroadcast(ctx, 0,
            Intent(ctx, ReminderReceiver::class.java).setAction("pt.rui.chatlocal.$a").setData(android.net.Uri.parse("lembrete:${r.id}")).putExtra("texto", r.text),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_chat).setContentTitle("Lembrete").setContentText(r.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(r.text)).setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER).setContentIntent(ChatLocalApp.openAppIntent(ctx)).setAutoCancel(true)
            .addAction(0, "Adiar 15 min", action("ADIAR"))
            .build()
        runCatching { NotificationManagerCompat.from(ctx).notify(r.id.hashCode(), n) }
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, i: Intent) {
        val id = i.data?.schemeSpecificPart.orEmpty()
        when (i.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> Reminders.scheduleAll(ctx)
            "pt.rui.chatlocal.ADIAR" -> {
                NotificationManagerCompat.from(ctx).cancel(id.hashCode())
                i.getStringExtra("texto")?.let { Reminders.add(ctx, Reminder(newId(), it, System.currentTimeMillis() + 15 * 60_000)) }
            }
            "pt.rui.chatlocal.LEMBRETE" -> {
                if (i.hasExtra(LocationManager.KEY_PROXIMITY_ENTERING) && !i.getBooleanExtra(LocationManager.KEY_PROXIMITY_ENTERING, false)) return   // a sair do sitio
                val r = Reminders.load(ctx).firstOrNull { it.id == id } ?: return
                Reminders.remove(ctx, id)
                Reminders.show(ctx, r)
            }
        }
    }
}
