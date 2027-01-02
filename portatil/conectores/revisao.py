"""
Revisao completa de um projeto, por etapas (ferramenta github_rever do server.py).

1. Ligacoes: o que se ve sem correr nada (ficheiros partidos, funcoes escritas e nunca usadas, valores que nunca mudam, coisas por fazer)
2. Compilacao no GitHub
3. Leitura: o modelo local le cada ficheiro a procura de erros; cada suspeita leva uma contraprova antes de contar
4. Uso real: a app e instalada e usada num telemovel virtual (ou a pagina no Chrome do portatil)
5. Entrega

Este modulo nao fala com o GitHub nem com o modelo: recebe os textos e uma funcao "perguntar". Assim testa-se sozinho.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

CODIGO = (".kt", ".java", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".html", ".htm")
TEXTO = CODIGO + (".xml", ".json", ".kts", ".gradle", ".yml", ".yaml", ".properties", ".css", ".toml")
MAX_FICHEIRO = 200_000
_FORA = re.compile(r"(^|/)(node_modules|build|\.gradle|\.idea|dist|vendor|venv|third_party)/|\.min\.(js|css)$|(^|/)(package-lock|gradle-wrapper)")
_TESTE = re.compile(r"(^|/)(src/(test|androidTest)|tests?|testes?)/|[._]test\.|Test\.(kt|java)$")

# Chamadas pelo Android, pelo Kotlin ou por outra biblioteca, e nao pelo codigo do projeto
_CHAMADAS_DE_FORA = re.compile(r"^(main|on[A-Z]\w*|get[A-Z]\w*|set[A-Z]\w*|is[A-Z]\w*|toString|equals|hashCode|compareTo|invoke|run|call|apply|component\d+|copy|iterator|close|draw|"
                               r"doWork|createIntent|parseResult|newInstance|writeToParcel|describeContents|provide\w*)$")


def interessa(caminho: str, tamanho: int = 0) -> bool:
    return caminho.lower().endswith(TEXTO) and not _FORA.search(caminho) and tamanho <= MAX_FICHEIRO


def para_ler(ficheiros: dict) -> list:
    """Ficheiros que o modelo le, os maiores primeiro (e onde costuma estar a logica). Fora: testes e codigo de terceiros comprimido."""
    bons = [c for c, t in ficheiros.items() if c.lower().endswith(CODIGO) and not _TESTE.search(c) and len(t) > 200 and max(map(len, t.split("\n"))) < 3000]
    return sorted(bons, key=lambda c: -len(ficheiros[c]))


def _id(*partes) -> str:
    return hashlib.sha1("|".join(map(str, partes)).encode()).hexdigest()[:4]


def _achado(caminho: str, linha: int, texto: str, chave: str, certo: bool = False) -> dict:
    """certo = e mesmo um erro; senao pode ser dispensado com uma razao."""
    return {"id": _id(caminho, chave), "ficheiro": caminho, "linha": linha, "texto": texto, "certo": certo}


def _sem_comentarios(t: str) -> str:
    """Tira comentarios e o conteudo dos textos, mantendo as linhas no sitio (uma funcao citada num comentario nao conta como usada)."""
    def troca(m):
        s = m.group(0)
        if s.startswith("/"):
            return re.sub(r"[^\n]", " ", s)
        if s.startswith('"') and "$" in s:      # Kotlin: "${pontos()}" usa a funcao
            return s
        return s[0] + re.sub(r"[^\n]", " ", s[1:-1]) + s[-1]
    return re.sub(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|/\*[\s\S]*?\*/|//[^\n]*', troca, t)


def _linha(t: str, pos: int) -> int:
    return t.count("\n", 0, pos) + 1


# ---------------- etapa 1 ----------------

def ligacoes(ficheiros: dict, erros_js=None) -> list:
    """Problemas que se veem sem correr nada."""
    ach: list = []
    ach += _escrita(ficheiros, erros_js)
    ach += _kotlin(ficheiros)
    ach += _recursos(ficheiros)
    ach += _binarios(ficheiros)
    vistos, unicos = set(), []
    for a in ach:
        if a["id"] not in vistos:
            vistos.add(a["id"])
            unicos.append(a)
    return unicos


def binario_certo(caminho: str, inicio: bytes) -> bool:
    """Uma imagem ou um .jar escritos em texto por um modelo tem o nome certo, mas por dentro nao sao nada disso."""
    x = caminho.lower().rsplit(".", 1)[-1]
    return {"png": inicio.startswith(b"\x89PNG"), "jpg": inicio.startswith(b"\xff\xd8"), "jpeg": inicio.startswith(b"\xff\xd8"),
            "webp": inicio.startswith(b"RIFF"), "jar": inicio.startswith(b"PK")}.get(x, True)


def _binarios(ficheiros: dict) -> list:
    return [_achado(c, 0, "tem nome de " + ("biblioteca" if c.endswith(".jar") else "imagem") + " mas por dentro e texto: a app nao compila. " +
                    ("Apaga-o com github_apagar e faz antes um desenho vetorial em res/drawable/*.xml (muda tambem quem o usa, ex.: android:icon)" if not c.endswith(".jar") else "Apaga-o com github_apagar"), "binario", True)
            for c in ficheiros.get("//falsos") or []]


_FECHA = {")": "(", "]": "[", "}": "{"}


def _chavetas_desequilibradas(t: str):
    """Verificacao leve, sem compilador Kotlin/Java: so apanha chavetas/parenteses/colchetes por fechar ou a mais,
    fora de textos e comentarios. Nao e uma verificacao de sintaxe a serio (isso fica para a compilacao no GitHub),
    so evita gastar minutos de CI com o erro mais estupido (um colchete a mais ou a menos)."""
    limpo = _sem_comentarios(t)
    pilha = []
    for i, ch in enumerate(limpo):
        if ch in "([{":
            pilha.append((ch, i))
        elif ch in ")]}":
            if not pilha or pilha[-1][0] != _FECHA[ch]:
                return _linha(t, i), f"'{ch}' sem o '{_FECHA[ch]}' correspondente antes"
            pilha.pop()
    if pilha:
        ch, i = pilha[-1]
        return _linha(t, i), f"'{ch}' nunca fecha"
    return None


def _escrita(ficheiros: dict, erros_js) -> list:
    ach = []
    for c, t in ficheiros.items():
        if c.startswith("//"):
            continue
        x = c.lower()
        if x.endswith(".json") and not re.search(r"(^|/)(tsconfig|\.vscode)", x):
            try:
                json.loads(t.lstrip("\ufeff"))
            except ValueError as e:
                ach.append(_achado(c, getattr(e, "lineno", 1), f"o JSON nao se consegue ler: {e}", "json", True))
        elif x.endswith(".xml"):
            try:
                ET.fromstring(t.lstrip("\ufeff").encode("utf-8"))
            except ET.ParseError as e:
                ach.append(_achado(c, e.position[0], f"o XML nao se consegue ler: {e}", "xml", True))
        elif x.endswith(".py"):
            try:
                ast.parse(t.lstrip("\ufeff"))
            except SyntaxError as e:
                ach.append(_achado(c, e.lineno or 1, f"erro de escrita em Python: {e.msg}", "py", True))
        elif erros_js and x.endswith((".html", ".htm", ".js", ".mjs")):
            e = erros_js(c, t)
            if e:
                ach.append(_achado(c, 1, e, "js", True))
        elif x.endswith((".kt", ".java")):
            e = _chavetas_desequilibradas(t)
            if e:
                ach.append(_achado(c, e[0], f"chavetas/parenteses/colchetes por equilibrar: {e[1]}", "chavetas", True))
    return ach


def _kotlin(ficheiros: dict) -> list:
    ach = []
    limpos = {c: _sem_comentarios(t) for c, t in ficheiros.items() if c.endswith((".kt", ".java")) and not _TESTE.search(c)}
    if not limpos:
        return ach
    fora = "\n".join(t for c, t in ficheiros.items() if c.endswith((".xml", ".html", ".htm", ".js", ".pro")))   # onClick, pontes para o JavaScript
    tudo = "\n".join(limpos.values()) + "\n" + fora
    vezes: dict = {}
    for p in re.findall(r"[A-Za-z_]\w*", tudo):
        vezes[p] = vezes.get(p, 0) + 1
    for c, t in limpos.items():
        if not c.endswith(".kt"):
            continue
        original = ficheiros[c]
        for m in re.finditer(r"(?m)^([ \t]*)((?:@\w+(?:\([^)\n]*\))?\s+)*)((?:(?:private|public|internal|protected|inline|suspend|open|final|tailrec|override|operator|infix|abstract|external|actual|expect)\s+)*)"
                             r"fun\s+(?:<[^>\n]+>\s*)?(?:[\w.<>?, ]+\.)?(\w+)\s*\(", t):
            nome, mods, notas = m[4], m[3], m[2]
            antes = t[max(0, m.start() - 160):m.start()].rstrip().rsplit("\n", 1)[-1].strip()
            if "override" in mods or "operator" in mods or "external" in mods or "abstract" in mods or "@" in notas or antes.startswith("@"):
                continue
            n = _linha(t, m.start(4))
            if vezes.get(nome, 0) == 1 and not _CHAMADAS_DE_FORA.match(nome):
                ach.append(_achado(c, n, f"a funcao {nome}() esta escrita mas nada a chama: ou falta liga-la (e essa parte da app nao funciona) ou e para apagar", "fun " + nome))
            corpo = re.match(r"[^{}=;]*?\)\s*(?::\s*[\w<>?., ]+)?\s*\{\s*\}", t[m.end():m.end() + 600])
            if corpo and "open" not in mods:
                ach.append(_achado(c, n, f"a funcao {nome}() esta vazia: nao faz nada", "vazia " + nome))
        # Propriedades "var" que se leem mas nunca mudam: um valor que ficou por ligar (a forca do lancador estava sempre a zero)
        for m in re.finditer(r"(?m)^[ \t]{0,8}((?:@Volatile |private |internal |lateinit )*)var\s+(\w+)\s*(?::\s*[\w<>?.]+\s*)?=\s*([^\n;]+)", t):
            nome = m[2]
            if re.match(r"\s*(remember|mutable\w*Of|by\b)", m[3]) or "\n" not in t[:m.start()]:
                continue
            muda = re.search(r"(?<![\w\"])" + nome + r"\s*(?:[-+*/%]?=(?!=)|\+\+|--)|(?:\+\+|--)\s*(?:\w+\.)*" + nome + r"\b|::" + nome + r"\b|&" + nome + r"\b",
                             "\n".join(x if k != c else t[:m.start()] + " " * (m.end() - m.start()) + t[m.end():] for k, x in limpos.items()))
            if not muda and vezes.get(nome, 0) > 1:
                ach.append(_achado(c, _linha(t, m.start(2)), f"o valor {nome} comeca em {m[3].strip()[:30]} e nunca muda, mas ha codigo que conta com ele a mudar", "var " + nome))
        for m in re.finditer(r"\bTODO\s*\(|NotImplementedError", t):
            ach.append(_achado(c, _linha(t, m.start()), "ha uma parte por escrever (TODO): a app fecha-se quando la chegar", f"todo{_linha(t, m.start())}", True))
        for m in re.finditer(r"getDefaultSharedPreferences\(\s*null|Toast\.makeText\(\s*null", t):
            ach.append(_achado(c, _linha(t, m.start()), "passa null em vez do contexto da app: fecha-se nesta linha", "null" + m[0][:20], True))
        for m in re.finditer(r"(?i)//[^\n]*\b(por implementar|falta implementar|nao implementado|implementar (depois|mais tarde)|placeholder)\b[^\n]*", original):
            ach.append(_achado(c, _linha(original, m.start()), f"o comentario diz que falta fazer: {m[0].strip()[:90]}", "falta " + m[0][:40]))
    # Classes do manifesto que nao existem
    classes = set(re.findall(r"\b(?:class|object)\s+(\w+)", "\n".join(limpos.values())))
    for c, t in ficheiros.items():
        if c.endswith("src/main/AndroidManifest.xml"):
            for m in re.finditer(r"<(activity|service|receiver|provider|application)\b[^>]*?android:name=\"([^\"]+)\"", t, re.S):
                nome = m[2]
                if (nome.startswith(".") or not re.match(r"(androidx?|com\.google)\.", nome)) and nome.split(".")[-1].split("$")[0] not in classes:
                    ach.append(_achado(c, _linha(t, m.start(2)), f"o manifesto fala de {nome}, mas essa classe nao existe: a app fecha-se ao usa-la", "manifesto " + nome, True))
    return ach


def _recursos(ficheiros: dict) -> list:
    """Ficheiros que o codigo pede e nao existem."""
    ach, nomes = [], ficheiros.get("//todos") or list(ficheiros)
    yml = "\n".join(t for c, t in ficheiros.items() if c.endswith((".yml", ".yaml", ".kts", ".gradle")))   # os que a compilacao vai buscar
    assets = {c.split("/assets/", 1)[1] for c in nomes if "/assets/" in c}
    for c, t in ficheiros.items():
        if c.startswith("//") or _TESTE.search(c):
            continue
        if c.endswith((".kt", ".java")):
            for m in re.finditer(r"(?:assets\s*,\s*|assets\.open(?:Fd)?\(\s*|file:///android_asset/)\"?([\w./-]+\.\w{2,5})", t):
                if m[1] not in assets and m[1].split("/")[-1] not in yml:
                    ach.append(_achado(c, _linha(t, m.start(1)), f"o codigo abre assets/{m[1]}, mas esse ficheiro nao existe no projeto", "asset " + m[1], True))
        elif c.endswith((".html", ".htm")):
            base = c.rsplit("/", 1)[0] + "/" if "/" in c else ""
            for m in re.finditer(r"<(?:script|img|link|audio|source)\b[^>]*?(?:src|href)=[\"']([^\"'#?]+)", t):
                alvo = m[1].strip()
                if re.match(r"(?i)[a-z][a-z0-9+.-]*:|//|/|\$|\{", alvo) or not re.search(r"\.\w{2,5}$", alvo):
                    continue
                partes: list = []
                for p in (base + alvo).split("/"):
                    if p == "..":
                        partes = partes[:-1]
                    elif p not in ("", "."):
                        partes.append(p)
                if "/".join(partes) not in nomes and alvo.split("/")[-1] not in yml:
                    ach.append(_achado(c, _linha(t, m.start(1)), f"a pagina pede {alvo}, mas esse ficheiro nao existe", "html " + alvo, True))
    return ach


# ---------------- etapa 3 ----------------

_SIS = ("Es um revisor de codigo muito exigente. Procuras SO erros reais que se notam a usar o programa: fecha-se, bloqueia, calcula mal, um valor nunca muda, um estado de onde nao se sai, "
        "uma funcao chamada com o que nao deve, um recurso que nao se liberta, duas threads a mexer no mesmo. NAO aponta estilo, nomes, desempenho, comentarios, testes em falta nem 'podia ser melhor'. "
        "Nao inventes: se o ficheiro estiver bem, devolve a lista vazia. Responde so com JSON: "
        '{"erros":[{"linha":12,"codigo":"copia exata de UMA linha do ficheiro, sem o numero","problema":"o que esta mal","acontece":"o que o utilizador ve, e quando","correcao":"o que mudar"}]} . No maximo 4.')
_SIS2 = ("Outro revisor diz que ha um erro neste codigo. Tenta provar que esta ENGANADO: talvez o caso ja esteja tratado noutra linha, ou nunca possa acontecer. "
         'So se nao conseguires, o erro e real. Responde so com JSON: {"real":true,"porque":"uma frase"}')


def _json(t: str) -> dict:
    t = re.sub(r"<think>.*?</think>", "", str(t or ""), flags=re.S)
    i, f = t.find("{"), t.rfind("}")
    if i < 0 or f <= i:
        return {}
    for s in (t[i:f + 1], re.sub(r",\s*([}\]])", r"\1", t[i:f + 1])):
        try:
            j = json.loads(s, strict=False)
            return j if isinstance(j, dict) else {}
        except ValueError:
            continue
    return {}


def assinaturas(ficheiros: dict, menos: str, limite: int = 6000) -> str:
    """O que os outros ficheiros oferecem, para se perceberem as ligacoes sem os ler todos."""
    out, gasto = [], 0
    for c, t in ficheiros.items():
        if c == menos or c.startswith("//") or not c.lower().endswith(CODIGO) or _TESTE.search(c):
            continue
        ls = [l.strip()[:150] for l in t.split("\n") if re.match(r"\s*(?:@\w+\s+)*(?:(?:public|private|internal|override|open|data|enum|sealed|abstract|static|async|export|default|const|lateinit|suspend|inline)\s+)*"
                                                                r"(?:class|object|interface|fun|function|def|val|var)\s+\w+", l) and not re.match(r"\s{12,}", l)]
        bloco = f"## {c}\n" + "\n".join(ls[:60]) + "\n"
        if gasto + len(bloco) > limite:
            break
        out.append(bloco)
        gasto += len(bloco)
    return "\n".join(out)


def _bocados(linhas: list, maximo: int = 22_000) -> list:
    """(primeira linha, linhas) em partes que cabem no modelo, com 30 linhas repetidas entre elas."""
    out, i = [], 0
    while i < len(linhas):
        n, j = 0, i
        while j < len(linhas) and n < maximo:
            n += len(linhas[j]) + 7
            j += 1
        out.append((i, linhas[i:j]))
        if j >= len(linhas):
            break
        i = max(i + 1, j - 30)
    return out


class Pausa(Exception):
    """Acabou o tempo desta chamada; continua-se na seguinte."""


def marcas(texto: str) -> list:
    """Uma marca curta por linha, para na revisao seguinte saber o que mudou."""
    import zlib
    return [format(zlib.crc32(l.rstrip().encode("utf-8", "replace")), "x") for l in texto.replace("\r\n", "\n").split("\n")]


def por_reler(antes: list, agora: list, velhos: list) -> set:
    """Linhas (a partir de 0) que mudaram desde a ultima leitura, mais as que tinham achados por resolver."""
    import difflib
    mudou, suspeitas = set(), {int(a.get("linha") or 1) - 1 for a in velhos}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, antes, agora, autojunk=False).get_opcodes():
        if tag == "equal":
            mudou |= {k - i1 + j1 for k in suspeitas if i1 <= k < i2}
        else:
            mudou |= set(range(j1, max(j2, j1 + 1)))
    return mudou


def ler(caminho: str, ficheiros: dict, perguntar, so: set | None = None) -> list:
    """O modelo le o ficheiro; cada suspeita tem de citar uma linha que existe mesmo e resistir a uma contraprova. so = ler apenas as partes com estas linhas."""
    texto = ficheiros[caminho]
    linhas = texto.replace("\r\n", "\n").split("\n")
    junta = lambda s: re.sub(r"\s+", "", s)
    outros, ach = assinaturas(ficheiros, caminho), []
    for i, bloco in _bocados(linhas):
        if so is not None and not any(i <= k < i + len(bloco) for k in so):
            continue
        num = "\n".join(f"{i + k + 1:4} {l}" for k, l in enumerate(bloco))
        r = _json(perguntar(_SIS, (f"O que existe nos outros ficheiros do projeto:\n{outros}\n\n" if outros else "") + f"Ficheiro a rever: {caminho}\n\n{num}", 1800))
        for e in (r.get("erros") or [])[:4]:
            if not isinstance(e, dict) or not str(e.get("problema") or "").strip():
                continue
            cod = junta(re.sub(r"^\s*\d+\s", "", str(e.get("codigo") or "").strip().split("\n")[0]))
            onde = [k for k, l in enumerate(linhas) if len(cod) >= 6 and cod in junta(l)]
            if not onde:
                continue      # citou codigo que nao existe
            try:
                perto = int(e.get("linha") or 0) - 1
            except (TypeError, ValueError):
                perto = onde[0]
            k = min(onde, key=lambda x: abs(x - perto))
            volta = "\n".join(f"{n + 1:4} {linhas[n]}" for n in range(max(0, k - 45), min(len(linhas), k + 46)))
            nomes = [w for w in dict.fromkeys(re.findall(r"[A-Za-z_]\w{3,}", linhas[k])) if not re.match(r"(private|return|override|float|int|string|boolean|true|false|null|this)$", w, re.I)][:6]
            usos = [f"{c}:{n + 1} {l.strip()[:140]}" for c, t in ficheiros.items() if c.lower().endswith(CODIGO) for n, l in enumerate(t.split("\n"))
                    if any(re.search(r"\b" + w + r"\b", l) for w in nomes) and not (c == caminho and abs(n - k) < 45)][:25]
            p = f"Ficheiro {caminho}, linha {k + 1}: {linhas[k].strip()}\nProblema apontado: {e['problema']}\nConsequencia: {e.get('acontece') or ''}\n\nCodigo a volta:\n{volta}\n\nOnde se usam os mesmos nomes:\n" + "\n".join(usos)
            j = _json(perguntar(_SIS2, p, 600))
            if j.get("real") is not True:
                continue
            a = _achado(caminho, k + 1, f"{str(e['problema']).strip()[:260]} Efeito: {str(e.get('acontece') or '').strip()[:160]} Sugestao: {str(e.get('correcao') or '').strip()[:220]}", "ia " + cod[:80])
            if a["id"] not in [x["id"] for x in ach]:
                ach.append(a)
    return ach


# ---------------- prova: quantos erros conhecidos encontra, e quantos inventa ----------------

VERSAO_PROVA = 1
# (nome, linguagem, codigo, texto da linha com o erro ou "" se o codigo estiver certo)
PROVAS = [
    ("forca do lancador", "kt", """class Lancador {
    private var forca = 0f
    private var aCarregar = false
    fun tocar() { aCarregar = true }
    fun passo(dt: Float) {
        if (aCarregar) forca = (forca + dt * 2f).coerceAtMost(1f)
    }
    fun largar(bola: Bola) {
        aCarregar = false
        forca = 0f
        bola.vy = -forca * 1800f
    }
}
class Bola { var x = 0f; var y = 0f; var vx = 0f; var vy = 0f }""", "bola.vy = -forca * 1800f"),
    ("fim da lista", "kt", """class Cobra {
    val corpo = ArrayList<Pair<Int, Int>>()
    init { corpo.add(5 to 5); corpo.add(4 to 5) }
    fun cabeca() = corpo[0]
    fun bateuNoCorpo(): Boolean {
        val c = cabeca()
        for (i in 1..corpo.size) {
            if (corpo[i] == c) return true
        }
        return false
    }
}""", "for (i in 1..corpo.size) {"),
    ("vidas nunca acabam", "js", """let vidas = 3, pontos = 0, estado = 'jogo';
function perdeVida() {
  vidas = vidas - 1;
  if (vidas = 0) {
    estado = 'fim';
    guardaRecorde(pontos);
  }
}
function guardaRecorde(p) {
  const r = Number(localStorage.getItem('recorde') || 0);
  if (p > r) localStorage.setItem('recorde', String(p));
}""", "if (vidas = 0) {"),
    ("media sem notas", "py", """def media(notas):
    total = 0
    for n in notas:
        total += n
    return total / len(notas)


def resumo(alunos):
    # um aluno novo ainda nao tem notas: {"nome": "Ana", "notas": []}
    return {a["nome"]: round(media(a["notas"]), 1) for a in alunos}
""", "return total / len(notas)"),
    ("som que se acumula", "js", """const botao = document.getElementById('jogar');
let ciclo = null;
function desenha() { /* desenha o ecra */ }
function comecar() {
  ciclo = setInterval(desenha, 16);
}
function pausar() {
  clearInterval(ciclo);
}
botao.addEventListener('click', comecar);   // o botao fica visivel e pode ser carregado varias vezes
""", "ciclo = setInterval(desenha, 16);"),
    ("certo: placar", "kt", """class Placar {
    var pontos = 0
        private set
    var recorde = 0
        private set
    fun somar(n: Int) {
        if (n <= 0) return
        pontos += n
        if (pontos > recorde) recorde = pontos
    }
    fun novoJogo() { pontos = 0 }
}""", ""),
    ("certo: relogio", "js", """let ciclo = null;
function tique() { document.title = new Date().toLocaleTimeString('pt-PT'); }
function ligar() {
  if (ciclo !== null) return;
  ciclo = setInterval(tique, 1000);
}
function desligar() {
  if (ciclo === null) return;
  clearInterval(ciclo);
  ciclo = null;
}
ligar();""", ""),
    ("certo: leitura", "py", """import json
from pathlib import Path


def ler_definicoes(caminho):
    try:
        d = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def volume(caminho):
    v = ler_definicoes(caminho).get("volume", 50)
    return max(0, min(100, int(v))) if isinstance(v, (int, float)) else 50
""", ""),
    ("certo: fila", "kt", """class Fila(private val maximo: Int = 20) {
    private val itens = ArrayDeque<String>()
    @Synchronized fun por(s: String): Boolean {
        if (itens.size >= maximo) return false
        itens.addLast(s)
        return true
    }
    @Synchronized fun tirar(): String? = itens.removeFirstOrNull()
    @Synchronized fun tamanho() = itens.size
}""", ""),
]


def prova(perguntar) -> dict:
    """Passa os exemplos pela mesma leitura dos projetos. Devolve erros encontrados, falsos alarmes e tempo."""
    import time
    t0, viu, inventou, falhas = time.time(), [], [], 0
    for nome, ext, codigo, linha in PROVAS:
        c = f"src/Exemplo.{ext}"
        try:
            ach = ler(c, {c: codigo}, perguntar)
        except Exception:
            falhas += 1
            continue
        ls = codigo.split("\n")
        certa = next((i + 1 for i, l in enumerate(ls) if linha and linha in l), 0)
        if linha and any(abs(a["linha"] - certa) <= 2 for a in ach):   # as vezes aponta a linha ao lado (forca = 0f antes de a usar)
            viu.append(nome)
        elif not linha and ach:
            inventou.append(nome)
    return {"erros": sum(1 for p in PROVAS if p[3]), "vistos": len(viu), "certos": sum(1 for p in PROVAS if not p[3]), "falsos": len(inventou), "falhas": falhas,
            "por_ver": [p[0] for p in PROVAS if p[3] and p[0] not in viu], "segundos": round(time.time() - t0)}


# ---------------- etapa 4 ----------------

YAML = r"""name: Revisao IA
# Posto pela IA local: instala o APK ja compilado num telemovel virtual, usa-o e ve se se fecha. So corre quando a revisao o pede.
on:
  workflow_dispatch:
    inputs:
      compilacao: { description: "Numero da compilacao com o APK", required: true }
      id: { description: "Identificador da revisao", required: true }
run-name: Revisao ${{ inputs.id }}
permissions: { contents: read, actions: read }
jobs:
  usar:
    runs-on: ubuntu-24.04
    timeout-minutes: 25
    steps:
      - name: Ir buscar o APK
        env: { GH_TOKEN: "${{ github.token }}", R: "${{ github.repository }}", C: "${{ inputs.compilacao }}" }
        run: |
          mkdir -p d r; gh run download "$C" -R "$R" -D d || true
          A=$(find d -name '*.apk' | grep -iE 'universal|x86_64' | head -1); A=${A:-$(find d -name '*.apk' | grep -i debug | head -1)}; A=${A:-$(find d -name '*.apk' | head -1)}
          if [ -z "$A" ]; then gh release download -R "$R" -p '*.apk' -D d; A=$(find d -name '*.apk' | head -1); fi
          cp "$A" app.apk; ls -l app.apk
      - name: Preparar
        run: |
          echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
          sudo udevadm control --reload-rules; sudo udevadm trigger --name-match=kvm
          sudo rm -rf /usr/share/dotnet /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL /usr/share/swift
          pip install -q pillow --break-system-packages
          cat > usar.sh <<'FIM'
          AAPT=$(ls -d $ANDROID_HOME/build-tools/*/aapt | sort -V | tail -1)
          P=$($AAPT dump badging app.apk | sed -n "s/^package: name='\([^']*\)'.*/\1/p")
          diz() { echo "$1" | tee -a r/resultado.txt; }
          foto() { adb exec-out screencap -p > r/$1.png; }
          abrir() { adb shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 || adb shell monkey -p $P -c android.intent.category.LEANBACK_LAUNCHER 1 >/dev/null 2>&1; }
          viva() {
            adb logcat -b crash -d > c.txt; adb logcat -d | grep "ANR in $P" > a.txt
            if grep -q "Process: $P" c.txt; then diz "FECHOU $1"; grep -A14 "Process: $P" c.txt | sed 's/^.*AndroidRuntime: //' | head -16 | sed 's/^/PILHA /' | tee -a r/resultado.txt; exit 0; fi
            if [ -s a.txt ]; then diz "BLOQUEOU $1"; exit 0; fi
            if [ "$2" = sim ] && ! adb shell pidof $P >/dev/null; then
              M=$(adb shell dumpsys activity exit-info $P | tr -d '\r' | grep -m1 "process=$P reason=" | sed 's/^ *//' | cut -c1-200)
              # Fechada pelo proprio Android (memoria, atualizacao do WebView...): nao e culpa da app, abre-se outra vez
              if [ "${V:-0}" -lt 2 ] && echo "$M" | grep -qE 'reason=(3|10|12|13|14|15|16) '; then V=$((${V:-0}+1)); echo "NOTA o Android fechou-a: $M" | tee -a r/resultado.txt; abrir; sleep 12; case "$1" in *voltar*) foto 3-voltar;; *) foto 1-abrir;; esac; viva "$1" sim; return; fi
              diz "SAIU $1"; echo "PILHA motivo dado pelo Android: $M" | tee -a r/resultado.txt; exit 0; fi
            diz "OK $1"; }
          diz "APP $P"
          adb shell settings put global hide_error_dialogs 1; adb shell settings put secure immersive_mode_confirmations confirmed
          adb install -r -g app.apk > i.txt 2>&1 || { diz "NAOINSTALA $(tail -1 i.txt)"; exit 0; }
          sleep 25; adb logcat -b all -c; abrir; sleep 9; foto 1-abrir; viva "ao abrir" sim
          # Um jogo pesado demora a desenhar neste telemovel sem placa grafica: espera ate 45 segundos antes de dizer que o ecra esta vazio
          for i in 1 2 3; do python3 cor.py r/1-abrir.png && break; sleep 12; foto 1-abrir; done
          viva "a carregar o primeiro ecra" sim
          [ -n "$FALHAR" ] && { adb shell am crash $P; sleep 3; }
          adb shell monkey -p $P --throttle 150 -s 7 --pct-touch 70 --pct-motion 25 --pct-syskeys 0 --pct-majornav 0 --pct-nav 0 --pct-trackball 0 --pct-appswitch 5 --pct-anyevent 0 --ignore-security-exceptions 350 > m.txt 2>&1
          sleep 2; foto 2-usar; viva "a carregar em todo o lado"
          adb shell input keyevent HOME; sleep 3; abrir; sleep 5; foto 3-voltar; viva "ao sair e voltar a entrar" sim
          adb shell settings put system font_scale 1.3; sleep 6; foto 4-letra; viva "ao aumentar a letra do telemovel"
          # So o que a propria app escreveu (o Android enche o registo de erros que nao sao dela)
          Q=$(adb shell pidof $P | tr -d '\r' | awk '{print $1}')
          [ -n "$Q" ] && adb logcat -d --pid=$Q | grep -iE 'CONSOLE|error|exception|fail|uncaught|not found|denied' | grep -vE '101010-2|EGL_SUCCESS|GraphicsEnvironment|ashmem|userfaultfd|hiddenapi|variations_seed|cr_|Entry not found|DnsConfig' | sed 's/^.\{31\}//' | cut -c1-260 | awk '!v[$0]++' | awk '/CONSOLE/{print;next}{o=o $0 "\n"}END{printf "%s",o}' | head -12 | sed 's/^/CONSOLA /' >> r/resultado.txt
          diz "FIM"
          FIM
          cat > cor.py <<'FIM'
          import sys
          from PIL import Image, ImageStat
          try:
              i = Image.open(sys.argv[1]).convert('RGB')
              sys.exit(1 if max(ImageStat.Stat(i.crop((0, i.height // 12, i.width, i.height * 11 // 12))).stddev) < 2 else 0)
          except OSError:
              sys.exit(1)
          FIM
      - uses: reactivecircus/android-emulator-runner@v2
        with:
          api-level: 33
          arch: x86_64
          target: google_apis
          profile: pixel_6
          cores: 2
          ram-size: 3072M
          disk-size: 2048M
          emulator-boot-timeout: 420
          emulator-options: -no-snapshot -no-window -gpu swiftshader_indirect -noaudio -no-boot-anim -camera-back none
          script: bash usar.sh
      - name: Imagens
        if: always()
        run: |
          python3 - <<'FIM'
          import glob
          from PIL import Image, ImageStat
          for f in sorted(glob.glob('r/*.png')):
              try:
                  i = Image.open(f).convert('RGB')
              except Exception:
                  continue
              if max(ImageStat.Stat(i.crop((0, i.height // 12, i.width, i.height * 11 // 12))).stddev) < 2:
                  open('r/resultado.txt', 'a').write('VAZIO ' + f[2:-4] + '\n')
              i.thumbnail((540, 1200)); i.save(f[:-4] + '.jpg', quality=80)
          FIM
          rm -f r/*.png; cat r/resultado.txt
      - uses: actions/upload-artifact@v4
        if: always()
        with: { name: revisao-ia, path: r, retention-days: 7 }
"""


def resultado_uso(txt: str) -> tuple:
    """(achados, o que correu bem) a partir do resultado.txt do telemovel virtual."""
    ls = [l.strip() for l in txt.splitlines() if l.strip()]
    ach, bem = [], [l[3:] for l in ls if l.startswith("OK ")]
    vazios = {l[6:].strip() for l in ls if l.startswith("VAZIO ")}
    consola = " | ".join(dict.fromkeys(l[8:].strip() for l in ls if l.startswith("CONSOLA ")))[:900]
    pilha = " | ".join(l[6:].strip() for l in ls if l.startswith("PILHA "))[:900]
    for l in ls:
        t, _, r = l.partition(" ")
        if t == "FECHOU":
            ach.append(_achado("app", 0, f"a app fechou-se {r}. {pilha}", "fechou", True))
        elif t == "BLOQUEOU":
            ach.append(_achado("app", 0, f"a app ficou bloqueada {r} (o ecra deixou de responder)", "bloqueou", True))
        elif t == "SAIU":
            ach.append(_achado("app", 0, f"a app nao ficou aberta {r}. {pilha}".rstrip(". "), "saiu", True))
        elif t == "NAOINSTALA":
            ach.append(_achado("app", 0, f"o APK nao se instala: {r}", "instala", True))
        elif t == "VAZIO" and r == "1-abrir":
            # So e avaria se continuar vazio depois de usar a app; se apareceu mais tarde, estava a carregar
            if "3-voltar" in vazios:
                ach.append(_achado("app", 0, "o ecra fica sempre todo de uma cor: ao abrir (mesmo esperando 45 segundos) e ao voltar a entrar (nada aparece). " +
                                   (f"O que a app escreveu: {consola}" if consola else "A app nao escreveu nenhum erro: ve se o ecra ou a cena chega a ser posta no Activity, se tem tamanho, luz e camara, e se os ficheiros que carrega existem no projeto"), "vazio"))
            else:
                bem.append("o primeiro ecra demorou a aparecer, mas apareceu")
    return ach, bem


# ---------------- o que se guarda entre chamadas ----------------

class Estado:
    """Por projeto: o que ja foi visto. Um ficheiro que nao mudou nao se le outra vez."""
    def __init__(self, pasta: Path, repo: str):
        self.f = pasta / (re.sub(r"[^\w.-]+", "_", repo) + ".json")
        try:
            self.d = json.loads(self.f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = {}
        for k in ("lidos", "dispensados", "uso"):
            self.d.setdefault(k, {})

    def gravar(self) -> None:
        self.f.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.f.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.f)

    def dispensar(self, texto: str) -> None:
        """'a1b2: so se usa nos testes; c3d4: ...'"""
        for m in re.finditer(r"\b([0-9a-f]{4})\b\s*[:=-]\s*([^;\n]{8,300})", str(texto or "")):
            self.d["dispensados"][m[1]] = m[2].strip()

    def abertos(self, achados: list) -> list:
        return [a for a in achados if a["certo"] or a["id"] not in self.d["dispensados"]]


def lista(achados: list, maximo: int = 12) -> str:
    out = [f"[{a['id']}] {a['ficheiro']}" + (f", linha {a['linha']}" if a["linha"] else "") + f": {a['texto']}" for a in achados[:maximo]]
    if len(achados) > maximo:
        out.append(f"(e mais {len(achados) - maximo}; aparecem quando estes estiverem resolvidos)")
    return "\n".join(out)
