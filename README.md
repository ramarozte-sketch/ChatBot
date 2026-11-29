# Chat Local

App Android para conversar com o modelo de IA do portátil (Ollama + Open WebUI), com uma interface ao estilo de um assistente de chat moderno.

## Funcionalidades

**Conversa**
- Respostas em tempo real, parar, gerar de novo com **versões ‹ 1/3 ›**, editar e reenviar
- Markdown com realce de código, pré-visualização de HTML/SVG (artefactos), guardar código
- Raciocínio recolhível, estilos de resposta, título automático e perguntas sugeridas
- Velocidade de cada resposta (tokens/s)

**Ligações**
- Endereço de casa e de fora (Tailscale), com escolha automática
- Modelo de reforço na nuvem (DeepSeek, OpenRouter…) e botão "tentar na nuvem"
- Sincronização das conversas com o Open WebUI do portátil
- GitHub: anexar ficheiros e o erro da última compilação do Actions

**Conectores (MCP)**
- "Conectores do Rui" no portátil: Tesla (Tessie), solar Growatt, TV Sony Bravia, soundbar Samsung, GitHub e ficheiros do PC
- **Conectores personalizados por URL** (qualquer servidor MCP "Streamable HTTP", com chave opcional)
- Confirmação antes de ações e registo das ferramentas usadas em cada resposta

**Imagens**
- Ecrã próprio com formatos (YouTube 16:9, TikTok 9:16, quadrado, retrato) e estilos
- Gera no portátil (ComfyUI + DreamShaper XL Lightning) ou na nuvem grátis (Pollinations)
- Melhorar descrição com IA, galeria, guardar, partilhar, usar no chat

**Voz, memória e extras**
- Modo de voz contínuo, ditado e leitura em voz alta
- Memória, projetos com ficheiros, prompts guardados (`/`), conversa temporária
- Respostas em segundo plano com notificação, atalhos no ecrã inicial
- Pesquisa na web com fontes, leitura de links, câmara, partilhar para a app

## Portátil

Na pasta `portatil/`: corre `Instalar.bat` (instala Ollama, Open WebUI, ComfyUI, conectores e Tailscale).

## Compilar (GitHub Actions)

1. Cria um repositório no GitHub (ex.: `ChatLocal`).
2. Envia o conteúdo desta pasta (incluindo `.github`), ou envia só o `ChatLocal.zip` e o ficheiro `.github/workflows/build.yml`.
3. Em **Actions › Compilar APK**, descarrega o artefacto `ChatLocal-apk`.

A app é assinada sempre com a mesma chave (`app/chatlocal.jks`), por isso as versões novas instalam por cima das antigas.

## Configurar

1. No portátil, abre o **IA Local** e cria a chave: foto de perfil › Definições › Conta › Chaves API › Criar nova chave.
2. Na app: Definições › Open WebUI › Endereço `http://IP-DO-PORTÁTIL:8080` › Chave API › **Testar ligação** › Guardar.
