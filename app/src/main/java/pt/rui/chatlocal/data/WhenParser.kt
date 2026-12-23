package pt.rui.chatlocal.data

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** Datas escritas pelo modelo ou por ti: "2026-12-24 18:30", "24/12 18:30", "18:30", "18h", "amanhã às 9h", "daqui a 20 minutos". */
object WhenParser {
    private val NUM = mapOf("um" to 1, "uma" to 1, "dois" to 2, "duas" to 2, "tres" to 3, "três" to 3, "quatro" to 4, "cinco" to 5, "dez" to 10, "quinze" to 15, "vinte" to 20, "trinta" to 30)
    private const val HOUR = "(\\d{1,2})(?:(?::|h)(\\d{2})|h| horas?)?"

    fun parse(text: String, now: LocalDateTime): LocalDateTime? = runCatching { find(text.trim().lowercase(), now) }.getOrNull()

    private fun find(t: String, now: LocalDateTime): LocalDateTime? {
        Regex("^(\\d{4})-(\\d{1,2})-(\\d{1,2})(?:[t ]+(?:às |as )?$HOUR(?::\\d{2})?)?$").find(t)?.let { m ->
            return LocalDate.of(m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].toInt()).atTime(time(m.groupValues[4], m.groupValues[5]) ?: LocalTime.of(9, 0))
        }
        Regex("^(\\d{1,2})/(\\d{1,2})(?:/(\\d{4}))?(?: (?:às |as )?$HOUR)?$").find(t)?.let { m ->
            var d = LocalDate.of(m.groupValues[3].toIntOrNull() ?: now.year, m.groupValues[2].toInt(), m.groupValues[1].toInt())
            if (m.groupValues[3].isEmpty() && d < now.toLocalDate()) d = d.plusYears(1)
            return d.atTime(time(m.groupValues[4], m.groupValues[5]) ?: LocalTime.of(9, 0))
        }
        Regex("^(?:daqui a|dentro de) (?:(meia) hora|(\\d+|\\p{L}+) (min\\w*|h\\w*|dias?))(?: e (meia))?$").find(t)?.let { m ->
            if (m.groupValues[1].isNotEmpty()) return now.plusMinutes(30)
            val n = m.groupValues[2].toIntOrNull() ?: NUM[m.groupValues[2]] ?: return null
            val half = m.groupValues[4].isNotEmpty()
            return when (m.groupValues[3][0]) {
                'm' -> now.plusMinutes(n.toLong())
                'h' -> now.plusMinutes(n * 60L + if (half) 30 else 0)
                else -> now.plusDays(n.toLong())
            }
        }
        Regex("^(hoje|amanhã|amanha|depois de amanhã|depois de amanha)?(?: ?(?:às|as|à|pelas))? ?$HOUR(?: d[ae] (manhã|manha|tarde|noite))?(?: (amanhã|amanha))?$").find(t)?.let { m ->
            var h = time(m.groupValues[2], m.groupValues[3]) ?: return null
            if (m.groupValues[4].let { it == "tarde" || it == "noite" } && h.hour < 12) h = h.plusHours(12)
            val day = m.groupValues[1] + m.groupValues[5]
            val base = now.toLocalDate().atTime(h)
            return when {
                day.startsWith("depois") -> base.plusDays(2)
                day.startsWith("amanh") -> base.plusDays(1)
                base > now -> base
                day == "hoje" -> null
                else -> base.plusDays(1)
            }
        }
        return when (t) {
            "amanhã", "amanha" -> now.toLocalDate().plusDays(1).atTime(9, 0)
            "hoje" -> now.toLocalDate().atStartOfDay()
            else -> null
        }
    }

    private fun time(h: String, m: String): LocalTime? {
        val hh = h.toIntOrNull() ?: return null
        val mm = m.toIntOrNull() ?: 0
        return if (hh in 0..23 && mm in 0..59) LocalTime.of(hh, mm) else null
    }

    private const val REL = "(?:daqui a|dentro de) (?:meia hora|(?:\\d+|\\p{L}+) (?:minutos?|min|horas?|h|dias?)(?: e meia)?)"
    private const val ABS = "(?:(?:hoje |amanhã |amanha )?(?:às|as|à) \\d{1,2}(?:(?::|h)\\d{2}|h| horas?)?(?: d[ae] (?:manhã|manha|tarde|noite))?(?: amanhã| amanha)?)"

    /** "lembra-me às 18h de ligar ao João" -> (texto, quando). Null se a frase nao for claramente um lembrete com hora. */
    fun reminder(text: String, now: LocalDateTime): Pair<String, LocalDateTime>? {
        val t = text.trim().trimEnd('.', '!')
        if (t.length > 200 || '\n' in t) return null
        val o = RegexOption.IGNORE_CASE
        val a = Regex("^(?:lembra|avisa)[- ]me ($REL|$ABS) (?:de |para |que |do |da )?(.{2,})$", o).find(t)
        val b = Regex("^(?:lembra|avisa)[- ]me (?:de |para |que |do |da )(.{2,}?),? ($REL|$ABS)$", o).find(t)
        val (what, whenText) = when {
            a != null -> a.groupValues[2] to a.groupValues[1]
            b != null -> b.groupValues[1] to b.groupValues[2]
            else -> return null
        }
        val q = parse(whenText, now) ?: return null
        return what.trim().replaceFirstChar { it.uppercase() } to q
    }
}
