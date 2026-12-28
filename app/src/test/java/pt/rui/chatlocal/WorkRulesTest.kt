package pt.rui.chatlocal.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.ToolUse

class WorkRulesTest {
    private fun u(t: String) = Message(role = "user", content = t)
    private val done = Message(role = "assistant", content = "feito", toolUses = listOf(ToolUse("GitHub: alterar código", "{}", "ok", true)))
    private val snake = "Faz estas alterações, uma de cada vez, e confirma cada uma com github_experimentar: 1) o corpo da cobra deve ser um tubo contínuo; 2) em fitCamera deve ser (padTop - padBottom) * 0.5; " +
        "3) aproxima a câmara para a arena ficar maior; 4) as missões diárias devem dar moedas. No fim, compila."

    @Test fun lista() {
        val l = WorkRules.list(listOf(done, u(snake)))
        assertEquals(4, l.size)
        assertEquals("em fitCamera deve ser (padTop - padBottom) * 0.5", l[1])
        assertEquals(4, WorkRules.list(listOf(u(snake), done, u("Avança"))).size)
        assertEquals(4, WorkRules.list(listOf(u(snake), done, u("sim, avança com todas"))).size)
        assertEquals(0, WorkRules.list(listOf(u(snake), done, u("corrige o menu"))).size)
        assertEquals(3, WorkRules.list(listOf(u("Muda no jogo:\n1. cor azul\n2. som\n3. menu"))).size)
        assertEquals(0, WorkRules.list(listOf(u("Usa a versão 1.195 e o Android 13. Muda a cor"))).size)
        assertEquals(0, WorkRules.list(listOf(u("Faz o jogo com 3 vidas"))).size)
    }

    @Test fun variasListas() {
        val t = "Cria um jogo.\nECRÃS\n1. Início\n2. Jogo\n3. Fim\nCOMO TRABALHAR\n1. Plano\n2. Versão mínima\n3. Som\n4. Aspeto\nNO FIM\n1. O botão Jogar começa.\n2. O feixe roda.\n3. Aparecem barcos."
        assertEquals(listOf("O botão Jogar começa.", "O feixe roda.", "Aparecem barcos."), WorkRules.list(listOf(u(t))))
        assertEquals(4, WorkRules.list(listOf(u(snake + " O jogo tem 1. modo zen."))).size)
    }

    @Test fun apkAtrasado() {
        fun t(n: String, r: String = "ok", ok: Boolean = true) = ToolUse(n, "{}", r, ok)
        val edit = t("GitHub: alterar código"); val build = t("GitHub: compilar e obter APK")
        assertTrue(WorkRules.needsBuild(listOf(edit, build, edit), "melhora o jogo"))
        assertFalse(WorkRules.needsBuild(listOf(edit, build), "melhora o jogo"))
        assertFalse(WorkRules.needsBuild(listOf(edit), "muda o texto do README"))
        assertTrue(WorkRules.needsBuild(listOf(edit), "muda a cor e no fim compila"))
        assertTrue(WorkRules.needsBuild(listOf(edit, t("GitHub: compilar e obter APK", "AINDA A compilar")), "x"))
        assertFalse(WorkRules.needsBuild(listOf(build, t("GitHub: alterar código", "NAO gravei: erro")), "x"))
        assertFalse(WorkRules.needsBuild(emptyList(), "compila"))
    }

    @Test fun voltasSemMudarNada() {
        val r = WorkRules.Repeats()
        // Duas medidas alternadas, como no registo de 25/12: a terceira de cada ja nao corre
        assertEquals(listOf(false, false, false, false, true, true, true, true), (0 until 8).map { r.again("github_experimentar", if (it % 2 == 0) "a" else "b") })
        assertEquals(4, r.strikes)
        r.clear()
        assertFalse(r.again("github_experimentar", "a"))
        repeat(5) { assertFalse(r.again("github_compilar", "x")); assertFalse(r.again("casa_estado", "x")) }
    }

    @Test fun animarImagens() {
        for (t in listOf("Anima esta imagem", "anima-a a acenar, 5 segundos", "Dá vida a este desenho", "Faz um vídeo com esta imagem", "cria um vídeo a partir da imagem", "Quero animar o dragão")) assertTrue(t, WorkRules.animates(t))
        for (t in listOf("Muda o fundo para azul", "Põe uma animação no jogo", "Anima o menu da app", "Como se anima uma imagem?", "Estou muito animado", "Faz um vídeo de um barco no mar")) assertFalse(t, WorkRules.animates(t))
    }

    @Test fun filmes() {
        val two = "Quero um filme\nCena 1: um gato acorda\nCena 2 (continua): o gato salta"
        for (t in listOf(two, "Faz um vídeo. Cena 1: um barco parte. Cena 2: anoitece.", "Vídeo com estas sequências:\n1. um cão corre\n2. o cão nada", FilmText.build("gato laranja", listOf(FilmText.Scene("acorda"), FilmText.Scene("salta", true)), true, true)))
            assertTrue(t, WorkRules.film(listOf(u(t))))
        for (t in listOf("Faz um vídeo de um barco", "Resume a parte 1 do livro", "Lista:\n1. leite\n2. pão", "continua", "refaz a cena 2")) assertFalse(t, WorkRules.film(listOf(u(t))))
        val made = Message(role = "assistant", content = "Vou fazer um filme\n*filme-20261228-145230*")
        for (t in listOf("continua", "refaz a cena 2: de noite", "Cena 3: o gato dorme", "tira a cena 1", "para o filme", "Então?", "mostra o filme")) assertTrue(t, WorkRules.film(listOf(u(two), made, u(t))))
        for (t in listOf("que horas são?", "faz uma receita de bolo")) assertFalse(t, WorkRules.film(listOf(u(two), made, u(t))))
        assertEquals("Rápido: filme ao alto.\nEstilo: gato laranja\n\nCena 1: acorda\nCena 2 (continua): salta", FilmText.build(" gato laranja\n", listOf(FilmText.Scene("acorda", true), FilmText.Scene(" "), FilmText.Scene("salta", true)), true, true))
        assertEquals("Filme em qualidade máxima.\n\nCena 1: a\nCena 2: b", FilmText.build("", listOf(FilmText.Scene("a"), FilmText.Scene("b")), false, false, false, true))
        assertEquals("gato salta, com som, 5 segundos", FilmText.build("", listOf(FilmText.Scene("gato salta")), false, false, true))
        assertTrue(WorkRules.film(listOf(u(FilmText.build("", listOf(FilmText.Scene("a cobra"), FilmText.Scene("o rato")), false, false, true)))))
    }

    @Test fun comecarJa() {
        val ask = "Plano: mudar a câmara e o corpo. Queres que avance com tudo?"
        assertTrue(WorkRules.holdsBack(listOf(done, u(snake)), ask))
        assertTrue(WorkRules.holdsBack(listOf(done, u("Melhora o visual do jogo")), "Vou começar pelo fundo e depois a cobra."))
        assertTrue(WorkRules.holdsBack(listOf(u(snake), done, u("Avança")), "Diz-me se avanço."))
        // Perguntas, conversa e respostas a serio ficam como estao
        assertFalse(WorkRules.holdsBack(listOf(done, u("Que melhorias recomendas para o jogo?")), ask))
        assertFalse(WorkRules.holdsBack(listOf(done, u("O jogo já funciona?")), ask))
        assertFalse(WorkRules.holdsBack(listOf(u("Escreve um poema")), ask))
        assertFalse(WorkRules.holdsBack(listOf(done, u("Melhora o jogo")), "O repositório tem dois jogos: Snake e Voltflip. Qual dos dois?"))
        assertFalse(WorkRules.holdsBack(listOf(done, u("Obrigado, o jogo está ótimo")), "Ainda bem!"))
    }
}
