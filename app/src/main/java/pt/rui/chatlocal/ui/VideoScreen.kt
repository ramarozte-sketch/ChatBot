package pt.rui.chatlocal.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import pt.rui.chatlocal.data.SOUND_VIDEO_MODEL
import pt.rui.chatlocal.data.VIDEO_MODEL

/** O texto que o gerador de videos do portatil percebe: o mesmo que se pode escrever a mao em qualquer conversa. */
object FilmText {
    const val MAX = 20
    data class Scene(val text: String = "", val follows: Boolean = false)

    fun build(look: String, scenes: List<Scene>, fast: Boolean, tall: Boolean, sound: Boolean = false, best: Boolean = false): String {
        val clean = scenes.map { it.copy(text = it.text.replace(Regex("\\s+"), " ").trim()) }.filter { it.text.isNotEmpty() }
        val style = look.replace(Regex("\\s+"), " ").trim()
        if (clean.size == 1) return (if (fast) "Rápido: " else "") + clean[0].text + (if (style.isEmpty()) "" else ". $style") + (if (tall) ", ao alto" else "") + (if (sound) ", com som" else "") + (if (best && !fast) ", qualidade máxima" else "") + ", 5 segundos"
        return (if (fast) "Rápido: filme" else "Filme") + (if (tall) " ao alto" else "") + (if (sound) " com som" else "") + (if (best && !fast) " em qualidade máxima" else "") + "." + (if (style.isEmpty()) "" else "\nEstilo: $style") + "\n\n" +
            clean.mapIndexed { i, s -> "Cena ${i + 1}${if (i > 0 && s.follows) " (continua)" else ""}: ${s.text}" }.joinToString("\n")
    }
}

/** Filmes por cenas (Wan 2.2 no portatil): cada cena da um clipe de 5 segundos e no fim ficam unidos num MP4. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VideoScreen(vm: ChatViewModel, st: UiState, onBack: () -> Unit) {
    var look by rememberSaveable { mutableStateOf("") }
    var scenes by rememberSaveable(stateSaver = listSaver<List<FilmText.Scene>, String>({ l -> l.map { (if (it.follows) "1" else "0") + it.text } }, { l -> l.map { FilmText.Scene(it.drop(1), it[0] == '1') } })) {
        mutableStateOf(listOf(FilmText.Scene(), FilmText.Scene()))
    }
    var fast by rememberSaveable { mutableStateOf(false) }
    var tall by rememberSaveable { mutableStateOf(false) }
    var sound by rememberSaveable { mutableStateOf(true) }
    var best by rememberSaveable { mutableStateOf(false) }
    val canSound = SOUND_VIDEO_MODEL in st.models
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Vídeos") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Voltar") } },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { pad ->
        Column(Modifier.padding(pad).imePadding().fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            FilmEditor(look, scenes, fast, tall, VIDEO_MODEL in st.models, { look = it }, { scenes = it }, { fast = it; if (it) best = false }, { tall = it }, if (canSound) sound else null, { sound = it }, best, { best = it; if (it) fast = false }) {
                if (vm.makeFilm(FilmText.build(look, scenes, fast, tall, canSound && sound, best))) onBack()
            }
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun FilmEditor(
    look: String, scenes: List<FilmText.Scene>, fast: Boolean, tall: Boolean, ready: Boolean,
    onLook: (String) -> Unit, onScenes: (List<FilmText.Scene>) -> Unit, onFast: (Boolean) -> Unit, onTall: (Boolean) -> Unit,
    /** null = o gerador com som (LTX-2.3) nao esta instalado. */
    sound: Boolean? = null, onSound: (Boolean) -> Unit = {}, best: Boolean = false, onBest: (Boolean) -> Unit = {}, onMake: () -> Unit,
) {
    val soft = MaterialTheme.colorScheme.onSurfaceVariant
    val filled = scenes.count { it.text.isNotBlank() }
    Text("Escreve o que acontece em cada cena. O portátil faz 5 segundos de cada uma e une tudo num filme.", style = MaterialTheme.typography.bodyMedium, color = soft)
    OutlinedTextField(look, onLook, Modifier.fillMaxWidth(), label = { Text("Personagens e estilo (igual em todas)") }, placeholder = { Text("Ex.: gato laranja com lenço azul, desenho animado") }, maxLines = 5)
    scenes.forEachIndexed { i, s ->
        fun change(n: FilmText.Scene) = onScenes(scenes.toMutableList().also { it[i] = n })
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Cena ${i + 1}", Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
                if (i > 0) FilterChip(s.follows, { change(s.copy(follows = !s.follows)) }, { Text("Continua a anterior") })
                if (scenes.size > 1) IconButton(onClick = { onScenes(scenes.filterIndexed { k, _ -> k != i }) }) { Icon(Icons.Filled.Close, contentDescription = "Tirar a cena ${i + 1}") }
            }
            OutlinedTextField(s.text, { change(s.copy(text = it)) }, Modifier.fillMaxWidth(), placeholder = { Text(if (sound == true) "Um só movimento. Falas entre aspas: Ana diz: \"Olá\"" else "Um só movimento simples") }, minLines = 2, maxLines = 6)
        }
    }
    if (scenes.size < FilmText.MAX) OutlinedButton(onClick = { onScenes(scenes + FilmText.Scene()) }, modifier = Modifier.fillMaxWidth()) {
        Icon(Icons.Filled.Add, null); Text("  Acrescentar cena")
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(fast, { onFast(!fast) }, { Text("Prova rápida") })
        if (sound != true) FilterChip(best, { onBest(!best) }, { Text("Qualidade máxima") })
        FilterChip(tall, { onTall(!tall) }, { Text("Ao alto") })
        if (sound != null) FilterChip(sound, { onSound(!sound) }, { Text("Com som") })
    }
    Button(onClick = onMake, enabled = filled > 0 && ready, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
        Text(if (filled > 1) "Criar filme (${filled * 5} segundos)" else "Criar vídeo")
    }
    Text(
        if (!ready) "O gerador de vídeos não está disponível. Liga o portátil ou instala-o em Portátil › Escolher modelos a instalar."
        else if (sound == true) "Imagem e som feitos juntos (LTX-2.3). Na conversa o vídeo aparece mudo: o som está no MP4."
        else if (fast) "O mais depressa possível, em tamanho pequeno. O andamento e o filme aparecem numa conversa nova."
        else (if (best) "10 a 25 minutos por cena, com mais detalhe." else "Uns minutos por cena.") + " O andamento e o filme aparecem numa conversa nova, e podes sair da app.",
        style = MaterialTheme.typography.bodySmall, color = soft,
    )
}
