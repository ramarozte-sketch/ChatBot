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
)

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
)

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

enum class ServerType { OPEN_WEBUI, OLLAMA }
enum class ThemeMode { SYSTEM, LIGHT, DARK }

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

data class Settings(
    val baseUrl: String = "",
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
) {
    val isConfigured: Boolean get() = baseUrl.isNotBlank()
}
