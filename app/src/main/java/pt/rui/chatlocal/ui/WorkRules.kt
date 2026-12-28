package pt.rui.chatlocal.ui

import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.ToolUse

/** Regras para o modelo nao ficar pelo meio: comecar logo quando o pedido e claro, e cumprir uma lista ate ao fim. */
internal object WorkRules {
    /** "sim", "avanca", "continua": vale o pedido de antes. */
    private val GO_ON = Regex("^\\W*(ok|sim|claro|isso|força|bora|podes|avan[cç]ar?|continuar?|segue|prossegue|corrige|faz|todos?|todas?)" +
        "(\\W+(ok|sim|avan[cç]a|continua|faz|corrige|o trabalho|com|isso|tudo|todos|todas|os|as|por favor|ent[aã]o|j[aá]|a fazer|o que falta|de onde ias|em frente))*\\W*$", RegexOption.IGNORE_CASE)
    private val QUESTION = Regex("^\\W*(que|qual|quais|como|porqu[eê]|por que|quando|quanto\\w*|onde|quem|o que|achas|sabes|conheces|explica\\w*|diz-me|diz|valida\\w*|analisa\\w*|verifica\\w*|compara\\w*|sugere\\w*|recomenda\\w*|h[aá]|existe\\w*|consegues|podemos|é|está|estás|e se)\\b", RegexOption.IGNORE_CASE)
    private val PROJECT = Regex("\\b(jogo|app|apk|github|reposit[oó]rio|repo|projeto|c[oó]digo|compil\\w+)\\b", RegexOption.IGNORE_CASE)
    /** Pede licenca ou promete, em vez de fazer. */
    private val WAITS = Regex("\\b(queres que|quer que|posso (avan[cç]ar|come[cç]ar|fazer|aplicar|tratar|seguir)|devo (avan[cç]ar|come[cç]ar|fazer)|avan[cç]o( j[aá])?\\s*\\?|confirmas|d[aá]s-me (luz verde|o ok)|se (quiseres|concordares|estiveres de acordo)|diz(-me)? (que sim|se (queres|posso|avan[cç]o)|«?\"?(avan[cç]a|sim|continua))|" +
        "vou (j[aá] |agora |ent[aã]o )?(come[cç]ar|fazer|corrigir|alterar|tratar|ver|ler|aplicar|mudar|implementar|adicionar|melhorar)|come[cç]o (por|j[aá]|agora))", RegexOption.IGNORE_CASE)
    private val ITEM = Regex("(?:^|[\\n:;.,]|\\s)\\(?(\\d{1,2})\\s?[).:-]\\s+")

    fun usedProject(m: Message) = m.toolUses.any { it.name.startsWith("GitHub") }

    /** O pedido que esta em curso: a ultima mensagem, ou a de antes se esta so disser para avancar. */
    fun request(history: List<Message>): String {
        val mine = history.filter { it.role == "user" }.map { it.content.trim() }
        for (t in mine.asReversed()) if (!GO_ON.matches(t)) return t
        return mine.lastOrNull().orEmpty()
    }

    /** Respondeu so com um plano ou a pedir licenca, quando lhe tinham pedido trabalho num projeto? */
    fun holdsBack(history: List<Message>, answer: String): Boolean {
        val last = history.lastOrNull { it.role == "user" }?.content?.trim().orEmpty()
        val go = GO_ON.matches(last)
        if (last.isEmpty() || last.endsWith("?") || (!go && QUESTION.containsMatchIn(last))) return false
        if (!PROJECT.containsMatchIn(last) && history.none { usedProject(it) }) return false
        if (go && history.none { usedProject(it) } && !PROJECT.containsMatchIn(request(history))) return false
        return WAITS.containsMatchIn(answer.takeLast(500))
    }

    /** Os pontos numerados do pedido em curso (1, 2, 3... por ordem); vazio se nao for uma lista. */
    fun list(history: List<Message>): List<String> {
        val t = request(history)
        if (history.filter { it.role == "user" }.takeLast(3).none { it.content.trim() == t }) return emptyList()     // lista antiga: ja nao e disso que se trata
        // Um pedido grande pode ter varias listas (ecras, etapas, testes no fim): vale a ultima, sem as misturar
        var best = emptyList<Pair<Int, Int>>()
        var out = mutableListOf<Pair<Int, Int>>()     // onde acaba o numero, onde comeca
        for (m in ITEM.findAll(t)) {
            val n = m.groupValues[1].toInt()
            if (n == 1) { if (out.size >= 2) best = out; out = mutableListOf() }
            if (n == out.size + 1) out += (m.range.last + 1) to m.range.first
        }
        if (out.size >= 2) best = out
        return best.mapIndexed { i, (from, _) -> t.substring(from, best.getOrNull(i + 1)?.second ?: t.length).trim().trimEnd(';', ',').replace(Regex("\\s+"), " ").take(300) }.filter { it.isNotBlank() }
    }

    private val CHANGES = setOf("GitHub: alterar código", "GitHub: escrever ficheiro", "GitHub: apagar ficheiro")
    private const val BUILD = "GitHub: compilar e obter APK"
    const val CREATE = "GitHub: criar repositório"
    private val WANTS_BUILD = Regex("\\b(apk|(re)?compil\\w+)\\b", RegexOption.IGNORE_CASE)

    fun changed(u: ToolUse) = u.name in CHANGES && u.ok && !u.result.startsWith("NAO")

    /** Mudou codigo depois da ultima compilacao: o APK que ele tem ja nao e o do codigo atual. */
    fun needsBuild(uses: List<ToolUse>, request: String): Boolean {
        val change = uses.indexOfLast { changed(it) }
        val build = uses.indexOfLast { it.name == BUILD && it.ok && !it.result.startsWith("AINDA A ") }
        return change > build && (uses.any { it.name == BUILD } || WANTS_BUILD.containsMatchIn(request))
    }

    const val COMPILE = "Mudaste código depois da última compilação, por isso o APK não tem essas alterações. Compila já com github_compilar, corrige se der erro e só depois responde."
    const val LAST_STEPS = "Estás no limite de passos desta resposta. Não comeces nada novo nem voltes a medir: compila já o código atual com github_compilar, corrige só o que impedir a compilação e responde com o resultado e o que ficou por fazer."
    const val AGAIN = "NÃO REPETI: já fizeste exatamente isto duas vezes e nada mudou desde então; o resultado está acima. Se há um erro, corrige-o já; se está bem, compila (se mudaste código) e responde. O que não conseguiste confirmar, diz que não testaste."

    private val ANIMATE = Regex("\\b(anima(-[ao]s?|r|da)?|d[aá](-lhe)? (vida|movimento) (a|à|ao|a est[ae]|a ess[ae])|(faz|cria|gera)(-me)? (um )?v[ií]deo (com|a partir|d)\\s?\\w* ?(\\w+ )?(imagem|foto|desenho|fotografia|figura))\\b", RegexOption.IGNORE_CASE)

    /** "Anima esta imagem", "faz um video com este desenho": um pedido curto sobre a imagem que ha, nao codigo com animacoes. */
    fun animates(text: String): Boolean {
        val t = text.trim()
        return t.length in 4..600 && !t.endsWith("?") && !t.startsWith("/") && !PROJECT.containsMatchIn(t) && ANIMATE.containsMatchIn(t)
    }

    private const val SCENE = "(cena|sequ[eê]ncia|parte|plano|clipe?|mini ?filme)"
    private val SCENES = Regex("(^|(?<=[\\n.;!?]))[ \\t>*#_•–-]*$SCENE\\s*(n?[.ºo°]\\s*)?\\d{1,2}[*_ \\t]*(\\([^)\\n]{1,60}\\))?[*_ \\t]*([:.–—-]|\\n)", RegexOption.IGNORE_CASE)
    private val NUMBERED = Regex("(?m)^[ \\t]*(\\d{1,2}\\s*[.)–:-]|[-•*–])[ \\t]*\\S")
    private val FILM_WORD = Regex("\\b(filme|filminho|v[ií]deo|curta(-metragem)?|anima[cç][aã]o)\\b", RegexOption.IGNORE_CASE)
    private val FILM_NEXT = Regex("^\\W*(continu\\w*|retoma\\w*|(mostra|une|junta|v[eê]|quero ver)(-me)?( (tudo|outra vez|de novo|o (filme|resultado|v[ií]deo)|as cenas))*|ent[aã]o|(e |como )*(est[aá]|vai|ficou)( .{0,30})?|j[aá] est[aá]( \\w+)?|(para|p[aá]ra|parar|cancela) o filme)\\W*$|\\b(refa[zç]|repete|faz|muda|altera|corrig|troca|melhora|tira|retira|apaga|remove|corta)\\w*\\s+(a |na )?$SCENE\\s*\\d", RegexOption.IGNORE_CASE)
    val FILM_NAME = Regex("\\bfilme-\\d{8}-\\d{6}\\b")

    /** Um filme escrito por cenas ("Cena 1: ... Cena 2: ..."), ou o seguimento de um feito nesta conversa ("refaz a cena 2", "continua"). */
    fun film(history: List<Message>): Boolean {
        val t = history.lastOrNull { it.role == "user" }?.content?.trim().orEmpty()
        if (t.isEmpty() || t.startsWith("/") || "```" in t) return false
        val scenes = SCENES.findAll(t).toList()
        if (scenes.size >= 2) return FILM_WORD.containsMatchIn(t.take(scenes[0].range.first).ifBlank { t.take(200) })
        val head = t.lineSequence().first()
        if (FILM_WORD.containsMatchIn(head) && Regex("\\b(cenas?|sequ[eê]ncias?)\\b", RegexOption.IGNORE_CASE).containsMatchIn(head) && NUMBERED.findAll(t).count() >= 2) return true
        val before = history.lastOrNull { it.role == "assistant" }?.displayed()?.content.orEmpty()
        return FILM_NAME.containsMatchIn(before) && t.length < 1500 && (scenes.isNotEmpty() || FILM_NEXT.containsMatchIn(t))
    }

    /** Conta as leituras e medidas iguais desde a ultima alteracao, mesmo alternadas com outras. */
    class Repeats {
        private val seen = HashMap<String, Int>()
        var strikes = 0
            private set
        private fun counts(call: String) = call.startsWith("github_") && call != "github_compilar" && call != "github_rever"

        /** Ja se fez isto duas vezes sem nada mudar? */
        fun again(call: String, args: String): Boolean {
            if (!counts(call)) return false
            val k = call + args
            val n = (seen[k] ?: 0) + 1
            seen[k] = n
            if (n > 2) strikes++
            return n > 2
        }

        fun clear() { seen.clear(); strikes = 0 }
    }

    const val START = "O pedido está claro: faz já o trabalho com as ferramentas, sem pedires licença nem descreveres o plano outra vez. Só paras para perguntar se for para apagar alguma coisa, gastar dinheiro, ou se faltar uma escolha que só eu posso fazer; nesse caso escreve só essa pergunta."

    fun check(items: List<String>) = "Antes de acabares, confere o meu pedido ponto a ponto:\n" + items.mapIndexed { i, s -> "${i + 1}. $s" }.joinToString("\n") +
        "\nSe algum ainda não estiver feito, fá-lo agora com as ferramentas, sem perguntar. Quando não faltar nada que consigas fazer, responde com uma linha por ponto, a começar por FEITO ou FALTA, e o que o prova ou o que impediu; no fim, o resultado (APK, se houver). Não escrevas FEITO no que as ferramentas não confirmaram."
}
