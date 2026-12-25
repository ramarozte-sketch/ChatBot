package pt.rui.chatlocal

import android.app.Application
import android.os.Looper
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import pt.rui.chatlocal.data.Conversation
import pt.rui.chatlocal.data.Message
import pt.rui.chatlocal.data.Settings
import pt.rui.chatlocal.data.Store
import pt.rui.chatlocal.ui.ChatViewModel

/** A sincronizacao das conversas, com a app verdadeira contra um chat do portatil simulado (que junta o historico como o Open WebUI 0.14). */
@RunWith(RobolectricTestRunner::class)
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class)
class SyncTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()
    private val server = MockWebServer()
    private val chats = LinkedHashMap<String, JSONObject>()
    private val log = java.util.Collections.synchronizedList(mutableListOf<String>())
    private var clock = 1000L
    private var next = 1
    /** Quantas vezes o Ollama falha por falta de memoria na placa antes de responder. */
    private var gpuFails = 0
    private var busy = "[]"
    private var answer = "resposta"
    private var ramFails = 0
    /** Responde sempre com a mesma ferramenta enquanto lha oferecerem. */
    private var toolLoop = false
    private var toolRounds = 0
    private var toolName = "lembrete_listar"
    /** Tempo que o modelo demora a comecar a escrever. */
    private var slow = 0L
    /** O portatil desaparece da rede: a meio da ferramenta (1), do pedido seguinte (2). */
    private var dropTool = 0
    private var dropRound = 0
    @Volatile private var down = false
    private var toolCalls = 0
    /** O que o modelo responde, por ordem: "#nome" pede essa ferramenta, o resto e texto. As ferramentas acabam logo. */
    private val script = java.util.Collections.synchronizedList(mutableListOf<String>())
    private var quickTools = false
    private fun gone(): MockResponse { down = true; Thread { Thread.sleep(3000); down = false }.start(); return MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.DISCONNECT_AFTER_REQUEST) }
    private val asked = java.util.Collections.synchronizedList(mutableListOf<JSONObject>())

    private fun res(o: Any, code: Int = 200) = MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(o.toString())

    @Before
    fun start() {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = synchronized(chats) {
                val p = request.path.orEmpty()
                log += "${request.method} $p"
                val id = p.removePrefix("/api/v1/chats/").substringBefore('/').substringBefore('?')
                when {
                    down -> MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.DISCONNECT_AFTER_REQUEST)
                    p.startsWith("/mcp") -> {
                        val q = JSONObject(request.body.readUtf8())
                        val res = when (q.optString("method")) {
                            "tools/list" -> JSONObject("""{"tools":[{"name":"lembrete_listar_pc","title":"PC","description":"x","inputSchema":{"type":"object","properties":{}},"annotations":{"readOnlyHint":true}},{"name":"github_rever","title":"GitHub: rever","description":"x","inputSchema":{"type":"object","properties":{}},"annotations":{"readOnlyHint":true}},{"name":"github_editar","title":"GitHub: alterar código","description":"x","inputSchema":{"type":"object","properties":{"alteracoes":{"type":"array","items":{"type":"object","required":["procurar"],"properties":{"procurar":{"type":"string"}}}}}},"annotations":{"readOnlyHint":true}}]}""")
                            "tools/call" -> null
                            else -> JSONObject()
                        }
                        if (q.optString("method") == "tools/call") toolCalls++
                        if (res == null && dropTool > 0) { dropTool--; gone() }
                        else if (res == null && (dropRound > 0 || quickTools)) MockResponse().setHeader("Content-Type", "application/json").setBody("""{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"feito no portatil"}]}}""")
                        else if (res == null) MockResponse().setSocketPolicy(okhttp3.mockwebserver.SocketPolicy.NO_RESPONSE)
                        else MockResponse().setHeader("Content-Type", "application/json").setBody(JSONObject().put("jsonrpc", "2.0").put("id", q.optInt("id")).put("result", res).toString())
                    }
                    p == "/api/models" -> res(JSONObject("""{"data":[{"id":"qwen4-q4"}]}"""))
                    p.startsWith("/estado/acao") -> res(JSONObject().put("resultado", "ok"))
                    p.startsWith("/estado/fila") -> MockResponse().setHeader("Content-Type", "application/json").setBody(busy)
                    p == "/api/chat/completions" && gpuFails > 0 -> { gpuFails--; res(JSONObject("""{"error":{"message":"llama-server process has terminated: exit status 0xc0000409: CUDA error: shared object initialization failed"}}"""), 500) }
                    p == "/api/chat/completions" -> {
                        val q = JSONObject(request.body.readUtf8())
                        if (q.optBoolean("stream")) asked += q
                        val line = if (q.optBoolean("stream") && script.isNotEmpty()) script.removeAt(0) else null
                        if (line != null) MockResponse().setHeader("Content-Type", "text/event-stream").setBody("data: " + JSONObject().put("choices", JSONArray().put(JSONObject().put("delta",
                            if (line.startsWith("#")) JSONObject().put("tool_calls", JSONArray().put(JSONObject().put("index", 0).put("id", "c").put("function", JSONObject().put("name", line.drop(1)).put("arguments", "{\"n\":${script.size}}"))))
                            else JSONObject().put("content", line)))) + "\n\ndata: [DONE]\n\n")
                        else if (dropRound == 1 && asked.size == 2) { dropRound = 2; toolLoop = false; gone() }
                        else if (toolLoop && q.optBoolean("stream") && q.has("tools")) {
                            toolRounds++
                            MockResponse().setBodyDelay(slow, java.util.concurrent.TimeUnit.MILLISECONDS).setHeader("Content-Type", "text/event-stream").setBody("data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":0,\"id\":\"c\",\"function\":{\"name\":\"$toolName\",\"arguments\":\"{}\"}}]},\"finish_reason\":\"tool_calls\"}]}\n\ndata: [DONE]\n\n")
                        } else if (q.optBoolean("stream"))
                            MockResponse().setBodyDelay(slow, java.util.concurrent.TimeUnit.MILLISECONDS).setHeader("Content-Type", "text/event-stream").setBody("data: " + JSONObject().put("choices", JSONArray().put(JSONObject().put("delta", JSONObject().put("content", answer)))) + "\n\n" + (if (ramFails > 0) { ramFails--; "data: {\"error\":{\"message\":\"RAM low (956 MiB free < 1024 MiB guard): request stopped\"}}\n\n" } else "data: [DONE]\n\n"))
                        else res(JSONObject("""{"choices":[{"message":{"content":"{}"}}]}"""))
                    }
                    p.startsWith("/api/v1/chats/?") -> res(JSONArray().apply {
                        chats.values.filter { !it.optBoolean("archived") }.forEach { put(JSONObject().put("id", it.getString("id")).put("title", it.getString("title")).put("updated_at", it.getLong("updated_at"))) }
                    })
                    p == "/api/v1/chats/new" -> {
                        val nid = "00000000-0000-0000-0000-%012d".format(next++)
                        val c = JSONObject(request.body.readUtf8()).getJSONObject("chat")
                        chats[nid] = JSONObject().put("id", nid).put("title", c.getString("title")).put("chat", c).put("updated_at", clock++).put("archived", false)
                        res(chats[nid]!!)
                    }
                    p.endsWith("/archive") -> { chats[id]!!.put("archived", !chats[id]!!.getBoolean("archived")); res(chats[id]!!) }
                    p.startsWith("/api/v1/chats/") && chats[id] == null -> res(JSONObject().put("detail", "We could not find what you're looking for :/"), 401)
                    p.startsWith("/api/v1/chats/") && request.method == "GET" -> res(chats[id]!!)
                    p.startsWith("/api/v1/chats/") -> {
                        val c = JSONObject(request.body.readUtf8()).getJSONObject("chat")
                        val old = chats[id]!!.getJSONObject("chat")
                        c.optJSONObject("history")?.let { h ->
                            val m = old.getJSONObject("history").getJSONObject("messages")
                            h.getJSONObject("messages").let { n -> n.keys().forEach { k -> m.put(k, n.get(k)) } }
                            old.getJSONObject("history").put("currentId", h.get("currentId"))
                        }
                        c.optString("title").takeIf { it.isNotBlank() }?.let { old.put("title", it); chats[id]!!.put("title", it) }
                        chats[id]!!.put("updated_at", clock++)
                        res(chats[id]!!)
                    }
                    else -> res(JSONObject(), 404)
                }
            }
        }
        server.start()
        Store(app).saveSettings(Settings(baseUrl = server.url("/").toString().trimEnd('/'), apiKey = "x", defaultModel = "qwen4-q4", autoTitles = false, followups = false, notifications = false))
    }

    @After
    fun stop() { runCatching { server.shutdown() } }

    private fun until(what: String, test: () -> Boolean) {
        val end = System.currentTimeMillis() + 40_000
        while (System.currentTimeMillis() < end) {
            shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(20))
            if (synchronized(chats) { test() }) return
            Thread.sleep(20)
        }
        throw AssertionError("nao aconteceu: $what\n" + log.takeLast(30).joinToString("\n"))
    }

    private fun quiet(vm: ChatViewModel) { vm.syncNow(); val end = System.currentTimeMillis() + 1500; while (System.currentTimeMillis() < end) { shadowOf(Looper.getMainLooper()).idle(); Thread.sleep(20) } }

    private fun path(c: JSONObject): List<String> {
        val h = c.getJSONObject("chat").getJSONObject("history")
        val m = h.getJSONObject("messages")
        val out = ArrayDeque<String>()
        var id: String? = h.optString("currentId")
        while (id != null && m.has(id)) { val o = m.getJSONObject(id); out.addFirst(o.getString("content")); id = if (o.isNull("parentId")) null else o.getString("parentId") }
        return out.toList()
    }

    private fun onPc(chat: JSONObject, vararg texts: String) = synchronized(chats) {
        val h = chat.getJSONObject("chat").getJSONObject("history")
        texts.forEachIndexed { i, t ->
            val id = "pc-$t"
            h.getJSONObject("messages").put(id, JSONObject().put("id", id).put("role", if (i % 2 == 0) "user" else "assistant").put("content", t)
                .put("parentId", if (h.isNull("currentId")) JSONObject.NULL else h.getString("currentId")).put("done", true).put("timestamp", 5))
            h.put("currentId", id)
        }
        chat.put("updated_at", clock++)
    }

    private fun ChatViewModel.say(t: String) { selectModel("qwen4-q4"); assertTrue(send(t)); until("resposta a $t") { !ui.value.streaming } }
    private fun texts(vm: ChatViewModel) = vm.ui.value.current!!.messages.map { it.content }

    @Test
    fun conversaIgualNosDoisLados() {
        val vm = ChatViewModel(app)
        until("modelos") { vm.ui.value.models.isNotEmpty() }
        vm.say("ola")
        until("criada no portatil") { chats.size == 1 && vm.ui.value.current?.remoteId != null }
        val chat = chats.values.first()
        assertEquals(listOf("ola", "resposta"), path(chat))
        // Continua no PC e aparece no telemovel
        onPc(chat, "p1", "p2")
        until("telemovel recebe") { vm.syncNow(); texts(vm).size == 4 }
        assertEquals(listOf("ola", "resposta", "p1", "p2"), texts(vm))
        // Escreve nos dois sem sincronizar pelo meio: ficam as duas partes, iguais nos dois lados
        onPc(chat, "p3", "p4")
        vm.say("t1")
        until("juntou") { texts(vm).size == 8 && path(chat).size == 8 }
        assertEquals(listOf("ola", "resposta", "p1", "p2", "p3", "p4", "t1", "resposta"), texts(vm))
        assertEquals(texts(vm), path(chat))
        // Estavel: sem novidades nao escreve mais nada
        quiet(vm); val n = log.count { it.startsWith("POST") }; quiet(vm); assertEquals(n, log.count { it.startsWith("POST") })
        assertEquals(1, chats.size)
        // Guardado mesmo no telemovel
        assertEquals(8, Store(app).loadConversations().single().messages.size)
        // Corrigir uma mensagem: enquanto escreves, a sincronizacao nao mexe em nada
        val last = vm.ui.value.current!!.messages[6]
        assertEquals("t1", vm.editMessage(last.id))
        quiet(vm)
        assertEquals(6, texts(vm).size)
        vm.say("t1 corrigido")
        until("correcao no portatil") { path(chat).getOrNull(6) == "t1 corrigido" }
        assertEquals(8, path(chat).size)
        assertTrue(chat.getJSONObject("chat").getJSONObject("history").getJSONObject("messages").has(last.id))
        // Eliminar no telemovel arquiva no portatil, e nao volta
        vm.deleteChat(vm.ui.value.current!!.id)
        until("arquivada") { chat.getBoolean("archived") }
        quiet(vm)
        assertTrue(vm.ui.value.conversations.isEmpty())
        assertTrue(chat.getBoolean("archived"))
    }

    @Test
    fun conversaDoPortatil() {
        val c = JSONObject().put("id", "11111111-1111-1111-1111-111111111111").put("title", "Do PC").put("updated_at", clock++).put("archived", false)
            .put("chat", JSONObject().put("title", "Do PC").put("models", JSONArray().put("qwen4-q4")).put("history", JSONObject().put("messages", JSONObject()).put("currentId", JSONObject.NULL)))
        onPc(c, "a", "<details type=\"reasoning\"><summary>x</summary>penso</details>b\n\n\uD83D\uDCC1 [Abrir os ficheiros desta conversa](http://localhost/f)")
        chats[c.getString("id")] = c
        chats["vazia"] = JSONObject(c.toString()).put("id", "vazia").apply { getJSONObject("chat").getJSONObject("history").put("messages", JSONObject()).put("currentId", JSONObject.NULL) }
        chats["teste"] = JSONObject(c.toString()).put("id", "teste").put("title", "[Teste] x")
        val vm = ChatViewModel(app)
        until("importada") { vm.syncNow(); vm.ui.value.conversations.any { it.title == "Do PC" && it.messages.size == 2 } }
        quiet(vm)
        val local = vm.ui.value.conversations.single()
        assertEquals(listOf("a", "b"), local.messages.map { it.content })
        assertTrue(local.fromLaptop)
        // Resposta ainda a ser escrita no PC: espera pelo fim
        onPc(c, "c")
        synchronized(chats) { c.getJSONObject("chat").getJSONObject("history").getJSONObject("messages").getJSONObject("pc-c").put("role", "assistant").put("done", false).put("timestamp", System.currentTimeMillis() / 1000) }
        quiet(vm)
        assertEquals(2, vm.ui.value.conversations.single().messages.size)
        // Apagada no PC (com outras la): fica no telemovel, sem voltar a ser enviada
        vm.openChat(local.id); vm.newChat(); until("modelos") { vm.ui.value.models.isNotEmpty() }
        vm.say("outra")
        until("segunda no portatil") { chats.values.any { it.getString("title") == "outra" } && vm.ui.value.current?.remoteId != null }
        synchronized(chats) { chats.remove(local.remoteId) }
        vm.renameChat(local.id, "Novo nome")
        until("desligada") { vm.ui.value.conversations.any { it.detached } }
        quiet(vm)
        val kept = vm.ui.value.conversations.first { it.id == local.id }
        assertNull(kept.remoteId); assertEquals(2, kept.messages.size)
        assertTrue(chats.values.none { it.getString("title") == "Novo nome" })
    }

    @Test
    fun conversasAntigasEMemoria() {
        val s = Store(app)
        val old = Conversation(title = "Antiga", messages = listOf(Message(role = "user", content = "x"), Message(role = "assistant", content = "y")))
        s.saveConversation(old)
        java.io.File(app.filesDir, "memory.json").writeText("[\"Vivo em Silves\"]")
        val vm = ChatViewModel(app)
        assertEquals(listOf("Vivo em Silves"), vm.ui.value.memory)
        until("enviada") { vm.syncNow(); chats.size == 1 }
        until("marcada") { vm.ui.value.conversations.single().remoteId != null }
        assertEquals(listOf("x", "y"), path(chats.values.first()))
        vm.addMemory("Tenho um Tesla"); vm.removeMemory(0)
        assertEquals(listOf("Tenho um Tesla"), vm.ui.value.memory)
        assertEquals(1, s.loadMemory().count { it.deleted })
        // Chat do portatil reinstalado (nao ha la nenhuma das nossas): volta a enviar
        synchronized(chats) { chats.clear() }
        vm.renameChat(old.id, "Antiga 2")
        until("reenviada") { vm.syncNow(); chats.values.any { it.getString("title") == "Antiga 2" } }
        assertNotNull(vm.ui.value.conversations.single())
    }

    @Test
    fun gravacaoEmSegundoPlano() {
        val s = Store(app)
        val c = Conversation(title = "v0", messages = listOf(Message(role = "user", content = "x")))
        (1..20).forEach { s.saveLater(c.copy(title = "v$it")) }
        s.saveLater(c.copy(id = "apagar")); s.deleteLater("apagar")
        Store.flush()
        assertEquals("v20", s.loadConversations().single().title)
        // Uma mensagem enviada logo ao abrir junta-se as conversas antigas; uma apagada nao volta
        val vm = ChatViewModel(app)
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("logo ao abrir"))
        until("as duas") { !vm.ui.value.streaming && vm.ui.value.conversations.size == 2 }
        vm.deleteChat(c.id); Store.flush()
        until("so uma") { vm.ui.value.conversations.size == 1 && Store(app).loadConversations().none { it.id == c.id } }
    }

    @Test
    fun placaGraficaCheia() {
        val url = server.url("/").toString().trimEnd('/')
        Store(app).saveConnectors(listOf(pt.rui.chatlocal.data.Connector(name = "PC", url = "$url/mcp", auth = "k", builtIn = true)))
        val vm = ChatViewModel(app)
        fun ask(t: String): Message { vm.newChat(); vm.selectModel("qwen3.5:9b"); assertTrue(vm.send(t)); until("fim de $t") { !vm.ui.value.streaming }; return vm.ui.value.current!!.messages.last() }
        fun actions() = synchronized(chats) { log.filter { "/estado/acao" in it }.map { it.substringAfter("a=").substringBefore('&') } }
        gpuFails = 1
        assertEquals("resposta", ask("um").content)
        assertEquals(listOf("gpu"), actions())
        gpuFails = 2
        assertEquals("resposta", ask("dois").content)
        until("qwen4 retomado") { actions() == listOf("gpu", "gpu", "gpu-pesado", "retomar-llama") }
        // Outro pedido a meio no portatil: nao se para o Qwen4, e o erro percebe-se
        gpuFails = 9; busy = """[{"id":"x"}]"""
        val m = ask("tres")
        assertTrue(m.error && "placa gráfica" in m.content && "CUDA" !in m.content)
        assertEquals(1, actions().count { it == "gpu-pesado" })
        gpuFails = 0
    }

    @Test
    fun fotoDeitada() {
        val b = android.graphics.Bitmap.createBitmap(40, 20, android.graphics.Bitmap.Config.ARGB_8888)
        val f = java.io.File(app.cacheDir, "f.jpg"); f.outputStream().use { b.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }
        android.media.ExifInterface(f.path).apply { setAttribute(android.media.ExifInterface.TAG_ORIENTATION, "6"); saveAttributes() }
        val vm = ChatViewModel(app)
        vm.addImage(android.net.Uri.fromFile(f))
        until("anexo") { vm.ui.value.attachments.isNotEmpty() }
        val d = android.util.Base64.decode(vm.ui.value.attachments.single().base64, 0)
        val o = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
        android.graphics.BitmapFactory.decodeByteArray(d, 0, d.size, o)
        assertEquals(20 to 40, o.outWidth to o.outHeight)
    }

    @Test
    fun registo() {
        AppLog.start(app)
        AppLog.i("Authorization: Bearer abcdef123456 e http://x/estado?k=segredo1&s=1 e \"api_key\": \"sk-abcdefgh12345\" e ghp_ABCDEFGH1234567")
        AppLog.e("teste", IllegalStateException("falhou"))
        AppLog.flush()
        val t = AppLog.text()
        listOf("abcdef123456", "segredo1", "abcdefgh12345", "ABCDEFGH1234567").forEach { assertTrue(it, it !in t) }
        assertTrue("IllegalStateException: falhou" in t && "s=1" in t && "app aberta" in t)
        // A app a cair: fica escrito antes de o processo acabar
        val h = Thread.getDefaultUncaughtExceptionHandler()!!
        runCatching { h.uncaughtException(Thread.currentThread(), RuntimeException("rebentou")) }
        assertTrue("A APP FECHOU-SE" in AppLog.text() && "RuntimeException: rebentou" in AppLog.text())
        // O ecra parado: regista-se onde estava
        ChatLocalApp.inForeground = true
        AppLog.watchScreen(300)
        Thread.sleep(1200)
        shadowOf(Looper.getMainLooper()).idle()
        Thread.sleep(300); AppLog.flush()
        ChatLocalApp.inForeground = false
        assertTrue(AppLog.text(), "BLOQUEIO do ecrã" in AppLog.text() && "SyncTest" in AppLog.text())
        assertTrue(AppLog.export(app).readText().contains("Registo do Android"))
    }

    private fun picture(seed: Int): String = android.util.Base64.encodeToString(ByteArray(300_000).also { java.util.Random(seed.toLong()).nextBytes(it) }, android.util.Base64.NO_WRAP)

    @Test
    fun imagensEmFicheiros() {
        val img = "![imagem](data:image/png;base64,${picture(1)})"
        // Uma conversa antiga, com a imagem dentro do texto, passa para ficheiro sem perder nada
        val s = Store(app)
        val old = Conversation(title = "Antiga", messages = listOf(Message(role = "user", content = "desenha"), Message(role = "assistant", content = "*Percebi: x*\n\n$img\n")))
        s.saveConversation(old)
        val vm = ChatViewModel(app)
        until("lida") { vm.ui.value.conversations.any { it.id == old.id } }
        val c = vm.ui.value.conversations.single { it.id == old.id }.messages[1].content
        assertTrue(c.take(200), c.length < 200 && "](midia:" in c)
        assertEquals(old.messages[1].content, pt.rui.chatlocal.data.Media.expand(c))
        assertTrue(java.io.File(app.filesDir, "chats/${old.id}.json").length() < 3000)
        // No portatil fica a imagem inteira, e sincronizar outra vez nao mexe em nada
        until("enviada") { vm.syncNow(); chats.values.any { it.getString("title") == "Antiga" } }
        assertEquals(old.messages[1].content.trim(), path(chats.values.first { it.getString("title") == "Antiga" })[1].trim())
        quiet(vm); val n = log.count { it.startsWith("POST") }; quiet(vm); assertEquals(n, log.count { it.startsWith("POST") })
        // Uma resposta nova com imagem tambem, e uma que vem do PC
        answer = "Aqui esta\n\n![imagem](data:image/jpeg;base64,${picture(2)})\n"
        vm.newChat(); vm.say("outra")
        val m = vm.ui.value.current!!.messages.last().content
        assertTrue(m.take(200), "](midia:" in m && m.length < 200)
        answer = "resposta"
        val pc = JSONObject().put("id", "22222222-1111-1111-1111-111111111111").put("title", "PC").put("updated_at", clock++).put("archived", false)
            .put("chat", JSONObject().put("title", "PC").put("models", JSONArray()).put("history", JSONObject().put("messages", JSONObject()).put("currentId", JSONObject.NULL)))
        onPc(pc, "a", "![x](data:image/png;base64,${picture(3)})"); synchronized(chats) { chats["22222222-1111-1111-1111-111111111111"] = pc }
        until("do PC") { vm.syncNow(); vm.ui.value.conversations.any { it.title == "PC" && it.messages.size == 2 } }
        assertTrue(vm.ui.value.conversations.single { it.title == "PC" }.messages[1].content.startsWith("![x](midia:"))
        // Nada disto se perde ao fechar e abrir
        Store.flush()
        val again = Store(app).loadConversations()
        assertEquals(3, again.size)
        assertEquals(3, java.io.File(app.filesDir, "midia").list()!!.size)
        assertEquals("(imagem)", pt.rui.chatlocal.data.Media.strip(again.single { it.title == "PC" }.messages[1].content))
    }

    @Test
    fun poucaMemoriaNoPortatil() {
        val url = server.url("/").toString().trimEnd('/')
        Store(app).saveConnectors(listOf(pt.rui.chatlocal.data.Connector(name = "PC", url = "$url/mcp", auth = "k", builtIn = true)))
        val vm = ChatViewModel(app)
        ramFails = 1; vm.say("um")
        assertEquals("resposta", vm.ui.value.current!!.messages.last().content)
        assertTrue(synchronized(chats) { log.any { "/estado/acao?a=gpu" in it } })
    }

    @Test
    fun nuncaRespostaVazia() {
        val vm = ChatViewModel(app)
        answer = ""
        vm.say("um")
        assertTrue(vm.ui.value.current!!.messages.last().content.startsWith("O modelo acabou sem escrever"))
        // Sempre a mesma ferramenta: a terceira corta-se, e ele responde com o que tem
        vm.updateSettings { it.copy(connectorsEnabled = true, phoneReminders = true) }
        toolLoop = true; answer = "fiz isto"
        vm.newChat(); vm.say("dois")
        val m = vm.ui.value.current!!.messages.last()
        assertEquals(3, toolRounds)
        assertEquals("fiz isto", m.content)
        // E se nem assim escrever, diz o que foi feito
        answer = ""; toolRounds = 0
        vm.newChat(); vm.say("tres")
        val c = vm.ui.value.current!!.messages.last().content
        assertTrue(c, "(3 vezes)" in c && "continua" in c)
        // Parar: fica escrito que foi parada
        ramFails = 0; toolLoop = false
    }

    private fun msgs(q: JSONObject) = q.getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }

    @Test
    fun mensagemAMeioDeUmTrabalho() {
        val vm = ChatViewModel(app)
        vm.updateSettings { it.copy(connectorsEnabled = true, phoneReminders = true) }
        toolLoop = true; slow = 1500; answer = "acabei"
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("faz o jogo"))
        until("primeiro pedido") { asked.size == 1 }
        assertTrue(vm.send("poe o fundo azul"))
        assertEquals(listOf("poe o fundo azul"), vm.ui.value.queued.map { it.text })
        until("segundo passo") { asked.size == 2 }
        toolLoop = false
        until("fim") { !vm.ui.value.streaming }
        val m = msgs(asked[1])
        assertTrue(m.last().toString(), m.last().getString("role") == "tool" && "poe o fundo azul" in m.last().getString("content"))
        val u = m.last { it.getString("role") == "user" }.getString("content")
        assertTrue(u, "faz o jogo" in u && "poe o fundo azul" in u)
        // Uma so resposta, com o que se acrescentou a vista
        val t = texts(vm)
        assertEquals(2, t.size)
        assertTrue(t[1], "> **Tu, a meio:** poe o fundo azul" in t[1] && t[1].endsWith("acabei"))
        assertTrue(vm.ui.value.queued.isEmpty())
    }

    @Test
    fun enviarJaCortaOQueEstavaAEscrever() {
        val vm = ChatViewModel(app)
        slow = 8_000
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("explica isto"))
        until("pedido") { asked.size == 1 }
        val t0 = System.currentTimeMillis()
        assertTrue(vm.send("em duas linhas")); slow = 0
        vm.deliverNow()
        until("fim") { !vm.ui.value.streaming }
        assertTrue(System.currentTimeMillis() - t0 < 6_000)
        assertEquals(2, asked.size)
        val u = msgs(asked[1]).last().getString("content")
        assertTrue(u, "explica isto" in u && "em duas linhas" in u)
        assertTrue(texts(vm).last(), texts(vm).last().endsWith("resposta"))
    }

    @Test
    fun mensagemDuranteUmaRespostaNormal() {
        val vm = ChatViewModel(app)
        slow = 1500
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("um"))
        until("pedido") { asked.size == 1 }
        assertTrue(vm.send("dois")); assertTrue(vm.send("tres"))
        vm.removeQueued(vm.ui.value.queued.last().id)
        until("segunda resposta") { asked.size == 2 && !vm.ui.value.streaming }
        assertEquals(listOf("um", "resposta", "dois", "resposta"), texts(vm))
    }

    @Test
    fun pararDevolveOTextoACaixa() {
        val vm = ChatViewModel(app)
        slow = 8_000
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("um"))
        until("pedido") { asked.size == 1 }
        assertTrue(vm.send("dois"))
        vm.stop()
        until("parou") { !vm.ui.value.streaming && vm.ui.value.draft == "dois" }
        assertEquals(1, asked.size)
        assertTrue(vm.ui.value.queued.isEmpty())
    }

    @Test
    fun mudarDeConversaNaoPerdeAMensagem() {
        val vm = ChatViewModel(app)
        slow = 1500
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("um"))
        until("pedido") { asked.size == 1 }
        assertTrue(vm.send("dois"))
        vm.newChat()
        until("fim") { asked.size == 2 && !vm.ui.value.streaming }
        assertEquals("dois", msgs(asked[1]).last().getString("content"))
        assertTrue(vm.ui.value.current?.messages.isNullOrEmpty())
    }

    @Test
    fun pararDuranteUmaFerramenta() {
        val url = server.url("/").toString().trimEnd('/')
        Store(app).saveConnectors(listOf(pt.rui.chatlocal.data.Connector(name = "PC", url = "$url/mcp", auth = "k", builtIn = true)))
        val vm = ChatViewModel(app)
        vm.updateSettings { it.copy(connectorsEnabled = true) }
        toolLoop = true; toolName = "lembrete_listar_pc"
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("corre isto"))
        until("ferramenta a correr") { vm.ui.value.status?.startsWith("A usar") == true }
        val t0 = System.currentTimeMillis()
        vm.stop()
        until("parou") { !vm.ui.value.streaming }
        assertTrue(System.currentTimeMillis() - t0 < 5000)
        assertEquals("*Resposta parada.*", vm.ui.value.current!!.messages.last().content.lines().first())
    }

    @Test
    fun ligacaoCaiAMeioERetoma() {
        val url = server.url("/").toString().trimEnd('/')
        Store(app).saveConnectors(listOf(pt.rui.chatlocal.data.Connector(name = "PC", url = "$url/mcp", auth = "k", builtIn = true)))
        val vm = ChatViewModel(app)
        vm.updateSettings { it.copy(connectorsEnabled = true) }
        toolLoop = true; toolName = "lembrete_listar_pc"; dropTool = 1; dropRound = 1; answer = "acabei"
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("corre isto"))
        until("aviso de ligacao perdida") { vm.ui.value.status?.startsWith("Perdi a ligação") == true }
        until("fim") { !vm.ui.value.streaming }
        val m = vm.ui.value.current!!.messages.last()
        assertEquals(1, m.toolUses.size)
        assertEquals("feito no portatil", m.toolUses[0].result)
        assertTrue(toolCalls >= 2)
        assertEquals("acabei", m.content)
        assertEquals("tool", msgs(asked.last()).last().getString("role"))
    }

    private fun withPc(): ChatViewModel {
        val url = server.url("/").toString().trimEnd('/')
        Store(app).saveConnectors(listOf(pt.rui.chatlocal.data.Connector(name = "PC", url = "$url/mcp", auth = "k", builtIn = true)))
        val vm = ChatViewModel(app)
        vm.updateSettings { it.copy(connectorsEnabled = true) }
        vm.selectModel("qwen4-q4")
        return vm
    }

    @Test
    fun comecaLogoEConfereALista() {
        val vm = withPc()
        quickTools = true
        script += listOf("Plano: mudar tudo. Queres que avance?", "#github_editar", "Mudei a cor.", "#github_editar", "FEITO cor\nFEITO som")
        assertTrue(vm.send("No jogo: 1) muda a cor; 2) muda o som"))
        until("fim") { !vm.ui.value.streaming }
        assertTrue(script.isEmpty())
        val m = vm.ui.value.current!!.messages.last()
        assertEquals(2, m.toolUses.size)
        assertTrue(m.content, m.content.endsWith("FEITO cor\nFEITO som"))
        assertTrue(m.content, !m.content.contains("Mudei a cor."))
        assertTrue(msgs(asked[1]).last().getString("content").startsWith("O pedido está claro"))
        assertTrue(msgs(asked[3]).last().getString("content").contains("2. muda o som"))
        val sent = asked[0].getJSONArray("tools").let { l -> (0 until l.length()).map { l.getJSONObject(it).getJSONObject("function") } }.first { it.getString("name") == "github_editar" }
        assertTrue(sent.toString(), sent.getJSONObject("parameters").getJSONObject("properties").getJSONObject("alteracoes").getJSONObject("items").getJSONObject("properties").has("procurar"))
        assertNull(PendingJob.load(app))
    }

    @Test
    fun mensagemLargaARevisao() {
        val vm = withPc()
        script += listOf("#github_rever", "#github_editar", "acabei")
        assertTrue(vm.send("reve o jogo"))
        until("a rever") { vm.ui.value.status?.startsWith("A usar") == true }
        quickTools = true
        val t0 = System.currentTimeMillis()
        assertTrue(vm.send("muda tambem a cor"))
        until("fim") { !vm.ui.value.streaming }
        assertTrue(System.currentTimeMillis() - t0 < 15_000)
        val m = vm.ui.value.current!!.messages.last()
        assertTrue(m.toolUses[0].result, m.toolUses[0].result.startsWith("AINDA A REVER"))
        assertTrue(m.content, m.content.contains("muda tambem a cor") && m.content.endsWith("acabei"))
        assertTrue(log.any { it.contains("pausar-revisao") })
    }

    @Test
    fun retomaDepoisDeOAndroidFecharAApp() {
        val user = Message(role = "user", content = "muda o jogo")
        val conv = Conversation(title = "Jogo", model = "qwen4-q4", messages = listOf(user))
        Store(app).saveConversation(conv)
        val payload = JSONArray("""[{"role":"system","content":"s"},{"role":"user","content":"muda o jogo"},{"role":"assistant","content":"","tool_calls":[{"id":"a","type":"function","function":{"name":"github_editar","arguments":"{}"}}]},{"role":"tool","tool_call_id":"a","content":"Commit abc"}]""")
        PendingJob(conv.id, "qwen4-q4", "resp1", "Mudei a cor.\n\n", listOf(pt.rui.chatlocal.data.ToolUse("GitHub: alterar código", "{}", "Commit abc", true)), payload.toString(), 1, "Executar no PC").save(app)
        quickTools = true
        script += listOf("#github_rever", "ficou pronto")
        ChatLocalApp.inForeground = true
        try {
            val vm = withPc()
            until("retomou e acabou") { script.isEmpty() && !vm.ui.value.streaming }
            val m = vm.ui.value.current!!.messages
            assertEquals(2, m.size)
            assertEquals("resp1", m[1].id)
            assertEquals(2, m[1].toolUses.size)
            assertTrue(m[1].content, m[1].content.startsWith("Mudei a cor.") && m[1].content.endsWith("ficou pronto"))
            val q = msgs(asked[0])
            assertEquals("Commit abc", q[q.size - 2].getString("content"))
            assertTrue(q.last().getString("content").contains("Executar no PC"))
        } finally { ChatLocalApp.inForeground = false }
        until("ficheiro limpo") { PendingJob.load(app) == null }
    }

    @Test
    fun aPerguntaFicaGuardadaAntesDaResposta() {
        val vm = ChatViewModel(app)
        slow = 3000
        vm.selectModel("qwen4-q4"); assertTrue(vm.send("nao me percas"))
        until("pedido") { asked.size == 1 }
        Store.flush()
        assertEquals("nao me percas", Store(app).loadConversations().single().messages.single().content)
        assertNotNull(PendingJob.load(app))
        until("fim") { !vm.ui.value.streaming }
        until("limpo") { PendingJob.load(app) == null }
    }
}
