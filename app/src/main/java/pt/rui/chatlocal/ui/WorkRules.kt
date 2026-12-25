package pt.rui.chatlocal.ui

import pt.rui.chatlocal.data.Message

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
        val out = mutableListOf<Pair<Int, Int>>()     // onde acaba o numero, onde comeca
        var want = 1
        for (m in ITEM.findAll(t)) if (m.groupValues[1].toInt() == want) { out += (m.range.last + 1) to m.range.first; want++ }
        if (out.size < 2) return emptyList()
        return out.mapIndexed { i, (from, _) -> t.substring(from, out.getOrNull(i + 1)?.second ?: t.length).trim().trimEnd(';', ',').replace(Regex("\\s+"), " ").take(300) }.filter { it.isNotBlank() }
    }

    const val START = "O pedido está claro: faz já o trabalho com as ferramentas, sem pedires licença nem descreveres o plano outra vez. Só paras para perguntar se for para apagar alguma coisa, gastar dinheiro, ou se faltar uma escolha que só eu posso fazer; nesse caso escreve só essa pergunta."

    fun check(items: List<String>) = "Antes de acabares, confere o meu pedido ponto a ponto:\n" + items.mapIndexed { i, s -> "${i + 1}. $s" }.joinToString("\n") +
        "\nSe algum ainda não estiver feito, fá-lo agora com as ferramentas, sem perguntar. Quando não faltar nada que consigas fazer, responde com uma linha por ponto, a começar por FEITO ou FALTA, e o que o prova ou o que impediu; no fim, o resultado (APK, se houver). Não escrevas FEITO no que as ferramentas não confirmaram."
}
