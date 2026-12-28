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
        val q = listOf(pt.rui.chatlocal.ui.Queued("E põe a cobra verde, com olhos"), pt.rui.chatlocal.ui.Queued("Os menus têm de ter botões grandes, porque no telemóvel não se acerta neles com o dedo e isso estraga o jogo todo a quem o experimenta"))
        shot("a-meio") { Column { pt.rui.chatlocal.ui.QueuedMessages(q, {}, {}, {}) } }
    }

    @Test
    fun filme() {
        val scenes = listOf(pt.rui.chatlocal.ui.FilmText.Scene("Um gato laranja acorda numa cama ao sol e espreguiça-se."), pt.rui.chatlocal.ui.FilmText.Scene("O gato salta da cama e corre para a cozinha.", true))
        shot("filme") { Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { pt.rui.chatlocal.ui.FilmEditor("Gato laranja com lenço azul, desenho animado", scenes, true, false, true, {}, {}, {}, {}, true, {}, false, {}, {}) } }
    }

    private fun photo(w: Int, h: Int, a: Int, b: Int) = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { x ->
        Canvas(x).apply { drawColor(a); drawCircle(w / 2f, h / 2f, minOf(w, h) / 3f, android.graphics.Paint().apply { color = b }) }
    }

    @Test
    fun montagem() {
        val red = 0xFFCC0000.toInt(); val blue = 0xFF0000CC.toInt(); val green = 0xFF00AA00.toInt()
        val ph = listOf(photo(400, 300, red, blue), photo(300, 600, blue, green), photo(500, 500, green, red)).map { pt.rui.chatlocal.ui.MontagePhoto(it) }
        // Todas as disposicoes: as fotos nunca se sobrepoem nem saem da imagem, e cada uma fica no seu lugar
        for (l in pt.rui.chatlocal.ui.MontageLayout.entries) for (f in pt.rui.chatlocal.ui.MontageFormat.entries) for (n in 1..6) for (txt in listOf("", "Feliz Natal a toda a família!")) {
            val s = pt.rui.chatlocal.ui.MontageSpec(layout = l, format = f, text = txt, textOnTop = n % 2 == 0)
            val (fr, area) = pt.rui.chatlocal.ui.Montage.frames(s, n, 400)
            assertEquals(n, fr.size)
            fr.forEachIndexed { i, r ->
                assertTrue("$l $f $n $r", r.width() > 12 && r.height() > 12 && r.left >= 0 && r.top >= 0 && r.right <= 400.5f && r.bottom <= 400f * f.h / f.w + 0.5f)
                fr.drop(i + 1).forEach { o -> assertFalse("$l $f $n", android.graphics.RectF.intersects(r, o)) }
                area?.let { assertFalse("texto por cima $l $f $n", android.graphics.RectF.intersects(r, it)) }
            }
        }
        val s = pt.rui.chatlocal.ui.MontageSpec(text = "Feliz Natal!", color = 0xFFB3261E.toInt(), font = pt.rui.chatlocal.ui.MontageFont.SERIF)
        val b = pt.rui.chatlocal.ui.Montage.render(ph, s)
        assertEquals(2048 to 2048, b.width to b.height)
        assertEquals(0xFFB3261E.toInt(), b.getPixel(3, 3))
        val fr = pt.rui.chatlocal.ui.Montage.frames(s, 3, 2048).first
        assertEquals(listOf(blue, green, red), fr.map { b.getPixel(it.centerX().toInt(), it.centerY().toInt()) })
        // Arrastar mostra outra parte, sem nunca deixar buracos
        val r = fr[0]
        val moved = pt.rui.chatlocal.ui.Montage.moved(ph[0], r, 5000f, 0f, 1f)
        assertEquals(0f, moved.fx); assertEquals(0.5f, moved.fy)
        assertEquals(5f, pt.rui.chatlocal.ui.Montage.moved(ph[0], r, 0f, 0f, 99f).zoom)
        val st = pt.rui.chatlocal.ui.MontageState().apply { photos = ph; spec = s.copy(layout = pt.rui.chatlocal.ui.MontageLayout.FEATURE, corner = 0.03f) }
        shot("montagem") { Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { pt.rui.chatlocal.ui.MontageEditor(st) } }
    }

    @Test
    fun passosDoTrabalho() {
        val w = pt.rui.chatlocal.ui.WorkStep
        assertEquals(null, w.start("pc_ler", "x"))
        assertEquals("Alterar código", w.start("github_editar", "GitHub: alterar código")!!.text)
        assertTrue(w.end("github_compilar", "A COMPILACAO FALHOU (r/x, commit 1)")!!.error)
        assertEquals(null, w.end("github_compilar", "AINDA A COMPILAR no GitHub (x)."))
        assertEquals(3, w.end("github_rever", "REVISAO COMPLETA de r/x")!!.stage)
        assertEquals(2, w.end("github_rever", "REVISAO DE r/x (commit 1): PAROU NA ETAPA 1 DE 5, ligacoes: 2 coisa(s)")!!.stage)
        assertEquals("APK compilado, falta rever", w.end("github_compilar", "Compilado com sucesso: r/x. FALTA A REVISAO: x")!!.text)
        assertEquals(null, w.fromLaptop(JSONObject("""{"etapa":"rever","texto":"x","ha":500}"""), 60))
        assertEquals("3 de 5", w.fromLaptop(JSONObject("""{"etapa":"rever","texto":"3 de 5","ha":5}"""), 60)!!.text)
        assertEquals(null, w.fromLaptop(JSONObject("{}"), 60))
        fun use(r: String) = listOf(pt.rui.chatlocal.data.ToolUse("GitHub: compilar e obter APK", "{}", r, true))
        assertEquals("APK pronto", w.summary(use("Compilado com sucesso: r/x. Aqui esta")))
        assertEquals("Ficou por acabar: o GitHub não acabou a compilação", w.summary(use("PAROU: a compilacao")))
        assertEquals(null, w.summary(emptyList()))
        shot("passos") { Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            pt.rui.chatlocal.ui.WorkStages(pt.rui.chatlocal.ui.WorkStep(1, "A compilar no GitHub há 2 min (Compilar)"))
            pt.rui.chatlocal.ui.WorkStages(pt.rui.chatlocal.ui.WorkStep(2, "A revisão encontrou o que corrigir (etapa 3 de 5)", true))
        } }
    }

    @Test
    fun espacoEmDisco() {
        val g = 1_000_000_000L
        val c = PhoneStorage.split(used = 200 * g, appCode = 30 * g, appData = 50 * g, appCache = 10 * g, ext = 90 * g, audio = 2 * g, video = 40 * g, image = 25 * g, extApp = 8 * g, games = 20 * g)
        assertEquals(listOf(40, 50, 20, 25, 38, 10, 17).map { it * g }, c.values.toList())   // videos, apps, jogos, fotos, sistema, caches, outros (com o audio)
        assertEquals(200 * g, c.values.sum())
        assertEquals("1,02 TB", pt.rui.chatlocal.ui.diskSize(1_020_000_000_000)); assertEquals("7,4 GB", pt.rui.chatlocal.ui.diskSize(7_400_000_000))
        val i = PhoneStorage.Info(256 * g, 56 * g, true, c, listOf(PhoneStorage.App("a", "WhatsApp", 21 * g, 900_000_000), PhoneStorage.App("b", "Jogo com um nome bastante comprido para uma linha", 14 * g, 0), PhoneStorage.App("c", "YouTube", 3 * g, 2 * g)))
        assertEquals(3, PhoneStorage.toJson(i).getJSONArray("apps").length())
        shot("disco-telemovel") { androidx.compose.foundation.layout.Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { pt.rui.chatlocal.ui.PhoneDisk(i) } }
        shot("disco-sem-acesso") { Column(Modifier.padding(16.dp)) { pt.rui.chatlocal.ui.PhoneDisk(i.copy(access = false, cats = mapOf("outros" to 200 * g))) } }
        val d = JSONObject("""{"quando":1798100000,"discos":[{"raiz":"C:\\","total":1023000000000,"livre":212000000000,"nao_medido":31000000000,
            "categorias":{"ia":214000000000,"ia_prog":48000000000,"apps":96000000000,"jogos":140000000000,"pessoais":151000000000,"sistema":62000000000,"caches":38000000000,"outros":31000000000},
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
