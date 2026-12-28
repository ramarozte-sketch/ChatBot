package pt.rui.chatlocal.data

import java.util.UUID

fun newId(): String = UUID.randomUUID().toString()

/** Anexo: imagem (base64 JPEG) ou ficheiro de texto. */
data class Attachment(
    val name: String,
    val mime: String,
    val base64: String? = null,
    val text: String? = null,
) {
    val isImage: Boolean get() = base64 != null
}

/** Fonte usada numa resposta (pesquisa na web ou link lido). */
data class Source(val title: String, val url: String)

/**
 * Conector MCP (servidor "Streamable HTTP"). O conector incorporado ("Conectores do Rui")
 * usa o portatil na porta 8765 quando o URL esta vazio.
 */
data class Connector(
    val id: String = newId(),
    val name: String,
    val url: String,
    /** Chave: "abc" envia "Authorization: Bearer abc"; "Cabecalho: valor" envia esse cabecalho. */
    val auth: String = "",
    val enabled: Boolean = true,
    val builtIn: Boolean = false,
    // Sessao OAuth (servidores MCP que pedem inicio de sessao)
    val oauthClientId: String = "",
    val oauthTokenUrl: String = "",
    val oauthAccess: String = "",
    val oauthRefresh: String = "",
    val oauthExpires: Long = 0,
) {
    val hasOAuth: Boolean get() = oauthAccess.isNotBlank()
}

/** Uso de uma ferramenta (conector) durante uma resposta. */
data class ToolUse(
    val name: String,
    val args: String,
    val result: String,
    val ok: Boolean,
)

/** Uma versao de uma resposta do assistente. */
data class Alt(
    val content: String,
    val thinking: String = "",
    val model: String = "",
    val durationMs: Long = 0,
    val tokens: Int = 0,
    val tokensEstimated: Boolean = true,
    val error: Boolean = false,
)

data class Message(
    val id: String = newId(),
    val role: String, // "user" ou "assistant"
    val content: String,
    val thinking: String = "",
    val attachments: List<Attachment> = emptyList(),
    val model: String = "",
    val error: Boolean = false,
    val createdAt: Long = System.currentTimeMillis(),
    /** Texto escondido enviado ao modelo (resultados da web, paginas lidas). */
    val context: String = "",
    val sources: List<Source> = emptyList(),
    /** Estatisticas da resposta. */
    val durationMs: Long = 0,
    val tokens: Int = 0,
    val tokensEstimated: Boolean = true,
    /** Versoes anteriores desta resposta (gerar de novo). */
    val versions: List<Alt> = emptyList(),
    /** -1 = versao atual; 0..n = versao anterior mostrada. */
    val shown: Int = -1,
    /** Conectores usados nesta resposta. */
    val toolUses: List<ToolUse> = emptyList(),
    /** Imagens geradas nesta resposta (ficheiros da galeria da app). */
    val images: List<String> = emptyList(),
    /** Ficheiros criados nesta resposta e guardados no telemovel. */
    val files: List<String> = emptyList(),
) {
    fun current(): Alt = Alt(content, thinking, model, durationMs, tokens, tokensEstimated, error)

    /** A versao que esta a ser mostrada. */
    fun displayed(): Alt = if (shown in versions.indices) versions[shown] else current()

    val versionCount: Int get() = versions.size + 1
    val versionPosition: Int get() = if (shown in versions.indices) shown + 1 else versionCount
}

data class Conversation(
    val id: String = newId(),
    val title: String,
    val projectId: String? = null,
    val model: String = "",
    val messages: List<Message> = emptyList(),
    val pinned: Boolean = false,
    val updatedAt: Long = System.currentTimeMillis(),
    /** Conversa temporaria: nunca e guardada. */
    val temporary: Boolean = false,
    /** Titulo ja gerado pelo modelo (ou escrito pelo utilizador). */
    val titled: Boolean = false,
    /** Id da conversa no Open WebUI do portatil (sincronizacao). */
    val remoteId: String? = null,
    /** Comecada no chat do PC: os ficheiros ficam no portatil. As outras guardam-nos no telemovel. */
    val fromLaptop: Boolean = false,
    /** Perguntas sugeridas depois da ultima resposta. */
    val followups: List<String> = emptyList(),
    /** Ultima mensagem, titulo e data no portatil quando os dois lados ficaram iguais pela ultima vez. */
    val syncedLeaf: String? = null,
    val syncedTitle: String = "",
    val syncedAt: Long = 0,
    /** Ja nao existe no portatil (foi apagada la): fica so no telemovel e nao volta a ser enviada. */
    val detached: Boolean = false,
)

/** Um facto da memoria, com a hora da ultima alteracao: serve para juntar a lista do telemovel com a do portatil. */
data class MemoryItem(val text: String, val t: Long, val deleted: Boolean = false)

data class ProjectFile(val name: String, val text: String)

/** Projeto: instrucoes e ficheiros que se aplicam a todas as conversas do projeto. */
data class Project(
    val id: String = newId(),
    val name: String,
    val instructions: String,
    val files: List<ProjectFile> = emptyList(),
)

data class SavedPrompt(
    val id: String = newId(),
    val title: String,
    val text: String,
)

/** Rotina: um pedido que a app corre sozinha a uma hora (ou de X em X horas) e mostra numa notificacao. */
data class Routine(
    val id: String = newId(),
    val name: String,
    val prompt: String,
    val hour: Int = 8,
    val minute: Int = 0,
    /** Dias da semana (1 = segunda ... 7 = domingo). */
    val days: Set<Int> = (1..7).toSet(),
    /** 0 = a hora fixa; > 0 = de X em X horas. */
    val everyHours: Int = 0,
    /** So avisa se a resposta nao for "OK". */
    val onlyImportant: Boolean = false,
    val enabled: Boolean = true,
    val lastRun: Long = 0,
    val lastResult: String = "",
)

/** Imagem gerada, guardada na galeria da app. */
data class GeneratedImage(
    val id: String = newId(),
    val file: String,
    val prompt: String,
    val engine: String,
    val width: Int,
    val height: Int,
    val seed: Long,
    val createdAt: Long = System.currentTimeMillis(),
)

enum class ServerType { OPEN_WEBUI, OLLAMA }
enum class ThemeMode { SYSTEM, LIGHT, DARK }
enum class ImageEngine { LOCAL, CLOUD }

enum class ResponseStyle(val label: String, val instruction: String) {
    NORMAL("Normal", ""),
    CONCISO("Conciso", "Responde de forma curta e direta, sem introduções nem resumos finais."),
    EXPLICATIVO("Explicativo", "Explica passo a passo, como um professor paciente, com exemplos simples."),
    FORMAL("Formal", "Usa um tom formal e profissional, com frases completas e bem estruturadas."),
    CODIGO(
        "Só código",
        "Quando o pedido envolver código, responde apenas com o código completo, com comentários mínimos, e termina com uma frase a dizer o que mudou.",
    ),
}

/** Perfil: modelo preferido, temperatura e instrucoes para um tipo de uso. */
enum class Profile(val label: String, val instruction: String, val temperature: Float?, val prefer: String) {
    NORMAL("Normal", "", null, "ANY"),
    CODIGO(
        "Programação",
        "Estás a ajudar o Rui a programar as apps dele (Android em Kotlin/Jetpack Compose e a web app Cockpit em HTML/JavaScript para o browser do Tesla). " +
            "Antes de responder sobre o código das apps, usa a ferramenta projetos_procurar para ver o código real. " +
            "Dá código completo e correto, indica o ficheiro e onde colocar, e explica em poucas frases o que mudou.",
        0.2f, "BIG",
    ),
    RAPIDO("Rápido", "Responde de forma curta e direta.", 0.6f, "FAST"),
    CARRO(
        "Carro",
        "O Rui pode estar a conduzir: responde em 1 a 2 frases curtas, sem listas nem markdown, prontas para serem lidas em voz alta.",
        0.6f, "FAST",
    ),
}

/** Escolha automatica do modelo (rapido para perguntas simples, grande para codigo e analise). */
const val AUTO_MODEL = "✦ Automático"

/** Editor de imagens do portátil (Qwen-Image-Edit), servido pelo Open WebUI. */
const val EDIT_MODEL = "ia_local_media.editar"
const val FLUX3_MODEL = "ia_local_media.flux3"
const val VIDEO_MODEL = "ia_local_media.video"
const val SOUND_VIDEO_MODEL = "ia_local_media.video_som"
const val IMAGE_MODEL = "ia_local_media.imagem_auto"

/** Nome do modelo para mostrar (os do portátil têm nomes técnicos). */
fun modelLabel(id: String): String = when (id) {
    FLUX3_MODEL -> "FLUX 3 (criar e editar)"
    EDIT_MODEL -> "Editar foto (com instruções)"
    "ia_local_media.imagem_auto" -> "Criar imagem (automática)"
    "ia_local_media.imagem" -> "Criar imagem (rápida)"
    "ia_local_media.imagem_flux" -> "Criar imagem (Flux)"
    VIDEO_MODEL -> "Criar vídeo"
    SOUND_VIDEO_MODEL -> "Criar vídeo com som"
    "ia_local_auto.auto" -> "Automático do portátil"
    else -> id
}

/** Prefixo dos modelos da nuvem no seletor de modelos. */
const val CLOUD_PREFIX = "☁ "

data class Settings(
    val baseUrl: String = "",
    val remoteUrl: String = "",
    val apiKey: String = "",
    val serverType: ServerType = ServerType.OPEN_WEBUI,
    val defaultModel: String = "",
    val temperature: Float = 0.6f,
    val globalInstructions: String = "",
    val theme: ThemeMode = ThemeMode.SYSTEM,
    val style: ResponseStyle = ResponseStyle.NORMAL,
    val thinking: Boolean = true,
    val webSearch: Boolean = false,
    val autoReadLinks: Boolean = true,
    val memoryEnabled: Boolean = true,
    val speechRate: Float = 1.0f,
    // Extras de conversa
    val autoTitles: Boolean = true,
    val followups: Boolean = true,
    val notifications: Boolean = true,
    val syncOpenWebUI: Boolean = true,
    // Modelo de reforco na nuvem (API compativel com OpenAI)
    val cloudUrl: String = "",
    val cloudKey: String = "",
    val cloudModel: String = "",
    // GitHub
    val githubToken: String = "",
    val githubRepo: String = "",
    // Imagens
    val imageEngine: ImageEngine = ImageEngine.LOCAL,
    val comfyUrl: String = "",
    val imageCheckpoint: String = "",
    val pollinationsKey: String = "",
    // Conectores (servidor MCP no portatil)
    val connectorsEnabled: Boolean = false,
    val connectorsUrl: String = "",
    val connectorsKey: String = "",
    val confirmActions: Boolean = true,
    // Seguranca
    val lockApp: Boolean = false,
    val lockActions: Boolean = true,
    // Voz natural do portatil (Piper) e imagens no chat
    val naturalVoice: Boolean = false,
    val imagesInChat: Boolean = true,
    val tailscaleIp: String = "",
    // Acordar o portatil pela rede de casa (Wake-on-LAN)
    val laptopMacs: String = "",
    val laptopBroadcast: String = "",
    // Comandos rapidos (sem passar pelo modelo)
    val quickCommands: Boolean = true,
    // Modelos: rapido para tarefas pequenas ("" = automatico), perfil e nuvem de reserva
    val fastModel: String = "",
    val profile: Profile = Profile.NORMAL,
    val cloudFallback: Boolean = true,
    // Ditado pelo portatil (Whisper) e avisos de servicos em baixo
    val whisperDictation: Boolean = false,
    val serviceAlerts: Boolean = false,
    // Conectores do proprio telemovel
    val phoneCalendar: Boolean = false,
    val phoneReminders: Boolean = true,
    val phoneLocation: Boolean = false,
) {
    val isConfigured: Boolean get() = baseUrl.isNotBlank()
    val hasCloud: Boolean get() = cloudUrl.isNotBlank() && cloudModel.isNotBlank()
}
