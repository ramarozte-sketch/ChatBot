package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.jsoup.Jsoup
import java.io.IOException
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

data class SearchResult(val title: String, val url: String, val snippet: String)
data class Page(val title: String, val url: String, val text: String)

/** Pesquisa na web (DuckDuckGo, sem chave) e leitura de paginas. Corre no telemovel. */
class WebTools {
    private val http = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .callTimeout(20, TimeUnit.SECONDS)
        .build()

    private fun request(url: String): Request = Request.Builder()
        .url(url)
        .header("User-Agent", UA)
        .header("Accept-Language", "pt-PT,pt;q=0.9,en;q=0.8")
        .build()

    suspend fun search(query: String, max: Int = 6): List<SearchResult> = withContext(Dispatchers.IO) {
        val url = "https://html.duckduckgo.com/html/?q=" + URLEncoder.encode(query, "UTF-8") + "&kl=pt-pt"
        http.newCall(request(url)).execute().use { r ->
            if (!r.isSuccessful) throw IOException("a pesquisa devolveu o erro ${r.code}")
            val doc = Jsoup.parse(r.body?.string().orEmpty())
            doc.select("div.result")
                .filter { !it.hasClass("result--ad") }
                .mapNotNull { el ->
                    val a = el.selectFirst("a.result__a") ?: return@mapNotNull null
                    val link = cleanLink(a.attr("href"))
                    if (link.isBlank()) null
                    else SearchResult(a.text(), link, el.selectFirst(".result__snippet")?.text().orEmpty())
                }
                .distinctBy { it.url }
                .take(max)
        }
    }

    private fun cleanLink(href: String): String {
        var h = href
        if (h.startsWith("//")) h = "https:$h"
        val uddg = Regex("[?&]uddg=([^&]+)").find(h)?.groupValues?.get(1)
        if (uddg != null) return runCatching { URLDecoder.decode(uddg, "UTF-8") }.getOrDefault("")
        return if (h.startsWith("http") && !h.contains("duckduckgo.com")) h else ""
    }

    suspend fun fetchPage(rawUrl: String, maxChars: Int = 4000): Page = withContext(Dispatchers.IO) {
        val url = if (rawUrl.startsWith("http://") || rawUrl.startsWith("https://")) rawUrl else "https://$rawUrl"
        http.newCall(request(url)).execute().use { r ->
            if (!r.isSuccessful) throw IOException("a página devolveu o erro ${r.code}")
            val type = r.header("Content-Type").orEmpty().lowercase()
            val raw = r.peekBody(1_500_000L).string()
            val looksHtml = type.contains("html") || raw.trimStart().startsWith("<")
            if (looksHtml) {
                val doc = Jsoup.parse(raw, url)
                doc.select("script, style, noscript, svg, nav, footer, header, form, iframe, aside").remove()
                val main = doc.selectFirst("article") ?: doc.selectFirst("main") ?: doc.body()
                val text = main?.text().orEmpty()
                Page(doc.title(), url, text.take(maxChars))
            } else {
                Page("", url, raw.take(maxChars))
            }
        }
    }

    companion object {
        private const val UA =
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
    }
}
