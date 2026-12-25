package pt.rui.chatlocal.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.background
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.json.JSONObject
import pt.rui.chatlocal.data.ToolUse

/** Em que passo vai um trabalho num projeto do GitHub: codigo, compilacao, revisao, entrega. */
data class WorkStep(val stage: Int, val text: String, val error: Boolean = false) {
    companion object {
        val NAMES = listOf("Código", "Compilação", "Revisão", "Entrega")
        private val KEYS = listOf("codigo", "compilar", "rever", "entregar")

        /** O que a ferramenta vai fazer; null se nao for trabalho num projeto. */
        fun start(tool: String, title: String): WorkStep? = when {
            !tool.startsWith("github_") -> null
            tool == "github_compilar" -> WorkStep(1, "A preparar a compilação")
            tool == "github_rever" -> WorkStep(2, "A começar a revisão")
            tool == "github_apk" -> WorkStep(3, "A ir buscar o APK")
            else -> WorkStep(0, title.removePrefix("GitHub: ").replaceFirstChar { it.uppercase() })
        }

        /** Como a ferramenta acabou (os conectores comecam sempre a resposta com estas palavras). */
        fun end(tool: String, r: String): WorkStep? = when {
            tool != "github_compilar" && tool != "github_rever" -> null
            r.startsWith("AINDA A ") -> null
            r.startsWith("REVISAO COMPLETA") -> WorkStep(3, "Revisto e pronto")
            r.startsWith("PAROU") -> WorkStep(1, "O GitHub não acabou a compilação", true)
            "PAROU NA ETAPA" in r -> WorkStep(2, "A revisão encontrou o que corrigir", true)
            Regex("^(A COMPILACAO FALHOU|NAO COMPILEI|NAO HA APK|A compilacao terminou)").containsMatchIn(r) -> WorkStep(1, "A compilação falhou", true)
            "FALTA A REVISAO" in r -> WorkStep(1, "APK compilado, falta rever")
            "Compilado com sucesso" in r || "ja estava compilado" in r -> WorkStep(3, "APK pronto")
            else -> null
        }

        /** O passo dito pelo portatil (/estado/passo), se for deste trabalho e nao de um anterior. */
        fun fromLaptop(j: JSONObject, maxAge: Long): WorkStep? {
            val k = KEYS.indexOf(j.optString("etapa"))
            return if (k < 0 || j.optLong("ha", Long.MAX_VALUE) > maxAge) null else WorkStep(k, j.optString("texto"), j.optBoolean("erro"))
        }

        /** Titulo e texto do aviso no fim: null se a resposta nao mexeu em nenhum projeto. */
        fun summary(uses: List<ToolUse>): String? {
            val last = uses.lastOrNull { u -> u.name.startsWith("GitHub: compilar") || u.name.startsWith("GitHub: rever") } ?: return null
            val s = end(if (last.name.startsWith("GitHub: rever")) "github_rever" else "github_compilar", last.result)
            return when {
                last.result.startsWith("AINDA A ") -> "Ficou a meio: o GitHub ainda está a trabalhar"
                s == null -> null
                s.error -> "Ficou por acabar: " + s.text.replaceFirstChar { it.lowercase() }
                else -> s.text
            }
        }
    }
}

@Composable
internal fun WorkStages(w: WorkStep) {
    val c = MaterialTheme.colorScheme
    Column(
        Modifier.fillMaxWidth().padding(vertical = 6.dp).semantics(mergeDescendants = true) { contentDescription = "Etapa ${w.stage + 1} de 4, ${WorkStep.NAMES[w.stage]}: ${w.text}" },
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            WorkStep.NAMES.forEachIndexed { i, n ->
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    val now = i == w.stage
                    Box(Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp)).background(if (now && w.error) c.error else if (i <= w.stage) c.primary else c.outlineVariant))
                    Text(n, style = MaterialTheme.typography.labelSmall, maxLines = 1, fontWeight = if (now) FontWeight.Bold else FontWeight.Normal, color = if (now && w.error) c.error else if (i <= w.stage) c.onSurface else c.onSurfaceVariant)
                }
            }
        }
        Text(w.text, style = MaterialTheme.typography.bodySmall, color = if (w.error) c.error else c.onSurfaceVariant)
    }
}
