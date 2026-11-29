# Chat Local

App Android para conversar com o modelo de IA do portátil (Ollama + Open WebUI), com uma interface ao estilo de um assistente de chat moderno.

## Funcionalidades

**Conversa**
- Respostas em tempo real, botão para parar, gerar de novo, editar e reenviar
- Markdown com títulos, listas, tabelas e código com **realce de sintaxe**
- Raciocínio do modelo em secção recolhível; botão para desligar o raciocínio (respostas rápidas)
- Estilos de resposta: Normal, Conciso, Explicativo, Formal, Só código
- Velocidade de cada resposta (tokens/s e tempo)

**Artefactos**
- Blocos HTML/SVG com botão ▶ para **pré-visualizar** em ecrã inteiro
- Guardar qualquer bloco de código como ficheiro

**Web**
- **Pesquisa na web** (DuckDuckGo) com fontes numeradas e clicáveis
- Links colados na mensagem são lidos automaticamente; anexar página web por link

**Voz**
- **Modo de voz** contínuo: falas, o modelo responde em voz alta, volta a ouvir
- Ditado por voz e botão "Ler em voz alta" em cada resposta

**Memória e organização**
- **Memória**: factos sobre ti enviados em todas as conversas ("lembra-te que…")
- **Projetos** com instruções e ficheiros de conhecimento
- Prompts guardados (escreve `/` no chat)
- **Conversa temporária** (não fica guardada)
- Histórico: procurar, fixar, renomear, eliminar, partilhar, exportar `.md`

**Anexos**
- Câmara, imagens (modelos com visão), ficheiros de código/texto
- Partilhar texto, imagens ou ficheiros de outra app para o Chat Local

## Compilar (GitHub Actions)

1. Cria um repositório no GitHub (ex.: `ChatLocal`).
2. Envia o conteúdo desta pasta (incluindo `.github`), ou envia só o `ChatLocal.zip` e o ficheiro `.github/workflows/build.yml`.
3. Em **Actions › Compilar APK**, descarrega o artefacto `ChatLocal-apk`.

A app é assinada sempre com a mesma chave (`app/chatlocal.jks`), por isso as versões novas instalam por cima das antigas.

## Configurar

1. No portátil, abre o **IA Local** e cria a chave: foto de perfil › Definições › Conta › Chaves API › Criar nova chave.
2. Na app: Definições › Open WebUI › Endereço `http://IP-DO-PORTÁTIL:8080` › Chave API › **Testar ligação** › Guardar.
