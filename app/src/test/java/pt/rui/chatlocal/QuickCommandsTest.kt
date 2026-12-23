package pt.rui.chatlocal

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import pt.rui.chatlocal.ui.QuickAction
import pt.rui.chatlocal.ui.QuickCommands

@RunWith(RobolectricTestRunner::class)
class QuickCommandsTest {
    private fun modo(t: String) = (QuickCommands.match(t) as? QuickAction.Tool)?.takeIf { it.name == "pc_modo_energia" }?.args?.optString("modo")

    @Test
    fun modosDeEnergia() {
        assertEquals("economico", modo("Põe o portátil em modo económico"))
        assertEquals("desempenho", modo("liga o modo desempenho"))
        assertEquals("desempenho", modo("Muda o portátil para o modo performance"))
        assertEquals("equilibrado", modo("põe o pc no modo normal"))
        assertEquals("economico", modo("modo económico"))
        assertNull(modo("modo normal"))
        assertNull(modo("põe o carro em modo económico no jogo"))
        assertNull(modo("explica o modo desempenho do Legion"))
    }
}
