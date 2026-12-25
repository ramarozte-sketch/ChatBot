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
