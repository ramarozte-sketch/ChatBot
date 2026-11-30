package pt.rui.chatlocal.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.TimeUnit

/** Procura o portatil na rede de casa (quando o endereco mudou, por exemplo ao passar do Wi-Fi para o cabo). */
object LanScan {
    private val http = OkHttpClient.Builder().connectTimeout(1500, TimeUnit.MILLISECONDS).readTimeout(3, TimeUnit.SECONDS).build()

    /** Endereco IPv4 do telemovel no Wi-Fi (ou cabo), ou null se nao estiver numa rede local. */
    fun localIp(ctx: Context): String? {
        val cm = ctx.getSystemService(ConnectivityManager::class.java) ?: return null
        val net = cm.activeNetwork ?: return null
        val caps = cm.getNetworkCapabilities(net) ?: return null
        if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) && !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) return null
        val lp = cm.getLinkProperties(net) ?: return null
        return lp.linkAddresses.map { it.address }.filterIsInstance<Inet4Address>().firstOrNull()?.hostAddress
    }

    private fun isOpenWebUI(ip: String, port: Int): Boolean = runCatching {
        http.newCall(Request.Builder().url("http://$ip:$port/api/config").build()).execute().use { r ->
            r.isSuccessful && r.body?.string().orEmpty().contains("\"name\"") 
        }
    }.getOrDefault(false)

    private fun isLaptop(ip: String, port: Int): Boolean = runCatching {
        http.newCall(Request.Builder().url("http://$ip:$port/ligar/info").build()).execute().use { r ->
            r.isSuccessful && r.body?.string().orEmpty().contains("ia-local")
        }
    }.getOrDefault(false)

    /** Procura o servidor de conectores do portatil (porta 8765). Devolve o IP. */
    suspend fun findLaptop(ctx: Context, port: Int = 8765): String? = withContext(Dispatchers.IO) {
        val me = localIp(ctx) ?: return@withContext null
        val prefix = me.substringBeforeLast('.')
        val sem = Semaphore(48)
        val open = coroutineScope {
            (1..254).map { "$prefix.$it" }.filter { it != me }.map { ip ->
                async { sem.withPermit { runCatching { Socket().use { s -> s.connect(InetSocketAddress(ip, port), 350); ip } }.getOrNull() } }
            }.awaitAll().filterNotNull()
        }
        open.firstOrNull { isLaptop(it, port) }
    }

    /** Devolve "http://IP:8080" do primeiro Open WebUI encontrado na mesma rede (/24). */
    suspend fun find(ctx: Context, port: Int = 8080): String? = withContext(Dispatchers.IO) {
        val me = localIp(ctx) ?: return@withContext null
        val prefix = me.substringBeforeLast('.')
        val sem = Semaphore(48)
        val open = coroutineScope {
            (1..254).map { "$prefix.$it" }.filter { it != me }.map { ip ->
                async {
                    sem.withPermit {
                        runCatching {
                            Socket().use { s -> s.connect(InetSocketAddress(ip, port), 350); ip }
                        }.getOrNull()
                    }
                }
            }.awaitAll().filterNotNull()
        }
        open.firstOrNull { isOpenWebUI(it, port) }?.let { "http://$it:$port" }
    }
}
