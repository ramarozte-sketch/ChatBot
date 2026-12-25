package pt.rui.chatlocal

import android.app.AlarmManager
import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import pt.rui.chatlocal.data.Connector
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.Store
import pt.rui.chatlocal.data.ThemeMode
import pt.rui.chatlocal.ui.ChatApp
import pt.rui.chatlocal.ui.ChatViewModel
import pt.rui.chatlocal.ui.LaptopConnectors
import pt.rui.chatlocal.ui.PhoneConnectors
import pt.rui.chatlocal.ui.theme.ChatLocalTheme
import java.io.File

/** Abre os ecras novos com dados de exemplo (as imagens ficam em app/build/ecras) e experimenta os lembretes. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class, qualifiers = "w400dp-h860dp-xhdpi")
class ScreensTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()

    private fun idle(ms: Long) { val end = System.currentTimeMillis() + ms; while (System.currentTimeMillis() < end) { shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(20)); Thread.sleep(20) } }

    private fun shot(name: String, content: @Composable () -> Unit) {
        val a = Robolectric.buildActivity(ComponentActivity::class.java).setup().get()
        a.setTheme(android.R.style.Theme_Material_Light_NoActionBar)
        a.setContent { ChatLocalTheme(ThemeMode.LIGHT) { Surface { content() } } }
        idle(1200)
        val v = a.window.decorView
        val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
        v.draw(Canvas(b))
        File("build/ecras").apply { mkdirs() }.resolve("$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
        File("build/ecras/$name.jpg").outputStream().use { Bitmap.createScaledBitmap(b, b.width * 3 / 4, b.height * 3 / 4, true).compress(Bitmap.CompressFormat.JPEG, 70, it) }
        assertTrue("ecra $name vazio", (0 until b.width step 7).flatMap { x -> (0 until b.height step 11).map { y -> b.getPixel(x, y) } }.toSet().size > 8)
    }

    @Test
    fun ecras() {
        org.junit.Assume.assumeTrue("demora 7 minutos: so com ECRAS=1", System.getenv("ECRAS") == "1")
        val connectors = javaClass.getResource("/conectores.json")!!.readText()
        val server = MockWebServer()
        var asked = 0
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val p = request.path.orEmpty()
                fun j(s: String) = MockResponse().setHeader("Content-Type", "application/json").setBody(s)
                return when {
                    p == "/api/models" -> j("""{"data":[{"id":"qwen4-q4"},{"id":"ia_local_auto.auto"}]}""")
                    p == "/estado/conectores" -> j(connectors)
                    p == "/estado/fila" -> { asked++; j("""[{"id":"abc","pedido":"Cria um jogo de futebol 3D","origem":"portatil","conversa":"zzz","fase":"a responder","segundos":130,"tipo":"texto"}]""") }
                    p == "/api/chat/completions" -> MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.NO_RESPONSE)
                    else -> MockResponse().setResponseCode(404).setBody("{}")
                }
            }
        }
        server.start()
        val url = server.url("/").toString().trimEnd('/')
        Store(app).apply {
            saveSettings(Settings(baseUrl = url, apiKey = "x", defaultModel = "qwen4-q4", syncOpenWebUI = false, notifications = false))
            saveConnectors(listOf(Connector(name = "Conectores do Rui (portátil)", url = "$url/mcp", auth = "k", builtIn = true)))
        }
        val vm = ChatViewModel(app)
        idle(1500)
        shot("conectores") {
            Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                PhoneConnectors(Settings(phoneCalendar = true)) { }
                LaptopConnectors(vm)
            }
        }
        vm.selectModel("qwen4-q4")
        assertTrue(vm.send("Que tempo faz amanhã?"))
        idle(6500)
        assertTrue("nao perguntou pela fila", asked > 0)
        assertEquals("abc", vm.ui.value.laptopBusy?.first)
        shot("fila") { ChatApp(vm, null) }
        shot("orbe") { Column(Modifier.padding(20.dp)) { pt.rui.chatlocal.ui.ThinkingOrb(Modifier.size(200.dp)); pt.rui.chatlocal.ui.ThinkingText(null) } }
        vm.stop()
        idle(1000)
        assertEquals(null, vm.ui.value.laptopBusy)
        server.shutdown()
    }

    @Test
    fun mensagemAMeio() {
        val server = MockWebServer()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = when (request.path) {
                "/api/models" -> MockResponse().setHeader("Content-Type", "application/json").setBody("""{"data":[{"id":"qwen4-q4"}]}""")
                "/api/chat/completions" -> MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.NO_RESPONSE)
                else -> MockResponse().setResponseCode(404).setBody("{}")
            }
        }
        server.start()
        Store(app).saveSettings(Settings(baseUrl = server.url("/").toString().trimEnd('/'), apiKey = "x", defaultModel = "qwen4-q4", syncOpenWebUI = false, notifications = false, connectorsEnabled = false))
        val vm = ChatViewModel(app)
        idle(800)
        vm.selectModel("qwen4-q4")
        assertTrue(vm.send("Melhora o jogo da cobra"))
        idle(500)
        assertTrue(vm.send("E põe a cobra verde, com olhos"))
        shot("a-meio") { ChatApp(vm, "Mais uma coisa") }
        vm.stop(); idle(500)
        server.shutdown()
    }

    @Test
    fun espacoEmDisco() {
        val g = 1_000_000_000L
        val c = PhoneStorage.split(used = 200 * g, appCode = 30 * g, appData = 50 * g, appCache = 10 * g, ext = 90 * g, audio = 2 * g, video = 40 * g, image = 25 * g, extApp = 8 * g)
        assertEquals(listOf(70, 25, 38, 10, 40, 2, 15).map { it * g }, c.values.toList())   // apps, fotos, sistema, caches, videos, audio, outros
        assertEquals(200 * g, c.values.sum())
        assertEquals("1,02 TB", pt.rui.chatlocal.ui.diskSize(1_020_000_000_000)); assertEquals("7,4 GB", pt.rui.chatlocal.ui.diskSize(7_400_000_000))
        val i = PhoneStorage.Info(256 * g, 56 * g, true, c, listOf(PhoneStorage.App("a", "WhatsApp", 21 * g, 900_000_000), PhoneStorage.App("b", "Jogo com um nome bastante comprido para uma linha", 14 * g, 0), PhoneStorage.App("c", "YouTube", 3 * g, 2 * g)))
        assertEquals(3, PhoneStorage.toJson(i).getJSONArray("apps").length())
        shot("disco-telemovel") { androidx.compose.foundation.layout.Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { pt.rui.chatlocal.ui.PhoneDisk(i) } }
        shot("disco-sem-acesso") { Column(Modifier.padding(16.dp)) { pt.rui.chatlocal.ui.PhoneDisk(i.copy(access = false, cats = mapOf("outros" to 200 * g))) } }
        val d = JSONObject("""{"quando":1798100000,"discos":[{"raiz":"C:\\","total":1023000000000,"livre":212000000000,"nao_medido":31000000000,
            "categorias":{"ia":214000000000,"ia_prog":48000000000,"apps":236000000000,"pessoais":151000000000,"sistema":62000000000,"caches":38000000000,"outros":31000000000},
            "pastas":[{"n":"ChatBotIA","b":262000000000,"c":"ia_prog","f":[{"n":"IA-Local","b":262000000000,"c":"ia_prog","f":[]}]},{"n":"Users","b":290000000000,"c":"outros","f":[]}],
            "maiores":[{"p":"C:\\ChatBotIA\\IA-Local\\modelos-q4\\qwen4.basalt","b":36000000000,"c":"ia","t":1}]}]}""")
        shot("disco-portatil") { Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { pt.rui.chatlocal.ui.LaptopDisk(d) } }
    }

    @Test
    fun lembretes() = runBlocking {
        val s = Settings()
        val names = PhoneTools.tools(app, s).map { it.name }
        assertEquals(listOf("lembrete_criar", "lembrete_listar", "lembrete_apagar"), names)
        val (msg, ok) = PhoneTools.call(app, "lembrete_criar", JSONObject().put("texto", "ligar ao João").put("quando", "daqui a 20 minutos"))
        assertTrue(msg, ok)
        val alarms = shadowOf(app.getSystemService(AlarmManager::class.java))
        assertEquals(1, alarms.scheduledAlarms.size)
        assertTrue(PhoneTools.call(app, "lembrete_listar", JSONObject()).first.contains("ligar ao João"))
        // O alarme toca: notificacao, e o lembrete sai da lista
        shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        app.getSystemService(android.app.NotificationManager::class.java).createNotificationChannel(android.app.NotificationChannel(Reminders.CHANNEL, "L", 4))
        val r = Reminders.load(app).single()
        ReminderReceiver().onReceive(app, android.content.Intent("pt.rui.chatlocal.LEMBRETE").setData(android.net.Uri.parse("lembrete:${r.id}")))
        assertEquals(1, shadowOf(app.getSystemService(android.app.NotificationManager::class.java)).size())
        assertTrue(Reminders.load(app).isEmpty())
        // Passado e sem sentido: recusa
        assertFalse(PhoneTools.call(app, "lembrete_criar", JSONObject().put("texto", "x").put("quando", "2020-01-01 10:00")).second)
        assertFalse(PhoneTools.call(app, "lembrete_criar", JSONObject().put("texto", "x")).second)
        // Sem permissao nao ha agenda nem localizacao, mesmo com o interruptor ligado
        assertEquals(3, PhoneTools.tools(app, s.copy(phoneCalendar = true, phoneLocation = true)).size)
    }
}
