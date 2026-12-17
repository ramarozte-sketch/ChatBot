package pt.rui.chatlocal.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

/** Acorda o portatil pela rede de casa ("pacote magico" Wake-on-LAN). */
object WakeOnLan {
    private fun macBytes(mac: String): ByteArray {
        val hex = mac.replace(Regex("[^0-9A-Fa-f]"), "")
        if (hex.length != 12) throw IOException("Endereço MAC inválido: $mac")
        return ByteArray(6) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    fun parseMacs(text: String): List<String> =
        text.split(',', ';', ' ', '\n').map { it.trim() }.filter { it.replace(Regex("[^0-9A-Fa-f]"), "").length == 12 }

    /** [diretos]: IP do portatil na rede de casa. Na espera moderna a placa Wi-Fi responde ao ARP sozinha, por isso o pacote
     *  enviado diretamente ao IP chega mesmo quando o router ou a rede Wi-Fi bloqueiam os pacotes para todos (broadcast). */
    suspend fun send(macs: List<String>, broadcast: String, diretos: List<String> = emptyList()) = withContext(Dispatchers.IO) {
        if (macs.isEmpty()) throw IOException("Falta o endereço MAC do portátil (lê de novo o código QR do instalador).")
        val targets = (listOf(broadcast, "255.255.255.255") + diretos).filter { it.isNotBlank() }.distinct()
        DatagramSocket().use { sock ->
            sock.broadcast = true
            for (mac in macs) {
                val m = macBytes(mac)
                val data = ByteArray(6 + 16 * 6)
                for (i in 0 until 6) data[i] = 0xFF.toByte()
                for (i in 0 until 16) System.arraycopy(m, 0, data, 6 + i * 6, 6)
                repeat(3) {
                    for (t in targets) {
                        val addr = InetAddress.getByName(t)
                        for (port in intArrayOf(9, 7)) runCatching { sock.send(DatagramPacket(data, data.size, addr, port)) }
                    }
                    Thread.sleep(120)
                }
            }
        }
    }
}
