package pt.rui.chatlocal.data

/**
 * Junta a conversa do telemovel com a do chat do portatil sem perder mensagens de nenhum lado.
 * As mensagens tem o mesmo id nos dois sitios; no portatil formam uma arvore (cada uma sabe qual e a anterior).
 */
object SyncMerge {
    /**
     * @property order ids pela ordem em que ficam no telemovel
     * @property push mensagens a acrescentar no portatil: (id, id da anterior)
     * @property leaf ultima mensagem da conversa nos dois lados
     * @property moved o portatil tem de mudar de ultima mensagem (ainda que nao haja mensagens novas)
     */
    data class Plan(val order: List<String>, val push: List<Pair<String, String?>>, val leaf: String?, val moved: Boolean)

    /**
     * @param local ids no telemovel, por ordem
     * @param remotePath ids da conversa visivel no portatil, por ordem
     * @param remoteAll todos os ids guardados no portatil (inclui respostas substituidas)
     * @param lastLeaf ultima mensagem quando ficaram iguais pela ultima vez (null = nunca)
     */
    fun plan(local: List<String>, remotePath: List<String>, remoteAll: Set<String>, lastLeaf: String?): Plan {
        val remoteLeaf = remotePath.lastOrNull()
        val fresh = local.filter { it !in remoteAll }
        if (local.isEmpty()) return Plan(remotePath, emptyList(), remoteLeaf, false)
        val localChanged = fresh.isNotEmpty() || (lastLeaf != null && local.last() != lastLeaf)
        val remoteChanged = remoteLeaf != null && remoteLeaf != lastLeaf && remoteLeaf !in local
        if (remoteChanged && !localChanged) return Plan(remotePath, emptyList(), remoteLeaf, false)
        // So o telemovel mudou: vale a ordem dele. Mudaram os dois: primeiro o que se escreveu no portatil, a seguir o do telemovel
        val order = if (remoteChanged) remotePath + fresh else local
        val push = fresh.map { id -> id to order.getOrNull(order.indexOf(id) - 1) }
        return Plan(order, push, order.last(), order.last() != remoteLeaf)
    }
}
