package pt.rui.chatlocal.ui

import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

/** Modo de voz em ecra inteiro: ouvir -> responder -> falar -> ouvir outra vez. */
@Composable
fun VoiceOverlay(vm: ChatViewModel, st: UiState) {
    val ctx = LocalContext.current
    // Maos-livres (ex.: no carro): o ecra nao se apaga enquanto o modo de voz esta aberto
    val view = LocalView.current
    DisposableEffect(Unit) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
    val recognizer = remember {
        if (SpeechRecognizer.isRecognitionAvailable(ctx)) SpeechRecognizer.createSpeechRecognizer(ctx) else null
    }
    var partial by remember { mutableStateOf("") }
    var level by remember { mutableFloatStateOf(0f) }

    DisposableEffect(Unit) {
        onDispose { recognizer?.destroy() }
    }

    DisposableEffect(st.voice, st.listenTick) {
        val listening = st.voice == VoiceState.LISTENING
        if (listening) {
            if (recognizer == null) {
                vm.voiceUnavailable()
            } else {
                partial = ""
                recognizer.setRecognitionListener(object : RecognitionListener {
                    override fun onReadyForSpeech(params: Bundle?) {}
                    override fun onBeginningOfSpeech() {}
                    override fun onRmsChanged(rmsdB: Float) {
                        level = ((rmsdB + 2f) / 12f).coerceIn(0f, 1f)
                    }
                    override fun onBufferReceived(buffer: ByteArray?) {}
                    override fun onEndOfSpeech() {
                        level = 0f
                    }
                    override fun onError(error: Int) {
                        level = 0f
                        when (error) {
                            SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> vm.onVoiceResult("")
                            SpeechRecognizer.ERROR_CLIENT -> {}
                            else -> vm.onVoiceError(error)
                        }
                    }
                    override fun onResults(results: Bundle?) {
                        val txt = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                        if (txt.isNotBlank()) partial = txt
                        vm.onVoiceResult(txt)
                    }
                    override fun onPartialResults(partialResults: Bundle?) {
                        val txt = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                        if (!txt.isNullOrBlank()) partial = txt
                    }
                    override fun onEvent(eventType: Int, params: Bundle?) {}
                })
                val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-PT")
                    putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    // Deixa fazer pausas a meio da frase sem cortar (por defeito parava ao fim de ~1 s de silencio)
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1800L)
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1500L)
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 1500L)
                }
                recognizer.startListening(intent)
            }
        }
        onDispose {
            if (listening) recognizer?.cancel()
        }
    }

    val pulse by rememberInfiniteTransition(label = "pulso").animateFloat(
        initialValue = 0.92f,
        targetValue = 1.06f,
        animationSpec = infiniteRepeatable(tween(900), RepeatMode.Reverse),
        label = "escala",
    )
    val target = when (st.voice) {
        VoiceState.LISTENING -> 1f + level * 0.45f
        VoiceState.THINKING -> pulse * 0.95f
        VoiceState.SPEAKING -> pulse
        else -> 0.85f
    }
    val scale by animateFloatAsState(targetValue = target, label = "circulo")

    val status = when (st.voice) {
        VoiceState.LISTENING -> "A ouvir…"
        VoiceState.PAUSED -> st.voiceInfo ?: "Toca no círculo para falar"
        VoiceState.THINKING -> st.status ?: "A pensar…"
        VoiceState.SPEAKING -> "A falar… toca para interromper"
        VoiceState.OFF -> ""
    }
    val lastAnswer = st.current?.messages?.lastOrNull { it.role == "assistant" }?.content.orEmpty()
    val shown = when (st.voice) {
        VoiceState.LISTENING, VoiceState.PAUSED -> partial
        else -> speakable(lastAnswer).takeLast(400)
    }

    Dialog(onDismissRequest = vm::stopVoice, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(color = Color(0xFF1C1B1A), modifier = Modifier.fillMaxSize()) {
            Column(
                Modifier.fillMaxSize().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        st.selectedModel,
                        color = Color.White.copy(alpha = 0.6f),
                        style = MaterialTheme.typography.labelLarge,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    IconButton(onClick = vm::stopVoice) {
                        Icon(Icons.Filled.Close, contentDescription = "Terminar", tint = Color.White)
                    }
                }
                Spacer(Modifier.weight(1f))
                Box(
                    Modifier
                        .size(190.dp)
                        .graphicsLayer { scaleX = scale; scaleY = scale }
                        .clip(CircleShape)
                        .background(Brush.radialGradient(listOf(Color(0xFFF0B896), Color(0xFFD97757), Color(0xFFB4532F))))
                        .clickable {
                            when (st.voice) {
                                VoiceState.PAUSED, VoiceState.SPEAKING -> vm.resumeListening()
                                else -> {}
                            }
                        },
                )
                Spacer(Modifier.height(36.dp))
                Text(status, color = Color.White, style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
                Spacer(Modifier.height(14.dp))
                Text(
                    shown,
                    color = Color.White.copy(alpha = 0.7f),
                    style = MaterialTheme.typography.bodyMedium,
                    textAlign = TextAlign.Center,
                    maxLines = 6,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.weight(1f))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (st.voice == VoiceState.SPEAKING || st.voice == VoiceState.PAUSED) {
                        OutlinedButton(onClick = vm::resumeListening) {
                            Text(if (st.voice == VoiceState.SPEAKING) "Interromper" else "Falar", color = Color.White)
                        }
                    }
                    Button(
                        onClick = vm::stopVoice,
                        colors = ButtonDefaults.buttonColors(containerColor = Color.White.copy(alpha = 0.15f)),
                    ) { Text("Terminar", color = Color.White) }
                }
            }
        }
    }
}
