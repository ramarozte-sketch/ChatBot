package pt.rui.chatlocal.ui

import org.json.JSONArray
import org.json.JSONObject
import java.text.Normalizer

/** Comando rapido: vai direto ao conector, sem passar pelo modelo (mais rapido). */
sealed class QuickAction {
    data class Tool(val name: String, val args: JSONObject, val label: String) : QuickAction()
    data object WakeLaptop : QuickAction()
}

object QuickCommands {
    fun normalize(t: String): String {
        val n = Normalizer.normalize(t.lowercase().trim(), Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "")
        return n.replace(Regex("[^a-z0-9% ]"), " ").replace(Regex("\\s+"), " ").trim()
            .removePrefix("por favor ").removeSuffix(" por favor")
            .replace(Regex("^(ok |ola |hey |kiko )"), "")
    }

    private const val CARRO = "(o )?(carro|tesla)"
    private const val TV = "(a )?(tv|televisao|televisor)"
    private const val CLIMA = "(o )?(ar condicionado|ar|ac|aquecimento|climatizacao|clima)"

    private fun tool(name: String, label: String, vararg kv: Pair<String, Any>) =
        QuickAction.Tool(name, JSONObject().apply { kv.forEach { (k, v) -> put(k, v) } }, label)

    /** "quero que obtenhas o apk mais recente do projeto raspadinha": nome do projeto, ou null se nao for um pedido desses. */
    fun apkProject(n: String): String? {
        if (n.length > 160 || !Regex("\\bapk\\b").containsMatchIn(n)) return null
        if (Regex("\\b(cri\\w*|compil\\w*|ger[ae]\\w*|corrig\\w*|erros?|porque|como|alter\\w*|mud\\w*|ajust\\w*|adicion\\w*|acrescent\\w*|melhor\\w*|troc\\w*|substitu\\w*|remov\\w*|retir\\w*|atualiz\\w*|codigo|commit|analis\\w*|assin\\w*|nao)\\b").containsMatchIn(n)) return null
        if (!Regex("\\b(obt\\w*|descarreg\\w*|sac\\w*|tra(z|gas|zer)|da me|manda\\w*|envi\\w*|coloc\\w*|poe|busc\\w*|arranj\\w*|quero|preciso|instal\\w*|recente|ultim[oa])\\b").containsMatchIn(n)) return null
        val m = Regex("\\b(?:projeto|app|aplicacao|repositorio|repo|jogo)(?: d[aoe])? ([a-z0-9 ]+)").find(n)
            ?: Regex("\\bapk(?: mais recente| recente| atual| final)? d[aoe] ([a-z0-9 ]+)").find(n) ?: return null
        val stop = setOf("e", "mais", "para", "no", "na", "que", "aqui", "por", "com", "mo", "ma", "me", "do", "da", "de", "github", "agora", "se", "ja", "recente", "ultima", "apk", "coloca", "envia", "manda")
        return m.groupValues[1].trim().split(' ').takeWhile { it !in stop }.take(4).joinToString(" ").ifBlank { null }
    }

    fun match(text: String): QuickAction? {
        pt.rui.chatlocal.data.WhenParser.reminder(text, java.time.LocalDateTime.now())?.let { (what, at) ->
            return tool("lembrete_criar", "Criar o lembrete", "texto" to what, "quando" to at.format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")))
        }
        val n = normalize(text)
        // "compila o projeto raspadinha": so compilar, sem alteracoes ao codigo
        if (n.length <= 80) Regex("^(?:quero que )?(?:compila|compiles|recompila|volta a compilar)(?: o apk| a app| o projeto| a aplicacao| o repositorio)?(?: d[aoe])?(?: projeto| app| o| a)? ([a-z0-9 ]+?)(?: e (?:da me|devolve|envia|manda|poe|entrega|instala|coloca)[a-z ]*)?$").find(n)
            ?.groupValues?.get(1)?.takeIf { it.split(' ').size <= 3 && it != "apk" && !Regex("\\b(e|com|para|isto|isso|codigo|agora)\\b").containsMatchIn(it) }
            ?.let { return tool("github_compilar", "Compilar $it no GitHub (pode demorar uns minutos)", "projeto" to it) }
        apkProject(n)?.let { return tool("github_apk", "Ir buscar o APK de $it", "projeto" to it) }
        if (n.isEmpty() || n.length > 80) return null
        fun r(p: String) = Regex("^$p$").matchEntire(n)
        // "poe o portatil em modo economico", "liga o modo desempenho", "modo performance"
        r("(?:(?:poe|mete|liga|ligar|ativa|muda|passa|coloca) )?(?:o (?:portatil|pc|computador) (?:em|no|para|para o) )?(?:(?:o|em|no|para|para o) )?modo (?:de )?(economico|economia|silencioso|poupanca|equilibrado|normal|desempenho|performance|turbo)(?: (?:no|do) (?:portatil|pc|computador))?")
            // Sem dizer "portatil", so as palavras que nao podem ser outra coisa
            ?.takeIf { it.groupValues[1] in setOf("economico", "desempenho", "performance") || Regex("\\b(portatil|pc|computador)\\b").containsMatchIn(n) }
            ?.let { m ->
                val modo = when (m.groupValues[1]) { "equilibrado", "normal" -> "equilibrado"; "desempenho", "performance", "turbo" -> "desempenho"; else -> "economico" }
                return tool("pc_modo_energia", "Pôr o portátil em modo $modo", "modo" to modo)
            }
        r("(tranca|trancar|fecha|fechar) $CARRO")?.let { return tool("tesla_trancas", "Trancar o carro", "trancar" to true) }
        r("(destranca|destrancar|abre|abrir) $CARRO")?.let { return tool("tesla_trancas", "Destrancar o carro", "trancar" to false) }
        r("(liga|ligar|poe|mete) $CLIMA( do carro| no carro)?( a| para| nos)? ?(\\d{2})?( graus)?")?.let { m ->
            val t = m.groupValues[6].toIntOrNull()
            return if (t != null) tool("tesla_climatizacao", "Ligar a climatização a $t °C", "ligar" to true, "temperatura_c" to t)
            else tool("tesla_climatizacao", "Ligar a climatização do carro", "ligar" to true)
        }
        r("(aquece|arrefece|climatiza) $CARRO")?.let { return tool("tesla_climatizacao", "Ligar a climatização do carro", "ligar" to true) }
        r("(desliga|desligar) $CLIMA( do carro| no carro)?")?.let { return tool("tesla_climatizacao", "Desligar a climatização do carro", "ligar" to false) }
        r("(estado do carro|como esta $CARRO|bateria do carro|quanta bateria tem $CARRO|quanta bateria|autonomia do carro|qual a autonomia)")
            ?.let { return tool("tesla_estado", "Estado do carro") }
        r("onde (esta|estacionei|deixei) $CARRO")?.let { return tool("tesla_localizacao", "Onde está o carro") }
        r("(comeca|comecar|inicia|iniciar) (a )?(carregar|carga)( $CARRO| do carro)?|carrega $CARRO")
            ?.let { return tool("tesla_carregamento", "Começar a carregar", "acao" to "iniciar") }
        r("(para|parar) (de )?(carregar|a carga)( $CARRO| do carro)?")?.let { return tool("tesla_carregamento", "Parar o carregamento", "acao" to "parar") }
        r("(poe |mete )?(o )?limite de carga (a|para|nos|em) (\\d{2,3})( %| por cento)?")?.let { m ->
            val v = m.groupValues[4].toInt()
            return tool("tesla_carregamento", "Limite de carga a $v %", "acao" to "limite", "limite_percent" to v)
        }
        r("(abre|abrir) (a )?porta (de|do) carregamento")?.let { return tool("tesla_carregamento", "Abrir a porta de carregamento", "acao" to "abrir_porta") }
        r("(buzina|apita|toca a buzina)")?.let { return tool("tesla_sinal", "Buzinar", "acao" to "buzina") }
        r("(pisca|piscar) (as )?luzes( do carro)?")?.let { return tool("tesla_sinal", "Piscar as luzes", "acao" to "luzes") }
        r("(abre|ventila|ventilar) (as )?janelas( do carro)?")?.let { return tool("tesla_sinal", "Ventilar as janelas", "acao" to "ventilar_janelas") }
        r("(fecha|fechar) (as )?janelas( do carro)?")?.let { return tool("tesla_sinal", "Fechar as janelas", "acao" to "fechar_janelas") }

        r("(liga|ligar|acende) $TV")?.let { return tool("tv_energia", "Ligar a TV", "ligar" to true) }
        r("(desliga|desligar|apaga) $TV")?.let { return tool("tv_energia", "Desligar a TV", "ligar" to false) }
        r("(poe |mete )?(o )?volume da (tv|televisao) (a|em|no|para|nos)? ?(\\d{1,3})")?.let { m ->
            val v = m.groupValues[5].toInt()
            return tool("tv_volume", "Volume da TV a $v", "volume" to v)
        }
        r("(silencia|tira o som da|mute na) $TV")?.let { return tool("tv_volume", "Silenciar a TV", "mudo" to true) }
        r("(abre|abrir|poe) (o |a )?(.{2,30}) na $TV")?.let { m -> return tool("tv_abrir_app", "Abrir ${m.groupValues[3]} na TV", "nome" to m.groupValues[3]) }

        r("(liga|ligar) (a )?(soundbar|barra de som)")?.let { return tool("soundbar_controlo", "Ligar a soundbar", "ligar" to true) }
        r("(desliga|desligar) (a )?(soundbar|barra de som)")?.let { return tool("soundbar_controlo", "Desligar a soundbar", "ligar" to false) }
        r("(poe |mete )?(o )?volume da (soundbar|barra de som) (a|em|no|para|nos)? ?(\\d{1,3})")?.let { m ->
            val v = m.groupValues[5].toInt()
            return tool("soundbar_controlo", "Volume da soundbar a $v", "volume" to v)
        }

        r("(producao solar|solar|paineis|quanto (estao a produzir|esta a produzir|produzem) (os )?(paineis|painel)( solares)?|quanto produziu o solar( hoje)?)")
            ?.let { return tool("solar_producao", "Produção solar") }

        r("(acorda|acordar|liga|ligar) (o )?(portatil|pc|computador)")?.let { return QuickAction.WakeLaptop }
        r("((poe|mete|manda) (o )?(portatil|pc|computador) a dormir|adormece (o )?(portatil|pc|computador)|suspende (o )?(portatil|pc|computador))")
            ?.let { return tool("pc_dormir", "Pôr o portátil a dormir") }
        r("(estado do (portatil|pc|computador)|como esta (o )?(portatil|pc|computador))")?.let { return tool("pc_estado", "Estado do portátil") }
        r("(liberta|libertar|limpa) (a )?(placa grafica|gpu|memoria da placa)")?.let { return tool("pc_libertar_gpu", "Libertar a placa gráfica") }
        return null
    }

    // ---------------- Resultados em texto (sem modelo) ----------------
    private val NAMES = mapOf(
        "bateria_%" to "Bateria", "autonomia_km" to "Autonomia", "carregamento" to "Carregamento",
        "limite_carga_%" to "Limite de carga", "temperatura_interior_c" to "Temperatura interior",
        "temperatura_exterior_c" to "Temperatura exterior", "climatizacao_ligada" to "Climatização",
        "trancado" to "Trancado", "conta_km" to "Conta-quilómetros", "sentinela" to "Sentinela",
        "velocidade_kmh" to "Velocidade", "minutos_para_carga_completa" to "Minutos para carga completa",
        "potencia_atual" to "Potência atual", "energia_hoje" to "Energia hoje", "energia_total" to "Energia total",
    )
    private val UNITS = mapOf(
        "bateria_%" to " %", "autonomia_km" to " km", "limite_carga_%" to " %", "temperatura_interior_c" to " °C",
        "temperatura_exterior_c" to " °C", "conta_km" to " km", "velocidade_kmh" to " km/h",
    )
    private val CHARGING = mapOf("Charging" to "a carregar", "Complete" to "completo", "Disconnected" to "desligado",
        "Stopped" to "parado", "NoPower" to "sem corrente", "Starting" to "a começar")

    private fun value(k: String, v: Any?): String = when (v) {
        is Boolean -> if (v) "sim" else "não"
        null, JSONObject.NULL -> "—"
        else -> (if (k == "carregamento") CHARGING[v.toString()] ?: v.toString() else v.toString()) + (UNITS[k] ?: "")
    }

    private fun line(o: JSONObject, skip: Set<String> = emptySet()): List<String> =
        o.keys().asSequence().filter { it !in skip }.mapNotNull { k ->
            when (val v = o.opt(k)) {
                is JSONObject -> null
                is JSONArray -> null
                else -> "${NAMES[k] ?: k.replace('_', ' ').replaceFirstChar { it.uppercase() }}: ${value(k, v)}"
            }
        }.toList()

    /** Transforma o resultado (muitas vezes JSON) em frases simples. */
    fun format(tool: String, raw: String): String {
        val t = raw.replace(FILE_MARK, "").trim()
        if (tool == "github_compilar") {
            if (t.startsWith("AINDA A COMPILAR")) return "Ainda está a compilar no GitHub. Repete o pedido daqui a um minuto."
            if (t.startsWith("A COMPILACAO FALHOU")) return "A compilação falhou. Escreve \"corrige os erros\" e eu trato disso.\n\n```\n" + t.substringAfter('\n').take(2500) + "\n```"
        }
        val o = runCatching { JSONObject(t) }.getOrNull() ?: return t
        return when (tool) {
            "tesla_estado" -> {
                val parts = mutableListOf<String>()
                o.opt("bateria_%")?.let { parts += "Bateria a $it %" }
                o.opt("autonomia_km")?.let { parts += "$it km de autonomia" }
                o.optString("carregamento").takeIf { it.isNotBlank() }?.let { parts += "carregamento: ${CHARGING[it] ?: it}" }
                if (o.has("trancado")) parts += if (o.optBoolean("trancado")) "trancado" else "destrancado"
                o.opt("temperatura_interior_c")?.let { parts += "$it °C lá dentro" }
                if (o.optBoolean("climatizacao_ligada")) parts += "climatização ligada"
                if (parts.isEmpty()) line(o).joinToString("\n") else parts.joinToString(", ").replaceFirstChar { it.uppercase() } + "."
            }
            "tesla_localizacao" -> {
                val addr = o.optString("address").ifBlank { o.optString("saved_location") }
                if (addr.isNotBlank()) "O carro está em: $addr" +
                    (if (o.has("latitude")) "\nhttps://maps.google.com/?q=${o.opt("latitude")},${o.opt("longitude")}" else "")
                else line(o).joinToString("\n")
            }
            "solar_producao" -> {
                val c = o.optJSONArray("centrais")
                if (c != null && c.length() > 0) (0 until c.length()).joinToString("\n") { i ->
                    val p = c.getJSONObject(i)
                    "${p.optString("central", "Solar")}: agora ${p.opt("potencia_atual") ?: "—"}, hoje ${p.opt("energia_hoje") ?: "—"} kWh"
                } else line(o).joinToString("\n")
            }
            "pc_estado" -> {
                val sv = o.optJSONObject("servicos")
                val parts = mutableListOf<String>()
                sv?.keys()?.forEach { k -> val s = sv.getJSONObject(k); parts += "${s.optString("nome")}: ${if (s.optBoolean("ativo")) "a funcionar" else "parado"}" }
                o.optJSONObject("gpu")?.let { g -> parts += "Placa gráfica: ${g.opt("uso_%")} % de uso, ${g.opt("memoria_mb")} de ${g.opt("memoria_total_mb")} MB" }
                parts.joinToString("\n")
            }
            else -> line(o).joinToString("\n").ifBlank { t }
        }
    }
}
