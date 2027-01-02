"""
title: IA Local - Ficheiros
author: IA Local
description: Quando pedes um ficheiro (jogo, pagina, script...), a IA grava-o no portatil (aba Ficheiros) em vez de despejar o codigo no chat.
version: 8.4
"""
import asyncio
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import urllib.parse
import urllib.request
import uuid
import zipfile

import httpx
from pathlib import Path

from pydantic import BaseModel

CONECTORES = "http://127.0.0.1:8765"
PEDIDO = re.compile(
    r"(ficheiro|jogo|p[aá]gina|html|script|aplica[cç][aã]o|app\b|programa|calculadora|quiz|cria(r)? (um|uma)|faz(er)? (um|uma)|d[aá]-?me (um|uma|o melhor))",
    re.IGNORECASE,
)
BLOCO = re.compile(r"```([a-zA-Z0-9_+-]*)[^\n]*\n(.*?)```", re.DOTALL)
EXT = {"html": "html", "htm": "html", "python": "py", "py": "py", "javascript": "js", "js": "js", "css": "css", "json": "json",
       "kotlin": "kt", "java": "java", "bash": "sh", "sh": "sh", "powershell": "ps1", "ps1": "ps1", "markdown": "md", "md": "md",
       "csv": "csv", "xml": "xml", "sql": "sql", "txt": "txt", "text": "txt", "c": "c", "cpp": "cpp", "yaml": "yml", "yml": "yml"}
CRIAR = re.compile(
    r"\b(cria|criar|faz|fazer|gera|gerar|escreve|escrever|d[aá]-?me|desenvolve|programa|quero|preciso|gostava|monta|prepara)\b(?!\s+(?:saber|perceber|entender|ver)\b).{0,60}\b(jogo|p[aá]gina|html|script|aplica[cç][aã]o|programa|calculadora|quiz|ficheiro|site|app|formul[aá]rio|painel|excel|xlsx|folha de c[aá]lculo|planilha|word|docx|csv|relat[oó]rio|documento|apresenta[cç][aã]o|power ?point|pptx|slides|diapositivos|pdf|svg|json|or[cç]amento|tabela|lista)\b",
    re.IGNORECASE | re.DOTALL,
)
CAMINHO = re.compile(r"((?<![A-Za-z0-9])[A-Za-z]:[\\/](?!/)|~[\\/]|%USERPROFILE%|\\\\[A-Za-z0-9_.-]+\\)")
# Pedido de alteracao com conteudo ("acrescenta", "acrescentes", "melhorado"...)
ALTERA = re.compile(
    r"\b(alter[aeo]\w*|mud(a|ar|es|em|asses?)|adicion\w*|acrescent\w*|melhor(a|ar|ado|ada|es|em|as|amento)\b|junt(a|ar|es)|p[oõ]e\b|coloc\w*|implement\w*|"
    r"remov\w*|tir(a|ar|es)|apag(a|ar|ues)|ajust\w*|troc(a|ar|ues)|substitu\w*|aument\w*|diminu\w*|reduz\w*|quero (que|mais|os?|as?|um|uma)\b)",
    re.IGNORECASE,
)
# "Corrige", "nao funciona", "nao aparece": alteracao pedida pelo sintoma
CORRIGE = re.compile(
    r"\b(corri[gj]\w*|refa(z|zer|[cç]as?)|re faz|atualiz\w*|continu(a|ar)|complet(a|ar)|n[aã]o (est[aá]o? )?(a )?(funciona\w*|abr\w+|corre\w*|aparec\w+|toca\w*|d[aá]|vai|ir)|com (um )?erros?)\b",
    re.IGNORECASE,
)
# O utilizador so quer receber o ficheiro inteiro (queixa de codigo cortado, "ficheiro final", "sem linha a linha")
PEDE_COMPLETO = re.compile(
    r"(cortad[oa]s?|truncad[oa]s?|sem cort(es|ar)|linha a linha|ficheiro (html )?(final|complet\w*|inteiro|todo)|c[oó]digo (todo|complet\w*|inteiro|final)|"
    r"html (final|complet\w*|todo)|d[aá]-? ?me o (ficheiro|c[oó]digo|html|jogo|site)|n[aã]o me mostres|sem (me )?(mostrar|dar(es)?)|para (download|descarregar)|em partes|por partes)",
    re.IGNORECASE,
)
DE_RAIZ = re.compile(r"\b(do zero|de raiz|reescreve tudo|novo ficheiro|come[cç]a de novo)\b", re.IGNORECASE)
OUTRO_NOVO = re.compile(r"\b(cria|faz|gera|quero|d[aá]-me)\b.{0,15}\b(um|uma) (novo|nova|outro|outra)\b|\b(um|uma) (jogo|p[aá]gina|site|app|aplica[cç][aã]o|calculadora|quiz)\b", re.IGNORECASE)
VALIDA = re.compile(r"\b(valid(a|ar|es)|verific(a|ar|ues)|confirm(a|ar|es)|test(a|ar|es)|abre o (jogo|ficheiro|site))\b", re.IGNORECASE)
# Mensagens que nao sao sobre o ficheiro, mesmo numa conversa que ja tem um
CONVERSA = re.compile(r"^\W*(obrigad\w*|ok|okay|certo|sim|n[aã]o|boa|perfeito|fixe|[oó]timo|excelente|ol[aá]|bom dia|boa (tarde|noite)|est[aá]s? a[ií]|ent[aã]o)\W*$|\b(investiga|explica|diz-?me|onde (est[aá]|fica))\b"
                      r"|\b(github|p[uú]blic\w*|apk|play store|commit|push|email|e-mail)\b", re.IGNORECASE)
JA_ESTA = re.compile(r"^\W*(ent[aã]o\W+)?(e\s+)?(j[aá] (est[aá]|acabaste|terminaste|fizeste|criaste|tens)( (pronto|feito|isso|o ficheiro|o jogo))?|est[aá] (pronto|feito)|continua|avan[cç]a|faz( isso)?|onde est[aá] o (ficheiro|jogo))\W*$", re.IGNORECASE)
PROMETEU = re.compile(r"\b(vou|irei|come[cç]o|passo a)\s+(j[aá] |agora |ent[aã]o )?(a )?(criar|gerar|fazer|escrever|entregar|preparar|montar|desenvolver|colocar|separar|dividir)\b|\b(crio|gero|entrego|fa[cç]o|escrevo)\b|\bvou\b[^.]{0,40}$", re.IGNORECASE)
# Trabalho num projeto do GitHub (alterar codigo no repositorio, compilar, APK): faz-se com os conectores, nao gerando um ficheiro solto
REPO = re.compile(r"\bapk\b|\b(re)?compil(a|ar|es|e|ado|a[cç][aã]o)\b.{0,60}\b(app|projeto|reposit[oó]rio|repo|github)\b|\b(app|projeto|reposit[oó]rio|repo|github)\b.{0,200}\b(re)?compil(a|ar|es|e|a[cç][aã]o)\b"
                  r"|\b(no|do|o|ao|num|meu|este|esse|neste|nesse)\s+(meu\s+)?(reposit[oó]rio|repo|github)\b|\bcommit\b", re.IGNORECASE)
PEDE_ZIP = re.compile(r"\b(d[aá]|manda|envia|quero|preciso|faz|cria|gera|p[oõ]e|coloca|entrega|descarreg|transfer|compact|comprim)\w*\b.{0,60}\b(zip|ficheiros? todos|todos os ficheiros|a pasta (toda|inteira|completa))\b|\bem zip\b", re.IGNORECASE)
DICA_ZIP = ("[Para entregar ficheiros que ja existem no portatil usa a ferramenta ficheiros_entregar: com o caminho de uma pasta faz um .zip com tudo, com o caminho de um ficheiro entrega esse "
            "ficheiro, e com o caminho vazio junta os ficheiros desta conversa. O caminho e o da pasta onde os criaste ou de que se tem falado. Nao escrevas os ficheiros no chat nem digas que nao consegues enviar um zip.]")
DICA_REPO = ("[Isto faz-se no projeto do GitHub, com as ferramentas github_*; nao escrevas o codigo no chat nem cries ficheiros soltos. Se e um projeto NOVO, comeca por github_criar_repositorio e escreve tudo nesse; nunca o ponhas dentro do repositorio de outro projeto. Senao: 1) github_listar para ver os ficheiros "
             "(o codigo pode estar dentro de um .zip do repositorio); 2) github_ler no que vais mudar; 3) github_editar, com todas as alteracoes juntas na lista alteracoes e os excertos exatos (se o problema e algo que nao aparece, aparece cortado, no sitio errado ou parado, usa antes github_experimentar: abre o jogo ou app em HTML, comeca a jogar e mostra os valores verdadeiros; muda so quando souberes a causa e confirma com ela outra vez antes de compilar); para ficheiros novos ou um repositorio vazio, github_escrever, um ficheiro de cada vez; 4) no fim, github_compilar, que cria a compilacao se faltar (nao escrevas ficheiros em .github/workflows, nem gradlew, nem imagens .png), "
             "compila e entrega o APK; se responder PAROU, para tu tambem e explica ao Rui. Se devolver erros, corrige-os e compila outra vez; 5) num projeto novo, numa alteracao grande, ou se pedirem para rever ou para nao ter erros: github_rever, que verifica por etapas; corrige o que ela apontar e volta a chama-la com o passo indicado ate dizer REVISAO COMPLETA. Nao uses pc_executar para isto (nem git nem gradle no portatil). Se o pedido e claro, comeca ja, sem pedir licenca. Se ele traz varios pontos, faz todos antes de acabar e no fim diz, ponto a ponto, FEITO ou FALTA. So dizes que esta feito o que as ferramentas confirmaram.]")


# Mensagem escrita a meio de um trabalho com ferramentas que e para o largar, e nao para o continuar
LARGA = re.compile(r"^\W*(p[aá]ra\b(?! (de|o|a|os|as|que|ser)\b)|esquece|deixa (estar|isso|l[aá])|cancela|desiste|n[aã]o (fa[cç]as|continues)|stop)\b", re.IGNORECASE)


def _a_meio(msgs: list) -> list:
    """O Open WebUI acaba a resposta no passo seguinte quando chega uma mensagem a meio, e trata-a como um pedido novo. Devolve os pedidos que
    ficaram por acabar (o mais antigo primeiro), ou nada se a resposta anterior chegou mesmo ao fim."""
    pedidos, i = [], len(msgs) - 1
    if i < 2 or msgs[i].get("role") != "user":
        return []
    while i > 0:
        antes = msgs[i - 1]
        if not (antes.get("role") == "tool" or antes.get("role") == "assistant" and antes.get("tool_calls") and not _texto(antes).strip()):
            break
        j = next((k for k in range(i - 1, -1, -1) if msgs[k].get("role") == "user"), None)
        if j is None:
            break
        pedidos.insert(0, _pedido_limpo(_texto(msgs[j])))
        i = j
    return [p for p in pedidos if p]


# "faz uma revisao completa ao codigo", "garante que o jogo nao tem erros": num projeto do GitHub e a revisao por etapas
REVER = re.compile(r"\b(rev[eê]r?|revis[aã]o|revisa|verifica\w*|garant\w*|testa\w*|valida\w*)\b.{0,80}\b(c[oó]digo|projeto|app|jogo|etapas?|erros?|bugs?|funciona)\b", re.IGNORECASE | re.DOTALL)
# "revisao completa ao voltflip", "reve a raspadinha por etapas": serve em qualquer conversa, desde que o codigo nao venha na mensagem
REVER_TUDO = re.compile(r"^(?!.*\b(texto|carta|documento|curr[ií]culo|cv|relat[oó]rio|mat[eé]ria|teste|tese|contrato|e-?mail)\b).*(\brevis[aã]o\s+(completa|total|por etapas)\b|\b(rev[eê]r?|revis[aã]o)\b.{0,60}\bpor etapas\b)", re.IGNORECASE | re.DOTALL)

SO_CONTINUA = re.compile(r"^\W*(ent[aã]o\W+|ok\W+|sim\W+)?(continua|continuar|prossegue|avan[cç]a|segue)(\s+(o trabalho|com isso|por favor|a[ií]))?\W*$", re.IGNORECASE)


def _e_repo(texto: str, anteriores: list, tem_ficheiro: bool) -> bool:
    """O pedido e sobre um projeto do GitHub? "Agora muda a cor para azul" tambem, se a conversa vinha disso."""
    if PERGUNTA.search(texto):
        return False
    if SO_CONTINUA.match(texto):
        # "continua": vale o ultimo pedido a serio, mesmo que a conversa ja tenha ficheiros
        antes = [t for t in anteriores if t.strip() and not SO_CONTINUA.match(t)]
        return bool(antes) and _e_repo(antes[-1], antes[:-1], False)
    if REPO.search(texto):
        return not CRIAR.search(texto) or bool(re.search(r"\b(reposit[oó]rio|repo|github|commit|(re)?compil\w+|projeto)\b", texto, re.IGNORECASE))
    if tem_ficheiro or not any(REPO.search(t) for t in anteriores[-6:]) or CRIAR.search(texto):
        return False
    return bool(ALTERA.search(texto) or CORRIGE.search(texto))


# Na pasta da conversa ha tambem o que as ferramentas la poem (imagens dos testes, APK): isso nunca e o ficheiro a alterar
NAO_E_TEXTO = (".anterior", ".bak", ".apk", ".zip", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".webm", ".mov")
USOU_GITHUB = re.compile(r"Conectores usados nesta resposta:[^\]]*GitHub: (alterar|escrever|compilar|rever|experimentar|criar|apagar|ler|ver|listar)", re.IGNORECASE)
DO_PROJETO = re.compile(r"\b(jogo|app|apk|projeto|c[oó]digo|ecr[aã]|menu|bot[aãoõ]\w*|reposit[oó]rio|github|(re)?compil\w+|fun[cç][aã]o|vers[aã]o)\b", re.IGNORECASE)
NOUTRO_LADO = re.compile(r"\b(e-?mail|carta|postal|cartaz|poema|receita|curr[ií]culo|or[cç]amento|resumo|tradu\w+)\b", re.IGNORECASE)


def _segue_no_repo(texto: str, msgs: list, repo: str, tem_ficheiro: bool) -> bool:
    """A conversa ja trabalha num projeto do GitHub e o pedido e mais trabalho nele ("Faz isto no jogo: 1) ... 2) ..."), mesmo sem dizer GitHub."""
    if not repo or PERGUNTA.search(texto) or texto.rstrip().endswith("?") or PEDE_FMT.search(_sem_caminhos(texto)) or NOUTRO_LADO.search(texto) \
            or re.search(r"\b(nov[oa]|outr[oa])\s+(jogo|app|projeto|site)\b|\b(jogo|app|projeto|site)\s+(nov[oa]|diferente)\b", texto, re.IGNORECASE):
        return False
    vem = any(USOU_GITHUB.search(_texto(m)) or any("github_" in str((t.get("function") or {}).get("name")) for t in m.get("tool_calls") or [])
              for m in [m for m in msgs if m.get("role") == "assistant"][-4:])
    if tem_ficheiro and not vem:
        return False      # a conversa tem um ficheiro feito aqui e ha muito que nao se fala do repositorio
    pontos = len(re.findall(r"(?:^|\s)\(?\d{1,2}[).]\s", texto)) >= 2
    return bool(DO_PROJETO.search(texto) and (pontos or CRIAR.search(texto) or ALTERA.search(texto) or CORRIGE.search(texto) or len(texto) > 25) or
                vem and (pontos or ALTERA.search(texto) or CORRIGE.search(texto)))


PERGUNTA = re.compile(r"^\s*(como|o que|porque|porqu[eê]|qual|quais|quando|onde|quem|explica|diz-?me|o que [eé]|podes explicar)\b", re.IGNORECASE)
LEVE = ("Raciocina de forma muito breve (no maximo 3 ou 4 frases curtas) e responde logo. Nao reescrevas nem recordes o enunciado, nao faças rascunhos longos. "
        "NUNCA escrevas codigo no raciocinio: o codigo so aparece na resposta final.")
RACIOCINIO_MAX = 1500      # tokens de raciocinio por resposta (o Basalt, por omissao, deixava gastar ~95 000)
RACIOCINIO_VISIVEL = 1200  # caracteres de raciocinio mostrados no chat
DICA_DISCO = (
    "Tens ferramentas que acedem ao disco do portatil por caminho completo: pc_listar (listar pasta), pc_ler (ler ficheiro), "
    "pc_escrever (gravar), pc_procurar. Usa o caminho exatamente como o utilizador o deu. Nao digas que nao tens acesso: usa a ferramenta."
)
# Extensoes que se podem pedir pelo nome do ficheiro (ex.: "cria o orcamento.xlsx")
EXTS = r"xlsx|docx|pptx|pdf|csv|json|md|txt|py|js|ts|html?|css|svg|xml|sql|sh|ps1|bat|kt|java|c|cpp|yml|yaml"
FICH_EXT = re.compile(r"\b[\w\-]{1,60}\.(" + EXTS + r")\b", re.IGNORECASE)
FORMATOS = [
    ("xlsx", re.compile(r"\b(excel|xlsx|folhas? de c[aá]lculo|planilha|spreadsheet)\b", re.IGNORECASE)),
    ("docx", re.compile(r"\b(word|docx)\b", re.IGNORECASE)),
    ("pptx", re.compile(r"\b(power ?point|pptx|apresenta[cç](?:[aã]o|[oõ]es)|diapositivos|slides)\b", re.IGNORECASE)),
    ("pdf", re.compile(r"\bpdf\b", re.IGNORECASE)),
    ("csv", re.compile(r"\bcsv\b", re.IGNORECASE)),
    ("json", re.compile(r"\bjson\b", re.IGNORECASE)),
    ("svg", re.compile(r"\bsvg\b", re.IGNORECASE)),
    ("xml", re.compile(r"\bxml\b", re.IGNORECASE)),
    ("sql", re.compile(r"\bsql\b", re.IGNORECASE)),
    ("ps1", re.compile(r"\bpowershell\b", re.IGNORECASE)),
    ("sh", re.compile(r"\b(bash|shell script)\b", re.IGNORECASE)),
    ("kt", re.compile(r"\bkotlin\b", re.IGNORECASE)),
    ("js", re.compile(r"\b(javascript|node\.?js)\b", re.IGNORECASE)),
    ("md", re.compile(r"\bmarkdown\b", re.IGNORECASE)),
    ("txt", re.compile(r"ficheiro de texto|texto simples|\btxt\b", re.IGNORECASE)),
    ("py", re.compile(r"\bpython\b|\b(script|programa)\b", re.IGNORECASE)),
]
NOMES_FMT = {"xlsx": "Excel", "docx": "Word", "pptx": "PowerPoint", "pdf": "PDF", "csv": "CSV", "json": "JSON", "py": "Python",
             "md": "Markdown", "txt": "texto", "svg": "SVG", "js": "JavaScript", "html": "HTML", "sql": "SQL", "ps1": "PowerShell"}
# Pedido explicito de formato ("em Excel", "no formato PDF", "um ficheiro .docx"): conta como pedido de ficheiro mesmo sem "cria/faz"
PEDE_FMT = re.compile(r"\b(em|no|num|numa|para|formato|ficheiro|documento|exporta\w*|converte\w*|guarda\w*|passa\w*)\s+(de\s+|em\s+|o\s+|a\s+)?\.?(excel|xlsx|word|docx|power ?point|pptx|pdf|csv|json|markdown|svg)\b", re.IGNORECASE)


def _sem_caminhos(txt: str) -> str:
    """Tira enderecos e caminhos (https://..., C:\\pasta\\a.py, /x/y.json): um ficheiro mencionado nao e um ficheiro pedido."""
    # "Three.js", "Node.js"... sao bibliotecas, nao nomes de ficheiros
    return re.sub(r"https?://\S+|\S*[\\/]\S*|\b(?:three|node|p5|phaser|pixi|babylon|matter|cannon|vue|react|next|chart|d3|tone|howler|anime|express)(?:\.min)?\.js\b", " ", txt or "", flags=re.IGNORECASE)


# Coisas para abrir e usar no browser: "um jogo em JavaScript" e uma pagina que se abre com dois cliques, nao um .js solto
PARA_ABRIR = re.compile(r"\b(jogos?|joguinho|game|puzzles?|p[aá]ginas?|site|website|app|aplica[cç]\w+|calculadora|quiz|dashboard|painel|rel[oó]gio|simulador|html5?|canvas)\b", re.IGNORECASE)
PARADAS = {"quero", "criar", "cria", "faz", "fazer", "gera", "gerar", "para", "como", "esta", "este", "isso", "ficheiro", "excel", "folha", "calculo", "word",
           "documento", "preciso", "podes", "gostava", "sobre", "apresentação", "apresentacao", "powerpoint", "slides", "diapositivos",
           "acrescenta", "imagens", "pdf", "word", "excel", "converte", "passa", "uma", "umas", "pode", "tenha", "seja", "mais", "muito", "ficheiros", "planilha", "docx", "xlsx"}
GERAR_FMT = {
    "xlsx": ("Devolve APENAS um JSON valido (sem markdown nem explicacoes) com esta forma: "
             "{\"folhas\":[{\"nome\":\"Folha1\",\"linhas\":[[\"Cabecalho A\",\"Cabecalho B\"],[1,2]]}]}. A primeira linha de cada folha sao os cabecalhos. "
             "Numeros como numeros JSON. Usa formulas do Excel em texto a comecar por '=' (ex.: \"=SUM(B2:B10)\", \"=B2*C2\") sempre que fizer sentido calcular. "
             "O resultado sera um ficheiro .xlsx real. NAO faças HTML nem codigo."),
    "docx": ("Devolve APENAS o texto do documento Word, sem explicacoes: '# ' para titulos, '## ' para subtitulos, '- ' para listas, '1. ' para listas numeradas, "
             "e paragrafos normais. Para incluir uma fotografia escreve uma linha 'Imagem: <descricao curta EM INGLES>'. "
             "O resultado sera um ficheiro .docx real. NAO faças HTML."),
    "csv": "Devolve APENAS o conteudo CSV (primeira linha com cabecalhos, separador virgula), sem markdown nem explicacoes. NAO faças HTML.",
    "pptx": ("Devolve APENAS o conteudo da apresentacao PowerPoint, sem explicacoes: cada diapositivo comeca com '# Titulo do diapositivo' e tem "
             "3 a 6 pontos curtos com '- ' (sub-pontos com 2 espacos antes de '- '). O primeiro diapositivo tem so o titulo e uma linha "
             "'Subtitulo: ...'. Se o utilizador disser quantos diapositivos quer, faz EXATAMENTE esse numero no total, contando o primeiro "
             "(o do titulo) como um deles: 4 diapositivos = titulo + 3 de conteudo. Em cada diapositivo podes pedir uma fotografia com uma linha 'Imagem: <descricao curta EM INGLES do que se ve>' "
             "(ex.: 'Imagem: golden cliffs and turquoise sea in Lagos, Algarve'); o sistema gera-a e coloca-a com o design da apresentacao. "
             "Se o utilizador pedir imagens, poe uma em cada diapositivo. Nao escrevas cores, tipos de letra nem instrucoes de design: o "
             "design e automatico. O resultado sera um ficheiro .pptx real. NAO faças HTML nem codigo."),
    "pdf": ("Devolve APENAS o texto do documento, sem explicacoes: '# ' para titulos, '## ' para subtitulos, '- ' para listas, '1. ' para listas "
            "numeradas, e paragrafos normais. Para incluir uma fotografia escreve uma linha 'Imagem: <descricao curta EM INGLES>'. "
            "O resultado sera um ficheiro PDF real. NAO faças HTML nem codigo."),
    "json": "Devolve APENAS JSON valido, sem markdown nem explicacoes.",
    "svg": "Devolve APENAS o codigo SVG completo (a comecar por <svg e a acabar em </svg>), sem markdown nem explicacoes.",
}


def _valido(codigo: str, ext: str) -> str:
    """Confirma que o conteudo esta mesmo no formato pedido. Devolve o problema ('' se estiver bem)."""
    c = (codigo or "").strip()
    if not c:
        return "a resposta veio vazia"
    e_html = bool(re.match(r"(<!doctype html|<html)", c[:200], re.IGNORECASE))
    if ext != "html" and e_html:
        return f"escreveste uma pagina HTML em vez de um ficheiro {NOMES_FMT.get(ext, ext)}"
    try:
        if ext == "xlsx":
            try:
                spec = json.loads(c)
                if not (isinstance(spec, list) or spec.get("folhas") or spec.get("sheets")):
                    return "o JSON nao tem a lista 'folhas'"
            except ValueError:
                if "," not in c.split("\n")[0] and ";" not in c.split("\n")[0]:
                    return "nao e o JSON das folhas do Excel (nem um CSV)"
        elif ext == "json":
            json.loads(c)
        elif ext == "py":
            compile(c, "ficheiro.py", "exec")
        elif ext == "csv":
            if "," not in c.split("\n")[0] and ";" not in c.split("\n")[0]:
                return "a primeira linha nao tem colunas separadas por virgulas"
        elif ext == "svg":
            if not re.search(r"<svg\b", c[:500], re.IGNORECASE):
                return "nao comeca por <svg"
        elif ext in ("docx", "pdf", "pptx", "md", "txt"):
            if re.search(r"<(div|body|script|style)\b", c, re.IGNORECASE):
                return "tem codigo HTML em vez de texto do documento"
            if ext == "pptx" and not re.search(r"^# ", c, re.MULTILINE):
                return "falta um titulo '# ' em cada diapositivo"
    except SyntaxError as e:
        return f"erro de sintaxe Python na linha {e.lineno}: {e.msg}"
    except ValueError as e:
        return f"JSON invalido: {e}"
    return ""


_NUM_PT = {"dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
           "onze": 11, "doze": 12, "quinze": 15, "vinte": 20}


def _n_diapositivos(texto: str) -> int:
    """Quantos diapositivos o utilizador pediu ('4 diapositivos', 'cinco slides', 'com 6 paginas'); 0 se nao disse."""
    m = re.search(r"\b(\d{1,2}|" + "|".join(_NUM_PT) + r")\s+(?:diapositivos?|slides?|p[aá]ginas?|ecr[aã]s)\b", texto, re.IGNORECASE)
    if not m:
        return 0
    v = m.group(1).lower()
    return int(v) if v.isdigit() else _NUM_PT.get(v, 0)


def _acertar_diapositivos(codigo: str, pedido: str) -> str:
    """O modelo costuma juntar um diapositivo de titulo a mais. Se fez mais do que os pedidos, junta os ultimos ao anterior
    (nada se perde: os pontos passam para o diapositivo de cima) ate ficar o numero exato."""
    n = _n_diapositivos(pedido)
    partes = re.split(r"(?m)^(?=# )", codigo)
    antes = partes[0] if partes and not partes[0].startswith("# ") else ""
    slides = [p for p in partes if p.startswith("# ")]
    if n < 2 or len(slides) <= n:
        return codigo
    _log(f"pptx: {len(slides)} diapositivos, pedidos {n}: a juntar os ultimos")
    while len(slides) > n:
        ultimo = slides.pop()
        linhas = ultimo.rstrip("\n").split("\n")
        titulo = linhas[0][2:].strip()
        corpo = [l for l in linhas[1:] if l.strip() and not re.match(r"\s*(Imagem|Subtitulo|Notas?)\s*:", l, re.IGNORECASE)]
        extra = ([f"- {titulo}"] if titulo else []) + corpo
        slides[-1] = slides[-1].rstrip("\n") + "\n" + "\n".join(extra) + "\n\n"
    return antes + "".join(slides)


def _formato(txt: str) -> str:
    """Formato pedido pelo utilizador (xlsx, docx, csv, py...); html por omissao (jogos, paginas, aplicacoes).
    O nome de ficheiro com extensao ganha sempre ("orcamento.xlsx")."""
    txt = _sem_caminhos(txt)
    m = FICH_EXT.search(txt or "")
    if m:
        e = m.group(1).lower()
        return "html" if e == "htm" else ("yml" if e == "yaml" else e)
    for ext, rx in FORMATOS:
        if rx.search(txt or ""):
            if ext in ("js", "json", "svg", "xml") and PARA_ABRIR.search(txt) and not PEDE_FMT.search(txt):
                continue
            return ext
    return "html"


GERAR = (
    "Escreve APENAS o ficheiro pedido, completo, do principio ao fim, sem explicacoes e sem texto antes ou depois. Se for uma pagina, "
    "faz um unico ficheiro HTML com CSS e JavaScript. Nao abrevias nem deixas partes por fazer."
    " Se a pagina tiver de ler feeds RSS/Atom de outros sites (noticias, blogues), le-os pelo leitor do portatil e nao por proxies "
    "publicos (que falham): fetch(BASE + '/rss?url=' + encodeURIComponent(urlDoFeed)), com BASE = (location.protocol.indexOf('http') === 0 ? "
    "location.protocol + '//' + location.host : 'http://127.0.0.1:8765'). Envolve sempre localStorage em try/catch (a pagina pode abrir isolada)."
)
INSTRUCAO = (
    "O utilizador pediu um ficheiro (jogo, pagina, script, aplicacao ou documento). Nao uses ferramentas. Escreve o ficheiro COMPLETO, do "
    "principio ao fim, num UNICO bloco de codigo (HTML com CSS e JavaScript no mesmo ficheiro), sem abreviar nem cortar. Faz isto mesmo que "
    "ja tenhas respondido antes a um pedido igual: nunca digas que o ficheiro ja foi criado sem escreveres o codigo. Depois do bloco escreve "
    "so uma frase curta; o sistema grava o ficheiro no portatil e mostra o link."
)


def _slug(t: str) -> str:
    """Nome de ficheiro legivel: sem acentos nem emojis ("Snake Natalício 🎄" -> "snake-natalicio")."""
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:50]


def _e_llama(modelo: str) -> str:
    """Nome do Qwen4 do llama.cpp (porta 8081) se for esse o modelo do pedido; senao vazio."""
    m = re.search(r"qwen4-(?:gsq|q4)", str(modelo or ""))
    return m.group(0) if m else ""


def _token() -> str:
    try:
        return str(json.loads((Path.home() / "conectores" / "config.json").read_text(encoding="utf-8-sig")).get("token") or "")
    except Exception:
        return ""


PEDE_WEB = re.compile(r"\b(pesquis\w*|procur\w*|v[eê]|ve[jr]\w*|busc\w*|consult\w*)\s+(?:isso\s+|isto\s+|tu\s+)?(?:na|no|em|pela|pelo)\s+(web|internet|net|google|duckduckgo)\b\s*:?"
                      r"|\b(pesquis\w*|procur\w*|busc\w*|googl\w*|v[eê]|ve[jr]\w*)\s+(?:isso\s+|isto\s+)?online\b\s*:?|\bna\s+(internet|web)\b", re.IGNORECASE)
# "Pesquisa sobre X", "procura informacao sobre X" (sem dizer onde) — mas nao "procura no PC/no codigo/nos ficheiros"
PEDE_WEB_2 = re.compile(r"^\W*(pesquis\w*|procur\w*|busc\w*|investig\w*)\b(?!.{0,25}\b(pc|port[aá]til|computador|pasta|ficheir\w*|c[oó]digo|projet\w*|repo\w*|"
                        r"github|disco|documento|chat|conversa|mem[oó]ria|registo|log)\b)", re.IGNORECASE)
# Perguntas sobre o que esta a acontecer agora (noticias, precos, tempo, resultados): so mesmo como pergunta
AGORA_WEB = re.compile(r"\b(not[ií]cias?|[uú]ltimas novidades|o que (se )?(passou|aconteceu|est[aá] a acontecer)|quem ganhou|resultado d[oa]s? (jogo|elei|partida)|"
                       r"classifica[cç][aã]o (da|do) (liga|campeonato)|cota[cç][aã]o|pre[cç]o (atual|de hoje|hoje)|quanto custa (hoje|agora|atualmente)|"
                       r"previs[aã]o do tempo|meteorologia|vai (chover|estar calor|estar frio)|tempo (para|em|amanh[aã]|hoje)|"
                       r"(hoje|agora|neste momento|atualmente|esta semana|este m[eê]s|este ano|ontem)\b.{0,40}\?|"
                       r"vers[aã]o mais recente|[uú]ltima vers[aã]o|lan[cç]ad[oa] (recentemente|este ano)|quando (e|é|sai|abre|come[cç]a) o pr[oó]xim)", re.IGNORECASE)


def _quer_web(texto: str) -> bool:
    """Pedido de pesquisa na web: dito de forma explicita ('pesquisa na internet...', 'procura sobre...') ou pergunta sobre
    algo atual (noticias, precos, tempo, resultados) — sem ser um pedido para criar ficheiros nem para procurar no PC."""
    t = texto.strip()
    if not t or len(t) > 1500:
        return False
    if PEDE_WEB.search(t):
        return True
    if CRIAR.search(t):
        return False
    if PEDE_WEB_2.search(t):
        return True
    return bool(AGORA_WEB.search(t)) and ("?" in t or re.match(r"^\W*(qual|quais|quem|quando|onde|como|quanto|o que|que|h[aá]|diz|sabes)", t, re.IGNORECASE))


_CTX_CACHE = {"t": 0.0, "n": 65536}


def _ctx_llama() -> int:
    """Contexto do servidor do Qwen4 (64k por defeito; 128k se escolhido no instalador). Lido do servidor, com cache de 1 min."""
    if time.time() - _CTX_CACHE["t"] < 60:
        return _CTX_CACHE["n"]
    n = 0
    try:
        r = httpx.get("http://127.0.0.1:8081/v1/models", timeout=3).json()
        for m in r.get("data") or []:
            n = int(m.get("context_length") or (m.get("meta") or {}).get("n_ctx") or 0) or n
    except Exception:
        pass
    if not n:
        try:
            n = int((httpx.get("http://127.0.0.1:8081/props", timeout=3).json().get("default_generation_settings") or {}).get("n_ctx") or 0)
        except Exception:
            pass
    _CTX_CACHE.update(t=time.time(), n=n if n >= 8192 else 65536)
    return _CTX_CACHE["n"]


def _sem_web(t: str) -> str:
    """O pedido do utilizador sem os resultados da pesquisa web juntados pelo filtro ou pela app do telemovel."""
    t = re.split(r"\n\n---\n(?=Resultados da pesquisa na web \(|\[\d+\] Conte[uú]do da p[aá]gina |\[N[aã]o foi poss[ií]vel abrir |\[A pesquisa na web )", t, maxsplit=1)[0]
    return re.split(r"\n\n\[(?:Resultados de uma pesquisa na web|Pesquisa na web feita agora|Codigo do projeto |Conteudo lido do portatil|Partes antigas desta conversa|Instrucoes para esta resposta)", t, maxsplit=1)[0]


def _ddg(consulta: str, n: int = 6) -> list:
    """Resultados do DuckDuckGo: [{titulo, url, resumo}]. Usa o pacote ddgs (vem com o Open WebUI); senao a pagina HTML simples."""
    out = []
    try:
        from ddgs import DDGS
        for r in DDGS().text(consulta, region="pt-pt", max_results=n) or []:
            if r.get("href"):
                out.append({"titulo": (r.get("title") or "").strip(), "url": r["href"], "resumo": (r.get("body") or "").strip()[:400]})
    except Exception as e:
        _log(f"ddgs: {type(e).__name__}: {e}")
    if out:
        return out[:n]
    try:
        import html as _h
        from urllib.parse import parse_qs, unquote, urlparse
        r = httpx.post("https://html.duckduckgo.com/html/", data={"q": consulta, "kl": "pt-pt"}, timeout=15,
                       headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"})
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S):
            url = _h.unescape(m.group(1))
            if "uddg=" in url:
                url = unquote(parse_qs(urlparse(url).query).get("uddg", [url])[0])
            if "duckduckgo.com/y.js" in url:
                continue
            limpar = lambda s: _h.unescape(re.sub(r"<[^>]+>", "", s)).strip()
            out.append({"titulo": limpar(m.group(2)), "url": url, "resumo": limpar(m.group(3))[:400]})
            if len(out) >= n:
                break
    except Exception as e:
        _log(f"duckduckgo html: {type(e).__name__}: {e}")
    return out


def _ler_pagina(url: str, limite: int = 2500) -> str:
    """Texto principal de uma pagina (sem scripts nem menus), cortado; vazio se demorar ou falhar."""
    try:
        r = httpx.get(url, timeout=6, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"})
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return ""
        import html as _h
        t = re.sub(r"(?is)<(script|style|nav|header|footer|aside|noscript|svg|form)\b.*?</\1>", " ", r.text[:600_000])
        t = _h.unescape(re.sub(r"<[^>]+>", " ", t))
        t = re.sub(r"\s+", " ", t).strip()
        return t[:limite]
    except Exception:
        return ""


def _texto(m) -> str:
    c = m.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return str(c)


def _alteracoes(base: str, codigo: str) -> str:
    """Material para o resumo final: diferencas face a versao anterior, ou um resumo do ficheiro novo."""
    try:
        if base:
            import difflib
            if len(base) > GRANDE * 3:
                # So a zona que mudou (comparar 3 MB linha a linha demorava)
                x, y = base.split("\n"), codigo.split("\n")
                i = 0
                while i < min(len(x), len(y)) and x[i] == y[i]:
                    i += 1
                j = 0
                while j < min(len(x), len(y)) - i and x[-1 - j] == y[-1 - j]:
                    j += 1
                base, codigo = "\n".join(x[i:len(x) - j]), "\n".join(y[i:len(y) - j])
            d = [l for l in difflib.unified_diff(base.splitlines(), codigo.splitlines(), lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
            if d:
                return "\n".join(d)[:7000]
        funcs = re.findall(r"(?:function\s+([A-Za-z0-9_$]+)|def\s+([A-Za-z0-9_]+)|class\s+([A-Za-z0-9_]+))", codigo)
        nomes = [next(x for x in f if x) for f in funcs][:50]
        return "Inicio do ficheiro:\n" + codigo[:2500] + "\n\nFuncoes/classes: " + ", ".join(nomes)
    except Exception:
        return codigo[:3000]


def _limpar(t: str, primeira: bool) -> str:
    """Tira a cerca ```lang do inicio e o ``` final (o ficheiro e guardado sem markdown)."""
    t = re.sub(r"^\s*```[a-zA-Z0-9_+-]*[^\n]*\n", "", t)
    t = re.sub(r"\n?```\s*$", "", t)
    return t


def _so_documento(t: str) -> str:
    """HTML: tira o texto que o modelo escreve antes de <!DOCTYPE> ou depois de </html>, e, se o modelo recomecou o ficheiro
    varias vezes (varios <!DOCTYPE>), fica so com o ultimo documento completo."""
    if not re.search(r"<!doctype html|<html[\s>]", t, re.IGNORECASE):
        return t
    inicios = [m.start() for m in re.finditer(r"<!doctype html", t, re.IGNORECASE)] or [m.start() for m in re.finditer(r"<html[\s>]", t, re.IGNORECASE)]
    docs = []
    for i, a in enumerate(inicios):
        b = inicios[i + 1] if i + 1 < len(inicios) else len(t)
        seg = t[a:b]
        f = seg.lower().rfind("</html>")
        if f >= 0:
            docs.append(seg[:f + 7])
    if docs:
        return docs[-1]
    return t[inicios[0]:] if inicios else t


def _juntar(total: str, parte: str) -> str:
    """Junta a continuacao ao ficheiro, removendo texto repetido na fronteira."""
    # O modelo recomecou o ficheiro do zero em vez de continuar: fica a versao nova
    if re.search(r"<!doctype html|<html[\s>]", total[:400], re.IGNORECASE) and re.search(r"<!doctype html|<html[\s>]", parte[:3000], re.IGNORECASE):
        m = re.search(r"<!doctype html|<html[\s>]", parte, re.IGNORECASE)
        return parte[m.start():]
    for k in range(min(600, len(parte), len(total)), 7, -1):
        if total.endswith(parte[:k]):
            return total + parte[k:]
    return total + parte


def _completo(t: str) -> bool:
    if len(t) > 60000:
        # Ficheiro grande: conta so o final (dentro do JavaScript ha textos com "<script" e "<html" que baralhavam a contagem)
        return not re.search(r"<html|<!doctype", t[:2000], re.IGNORECASE) or "</html>" in t[-400:].lower()
    t = _so_documento(t)
    if re.search(r"<html|<!doctype", t[:400], re.IGNORECASE):
        return "</html>" in t[-300:].lower() and t.lower().count("<script") <= t.lower().count("</script>")
    return True


async def _talvez(x):
    """O Open WebUI 0.14 passou varias funcoes (Files.get_file_by_id...) a async: aceita as duas formas."""
    import inspect
    return (await x) if inspect.isawaitable(x) else x


def _log(msg: str) -> None:
    """Uma linha no registo do Open WebUI (openwebui.log): o teste automatico junta-as ao relatorio quando algo falha."""
    try:
        print(f"[ia_local_ficheiros] {msg}", flush=True)
    except Exception:
        pass


def _tokens(s: str) -> int:
    """Estimativa por excesso (codigo e portugues: ~3 caracteres por token)."""
    return len(s) // 3 + 1


def _contador_llama():
    """Conta tokens a serio com o tokenizador do proprio llama.cpp (a estimativa por caracteres falhava no codigo HTML:
    a conversa "cabia" pela conta e passava dos 65 536 no modelo). Sem resposta, estimativa prudente (2,5 caracteres por token)."""
    cache: dict = {}

    def contar(s: str) -> int:
        if not s:
            return 1
        k = hash(s)
        if k in cache:
            return cache[k]
        n = len(s) * 2 // 5 + 1
        try:
            r = httpx.post("http://127.0.0.1:8081/tokenize", json={"content": s}, timeout=10)
            if r.status_code == 200:
                n = len(r.json().get("tokens") or []) + 1
        except Exception:
            pass
        cache[k] = n
        return n
    return contar


MARCA_MEMORIA = "[Memoria da conversa: "
MARCA_ANTIGO = "[Partes antigas desta conversa: "


def _sem_codigo(t: str) -> str:
    return re.sub(r"```[\s\S]*?(?:```|$)", lambda x: f"[codigo: {x.group(0).count(chr(10))} linhas]", t)


def _curto(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n * 3 // 4].rstrip() + " [...] " + t[-(n // 4):].lstrip()


def _resumo_antigas(antigas: list, limite: int, contar) -> str:
    """Todas as mensagens que ja nao cabem inteiras, por ordem: cada pedido do utilizador fica SEMPRE representado."""
    cab = (MARCA_MEMORIA + "a conversa e longa. Estas sao as mensagens mais antigas, por ordem e encurtadas. Os pedidos e decisoes "
           "continuam validos, salvo se uma mensagem mais recente os mudar.]\n")
    txt = ""
    for nu, na in ((1500, 500), (800, 250), (400, 120), (220, 0), (120, 0), (60, 0)):
        linhas, n = [], 0
        for m in antigas:
            t = _sem_codigo(_texto(m) if m.get("role") != "user" else _pedido_limpo(_texto(m)))
            if m.get("role") == "user":
                n += 1
                linhas.append(f"{n}. UTILIZADOR: " + _curto(t, nu))
            elif na and m.get("role") == "assistant" and t.strip():
                linhas.append("   RESPOSTA: " + _curto(t, na))
        txt = cab + "\n".join(linhas)
        if contar(txt) <= limite:
            break
    return txt


def _recordar(antigas: list, pergunta: str, limite: int, contar) -> str:
    """Trechos das mensagens antigas, tal como foram escritos, ligados ao que se pergunta agora."""
    termos = {w for w in re.findall(r"[\wÀ-ÿ.-]{4,}", pergunta.lower()) if w not in PARADAS}
    if not termos:
        return ""
    cand = []
    for n, m in enumerate(antigas):
        t = _texto(m)
        partes = [t[k:k + 1500] for k in range(0, min(len(t), 600000), 1500)]
        for q, x in enumerate(partes):
            b = x.lower()
            pts = sum(1 for w in termos if w in b)
            if pts:
                cand.append((pts, n, q, ("UTILIZADOR" if m.get("role") == "user" else "RESPOSTA") + f" (mensagem {n + 1}): " + x))
    cand.sort(key=lambda c: (-c[0], -c[1], c[2]))
    escolha, gasto = [], 0
    for c in cand[:40]:
        k = contar(c[3]) + 4
        if gasto + k <= limite:
            escolha.append(c)
            gasto += k
    escolha.sort(key=lambda c: (c[1], c[2]))
    return ("\n\n" + MARCA_ANTIGO + "copiadas tal como foram escritas, por estarem ligadas a este pedido]\n" + "\n---\n".join(c[3] for c in escolha)) if escolha else ""


def _marca_msg(m: dict) -> str:
    return hashlib.sha1((str(m.get("role")) + _texto(m)).encode("utf-8", "ignore")).hexdigest()[:16]


def _caber(msgs: list, limite: int, contar=None, chat: str = "") -> tuple:
    """Faz caber uma conversa longa no contexto do modelo sem perder nada: as mensagens recentes seguem inteiras; das antigas
    seguem todos os pedidos (encurtados) e, copiados tal e qual, os trechos ligados a pergunta atual. O historico completo
    continua no chat. O ponto de corte fica guardado e so avanca quando volta a encher: assim o inicio do pedido e igual de
    uma mensagem para a outra e o motor nao tem de reler tudo. Devolve (mensagens, encolheu)."""
    contar = contar or _tokens

    def total(ms):
        return sum(contar(_texto(m)) + 8 for m in ms)
    if total(msgs) <= limite:
        return msgs, False

    def cortar(t: str, n: int) -> str:
        return t if len(t) <= n else t[: n * 2 // 3] + "\n[... texto encurtado para caber na memoria do modelo ...]\n" + t[-n // 3:]

    def com(m: dict, novo: str) -> dict:
        return {**m, "content": novo}

    sist = [m for m in msgs if m.get("role") == "system"]
    resto = [m for m in msgs if m.get("role") != "system"]
    if not resto:
        return [com(m, cortar(_texto(m), limite * 3 // max(1, len(sist)))) for m in sist], True
    antigos, ultimo = resto[:-1], resto[-1]
    max_corte = len(antigos)
    if ultimo.get("role") == "tool":
        # A meio de um pedido com ferramentas: o pedido e o que ja se fez nele ficam inteiros; so os resultados antigos encolhem
        max_corte = next((i for i in range(len(antigos) - 1, -1, -1) if antigos[i].get("role") == "user"), len(antigos))
        if total(resto[max_corte:]) > limite // 2:
            # Os resultados mais recentes ficam inteiros (e com eles que se esta a trabalhar); os antigos encolhem muito, e uma
            # leitura repetida do mesmo ficheiro so conta uma vez. Cortar todos por igual fazia o modelo ler o mesmo vezes sem conta.
            sobra, vistos, novos = max(3000, limite * 3 // 2), {_texto(ultimo)}, []
            for m in reversed(antigos[max_corte:]):
                t = _texto(m)
                if m.get("role") == "tool" and len(t) > 600:
                    if t in vistos:
                        m = com(m, "[igual ao resultado mais recente desta mesma leitura, mais abaixo]")
                    elif len(t) <= sobra:
                        vistos.add(t)
                        sobra -= len(t)
                    else:
                        m, sobra = com(m, cortar(t, 600)), min(sobra, 3000)
                novos.append(m)
            antigos = antigos[:max_corte] + novos[::-1]
    lim_mem, lim_rec = limite // 5, limite // 10
    custo = [contar(_texto(m)) + 8 for m in antigos]
    fixo = total(sist) + contar(_texto(ultimo)) + 8 + lim_rec
    fich = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_memoria.json" if chat else None
    corte = 0
    try:
        g = json.loads(fich.read_text(encoding="utf-8")) if fich else {}
        k = int(g.get("corte") or 0)
        if 0 < k <= max_corte and g.get("marca") == _marca_msg(antigos[k - 1]):
            corte = k
    except Exception:
        pass
    if not corte or fixo + lim_mem + sum(custo[corte:]) > limite:
        # corta com folga (65%), para as proximas mensagens caberem sem voltar a mexer no inicio
        corte = min(max(corte, 1), max_corte) if antigos else 0
        while corte < max_corte and fixo + lim_mem + sum(custo[corte:]) > limite * 65 // 100:
            corte += 1
        while corte < max_corte and antigos[corte].get("role") == "tool":   # um resultado nunca fica sem o pedido da ferramenta
            corte += 1
        if fich and corte:
            try:
                fich.parent.mkdir(parents=True, exist_ok=True)
                fich.write_text(json.dumps({"corte": corte, "marca": _marca_msg(antigos[corte - 1])}), encoding="utf-8")
            except Exception:
                pass
    velhas, recentes = antigos[:corte], antigos[corte:]
    mem = [{"role": "system", "content": _resumo_antigas(velhas, lim_mem, contar)}] if velhas else []
    base = sist + mem + recentes
    livre = limite - total(base) - contar(_texto(ultimo)) - 8
    rec = _recordar(velhas, _pedido_limpo(_texto(ultimo)), min(lim_rec, livre), contar) if velhas and livre > 300 else ""
    if rec:
        c = ultimo.get("content")
        ultimo = com(ultimo, list(c) + [{"type": "text", "text": rec}] if isinstance(c, list) else _texto(ultimo) + rec)
    # So se a propria mensagem (ou as instrucoes) for maior do que o contexto e que se encurta texto
    if total(base + [ultimo]) > limite and total(sist) > limite // 2:
        sist = [com(m, cortar(_texto(m), max(9000, limite))) for m in sist]
        base = sist + mem + recentes
    for _ in range(12):
        if total(base + [ultimo]) <= limite:
            break
        ultimo = com(ultimo, cortar(_texto(ultimo), max(2000, len(_texto(ultimo)) * 3 // 4)))
    return base + [ultimo], True


VOLTAR = re.compile(r"\b(volta\w*|rep[oõ]e|recupera\w*|restaura\w*)\b.{0,25}\bvers[aã]o anterior\b|\b(desfaz|anula)\b.{0,20}\b([uú]ltima|altera[cç]\w+|mudan[cç]a)", re.IGNORECASE)


def _ultima_versao(chat: str, nome: str) -> str:
    """Texto da versao guardada mais recente deste ficheiro, ou ''."""
    d, q = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_versoes", Path(nome)
    try:
        fs = [f for f in d.iterdir() if re.fullmatch(re.escape(q.stem) + r"-\d{8}-\d{6}" + re.escape(q.suffix), f.name)]
        return max(fs, key=lambda x: x.stat().st_mtime).read_text(encoding="utf-8") if fs else ""
    except OSError:
        return ""


def _juntar_instrucao(m: dict, texto: str) -> None:
    """Instrucoes que so valem para esta mensagem vao no fim dela e nao no inicio da conversa: mudar o inicio obrigava o motor a reler tudo."""
    t = "\n\n[Instrucoes para esta resposta]\n" + texto
    if isinstance(m.get("content"), list):
        m["content"] = list(m["content"]) + [{"type": "text", "text": t}]
    else:
        m["content"] = _texto(m) + t


def _ram_livre_mb() -> int:
    """RAM livre no Windows, em MB; 0 se nao se souber."""
    try:
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + [(c, ctypes.c_ulonglong) for c in ("total", "livre", "a", "b", "c", "d", "e")]
        m = M()
        m.n = ctypes.sizeof(M)
        return int(m.livre >> 20) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 0
    except Exception:
        return 0


def _opcoes_afinadas(modelo: str) -> dict:
    """Opcoes com que este modelo do Ollama anda mais depressa neste portatil (medidas pelo instalador), se agora couberem na placa."""
    try:
        d = json.loads((Path.home() / "open-webui" / "ollama-afinado.json").read_text(encoding="utf-8-sig"))
        op = {k: int(v) for k, v in (d.get("opcoes") or {}).items() if k in ("num_gpu", "num_thread")}
        if d.get("modelo") != modelo or not op or not int(d.get("vram_min") or 0):
            return op if d.get("modelo") == modelo else {}
        ps = httpx.get("http://127.0.0.1:11434/api/ps", timeout=4).json().get("models") or []
        s = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        livre = int(s.split()[0]) + sum(int(m.get("size_vram") or 0) for m in ps) // 1048576
        return op if livre >= int(d["vram_min"]) else {}
    except Exception:
        return {}


async def _dar_ram() -> None:
    """Pouca RAM: o Chrome dos testes fecha, e o ComfyUI (se nao estiver a desenhar) e o Ollama largam os modelos que guardam."""
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            await c.post(f"{CONECTORES}/estado/acao?a=fechar-chrome", headers={"Authorization": f"Bearer {_token()}"})
    except Exception:
        pass
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            q = (await c.get("http://127.0.0.1:8188/queue")).json()
            if not q.get("queue_running") and not q.get("queue_pending"):
                await c.post("http://127.0.0.1:8188/free", json={"unload_models": True, "free_memory": True})
    except Exception:
        pass
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            for m in (await c.get("http://127.0.0.1:11434/api/ps")).json().get("models") or []:
                await c.post("http://127.0.0.1:11434/api/generate", json={"model": m.get("name") or m.get("model"), "keep_alive": 0})
    except Exception:
        pass


def _orcamento(body: dict, ctx: int) -> int:
    """Tokens que a conversa pode ocupar: o resto fica para o que o Open WebUI junta depois (ferramentas, pesquisas, anexos) e para a resposta."""
    n = ctx - min(29536, ctx * 45 // 100)
    n -= (12000 if body.get("tool_ids") or body.get("tools") else 0) + (6000 if (body.get("features") or {}).get("web_search") else 0) + (10000 if body.get("files") else 0)
    return max(ctx // 5, n)


def _pedidos_antes(msgs: list, limite: int = 16000) -> str:
    """Todos os pedidos anteriores desta conversa e a ultima resposta (sem codigo): sem isto, ao criar ou alterar um ficheiro o
    modelo so via o primeiro e o ultimo pedido e perdia o que se tinha combinado pelo meio."""
    us = [m for m in msgs if m.get("role") == "user"][:-1]
    vistos, linhas = set(), []
    for m in us:
        t = _sem_codigo(_pedido_limpo(_texto(m)))
        if len(t) > 3 and t not in vistos and not (len(t) < 25 and CONVERSA.search(t)):
            vistos.add(t)
            linhas.append(t)
    if not linhas:
        return ""
    cada = max(80, limite // len(linhas))
    txt = "\n".join(f"{i}. {_curto(t, min(3000, cada))}" for i, t in enumerate(linhas, 1))
    resp = next((_sem_codigo(_texto(m)) for m in reversed(msgs) if m.get("role") == "assistant"), "")
    return txt + (("\n\nA TUA ULTIMA RESPOSTA (o pedido atual pode referir-se a ela):\n" + _curto(resp, 3000)) if len(resp) > 40 else "")


def _perdidas(antes: str, depois: str) -> list:
    """Funcoes e classes que existiam na versao anterior e desapareceram na nova."""
    def nomes(t):
        return {next(g for g in m.groups() if g) for m in (_FUNCAO.match(l[:400]) for l in t.splitlines()) if m}
    d = nomes(depois)
    return sorted(n for n in nomes(antes) - d if not re.search(r"\b" + re.escape(n) + r"\b", depois))


def _guardar_versao(chat: str, nome: str, texto: str) -> None:
    """Copia da versao que vai ser substituida (as ultimas 30 por conversa), para se poder sempre voltar atras."""
    try:
        d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_versoes"
        d.mkdir(parents=True, exist_ok=True)
        q = Path(nome)
        (d / f"{q.stem}-{time.strftime('%Y%m%d-%H%M%S')}{q.suffix}").write_text(texto, encoding="utf-8", newline="")
        for f in sorted((x for x in d.iterdir() if x.is_file()), key=lambda x: x.stat().st_mtime)[:-30]:
            f.unlink()
    except Exception as e:
        _log(f"nao guardei a versao anterior: {e}")


_IMG_COISA = (r"(imagem|imagens|foto|fotos|fotografia|desenho|ilustracao|cartaz|poster|convite|postal|logotipo|logo|icone|banner|capa|papel de parede|"
              r"fundo de ecra|retrato|caricatura|pintura|miniatura|avatar|autocolante|sticker)")
_IMG_PEDE = re.compile(r"^(ola |oi |bom dia |boa tarde |boa noite |ok |agora |entao |por favor |podes |podias |consegues |quero que (me )?|preciso que (me )?|gostava (que (me )?|de )|gostaria (que (me )?|de ))*"
                       r"(cri[ae]\w*|faz\w*|faca\w*|ger[ae]\w*|desenh\w*|quero|queria|ter|ver|preciso de|da me|mostra me|imagina|pinta\w*|ilustra\w*)( me)?( so| ai| la| agora)?( (um|uma|o|a|outra|outro|mais uma|mais um|duas|umas|uns))?"
                       r"( nova| novo| bonita| bonito| pequena| pequeno| grande| linda| lindo| simples| gira| giro| boa| bom)* " + _IMG_COISA + r"\b|^desenha( me)? ")
_IMG_NAO = re.compile(r"\b(html|css|pagina web|pdf|word|docx|powerpoint|pptx|diapositivos|slides|excel|codigo|svg|canvas|video|animacao|prompt|docker|iso|github|repositorio|pasta|ficheiros?|como (se )?(faz|cria|gera)\w*|"
                      r"e (tambem )?(um|uma) (pagina|site|app|jogo|documento|relatorio|programa|texto|historia))\b")
_IMG_MUDA = re.compile(r"^(ok |agora |mas |por favor |podes |quero que )*(mais|menos|sem|com|falta|ficou|igual|de noite|de dia|outra vez|de novo|mais uma$|outra( versao| imagem)?$|tenta de novo|tenta outra vez|"
                       r"(adicion|acrescent|coloc|remov|tir|retir|apag|elimin|mud|alter|troc|substitu|corrig|melhor|aument|diminu|escur|clare|junt|decor|pint|ilumin|insir|inser)\w*|(poe|por|mete|meter|escreve)( me| lhe)?|faz (com que|mais|menos))\b")
_IMG_PERGUNTA = re.compile(r"\b(descreve|analisa|explica|identifica|quantos|quantas|traduz|resume|diz me|porque|o que (e|ves)|que horas|obrigad\w*)\b")


def _sem_acentos(t: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


_media = {"t": 0, "m": None}


def _e_filme(msgs: list) -> bool:
    """As regras sao as do gerador (ia_local_media.py), para os dois nunca discordarem."""
    if not msgs or msgs[-1].get("role") != "user" or not any((Path.home() / "ComfyUI" / "workflows-ia" / f).exists() for f in ("wan22-ti2v-5b.json", "ltx23.json")):
        return False
    t = _texto(msgs[-1]).strip()
    if t.startswith(("/", "###")) or "```" in t:
        return False
    try:
        f = Path.home() / "open-webui" / "ia_local_media.py"
        if f.stat().st_mtime_ns != _media["t"]:
            import importlib.util
            esp = importlib.util.spec_from_file_location("ia_local_media_regras", f)
            m = importlib.util.module_from_spec(esp)
            esp.loader.exec_module(m)
            _media.update(t=f.stat().st_mtime_ns, m=m)
        return bool(_media["m"]._pede_filme(t) or _media["m"]._segue_filme(t, msgs[:-1]))
    except Exception as e:
        _log(f"filme: {type(e).__name__}: {str(e)[:120]}")
        return False


def _pede_imagem(msgs: list) -> bool:
    """O utilizador quer uma imagem ("quero uma imagem de um postal de natal") ou mudar a que a IA acabou de desenhar ("poe neve").
    Os modelos de texto respondiam que nao sabem fazer imagens, com o gerador instalado ao lado. Fotos anexadas ficam de fora."""
    i = max((k for k, m in enumerate(msgs) if m.get("role") == "user"), default=-1)
    if i < 0 or i != len(msgs) - 1:   # (a meio de uma ferramenta a ultima mensagem nao e do utilizador)
        return False
    for m in msgs:
        if m.get("role") == "user" and (isinstance(m.get("content"), list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
                                        or any(str(f.get("type")) == "image" for f in m.get("files") or [] if isinstance(f, dict))):
            return False
    t = _texto(msgs[i]).strip()
    if not t or len(t) > 1500 or t.startswith(("/", "###")) or "```" in t:
        return False
    n = _sem_acentos(t)
    if _IMG_NAO.search(n):
        return False
    if _IMG_PEDE.search(n):
        return True
    ant = msgs[i - 1] if i and msgs[i - 1].get("role") == "assistant" else {}
    tem = re.search(r"!\[[^\]]*\]\((data:image/|[^)]*/api/v1/files/)", _texto(ant)) or any(str(f.get("type")) == "image" for f in ant.get("files") or [] if isinstance(f, dict))
    return bool(tem) and len(t) <= 400 and bool(_IMG_MUDA.search(n)) and not _IMG_PERGUNTA.search(n)


def _repo_da_conversa(chat: str) -> str:
    """O repositorio em que esta conversa tem trabalhado (os conectores guardam-no a cada alteracao)."""
    try:
        r = json.loads((Path.home() / "IA-Local-registos" / "repos-conversas.json").read_text(encoding="utf-8")).get(_pasta_chat(chat)) if chat else ""
        return f"\n[O projeto desta conversa e o repositorio {r}. Le, altera e compila nesse; so mudas para outro se o pedido o disser pelo nome.]" if r else ""
    except Exception:
        return ""


def _tarefa_da_app(body: dict, request) -> bool:
    try:
        if request is not None and request.headers.get("x-ia-local-tarefa"):
            return True
    except Exception:
        pass
    ms = body.get("messages") or []
    sis = _texto(ms[0]) if ms and ms[0].get("role") == "system" else ""
    return len(ms) == 2 and sis.startswith(("Respondes apenas com JSON v", "You write prompts for the Stable Diffusion"))   # app ate a 5.5


def _marcar_conversa(body: dict, request) -> None:
    """A app do telemovel diz de que conversa e o pedido (cabecalho X-IA-Local-Conversa): os ficheiros ficam na pasta dessa conversa
    e aparecem na app. Antes a pasta saia da primeira mensagem, com um nome que a app nao conhecia (e igual em conversas parecidas)."""
    try:
        cid = str(request.headers.get("x-ia-local-conversa") or "") if request is not None else ""
    except Exception:
        cid = ""
    if not re.fullmatch(r"(app-)?[A-Za-z0-9-]{8,60}", cid):
        return
    antiga = _pasta_chat(_chat_id(body)) if cid.startswith("app-") and not (body.get("metadata") or {}).get("chat_id") else ""
    if not isinstance(body.get("metadata"), dict):
        body["metadata"] = {}
    body["metadata"]["ia_local_conversa"] = cid
    raiz = Path.home() / "IA-Local-ficheiros"
    try:   # conversa comecada com a app antiga: leva os ficheiros atras
        if antiga.startswith("web-tel-") and (raiz / antiga).is_dir() and not (raiz / _pasta_chat(cid)).exists():
            (raiz / antiga).rename(raiz / _pasta_chat(cid))
    except OSError as e:
        _log(f"pasta da conversa: {e}")


def _chat_id(body: dict) -> str:
    md = body.get("metadata") or {}
    if md.get("ia_local_conversa"):
        return str(md["ia_local_conversa"])
    cid = str(md.get("chat_id") or body.get("chat_id") or "")
    if cid:
        return cid
    # Telemovel: a app nao envia o id da conversa; usa um id estavel derivado da primeira mensagem
    import hashlib
    us = [m for m in (body.get("messages") or []) if m.get("role") == "user"]
    if us:
        return "tel-" + hashlib.sha1(_texto(us[0]).encode("utf-8", "ignore")).hexdigest()[:12]
    return ""


PESSOAL = Path.home() / "IA-Local-pessoal"
_pares: dict = {"t": -1, "m": {}}


def _pasta_chat(chat: str) -> str:
    limpo = lambda c: "web-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", c).strip("-._") or "x")[:40]
    try:   # conversa comecada no telemovel e continuada no PC: os ficheiros sao os dela (igual a _pasta_web dos conectores)
        f = PESSOAL / "conversas.json"
        if f.is_file():
            if f.stat().st_mtime_ns != _pares["t"]:
                _pares.update(t=f.stat().st_mtime_ns, m=json.loads(f.read_text(encoding="utf-8")))
            par = _pares["m"].get(chat)
            if par and not (Path.home() / "IA-Local-ficheiros" / limpo(chat)).is_dir():
                return limpo("app-" + par)
    except Exception:
        pass
    return limpo(chat)


LEMBRA = re.compile(r"^\s*(?:lembra-te|lembra te|memoriza|guarda na mem[oó]ria)\s*(?:de que|que|:)?\s+(.{4,600})", re.IGNORECASE | re.DOTALL)


def _memoria() -> str:
    """O que o utilizador pediu para lembrar (a mesma lista no telemovel e no portatil)."""
    try:
        fs = [x["texto"] for x in json.loads((PESSOAL / "memoria.json").read_text(encoding="utf-8")) if not x.get("apagado")]
    except Exception:
        return ""
    return "O que sabes sobre o utilizador (usa so quando vier a proposito):\n" + "\n".join("- " + t for t in fs[-80:]) if fs else ""


# ---------------------------------------------------------------- fila: o que esta a ser feito, para se ver e parar em /estado/atividade
FILA = Path.home() / "IA-Local-registos" / "fila"

# Ferramentas MCP que podem demorar (ex.: pc_editar corre os testes da pasta a seguir a gravar): avisa assim que o pedido
# chega, porque uma chamada MCP e opaca (sem progresso visivel a meio) ate o resultado voltar.
_FERRAMENTAS_LENTAS = {"pc_editar"}


def _fila_por(d: dict, fase: str) -> None:
    try:
        FILA.mkdir(parents=True, exist_ok=True)
        d["fase"], d["visto"] = fase, time.time()
        tmp = FILA / (d["id"] + ".tmp")
        tmp.write_text(json.dumps({k: v for k, v in d.items() if k in ("id", "t", "pid", "pedido", "origem", "conversa", "fase")}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILA / (d["id"] + ".json"))
        d["dentro"] = True
    except OSError:
        pass


def _fila_tirar(d: dict) -> None:
    d["dentro"] = False
    for ext in (".json", ".parar"):
        try:
            (FILA / (d["id"] + ext)).unlink()
        except OSError:
            pass


def _fila_parar(d: dict) -> bool:
    return (FILA / (d["id"] + ".parar")).is_file()


def _fila_ocupada() -> str:
    """Pedido que esta a ser respondido agora, ou ''."""
    try:
        for f in FILA.glob("*.json"):
            if time.time() - f.stat().st_mtime < 15:
                return str(json.loads(f.read_text(encoding="utf-8")).get("pedido") or "outro pedido")
    except (OSError, ValueError):
        pass
    return ""


async def _mostrar_ficheiros(emitter, chat: str) -> None:
    """Mostra os ficheiros gerados nesta conversa como "fontes" por baixo da resposta (clicaveis, com o link para abrir)."""
    if not emitter or not chat:
        return
    pasta = _pasta_chat(chat)
    d = Path.home() / "IA-Local-ficheiros" / pasta
    if not d.is_dir():
        return
    from urllib.parse import quote
    for f in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime):
        if not f.is_file() or f.name.startswith("_") or f.name.endswith((".anterior", ".bak")):
            continue
        url = f"{CONECTORES.replace('127.0.0.1', 'localhost')}/f/{pasta}/{quote(f.name)}"
        await emitter({"type": "source", "data": {
            "source": {"name": f"\U0001F4C1 {f.name}", "url": url},
            "document": [f"Ficheiro gerado nesta conversa: {f.name} ({max(1, f.stat().st_size // 1024)} KB).\nAbrir: {url}\nTodos os ficheiros: {CONECTORES.replace('127.0.0.1', 'localhost')}/f/{pasta}/"],
            "metadata": [{"source": url, "name": f.name}],
        }})


# ---------------------------------------------------------------------------------------------
# Verificacao automatica do codigo gerado (o modelo nao ve o browser nem a consola):
# erros de sintaxe do JavaScript (node --check), botoes sem codigo, ids inexistentes, funcoes repetidas.
def _node() -> str:
    for c in (str(Path.home() / "IA-Local-node" / "node.exe"), str(Path.home() / "IA-Local-node" / "node"), shutil.which("node")):
        if c and Path(c).is_file():
            return c
    return ""


def _scripts(html: str) -> list:
    """Scripts embutidos: (linha inicial no HTML, codigo, e_modulo)."""
    out = []
    for m in re.finditer(r"<script\b([^>]*)>(.*?)</script\s*>", html, re.IGNORECASE | re.DOTALL):
        attrs = m.group(1)
        if re.search(r"\bsrc\s*=", attrs, re.IGNORECASE):
            continue
        tipo = (re.search(r"\btype\s*=\s*[\"']?([^\"'\s>]+)", attrs, re.IGNORECASE) or [None, ""])[1].lower()
        if tipo and tipo not in ("module", "text/javascript", "application/javascript"):
            continue
        linha = html.count("\n", 0, m.start(2)) + 1
        out.append((linha, m.group(2), tipo == "module"))
    return out


def _sintaxe_js(codigo: str, modulo: bool, desvio: int = 0) -> list:
    node = _node()
    if not node or not codigo.strip():
        return []
    fd, tmp = tempfile.mkstemp(suffix=".mjs" if modulo else ".js")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(codigo)
        r = subprocess.run([node, "--check", tmp], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            return []
        err = (r.stderr or r.stdout or "")
        lm = re.search(re.escape(Path(tmp).name) + r":(\d+)", err)
        msg = next((l.strip() for l in err.splitlines() if re.match(r"\s*(SyntaxError|ReferenceError|TypeError)", l)), "erro de sintaxe")
        linha = int(lm.group(1)) + desvio - 1 if lm else 0
        return [f"Linha {linha}: {msg}" if linha else msg]
    except Exception:
        return []
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _teste_execucao(codigo: str) -> list:
    """Abre a pagina num browser simulado (jsdom, se o instalador o pos), carrega no botao de iniciar e nas setas,
    e devolve os erros de JavaScript que aparecerem (como a consola do browser)."""
    node = _node()
    corredor = Path.home() / "IA-Local-node" / "verificador" / "testar.js"
    if not node or not corredor.is_file():
        return []
    fd, tmp = tempfile.mkstemp(suffix=".html")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(codigo)
        r = subprocess.run([node, str(corredor), tmp], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, cwd=str(corredor.parent),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = json.loads((r.stdout or "").strip().splitlines()[-1]) if (r.stdout or "").strip() else {}
        return [str(e) for e in out.get("erros", [])][:6]
    except Exception:
        return []
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _verificar(codigo: str, ext: str, so_sintaxe: bool = False) -> list:
    """Lista de problemas encontrados (vazia se estiver tudo bem). so_sintaxe: ficheiros grandes, sem abrir a pagina no browser simulado."""
    probs = []
    try:
        if ext == "js":
            return _sintaxe_js(codigo, "import " in codigo or "export " in codigo)
        if ext != "html":
            return []
        scripts = _scripts(codigo)
        for linha, js, mod in scripts:
            probs += _sintaxe_js(js, mod, linha)
        if so_sintaxe:
            return probs[:12]
        todo_js = "\n".join(js for _, js, _ in scripts)
        sem_coment = re.sub(r"<!--.*?-->", "", codigo, flags=re.DOTALL)
        ids = set(re.findall(r"\bid\s*=\s*[\"']([^\"']+)[\"']", sem_coment))
        # Botoes com id que nenhum codigo usa (nem onclick)
        for m in re.finditer(r"<button\b([^>]*)>(.*?)</button>", sem_coment, re.IGNORECASE | re.DOTALL):
            a = m.group(1)
            bid = re.search(r"\bid\s*=\s*[\"']([^\"']+)[\"']", a)
            if not bid or re.search(r"\bon(click|pointerdown|touchstart)\s*=", a, re.IGNORECASE) or re.search(r"\btype\s*=\s*[\"']?submit", a, re.IGNORECASE):
                continue
            b = bid.group(1)
            if not re.search(r"[\"'#]" + re.escape(b) + r"[\"'\]\s,)]", todo_js) and not re.search(r"\b" + re.escape(b) + r"\s*\.\s*(addEventListener|onclick)", todo_js):
                texto = re.sub(r"<[^>]+>", "", m.group(2)).strip()[:30]
                probs.append(f"O botao id=\"{b}\" ('{texto}') nao tem nenhum codigo ligado (falta addEventListener('click', ...))")
        # getElementById de ids que nao existem no HTML (e que o codigo tambem nao cria)
        for m in re.finditer(r"getElementById\(\s*[\"']([^\"']+)[\"']\s*\)", todo_js):
            i = m.group(1)
            if i not in ids and not re.search(r"\.id\s*=\s*[\"']" + re.escape(i) + r"[\"']", todo_js):
                probs.append(f"getElementById('{i}'): nao existe nenhum elemento com id=\"{i}\" no HTML")
        # Teste a correr (so se nao houver erros de sintaxe; senao nada chega a correr)
        if not any(p.startswith("Linha") or "SyntaxError" in p for p in probs):
            probs += _teste_execucao(codigo)
        # Funcoes declaradas duas vezes (a segunda substitui a primeira sem aviso)
        nomes = re.findall(r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", todo_js, re.MULTILINE)
        for n in sorted({n for n in nomes if nomes.count(n) > 1}):
            probs.append(f"A funcao {n}() esta declarada {nomes.count(n)} vezes (so a ultima conta)")
    except Exception:
        pass
    vistos = []
    for p in probs:
        if p not in vistos:
            vistos.append(p)
    return vistos[:12]


def _trechos(codigo: str, probs: list) -> str:
    """Excertos numerados a volta das linhas com erro, para o modelo corrigir so esse sitio."""
    linhas = codigo.split("\n")
    alvo = set()
    for p in probs:
        m = re.match(r"Linha (\d+)", p)
        if m:
            n = int(m.group(1))
            alvo.update(range(max(1, n - 8), min(len(linhas), n + 8) + 1))
        nomes_ref = re.findall(r"(\w+) is not defined|Cannot read propert\w* of \w+ \(reading '(\w+)'\)", p)
        for a, b in nomes_ref:
            nome = a or b
            for k, l in enumerate(linhas, 1):
                if re.search(r"\b" + re.escape(nome) + r"\b", l):
                    alvo.update(range(max(1, k - 2), min(len(linhas), k + 2) + 1))
        for i in re.findall(r"id=\"([^\"]+)\"|\('([^']+)'\)", p):
            nome = i[0] or i[1]
            for k, l in enumerate(linhas, 1):
                if nome and nome in l:
                    alvo.update(range(max(1, k - 2), min(len(linhas), k + 2) + 1))
    if not alvo:
        return ""
    out, ant = [], 0
    for n in sorted(alvo)[:260]:
        if ant and n != ant + 1:
            out.append("...")
        out.append(f"{n:5d}| {linhas[n - 1]}")
        ant = n
    return "\n".join(out)


def _aplicar_blocos(codigo: str, resposta: str) -> tuple:
    """Aplica blocos PROCURAR/SUBSTITUIR devolvidos pelo modelo. Devolve (codigo, quantos aplicados)."""
    n = 0
    padrao = re.compile(r"<<<+\s*(?:PROCURAR|SEARCH)\s*\n(.*?)\n=+\s*\n(.*?)\n>>>+\s*(?:FIM|REPLACE)", re.DOTALL)
    for m in padrao.finditer(resposta or ""):
        antes, depois = m.group(1), m.group(2)
        # cercas ``` que o modelo poe a volta das linhas
        antes = re.sub(r"^\s*```[\w-]*\s*\n|\n\s*```\s*$", "", antes)
        depois = re.sub(r"^\s*```[\w-]*\s*\n|\n\s*```\s*$", "", depois)
        antes = re.sub(r"^\s*\d+\|\s?", "", antes, flags=re.MULTILINE) if re.match(r"^\s*\d+\|", antes) else antes
        if antes.strip() == "FIM_DO_SCRIPT":
            k = codigo.lower().rfind("</script>")
            if k >= 0:
                codigo = codigo[:k] + depois.rstrip() + "\n" + codigo[k:]
                n += 1
            continue
        if codigo.count(antes) == 1:
            codigo = codigo.replace(antes, depois)
            n += 1
            continue
        # tolerancia a espacos no fim/inicio das linhas
        lin_a = [l.strip() for l in antes.strip("\n").split("\n")]
        lin_c = codigo.split("\n")
        achados = [i for i in range(len(lin_c) - len(lin_a) + 1)
                   if [l.strip() for l in lin_c[i:i + len(lin_a)]] == lin_a]
        if len(achados) == 1 and lin_a and any(lin_a):
            i = achados[0]
            lin_c[i:i + len(lin_a)] = depois.split("\n")
            codigo = "\n".join(lin_c)
            n += 1
    return codigo, n


_ANTES_DE_REGEX = set("(,=:[!&|?{};+-*%<>~^")


def _regex_aqui(js: str, j: int) -> bool:
    """Um "/" em j comeca uma expressao regular (e nao uma divisao)? Ve o ultimo caracter util antes dele."""
    k = j - 1
    while k >= 0 and js[k] in " \t\r\n":
        k -= 1
    if k < 0 or js[k] in _ANTES_DE_REGEX:
        return True
    m = re.search(r"([A-Za-z_$][\w$]*)$", js[max(0, k - 12):k + 1])
    return bool(m and m.group(1) in ("return", "typeof", "case", "in", "of", "void", "delete", "throw", "new", "else", "do"))


def _saltar(js: str, j: int) -> int:
    """Se em j comeca texto, comentario ou expressao regular, devolve o indice logo a seguir; senao devolve j."""
    n = len(js)
    c = js[j]
    if c in "\"'`":
        q, j = c, j + 1
        while j < n and js[j] != q:
            j += 2 if js[j] == "\\" else 1
        return j + 1
    if js.startswith("//", j):
        k = js.find("\n", j)
        return n if k < 0 else k
    if js.startswith("/*", j):
        k = js.find("*/", j + 2)
        return n if k < 0 else k + 2
    if c == "/" and _regex_aqui(js, j):
        j += 1
        classe = False
        while j < n and js[j] != "\n":
            if js[j] == "\\":
                j += 2
                continue
            if js[j] == "[":
                classe = True
            elif js[j] == "]":
                classe = False
            elif js[j] == "/" and not classe:
                return j + 1
            j += 1
        return j
    return j


def _fim_declaracao(js: str, i: int) -> int:
    """Fim (indice exclusivo) da declaracao que comeca em i: chavetas equilibradas, ignorando texto, comentarios e regex."""
    prof, j, n, viu = 0, i, len(js), False
    while j < n:
        k = _saltar(js, j)
        if k != j:
            j = k
            continue
        c = js[j]
        if c in "{([":
            prof += 1
            viu = True
        elif c in "})]":
            prof -= 1
            if prof == 0 and viu and c == "}":
                k = j + 1
                while k < n and js[k] in " \t":
                    k += 1
                if k < n and js[k] == ";":
                    k += 1
                # function/class acabam no "}"; const x = {...}; acaba no ";"
                if not re.match(r"\s*[.,?(:+\-*/&|]", js[k:k + 3]):
                    return k
        elif c == ";" and prof == 0:
            return j + 1
        j += 1
    return n


def _blocos_js(js: str) -> list:
    """Para cada caracter, o inicio do bloco { } que o contem (-1 = fora de blocos). Ignora texto, comentarios e regex."""
    dono = [-1] * len(js)
    pilha = []
    j, n = 0, len(js)
    while j < n:
        k = _saltar(js, j)
        if k != j:
            cur = pilha[-1] if pilha else -1
            for x in range(j, min(k, n)):
                dono[x] = cur
            j = k
            continue
        c = js[j]
        dono[j] = pilha[-1] if pilha else -1
        if c == "{":
            pilha.append(j)
        elif c == "}" and pilha:
            pilha.pop()
        j += 1
    return dono


def _sem_duplicados(codigo: str) -> tuple:
    """Remove declaracoes repetidas NO MESMO BLOCO do JavaScript (function/class/const/let com o mesmo nome): o modelo,
    ao reescrever, cola por vezes uma segunda versao. Fica a ULTIMA (a mais recente). Devolve (codigo, nomes removidos).
    So compara declaracoes do mesmo bloco: "var html" em duas funcoes diferentes NAO e um duplicado (antes era, quando o
    codigo vinha sem indentacao, e o filtro apagava variaveis dentro das funcoes). "var" repetido e legal: nunca se apaga."""
    removidos = []
    blocos = list(re.finditer(r"(<script\b(?![^>]*\bsrc=)[^>]*>)(.*?)(</script\s*>)", codigo, re.IGNORECASE | re.DOTALL)) or []
    if not blocos and not re.search(r"<html|<!doctype", codigo[:300], re.IGNORECASE):
        blocos = [None]
    novo = codigo
    decl = re.compile(r"^[ \t]*(?:export\s+)?(?:async\s+)?(?:function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(|class\s+([A-Za-z_$][\w$]*)\b|(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=)", re.MULTILINE)
    for b in reversed(blocos):
        js = b.group(2) if b else codigo
        dono = _blocos_js(js)
        vistos = {}
        for m in decl.finditer(js):
            ini = m.start() + (len(m.group(0)) - len(m.group(0).lstrip(" \t")))
            if ini >= len(js):
                continue
            # dentro de texto/comentario? (o scanner marca-os com o bloco, mas um "function" dentro de texto nao comeca a linha
            # com codigo real; a verificacao de sintaxe a seguir apanha o resto)
            nome = m.group(1) or m.group(2) or m.group(3)
            vistos.setdefault((dono[ini], nome), []).append((ini, _fim_declaracao(js, ini)))
        cortes = []
        for (_, nome), ocs in vistos.items():
            if len(ocs) > 1:
                cortes += ocs[:-1]
                removidos.append(nome)
        if not cortes:
            continue
        # cortes encaixados (uma funcao repetida que contem outra) contam uma vez so
        cortes = sorted(set(cortes))
        limpos = []
        for a2, z2 in cortes:
            if limpos and a2 < limpos[-1][1]:
                continue
            limpos.append((a2, z2))
        for a2, z2 in reversed(limpos):
            js = js[:a2] + js[z2:]
        novo = (novo[:b.start(2)] + js + novo[b.end(2):]) if b else js
    return novo, sorted(set(removidos))


EDITAR = (
    "Es um programador a alterar um ficheiro que ja existe. NAO reescrevas o ficheiro: devolve APENAS as alteracoes, em blocos neste formato exato "
    "(um bloco por sitio alterado, o menor possivel, com 2-3 linhas de contexto para ser unico):\n"
    "<<<<<<< PROCURAR\n(linhas exatas copiadas do ficheiro atual)\n=======\n(as mesmas linhas ja alteradas)\n>>>>>>> FIM\n"
    "Para acrescentar codigo no fim do script usa PROCURAR com a unica linha FIM_DO_SCRIPT. Para apagar, deixa a parte de baixo vazia. "
    "Nao dupliques funcoes nem variaveis que ja existem: altera-as no sitio. Usa os nomes que ja existem no ficheiro. Sem explicacoes."
)


CORRIGIR = (
    "Es um revisor de codigo. Um verificador automatico (como a consola do browser) encontrou estes problemas no ficheiro. "
    "Corrige SO o necessario, sem reescrever o ficheiro. Responde APENAS com blocos neste formato exato (um por alteracao):\n"
    "<<<<<<< PROCURAR\n(linhas exatas do ficheiro atual, sem os numeros de linha)\n=======\n(linhas corrigidas)\n>>>>>>> FIM\n"
    "Para acrescentar codigo novo no fim do script (por exemplo ligar um botao com addEventListener), usa PROCURAR com a unica linha FIM_DO_SCRIPT. "
    "Usa os nomes de funcoes e variaveis que ja existem no ficheiro. Sem explicacoes."
)


_CERCA = re.compile(r"```([a-zA-Z0-9_+#.-]*)[^\n`]*\n")
_HTML_SOLTO = re.compile(r"(?:^|(?<=\n))[ \t]*(?:<!doctype html|<html[\s>])", re.IGNORECASE)


class _SemCodigo:
    """Le a resposta aos bocados e separa o texto do codigo ENQUANTO ela chega: o texto passa logo; um bloco de codigo com
    `minimo` linhas ou mais nunca sai para o chat (devolve-se inteiro no fim, para ser gravado em ficheiro).
    alimentar() devolve pecas: ("texto", t), ("linhas", n) = codigo escondido ate agora, ("codigo", lang, codigo, completo)."""

    def __init__(self, minimo: int = 15):
        self.minimo, self.buf, self.cod, self.abre, self.lang, self.modo = minimo, "", "", "", "", "texto"
        self._avisado = 0

    def alimentar(self, t: str, fim: bool = False) -> list:
        out = []
        self.buf += t or ""
        while True:
            if self.modo == "texto":
                c, h = _CERCA.search(self.buf), _HTML_SOLTO.search(self.buf)
                if c and (not h or c.start() <= h.start()):
                    if c.start():
                        out.append(("texto", self.buf[:c.start()]))
                    self.modo, self.abre, self.lang, self.cod = "cerca", c.group(0), c.group(1).lower(), ""
                    self.buf, self._avisado = self.buf[c.end():], 0
                    continue
                if h:
                    if h.start():
                        out.append(("texto", self.buf[:h.start()]))
                    self.modo, self.abre, self.lang, self.cod = "html", "", "html", ""
                    self.buf, self._avisado = self.buf[h.start():], 0
                    continue
                corte = len(self.buf) if fim else self._seguro(self.buf)
                if corte:
                    out.append(("texto", self.buf[:corte]))
                    self.buf = self.buf[corte:]
                return out
            # Dentro de codigo: so o que falta procurar (o final do que ja la estava pode ser meio marcador)
            m = (re.search(r"(?:^|\r?\n)[ \t]*```[ \t]*(?=\r?\n|$)", self.buf) if self.modo == "cerca" else re.search(r"</html\s*>", self.buf, re.IGNORECASE))
            if m and self.modo == "cerca" and m.end() == len(self.buf) and not fim:
                return out   # pode ser "```" ou "```js" de outro bloco: espera pelo resto da linha
            if m:
                self.cod += self.buf[:m.start() if self.modo == "cerca" else m.end()]
                self.buf = self.buf[m.end():]
                out += self._fecha(True)
                continue
            if fim:
                self.cod += re.sub(r"\s*`{1,3}\s*$", "", self.buf)
                self.buf = ""
                out += self._fecha(False)
                return out
            guarda = 12
            k = max(0, len(self.buf) - guarda)
            nl = self.buf.rfind("\n", 0)
            if nl >= 0 and re.fullmatch(r"\n[ \t]*`{0,3}[ \t\r]*", self.buf[nl:]):
                k = min(k, nl)
            self.cod, self.buf = self.cod + self.buf[:k], self.buf[k:]
            n = self.cod.count("\n") + 1
            if n >= max(self.minimo, self._avisado + 60):
                self._avisado = n
                out.append(("linhas", n))
            return out

    def _fecha(self, completo: bool) -> list:
        modo, self.modo = self.modo, "texto"
        cod, self.cod = self.cod, ""
        if cod.count("\n") + 1 >= self.minimo or (modo == "html" and len(cod) > 600) or (self.lang in ("html", "htm") and len(cod) > 1500):
            return [("codigo", self.lang, cod, completo)]
        return [("texto", cod if modo == "html" else self.abre + cod + ("\n```" if completo else ""))]

    @staticmethod
    def _seguro(b: str) -> int:
        """Ate onde se pode mostrar ja: fica retido o que ainda pode vir a ser o inicio de um bloco de codigo."""
        i = b.rfind("\n") + 1
        linha = b[i:]
        k = linha.find("```")
        if k >= 0 and "`" not in linha[k + 3:]:
            return i + k
        if linha.endswith("`"):
            return i + len(linha.rstrip("`"))
        if re.match(r"[ \t]*<", linha) and len(linha) < 40 and "<!doctype html".startswith(linha.strip().lower()[:14]) or re.match(r"[ \t]*<h?t?m?l?$", linha, re.IGNORECASE):
            return i
        return len(b)


class _Raciocinio:
    """Raciocinio mostrado no chat: sem codigo nenhum e curto (o modelo pode pensar mais; aqui so se deixa de mostrar)."""

    def __init__(self):
        self.s, self.n, self.cheio = _SemCodigo(3), 0, False

    def alimentar(self, t: str, fim: bool = False) -> str:
        if self.cheio:
            return ""
        v = ""
        for x in self.s.alimentar(t, fim):
            v += x[1] if x[0] == "texto" else (" [codigo] " if x[0] == "codigo" else "")
        if self.n + len(v) > RACIOCINIO_VISIVEL:
            v = v[: max(0, RACIOCINIO_VISIVEL - self.n)] + "\u2026"
            self.cheio = True
        self.n += len(v)
        return v


def _pedido_limpo(t: str) -> str:
    """So o que o utilizador escreveu: sem as etiquetas dos anexos nem o que o filtro juntou."""
    return re.sub(r"<attached_files>.*?</attached_files>", " ", _sem_web(t or ""), flags=re.DOTALL).strip()


def _intencao(t: str, tem_base: bool) -> str:
    """O que fazer com o ficheiro desta conversa: 'criar', 'alterar', 'completo' (entregar inteiro), 'validar' ou ''."""
    t = (t or "").strip()
    cria = bool(CRIAR.search(t)) or bool(PEDE_FMT.search(_sem_caminhos(t)))
    if not tem_base:
        return "criar" if cria else ""
    if DE_RAIZ.search(t) or (cria and OUTRO_NOVO.search(t)):
        return "criar"
    altera = bool(ALTERA.search(re.sub(r"\bquero (que|o|a)\b.{0,12}\b(ficheiro|c[oó]digo|html|d[eê]s)\b", " ", t, flags=re.IGNORECASE)))
    if PEDE_COMPLETO.search(t) and not altera:
        return "completo"
    if altera or CORRIGE.search(t):
        return "alterar"
    if VALIDA.search(t):
        return "validar"
    if cria:
        return "criar"
    if len(t) < 8 or CONVERSA.search(t) or PERGUNTA.search(t) or t.endswith("?"):
        return ""
    return "alterar"


def _excertos(base: str, termos: list, limite: int) -> str:
    """Zonas de um ficheiro grande com mais termos relacionados com o pedido (os termos raros valem mais), pela ordem do ficheiro."""
    linhas = base.split("\n")
    baixo = [l.lower() for l in linhas]
    peso = [0.0] * len(linhas)
    for t in {x.lower().strip() for x in termos if len(str(x).strip()) >= 3}:
        onde = [i for i, l in enumerate(baixo) if t in l]
        if not onde or len(onde) > 600:
            continue
        for i in onde:
            peso[i] += 1.0 / (1 + len(onde) ** 0.5)
    J = 30
    jan = []
    for a in range(0, len(linhas), J // 2):
        p = sum(peso[a:a + J])
        if p > 0:
            jan.append((p, a))
    escolha, tam = set(), 0
    for _, a in sorted(jan, reverse=True):
        novas = [i for i in range(max(0, a - 4), min(len(linhas), a + J + 4)) if i not in escolha]
        custo = sum(min(len(linhas[i]), 1500) + 1 for i in novas)
        if tam + custo > limite:
            if tam > limite * 0.8:
                break
            continue
        escolha.update(novas)
        tam += custo
    out, ant = [], None
    for i in sorted(escolha):
        if ant is None or i != ant + 1:
            out.append(f"\n[... linhas {i + 1} em diante ...]")
        l = linhas[i]
        out.append(l if len(l) <= 1500 else l[:1500] + " [linha muito longa, cortada: nao a uses em PROCURAR]")
        ant = i
    return "\n".join(out)


# ---------------------------------------------------------------- pastas do portatil
# O chat le a pasta ele proprio e entrega o conteudo ao modelo (antes dependia de o modelo se lembrar de usar as ferramentas,
# e no Automatico elas nem existiam: respondia "nao tenho acesso a pasta")
ANALISA = re.compile(r"\b(analis\w*|an[aá]lise\w*|examin\w*|avali(a|ar|es|a[cç][aã]o)|rev(ê|e|er|eja|ejas|is[aã]o)|resum\w*|estud(a|ar|es)|l[eê]|ler|leias?|inspe[cç]?t?cion\w*|"
                     r"v[eê]|vejas?|investig\w*|explic\w*|verific\w*|diagn[oó]stic\w*|audit\w*|acede\w*|aceder|abre|abrir|consult\w*|encontr\w*|procur\w*|onde|quais?|problemas?|erros|bugs?|lista(r|s)?|mostra(r|-me)?)\b", re.IGNORECASE)
# Dito so pelo nome (sem caminho), so com um destes verbos se vai procurar a pasta
PELO_NOME = re.compile(r"\b(analis\w*|an[aá]lise\w*|examin\w*|avali(a|ar|es)|rev(ê|er|eja|ejas|is[aã]o)|l[eê]|ler|leias?|inspec?cion\w*|audit\w*|diagn[oó]stic\w*|acede\w*|aceder|estud(a|ar|es)|pasta)\b", re.IGNORECASE)
ACAO_DISCO = re.compile(r"\b(apag\w*|mov(e|er|as)|copi(a|ar|es)|grav(a|ar|es)|guard(a|ar|es)|escrev\w*|cri(a|ar|es)|renome\w*|mud(a|ar) o nome|execut\w*|corr(e|er|as)|instal\w*|compil\w*|descompact\w*|extrai\w*)\b", re.IGNORECASE)
TEXTO_EXT = {".html", ".htm", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".json", ".webmanifest", ".md", ".txt", ".py", ".kt", ".kts", ".java", ".xml", ".yml", ".yaml",
             ".gradle", ".properties", ".toml", ".ini", ".cfg", ".ps1", ".bat", ".cmd", ".sh", ".sql", ".csv", ".svg", ".c", ".cpp", ".h", ".cs", ".php", ".log", ".iss", ".vbs"}
CODIGO_EXT = {".html", ".htm", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".py", ".kt", ".java", ".ps1", ".sh", ".sql", ".php", ".c", ".cpp", ".cs"}
PASTAS_FORA = {".git", "node_modules", "build", ".gradle", ".idea", "venv", ".venv", "dist", "__pycache__", ".next", "coverage", "$recycle.bin", "system volume information"}
SEGREDOS = re.compile(r"^\.env|\.(pem|key|pfx|p12|jks|keystore)$|credential|secret|password|palavra-?passe", re.IGNORECASE)
NOMES_COMUNS = {"pasta", "pastas", "projeto", "projetos", "ficheiro", "ficheiros", "codigo", "jogo", "jogos", "site", "pagina", "android", "local", "teste", "testes", "documentos",
                "downloads", "desktop", "imagens", "videos", "musica", "music", "pictures", "documents", "chat", "novo", "nova", "este", "esta", "isto", "tudo", "para", "como", "onde",
                "erros", "problemas", "favor", "completo", "texto", "dados", "backup", "users", "public", "open", "webui", "app", "apps", "web"}
_RE_CAMINHO = re.compile(r"(?:file:///?)?((?:(?<![A-Za-z0-9])[A-Za-z]:[\\/](?!/)|~[\\/]|%USERPROFILE%[\\/]?|\\\\[A-Za-z0-9_.-]+\\)[^\n\"<>|*?“”»`]*)", re.IGNORECASE)
MARCA_PASTA = "[Conteudo lido do portatil: "


def _entrar(p: Path) -> Path:
    """Zip extraido costuma dar pasta\\pasta: entra na de dentro quando la nao ha mais nada."""
    for _ in range(3):
        try:
            f = [x for x in p.iterdir() if x.name.lower() not in PASTAS_FORA]
        except OSError:
            break
        if len(f) == 1 and f[0].is_dir():
            p = f[0]
        else:
            break
    return p


def _resolver_caminho(txt: str) -> tuple:
    """(Path existente ou None, caminho tal como foi escrito). Aceita espacos no nome, aspas, file:/// e texto a seguir ao caminho."""
    escrito = ""
    for m in _RE_CAMINHO.finditer(txt or ""):
        partes = m.group(1).rstrip().split(" ")
        entre_aspas = m.start() > 0 and txt[m.start() - 1] in "\"“«'`"
        escrito = escrito or (" ".join(partes) if entre_aspas else partes[0]).rstrip(" .,;:)'!?")
        while partes:
            cru = " ".join(partes)
            for fim in (" ", " .,;:)'!?"):
                c0 = cru.rstrip(fim)
                t = re.sub(r"%USERPROFILE%", lambda _: str(Path.home()), urllib.parse.unquote(c0) if "%20" in c0 else c0, flags=re.IGNORECASE)
                try:
                    c = Path(t).expanduser()
                    if t and c.exists():
                        return c, c0
                except (OSError, ValueError, RuntimeError):
                    pass
            partes.pop()
    return None, escrito


def _locais() -> list:
    """Sitios onde se procura uma pasta dita so pelo nome ("analisa o cockpit")."""
    casa, res = Path.home(), []
    try:
        res += [Path(p).expanduser() for p in json.loads((casa / "conectores" / "config.json").read_text(encoding="utf-8-sig")).get("pastas") or []]
    except Exception:
        pass
    res += [casa / "Projetos", casa / "Downloads", casa / "Desktop", casa / "Documents", casa]
    for od in casa.glob("OneDrive*"):
        res += [od / n for n in ("Desktop", "Ambiente de Trabalho", "Documents", "Documentos")]
    vistos, out = set(), []
    for r in res:
        if str(r).lower() not in vistos and r.is_dir():
            vistos.add(str(r).lower())
            out.append(r)
    return out


def _pasta_por_nome(txt: str):
    """Pasta (ou zip) cujo nome aparece no pedido; com varias versoes (cockpit-v803, cockpit-v804) escolhe a mais recente."""
    baixo = _sem_caminhos(txt or "").lower()
    palavras = {w for w in re.findall(r"[a-z0-9à-ÿ]{4,}", baixo)} - NOMES_COMUNS
    if not palavras:
        return None
    cands = []
    for r in _locais():
        try:
            itens = list(r.iterdir())
        except OSError:
            continue
        for d in itens:
            try:
                nome = (d.stem if d.is_file() else d.name).lower()
                eh_zip = d.suffix.lower() == ".zip" and d.is_file()
                if nome.startswith((".", "ia-local")) or nome in PASTAS_FORA or not (eh_zip or d.is_dir()):
                    continue
                pal = [w for w in re.split(r"[^a-z0-9à-ÿ]+", nome) if len(w) >= 4 and w not in NOMES_COMUNS]
                if not pal or not (nome in baixo or pal[0] in palavras):
                    continue
                ini = d / "index.html"
                cands.append((nome in baixo and nome not in palavras, not eh_zip, max(d.stat().st_mtime, ini.stat().st_mtime if not eh_zip and ini.is_file() else 0), d))
            except OSError:
                continue
    return max(cands, key=lambda x: x[:3])[3] if cands else None


def _abrir_zip(z: Path, destino: Path) -> Path:
    """Extrai so os ficheiros de texto de um zip (com limites) para uma pasta de trabalho."""
    with zipfile.ZipFile(z) as a:
        total = n = 0
        for i in a.infolist():
            partes = [x for x in i.filename.replace("\\", "/").split("/") if x]
            if i.is_dir() or not partes or ".." in partes or ":" in i.filename or any(x.lower() in PASTAS_FORA for x in partes) or Path(partes[-1]).suffix.lower() not in TEXTO_EXT:
                continue
            total, n = total + i.file_size, n + 1
            if total > 60_000_000 or n > 3000:
                break
            f = destino.joinpath(*partes)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(a.read(i))
    return destino


def _listar_tudo(raiz: Path) -> list:
    """Ficheiros da pasta e subpastas: (caminho relativo, Path, bytes)."""
    res = []
    for d, subs, fs in os.walk(raiz):
        subs[:] = sorted(s for s in subs if s.lower() not in PASTAS_FORA)
        for f in sorted(fs):
            p = Path(d) / f
            try:
                res.append((p.relative_to(raiz).as_posix(), p, p.stat().st_size))
            except OSError:
                continue
        if len(res) > 5000:
            break
    return res


_FUNCAO = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function\*?\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^()]*\)\s*=>|[\w$]+\s*=>)"
                     r"|(?:async\s+)?def\s+(\w+)|(?:data\s+|abstract\s+|open\s+)?class\s+(\w+)|(?:\w+\s+)*fun\s+(?:<[^>]*>\s*)?([\w.]+)\s*\()")


def _retrato(nome: str, t: str) -> str:
    """Factos medidos num ficheiro grande (o modelo nao o pode ler todo): tamanho, funcoes, repeticoes e padroes a rever."""
    ls = t.split("\n")
    fun = []
    for i, l in enumerate(ls):
        m = _FUNCAO.match(l[:400])
        if m:
            fun.append((next(g for g in m.groups() if g), i + 1))
    out = [f"{nome}: {len(ls)} linhas, {len(t) // 1024} KB, {len(fun)} funcoes/classes"]
    conta = {k: len(re.findall(p, t)) for k, p in (
        ("setInterval", r"\bsetInterval\("), ("clearInterval", r"\bclearInterval\("), ("addEventListener", r"\baddEventListener\("), ("removeEventListener", r"\bremoveEventListener\("),
        ("innerHTML =", r"\.innerHTML\s*\+?="), ("catch vazio", r"catch\s*(?:\(\w*\))?\s*\{\s*\}"), ("eval", r"\beval\("), ("fetch", r"\bfetch\("), ("localStorage", r"\blocalStorage\b"),
        ("TODO/FIXME", r"\b(?:TODO|FIXME)\b"), ("blocos <script>", r"<script\b"), ("blocos <style>", r"<style\b"), ("!important", r"!important"))}
    out.append("Contagens: " + ", ".join(f"{k} {v}" for k, v in conta.items() if v))
    rep: dict = {}
    for n, i in fun:
        rep.setdefault(n, []).append(i)
    # So as declaradas ao mesmo nivel (sem indentacao) contam como repetidas
    rep = {n: v for n, v in rep.items() if len([i for i in v if ls[i - 1][:1] not in (" ", "\t")]) > 1}
    if rep:
        out.append("Funcoes declaradas mais do que uma vez no nivel de topo: " + ", ".join(f"{n} (linhas {', '.join(map(str, v[:4]))})" for n, v in list(rep.items())[:15]))
    longas = [(i, len(l)) for i, l in enumerate(ls, 1) if len(l) > 5000]
    if longas:
        out.append(f"Linhas com mais de 5000 caracteres: {len(longas)} (ex.: linha {longas[0][0]})")
    tit = [re.sub(r"<[^>]+>", "", x).strip()[:60] for x in re.findall(r"<h[12][^>]*>(.{2,120}?)</h[12]>", t)]
    if tit:
        out.append("Seccoes da interface: " + " | ".join(dict.fromkeys(x for x in tit if x and "${" not in x))[:1800])
    if fun:
        passo = max(1, len(fun) // 160)
        out.append(("Funcoes (nome:linha" + (f"; amostra de 1 em cada {passo}" if passo > 1 else "") + "): ") + ", ".join(f"{n}:{i}" for n, i in fun[::passo])[:5000])
    return "\n".join(out)


def _ler_pasta(alvo: Path, pergunta: str, termos: list, limite: int) -> tuple:
    """Conteudo de uma pasta ou ficheiro, a caber em `limite` caracteres: lista de ficheiros, ficheiros pequenos inteiros, e dos
    grandes um retrato com factos medidos mais as zonas ligadas a pergunta. Devolve (texto, resumo para o estado)."""
    pasta = alvo.is_dir()
    if not pasta and alvo.suffix.lower() not in TEXTO_EXT:
        return "", ""
    todos = _listar_tudo(alvo) if pasta else [(alvo.name, alvo, alvo.stat().st_size)]
    partes = [f"CAMINHO: {alvo}"]
    if pasta:
        lista = "\n".join(f"{r} ({b} bytes)" for r, _, b in sorted(todos, key=lambda x: (x[0].count("/"), x[0]))[:250])
        partes.append(f"FICHEIROS ({len(todos)}{'+' if len(todos) > 5000 else ''}):\n" + lista[:12000] + ("\n[... lista cortada ...]" if len(todos) > 250 else ""))
    texto = [(r, p, b) for r, p, b in todos if p.suffix.lower() in TEXTO_EXT and b and b <= 20_000_000 and not SEGREDOS.search(p.name)]
    citado = pergunta.lower()

    def ordem(x):
        r, p, b = x
        n = p.name.lower()
        return (n not in citado, not n.startswith("readme"), n not in ("index.html", "package.json", "manifest.json", "androidmanifest.xml", "main.py", "build.gradle.kts"),
                p.suffix.lower() not in CODIGO_EXT, ".min." in n, r.count("/"), b)
    texto.sort(key=ordem)
    resto = limite - sum(map(len, partes)) - 500
    geral = ["setInterval", "clearInterval", "catch", "TODO", "FIXME", "XMLHttpRequest", "visibilitychange", "beforeunload", "serviceWorker", "onerror", "eval("]
    lidos, resumidos, verificados = 0, 0, 0
    grandes = [x for x in texto if x[2] > 24000]
    for r, p, b in texto:
        if resto < 1500:
            break
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            partes.append(f"=== {r}: nao consegui ler ({e.strerror})")
            continue
        if len(t) <= 24000 and len(t) + 100 <= resto:
            bloco = f"=== {r} (inteiro)\n{t}"
            lidos += 1
        else:
            if ".min." in p.name.lower():
                continue
            cota = min(resto - 300, max(9000, int(resto * (0.75 if len(grandes) <= 1 or r.endswith("index.html") else 0.4))))
            bloco = f"=== {r} (grande: factos medidos e zonas mais relevantes)\n" + _retrato(r, t)[:max(1500, cota // 3)]
            ext = p.suffix.lower().lstrip(".")
            if ext in ("html", "js") and verificados < 3:
                verificados += 1
                try:
                    pr = _verificar(t, ext, True) if _node() else None
                    bloco += "\nVerificacao da sintaxe JavaScript: " + ("nao foi possivel (falta o Node.js)" if pr is None else "; ".join(map(str, pr[:5])) if pr else "sem erros")
                except Exception as e:
                    _log(f"pasta: verificar {r}: {type(e).__name__}: {e}")
            zonas = _excertos(t, termos or geral, cota - len(bloco)) or _excertos(t, geral, cota - len(bloco)) or t[:max(0, cota - len(bloco))]
            bloco += "\nZONAS:\n" + zonas
            resumidos += 1
        partes.append(bloco)
        resto -= len(bloco) + 2
    fora = len(texto) - lidos - resumidos
    if fora > 0:
        partes.append(f"[{fora} ficheiro(s) de texto nao lidos por falta de espaco: estao na lista acima]")
    est = f"{alvo.name or alvo}: {len(todos)} ficheiro(s), {lidos} lido(s) por inteiro" + (f", {resumidos} grande(s) por zonas" if resumidos else "")
    return "\n\n".join(partes), est


# ---------------------------------------------------------------------------------------------
# Cubo de Rubik: o modelo errava sempre as 26 pecas (rotacoes, cores, arrastar). Agora ha um motor pronto e testado (conectores/cubo3d.js):
# ele so escreve o jogo a volta, com <script src="cubo3d.js"></script>, e o motor entra na pagina ao gravar.
# ---------------------------------------------------------------------------------------------
RUBIK = re.compile(r"\brubi[ck]\w*|\bcubo m[aá]gico\b", re.IGNORECASE)
_MOTOR_DENTRO = re.compile(r"<script>\s*/\*motor:cubo3d\*/.*?/\*fim:cubo3d\*/\s*</script>", re.DOTALL)
_MOTOR_TAG = '<script src="cubo3d.js"></script>'
RECEITA_CUBO = (
    "\n\nCUBO DE RUBIK: usa OBRIGATORIAMENTE o motor pronto Cubo3D (ja testado; desenha o cubo em 3D, anima, roda as camadas com o dedo e a vista ao arrastar fora). "
    "Nao escrevas a logica nem o desenho do cubo, nem uses three.js: escreve so o jogo a volta (ecras, botoes, cronometro, recordes, som, aspeto).\n"
    "1. Antes do teu script poe exatamente: " + _MOTOR_TAG + "\n"
    "2. No HTML: <div id=\"cubo\"></div> com largura e altura definidas no CSS (ex.: width:100%; height:55vh). Nada por cima dele.\n"
    "3. Um so: const cubo = new Cubo3D(document.getElementById('cubo'), { aoMudar(c, mov) { /* c.jogadas */ }, aoResolver(c) { /* ganhou */ } });\n"
    "4. Tudo o que ele tem: await cubo.baralhar(22) (poe as jogadas a 0); cubo.rodar(\"R U R' U'\") (letras R L U D F B M E S x y z, com ' ou 2); cubo.anular(); await cubo.resolver(); "
    "cubo.repor() (cubo novo resolvido); cubo.resolvido(); cubo.jogadas; cubo.guardar() e cubo.carregar(texto) para localStorage; cubo.bloqueado = true/false impede de jogar; cubo.rx e cubo.ry (graus da vista) e cubo.desenhar(). "
    "Nao inventes outros metodos.\n"
    "5. aoResolver so e chamado quando o jogador resolve depois de baralhar. O cronometro comeca na primeira jogada (aoMudar com mov diferente de '' e c.bloqueado falso), nao ao baralhar.")


def _com_motor(t: str) -> str:
    """Poe o motor do cubo dentro da pagina."""
    if not re.search(r"<script[^>]*cubo3d(\.min)?\.js", t, re.IGNORECASE):
        return t
    try:
        js = (Path.home() / "conectores" / "cubo3d.js").read_text(encoding="utf-8")
    except OSError:
        return t
    return re.sub(r"<script[^>]*\bcubo3d(\.min)?\.js[^>]*>\s*</script>", lambda m: "<script>\n" + js + "</script>", t, count=1, flags=re.IGNORECASE)


def _sem_motor(t: str) -> str:
    """O contrario: o modelo nunca ve nem altera o motor."""
    return _MOTOR_DENTRO.sub(lambda m: _MOTOR_TAG, t)


GRANDE = 60000   # a partir daqui (caracteres) um ficheiro nunca e reescrito pelo modelo: so se alteram as partes necessarias


class Filter:
    class Valves(BaseModel):
        guardar_codigo_longo: bool = True
        linhas_minimas: int = 15
        ferramenta_id: str = "server:mcp:conectores_rui"
        pesquisa_quando_pedida: bool = True   # pesquisa na web sem o botao quando o pedido o diz ou e sobre algo atual
        imagens_no_chat: bool = True          # "quero uma imagem de..." vai para o gerador de imagens, seja qual for o modelo de texto
        contexto_projetos: bool = True        # junta o codigo da app de que falas (Cockpit, SolarCharge, Kiko...)

    def __init__(self):
        self.valves = self.Valves()

    async def _anexos(self, body: dict) -> str:
        """Texto dos ficheiros anexados ao pedido (PDF, etc.), tal como o Open WebUI o extraiu no carregamento."""
        itens = list(body.get("files") or []) + list((body.get("metadata") or {}).get("files") or [])
        vistos, partes = set(), []
        try:
            from open_webui.models.files import Files
        except Exception:
            return ""
        for it in itens:
            fid = ((it.get("file") or {}).get("id")) or it.get("id")
            if not fid or fid in vistos:
                continue
            vistos.add(fid)
            try:
                f = await _talvez(Files.get_file_by_id(fid))
                if not f:
                    continue
                txt = ((f.data or {}).get("content") or "").strip()
                if txt:
                    partes.append(f"--- {(f.meta or {}).get('name', 'ficheiro')} ---\n{txt[:14000]}")
            except Exception:
                continue
        return "\n\n".join(partes)[:40000]

    async def _anexo_codigo(self, body: dict) -> tuple[str, str]:
        """Primeiro ficheiro de codigo/texto anexado (html, js, py, csv...), lido TAL COMO ESTA no disco (o texto extraido pelo
        Open WebUI tira as etiquetas do HTML e nao serve para o corrigir). Devolve (nome, conteudo) ou ("", "")."""
        itens = list(body.get("files") or []) + list((body.get("metadata") or {}).get("files") or [])
        try:
            from open_webui.models.files import Files
        except Exception:
            return "", ""
        exts = (".html", ".htm", ".js", ".css", ".py", ".json", ".md", ".txt", ".kt", ".java", ".ps1", ".sh", ".sql", ".xml", ".svg", ".csv", ".ts", ".bat")
        vistos = set()
        for it in itens:
            fid = ((it.get("file") or {}).get("id")) or it.get("id")
            if not fid or fid in vistos:
                continue
            vistos.add(fid)
            try:
                f = await _talvez(Files.get_file_by_id(fid))
                if not f:
                    continue
                nome = str((f.meta or {}).get("name") or f.filename or "ficheiro")
                if not nome.lower().endswith(exts):
                    continue
                conteudo = ""
                caminho = getattr(f, "path", "") or ""
                try:
                    from open_webui.storage.provider import Storage
                    caminho = (await _talvez(Storage.get_file(caminho))) if caminho else ""
                except Exception:
                    pass
                if caminho and Path(caminho).is_file():
                    conteudo = Path(caminho).read_text(encoding="utf-8", errors="replace")
                if not conteudo:
                    for pasta in (Path.home() / "open-webui" / "data" / "uploads", Path(os.environ.get("DATA_DIR", ".")) / "uploads"):
                        achados = list(pasta.glob(f"{fid}_*")) if pasta.is_dir() else []
                        if achados:
                            conteudo = achados[0].read_text(encoding="utf-8", errors="replace")
                            break
                if not conteudo:
                    conteudo = ((f.data or {}).get("content") or "")
                if conteudo.strip():
                    return _slug(Path(nome).stem) + Path(nome).suffix.lower().replace(".htm", ".html").replace(".htmll", ".html"), conteudo
            except Exception:
                continue
        return "", ""

    def _base(self, chat: str, msgs: list) -> tuple[str, str]:
        """Versao atual do ficheiro desta conversa (do disco ou do ultimo bloco de codigo, mesmo cortado): (nome, texto)."""
        try:
            d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat)
            fs = [f for f in d.iterdir() if f.is_file() and not f.name.startswith("_") and not f.name.lower().endswith(NAO_E_TEXTO)] if d.is_dir() else []
            if fs:
                f = max(fs, key=lambda x: x.stat().st_mtime)
                if f.suffix.lower() in (".xlsx", ".docx", ".pptx", ".pdf"):
                    fonte = d / ("_fonte_" + f.name + ".txt")
                    return f.name, (fonte.read_text(encoding="utf-8", errors="replace") if fonte.is_file() else "")
                return f.name, f.read_text(encoding="utf-8", errors="replace")
            # Ainda nao ha ficheiro gerado: o ultimo que o utilizador anexou nesta conversa
            an = sorted(d.glob("_anexo_*"), key=lambda x: x.stat().st_mtime) if d.is_dir() else []
            if an:
                return an[-1].name[len("_anexo_"):], an[-1].read_text(encoding="utf-8", errors="replace")
        except Exception:
            pass
        for m in reversed(msgs):
            if m.get("role") == "assistant":
                mm = re.findall(r"```[a-zA-Z0-9_+-]*[^\n]*\n(.*?)(?:```|$)", _texto(m), re.DOTALL)
                if mm:
                    c = max(mm, key=len)
                    if c.count("\n") >= 15:
                        return "", c
        return "", ""

    @staticmethod
    def _lembrar_anexo(chat: str, nome: str, conteudo: str) -> None:
        """Guarda o ficheiro anexado na pasta da conversa, para as mensagens seguintes ("agora muda...") ainda o terem."""
        try:
            d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat)
            d.mkdir(parents=True, exist_ok=True)
            (d / ("_anexo_" + nome)).write_text(conteudo, encoding="utf-8", newline="")
        except Exception as e:
            _log(f"nao guardei o anexo: {e}")

    @staticmethod
    def _do_caminho(alvo, txt: str = "") -> tuple[str, str]:
        """Ficheiro de codigo a alterar: o indicado, o que o pedido nomeia dentro da pasta, ou o index.html dela.
        O original nunca e alterado: a versao nova fica nos ficheiros da conversa."""
        try:
            f = alvo
            if alvo.is_dir():
                nomes = [m.group(0).lower() for m in FICH_EXT.finditer(txt or "")]
                todos = _listar_tudo(alvo)
                f = next((p for _, p, _ in todos if p.name.lower() in nomes), None) or (alvo / "index.html")
                if not f.is_file():
                    cod = [p for _, p, _ in todos if p.suffix.lower() in CODIGO_EXT]
                    f = cod[0] if len(cod) == 1 else f
            if f.is_file() and f.suffix.lower() in (".html", ".htm", ".js", ".css", ".py", ".json", ".md", ".txt", ".kt", ".java", ".ps1", ".sh", ".sql") and f.stat().st_size <= 5_000_000:
                return _slug(f.stem) + (".html" if f.suffix.lower() == ".htm" else f.suffix.lower()), f.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            _log(f"caminho: {type(e).__name__}: {e}")
        return "", ""

    async def _pasta_anexada(self, body: dict, chat: str):
        """Varios ficheiros largados no chat (uma pasta) ou um zip: junta-os numa pasta de trabalho da conversa."""
        itens = list(body.get("files") or []) + list((body.get("metadata") or {}).get("files") or [])
        if not itens or not chat:
            return None
        from open_webui.models.files import Files
        from open_webui.storage.provider import Storage
        achados, vistos = [], set()
        for it in itens:
            fid = ((it.get("file") or {}).get("id")) or it.get("id")
            if not fid or fid in vistos:
                continue
            vistos.add(fid)
            try:
                f = await _talvez(Files.get_file_by_id(fid))
                if f and f.path:
                    achados.append((str((f.meta or {}).get("name") or f.filename or fid), Path(await _talvez(Storage.get_file(f.path)))))
            except Exception as e:
                _log(f"anexo {fid}: {type(e).__name__}: {e}")
        zips = [x for x in achados if x[0].lower().endswith(".zip")]
        textos = [x for x in achados if Path(x[0]).suffix.lower() in TEXTO_EXT]
        if not zips and len(textos) < 2:
            return None
        d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_recebida"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        for n, p in textos:
            nome = re.sub(r'[<>:"/\\|?*]', "_", n)
            alvo = d / nome
            k = 2
            while alvo.exists():   # nomes iguais em subpastas diferentes
                alvo, k = d / f"{Path(nome).stem} ({k}){Path(nome).suffix}", k + 1
            shutil.copyfile(p, alvo)
        for _, p in zips:
            try:
                _abrir_zip(p, d)
            except Exception as e:
                _log(f"zip anexado: {type(e).__name__}: {e}")
        return _entrar(d) if _listar_tudo(d) else None

    async def _alvo(self, body: dict, msgs: list, chat: str) -> dict:
        """De que pasta/ficheiro do portatil fala a conversa: {'p': Path, 'agora': dito nesta mensagem, 'falta': caminho que nao existe}."""
        us = [_pedido_limpo(_texto(m)) for m in msgs if m.get("role") == "user"]
        if not us:
            return {}
        p, escrito = await asyncio.to_thread(_resolver_caminho, us[-1])
        agora = True
        if not p and escrito:
            return {"falta": escrito, "cam": escrito}
        if not p:
            p = await self._pasta_anexada(body, chat)
        tem_anexos = bool(body.get("files") or (body.get("metadata") or {}).get("files"))
        if not p and PELO_NOME.search(us[-1]) and not tem_anexos:
            p = await asyncio.to_thread(_pasta_por_nome, us[-1])
        if not p and not tem_anexos and not (CRIAR.search(us[-1]) and not ANALISA.search(us[-1])):
            agora = False
            for t in reversed(us[:-1][-12:]):
                p, _ = await asyncio.to_thread(_resolver_caminho, t)
                if not p and PELO_NOME.search(t):
                    p = await asyncio.to_thread(_pasta_por_nome, t)
                if p:
                    break
            if not p and chat:
                d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_recebida"
                p = _entrar(d) if d.is_dir() else None
        if not p:
            return {}
        if p.is_file() and p.suffix.lower() == ".zip":
            if not chat:
                return {}
            d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat) / "_recebida"
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True, exist_ok=True)
            p = await asyncio.to_thread(_abrir_zip, p, d)
        return {"p": _entrar(p) if p.is_dir() else p, "agora": agora, "cam": escrito if agora else ""}

    async def _ler_alvo(self, alvo: Path, pedido: str, modelo: str, msgs: list, emitter=None) -> str:
        """Le a pasta e devolve o texto a juntar ao pedido, com o tamanho certo para o contexto do modelo."""
        if emitter:
            await emitter({"type": "status", "data": {"description": f"A ler {alvo}...", "done": False}})
        llama = bool(_e_llama(modelo))
        conta = _contador_llama() if llama else _tokens
        usado = await asyncio.to_thread(lambda: sum(conta(_texto(m)) + 8 for m in msgs))
        livre = max(5000, ((await asyncio.to_thread(_ctx_llama)) if llama else 32768) - usado - (12000 if llama else 6000))
        limpo = pedido.strip()
        termos = [w for w in re.findall(r"[A-Za-zÀ-ÿ_][\wÀ-ÿ-]{3,}", limpo) if w.lower() not in PARADAS | NOMES_COMUNS and not ANALISA.fullmatch(w) and w.lower() not in alvo.name.lower()]
        grande = any(b > 24000 for _, p, b in (_listar_tudo(alvo) if alvo.is_dir() else [("", alvo, alvo.stat().st_size)]) if p.suffix.lower() in CODIGO_EXT)
        if termos and grande and llama:   # pergunta concreta sobre codigo grande: o modelo diz que nomes procurar
            async with httpx.AsyncClient(timeout=120) as c:
                termos = await self._termos(c, modelo, limpo, alvo.name)
        limite = min(150000, int(livre * 2.6))
        for _ in range(4):
            txt, estado = await asyncio.to_thread(_ler_pasta, alvo, pedido, termos, limite)
            if not txt or await asyncio.to_thread(conta, txt) <= livre:
                break
            limite = int(limite * 0.7)
        if emitter:
            await emitter({"type": "status", "data": {"description": ("Lido: " + estado) if txt else f"Nao ha texto para ler em {alvo.name}", "done": True}})
        _log(f"pasta lida: {alvo} ({len(txt)} caracteres; {estado})")
        return txt

    @staticmethod
    def _modelo_real(modelo: str) -> str:
        """O 'Automatico' e um encaminhador: para gerar ficheiros usa-se o modelo grande que ele usaria."""
        if "ia_local_auto" not in modelo:
            return modelo
        try:
            cfg = json.loads((Path.home() / "open-webui" / "auto-modelos.json").read_text(encoding="utf-8-sig"))
        except Exception:
            cfg = {}
        g = str(cfg.get("grande") or "llamacpp:qwen4-q4")
        if g.startswith("llamacpp:"):
            try:
                if httpx.get("http://127.0.0.1:8081/health", timeout=3).status_code == 200:
                    return g.split(":", 1)[1]
            except Exception:
                pass
            return str(cfg.get("rapido") or "")
        return g

    ultimo_incompleto = False
    ultima_verificacao: list | None = []
    formato_problema = ""
    duplicados_removidos: list = []
    editado = False
    ultimas_correcoes = 0

    async def _continuar(self, modelo: str, codigo: str, ext: str, pedido: str) -> str:
        """Acaba um ficheiro que ficou a meio, a partir do ponto onde parou (sem o reescrever)."""
        inicial = codigo
        async with httpx.AsyncClient(timeout=1500) as c:
            for _ in range(6):
                conv = [{"role": "system", "content": f"Estas a CONTINUAR um ficheiro .{ext} que foi cortado. Responde so com o que falta ate ao fim do ficheiro, sem markdown nem explicacoes."},
                        {"role": "user", "content": "PEDIDO ORIGINAL:\n" + pedido[:3000]},
                        {"role": "user", "content": "INICIO DO FICHEIRO:\n" + codigo[:6000] + "\n\n[...]\n\nFINAL DO FICHEIRO ATE AGORA (termina aqui):\n" + codigo[-9000:]
                         + "\n\nContinua EXATAMENTE a seguir ao ultimo carater, sem repetir nada."}]
                parte, fim = await self._passo(c, modelo, conv)
                parte = _limpar(parte, primeira=False)
                if not parte.strip():
                    break
                codigo = _juntar(codigo, parte)
                if fim != "length" and _completo(codigo):
                    break
        novo = _so_documento(codigo) if ext == "html" and len(codigo) <= GRANDE else codigo
        # Continuar so pode acrescentar: se ficou mais pequeno, o modelo recomecou outra coisa e fica o que ja havia
        return novo if len(novo) >= len(inicial) * 0.9 else inicial

    async def _termos(self, c, modelo: str, pedido: str, nome: str) -> list:
        """Palavras a procurar num ficheiro grande para encontrar as zonas a alterar (o pedido esta em portugues; o codigo tem nomes em ingles)."""
        termos = [w for w in re.findall(r"[A-Za-zÀ-ÿ_][\wÀ-ÿ-]{3,}", pedido) if w.lower() not in PARADAS]
        try:
            r, _ = await self._passo(c, modelo, [
                {"role": "system", "content": "Vais ajudar a encontrar, num ficheiro de codigo grande, as zonas a alterar. Responde APENAS com uma lista JSON de 12 a 20 "
                                              "textos curtos a procurar no codigo: nomes provaveis de funcoes, variaveis, ids, classes CSS, eventos e APIs do browser (em ingles), "
                                              "e palavras da interface (em portugues). Ex.: [\"volume\",\"requestFullscreen\",\"fullscreenchange\",\"ecra total\"]"},
                {"role": "user", "content": f"FICHEIRO: {nome}\nPEDIDO: {pedido[:3000]}"}])
            m = re.search(r"\[.*?\]", r or "", re.DOTALL)
            termos = [str(x) for x in json.loads(m.group(0))] + termos if m else termos
        except Exception as e:
            _log(f"termos: {type(e).__name__}: {e}")
        return termos[:45]

    async def _gerar(self, modelo: str, msgs: list, anexos: str = "", base: str = "", ext: str = "html", antes: str = "") -> str:
        """Pede o ficheiro inteiro ao modelo SEM streaming (nada de codigo linha a linha no chat) e junta as partes se for cortado."""
        # Historico curto: o pedido original, o ultimo pedido e as respostas sem blocos de codigo (senao o contexto enche-se)
        us = [m for m in msgs if m.get("role") == "user"]
        escolhidas = []
        if us:
            escolhidas.append(us[0])
            if us[-1] is not us[0]:
                escolhidas.append(us[-1])
        if ext == "html":
            sis = GERAR
        elif ext in GERAR_FMT:
            sis = "Escreve o ficheiro pedido, completo, sem explicacoes. " + GERAR_FMT[ext] + " Nao abrevias nem deixas partes por fazer."
        else:
            sis = f"Escreve APENAS o conteudo completo do ficheiro .{ext} pedido, sem explicacoes, sem markdown e sem texto antes ou depois. Nao abrevias nem deixas partes por fazer."
        if ext != "html":
            sis = (f"FORMATO OBRIGATORIO: o utilizador pediu um ficheiro {NOMES_FMT.get(ext, ext)} (.{ext}). Respeita isto acima de tudo: "
                   f"nunca respondas noutro formato (nada de HTML, nem pagina web, nem explicacoes).\n" + sis)
        if ext == "html" and RUBIK.search(" ".join(_texto(m) for m in escolhidas) + antes):
            sis += RECEITA_CUBO
        sis += (("\n\nMATERIAL DOS FICHEIROS ANEXADOS (usa-o como base):\n" + anexos) if anexos else "")
        if base and ext == "html":
            base = _so_documento(base)
        if base and ext in ("html", "js"):
            erros_base = _verificar(base, ext)
            if erros_base:
                sis += ("\n\nERROS ENCONTRADOS AUTOMATICAMENTE NO FICHEIRO ATUAL (corrige-os obrigatoriamente, alem do que o utilizador pede):\n- "
                        + "\n- ".join(erros_base))
        if base:
            sis += ("\n\nFICHEIRO ATUAL. O utilizador pede uma alteracao, correcao ou continuacao deste ficheiro. Devolve o ficheiro INTEIRO ja alterado "
                    "(nao so a parte nova; se o ficheiro atual estiver cortado, completa-o):\n" + base[:60000])
            escolhidas = escolhidas[-1:]
        if antes:
            sis += ("\n\nPEDIDOS ANTERIORES DESTA CONVERSA, por ordem. Os que forem sobre este mesmo ficheiro continuam validos: cumpre-os todos, salvo se "
                    "um mais recente os mudar. Ignora os que forem sobre outro assunto:\n" + antes)
        conv = [{"role": "system", "content": sis}]
        for m in escolhidas:
            conv.append({"role": "user", "content": _texto(m)[:6000]})
        pedido = _texto(escolhidas[-1])[:3000] if escolhidas else ""
        total, incompleto = "", True
        async with httpx.AsyncClient(timeout=1500) as c:
            for volta in range(8):
                parte, fim = "", None
                for tent in range(3):   # o Ollama pode devolver 500 se recarregar o modelo a meio: tenta de novo
                    try:
                        parte, fim = await self._passo(c, modelo, conv)
                        break
                    except Exception:
                        if tent == 2:
                            if not total:
                                raise
                            parte, fim = "", None
                        else:
                            await asyncio.sleep(8 * (tent + 1))
                parte = _limpar(parte, primeira=not total)
                total = _juntar(total, parte) if total else parte
                if fim != "length" and _completo(total):
                    incompleto = False
                    break
                if fim != "length" and not parte.strip():
                    break
                # Continuacao SEM acumular a conversa (senao o contexto enche-se): so o pedido e o final do ficheiro
                conv = [{"role": "system", "content": sis[:4000] + "\n\nEstas a CONTINUAR um ficheiro que foi cortado. Responde so com o que falta, sem markdown."},
                        {"role": "user", "content": pedido},
                        {"role": "user", "content": "FICHEIRO ATE AGORA (termina aqui):\n```\n" + total[-6000:] + "\n```\nContinua EXATAMENTE a seguir ao ultimo carater, sem repetir nada e sem markdown. Se ja estiver completo, fecha o que falta."}]
        total = _so_documento(total).strip("\n")
        if incompleto and re.search(r"<html|<!doctype", total[:400], re.IGNORECASE):
            if total.count("<script") > total.count("</script>"):
                total += "\n</script>"
            if "</body>" not in total:
                total += "\n</body>"
            if "</html>" not in total:
                total += "\n</html>"
        self.ultimo_incompleto = incompleto
        # Formato errado (ex.: pediu Excel e veio HTML): pede de novo, uma vez, a dizer exatamente o que falhou
        self.formato_problema = _valido(total, ext) if ext != "html" else ""
        if self.formato_problema:
            try:
                conv2 = [{"role": "system", "content": sis},
                         {"role": "user", "content": pedido or "Cria o ficheiro pedido."},
                         {"role": "user", "content": f"A tua resposta anterior estava errada: {self.formato_problema}. Responde de novo SO com o "
                                                     f"conteudo do ficheiro .{ext}, exatamente no formato descrito nas instrucoes."}]
                async with httpx.AsyncClient(timeout=1500) as c2:
                    parte, _ = await self._passo(c2, modelo, conv2)
                novo = _limpar(parte, primeira=True).strip("\n")
                if not _valido(novo, ext):
                    total, self.formato_problema = novo, ""
            except Exception:
                pass
        return total

    async def _editar(self, modelo: str, base: str, pedido: str, ext: str, emitter=None, antes: str = ""):
        """Alteracao de um ficheiro que ja existe: o modelo devolve so as partes a mudar (muito mais rapido e sem estragar o resto).
        Devolve o ficheiro alterado, ou None se nao conseguir (passa-se a reescrita completa)."""
        try:
            if emitter:
                await emitter({"type": "status", "data": {"description": "A alterar so as partes necessarias do ficheiro...", "done": False}})
            inteiro, base = base, _sem_motor(base)
            grande = len(base) > GRANDE
            erros = await asyncio.to_thread(_verificar, inteiro, ext, grande) if ext in ("html", "js") else []
            if _MOTOR_TAG in base:
                pedido += RECEITA_CUBO
            async with httpx.AsyncClient(timeout=1500) as c:
                atual = base
                if grande:
                    termos = await self._termos(c, modelo, pedido, ext)
                    limite = 110000 if await asyncio.to_thread(_ctx_llama) >= 120000 and _e_llama(modelo) else GRANDE
                    atual = await asyncio.to_thread(_excertos, base, termos, limite)
                    _log(f"ficheiro grande ({len(base)} caracteres): excertos com {len(atual)} caracteres; termos={termos[:20]}")
                    if not atual:
                        return None
                conv = [{"role": "system", "content": EDITAR},
                        {"role": "user", "content": ("EXCERTOS DO FICHEIRO ATUAL (e grande: so estao aqui as zonas relacionadas com o pedido; copia as linhas de PROCURAR exatamente daqui):\n"
                                                     if grande else "FICHEIRO ATUAL:\n") + atual
                         + ("\n\nERROS QUE O VERIFICADOR ENCONTROU NO FICHEIRO (corrige-os tambem):\n- " + "\n- ".join(erros) if erros and not grande else "")
                         + ("\n\nPEDIDOS ANTERIORES DESTA CONVERSA (contexto; o que ja esta feito no ficheiro tem de continuar la):\n" + antes if antes else "")
                         + "\n\nPEDIDO DO UTILIZADOR (e isto que tens de fazer agora):\n" + pedido[:8000]}]
                novo, n = base, 0
                for volta in range(2):
                    resp, _ = await self._passo(c, modelo, conv)
                    pedidos_blocos = len(re.findall(r"<<<+\s*(?:PROCURAR|SEARCH)", resp or ""))
                    novo, n = await asyncio.to_thread(_aplicar_blocos, base, resp or "")
                    _log(f"alteracao: {n} de {pedidos_blocos} blocos aplicados (volta {volta + 1})")
                    if n and n == pedidos_blocos:
                        break
                    conv = conv[:2] + [{"role": "assistant", "content": (resp or "")[:12000]},
                                       {"role": "user", "content": "Alguns blocos nao puderam ser aplicados: as linhas de PROCURAR tem de ser copiadas EXATAMENTE do ficheiro acima e "
                                                                   "aparecer uma so vez. Responde de novo com TODOS os blocos, corrigidos, no mesmo formato."}]
            if not n or novo == base:
                return None
            novo = _com_motor(novo)
            if ext in ("html", "js"):
                if not grande:
                    novo, _ = _sem_duplicados(novo)
                depois = await asyncio.to_thread(_verificar, novo, ext, grande)
                # So aceita se nao estragou: os erros de sintaxe tem de diminuir ou ficar iguais
                sint = lambda l: len([p for p in l if "SyntaxError" in p or p.startswith("Linha")])
                if sint(depois) > sint(erros):
                    _log("alteracao rejeitada: criava erros de sintaxe: " + "; ".join(depois[:2]))
                    return None
            self.editado = True
            return novo
        except Exception as e:
            _log(f"alteracao falhou: {type(e).__name__}: {str(e)[:200]}")
            return None

    async def _rever(self, modelo: str, codigo: str, ext: str, emitter=None) -> str:
        """Verifica o codigo gerado e pede ao modelo correcoes cirurgicas (ate 2 voltas)."""
        self.ultima_verificacao, self.ultimas_correcoes = [], 0
        self.duplicados_removidos = []
        if ext not in ("html", "js"):
            return codigo
        if len(codigo) > GRANDE * 3:
            # Ficheiro grande: so a sintaxe (corrigir as cegas o resto podia estragar codigo que ja funcionava)
            self.ultima_verificacao = (await asyncio.to_thread(_verificar, codigo, ext, True)) if _node() else None
            return codigo
        if not _node():
            self.ultima_verificacao = None
        try:
            # Primeiro o que se corrige sem o modelo: declaracoes repetidas (a causa de "Identifier ... has already been declared")
            if ext in ("html", "js"):
                dd, dup = _sem_duplicados(codigo)
                probs = await asyncio.to_thread(_verificar, codigo, ext)
                if dup:
                    # So fica sem os duplicados se isso nao criar problemas novos (rede de seguranca)
                    probs_dd = await asyncio.to_thread(_verificar, dd, ext)
                    if len(probs_dd) <= len(probs):
                        codigo, probs = dd, probs_dd
                        self.duplicados_removidos = dup
            else:
                probs = await asyncio.to_thread(_verificar, codigo, ext)
            inicial = len(probs)
            for volta in range(2):
                if not probs:
                    break
                if emitter:
                    await emitter({"type": "status", "data": {"description": f"Verificador: {len(probs)} problema(s) encontrado(s); a corrigir (volta {volta + 1})...", "done": False}})
                funcs = sorted(set(re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)", codigo)))[:80]
                conv = [{"role": "system", "content": CORRIGIR},
                        {"role": "user", "content": "PROBLEMAS:\n- " + "\n- ".join(probs)
                         + ("\n\nFUNCOES QUE JA EXISTEM (usa estas, nao cries outras iguais): " + ", ".join(funcs) if funcs else "")
                         + "\n\nEXCERTOS DO FICHEIRO (numero de linha | codigo):\n"
                         + (_trechos(codigo, probs) or codigo[-6000:]) + "\n\nFIM DO SCRIPT ATUAL:\n" + codigo[-1500:]}]
                async with httpx.AsyncClient(timeout=900) as c:
                    resp, _ = await self._passo(c, modelo, conv)
                novo, n = _aplicar_blocos(codigo, resp or "")
                if not n:
                    continue
                novos = await asyncio.to_thread(_verificar, novo, ext)
                if len(novos) <= len(probs):
                    codigo, probs = novo, novos
            self.ultimas_correcoes = max(0, inicial - len(probs))
            if self.ultima_verificacao is not None:
                self.ultima_verificacao = probs
        except Exception:
            pass
        return codigo

    async def _passo(self, c, modelo: str, conv: list):
        if _e_llama(modelo):
            # Todo o espaco livre do contexto para a resposta: com 16 000 fixos os jogos maiores vinham cortados e eram remendados
            ctx = await asyncio.to_thread(_ctx_llama)
            conta = _contador_llama()
            usado = await asyncio.to_thread(lambda: sum(conta(_texto(m)) for m in conv)) + 200
            for tentativa in range(4):
                r = await c.post("http://127.0.0.1:8081/v1/chat/completions",
                                 json={"model": _e_llama(modelo), "messages": conv, "max_tokens": max(2000, min(48000, ctx - usado - 500)), "stream": False,
                                       "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none",
                                       "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0})
                if r.status_code == 200:
                    break
                if tentativa == 3 or not re.search(r"RAM (low|critical)", r.text):
                    raise RuntimeError(f"llama.cpp {r.status_code}: {r.text[:200]}")
                # Falta de RAM passageira (outro programa a abrir): liberta, espera e repete, em vez de falhar o pedido
                _log(f"pouca RAM, tentativa {tentativa + 1}: {r.text[:160]}")
                await _dar_ram()
                await asyncio.sleep(6 * (tentativa + 1))
            j = r.json()["choices"][0]
            return j["message"].get("content") or "", j.get("finish_reason")
        r = await c.post("http://127.0.0.1:11434/api/chat",
                         json={"model": modelo, "messages": conv, "stream": False, "think": False,
                               "options": {"num_ctx": 32768, "num_predict": 12000}})
        if r.status_code != 200:
            raise RuntimeError(f"Ollama {r.status_code}: {r.text[:200]}")
        j = r.json()
        return (j.get("message") or {}).get("content") or "", j.get("done_reason")

    async def _ver_imagens(self, fotos: list, pedido: str, emitter=None) -> str:
        """O que se ve nas imagens, contado por um modelo que as ve. '' se nao der."""
        try:
            if emitter:
                await emitter({"type": "status", "data": {"description": "A ver a imagem...", "done": False}})
            async with httpx.AsyncClient(timeout=240) as c:
                nomes = [m["name"] for m in (await c.get("http://127.0.0.1:11434/api/tags")).json().get("models") or []]
                nome = next((n for n in nomes if re.match(r"qwen(2\.5|3)-?vl|qwen3\.5|gemma[34]", n)), "")
                if not nome:
                    return ""
                r = await c.post("http://127.0.0.1:11434/api/chat", json={
                    "model": nome, "stream": False, "think": False, "keep_alive": 0, "options": {"temperature": 0.2, "num_predict": 500, "num_ctx": 8192},
                    "messages": [{"role": "user", "images": fotos[:3], "content":
                                  "Isto e uma captura de um jogo ou pagina que esta a ser corrigido. Descreve em pontos curtos o que se ve: ecras, botoes, textos, cores e formas, e tudo o que parece errado "
                                  "(cortado, sobreposto, fora do sitio, em falta, pecas mal desenhadas). Nao inventes causas nem escrevas codigo. O pedido do utilizador e: " + pedido[:600]}]})
                r.raise_for_status()
                return ((r.json().get("message") or {}).get("content") or "").strip()[:3000]
        except Exception as e:
            _log(f"ver imagem: {type(e).__name__}: {str(e)[:160]}")
            return ""

    async def _liberar_ollama(self) -> None:
        """Ao usar o Qwen4 do llama.cpp, descarrega os modelos do Ollama (duas copias do 35B enchiam os 32 GB de RAM)."""
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                ps = (await c.get("http://127.0.0.1:11434/api/ps")).json().get("models") or []
                for m in ps:
                    await c.post("http://127.0.0.1:11434/api/generate", json={"model": m.get("name") or m.get("model"), "keep_alive": 0})
        except Exception:
            pass

    @staticmethod
    def _resposta_curta(body: dict) -> None:
        """O ficheiro ja esta gravado: falta so uma resposta curta em texto, sem raciocinio, ferramentas nem anexos."""
        body["max_tokens"] = 500
        body["temperature"] = 0.2
        body["options"] = {"num_predict": 500, "temperature": 0.2, "num_ctx": 32768}
        body["chat_template_kwargs"] = {"enable_thinking": False}
        body["reasoning_effort"] = "none"   # motor Basalt
        body.pop("reasoning_budget_tokens", None)
        body["think"] = False
        body["tool_ids"] = []
        body.pop("tools", None)
        body.pop("tool_choice", None)
        body["files"] = []   # o material ja foi usado: evita nova pesquisa nos anexos
        if isinstance(body.get("metadata"), dict):
            body["metadata"]["files"] = []

    def _responder_so(self, body: dict, frase: str) -> None:
        body["messages"] = [{"role": "system", "content": "Responde EXATAMENTE com o texto que o utilizador te der, sem acrescentar nada."},
                            {"role": "user", "content": frase}]
        self._resposta_curta(body)

    async def inlet(self, body: dict, __user__: dict | None = None, __event_emitter__=None, __request__=None) -> dict:
        if "ia_local_media" in str(body.get("model") or "") or _tarefa_da_app(body, __request__):
            return await self._inlet(body, __user__, __event_emitter__, __request__)
        u = next((m for m in reversed(body.get("messages") or []) if m.get("role") == "user"), None)
        cab = str(__request__.headers.get("x-ia-local-conversa") or "") if __request__ is not None else ""
        # (no telemovel e a app que decide, conforme as definicoes dela)
        if self.valves.imagens_no_chat and not cab and not (body.get("metadata") or {}).get("task") and (Path.home() / "ComfyUI" / "main.py").exists() and _pede_imagem(body.get("messages") or []):
            _log(f"pedido de imagem: passa de {body.get('model')} para o gerador de imagens")
            body["model"] = "ia_local_media.imagem_auto"
            for k in ("tools", "tool_choice"):
                body.pop(k, None)
            return body
        # Um filme escrito por cenas ("Cena 1: ... Cena 2: ..."), ou o seguimento dele, vai para o gerador de videos seja qual for o modelo escolhido
        if not (body.get("metadata") or {}).get("task") and await asyncio.to_thread(_e_filme, body.get("messages") or []):
            _log(f"pedido de filme: passa de {body.get('model')} para o gerador de videos")
            body["model"] = "ia_local_media.video"
            for k in ("tools", "tool_choice"):
                body.pop(k, None)
            return body
        chat = str((body.get("metadata") or {}).get("chat_id") or body.get("chat_id") or "")
        d = {"id": uuid.uuid4().hex[:16], "t": time.time(), "pid": os.getpid(), "pedido": re.sub(r"\s+", " ", _pedido_limpo(_texto(u)))[:90] if u else "",
             "origem": "telemovel" if cab else "portatil", "conversa": cab or chat}
        if __event_emitter__:
            outro = await asyncio.to_thread(_fila_ocupada)
            if outro:
                await __event_emitter__({"type": "status", "data": {"description": f"O portátil está a responder a «{outro[:60]}». Este pedido vem a seguir (podes parar o outro no Painel › Ver e parar pedidos)", "done": True}})
        _fila_por(d, "a ler o pedido")
        trabalho = asyncio.ensure_future(self._inlet(body, __user__, __event_emitter__, __request__))
        try:
            while not (await asyncio.wait({trabalho}, timeout=1))[0]:
                if _fila_parar(d):
                    raise RuntimeError("Parado por ti.")
                if time.time() - d["visto"] > 5:
                    _fila_por(d, "a ler o pedido")
            res = trabalho.result()
        except BaseException:
            trabalho.cancel()
            _fila_tirar(d)
            raise
        try:
            __request__.state.ia_fila = d
            d["_vigia"] = asyncio.ensure_future(self._vigiar(d, chat, __request__, asyncio.current_task()))
        except Exception:
            _fila_tirar(d)
        return res

    async def _vigiar(self, d: dict, chat: str, request, tarefa) -> None:
        """Enquanto o motor le o pedido (ou corre uma ferramenta) nao chega nada a stream(): da sinal de vida, ve se quem pediu
        se foi embora e, se carregaste em Parar, corta a ligacao ao motor."""
        for _ in range(1200):
            await asyncio.sleep(1)
            if d.get("fim"):
                return
            if d.get("dentro") and _fila_parar(d):
                _fila_tirar(d)
                d["fim"] = True
                if chat:
                    from open_webui.runs import stop_item_runs
                    await stop_item_runs(request.app.state.redis, chat)
                elif tarefa and not tarefa.done():
                    tarefa.cancel()
                return
            if time.time() - d["visto"] < 4:
                continue
            try:
                if chat:
                    from open_webui.runs import has_active_runs
                    foi = not await _talvez(has_active_runs(request.app.state.redis, chat))
                else:
                    foi = (tarefa is not None and tarefa.done()) or await request.is_disconnected()
            except Exception:
                foi = False
            if foi:
                _fila_tirar(d)
                return
            if d.get("dentro"):
                _fila_por(d, d["fase"])

    async def _fila_seguir(self, event, metadata, request, emitter=None) -> None:
        """Chamado a cada bocado da resposta: sinal de vida para a fila e, se pediste para parar, para mesmo."""
        d = getattr(request.state, "ia_fila", None) if request is not None else None
        if d is None or not isinstance(event, dict):
            return
        e = (event.get("choices") or [{}])[0]
        fim, delta = e.get("finish_reason"), e.get("delta") or {}
        if d.get("fim") and not d.get("dentro"):
            raise RuntimeError("Parado por ti.")
        if d.get("dentro") and _fila_parar(d):
            _fila_tirar(d)
            chat = str((metadata or {}).get("chat_id") or "")
            if chat:
                from open_webui.runs import stop_item_runs
                asyncio.get_running_loop().create_task(stop_item_runs(request.app.state.redis, chat))
            raise RuntimeError("Parado por ti.")
        # pc_editar corre os testes da pasta depois de gravar e pode demorar minutos; a ferramenta e um MCP (chamada opaca,
        # sem progresso visivel a meio), por isso e aqui, ao ver o pedido da ferramenta a chegar, que se avisa de antemao.
        if emitter and not d.get("avisou_lento"):
            for tc in delta.get("tool_calls") or []:
                if str((tc.get("function") or {}).get("name") or "") in _FERRAMENTAS_LENTAS:
                    d["avisou_lento"] = True
                    await emitter({"type": "status", "data": {"description": "A gravar e a correr os testes dessa pasta — pode demorar um bocado...", "done": False}})
                    break
        if fim:
            _fila_por(d, "a usar ferramentas") if fim == "tool_calls" else _fila_tirar(d)
        elif delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning") or delta.get("tool_calls"):
            if not d.get("dentro") or d.get("fase") != "a responder" or time.time() - d["visto"] > 2:
                _fila_por(d, "a responder")

    async def _inlet(self, body: dict, __user__: dict | None = None, __event_emitter__=None, __request__=None) -> dict:
        modelo_pedido = str(body.get("model") or "")
        if "ia_local_media" in modelo_pedido:
            return body   # gerar/editar imagens e videos: o pedido segue tal como foi escrito
        if _tarefa_da_app(body, __request__):
            # Titulo da conversa e afins, pedidos pela app: nao sao mensagens do utilizador. Tratados como tal, criavam ficheiros sem sentido
            # ("conversa-utilizador-....html"), liam pastas do portatil e mandavam o texto da conversa para os motores de pesquisa
            body["reasoning_effort"] = "none"
            body["chat_template_kwargs"] = {"enable_thinking": False}
            return body
        _marcar_conversa(body, __request__)
        # Historico sem raciocinios antigos (ocupavam o contexto e faziam cortar as respostas)
        for m in body.get("messages") or []:
            if m.get("role") == "assistant" and isinstance(m.get("content"), str):
                m["content"] = re.sub(r"<details type=\"reasoning\".*?</details>|<think>.*?</think>", "", m["content"], flags=re.DOTALL)
        memoria = ""
        try:
            if __request__ is None or not __request__.headers.get("x-ia-local-conversa"):   # (a app ja manda a memoria dela, que e a mesma)
                ult = next((m for m in reversed(body.get("messages") or []) if m.get("role") == "user"), None)
                facto = LEMBRA.match(_texto(ult)) if ult else None
                if facto and _token():
                    async with httpx.AsyncClient(timeout=10) as c:
                        r = await c.post(f"{CONECTORES}/estado/memoria", headers={"Authorization": f"Bearer {_token()}"},
                                         json={"itens": [{"texto": facto.group(1).strip().rstrip("."), "t": int(time.time() * 1000)}]})
                    if __event_emitter__:
                        await __event_emitter__({"type": "status", "data": {"description": "Guardado na memoria (tambem no telemovel)" if r.status_code == 200 else "Nao consegui guardar na memoria", "done": True}})
                memoria = await asyncio.to_thread(_memoria)
        except Exception as e:
            _log(f"memoria: {type(e).__name__}: {e}")
        conversa = [dict(m) for m in body.get("messages") or []]   # a conversa inteira, antes de qualquer encurtamento
        real = await asyncio.to_thread(self._modelo_real, modelo_pedido)
        automatico = real != modelo_pedido
        try:
            u = next((m for m in reversed(body.get("messages") or []) if m.get("role") == "user"), None)
            if __request__ is not None:
                # O que a resposta em curso precisa de saber para gravar o codigo que aparecer (ver stream)
                __request__.state.ia_local = {"chat": _chat_id(body), "modelo": real, "pedido": _pedido_limpo(_texto(u))[:3000] if u else ""}
        except Exception:
            pass
        try:
            await self._pesquisa_web(body, __event_emitter__)
        except Exception as e:
            _log(f"pesquisa web falhou: {type(e).__name__}: {e}")
        alvo: dict = {}
        try:
            alvo = await self._alvo(body, body.get("messages") or [], _chat_id(body))
        except Exception as e:
            _log(f"pasta: {type(e).__name__}: {e}")
        try:
            if not (alvo.get("p") and alvo.get("agora")):   # a pasta indicada e lida mais abaixo
                await self._contexto_projetos(body, __event_emitter__)
        except Exception as e:
            _log(f"contexto dos projetos falhou: {type(e).__name__}: {e}")
        fotos = []
        ult_u = next((m for m in reversed(body.get("messages") or []) if m.get("role") == "user"), None)
        for p_ in (ult_u or {}).get("content") if isinstance((ult_u or {}).get("content"), list) else []:
            u_ = str(((p_ or {}).get("image_url") or {}).get("url") or "") if isinstance(p_, dict) and p_.get("type") == "image_url" else ""
            if u_.startswith("data:image/") and "," in u_:
                fotos.append(u_.split(",", 1)[1])
        # Sem raciocinio longo ("A pensar..." durante minutos): respostas diretas e leves em todos os modelos
        # llama.cpp (qwen4-gsq): o servidor ja limita o raciocinio a 512 tokens; aqui so se pede para pensar de forma curta.
        # Ollama: nao ha limite possivel, por isso o raciocinio fica desligado (respostas diretas).
        if _e_llama(real):
            body["messages"] = [{"role": "system", "content": LEVE + ("\n\n" + memoria if memoria else "")}] + list(body.get("messages") or [])
            body.setdefault("reasoning_budget_tokens", RACIOCINIO_MAX)
            # O Qwen4 (llama.cpp) nao le imagens ("image input is not supported"): tira-as do pedido em vez de falhar
            for m in ([] if automatico else body["messages"]):   # (o Automatico manda as imagens para o modelo que as ve)
                if isinstance(m.get("content"), list):
                    m["content"] = [({"type": "text", "text": "[imagem omitida: este modelo nao ve imagens]"} if isinstance(p, dict) and p.get("type") == "image_url" else p)
                                    for p in m["content"]]
            if not automatico:
                body["files"] = [f for f in (body.get("files") or []) if not str(((f.get("file") or {}).get("meta") or {}).get("content_type") or f.get("type") or "").startswith("image")]
            # Contexto do llama.cpp: 64k tokens. Fica espaco para a resposta e para o que o Open WebUI junta depois
            # (resultados da pesquisa web, anexos): o pedido em si nao passa de ~40k.
            # Contagem exata: o pedido fica abaixo de ~36k tokens, deixando ~29k para o que o Open WebUI junta depois do filtro
            # (descricoes das ferramentas dos conectores, resultados da pesquisa web, ficheiros anexados) e para a resposta
            orcamento = _orcamento(body, await asyncio.to_thread(_ctx_llama))
            body["messages"], encolheu = await asyncio.to_thread(_caber, body["messages"], orcamento, _contador_llama(), _chat_id(body))
            if encolheu and __event_emitter__:
                await __event_emitter__({"type": "status", "data": {"description": "Conversa longa: as mensagens antigas seguem encurtadas, com todos os pedidos e os trechos ligados a esta pergunta", "done": True}})
            await self._liberar_ollama()
            livre = await asyncio.to_thread(_ram_livre_mb)
            if 0 < livre < 4500:   # o motor para a meio abaixo de 1 GB, e a resposta ainda gasta
                await _dar_ram()
                for _ in range(6):
                    if await asyncio.to_thread(_ram_livre_mb) >= 2500:
                        break
                    await asyncio.sleep(2)
                _log(f"RAM livre: {livre} MB antes, {await asyncio.to_thread(_ram_livre_mb)} MB depois de libertar")
        else:
            # Raciocinio leve: o Qwen4 do Ollama aceita "low" (metade do tempo de "high"); os outros ficam sem raciocinio
            if memoria:
                body["messages"] = [{"role": "system", "content": memoria}] + list(body.get("messages") or [])
            body.setdefault("think", "low" if "qwen4" in str(body.get("model") or "").lower() else False)
            # Contexto suficiente nos modelos Ollama (por omissao 4k-8k: "the prompt is longer than the context length" ao analisar projetos)
            op = body.get("options") if isinstance(body.get("options"), dict) else {}
            op.setdefault("num_ctx", 32768)
            for k, v in (await asyncio.to_thread(_opcoes_afinadas, str(body.get("model") or ""))).items():
                op.setdefault(k, v)
            body["options"] = op
            if body.get("messages"):
                body["messages"], _ = _caber(list(body["messages"]), max(4000, int(op.get("num_ctx") or 32768) * 6 // 10), None, _chat_id(body))
        try:
            msgs0 = body.get("messages") or []
            u0 = next((m for m in reversed(msgs0) if m.get("role") == "user"), None)
            chat0, tok0, modelo0 = _chat_id(body), _token(), real
            por_acabar = _a_meio(msgs0) if msgs0 and u0 is msgs0[-1] else []
            if por_acabar and not LARGA.search(_pedido_limpo(_texto(u0))):
                usadas = {str((t.get("function") or {}).get("name")) for m in msgs0 for t in m.get("tool_calls") or []}
                if not body.get("tools"):
                    body["tool_ids"] = list(dict.fromkeys(list(body.get("tool_ids") or []) + [self.valves.ferramenta_id]))
                if any("github_" in n for n in usadas) or _e_repo(por_acabar[0], [], False):
                    _juntar_instrucao(u0, DICA_REPO + _repo_da_conversa(_chat_id(body)))
                _juntar_instrucao(u0, "\n\n[Escrevi isto a meio do teu trabalho; o pedido que tinhas em maos ainda NAO esta acabado: " + " / ".join(p[:1500] for p in por_acabar[-3:]) +
                                  ". Continua-o a partir dos resultados que ja tens, sem repetir o que esta feito, e junta o que acabei de pedir.]")
                body["messages"] = msgs0
                _log("pedido: mensagem a meio de um trabalho -> continua-se com as duas coisas")
                return body
            tem_anexos = bool(body.get("files") or (body.get("metadata") or {}).get("files"))
            anexos = (await self._anexos(body)) if tem_anexos else ""
            txt0 = _pedido_limpo(_texto(u0)) if u0 else ""
            # So um ficheiro, sem texto: o pedido e o que se vinha a dizer antes ("quero os botoes + e -" -> anexa o index.html)
            if u0 and tem_anexos and len(txt0) < 4:
                antes = [_pedido_limpo(_texto(m)) for m in msgs0 if m.get("role") == "user" and m is not u0]
                antes = [t for t in antes if len(t) > 8][-3:]
                if any(ALTERA.search(t) or CORRIGE.search(t) or CRIAR.search(t) for t in antes):
                    txt0 = "\n".join(antes)
            if tem_anexos and chat0:
                n_anx, c_anx = await self._anexo_codigo(body)
                if c_anx:
                    self._lembrar_anexo(chat0, n_anx, c_anx)
            # Pasta ou ficheiro do portatil de que fala a conversa (caminho escrito, nome, ou pasta/zip anexado, agora ou antes)
            p_alvo, sem_cam = alvo.get("p"), (txt0.replace(alvo["cam"], " ") if alvo.get("cam") else txt0)   # o pedido sem o caminho
            analisa = bool(ANALISA.search(sem_cam))
            muda = bool(ALTERA.search(sem_cam) or CORRIGE.search(sem_cam)) and not re.match(r"\W*(por favor\W+)?(analis|an[aá]lis|examin|avali|rev[eê]|l[eê]\b)|\W*(quero|preciso) que (me )?(analis|examin|avali|rev|lei)", sem_cam, re.IGNORECASE)
            acao_disco = bool(ACAO_DISCO.search(sem_cam)) and not analisa
            if u0 and alvo.get("falta") and not acao_disco:
                pai = Path(alvo["falta"]).expanduser().parent
                perto = []
                try:
                    perto = difflib.get_close_matches(Path(alvo["falta"]).name.lower(), [x.name.lower() for x in pai.iterdir()], 4, 0.4) if pai.is_dir() else []
                except OSError:
                    pass
                self._responder_so(body, f"Nao encontrei {alvo['falta']} neste portatil." + (f" Em {pai} ha nomes parecidos: {', '.join(perto)}." if perto else "")
                                   + " Confirma o caminho (no Explorador: botao direito na pasta > Copiar como caminho) e cola-o aqui.")
                return body
            tem_meu = bool(chat0 and [1 for f in (Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat0)).glob("*") if f.is_file() and not f.name.startswith("_") and not f.name.lower().endswith(NAO_E_TEXTO)])
            ja_tem = bool(p_alvo and tem_meu and not (alvo["agora"] and (analisa or not muda)))   # a conversa ja tem o ficheiro: trabalha-se nele
            base_disco = ("", "")
            if u0 and p_alvo and muda and not acao_disco and not tem_meu:
                base_disco = await asyncio.to_thread(self._do_caminho, p_alvo, txt0)
                if base_disco[1] and not alvo["agora"]:
                    # "corrige o ponto 2": o modelo precisa de ver a analise que fez antes
                    antes = next((_texto(m) for m in reversed(msgs0) if m.get("role") == "assistant"), "")
                    if len(antes) > 80:
                        txt0 += "\n\n[A tua resposta anterior, a que o pedido se pode referir:]\n" + antes[:4000]
            if u0 and not tem_anexos and not alvo.get("agora") and (_e_repo(txt0, [_pedido_limpo(_texto(m)) for m in msgs0 if m.get("role") == "user" and m is not u0], tem_meu)
                                                                               or _segue_no_repo(txt0, msgs0, _repo_da_conversa(_chat_id(body)), tem_meu)
                                                                               or REVER.search(txt0) and not PERGUNTA.search(txt0) and _repo_da_conversa(_chat_id(body))
                                                                               or REVER_TUDO.search(txt0) and len(txt0) < 400 and "```" not in txt0 and not PERGUNTA.search(txt0)):
                if not body.get("tools"):   # a app do telemovel ja manda as suas ferramentas
                    body["tool_ids"] = list(dict.fromkeys(list(body.get("tool_ids") or []) + [self.valves.ferramenta_id]))
                _juntar_instrucao(u0, DICA_REPO + _repo_da_conversa(_chat_id(body)) + (RECEITA_CUBO + " O motor entra sozinho na pagina quando a gravas com github_escrever." if RUBIK.search(txt0 + " " + _repo_da_conversa(_chat_id(body))) else ""))
                body["messages"] = msgs0
                _log("pedido: projeto do GitHub (conectores)")
                return body
            if u0 and not tem_anexos and PEDE_ZIP.search(txt0) and not REPO.search(txt0):
                if not body.get("tools"):
                    body["tool_ids"] = list(dict.fromkeys(list(body.get("tool_ids") or []) + [self.valves.ferramenta_id]))
                _juntar_instrucao(u0, DICA_ZIP + (f" Pasta de que se fala nesta conversa: {p_alvo}." if p_alvo else ""))
                body["messages"] = msgs0
                _log("pedido: entregar ficheiros (zip)")
                return body
            if msgs0 and msgs0[-1].get("role") == "tool":
                body["messages"] = msgs0   # a app acabou de correr uma ferramenta: o modelo so tem de continuar
                return body
            if u0 and not tem_anexos and not tem_meu and JA_ESTA.search(txt0):
                # "Ja esta?" depois de um "vou criar..." que ficou por fazer: faz-se agora o que foi pedido
                ant = [m for m in msgs0 if m is not u0]
                prom = next((_texto(m) for m in reversed(ant) if m.get("role") == "assistant"), "")
                ped = next((_pedido_limpo(_texto(m)) for m in reversed(ant) if m.get("role") == "user" and len(_pedido_limpo(_texto(m))) > 12), "")
                if PROMETEU.search(prom[-900:]) and _intencao(ped, False) == "criar":
                    _log("pedido: 'ja esta?' sem ficheiro feito -> cria-se o que foi prometido")
                    txt0 = sem_cam = ped
                    u0["content"] = ped
            conversa_curta = len(sem_cam.strip()) < 25 and CONVERSA.search(sem_cam) and not analisa and not alvo.get("agora")
            if u0 and (p_alvo or alvo.get("falta")) and not base_disco[1] and not ja_tem and not conversa_curta:
                lido = await self._ler_alvo(p_alvo, sem_cam, modelo0, msgs0, __event_emitter__) if p_alvo else ""
                if lido and CRIAR.search(sem_cam) and analisa:
                    anexos = lido   # "faz um relatorio em Word com a analise da pasta": e o material do ficheiro
                    body["files"] = []
                else:
                    if lido:
                        cab = (MARCA_PASTA + str(p_alvo) + ". Ja tens aqui o conteudo: nunca digas que nao tens acesso. Baseia-te so no que esta abaixo, diz o ficheiro e a linha ou funcao de "
                               "cada coisa, e se algo nao estiver nas zonas mostradas diz que nao o viste. Nao copies blocos de codigo para a resposta.]\n")
                        if isinstance(u0.get("content"), list):
                            u0["content"] = list(u0["content"]) + [{"type": "text", "text": "\n\n" + cab + lido}]
                        else:
                            u0["content"] = _texto(u0) + "\n\n" + cab + lido
                        body["files"] = []
                        if isinstance(body.get("metadata"), dict):
                            body["metadata"]["files"] = []
                    if lido and not acao_disco:
                        body["tool_ids"] = []   # ja esta tudo no pedido
                    else:
                        ids = list(body.get("tool_ids") or [])
                        if self.valves.ferramenta_id not in ids:
                            ids.append(self.valves.ferramenta_id)
                        body["tool_ids"] = ids
                        _juntar_instrucao(u0, DICA_DISCO + " Pasta/caminho desta conversa: " + str(p_alvo or alvo.get("falta")))
                    body["messages"] = msgs0
                    return body
            nome_base, base = base_disco
            fonte_disco = bool(base)
            # Numa conversa que ja tem um ficheiro, um pedido de alteracao, uma queixa ("as pecas nao aparecem") ou "da-me o ficheiro
            # completo" trabalham sobre esse ficheiro, nunca com codigo no chat
            if u0 and chat0:
                if not base:
                    nome_base, base = self._base(chat0, msgs0)
                # Ficheiro de codigo ANEXADO a esta mensagem ("poe este site a funcionar" + noticias.html): e esse o ficheiro a
                # alterar (o modelo nao o via: o Open WebUI so lhe passava pedacos, ou nada, e ele respondia "nao recebi ficheiro")
                if tem_anexos and not fonte_disco:
                    n_anx, c_anx = await self._anexo_codigo(body)
                    if c_anx and (not nome_base or n_anx != nome_base or not (Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat0) / nome_base).is_file()):
                        nome_base, base = n_anx, c_anx
                        anexos = anexos or c_anx[:2000]
                        _log(f"anexo usado como ficheiro a alterar: {n_anx} ({len(c_anx)} caracteres)")
            acao = _intencao(txt0, bool(base)) if u0 else ""
            # Imagem junta a um pedido sobre o ficheiro da conversa (uma captura do jogo): o modelo das imagens diz o que se ve e o Qwen4 faz a alteracao.
            # Antes era o modelo pequeno a reescrever o jogo no chat (7 minutos, e mal)
            if u0 and base and nome_base and fotos and nome_base.lower().endswith((".html", ".js", ".css", ".py")) and not PERGUNTA.search(txt0) and not _pede_imagem(msgs0):
                visto = await self._ver_imagens(fotos, txt0, __event_emitter__)
                if visto:
                    acao = acao or "alterar"
                    txt0 += "\n\n[O que se ve na imagem que juntei (captura do ficheiro atual a funcionar):\n" + visto + "]"
                    grande_m = await asyncio.to_thread(self._modelo_real, "ia_local_auto.auto")
                    modelo0 = grande_m if _e_llama(grande_m) else modelo0
                    _log(f"imagem descrita ({len(visto)} caracteres); altera o {modelo0}")
            nome_atual, texto_atual = nome_base, base
            cubo_velho = bool(base and acao == "alterar" and nome_base.lower().endswith(".html") and RUBIK.search(nome_base + " " + base[:3000]) and "motor:cubo3d" not in base)
            if u0 and chat0 and tok0 and nome_atual and texto_atual and VOLTAR.search(txt0):
                velha = await asyncio.to_thread(_ultima_versao, chat0, nome_atual)
                if not velha:
                    self._responder_so(body, f"Nao tenho uma versao anterior guardada de {nome_atual}; o ficheiro ficou como estava.")
                    return body
                await asyncio.to_thread(_guardar_versao, chat0, nome_atual, texto_atual)
                async with httpx.AsyncClient(timeout=120) as c:
                    r = await c.post(f"{CONECTORES}/estado/ficheiro-criar?chat={chat0}", json={"nome": nome_atual, "conteudo": velha}, headers={"Authorization": f"Bearer {tok0}"})
                if r.status_code == 200:
                    await _mostrar_ficheiros(__event_emitter__, chat0)
                    self._responder_so(body, f"Repus a versao anterior de {nome_atual} ({velha.count(chr(10)) + 1} linhas). A que la estava tambem ficou guardada: repete o pedido para voltar a ela.")
                else:
                    self._responder_so(body, f"Nao consegui repor a versao anterior de {nome_atual} (erro {r.status_code}); o ficheiro ficou como estava.")
                return body
            if acao in ("", "criar"):
                base = base if acao == "criar" and PEDE_FMT.search(_sem_caminhos(txt0)) else ""   # converter para outro formato usa o atual
                nome_base = nome_base if base else ""
            if u0 and not acao and nome_atual and nome_atual.lower().endswith((".html", ".js", ".css", ".py")) and (body.get("tools") or body.get("tool_ids")):
                # Segue como conversa com ferramentas: diz-se ja onde esta o ficheiro (gastava 8 passos a procura-lo) e como se altera
                _juntar_instrucao(u0, f"\n\n[Ficheiro desta conversa: {nome_atual}. Se for preciso mexer-lhe: pc_ler (basta o nome) para o ler, ficheiros_editar para trocar so as zonas erradas, "
                                      "ficheiros_experimentar para o ver a funcionar. Nunca o reescrevas inteiro com pc_escrever." +
                                      (" " + RECEITA_CUBO.strip() if RUBIK.search(nome_atual + " " + txt0) else "") + "]")
            _log(f"pedido: acao={acao or 'conversa'} modelo={modelo0} base={nome_base or '-'} ({len(base)} caracteres)")
            if not acao and u0 and nome_atual and re.search(r"\b(onde|investig\w*|explica\w*|ficheiro|c[oó]digo|fun[cç]\w+|bot[aãoõ]\w*|jogo|p[aá]gina|site|controlo|porque)\b", txt0, re.IGNORECASE):
                # Pergunta sobre o ficheiro da conversa: o modelo recebe as zonas relacionadas (antes respondia sem o ver)
                zonas = await asyncio.to_thread(_excertos, texto_atual, re.findall(r"[\wÀ-ÿ-]{4,}", txt0), 24000)
                if zonas:
                    u0["content"] = _texto(u0) + f"\n\n[Zonas do ficheiro {nome_atual} relacionadas com a pergunta. Responde em texto, sem copiar codigo.]\n" + zonas
            if (self.valves.guardar_codigo_longo and acao and chat0 and tok0 and (anexos or base or not tem_anexos)
                    and modelo0 and not modelo0.startswith(("IA Local", "ia_local"))):
                if automatico and _e_llama(modelo0):
                    await self._liberar_ollama()
                if __event_emitter__:
                    await __event_emitter__({"type": "status", "data": {"description": "A gerar o ficheiro completo (pode demorar alguns minutos)...", "done": False}})
                # Formato: o do ficheiro que ja existe na conversa; senao o que o utilizador pediu (Excel, Word, CSV, Python...); senao HTML
                # Formato: o que o utilizador pede AGORA, se o disser ("em PDF", "orcamento.xlsx"); senao o do ficheiro que ja existe
                # na conversa; senao o que pediu antes; senao HTML. Pedir outro formato cria um ficheiro novo (o atual serve de base).
                fmt_msg = _formato(txt0)
                explicito = fmt_msg != "html" and (PEDE_FMT.search(_sem_caminhos(txt0)) or fmt_msg != "py" or re.search(r"python|\.py\b", txt0, re.IGNORECASE))
                ext_base = Path(nome_base).suffix.lstrip(".").lower() if nome_base else ""
                if explicito and fmt_msg != ext_base:
                    ext_pedido, nome_base = fmt_msg, ""
                else:
                    ext_pedido = ext_base or fmt_msg
                if ext_pedido == "html" and not nome_base:
                    ext_pedido = _formato(" ".join(_texto(mm) for mm in msgs0 if mm.get("role") == "user"))
                self.editado = False
                self.ultimo_incompleto, self.formato_problema, self.duplicados_removidos = False, "", []
                codigo = None
                if acao in ("completo", "validar") and base and nome_base and ext_pedido == ext_base and ext_pedido not in ("xlsx", "docx", "pptx", "pdf"):
                    # O ficheiro ja existe: entrega-se (e verifica-se) esse mesmo, em vez de o escrever outra vez
                    codigo = base
                    if not _completo(base):
                        codigo = await self._continuar(modelo0, base, ext_pedido, txt0)
                        self.ultimo_incompleto = not _completo(codigo)
                elif cubo_velho and nome_base and ext_pedido == "html":
                    _log("cubo de Rubik sem o motor: escreve-se o jogo de novo com ele")
                    base = ""   # a logica antiga so atrapalhava; a versao anterior fica guardada
                # Ficheiro que ja existe e o mesmo formato: altera so o necessario; senao (ou se falhar) escreve o ficheiro inteiro
                elif base and nome_base and ext_pedido in ("html", "js", "py", "css", "json", "md", "txt", "kt", "java", "ps1", "sh", "sql") \
                        and not re.search(r"\b(do zero|de raiz|reescreve tudo|novo ficheiro|outra vez de raiz)\b", txt0, re.IGNORECASE):
                    base_limpa = _so_documento(base) if ext_pedido == "html" and len(base) <= GRANDE else base
                    codigo = await self._editar(modelo0, base_limpa, txt0, ext_pedido, __event_emitter__, _pedidos_antes(conversa))
                if codigo is None and len(base) > GRANDE and nome_base:
                    # Nunca se reescreve um ficheiro grande de cor: ficava cortado e perdia-se o que ja funcionava
                    self._responder_so(body, f"Nao consegui aplicar esta alteracao ao ficheiro {nome_base} ({base.count(chr(10)) + 1} linhas) sem o estragar, por isso deixei-o "
                                             "como estava. Pede uma alteracao de cada vez e diz o nome do botao, da funcao ou do ecra onde a queres.")
                    if __event_emitter__:
                        await __event_emitter__({"type": "status", "data": {"description": "Ficheiro nao alterado", "done": True}})
                    return body
                if codigo is None:
                    anterior = base if nome_base and ext_pedido == ext_base else ""
                    codigo = _com_motor(await self._gerar(modelo0, msgs0, anexos, _sem_motor(base), ext_pedido, _pedidos_antes(conversa)))
                    if anterior and acao == "alterar" and len(codigo) < len(anterior) * 0.5 and _completo(anterior):
                        # A reescrita perdeu mais de metade do ficheiro: entrega-se com outro nome e o bom fica intacto
                        _log(f"reescrita muito mais pequena ({len(codigo)} de {len(anterior)} caracteres): gravada a parte")
                        nome_base = f"{Path(nome_base).stem}-versao-{time.strftime('%H%M')}.{ext_pedido}"
                codigo = await self._rever(modelo0, codigo, ext_pedido, __event_emitter__)
                if ext_pedido == "pptx":
                    codigo = _acertar_diapositivos(codigo, txt0)
                # Excel/JSON vem muitas vezes numa so linha (JSON minificado): conta o tamanho, nao as linhas
                curto = len(codigo.strip()) < 20 if ext_pedido in ("xlsx", "csv", "json") else codigo.count("\n") + 1 < 8
                _log(f"ficheiro: chat={chat0} formato={ext_pedido} linhas={codigo.count(chr(10)) + 1} caracteres={len(codigo)} "
                     f"editado={self.editado} problema_formato={self.formato_problema!r}" + (" -> CURTO, nao gravado" if curto else ""))
                if not curto:
                    m = re.search(r"<title>\s*([^<]{2,60}?)\s*</title>", codigo, re.IGNORECASE) or \
                        (re.search(r"^#\s+(.{2,60}?)\s*$", codigo, re.MULTILINE) if ext_pedido in ("pptx", "docx", "pdf", "md") else None)
                    if m:
                        base_nome = _slug(m.group(1)) or "ficheiro"
                    else:
                        pal = [w for w in re.findall(r"[a-zà-ú0-9]+", txt0.lower()) if len(w) > 3 and w not in PARADAS]
                        base_nome = _slug("-".join(pal[:3])) or "ficheiro"
                    ext = ext_pedido
                    mexp = FICH_EXT.search(_sem_caminhos(txt0))
                    nome = (mexp.group(0) if mexp and mexp.group(1).lower() == ext else None) or nome_base or f"{base_nome}.{ext}"
                    n_img = len(re.findall(r"^\s*(?:imagem|image|img|foto)\s*:|^\s*!\[", codigo, re.IGNORECASE | re.MULTILINE))
                    if n_img and __event_emitter__ and ext in ("pptx", "docx", "pdf"):
                        await __event_emitter__({"type": "status", "data": {"description": f"A gerar {min(n_img, 8)} imagem(ns) no portatil para o ficheiro (cerca de 15 s cada)...", "done": False}})
                    perdidas = _perdidas(base, codigo) if base and nome == nome_atual and ext in ("html", "js", "py", "kt", "java") else []
                    if texto_atual and nome == nome_atual and texto_atual != codigo:
                        await asyncio.to_thread(_guardar_versao, chat0, nome, texto_atual)
                    async with httpx.AsyncClient(timeout=1200) as c:
                        r = await c.post(f"{CONECTORES}/estado/ficheiro-criar?chat={chat0}", json={"nome": nome, "conteudo": codigo},
                                         headers={"Authorization": f"Bearer {tok0}"})
                    info_f = {}
                    try:
                        info_f = (r.json() or {}).get("info") or {}
                    except Exception:
                        pass
                    _log(f"ficheiro-criar {nome}: HTTP {r.status_code} {'' if r.status_code == 200 else r.text[:200]}")
                    if r.status_code == 200:
                        if __event_emitter__:
                            await __event_emitter__({"type": "status", "data": {"description": "Ficheiro gravado", "done": True}})
                        await _mostrar_ficheiros(__event_emitter__, chat0)
                        # O modelo ve SO esta frase (sem o historico nem os pedidos anteriores): assim nao volta a escrever o codigo no chat
                        tipo = f" ({NOMES_FMT[ext]}, como pediste)" if ext in NOMES_FMT and ext != "html" else ""
                        if ext == "pptx" and info_f.get("diapositivos"):
                            tamanho = f" ({info_f['diapositivos']} diapositivos)"
                        elif ext in ("xlsx", "docx", "pdf"):
                            tamanho = ""
                        else:
                            tamanho = f" ({codigo.count(chr(10)) + 1} linhas)"
                        verbo = "Aqui tens o ficheiro completo" if acao in ("completo", "validar") and base else "Criei o ficheiro"
                        frase = f"{verbo}: {nome}{tipo}{tamanho}. Abre-o na fonte indicada por baixo desta resposta (no telemovel: ecra Portatil > Ficheiros criados pela IA)." + (" Atencao: o ficheiro pode estar incompleto; escreve 'continua' para o completar." if self.ultimo_incompleto else "")
                        if self.editado:
                            frase += " Alterei so as partes necessarias (o resto do ficheiro ficou igual)."
                        if perdidas and not re.search(r"\b(remov\w*|apag\w*|retir\w*|elimin\w*|tira\w*|simplific\w*)\b", txt0, re.IGNORECASE):
                            frase += (f" Atencao: {len(perdidas)} funcao(oes) da versao anterior ja nao existem nesta: " + ", ".join(perdidas[:8]) +
                                      ". Se fazem falta, escreve 'volta a versao anterior'.")
                        if self.duplicados_removidos:
                            frase += " Removi codigo repetido: " + ", ".join(self.duplicados_removidos[:6]) + "."
                        if self.formato_problema:
                            frase += f" Atencao: o conteudo pode nao estar bem no formato {NOMES_FMT.get(ext, ext)} ({self.formato_problema})."
                        if self.ultima_verificacao is None:
                            frase += " (Nao consegui verificar o codigo automaticamente: falta o Node.js no portatil.)" if ext in ("html", "js") else ""
                        elif self.ultima_verificacao:
                            frase += " Atencao, o verificador automatico ainda encontrou: " + "; ".join(self.ultima_verificacao[:4]) + ". Escreve 'corrige' para tentar de novo."
                        elif ext in ("html", "js") and len(codigo) > GRANDE * 3:
                            frase += " A sintaxe do JavaScript foi verificada e nao tem erros (nao testei a pagina a funcionar)."
                        elif ext in ("html", "js"):
                            frase += " Verificado automaticamente: sem erros de JavaScript nem botoes sem codigo." + (f" (corrigi {self.ultimas_correcoes} problema(s) encontrados pelo verificador)" if self.ultimas_correcoes else "")
                        material = _alteracoes(_sem_motor(base), _sem_motor(codigo))
                        factos = ""
                        if info_f:
                            if "diapositivos" in info_f:
                                factos += f"{info_f['diapositivos']} diapositivos. "
                            if info_f.get("imagens_pedidas"):
                                factos += f"Imagens geradas e colocadas: {info_f.get('imagens', 0)} de {info_f['imagens_pedidas']}. "
                                if info_f.get("imagens_falhadas"):
                                    frase += f" Atencao: {info_f['imagens_falhadas']} imagem(ns) nao foram geradas (o ComfyUI estava desligado ou falhou)."
                            elif ext in ("pptx", "docx", "pdf"):
                                factos += "O ficheiro NAO tem imagens. "
                            if ext == "pptx":
                                factos += "Design automatico: fundo creme, barra de titulo azul-escura com linha dourada, rodape com o titulo e numero do diapositivo. "
                        if factos:
                            material = "FACTOS DO FICHEIRO CRIADO (verdade absoluta): " + factos + "\n\n" + material
                        if acao in ("completo", "validar") and base and codigo == base:
                            self._responder_so(body, frase)
                            return body
                        body["messages"] = [
                            {"role": "system", "content": (
                                "Escreve em portugues de Portugal a resposta final ao utilizador, so em texto (NUNCA codigo nem blocos de codigo). "
                                "Comeca exatamente com esta frase: \"" + frase + "\" "
                                "Depois escreve 'O que foi feito:' e uma lista de 3 a 6 pontos curtos e concretos sobre o que foi corrigido, alterado ou criado "
                                "(com base no pedido do utilizador e no material abaixo). Descreve SO o que esta no material e nos factos: nao inventes "
                                "imagens, cores, legendas, rodapes ou funcionalidades que la nao estejam; se o pedido pediu algo que os factos mostram que "
                                "nao foi feito, diz claramente que nao foi feito. No fim, uma linha com o que ele deve testar primeiro.")},
                            {"role": "user", "content": "PEDIDO DO UTILIZADOR:\n" + txt0[:2000] + "\n\nMATERIAL (" + ("alteracoes face a versao anterior" if base else "resumo do ficheiro criado") + "):\n" + material}]
                        self._resposta_curta(body)
                        return body
                if __event_emitter__:
                    await __event_emitter__({"type": "status", "data": {"description": "Nao consegui gravar o ficheiro", "done": True}})
        except Exception as e:
            _log(f"ERRO ao gerar o ficheiro: {type(e).__name__}: {str(e)[:300]}")
            try:
                if __event_emitter__:
                    await __event_emitter__({"type": "status", "data": {"description": f"Nao consegui gerar o ficheiro em segundo plano ({type(e).__name__}: {str(e)[:120]})", "done": True}})
            except Exception:
                pass
        # Pergunta sobre um ficheiro de codigo anexado ("o que faz este ficheiro?"): poe o conteudo na mensagem, inteiro,
        # em vez de depender dos pedacos que o Open WebUI escolhe (que no Qwen4 nao chegavam)
        try:
            if body.get("files") or (body.get("metadata") or {}).get("files"):
                n_anx, c_anx = await self._anexo_codigo(body)
                msgs = body.get("messages") or []
                ultima = next((m for m in reversed(msgs) if m.get("role") == "user"), None)
                if c_anx and len(c_anx) > GRANDE and ultima is not None:
                    c_anx = await asyncio.to_thread(_excertos, c_anx, re.findall(r"[\wÀ-ÿ-]{4,}", _pedido_limpo(_texto(ultima))), GRANDE) or c_anx[:GRANDE]
                if c_anx and ultima is not None:
                    ultima["content"] = _texto(ultima) + f"\n\nFICHEIRO ANEXADO ({n_anx}):\n```\n{c_anx[:90000]}\n```"
                    body["files"] = [f for f in (body.get("files") or []) if not str((f.get("file") or {}).get("meta", {}).get("name", f.get("name", ""))).lower().endswith(Path(n_anx).suffix)]
                    if _e_llama(str(body.get("model") or "")):
                        body["messages"], _ = await asyncio.to_thread(_caber, msgs, _orcamento(body, await asyncio.to_thread(_ctx_llama)), _contador_llama(), _chat_id(body))
                    _log(f"anexo posto na mensagem: {n_anx} ({len(c_anx)} caracteres)")
        except Exception as e:
            _log(f"anexo: {type(e).__name__}: {e}")
        try:
            msgs = body.get("messages") or []
            ultima = next((m for m in reversed(msgs) if m.get("role") == "user"), None)
            if ultima and CRIAR.search(_pedido_limpo(_texto(ultima))):
                _juntar_instrucao(ultima, INSTRUCAO)
                body["messages"] = msgs
                # Sem ferramentas neste pedido: o modelo escreve o ficheiro e o filtro grava-o (mais fiavel e muito mais rapido,
                # porque as descricoes das ferramentas somavam milhares de tokens a cada pedido)
                body["tool_ids"] = []
        except Exception:
            pass
        return body

    async def _gravar_bloco(self, info: dict, lang: str, codigo: str, completo: bool, emitter=None) -> str:
        """Grava um bloco de codigo que o modelo escreveu na resposta e devolve o texto que aparece no lugar dele."""
        chat, tok, modelo = info.get("chat") or "", _token(), info.get("modelo") or ""
        ext = EXT.get(lang, "txt")
        inteiro = bool(re.search(r"<html[\s>]|<!doctype html", codigo[:600], re.IGNORECASE))
        if ext == "txt" and inteiro:
            ext = "html"
        try:
            if not chat or not tok:
                raise RuntimeError("sem conversa ou sem ligacao aos conectores")
            if ext == "html" and inteiro:
                if not completo or not _completo(codigo):
                    if emitter:
                        await emitter({"type": "status", "data": {"description": "A completar o ficheiro...", "done": False}})
                    codigo = await self._continuar(modelo, codigo, ext, info.get("pedido") or "")
                codigo = await self._rever(modelo, _so_documento(codigo), ext, emitter)
            nome_atual, texto_atual = self._base(chat, [])
            m = re.search(r"<title>\s*([^<]{2,60}?)\s*</title>", codigo, re.IGNORECASE)
            if inteiro and nome_atual.endswith("." + ext) and len(codigo) >= len(texto_atual) * 0.6:
                nome = nome_atual   # versao nova do ficheiro desta conversa (a anterior fica guardada em .anterior)
            elif m:
                nome = f"{_slug(m.group(1)) or 'ficheiro'}.{ext}"
                if nome == nome_atual:   # bem mais pequeno do que o atual: nunca o substitui
                    nome = f"{Path(nome).stem}-{time.strftime('%H%M%S')}.{ext}"
            else:
                info["n"] = info.get("n", 0) + 1
                nome = f"codigo-{time.strftime('%H%M%S')}-{info['n']}.{ext}"
            async with httpx.AsyncClient(timeout=120) as c:
                r = await c.post(f"{CONECTORES}/estado/ficheiro-criar?chat={chat}", json={"nome": nome, "conteudo": codigo}, headers={"Authorization": f"Bearer {tok}"})
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:150]}")
            _log(f"codigo da resposta gravado: {nome} ({codigo.count(chr(10)) + 1} linhas)")
            await _mostrar_ficheiros(emitter, chat)
            if emitter:
                await emitter({"type": "status", "data": {"description": "Ficheiro gravado", "done": True}})
            resto = "" if not (ext == "html" and inteiro) or _completo(codigo) else " Ficou incompleto: escreve 'continua' para o acabar."
            return f"\n\U0001F4C4 **{nome}** gravado ({codigo.count(chr(10)) + 1} linhas).{resto}\n"
        except Exception as e:
            _log(f"ERRO ao gravar o codigo da resposta: {type(e).__name__}: {str(e)[:200]}")
            return "\n\u26A0\uFE0F Nao consegui gravar o ficheiro no portatil (os Conectores estao ligados?). Pede outra vez: \"da-me o ficheiro completo\".\n"

    async def stream(self, event: dict, __metadata__: dict | None = None, __event_emitter__=None, __request__=None) -> dict:
        """Cada bocado da resposta, antes de chegar ao ecra (chat web e telemovel). O codigo nunca passa linha a linha: fica
        retido, e gravado como ficheiro inteiro e no lugar dele aparece so o nome do ficheiro."""
        await self._fila_seguir(event, __metadata__, __request__, __event_emitter__)
        try:
            if not self.valves.guardar_codigo_longo or not isinstance(event, dict) or __request__ is None or "ia_local_media" in str(event.get("model") or ""):
                return event
            escolhas = event.get("choices") or []
            if not escolhas:
                return event
            info = getattr(__request__.state, "ia_local", None)
            if info is None:
                return event   # pedidos internos (titulos, sugestoes) ou de imagem
            if (__metadata__ or {}).get("chat_id"):
                info["chat"] = str(__metadata__["chat_id"])
            st = info.get("st")
            if st is None:
                st = info["st"] = {"txt": _SemCodigo(self.valves.linhas_minimas), "rac": _Raciocinio(), "pensa": False}
            e = escolhas[0]
            delta = e.get("delta")
            if not isinstance(delta, dict):
                return event
            fim = bool(e.get("finish_reason"))
            for k in ("reasoning_content", "reasoning"):
                if isinstance(delta.get(k), str) and delta[k]:
                    delta[k] = st["rac"].alimentar(delta[k])
            saida = ""
            pecas = re.split(r"(</?think>)", delta.get("content") or "") if isinstance(delta.get("content"), str) else [""]
            for i, p in enumerate(pecas):
                if p in ("<think>", "</think>"):
                    if p == "</think>":
                        saida += st["rac"].alimentar("", True) if not st["rac"].cheio else ""
                    st["pensa"] = p == "<think>"
                    st["rac"] = _Raciocinio() if st["pensa"] else st["rac"]
                    saida += p
                    continue
                ultimo = fim and i == len(pecas) - 1
                if st["pensa"]:
                    saida += st["rac"].alimentar(p, ultimo)
                    continue
                for x in st["txt"].alimentar(p, ultimo):
                    if x[0] == "texto":
                        saida += x[1]
                    elif x[0] == "linhas":
                        if __event_emitter__:
                            await __event_emitter__({"type": "status", "data": {"description": f"A escrever o ficheiro... {x[1]} linhas", "done": False}})
                    else:
                        saida += await self._gravar_bloco(info, x[1], x[2], x[3], __event_emitter__)
            if saida or isinstance(delta.get("content"), str):
                delta["content"] = saida
            if fim:
                info["st"] = None   # a seguir a uma ferramenta comeca outra resposta no mesmo pedido
        except Exception as ex:
            _log(f"ERRO no stream: {type(ex).__name__}: {str(ex)[:200]}")
        return event

    def _guardar_codigo(self, body: dict) -> dict:
        """Rede de seguranca: se a IA mesmo assim despejou um ficheiro inteiro no chat, grava-o e troca-o por um aviso."""
        if not self.valves.guardar_codigo_longo:
            return body
        try:
            msgs = body.get("messages") or []
            if not msgs or msgs[-1].get("role") != "assistant":
                return body
            # Garantia: qualquer bloco de codigo longo na resposta vira ficheiro (nunca linha a linha no chat),
            # mesmo que o pedido nao tenha dito "ficheiro" nem "criar".
            texto = _texto(msgs[-1])
            blocos = [b for b in BLOCO.finditer(texto) if b.group(2).count("\n") + 1 >= self.valves.linhas_minimas]
            chat = _chat_id(body)
            token = _token()
            d = Path.home() / "IA-Local-ficheiros" / _pasta_chat(chat)
            recente = d.is_dir() and any(f.is_file() and not f.name.startswith("_") and time.time() - f.stat().st_mtime < 1800 for f in d.iterdir())
            if not blocos and not recente and re.search(r"(j[aá] (foi )?criad|est[aá] criad|aba .?ficheiros)", texto, re.IGNORECASE):
                msgs[-1]["content"] = texto + "\n\n\u26A0\uFE0F Nao foi gravado nenhum ficheiro (a resposta nao trouxe o codigo). Pede outra vez: \"escreve o ficheiro completo\"."
                body["messages"] = msgs
                return body
            if not blocos:
                return body
            b = max(blocos, key=lambda x: len(x.group(2)))
            lang = (b.group(1) or "").lower()
            ext = EXT.get(lang, "txt")
            codigo = b.group(2)
            m = re.search(r"<title>\s*([^<]{2,60}?)\s*</title>", codigo, re.IGNORECASE)
            base = re.sub(r"[^a-z0-9]+", "-", (m.group(1) if m else "ficheiro").lower()).strip("-") or "ficheiro"
            nome = f"{base}.{ext}"
            req = urllib.request.Request(
                f"{CONECTORES}/estado/ficheiro-criar?chat={chat}",
                data=json.dumps({"nome": nome, "conteudo": codigo}).encode("utf-8"),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method="POST",
            )
            gravado = False
            if chat and token:
                try:
                    with urllib.request.urlopen(req, timeout=20) as r:
                        gravado = r.status == 200
                except Exception:
                    gravado = False
            if gravado:
                aviso = f"Ficheiro **{nome}** criado no portatil ({codigo.count(chr(10)) + 1} linhas). Abre-o na aba Ficheiros (app) ou no Painel IA Local."
            else:
                # Nao mostrar o codigo no chat mesmo quando nao foi possivel gravar: pede-se o ficheiro outra vez
                aviso = "\u26A0\uFE0F Nao consegui gravar o ficheiro. Pede outra vez: \"escreve o ficheiro completo\"."
            novo = texto[: b.start()] + aviso + texto[b.end():]
            msgs[-1]["content"] = novo
            body["messages"] = msgs
        except Exception:
            pass
        return body

    def _registar_uso(self, body: dict) -> None:
        """Guarda a velocidade deste pedido para o Monitor (/estado/monitor). O qwen4-gsq e lido do registo do llama.cpp."""
        try:
            msgs = body.get("messages") or []
            if not msgs or msgs[-1].get("role") != "assistant":
                return
            modelo = str(body.get("model") or msgs[-1].get("model") or "")
            u = msgs[-1].get("usage") or {}
            if not u or _e_llama(modelo):
                return
            r = {"modelo": modelo.split(":latest")[0]}
            if u.get("eval_count") is not None:
                ed, pd = (u.get("eval_duration") or 0) / 1e9, (u.get("prompt_eval_duration") or 0) / 1e9
                r.update(saida=int(u["eval_count"]), prompt=int(u.get("prompt_eval_count") or 0),
                         gen_tps=round(u["eval_count"] / ed, 1) if ed else 0,
                         prompt_tps=round((u.get("prompt_eval_count") or 0) / pd, 1) if pd else 0,
                         ttft_ms=round(((u.get("load_duration") or 0) + (u.get("prompt_eval_duration") or 0)) / 1e6),
                         dur_s=round((u.get("total_duration") or 0) / 1e9, 1))
            elif u.get("completion_tokens") is not None:
                r.update(saida=int(u["completion_tokens"]), prompt=int(u.get("prompt_tokens") or 0), gen_tps=0, prompt_tps=0, ttft_ms=0, dur_s=0)
            else:
                return
            tok = _token()
            if not tok:
                return
            req = urllib.request.Request(f"{CONECTORES}/estado/pedido-registar", data=json.dumps(r).encode("utf-8"),
                                         headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass

    async def _contexto_projetos(self, body: dict, emissor=None) -> None:
        """Se a mensagem fala de uma das apps do Rui (Cockpit, SolarCharge, Kiko...), junta os excertos de codigo mais
        relacionados (indice dos repositorios do GitHub no portatil), para o modelo responder sem colares nada."""
        if not self.valves.contexto_projetos:
            return
        msgs = body.get("messages") or []
        if not msgs or msgs[-1].get("role") != "user":
            return
        pergunta = _sem_web(_texto(msgs[-1]))
        tok = _token()
        if not tok or not pergunta.strip() or len(pergunta) > 3000:
            return
        async with httpx.AsyncClient(timeout=40) as c:
            r = await c.get(f"{CONECTORES}/estado/projetos-contexto", params={"q": pergunta[:2000]}, headers={"Authorization": f"Bearer {tok}"})
        if r.status_code != 200:
            return
        info = r.json()
        projetos, excertos = info.get("projetos") or [], (info.get("excertos") or "").strip()
        if not projetos or not excertos or excertos.startswith("Nao ha ficheiros"):
            return
        _log(f"contexto dos projetos: {', '.join(projetos)} ({len(excertos)} caracteres)")
        if emissor:
            await emissor({"type": "status", "data": {"description": f"Codigo do projeto {', '.join(projetos)} consultado", "done": True}})
        ctx = (f"[Codigo do projeto {', '.join(projetos)} (excertos mais relacionados com o pedido, tirados dos ficheiros do portatil). "
               "Usa-os para responder; diz em que ficheiro esta cada coisa. Se precisares de outro ficheiro, diz qual.]\n\n" + excertos)
        m = msgs[-1]
        if isinstance(m.get("content"), list):
            m["content"] = list(m["content"]) + [{"type": "text", "text": "\n\n" + ctx}]
        else:
            m["content"] = f"{m.get('content') or ''}\n\n{ctx}"

    async def _pesquisa_web(self, body: dict, emissor=None) -> None:
        """Pesquisa na web feita aqui (DuckDuckGo, sem chave): o Open WebUI 0.14 so pesquisa sozinho com chamadas de
        ferramentas 'legacy', e o Automatico e o Qwen4 nao as usam, por isso o botao Pesquisa web nao fazia nada e o modelo
        respondia 'nao tenho acesso a internet'. Junta os resultados (e o texto das 2 primeiras paginas) a pergunta."""
        feats = body.get("features") if isinstance(body.get("features"), dict) else {}
        msgs = body.get("messages") or []
        if not msgs or msgs[-1].get("role") != "user":
            return
        pergunta = _texto(msgs[-1])
        if not (feats.get("web_search") or (self.valves.pesquisa_quando_pedida and _quer_web(pergunta))):
            return
        if feats.get("web_search"):
            feats["web_search"] = False   # o Open WebUI ja nao precisa de pesquisar
            body["features"] = feats
        consulta = PEDE_WEB_2.sub(" ", PEDE_WEB.sub(" ", pergunta))
        consulta = re.sub(r"^\W*(sobre|por|acerca de|informa[cç][aã]o sobre|o que h[aá] sobre)\b", "", consulta.strip(), flags=re.IGNORECASE)
        consulta = re.sub(r"^\W+|\b(responde|numa frase|em portugu[eê]s|por favor)\b.*$", "", consulta.strip(), flags=re.IGNORECASE).strip(" :.?!") or pergunta
        consulta = consulta[:200]
        if emissor:
            await emissor({"type": "status", "data": {"description": f"A pesquisar na web: {consulta[:80]}", "done": False}})
        t0 = time.time()
        res = await asyncio.to_thread(_ddg, consulta, 6)
        paginas = await asyncio.gather(*[asyncio.to_thread(_ler_pagina, r["url"]) for r in res[:2]], return_exceptions=True)
        _log(f"pesquisa web: '{consulta[:80]}' -> {len(res)} resultados em {time.time() - t0:.1f} s")
        if emissor:
            await emissor({"type": "status", "data": {"description": f"Pesquisa na web: {len(res)} resultados" if res else "A pesquisa na web nao devolveu resultados", "done": True}})
            for r in res:
                try:
                    await emissor({"type": "source", "data": {"source": {"name": r["titulo"] or r["url"], "url": r["url"]},
                                                              "document": [r["resumo"] or r["titulo"]], "metadata": [{"source": r["url"], "name": r["titulo"]}]}})
                except Exception:
                    pass
        if not res:
            ctx = ("[Pesquisa na web feita agora: nao houve resultados (sem internet ou o motor de pesquisa nao respondeu). "
                   "Responde com o que sabes e diz numa frase que a pesquisa nao devolveu resultados.]")
        else:
            blocos = []
            for i, r in enumerate(res, 1):
                b = f"[{i}] {r['titulo']}\n{r['url']}\n{r['resumo']}"
                if i <= 2 and isinstance(paginas[i - 1], str) and paginas[i - 1]:
                    b += "\nTexto da pagina: " + paginas[i - 1]
                blocos.append(b)
            ctx = (f"[Resultados de uma pesquisa na web feita agora ({time.strftime('%d/%m/%Y')}). Tens acesso a internet atraves destes "
                   "resultados: NAO digas que nao tens acesso a internet. Responde com base neles, em portugues de Portugal, e cita as "
                   "fontes com [1], [2]... Se nao chegarem para responder, diz o que falta.]\n\n" + "\n\n".join(blocos))
        m = msgs[-1]
        if isinstance(m.get("content"), list):
            m["content"] = list(m["content"]) + [{"type": "text", "text": "\n\n" + ctx}]
        else:
            m["content"] = f"{m.get('content') or ''}\n\n{ctx}"

    async def outlet(self, body: dict, __user__: dict | None = None, __event_emitter__=None) -> dict:
        self._registar_uso(body)
        body = self._guardar_codigo(body)
        try:
            await _mostrar_ficheiros(__event_emitter__, _chat_id(body))
        except Exception:
            pass
        try:
            # "Aba Ficheiros": se acabou de ser criado um ficheiro nesta conversa, a resposta traz o link da pagina dos ficheiros
            chat = _chat_id(body)
            msgs = body.get("messages") or []
            if chat and msgs and msgs[-1].get("role") == "assistant" and "/f/web-" not in _texto(msgs[-1]):
                pasta = _pasta_chat(chat)
                d = Path.home() / "IA-Local-ficheiros" / pasta
                if d.is_dir() and any(f.is_file() and not f.name.startswith("_") and time.time() - f.stat().st_mtime < 1800 for f in d.iterdir()):
                    loc = CONECTORES.replace('127.0.0.1', 'localhost')
                    tok = _token()
                    aba = f" \u00b7 [Todos os ficheiros gerados]({loc}/estado/aba-ficheiros?k={tok})" if tok else ""
                    if tok:
                        aba += f" \u00b7 [Ver e anular alteracoes]({loc}/estado/alteracoes?c={pasta}&k={tok})"
                    msgs[-1]["content"] = _texto(msgs[-1]) + f"\n\n\U0001F4C1 [Abrir os ficheiros desta conversa]({loc}/f/{pasta}/){aba}"
                    body["messages"] = msgs
        except Exception:
            pass
        return body
