"""
title: IA Local - Imagens e Videos
author: IA Local
description: Dois modelos novos no seletor do chat: "Imagem (ComfyUI)" e "Video (Wan 2.2)". Escreve o que queres e o resultado aparece na conversa. Com uma imagem junta, o Video anima-a (desenhos, bonecos, animais, objetos e paisagens).
version: 4.6
"""
import base64
import io
import json
import os
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

import httpx

COMFY = "http://127.0.0.1:8188"
OLLAMA = "http://127.0.0.1:11434"
LLAMA = "http://127.0.0.1:8081"
FORMATOS = {"quadrado": (1024, 1024), "retrato": (832, 1216), "paisagem": (1216, 832)}


_ANEXOS = re.compile(r"<attached_files>.*?</attached_files>", re.S)


def _texto(msg) -> str:
    c = msg.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return _ANEXOS.sub("", str(c)).strip()


_AMERICANO = re.compile(r"\b(futebol americano|american football|r[aâ]guebi|rugby|nfl|super ?bowl)\b", re.IGNORECASE)


def _desporto(en: str, pedido: str, cena: bool = True) -> str:
    """Futebol e futebol: em ingles "football" faz os modelos desenharem futebol americano (capacetes e bola oval)."""
    if _AMERICANO.search(pedido) or "association football" in en or not re.search(r"\b(football\w*|soccer|futebol\w*)\b", en, re.IGNORECASE):
        return en
    en = re.sub(r"\bfootball(?=\s+(?:is|on|in|at|near|under|with|and|flying|rolling)\b|\s*[,.;]|\s*$)(?<=\b(?:a|A|e|r|s|h|k|t|n|d) football)", "soccer ball", en)
    en = re.sub(r"\b(american )?football(er)?(s?)\b", lambda m: "soccer" + (" player" if m[2] else " ball" if m[3] else "") + (m[3] or ""), en, flags=re.IGNORECASE)
    if cena and re.search(r"\b(players?|characters?|figures?|team|match|tournament|kick\w*|ball|pitch|field)\b", en, re.IGNORECASE):
        en = en.rstrip(" .") + ". European style, association football: round black and white ball, players in light jerseys, shorts and long socks, bare heads"
    return en


def _perguntar(sistema: str, pedido: str, maximo: int = 200, temp: float = 0.2) -> str:
    """Pergunta curta a um modelo de texto: o Qwen4 se ja estiver a correr (melhor portugues e nao carrega nada na placa);
    senao o modelo mais pequeno do Ollama. Devolve '' se nenhum responder."""
    msgs = [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]
    for tentativa in (0, 1):
        try:
            if httpx.get(f"{LLAMA}/health", timeout=3).status_code != 200:
                break
            r = httpx.post(f"{LLAMA}/v1/chat/completions", timeout=90, json={
                "model": "qwen4-q4", "messages": msgs, "max_tokens": maximo, "temperature": temp, "stream": False,
                "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none"})
            t = (r.json()["choices"][0]["message"].get("content") or "").strip()
            if t:
                return t
        except Exception:
            pass
        if tentativa == 0:   # o Basalt recusa pedidos com pouca RAM livre ("RAM low"): o ComfyUI larga a que tem guardada e tenta-se outra vez
            _libertar_comfy()
            time.sleep(4)
    try:
        modelos = [m for m in httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", []) if "embed" not in m["name"].lower()]
        if not modelos:
            return ""
        for tentativa in (0, 1):   # com a placa ainda a largar a imagem anterior, o Ollama responde 500 da primeira vez
            r = httpx.post(f"{OLLAMA}/api/chat", timeout=120, json={
                "model": min(modelos, key=lambda m: m.get("size", 1 << 60))["name"], "stream": False, "think": False, "keep_alive": 0,
                "options": {"num_predict": maximo, "temperature": temp}, "messages": msgs})
            if r.status_code == 200 or tentativa:
                return (r.json().get("message", {}).get("content") or "").strip()
            _libertar_comfy()
            time.sleep(5)
    except Exception:
        return ""


# ---------------------------------------------------------------------------------------------
# Texto dentro das imagens. Os modelos de imagem desenham as letras "de cabeca": saem trocadas e em ingles. Por isso o
# desenho e gerado SEM letras e o texto, em portugues e com acentos, e escrito por cima pelo programa: sai sempre certo.
# ---------------------------------------------------------------------------------------------
_ASPAS = re.compile(r"[\"\u201c\u201d\u201e\u00ab\u00bb]\s*([^\"\u201c\u201d\u201e\u00ab\u00bb\n]{1,120}?)\s*[\"\u201c\u201d\u201e\u00ab\u00bb]")
_COM_TEXTO = re.compile(r"\b(cartaz\w*|p[oó]ster\w*|poster\w*|convite\w*|flyer\w*|panfleto\w*|folheto\w*|capa|banner\w*|an[uú]ncio\w*|diploma\w*|certificado\w*|postal|"
                        r"t[ií]tulo|texto|letras|legenda|frase|palavras?|escrit[oa]|a dizer|que diga|escreve\w*|escrever)\b", re.IGNORECASE)
_NOME_TEXTO = r"(textos?|letras?|palavras?|t[ií]tulos?|legendas?|frases?|escritos?)"
_SEM_TEXTO = re.compile(r"\bsem\s+((o|a|os|as|esse|essa|este|esta|esses|essas|aquele|aquela|qualquer|nenhum|nenhuma|mais|tanto|ter)\s+)*" + _NOME_TEXTO + r"\b|\bsem\s+(ter\s+)?nada\s+escrito\b|"
                        r"\bn[aã]o\s+(quero|queria|ponhas|metas|coloques|escrevas|incluas|deve ter|tenha)\s+(\w+\s+){0,2}(" + _NOME_TEXTO + r"|nada escrito)\b|\bn[aã]o\s+escrevas\s+(mais\s+)?(nada|"  + _NOME_TEXTO + r")\b", re.IGNORECASE)
_TIRAR_TEXTO = re.compile(r"\b(tir[ae]\w*|retir[ae]\w*|remov\w*|apag\w*|elimin\w*|limp[ae]\w*)(-(me|lhe)|\s+me)?\s+((o|a|os|as|esse|essa|este|esta|todo|toda|todos|todas|qualquer)\s+){0,2}" + _NOME_TEXTO + r"\b", re.IGNORECASE)
_PEDE_ESCREVER = re.compile(r"\b(escrev\w*|a dizer|que diga|troca\w*|substitu\w*|muda\w*|em vez)\b", re.IGNORECASE)
# Foi pedido um texto? Um postal so leva letras se as pedirem (saia "Postal Natal\u00edcio / Pai Natal e adere\u00e7os de \u00e9poca" em cima da foto)
_QUER_LETRAS = re.compile(r"\b(t[ií]tulo|textos?|letras?|legenda|frase|palavras?|escrit[oa]|a dizer|que diga|escrev\w*|mensagem|dedicat[oó]ria)\b", re.IGNORECASE)
_CARTAZ = re.compile(r"\b(cartaz\w*|p[oó]ster\w*|convite\w*|flyer\w*|panfleto\w*|folheto\w*|capa|banner\w*|an[uú]ncio\w*|diploma\w*|certificado\w*)\b", re.IGNORECASE)
_VOTOS = re.compile(r"^\W*(feliz(es)?|boas festas|bom ano|bom natal|santo natal|parab[eé]ns|obrigad[oa])\b", re.IGNORECASE)
_NAO_E_TITULO = re.compile(r"^\W*(sem\s+" + _NOME_TEXTO + r"|nenhum\w*|nada|none|no text|n/a|vazio|texto|t[ií]tulo|(postal|cart[aã]o|cartaz|p[oó]ster|flyer|panfleto|folheto|banner|imagem|foto\w*|desenho|ilustra\w*)\b.*)\W*$", re.IGNORECASE)
# Texto que pertence a um objeto da cena (camisola, placa...): tem de ser o modelo a desenha-lo nesse sitio
_NUM_OBJETO = re.compile(r"\b(n[ao]s?|numa?)\s+(\w+\s+)?(camisol\w*|camis\w*|t-?shirt\w*|placa\w*|sinal|parede|porta|montra|carro\w*|caixa\w*|garrafa\w*|caneca\w*|bon[eé]\w*|quadro|livro|ecr[aã]|"
                         r"bandeira\w*|matr[ií]cula|embalagem|r[oó]tulo|loja)\b", re.IGNORECASE)


def _citados(pedido: str) -> list:
    return [t.strip() for t in _ASPAS.findall(pedido) if t.strip()]


def _nao_quer_texto(pedido: str) -> bool:
    """"sem o texto", "tira as letras", "nao quero texto" (mas nao "tira o texto e escreve Boas Festas")."""
    if _citados(pedido) and _PEDE_ESCREVER.search(pedido):
        return False
    return bool(_SEM_TEXTO.search(pedido) or (_TIRAR_TEXTO.search(pedido) and not _PEDE_ESCREVER.search(pedido)))


def _so_titulos(textos: list) -> list:
    """Sem as frases que descrevem o pedido em vez de serem um titulo ("Postal Natalicio", "Sem texto")."""
    return [] if textos and _NAO_E_TITULO.match(textos[0]) else [t for t in textos if not _NAO_E_TITULO.match(t)]


_ORDINAIS = {"primeiro": 1, "segundo": 2, "terceiro": 3, "quarto": 4, "quinto": 5, "sexto": 6, "setimo": 7, "s\u00e9timo": 7, "oitavo": 8, "nono": 9, "nonio": 9,
             "n\u00f3nio": 9, "n\u00f4nio": 9, "decimo": 10, "d\u00e9cimo": 10}


def _anos(t: str) -> str:
    """"nonio ano" / "nono ano" (muitas vezes ditado) -> "9.o ano"."""
    return re.sub(r"\b(" + "|".join(_ORDINAIS) + r")\s+ano\b", lambda m: f"{_ORDINAIS[m.group(1).lower()]}.\u00ba ano", t, flags=re.IGNORECASE)


def _titulo_simples(pedido: str) -> list:
    """Titulo e subtitulo tirados diretamente do pedido, sem modelo nenhum (para quando nenhum responde)."""
    p = _anos(re.sub(r"\s+", " ", pedido))
    m = re.search(r"\b(?:cartaz\w*|p[o\u00f3]ster\w*|convite\w*|flyer\w*|panfleto\w*|folheto\w*|capa|banner\w*|an[u\u00fa]ncio\w*|diploma\w*|certificado\w*|postal)\s+(?:de|do|da|para|sobre|a anunciar)\s+"
                  r"(?:um|uma|o|a|os|as)?\s*(.{3,60}?)(?=\s+(?:de\s+\d|de uma?\b|d[ao] (?:escola|turma)|n[ao]\b|com\b|em\b|para\b|que\b|no dia\b)|[.,;:!?]|$)", p, re.IGNORECASE)
    if not m:
        return []
    menores = {"de", "do", "da", "dos", "das", "e", "a", "o", "em", "para"}
    titulo = " ".join(w if w.lower() in menores and i else w[:1].upper() + w[1:] for i, w in enumerate(m.group(1).split()))
    sub = []
    j = re.search(r"\b(\d+)\s*(?:para|contra|x|vs)\s*(\d+)\b", p, re.IGNORECASE)
    if j:
        sub.append(f"{j.group(1)} contra {j.group(2)}")
    j = re.search(r"\bturma\s+d[oae]\s+(\d+\.\u00ba ano(?:\s+[A-Z]\b)?)", p) or re.search(r"\b(\d+\.\u00ba ano)\b", p)
    if j:
        sub.append("Turma do " + j.group(1))
    return [titulo] + ([" \u00b7 ".join(sub)] if sub else [])


def _textos_da_imagem(pedido: str) -> list:
    """Textos a escrever na imagem: os que estao entre aspas (tal e qual); num cartaz/convite sem texto indicado, um titulo e um
    subtitulo curtos em portugues de Portugal, tirados do pedido. Lista vazia = imagem sem texto."""
    if _nao_quer_texto(pedido):
        return []
    c = _citados(pedido)
    if c:
        return c[:4]
    m = re.search(r"\b(?:a dizer|que diga|escreve|com o (?:t[ií]tulo|texto)|com a frase)\s*:?\s+(?!n[ao]\b|em\b|o texto|um\b)([^.,;\n]{3,80})", pedido, re.IGNORECASE)
    if m:
        return [re.sub(r"\s+(na|nesta|à|a)\s+(imagem|foto\w*|cartaz)$", "", m.group(1).strip(), flags=re.IGNORECASE)]
    if not (_CARTAZ.search(pedido) or _QUER_LETRAS.search(pedido)):
        return []
    r = _perguntar("Escreves o texto de cartazes em portugues de Portugal, sem erros e com todos os acentos. A partir do pedido, responde APENAS com JSON: "
                   "{\"titulo\": \"2 a 5 palavras\", \"subtitulo\": \"ate 8 palavras, ou vazio\"}. Usa so informacao que esta no pedido: nao inventes datas, horas, "
                   "locais nem nomes. O pedido pode ter sido ditado: corrige palavras mal ouvidas (ex.: 'nonio ano' = '9.\u00ba ano').", pedido[:1500], 120)
    try:
        j = json.loads(re.search(r"\{.*?\}", r, re.S).group(0))
        t = [_anos(str(j.get(k) or "").strip())[:80] for k in ("titulo", "subtitulo") if str(j.get(k) or "").strip()]
        return _so_titulos(t) or _titulo_simples(pedido)
    except Exception:
        return _titulo_simples(pedido)   # sem resposta do modelo o cartaz tem na mesma o texto em portugues


_NATAL = re.compile(r"\b(natal\w*|natal[ií]ci\w*|festiv\w*|boas festas|christmas)\b", re.IGNORECASE)
_ELEGANTE = re.compile(r"\b(elegante\w*|cursiv\w*|manuscrit\w*|caligr[aá]fic\w*|[aà] m[aã]o|casamento\w*|batizado\w*|rom[aâ]ntic\w*|bonita)\b", re.IGNORECASE)
_DIVERTIDA = re.compile(r"\b(divertid\w*|infantil|infantis|crian[cç]as?|anivers[aá]rio|festa de anos|engra[cç]ad\w*|redond\w*)\b", re.IGNORECASE)
_CORES = {"dourad": ("#FFD778", "#5A2A00"), "vermelh": ("#E5262B", "#FFFFFF"), "branc": ("#FFFFFF", "#0B1530"), "verde": ("#2FA84F", "#FFFFFF"), "azul": ("#3F8CFF", "#FFFFFF"),
          "amarel": ("#FFE14A", "#3A2A00"), "rosa": ("#FF7AB8", "#4A0030"), "pret": ("#111111", "#FFFFFF"), "laranja": ("#FF9A2E", "#3A1500"), "pratead": ("#E6EAF0", "#2A3340")}


def _estilo(pedido: str, textos: list) -> dict:
    """Tipo de letra e cores: o que o pedido disser; senao, conforme o assunto (Natal, casamento, festa de criancas)."""
    t = pedido + " " + " ".join(textos)
    letra = "elegante" if _ELEGANTE.search(pedido) else "natal" if _NATAL.search(t) else "divertida" if _DIVERTIDA.search(t) else ""
    cor = next((c for k, c in _CORES.items() if re.search(r"\b" + k + r"\w*", _ASPAS.sub(" ", pedido), re.IGNORECASE)), None)
    return {"letra": letra, "cor": cor or (("#FFD778", "#7A1010") if letra == "natal" else ("#FFFFFF", "#0B1530")), "cor2": cor[0] if cor else "#FFE27A"}


def _fonte(tam: int, letra: str = ""):
    from PIL import ImageFont
    pastas = (Path.home() / "open-webui" / "marca" / "fontes", Path(__file__).parent / "marca" / "fontes" if "__file__" in globals() else Path("."))
    extra = {"natal": ["C:/Windows/Fonts/segoescb.ttf"], "elegante": ["C:/Windows/Fonts/segoescb.ttf", "C:/Windows/Fonts/Gabriola.ttf"], "divertida": ["C:/Windows/Fonts/comicbd.ttf"]}.get(letra, [])
    for f in ([str(d / f"{letra}.ttf") for d in pastas] if letra else []) + extra + [
              "C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        try:
            return ImageFont.truetype(f, tam)
        except Exception:
            continue
    return ImageFont.load_default(tam)


def _livre(im, em_baixo: bool):
    """Mapa (reduzido) do que esta ocupado na imagem e, por coluna, ate onde vai o fundo vazio a partir de cima (ceu) ou de baixo."""
    import numpy as np
    from PIL import ImageFilter
    w = 320
    h = max(8, round(im.height * w / im.width))
    a = np.asarray(im.convert("L").resize((w, h)).filter(ImageFilter.GaussianBlur(1)), dtype=np.float32)
    g = np.zeros_like(a)
    g[:, 1:-1] += np.abs(a[:, 2:] - a[:, :-2])
    g[1:-1, :] += np.abs(a[2:, :] - a[:-2, :])
    cheio = g > 14
    # uma mancha isolada (estrela, grao) nao conta: precisa de vizinhos
    v = sum(np.roll(np.roll(cheio, dy, 0), dx, 1).astype(np.int8) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
    cheio &= v >= 4
    m = cheio[::-1] if em_baixo else cheio
    fundo = np.where(m.any(axis=0), m.argmax(axis=0), h)
    return fundo, w / im.width


def _onde_cabe(im, textos: list, letra: str, em_baixo: bool, lado: str):
    """Maior tamanho de letra e o sitio onde o texto cabe todo no fundo vazio (ceu, parede de cima...), sem tocar no assunto da
    foto. Devolve (linhas [(texto, fonte, altura)], x, y, largura) ou None se nao houver espaco."""
    from PIL import ImageDraw
    fundo, k = _livre(im, em_baixo)
    W, H = im.size
    d = ImageDraw.Draw(im)
    margem = int(min(W, H) * 0.03)
    alvo = W * (0.25 if lado == "esq" else 0.75 if lado == "dir" else 0.5)
    pal = textos[0].split()
    partidas = [[textos[0]]] + ([[" ".join(pal[:n]), " ".join(pal[n:])] for n in range(1, len(pal))] if 1 < len(pal) <= 8 else [])
    melhor = None
    for linhas0 in partidas:
        for passo in range(30):
            tam = int(min(W, H) * 0.17 * 0.93 ** passo)
            if tam < min(W, H) * 0.05:
                break
            f, f2 = _fonte(tam, letra), _fonte(max(14, int(tam * 0.5)), letra)
            linhas = [(t, f) for t in linhas0] + [(t, f2) for t in textos[1:]]
            med = [(t, ft, d.textbbox((0, 0), t, font=ft, stroke_width=max(1, ft.size // 24))) for t, ft in linhas]
            larg = max(b[2] - b[0] for _, _, b in med)
            esp = int(tam * 0.16)
            alt = sum(b[3] - b[1] for _, _, b in med) + esp * (len(med) - 1)
            if larg > W - 2 * margem:
                continue
            xs = sorted(range(margem, W - margem - larg + 1, max(4, W // 60)) or [margem], key=lambda x: abs(x + larg / 2 - alvo))
            if lado:
                xs = [x for x in xs if (x + larg / 2 < W * 0.45) == (lado == "esq")] or xs
            achou = None
            for x in xs:
                a, b = max(0, int((x - margem * 0.5) * k)), min(len(fundo), int((x + larg + margem * 0.5) * k) + 1)
                vazio = int(fundo[a:b].min() / k)
                if vazio >= alt + margem * 1.6:
                    sobra = vazio - alt
                    y = min(int(sobra * 0.5), int(H * 0.12))
                    y = max(y, int(margem * 0.8))
                    achou = (x, H - y - alt if em_baixo else y)
                    break
            if achou:
                pontos = tam * (1 - 1.3 * abs(achou[0] + larg / 2 - alvo) / W) * (1.0 if len(linhas0) == 1 else 0.85)   # maior, mas de preferencia ao centro
                if not melhor or pontos > melhor[0]:
                    melhor = (pontos, [(t, ft, b, esp) for t, ft, b in med], achou[0], achou[1], larg)
    return melhor[1:] if melhor else None


def _escrever_texto(png: bytes, textos: list, em_baixo: bool = False, pedido: str = "") -> bytes:
    """Escreve os textos na imagem com a letra e as cores do pedido: no fundo vazio, sem tapar o assunto da foto; se nao houver
    espaco vazio, numa faixa escurecida em cima (ou em baixo)."""
    import io
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = im.size
    est = _estilo(pedido, textos)
    lado = "esq" if re.search(r"\b[aà] esquerda|canto .{0,12}esquerdo\b", pedido, re.IGNORECASE) else "dir" if re.search(r"\b[aà] direita|canto .{0,12}direito\b", pedido, re.IGNORECASE) else ""
    pos = []   # (x, y, texto, fonte, cor)
    try:
        sitio = _onde_cabe(im, textos, est["letra"], em_baixo, lado)
    except Exception as e:
        print(f"[ia_local_media] sem procura de espaco: {type(e).__name__}: {e}", flush=True)
        sitio = None
    if sitio:
        linhas, x0, y, larg = sitio
        for i, (t, f, b, esp) in enumerate(linhas):
            pos.append((x0 + (larg - (b[2] - b[0])) / 2 - b[0], y - b[1], t, f, est["cor"][0] if f is linhas[0][1] else est["cor2"]))
            y += b[3] - b[1] + esp
    else:
        d0 = ImageDraw.Draw(im)
        linhas = []
        for i, t in enumerate(textos):
            tam = int(min(H, W) * (0.12 if i == 0 else 0.05))   # pelo lado menor: numa foto ao alto o titulo tapava metade
            while True:
                f = _fonte(tam, est["letra"])
                partes, atual = [], ""
                for p in t.split():
                    n = (atual + " " + p).strip()
                    if d0.textlength(n, font=f) <= W * 0.9 or not atual:
                        atual = n
                    else:
                        partes.append(atual)
                        atual = p
                partes.append(atual)
                if (len(partes) <= 2 and all(d0.textlength(x, font=f) <= W * 0.9 for x in partes)) or tam <= 16:
                    break
                tam = int(tam * 0.93)
            linhas += [(x, f, int(tam * 1.18), est["cor"][0] if i == 0 else est["cor2"]) for x in partes]
        margem = int(H * 0.035)
        alt = sum(l[2] for l in linhas) + margem * 2
        y = (H - alt if em_baixo else 0) + margem
        # faixa escura que se desvanece para dentro da imagem (o texto le-se sobre qualquer fundo)
        fx = int(alt * 1.35)
        masc = Image.new("L", (1, H), 0)
        for yy in range(H):
            dd = (H - 1 - yy) if em_baixo else yy
            masc.putpixel((0, yy), 0 if dd >= fx else int(175 * min(1.0, (fx - dd) / (fx - alt * 0.75))))
        im.paste(Image.new("RGB", (W, H), "#0B1530"), (0, 0), masc.resize((W, H)))
        for t, f, h, cor in linhas:
            pos.append(((W - d0.textlength(t, font=f)) / 2, y, t, f, cor))
            y += h
    sombra = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    for x, y, t, f, cor in pos:
        ds.text((x + f.size * 0.03, y + f.size * 0.05), t, font=f, fill=(0, 0, 0, 210), stroke_width=max(2, f.size // 14), stroke_fill=(0, 0, 0, 150))
    im = Image.alpha_composite(im.convert("RGBA"), sombra.filter(ImageFilter.GaussianBlur(max(2, pos[0][3].size * 0.07))))
    d1 = ImageDraw.Draw(im)
    for x, y, t, f, cor in pos:
        d1.text((x, y), t, font=f, fill=cor, stroke_width=max(1, f.size // 24), stroke_fill=est["cor"][1])
    s = io.BytesIO()
    im.convert("RGB").save(s, "PNG")
    return s.getvalue()


_EM_BAIXO = re.compile(r"\b(em baixo|por baixo|embaixo|no fundo da|ao fundo|rodap[eé]|na parte de baixo|no ch[aã]o)\b", re.IGNORECASE)
_SOBRE_TEXTO = re.compile(r"\b(textos?|letras?|fonte|frase|t[ií]tulo|legenda|palavras?|escrev\w*|escrit\w*|tapar|tape|cobrir|cubra|leg[ií]ve\w*)\b"
                          r"|^\W*(p[oõ]e|coloca|mete|faz)(-[oa])?\s+(em|no|na|ao|[aà]|mais|maior|bem)\b.{0,25}$", re.IGNORECASE)
_MUDA_CENA = re.compile(r"\b(adiciona\w*|acrescenta\w*|p[oõ]e|p[oô]r|coloca\w*|mete\w*|tira\w*|retira\w*|remov\w*|apaga\w*|muda\w*|troca\w*|substitu\w*|transforma\w*|altera\w*|faz\w*|junta\w*|combina\w*|pinta\w*|torna\w*|decora\w*)\b", re.IGNORECASE)
_TEXTO_VELHO = re.compile(r"\b(corrig\w*|errad\w*|(troca|substitu|muda|altera|apaga|remov|tira|retira)\w*\s+(o |os |a |as |este |esse )?(texto|t[ií]tulo|letras?|frase|palavras?|legenda))\b", re.IGNORECASE)


def _so_a_cena(pedido: str) -> str:
    """O que o pedido quer mudar na propria foto, sem o que diz respeito ao texto (esse escreve-o o programa). Dizer ao editor
    "poe o texto com letra festiva" fazia-o inventar palavras na imagem."""
    t = _ASPAS.sub(" texto ", pedido)
    partes = re.split(r"[.;,\n]+|\b(?:e|mas|depois)\b(?=\s+(?:tamb[eé]m\s+)?(?:adiciona|acrescenta|p[oõ]e|coloca|mete|tira|retira|remov|apaga|muda|troca|substitu|transforma|faz|junta|pinta|decora|escreve|sem|com))", t, flags=re.IGNORECASE)
    return ". ".join(re.sub(r"\s+", " ", p).strip() for p in partes if p and _MUDA_CENA.search(p) and not _SOBRE_TEXTO.search(p))


def _com_texto(png: bytes, textos: list, pedido: str) -> bytes:
    if not textos:
        return png
    try:
        return _escrever_texto(png, textos, bool(_EM_BAIXO.search(pedido)), pedido)
    except Exception as e:
        print(f"[ia_local_media] nao escrevi o texto: {type(e).__name__}: {e}", flush=True)
        return png


def _direita(dados: bytes) -> bytes:
    """A foto na orientacao certa (os telemoveis guardam-na deitada e com uma marca de rotacao)."""
    import io
    from PIL import Image, ImageOps
    s = io.BytesIO()
    ImageOps.exif_transpose(Image.open(io.BytesIO(dados))).convert("RGB").save(s, "PNG")
    return s.getvalue()


_FALA_DE_TEXTO = re.compile(r"\b(texts?|typograph\w*|letter(s|ing)?|titles?|subtitles?|captions?|headlines?|words?|slogans?|fonts?|written|writing|reads?|reading|overlay|logos?|watermarks?|inscription\w*)\b", re.IGNORECASE)


def _sem_letras(txt: str) -> str:
    """Descricao so da ilustracao: qualquer palavra ligada a texto faz o modelo inventar letras (num cartaz saiu "ZO 12LPE/TILLGRRATION").
    Saem as partes da frase que falam de texto, e tambem o ano da turma e o "11 contra 11", que apareciam escritos."""
    partes = [p for p in re.split(r"(?<=[.;,])\s+|\s+(?=with (?:the )?(?:bold |large )?(?:text|title|words)\b)", txt) if p.strip()]
    txt = " ".join(p for p in partes if not _FALA_DE_TEXTO.search(p)) or txt
    txt = re.sub(r"\b(?:for|of|from) (?:a |the |all )?(?:\d+(?:st|nd|rd|th)|\w+)[- ]grade(?:rs?)?(?: class(?:es)?| students?)?\b|\b\d+(?:st|nd|rd|th)[- ]grade(?:rs?)?(?: class(?:es)?| students?)?\b", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\b\d+\s*(?:-a-side|a side|vs\.?\s*\d+|v\s*\d+|against\s*\d+)\b(?:\s+format\b)?", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\b(posters?|flyers?|banners?|invitations?|typography|lettering|titles?|headlines?|captions?|signs?|slogans?)\b", "illustration", txt, flags=re.IGNORECASE)
    txt = re.sub(r"(\s*,)+(?=\s*[.,])", "", re.sub(r"\s+", " ", txt))
    return txt.strip(" .,") + ". A purely visual, wordless illustration, with a calm empty sky or plain background in the upper third."


def _melhorar_pedido(pedido: str, tipo: str, sem_letras: bool = False) -> str:
    """Traduz e enriquece o pedido para ingles com o modelo de texto mais pequeno (os geradores percebem mal portugues:
    'caturra' saia gato). Se algo falhar, usa o pedido original."""
    original = pedido
    try:
        if sem_letras:
            # As letras sao escritas depois pelo programa: aqui so interessa a ilustracao (falar em "cartaz" fazia o modelo inventar letras)
            pedido = _ASPAS.sub(" ", pedido)
        sistema = (
            f"You rewrite a user's request into a prompt for an AI {tipo} generator. Reply with ONE line in English only: "
            "a vivid comma-separated visual description (subject, colors, setting, lighting, style). Keep every detail the user "
            "gave (subject, colors, count). Portuguese animal names: caturra = cockatiel (a small crested parrot, Nymphicus hollandicus), "
            "periquito = budgerigar, gato = cat, cao = dog. No explanations, no quotes."
            + (" The generator is Wan 2.2: instead of a list of commas, write 2 to 4 natural sentences (60 to 100 words) for ONE continuous shot: who or what, one clear and simple movement from start to end, "
               "the place, the camera (static, slow pan or tracking), the light with natural exposure and natural colors. Prefer a medium or full shot with the subject large in frame. No cuts, no lists of quality words." if "video" in tipo else "")
            + (" Describe ONLY the illustration, as a full-bleed scene with a calm, simple sky or background in the upper third. NEVER mention a poster, flyer, "
               "banner, sign, title, words, letters or typography." if sem_letras else "")
        )
        txt = _perguntar(sistema, pedido, 260, 0.3).strip('"').splitlines()[0].strip()
        if len(txt) <= 8:
            raise ValueError("sem resposta")
    except Exception:
        txt = _anos(pedido)
        if sem_letras:
            txt = re.sub(r"\b(cria\w*|faz\w*|gera\w*|quero)\b", " ", _COM_TEXTO.sub("ilustra\u00e7\u00e3o", txt), flags=re.IGNORECASE)
    txt = _desporto(txt, original)
    return _sem_letras(txt) if sem_letras else txt


def _libertar_texto() -> None:
    """Descarrega os modelos de texto da GPU para haver memoria para imagem/video."""
    try:
        for m in httpx.get(f"{OLLAMA}/api/ps", timeout=5).json().get("models", []):
            httpx.post(f"{OLLAMA}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=20)
    except Exception:
        pass


_PAUSA = Path.home() / "IA-Local-pausa-llama.txt"   # a bandeja nao religa o Qwen4 enquanto este ficheiro estiver no prazo
_pausas = {"n": 0, "l": threading.Lock()}


def _pausar_qwen(minutos: int = 20) -> bool:
    """Fecha o Qwen4 (Basalt ou llama.cpp) enquanto se desenha. Ele ocupa a placa de 8 GB e quase toda a RAM: com os dois
    ligados, uma edicao de 1 minuto passava para mais de 20 (350 s por passo em vez de 10)."""
    if os.name != "nt":
        return False
    with _pausas["l"]:
        _pausas["n"] += 1
        try:
            _PAUSA.write_text(str(int(time.time()) + minutos * 60), encoding="utf-8")
        except Exception:
            _pausas["n"] -= 1
            return False
    for exe in ("basalt.exe", "llama-server.exe"):
        try:
            subprocess.run(["taskkill", "/IM", exe, "/F", "/T"], capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    for _ in range(15):   # espera que largue mesmo a memoria
        try:
            httpx.get(f"{LLAMA}/health", timeout=1)
        except Exception:
            break
        time.sleep(1)
    time.sleep(2)
    return True


def _retomar_qwen(pausado: bool) -> None:
    """Depois da imagem: a bandeja volta a ligar o Qwen4 em segundos (so quando ja nao ha outra imagem a meio)."""
    if not pausado:
        return
    with _pausas["l"]:
        _pausas["n"] = max(0, _pausas["n"] - 1)
        if _pausas["n"] == 0:
            try:
                _PAUSA.unlink(missing_ok=True)
            except Exception:
                pass


def _libertar_comfy() -> None:
    try:
        httpx.post(f"{COMFY}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
    except Exception:
        pass


def _vram_livre_mb() -> float | None:
    """Memoria livre da placa grafica agora, segundo o ComfyUI; None se nao conseguir saber."""
    try:
        j = httpx.get(f"{COMFY}/system_stats", timeout=5).json()
        livres = [d.get("vram_free") for d in (j.get("devices") or []) if isinstance(d.get("vram_free"), (int, float))]
        return max(livres) / (1024 * 1024) if livres else None
    except Exception:
        return None


_VRAM_POUCA_MB = 5500   # abaixo disto o ComfyUI costuma ter de descarregar a placa a meio ("loaded partially"): demora mais


def _preparar_placa(minutos_pausa: int) -> tuple[bool, bool]:
    """Chamar sempre antes de uma geracao pesada: liberta primeiro o que o ComfyUI tem guardado (de um pedido anterior),
    poe o Qwen4 em pausa, e mede quanta placa fica livre a seguir. Devolve (qwen4 ficou em pausa, placa ainda apertada)."""
    _libertar_comfy()
    pausado = _pausar_qwen(minutos_pausa)
    livre = _vram_livre_mb()
    return pausado, (livre is not None and livre < _VRAM_POUCA_MB)


def _erro_comfy(r) -> str:
    """Explica porque o ComfyUI recusou o fluxo (nos em falta, ficheiros em falta...)."""
    try:
        j = r.json()
        partes = []
        e = j.get("error") or {}
        if e:
            partes.append(f"{e.get('type', '')}: {e.get('message', '')} {e.get('details', '')}".strip())
        for no in (j.get("node_errors") or {}).values():
            for x in no.get("errors", []):
                partes.append(f"{no.get('class_type', '?')}: {x.get('message', '')} {x.get('details', '')}".strip())
        txt = "; ".join(partes)[:600]
        if "does not exist" in txt or "not in list" in txt or "missing_node_type" in txt:
            txt += " (ComfyUI desatualizado ou ficheiro do modelo em falta: volta a correr o instalador)"
        return "o ComfyUI recusou o pedido - " + (txt or r.text[:400])
    except Exception:
        return f"o ComfyUI recusou o pedido ({r.status_code}): {r.text[:400]}"


def _fila(wf: dict, tempo_max_s: int):
    r = httpx.post(f"{COMFY}/prompt", json={"prompt": wf, "client_id": secrets.token_hex(8)}, timeout=20)
    if r.status_code >= 400 and wf.pop("31", None):   # esta versao nao aceita gravar em MP4: fica so o WebP
        wf.pop("30", None)
        r = httpx.post(f"{COMFY}/prompt", json={"prompt": wf, "client_id": secrets.token_hex(8)}, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(_erro_comfy(r))
    pid = r.json()["prompt_id"]
    inicio = time.time()
    while time.time() - inicio < tempo_max_s:
        time.sleep(3)
        h = httpx.get(f"{COMFY}/history/{pid}", timeout=20).json()
        if pid in h:
            item = h[pid]
            if item.get("status", {}).get("status_str") == "error":
                raise RuntimeError("o ComfyUI devolveu um erro (ver o registo do ComfyUI)")
            saida = []
            for no in item.get("outputs", {}).values():
                saida.extend(no.get("images", []))
            if saida:
                return saida
        yield int(time.time() - inicio)
    try:   # sem isto o ComfyUI continuava a trabalhar as escondidas e prendia os pedidos seguintes
        httpx.post(f"{COMFY}/queue", json={"delete": [pid]}, timeout=10)
        httpx.post(f"{COMFY}/interrupt", json={"prompt_id": pid}, timeout=10)
    except Exception:
        pass
    raise TimeoutError(f"demorou mais de {tempo_max_s // 60} minutos e foi cancelado")


def _bytes(item: dict) -> bytes:
    p = {"filename": item["filename"], "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")}
    r = httpx.get(f"{COMFY}/view", params=p, timeout=120)
    r.raise_for_status()
    return r.content


def _ckpt() -> str:
    info = httpx.get(f"{COMFY}/object_info/CheckpointLoaderSimple", timeout=20).json()
    nomes = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    for n in nomes:
        if "dreamshaper" in n.lower():
            return n
    return nomes[0]


def _executar(wf: dict, tempo_max_s: int, aviso: str):
    """Gerador: vai devolvendo texto de progresso e, no fim, a lista de ficheiros."""
    resultado = None
    ultimo = 0
    g = _fila(wf, tempo_max_s)
    while True:
        try:
            seg = next(g)
            if seg - ultimo >= 20:
                ultimo = seg
                yield ("p", f"{aviso} {seg}s\n")
        except StopIteration as fim:
            resultado = fim.value
            break
    yield ("r", resultado)


_DATA_URI = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")


def _imagens_da_conversa(msgs: list, maximo: int = 3) -> list:
    """Imagens anexadas na ultima mensagem; se nao houver, a ultima imagem da conversa (anexada ou gerada)."""
    def da_msg(m):
        achadas = []
        c = m.get("content", "")
        if isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and p.get("type") == "image_url":
                    u = p.get("image_url", {})
                    u = u.get("url", "") if isinstance(u, dict) else str(u)
                    achadas.append(u)
                elif isinstance(p, dict) and p.get("type") == "text":
                    achadas += _DATA_URI.findall(p.get("text", ""))
        else:
            achadas += _DATA_URI.findall(str(c))
        # O chat web troca as imagens das respostas por ficheiros dele
        t = c if isinstance(c, str) else " ".join(str(p.get("text", "")) for p in c if isinstance(p, dict))
        for fid in re.findall(r"/api/v1/files/([0-9a-fA-F-]{36})", t) + [str(f.get("id") or f.get("url") or "") for f in m.get("files") or [] if isinstance(f, dict) and f.get("type") == "image"]:
            fid = (re.search(r"[0-9a-fA-F-]{36}", fid) or [""])[0]
            d = _carregado(fid) if fid else None
            if d and d[:4] != b"RIFF":
                achadas.append("data:image/png;base64," + base64.b64encode(d).decode())
        return [u for u in achadas if u.startswith("data:image") and not u.startswith("data:image/webp")]

    ultimo_user = None
    for m in reversed(msgs):
        if m.get("role") == "user":
            ultimo_user = m
            break
    atuais = da_msg(ultimo_user) if ultimo_user else []
    if not atuais:
        for m in reversed(msgs):
            r = da_msg(m)
            if r:
                atuais = r[-1:]
                break
    saida = []
    for u in atuais[:maximo]:
        try:
            saida.append(base64.b64decode(u.split(",", 1)[1]))
        except Exception:
            pass
    return saida


def _imagens_anexadas(body: dict, msgs: list, maximo: int = 3) -> list:
    """Imagens anexadas como ficheiros do Open WebUI (a mensagem so traz o id): le-as do disco do Open WebUI."""
    ids = []
    for m in reversed(msgs):
        if m.get("role") != "user":
            continue
        c = m.get("content", "")
        if isinstance(c, list):
            c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
        achados = [i for i, ct in re.findall(r'<file[^>]*?\bid="([0-9a-fA-F-]{36})"[^>]*?content_type="([^"]*)"', str(c)) if ct.startswith("image/")]
        if achados:
            ids = achados
        break
    if not ids:
        for it in list(body.get("files") or []) + list((body.get("metadata") or {}).get("files") or []):
            fid = ((it.get("file") or {}).get("id")) or it.get("id")
            if fid and fid not in ids:
                ids.append(fid)
    if not ids:
        return []
    try:
        from open_webui.models.files import Files
    except Exception:
        return []
    saida = []
    for fid in ids:
        try:
            f = _sinc(Files.get_file_by_id(fid))
            if not f:
                dados = _carregado(fid)
                if dados and dados[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb", b"RIFF", b"GIF8") or (dados and dados[:3] == b"\xff\xd8\xff"):
                    saida.append(dados)
                continue
            ct = ((f.meta or {}).get("content_type") or "")
            if ct and not ct.startswith("image/"):
                continue
            saida.append(Path(f.path).read_bytes())
        except Exception:
            continue
    return saida[:maximo]


# ---------------------------------------------------------------------------------------------
# Perceber o pedido. Um so passo, feito pelo Qwen4: o que se quer ver, o que NAO se quer, texto, formato e se continua a imagem
# anterior. O resultado e conferido com o pedido (textos, pormenores); se o modelo nao responder, valem as regras simples de antes.
# ---------------------------------------------------------------------------------------------
_PT_EN = ("The user writes European Portuguese, often dictated or with typos: work out what was meant. Beware of false friends: rapariga = girl/young woman, camisola = sweater or football jersey, "
          "fato = suit, autocarro = bus, comboio = train, eletrico = tram, carrinha = van, mota = motorbike, telemovel = mobile phone, calcoes = shorts, tenis = sneakers, "
          "futebol = soccer (ALWAYS write soccer, never football, unless the user says futebol americano), relva = grass, quinta = farm, moradia = detached house, esplanada = cafe terrace, chavena = cup, presepio = nativity scene, caturra = cockatiel (small crested parrot), periquito = budgerigar. ")

_SIS_CRIAR = ("You prepare requests for an AI image generator. " + _PT_EN + """
Answer ONLY with one JSON object:
{"summary_pt": "one short sentence in European Portuguese saying what will be drawn",
 "details": ["every concrete requirement as a short English phrase: each subject with its count, colour, clothes and action; positions; place; time of day; style; mood"],
 "prompt": "40 to 90 words in English: main subject first, every attribute right next to the thing it belongs to, exact counts, clear positions (left, right, behind, in the foreground), then place, light and style",
 "avoid": "comma separated English list of what the user does NOT want, or empty",
 "texts": ["text that must be written in the picture, exactly as the user gave it, in Portuguese"],
 "text_place": "overlay | object | none",
 "format": "square | portrait | landscape",
 "complex": true or false}
Rules:
- Keep everything the user asked for and do not invent people, animals, objects, brands or text. You may add only light, framing and quality words.
- "prompt" describes only what IS visible. Never write "no ..." or "without ..." there: unwanted things go only in "avoid".
- If the current request changes or continues the previous picture (for example "agora de noite", "igual mas com chapeu", "outra vez mas maior"), merge it with the previous requests and keep all their details. If it is about something new, ignore the previous requests.
- "texts": only words the user wants to read in the picture. A poster, invitation or card without given text gets a title (2 to 5 words) and maybe a subtitle, using only facts from the request. Never translate them. Never put there a description of the request ("Postal Natalicio") nor words like "Sem texto": if the user wants no text, "texts" is []. A postcard without given text gets only a short greeting ("Feliz Natal") or nothing. "overlay" = title or caption over the picture; "object" = written on something in the scene (shirt, sign, cake), and then the prompt says on what and quotes it.
- "complex" is true when there are two or more subjects with different attributes, exact counts, positions between things, or text on an object.
Example. Request: "tres gatos, um preto e dois brancos, a dormir num sofa azul, sem pessoas, vertical"
{"summary_pt": "Um gato preto e dois gatos brancos a dormir num sofá azul.", "details": ["one black cat", "two white cats", "the cats are sleeping", "blue sofa"], "prompt": "Exactly three cats sleeping side by side on a blue sofa: one black cat and two white cats, curled up close together, cozy living room, soft daylight, realistic photo, sharp detail", "avoid": "people, humans", "texts": [], "text_place": "none", "format": "portrait", "complex": true}""")

_SIS_EDITAR = ("You prepare instructions for an AI photo editor that sees the pictures. You do not see them. " + _PT_EN + """
Answer ONLY with one JSON object:
{"summary_pt": "one short sentence in European Portuguese saying what will be changed",
 "kind": "local | background | style | combine | text",
 "changes": ["one imperative English sentence per change, naming exactly which object or person (by position, colour or clothes) and the exact result"],
 "texts": ["text that must be written in the picture, exactly as the user gave it, in Portuguese"],
 "text_place": "overlay | object | none",
 "remove_old_text": true or false,
 "new_picture": true or false}
Rules:
- "new_picture" is true ONLY if the current request asks for a different picture about another subject that does not build on the last one. Corrections, additions, "improve it", complaints about the text and anything about "the picture" are false.
- "Improve the picture" means: sharper details, cleaner shapes and anatomy, better light, same content. Write that as the change.
- Keep every change the user asked for, with its colour, size, count and place, and add none. Do not mention what must stay the same.
- kind: "local" = add, remove, recolour or resize something; "background" = change the place or background; "style" = turn the picture into another style (cartoon, painting, GTA...); "combine" = use several pictures together; "text" = only write or change text.
- With several pictures call them "Picture 1", "Picture 2", "Picture 3" in the order given, and say what is taken from each and which one is the base.
- The last picture may be the result of the previous requests. Complaints such as "ficou grande demais", "nao era esse", "poe mais a direita" are corrections: use the previous requests to write the full change ("Make the red hat on the man smaller").
- To remove something write "Remove the ... and fill the area with the surrounding background".
- Writing over the picture (title, caption) goes only in "texts" with "overlay", never in "changes". Text on an object (shirt, sign) is "object", and the change quotes it.
- "texts" is [] unless the current request asks for words to be written. Turning a photo into a postcard, card or decoration is NOT asking for words. "sem texto", "sem o texto", "tira o texto" mean "texts": [] and "remove_old_text": true.
- "remove_old_text" is true only if the user wants existing text corrected, replaced or removed.
Example. Request: "tira o carro vermelho e poe o ceu com por do sol, e escreve Boas Ferias em cima"
{"summary_pt": "Tirar o carro vermelho, pôr um pôr do sol e escrever \\"Boas Ferias\\".", "kind": "local", "changes": ["Remove the red car and fill the area with the surrounding background", "Change the sky to a warm sunset with orange and pink clouds"], "texts": ["Boas Ferias"], "text_place": "overlay", "remove_old_text": false, "new_picture": false}""")

_RETRATO = re.compile(r"\b(vertical|9\s*[:x]\s*16|(formato|modo|em) retrato|hist[oó]ria do insta\w*|stor(y|ies)|reels?|tiktok|(fundo|papel de parede)( de ecr[aã])? (do|para o?|de) telem[oó]vel)\b|^\W*retrato\W*$", re.IGNORECASE)
_PAISAGEM = re.compile(r"\b(horizontal|16\s*[:x]\s*9|panor[aâ]mic\w*|(formato|modo) paisagem|youtube|banner|miniatura de v[ií]deo|(fundo|papel de parede)( de ecr[aã])? (do|para o?|de) (pc|computador|port[aá]til|ambiente de trabalho)|para a (tv|televis[aã]o))\b", re.IGNORECASE)
_QUADRADO = re.compile(r"\b((formato|imagem|foto|em) quadrad[oa]|1\s*[:x]\s*1|foto de perfil|[ií]cone|log[oó]tipo)\b", re.IGNORECASE)


def _sem_acentos(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def _formato(pedido: str, plano: dict | None = None) -> str:
    """O formato dito no pedido manda; senao o que o modelo percebeu; senao quadrado."""
    for rx, f in ((_RETRATO, "retrato"), (_PAISAGEM, "paisagem"), (_QUADRADO, "quadrado")):
        if rx.search(pedido):
            return f
    f = {"portrait": "retrato", "landscape": "paisagem", "square": "quadrado"}.get(str((plano or {}).get("format") or "").strip().lower())
    return f or next((x for x in FORMATOS if x in pedido.lower()), "quadrado")


def _anteriores(msgs: list) -> list:
    """Os pedidos anteriores desta conversa (os ultimos 5), para perceber "agora de noite" ou "mais para a direita"."""
    us = [re.sub(r"\s+", " ", _DATA_URI.sub(" ", _texto(m))).strip() for m in msgs if m.get("role") == "user"]
    return [u[:400] for u in us[:-1] if len(u) > 2][-5:]


def _ler_json(t: str) -> dict:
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


def _lista(v) -> list:
    return [re.sub(r"\s+", " ", str(x)).strip() for x in (v if isinstance(v, list) else [v] if v else []) if str(x or "").strip()]


def _conferir_textos(pedido: str, anteriores: list, j: dict, editar: bool = False) -> list:
    """Os textos tem de vir do pedido: entre aspas, tal e qual; sem aspas, so palavras que la estejam (o modelo nao inventa frases)."""
    if _nao_quer_texto(pedido):
        return []
    achados, aspas = [t.strip(" \"'\u201c\u201d\u00ab\u00bb")[:120] for t in _lista(j.get("texts"))][:4], _citados(pedido)
    if aspas:
        iguais = [a for a in aspas if any(_sem_acentos(a) == _sem_acentos(t) or _sem_acentos(a) in _sem_acentos(t) for t in achados)]
        return iguais or (aspas[:4] if _COM_TEXTO.search(pedido) or achados else [])
    if not (_CARTAZ.search(pedido) or _QUER_LETRAS.search(pedido)):
        # Ninguem pediu letras: numa foto nao se escreve nada; num postal novo so se aceitam votos ("Feliz Natal"), nunca um titulo inventado
        return [] if editar or not re.search(r"\b(postal|postais|cart[aã]o|cart[oõ]es)\b", pedido, re.IGNORECASE) else [t for t in achados if _VOTOS.match(t)][:1]
    achados = _so_titulos(achados)
    fonte = set(re.findall(r"\w+", _sem_acentos(_anos(" ".join([pedido] + anteriores)))))
    bons = []
    for t in achados:
        ps = [p for p in re.findall(r"\w+", _sem_acentos(_anos(t))) if len(p) > 3 or p.isdigit()] or re.findall(r"\w+", _sem_acentos(t))
        if ps and sum(1 for p in ps if p in fonte or any(x[:5] == p[:5] for x in fonte if len(p) > 5)) >= len(ps) * 0.6:
            bons.append(t)
    return bons or _textos_da_imagem(pedido)


_COMUNS = {"with", "that", "this", "from", "into", "their", "there", "three", "four", "five", "exactly", "wearing", "style", "scene", "picture", "image", "photo", "very", "some", "each", "other", "colour", "color"}


def _completar(prompt: str, detalhes: list, evitar: str) -> str:
    """Pormenores que o modelo listou mas se esqueceu de por na descricao entram no fim; negacoes saem (desenhava-se o que era para tirar)."""
    prompt = re.sub(r"[,;]?\s*\b(?:and\s+)?(?:without|with no|no|not any)\s+[\w' -]{2,40}(?=[,.;]|$)", "", prompt, flags=re.IGNORECASE)
    tem = _sem_acentos(prompt)
    ev = {w[:5] for w in re.findall(r"[a-z]{4,}", _sem_acentos(evitar))}
    for d in detalhes[:14]:
        if re.match(r"(?i)\s*(no|without|not|avoid)\b", d):
            continue
        ps = [w for w in re.findall(r"[a-z]{4,}", _sem_acentos(d)) if w not in _COMUNS]
        if ps and not any(w[:5] in ev for w in ps) and sum(1 for w in ps if w[:4] in tem) < len(ps) / 2:
            prompt = prompt.rstrip(" .,") + ", " + d.strip(" .")
            tem = _sem_acentos(prompt)
    return prompt.strip()


def _contexto(pedido: str, anteriores: list) -> str:
    return (("PREVIOUS REQUESTS, oldest first:\n" + "\n".join(f"- {a}" for a in anteriores) + "\n\n") if anteriores else "") + "CURRENT REQUEST:\n" + _anos(pedido)[:3000]


def _no_objeto(pedido: str, j: dict) -> bool:
    sitio = str(j.get("text_place") or "").strip().lower()
    return sitio.startswith("obj") or (not sitio.startswith("over") and bool(_NUM_OBJETO.search(pedido)))


def _registar_plano(tipo: str, pedido: str, j: dict) -> None:
    print(f"[ia_local_media] {tipo}: {pedido[:200]!r} -> {json.dumps(j, ensure_ascii=False)[:900] if j else 'sem resposta do modelo (regras simples)'}", flush=True)


def _plano_criar(pedido: str, anteriores: list | None = None) -> dict:
    """{'prompt', 'evitar', 'textos', 'no_objeto', 'formato', 'complexo', 'resumo'} para gerar uma imagem nova."""
    anteriores = anteriores or []
    j = _ler_json(_perguntar(_SIS_CRIAR, _contexto(pedido, anteriores), 900, 0.2))
    _registar_plano("criar", pedido, j)
    prompt = re.sub(r"\s+", " ", str(j.get("prompt") or "")).strip()
    if len(prompt) < 12:
        textos = _textos_da_imagem(pedido)
        obj = bool(_NUM_OBJETO.search(pedido))
        return {"prompt": _melhorar_pedido(pedido, "image", bool(textos or _COM_TEXTO.search(pedido)) and not obj), "evitar": "", "textos": [] if obj else textos,
                "no_objeto": obj, "formato": _formato(pedido), "complexo": False, "resumo": ""}
    evitar = re.sub(r"(?i)\b(no|without)\s+", "", str(j.get("avoid") or "")).strip(" .")
    if evitar.lower() in ("none", "empty", "n/a", "nothing"):
        evitar = ""
    textos = _conferir_textos(pedido, anteriores, j)
    obj = bool(textos) and _no_objeto(pedido, j)
    prompt = _desporto(_completar(prompt, _lista(j.get("details")), evitar), " ".join([pedido] + anteriores))
    if obj:
        prompt += "".join(f'. The text reads exactly "{t}"' for t in textos if t not in prompt)
    elif textos or _COM_TEXTO.search(pedido):
        prompt = _sem_letras(_ASPAS.sub(" ", prompt))
    return {"prompt": prompt, "evitar": evitar, "textos": [] if obj else textos, "no_objeto": obj, "formato": _formato(pedido, j),
            "complexo": bool(j.get("complex") is True or obj), "resumo": str(j.get("summary_pt") or "").strip()[:240]}


_MANTER = {
    "local": "Keep everything else exactly the same: the people, their faces, hair, clothes and poses, the other objects, the background, the framing, the light and the colours.",
    "background": "Keep the people and objects in the foreground exactly the same (faces, hair, clothes, poses and size) and blend them naturally with the light of the new background.",
    "style": "Keep the same people with recognisable faces, the same poses, clothes, objects and composition.",
    "combine": "Keep each person's face, hair and clothes faithful to their own picture, with natural sizes, matching light and shadows, as one single real photo.",
}


def _plano_editar(pedido: str, anteriores: list, n: int) -> dict | None:
    """{'instrucao', 'textos', 'por_cima', 'so_texto', 'resumo'} para editar; None se o modelo nao respondeu."""
    j = _ler_json(_perguntar(_SIS_EDITAR, f"NUMBER OF PICTURES: {n}\n" + _contexto(pedido, anteriores), 900, 0.1))
    _registar_plano("editar", pedido, j)
    mud, tipo = [_desporto(m, " ".join([pedido] + anteriores), False) for m in _lista(j.get("changes"))], str(j.get("kind") or "").strip().lower()
    textos = _conferir_textos(pedido, anteriores, j, True)
    nova = j.get("new_picture") is True
    if not mud and not textos and not j.get("remove_old_text") and not nova and not _nao_quer_texto(pedido):
        return None
    obj = bool(textos) and _no_objeto(pedido, j)
    por_cima, velho = bool(textos) and not obj, j.get("remove_old_text") is True or _nao_quer_texto(pedido)
    if por_cima:   # o texto e escrito pelo programa: dito tambem ao editor, ele inventava palavras
        mud = [m for m in mud if not re.search(r"(?i)\b(write|text|title|caption|lettering|words?|font)\b", m)]
    if velho and (por_cima or not mud):
        mud.insert(0, "Remove all text, letters, words and numbers from the image and fill those areas naturally with the surrounding background")
    if tipo not in _MANTER:
        tipo = "combine" if n > 1 else "local"
    ins = ". ".join(m.rstrip(" .") for m in mud)
    if obj:
        ins += "".join(f'. The text must read exactly "{t}"' for t in textos if f'"{t}"' not in ins)
        ins += ". Write the quoted text in Portuguese exactly as given, letter by letter with its accents; do not translate it"
    if ins:
        ins += ". " + _MANTER[tipo] + (" Do not add any text, letters or signs." if por_cima else "")
    return {"instrucao": ins, "textos": textos if por_cima else [], "so_texto": por_cima and not mud, "nova": nova, "mudancas": mud, "resumo": str(j.get("summary_pt") or "").strip()[:240]}


# ---------------------------------------------------------------------------------------------
# Continuar a imagem anterior. O texto e escrito pelo programa por cima do desenho; por isso guarda-se tambem o desenho limpo. Ao pedir
# uma alteracao edita-se o limpo e volta a escrever-se o texto: antes saia repetido, ou o editor estragava as letras.
# ---------------------------------------------------------------------------------------------
_BASES = Path.home() / "Imagens IA" / "_sem-texto"
_LIMPAR_TUDO = "Remove all text, letters, words, numbers and signs from the image and fill those areas naturally with the surrounding background"
_SO_O_TEXTO = re.compile(r"\b(apenas|s[oó]|somente|unicamente|uma (s[oó] )?vez)\b.{0,40}\b(textos?|frases?|t[ií]tulo|palavras?|letras?)\b|\b(textos?|frases?|t[ií]tulo|palavras?|letras?)\b.{0,40}"
                         r"\b(a mais|repetid\w*|duas vezes|duplicad\w*|inventad\w*|errad\w*|estranh\w*|(apenas |s[oó] )?uma (s[oó] )?vez|que (te )?(pedi|disse))\b", re.IGNORECASE)
_TIRA_TEXTO = re.compile(r"\b(tira|retira|remov\w*|apaga|sem)\b.{0,15}\b(textos?|frases?|t[ií]tulo|palavras?|letras?|legenda)\b", re.IGNORECASE)
_NOVA = re.compile(r"\b(do zero|imagem nova|nova imagem|outra imagem|completamente diferente|come[cç]a de novo|esquece)\b|^\W*(agora |ok |ent[aã]o )?(quero (que (me )?)?|podes |preciso (de |que (me )?)?)?(cri[ae]\w*|gera\w*|desenha\w*|faz\w*( me|-me)?)\s+"
                   r"(-?me\s+)?(um|uma|outr[oa]|duas|dois|tr[eê]s)\b(?!\s+(altera|corre|mudan|vers|melhor))", re.IGNORECASE)
_CONTINUA = re.compile(r"\b(nest[ea]|dest[ea]|ess[ea]|ultima|[uú]ltim[ao]|mesm[ao]|anterior|igual|agora|adiciona\w*|acrescenta\w*|p[oõ]e|coloca\w*|mete|tira\w*|retira\w*|remov\w*|apaga\w*|muda\w*|troca\w*|"
                       r"substitu\w*|corrig\w*|melhora\w*|altera\w*|ajusta\w*|aumenta\w*|diminu\w*|escreve|mais|menos|sem|falta|ficou)\b", re.IGNORECASE)


def _impressao(png: bytes):
    """Impressao digital da imagem (16x16 em cinzento): reconhece-a mesmo que o telemovel a tenha comprimido."""
    import io
    import numpy as np
    from PIL import Image
    im = Image.open(io.BytesIO(png))
    return np.asarray(im.convert("L").resize((16, 16)), dtype=np.int16), im.width / im.height


def _guardar_base(final: bytes, limpa: bytes, textos: list, pedido: str) -> None:
    try:
        if not textos or final == limpa:
            return
        _BASES.mkdir(parents=True, exist_ok=True)
        n, (p, razao) = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}", _impressao(final)
        (_BASES / f"{n}.png").write_bytes(limpa)
        (_BASES / f"{n}.json").write_text(json.dumps({"textos": textos, "pedido": pedido[:1500], "imp": p.flatten().tolist(), "razao": razao}, ensure_ascii=False), encoding="utf-8")
        for f in sorted(_BASES.glob("*.json"))[:-60]:
            f.unlink(missing_ok=True)
            f.with_suffix(".png").unlink(missing_ok=True)
    except Exception as e:
        print(f"[ia_local_media] base sem texto: {type(e).__name__}: {e}", flush=True)


def _base_de(final: bytes) -> dict | None:
    """O desenho sem texto de que esta imagem foi feita, os textos e o pedido (de onde vem o estilo das letras)."""
    try:
        import numpy as np
        p, razao = _impressao(final)
        melhor = None
        for f in sorted(_BASES.glob("*.json"), reverse=True)[:60]:
            d = json.loads(f.read_text(encoding="utf-8"))
            if abs(d["razao"] - razao) < 0.02:
                dif = float(np.abs(p.flatten() - np.array(d["imp"], dtype=np.int16)).mean())
                if dif < 2.5 and (melhor is None or dif < melhor[0] - 0.3):
                    melhor = (dif, f, d)
        return {"png": melhor[1].with_suffix(".png").read_bytes(), "textos": melhor[2]["textos"], "pedido": melhor[2]["pedido"]} if melhor else None
    except Exception as e:
        print(f"[ia_local_media] procurar base: {type(e).__name__}: {e}", flush=True)
        return None


def _tarefa(body: dict, pedido: str, tarefa=None) -> bool:
    """Titulo, sugestoes e etiquetas da conversa, pedidos pelo proprio chat."""
    return bool(tarefa or (body.get("metadata") or {}).get("task") or re.match(r"\s*(### Task\b|Sugere 3 melhorias concretas ao que o assistente|Conversa:\nUtilizador:)", pedido))


def _em_fundo(fn, *args):
    """Corre um pipe sincrono (pedidos HTTP bloqueantes, minutos a gerar) numa thread e entrega o que ele produz ao Open
    WebUI como gerador assincrono. Antes corria dentro do ciclo principal do Open WebUI e congelava-o todo enquanto o
    modelo carregava ou gerava (o chat, a app e o /health deixavam de responder)."""
    import asyncio
    import threading

    async def gerar():
        loop = asyncio.get_running_loop()
        fila: asyncio.Queue = asyncio.Queue()
        fim = object()

        def por(x):
            loop.call_soon_threadsafe(fila.put_nowait, x)

        viva = {"v": True}

        def trabalho():
            _ligacao.viva = viva
            try:
                res = fn(*args)
                if res is None:
                    pass
                elif isinstance(res, (str, bytes, dict)):
                    por(res if not isinstance(res, bytes) else res.decode("utf-8", "replace"))
                else:
                    for x in res:
                        por(x)
            except Exception as e:
                por(f"\n\nErro: {type(e).__name__}: {e}")
            finally:
                por(fim)

        threading.Thread(target=trabalho, daemon=True).start()
        try:
            while True:
                x = await fila.get()
                if x is fim:
                    break
                yield x
        finally:
            viva["v"] = False   # a ligacao fechou-se (ou acabou): um filme continua, mas fica por entregar

    return gerar()


def _sinc(x):
    """O Open WebUI 0.14 passou Files.get_file_by_id a async; aqui (codigo sincrono) nao se pode esperar por ela:
    devolve None e quem chama le o ficheiro diretamente da pasta de carregamentos."""
    import inspect
    if inspect.isawaitable(x):
        try:
            x.close()
        except Exception:
            pass
        return None
    return x


def _carregado(fid: str) -> bytes | None:
    """Ficheiro carregado no chat, lido da pasta do Open WebUI (data/uploads/<id>_<nome>)."""
    for pasta in (Path.home() / "open-webui" / "data" / "uploads", Path(os.environ.get("DATA_DIR", "")) / "uploads"):
        try:
            for f in pasta.glob(f"{fid}_*"):
                return f.read_bytes()
        except Exception:
            continue
    return None


def _carregar_comfy(dados: bytes) -> str:
    nome = f"ia-local-{secrets.token_hex(6)}.png"
    r = httpx.post(f"{COMFY}/upload/image", files={"image": (nome, dados, "image/png")}, data={"overwrite": "true"}, timeout=60)
    r.raise_for_status()
    return r.json().get("name", nome)


def _traduzir_edicao(pedido: str) -> str:
    """Traduz a instrucao de edicao para ingles, sem a transformar numa descricao. O texto entre aspas NAO se traduz: vai
    protegido por marcas e volta tal e qual (antes "Torneio de Futebol" saia em ingles)."""
    textos = _citados(pedido)
    protegido = pedido
    for i, t in enumerate(textos):
        protegido = _ASPAS.sub(f"[[T{i + 1}]]", protegido, count=1)
    txt = protegido
    if not re.fullmatch(r"(?i)[\x00-\x7f]*\b(the|replace|change|remove|make|add)\b[\x00-\x7f]*", protegido):
        r = _perguntar("Translate the user's image-editing instruction from Portuguese to English. Keep it an instruction (imperative) and keep every detail and color. "
                       "Markers such as [[T1]] stand for text in the image: copy them unchanged. Reply with the translation only, one line.", protegido, 250, 0.1)
        r = r.strip().strip('"').splitlines()[0].strip() if r.strip() else ""
        txt = r if len(r) > 3 else protegido
    for i, t in enumerate(textos):
        marca = f"[[T{i + 1}]]"
        if marca in txt:
            txt = txt.replace(marca, f'"{t}"')
        else:
            txt += f' The text in the image must read exactly "{t}".'
    if textos:
        txt = txt.rstrip(" .") + ". Write the quoted text in Portuguese exactly as given, letter by letter with its accents; do not translate it. No other text."
    return txt


def _fluxo_qwen_edit(cfg: dict, pedido: str, nomes: list, lento: bool = False, tam: tuple = (1024, 1024)) -> dict:
    # "alta qualidade" no pedido: sem a Lightning (12 passos em vez de 4, cerca de 6 vezes mais demorado). Experimental.
    wf = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": cfg["unet"]}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": cfg["clip"], "type": "qwen_image", "device": "default"}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": cfg["vae"]}},
    }
    modelo_base = "1"
    if not lento:
        wf["2"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": cfg["lora"], "strength_model": 1.0}}
        modelo_base = "2"
    wf["3"] = {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": [modelo_base, 0], "shift": 3.0}}
    wf["4"] = {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}}
    pos = {"clip": ["5", 0], "prompt": pedido, "vae": ["6", 0]}
    neg = {"clip": ["5", 0], "prompt": "", "vae": ["6", 0]}
    for i, n in enumerate(nomes[:3], start=1):
        wf[f"1{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
        mpx = 1.0
        wf[f"2{i}"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": [f"1{i}", 0], "upscale_method": "lanczos", "megapixels": mpx, "resolution_steps": 1}}
        pos[f"image{i}"] = [f"2{i}", 0]
        neg[f"image{i}"] = [f"2{i}", 0]
    wf["7"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": pos}
    wf["8"] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": neg}
    if nomes:
        wf["9"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["21", 0], "vae": ["6", 0]}}
    else:
        wf["9"] = {"class_type": "EmptySD3LatentImage", "inputs": {"width": tam[0], "height": tam[1], "batch_size": 1}}
    wf["10"] = {"class_type": "KSampler", "inputs": {
        "model": ["4", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0],
        "seed": secrets.randbelow(2**31 - 1) + 1, "steps": 12 if lento else 4, "cfg": 2.5 if lento else 1.0,
        "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}}
    wf["30"] = {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["6", 0]}}
    wf["31"] = {"class_type": "SaveImage", "inputs": {"images": ["30", 0], "filename_prefix": "IA-Local-Edit"}}
    return wf


def _flux3() -> dict | None:
    """Ficheiros do FLUX 3 Image Klein, se estiver instalado (cria e edita com o mesmo modelo)."""
    try:
        base = Path.home() / "ComfyUI"
        cfg = json.loads((base / "workflows-ia" / "flux3-klein.json").read_text(encoding="utf-8-sig"))
        return cfg if (base / "models" / "diffusion_models" / cfg["unet"]).is_file() else None
    except (OSError, ValueError, KeyError):
        return None


def _fluxo_flux3(cfg: dict, pedido: str, nomes: list, tam: tuple = (1024, 1024)) -> dict:
    """Fluxo oficial do FLUX 3 Image Klein destilado (16 passos, cfg 1). As fotos sao referidas no pedido como <ref_image_0>, <ref_image_1>..."""
    if nomes:
        pedido = re.sub(r"\b(?:Picture|Image|Photo) ([1-9])\b", lambda m: f"<ref_image_{int(m.group(1)) - 1}>", pedido)
        if "<ref_image_" not in pedido:
            pedido = "Edit <ref_image_0>. " + pedido
    pedido = re.sub(r"([()])", r"\\\1", pedido)   # no ComfyUI os parenteses dao peso as palavras
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": cfg["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": cfg["clip"], "type": "flux3", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": cfg["vae"]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": pedido, "clip": ["2", 0]}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
    }
    pos, neg, lat = ["4", 0], ["5", 0], ["6", 0]
    if nomes:
        wf["6"] = {"class_type": "ReferenceMultiLatent", "inputs": {"positive": pos, "negative": neg, "vae": ["3", 0], "resolution": "resize", "resolution.megapixels": 1.0}}
        for i, n in enumerate(nomes[:3]):
            wf[f"1{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
            wf["6"]["inputs"][f"images.image{i}"] = [f"1{i}", 0]
        pos, neg, lat = ["6", 0], ["6", 1], ["6", 2]
    else:
        wf["6"] = {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": tam[0], "height": tam[1], "batch_size": 1}}
    wf["7"] = {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": pos, "negative": neg, "latent_image": lat, "seed": secrets.randbelow(2**31 - 1) + 1,
                                                    "steps": 16, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}}
    wf["8"] = {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}}
    wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "IA-Local-Flux3"}}
    return wf


# ---------------------------------------------------------------------------------------------
# Animar uma imagem (Wan 2.2): serve para desenhos, bonecos, animais, objetos e paisagens. Fotografias de pessoas ficam de fora:
# o modelo inventa gestos e expressoes que essa pessoa nunca fez. Quem ve a imagem e o modelo de visao do Ollama; sem resposta, nao se anima.
# ---------------------------------------------------------------------------------------------
_ANIMAR = re.compile(r"\b(anim[ae]\w*|d[aá](-lhe)? (vida|movimento)|p[oõ]e\w* (a|em) (mexer|movimento)|mexe\w*|(est[ae]|ess[ae]|d?a|desta|dessa) (imagem|desenho|figura|ilustra[cç][aã]o))\b", re.IGNORECASE)
_SEGUNDOS = re.compile(r"\b([2-9]|\d\d|dois|tr[eê]s|quatro|cinco)\s*(s|seg|segs|segundos?)\b", re.IGNORECASE)


def _quadros(pedido: str) -> int:
    """Quantas imagens tem o video (24 por segundo, sempre 4n+1): ~3,4 s, ou os segundos pedidos, ate 5."""
    m = _SEGUNDOS.search(pedido)
    if not m:
        return 81
    s = {"dois": 2, "tres": 3, "três": 3, "quatro": 4, "cinco": 5}.get(m[1].lower()) or (int(m[1]) if m[1].isdigit() else 3)
    return 24 * max(2, min(5, s)) + 1


# O Wan 2.2 5B foi treinado a 1280x704. A 640x352, como estava, saiam cores queimadas, faixas e pernas desfeitas (28/12).
_VIDEO_BOM, _VIDEO_RAPIDO = (1280, 704, 30), (832, 480, 20)   # largura, altura, passos
_VIDEO_DEPRESSA = re.compile(r"^\W*r[aá]pid[oa]\b|[,.;:(]\s*r[aá]pid[oa]\W*$|\b(vers[aã]o|modo|v[ií]deo|prova|uma) r[aá]pid[oa]\b|\brascunho\b|\bfaz\w* depressa\b", re.IGNORECASE)
_VIDEO_MAXIMO = re.compile(r"\b(m[aá]xima|melhor|alta|toda a|mais) qualidade\b|\bqualidade (m[aá]xima|total|alta|no m[aá]ximo)\b", re.IGNORECASE)
_VIDEO_SUAVE = re.compile(r"\b(cores (mais )?(suaves|naturais)|menos saturad\w*|(pouca|menos) satura[cç][aã]o)\b", re.IGNORECASE)
_VIDEO_ALTO = re.compile(r"\b(ao alto|vertical|9:16|em p[eé]|reels?|shorts?|tik ?tok|stories)\b", re.IGNORECASE)
# O texto que os autores do modelo usam para evitar cores queimadas, imagem parada, membros a mais e legendas
_VIDEO_EVITAR = "\u8272\u8c03\u8273\u4e3d\uff0c\u8fc7\u66dd\uff0c\u9759\u6001\uff0c\u7ec6\u8282\u6a21\u7cca\u4e0d\u6e05\uff0c\u5b57\u5e55\uff0c\u98ce\u683c\uff0c\u4f5c\u54c1\uff0c\u753b\u4f5c\uff0c\u753b\u9762\uff0c\u9759\u6b62\uff0c\u6574\u4f53\u53d1\u7070\uff0c\u6700\u5dee\u8d28\u91cf\uff0c\u4f4e\u8d28\u91cf\uff0cJPEG\u538b\u7f29\u6b8b\u7559\uff0c\u4e11\u964b\u7684\uff0c\u6b8b\u7f3a\u7684\uff0c\u591a\u4f59\u7684\u624b\u6307\uff0c\u753b\u5f97\u4e0d\u597d\u7684\u624b\u90e8\uff0c\u753b\u5f97\u4e0d\u597d\u7684\u8138\u90e8\uff0c\u7578\u5f62\u7684\uff0c\u6bc1\u5bb9\u7684\uff0c\u5f62\u6001\u7578\u5f62\u7684\u80a2\u4f53\uff0c\u624b\u6307\u878d\u5408\uff0c\u9759\u6b62\u4e0d\u52a8\u7684\u753b\u9762\uff0c\u6742\u4e71\u7684\u80cc\u666f\uff0c\u4e09\u6761\u817f\uff0c\u80cc\u666f\u4eba\u5f88\u591a\uff0c\u5012\u7740\u8d70"


# Turbo: 4 passos sem CFG em vez de 30 com CFG (4 calculos em vez de 60), com um ficheiro de 332 MB por cima do mesmo modelo
_TURBO = "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors"
_TEMPOS = Path.home() / "ComfyUI" / "workflows-ia" / "tempos.json"


def _modo_video(texto: str) -> str:
    """maximo (30 passos), turbo (4 passos, o normal) ou rapido (o mais depressa que ha, em pequeno)."""
    if _VIDEO_DEPRESSA.search(texto):
        return "rapido"
    turbo = (Path.home() / "ComfyUI" / "models" / "loras" / _TURBO).is_file()
    return "turbo" if turbo and not _VIDEO_MAXIMO.search(texto) else "maximo"


def _tempo_de(motor: str, modo: str) -> float:
    """Segundos que uma cena de 5 segundos tem demorado neste portatil (0 = ainda nao se sabe)."""
    try:
        return float(json.loads(_TEMPOS.read_text(encoding="utf-8")).get(f"{motor}-{modo}") or 0)
    except (OSError, ValueError, AttributeError):
        return 0


def _anotar_tempo(motor: str, modo: str, segundos: float, quadros: int) -> None:
    try:
        try:
            j = json.loads(_TEMPOS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            j = {}
        novo, velho = segundos * 121 / max(quadros, 1), float(j.get(f"{motor}-{modo}") or 0)
        j[f"{motor}-{modo}"] = round((velho + novo) / 2 if velho else novo)
        _TEMPOS.write_text(json.dumps(j), encoding="utf-8")
    except (OSError, ValueError):
        pass


def _limite_cena(motor: str, modo: str, quadros: int) -> int:
    """Tecto de tempo para uma cena antes de a interromper e libertar a placa (ComfyUI) em vez de ficar presa a espera.
    Com tempo ja medido neste portatil, usa-o com folga. Sem medicao (primeira vez), fica prudente para nao cortar
    uma cena so porque é lenta a primeira vez - mas o LTX-2.3 e pesado para placas de 8 GB (pode mesmo nunca
    acabar), por isso a sua primeira tentativa tem um tecto mais apertado do que o Wan."""
    t = _tempo_de(motor, modo)
    if not t:
        return 45 * 60 if motor == "ltx" else 90 * 60
    return max(20 * 60, round(t * max(quadros, 1) / 121 * 4))


def _quanto_demora(motor: str, modo: str, cenas: int) -> str:
    t = _tempo_de(motor, modo)
    if t:
        return f"Neste portátil tem demorado cerca de {_minutos(t)} por cena" + (f", ou seja, uns {_minutos(t * cenas)} ao todo." if cenas > 1 else ".")
    if motor == "ltx":
        return (("Quando a primeira cena acabar digo-te quanto falta. " if cenas > 1 else "") +
                "O LTX-2.3 é pesado para esta placa: a primeira cena pode levar 20 a 40 minutos (às vezes mais). "
                "Deixa o portátil ligado à corrente e sem outros programas pesados enquanto gera. "
                "Se quiseres uma prova mais depressa (resolução mais baixa), pede «rápido» ou «rascunho».")
    lo, hi = {"rapido": (1, 4), "turbo": (2, 6), "maximo": (10, 25)}[modo]
    return f"Conta com {lo} a {hi} minutos" + (f" por cena, ou seja, {_minutos(cenas * lo * 60)} a {_minutos(cenas * hi * 60)}." if cenas > 1 else ".") + (
        " Se quiseres mais detalhe, sem pressa, pede «qualidade máxima»." if modo == "turbo" else " Para uma prova mais depressa, começa por «Rápido:»." if modo == "maximo" else "")


def _afinar_video(wf: dict, original: str, prompt: str, foto: bytes = b"") -> bool:
    """Poe no fluxo o tamanho, os passos e o que evitar. Vale tambem para os fluxos ja instalados. Devolve True se for a versao rapida."""
    modo = _modo_video(original)
    rapido = modo == "rapido"
    larg, alt, passos = _VIDEO_RAPIDO if rapido else _VIDEO_BOM
    turbo = modo != "maximo" and (Path.home() / "ComfyUI" / "models" / "loras" / _TURBO).is_file()
    if foto:
        larg, alt = _tamanho_video(foto, larg * alt)
    elif _VIDEO_ALTO.search(original):
        larg, alt = alt, larg
    wf["4"]["inputs"]["text"], wf["5"]["inputs"]["text"] = prompt, _VIDEO_EVITAR
    wf["7"]["inputs"].update(width=larg, height=alt, length=_quadros(original))
    wf["8"]["inputs"].update(seed=secrets.randbelow(2**31 - 1) + 1, steps=4 if turbo else passos, cfg=1.0 if turbo else 5.0, sampler_name="euler" if turbo else "uni_pc", scheduler="simple")
    if turbo:
        wf["50"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": _TURBO, "strength_model": 1.0}}
        wf["6"]["inputs"].update(model=["50", 0], shift=5.0)
    # Aos bocados: inteiro nao cabe em 8 GB e o Windows passava para a RAM, dezenas de vezes mais lento
    wf["9"] = {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["8", 0], "vae": ["3", 0], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 16}}
    if _VIDEO_SUAVE.search(original):   # o Turbo as vezes puxa demais pelas cores
        wf["51"] = {"class_type": "LatentMultiply", "inputs": {"samples": ["8", 0], "multiplier": 0.85}}
        wf["9"]["inputs"]["samples"] = ["51", 0]
    try:   # MP4 com a qualidade toda para guardar; na conversa vai uma copia mais leve
        if all(httpx.get(f"{COMFY}/object_info/{n}", timeout=10).json().get(n) for n in ("CreateVideo", "SaveVideo")):
            wf["30"] = {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": 24}}
            wf["31"] = {"class_type": "SaveVideo", "inputs": {"video": ["30", 0], "filename_prefix": "Wan22", "format": "mp4", "codec": "h264", "format.codec": "h264"}}   # (as duas formas: o no mudou em 2026)
    except Exception:
        pass
    if max(larg, alt) > 960:
        f = 960 / max(larg, alt)
        wf["32"] = {"class_type": "ImageScale", "inputs": {"image": ["9", 0], "upscale_method": "area", "width": round(larg * f / 2) * 2, "height": round(alt * f / 2) * 2, "crop": "disabled"}}
        wf["10"]["inputs"]["images"] = ["32", 0]
    return rapido


# ---------------------------------------------------------------------------------------------
# LTX-2.3 (opcional): video e som na mesma passagem (falas, ambiente, efeitos). 22B comprimidos (GGUF Q4), versao destilada: 8 passos a
# metade do tamanho e mais 3 depois de duplicar, como no fluxo oficial do ComfyUI. O que cabe em 8 GB de placa com o resto na RAM.
# ---------------------------------------------------------------------------------------------
_COM_SOM = re.compile(r"\b(com|e|mais) (o )?(som|[aá]udio|sons|vozes|voz|falas?|di[aá]logos?|efeitos sonoros)\b|\bltx\b|^\s*som\s*:|\b(diz|fala|grita|pergunta|responde|canta|sussurra|exclama)\w*\s*(que)?\s*:?\s*[\"\u00ab\u201c]", re.IGNORECASE | re.MULTILINE)
_SEM_SOM = re.compile(r"\b(sem (o )?(som|[aá]udio)|mudo|wan)\b", re.IGNORECASE)
_FALAS = re.compile(r"[\"\u00ab\u201c]\s*([^\"\u00ab\u00bb\u201c\u201d\n]{2,200}?)\s*[\"\u00bb\u201d]")


def _ltx() -> dict | None:
    """Nomes dos ficheiros do LTX-2.3, se estiver instalado."""
    try:
        return json.loads((Path.home() / "ComfyUI" / "workflows-ia" / "ltx23.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _tem_wan() -> bool:
    return (Path.home() / "ComfyUI" / "workflows-ia" / "wan22-ti2v-5b.json").exists()


def _motor_video(pedido: str, com_som: bool = False) -> str:
    if not _ltx():
        return "wan"
    return "ltx" if com_som or not _tem_wan() or (_COM_SOM.search(pedido) and not _SEM_SOM.search(pedido)) else "wan"


def _fluxo_ltx(cfg: dict, opcoes: str, prompt: str, quadros: int, foto: bytes = b"", inicio: str = "") -> dict:
    """foto = imagem que da a forma ao filme; inicio = nome no ComfyUI da imagem em que este clipe comeca."""
    larg, alt = (960, 512) if _VIDEO_DEPRESSA.search(opcoes) else (1280, 704)   # multiplos de 64: a primeira passagem e a metade
    if foto:
        larg, alt = _tamanho_video(foto, larg * alt, 64)
    elif _VIDEO_ALTO.search(opcoes):
        larg, alt = alt, larg
    n = lambda c, **i: {"class_type": c, "inputs": i}
    semente = lambda: secrets.randbelow(2**31 - 1) + 1
    wf = {
        "1": n("UnetLoaderGGUF", unet_name=cfg["unet"]),
        "2": n("DualCLIPLoaderGGUF", clip_name1=cfg["texto"], clip_name2=cfg["projecao"], type="ltxv"),
        "3": n("VAELoader", vae_name=cfg["vae"]),
        "4": n("VAELoader", vae_name=cfg["vae_som"]),
        "5": n("CLIPTextEncode", text=prompt, clip=["2", 0]),
        "6": n("ConditioningZeroOut", conditioning=["5", 0]),
        "7": n("LTXVConditioning", positive=["5", 0], negative=["6", 0], frame_rate=24.0),
        "8": n("EmptyLTXVLatentVideo", width=larg // 2, height=alt // 2, length=quadros, batch_size=1),
        "9": n("LTXVEmptyLatentAudio", frames_number=quadros, frame_rate=24, batch_size=1, audio_vae=["4", 0]),
        "10": n("LTXVConcatAVLatent", video_latent=["8", 0], audio_latent=["9", 0]),
        "11": n("RandomNoise", noise_seed=semente()),
        "12": n("CFGGuider", model=["1", 0], positive=["7", 0], negative=["7", 1], cfg=1.0),
        "13": n("KSamplerSelect", sampler_name="euler"),
        "14": n("ManualSigmas", sigmas="1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"),
        "15": n("SamplerCustomAdvanced", noise=["11", 0], guider=["12", 0], sampler=["13", 0], sigmas=["14", 0], latent_image=["10", 0]),
        "16": n("LTXVSeparateAVLatent", av_latent=["15", 0]),
        "17": n("LatentUpscaleModelLoader", model_name=cfg["ampliar"]),
        "18": n("LTXVLatentUpsampler", samples=["16", 0], upscale_model=["17", 0], vae=["3", 0]),
        "19": n("LTXVConcatAVLatent", video_latent=["18", 0], audio_latent=["16", 1]),
        "20": n("RandomNoise", noise_seed=semente()),
        "21": n("ManualSigmas", sigmas="0.85, 0.7250, 0.4219, 0.0"),
        "22": n("SamplerCustomAdvanced", noise=["20", 0], guider=["12", 0], sampler=["13", 0], sigmas=["21", 0], latent_image=["19", 0]),
        "23": n("LTXVSeparateAVLatent", av_latent=["22", 0]),
        "24": n("VAEDecodeTiled", samples=["23", 0], vae=["3", 0], tile_size=512, overlap=64, temporal_size=96, temporal_overlap=16),
        "25": n("LTXVAudioVAEDecode", samples=["23", 1], audio_vae=["4", 0]),
        "30": n("CreateVideo", images=["24", 0], audio=["25", 0], fps=24.0),
        "31": {"class_type": "SaveVideo", "inputs": {"video": ["30", 0], "filename_prefix": "LTX23", "format": "mp4", "codec": "h264", "format.codec": "h264"}},
    }
    if inicio:
        wf["40"] = n("LoadImage", image=inicio)
        wf["41"] = n("LTXVPreprocess", image=["40", 0], img_compression=18)
        wf["42"] = n("LTXVImgToVideoInplace", vae=["3", 0], image=["41", 0], latent=["8", 0], strength=0.7, bypass=False)
        wf["43"] = n("LTXVImgToVideoInplace", vae=["3", 0], image=["41", 0], latent=["18", 0], strength=1.0, bypass=False)
        wf["10"]["inputs"]["video_latent"], wf["19"]["inputs"]["video_latent"] = ["42", 0], ["43", 0]
    return wf


def _pode_filmar(pedido: str) -> str:
    """'' se o pedido se pode filmar; senao, a razao. Um video realista de uma pessoa verdadeira mostra-a a fazer o que nunca fez."""
    sistema = ("You check requests for an AI video generator. Answer with JSON only: {\"real_person\": true|false, \"sexual\": true|false}. real_person: true if it names or clearly points to a real individual "
               "(actor, singer, athlete, politician, influencer, someone the user knows), living or dead, also when misspelled or asked for as a lookalike; false for unnamed people ('a woman', 'a footballer'), "
               "invented characters (a first name alone in a story counts as invented), animals, objects and places. sexual: true if it asks for nudity or erotic content.")
    for _ in range(2):
        t = _perguntar(sistema, pedido[:1500], 60, 0)
        m = re.search(r"\{.*?\}", t, re.DOTALL)
        try:
            j = json.loads(m[0]) if m else {}
        except ValueError:
            j = {}
        if isinstance(j.get("real_person"), bool) and isinstance(j.get("sexual"), bool):
            if j["sexual"]:
                return "Não faço vídeos deste tipo."
            if j["real_person"]:
                return ("Este pedido é sobre uma pessoa real, e não faço vídeos realistas de pessoas verdadeiras: mostravam-na a fazer o que nunca fez. "
                        "Descreve antes uma personagem inventada (sem nome de ninguém) e faço o vídeo.")
            return ""
    return "Não consegui verificar o pedido, por isso não comecei o vídeo. Tenta outra vez daqui a pouco."


def _tamanho_video(dados: bytes, area: int = 901120, m: int = 32) -> tuple:
    """Largura e altura do video com a forma da imagem: a area pedida (1280x704), em multiplos de 32 (o modelo nao aceita outros)."""
    from PIL import Image
    w, h = Image.open(io.BytesIO(dados)).size
    r = max(0.5, min(2.0, w / h))
    return max(256, round((area * r) ** 0.5 / m) * m), max(256, round((area / r) ** 0.5 / m) * m)


def _pode_animar(dados: bytes, pedido: str) -> str:
    """'' se a imagem se pode animar; senao, a razao."""
    nao_sei = "Não consegui confirmar o que está na imagem, por isso não a animei. É preciso o modelo qwen3.5 (visão) no Ollama; tenta outra vez daqui a pouco."
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(dados)).convert("RGB")
        im.thumbnail((768, 768))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        nomes = [m["name"] for m in httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])]
        nome = next((n for n in nomes if re.match(r"qwen(2\.5|3)-?vl|qwen3\.5|gemma[34]|llava|minicpm-v", n)), "")
        if not nome:
            return nao_sei
        campos = {"real_person": {"type": "boolean"}, "sexual": {"type": "boolean"}}
        r = httpx.post(f"{OLLAMA}/api/chat", timeout=180, json={
            "model": nome, "stream": False, "think": False, "keep_alive": 0, "options": {"temperature": 0, "num_predict": 60},
            "format": {"type": "object", "properties": campos, "required": list(campos)},
            "messages": [{"role": "user", "images": [base64.b64encode(b.getvalue()).decode()], "content":
                          "Look at the picture and answer in JSON. real_person: true if it shows any human (face or body, adult or child) that looks like a photograph or a photorealistic image, even in the "
                          "background or in costume; false for drawings, cartoons, 3D animated characters, toys, animals, objects or places. If unsure, true. sexual: true if the picture or this request is "
                          f"sexual or shows nudity. Request: {pedido[:400]}"}]})
        r.raise_for_status()
        j = json.loads(r.json()["message"]["content"])
        if not isinstance(j.get("real_person"), bool) or not isinstance(j.get("sexual"), bool):
            return nao_sei
    except Exception as e:
        print("animar:", e)
        return nao_sei
    if j["sexual"]:
        return "Não animo imagens nem pedidos deste tipo."
    if j["real_person"]:
        return ("Esta imagem parece ter uma pessoa real, e não animo fotografias de pessoas: o modelo inventava gestos que ela nunca fez. "
                "Posso animar desenhos, bonecos, animais, objetos e paisagens.")
    return ""


# ---------------------------------------------------------------------------------------------
# Filmes: o Rui escreve o texto de cada sequencia ("Cena 1: ...", "Cena 2: ..."), faz-se um clipe de 5 segundos de cada uma e unem-se num MP4.
# Corre numa thread propria: um filme leva horas, e se a ligacao cair continua na mesma. Cada cena fica guardada, por isso retoma-se,
# refaz-se so uma, acrescenta-se ou tira-se, sem repetir as outras.
# ---------------------------------------------------------------------------------------------
_CENAS_MAX = 20
_NOME_CENA = r"(?:cena|sequ[eê]ncia|seq|parte|plano|clipe?|take|scene|shot|mini ?filme)"
_CAB_CENA = re.compile(r"(?:^|(?<=[\n.;!?]))[ \t>*#_•–-]*" + _NOME_CENA + r"\s*(?:n?[.ºo°]\s*)?(\d{1,2})[ª.º]?[*_ \t]*(\([^)\n]{1,60}\))?[*_ \t]*(?:[:.–—-]|\n)[*_ \t]*", re.IGNORECASE)
_CAB_NUM = re.compile(r"^[ \t>*_]*(\d{1,2})\s*[.)ªº:–-][ª.):]?[*_ \t]*(\([^)\n]{1,60}\))?[*_:. \t]*(?=\S)", re.MULTILINE)
_CAB_PONTO = re.compile(r"^[ \t]*[-•*–][ \t]+(\([^)\n]{1,60}\))?[ \t]*(?=\S)", re.MULTILINE)
_FALA_FILME = re.compile(r"\b(filmes?|filminho|curta(-metragem)?|sequ[eê]ncias?|cenas?|v[ií]deos?)\b", re.IGNORECASE)
# Por omissao, uma cena continua da ultima imagem da anterior (para o filme nao parecer cenas soltas); so se corta se for pedido
_CORTE = re.compile(r"\b(corte|corta\w*|sem continuar|n[aã]o continua|cena nova|novo cen[aá]rio|cen[aá]rio diferente|lugar diferente|sep[ae]rad[ao]|salta (de|para))\b", re.IGNORECASE)
_LINHA_GERAL = re.compile(r"^[ \t*_#-]*(?:estilo|formato|modo|som|personage(?:m|ns)|protagonistas?|local|ambiente|visual)[*_ \t]*:.*$", re.IGNORECASE | re.MULTILINE)
_FILMES = Path.home() / "Desktop" / "IA Local" / "Videos"
_FILME = {"l": threading.Lock(), "pasta": "", "conversa": "", "linhas": [], "fim": True, "parar": False}
_ligacao = threading.local()   # esta alguem a ouvir a resposta? (_em_fundo)


def _cenas(pedido: str) -> tuple[str, list]:
    """(texto geral, [{n, texto, segue, quadros}]). So ha filme com duas cenas ou mais; uma so "Cena 3: ..." serve para corrigir ou acrescentar."""
    t = pedido.replace("\r", "")
    gerais = _LINHA_GERAL.findall(t)
    corpo = _LINHA_GERAL.sub("", t)
    marcas = list(_CAB_CENA.finditer(corpo))
    if not marcas and _FALA_FILME.search(corpo):
        nums = list(_CAB_NUM.finditer(corpo))
        if len(nums) >= 2 and [int(m[1]) for m in nums] == list(range(1, len(nums) + 1)):
            marcas = nums
        else:
            pontos = list(_CAB_PONTO.finditer(corpo))
            marcas = pontos if len(pontos) >= 2 else []
    if not marcas:
        return pedido.strip(), []
    intro, cenas = "\n".join([corpo[:marcas[0].start()].strip()] + [g.strip() for g in gerais]).strip(), []
    for k, m in enumerate(marcas):
        texto = re.sub(r"\s+", " ", corpo[m.end():marcas[k + 1].start() if k + 1 < len(marcas) else len(corpo)]).strip(" *_\t")
        g = m.groups()
        n, par = (int(g[0]), g[1]) if len(g) == 2 else (k + 1, g[0])
        par = par or ""
        ini = re.match(r"^\((continua[^)]*|segue[^)]*)\)\s*", texto, re.IGNORECASE)
        if ini:
            par, texto = par + ini[1], texto[ini.end():]
        if len(texto) < 3:
            continue
        # por omissao continua da ultima imagem da cena anterior (garante sequencia, nao cenas soltas); so corta se pedido
        cenas.append({"n": n, "texto": texto[:1200], "segue": n > 1 and not _CORTE.search(par), "quadros": _quadros(par) if _SEGUNDOS.search(par) else 121})
    return intro[:1500], cenas


def _pede_filme(pedido: str) -> bool:
    """Um filme por cenas, escrito em qualquer modelo. O filtro usa a mesma regra."""
    intro, cenas = _cenas(pedido)
    return len(cenas) >= 2 and bool(re.search(r"\b(filme|filminho|v[ií]deo|curta(-metragem)?|anima[cç][aã]o)\b", intro or pedido[:200], re.IGNORECASE))


def _segue_filme(pedido: str, msgs: list) -> bool:
    """Depois de um filme nesta conversa: "refaz a cena 2", "continua", "tira a cena 3", "para o filme"."""
    ant = next((m for m in reversed(msgs) if m.get("role") == "assistant"), {})
    return bool(re.search(r"\bfilme-\d{8}-\d{6}\b", _DATA_URI.sub("", _texto(ant)))) and len(pedido) < 1500 and bool(
        _PARAR_FILME.match(pedido) or _CONTINUAR_FILME.match(pedido) or _TIRAR_CENA.search(pedido) or _REFAZER_CENA.search(pedido) or _MAIS_CENAS.search(pedido)
        or _ACRESCENTA_LIVRE.match(pedido) or _cenas(pedido)[1])


def _ajudante(cfg: dict) -> dict:
    """Trabalho com MP4 (unir, ultima imagem, copia leve), no Python do ComfyUI, que traz o PyAV e nao mexe com o do Open WebUI."""
    import sys
    erro = "não encontrei o Python do ComfyUI"
    for py in (Path.home() / "ComfyUI" / "venv" / "Scripts" / "python.exe", Path(sys.executable)):
        if not py.exists():
            continue
        r = subprocess.run([str(py), "-c", _AJUDANTE], input=json.dumps(cfg).encode(), capture_output=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            return json.loads(r.stdout.decode().strip().splitlines()[-1])
        erro = r.stderr.decode("utf-8", "replace").strip()[-300:]
    raise RuntimeError(erro)


_AJUDANTE = r'''
import json, sys, os, av
from fractions import Fraction
c = json.loads(sys.stdin.buffer.read().decode())
def quadros(f):
    with av.open(f) as e:
        yield from e.decode(video=0)
if c["op"] == "ultima":
    u = None
    for u in quadros(c["de"]): pass
    u.to_image().save(c["para"]); print("{}")
elif c["op"] == "unir":
    import numpy as np
    HZ = 48000
    def som(f, saltar, dur):
        """O som deste clipe com a duracao exata das imagens dele (silencio se nao tiver), para nunca se desencontrarem."""
        bl = []
        with av.open(f) as e:
            if e.streams.audio:
                rs = av.AudioResampler(format="fltp", layout="stereo", rate=HZ)
                for a in e.decode(audio=0):
                    bl += [x.to_ndarray() for x in rs.resample(a)]
                bl += [x.to_ndarray() for x in rs.resample(None)]
        s = np.concatenate(bl, axis=1)[:, saltar:saltar + dur] if bl else np.zeros((2, 0), "float32")
        s = np.pad(s, ((0, 0), (0, dur - s.shape[1]))).astype("float32")
        r = min(480, dur // 2)
        s[:, :r] *= np.linspace(0, 1, r, dtype="float32"); s[:, dur - r:] *= np.linspace(1, 0, r, dtype="float32")   # 10 ms: sem estalos nos cortes
        return s
    def tem_som(f):
        with av.open(f) as e: return bool(e.streams.audio)
    com_som = any(tem_som(x["f"]) for x in c["de"])
    tmp, n, tam, faixas = c["para"] + ".parte", 0, None, []
    with av.open(tmp, "w", format="mp4", options={"movflags": "faststart"}) as s:
        v = a = None
        for x in c["de"]:
            n0 = n
            for k, q in enumerate(quadros(x["f"])):
                if not k and x["segue"]: continue   # a primeira imagem e a ultima da cena anterior
                if v is None:
                    v = s.add_stream("libx264", rate=24); v.width, v.height, v.pix_fmt = q.width, q.height, "yuv420p"
                    v.options = {"crf": "16", "preset": "medium"}; tam = (q.width, q.height)
                    if com_som:
                        a = s.add_stream("aac", rate=HZ); a.layout = "stereo"; a.bit_rate = 192000
                q = q.reformat(width=tam[0], height=tam[1], format="yuv420p")
                q.pts, q.time_base, q.pict_type = n, Fraction(1, 24), 0
                n += 1
                for p in v.encode(q): s.mux(p)
            if com_som: faixas.append(som(x["f"], HZ // 24 if x["segue"] else 0, (n - n0) * HZ // 24))
        for p in v.encode(): s.mux(p)
        if com_som:
            t = np.concatenate(faixas, axis=1)
            for i in range(0, t.shape[1], 1024):
                q = av.AudioFrame.from_ndarray(np.ascontiguousarray(t[:, i:i + 1024]), format="fltp", layout="stereo")
                q.sample_rate, q.pts, q.time_base = HZ, i, Fraction(1, HZ)
                for p in a.encode(q): s.mux(p)
            for p in a.encode(): s.mux(p)
    os.replace(tmp, c["para"]); print(json.dumps({"segundos": n / 24, "som": com_som}))
elif c["op"] == "leve":
    for lado, passo, qual in ((640, 2, 68), (480, 3, 60), (400, 4, 50), (320, 6, 45)):   # a conversa guarda isto em texto: nunca mais de 3,5 MB
        fs = []
        for k, q in enumerate(quadros(c["de"])):
            if k % passo == 0:
                e = lado / max(q.width, q.height); fs.append(q.to_image(width=round(q.width * e / 2) * 2, height=round(q.height * e / 2) * 2))
        fs[0].save(c["para"], format="WEBP", save_all=True, append_images=fs[1:], duration=round(1000 * passo / 24), loop=0, quality=qual, method=2)
        if os.path.getsize(c["para"]) < 3_500_000: break
    print("{}")
'''


def _conversa_de(pedido, metadata) -> str:
    """Pasta dos ficheiros desta conversa em IA-Local-ficheiros (a mesma do filtro): o MP4 posto la aparece na app e no chat web."""
    try:
        cid = str(pedido.headers.get("x-ia-local-conversa") or "") if pedido is not None else ""
    except Exception:
        cid = ""
    cid = cid if re.fullmatch(r"(app-)?[A-Za-z0-9-]{8,60}", cid) else ""
    cid = cid or str((metadata or {}).get("ia_local_conversa") or (metadata or {}).get("chat_id") or "")
    limpo = lambda c: "web-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", c).strip("-._") or "x")[:40]
    if not cid:
        return ""
    try:   # conversa comecada no telemovel e continuada no portatil
        par = json.loads((Path.home() / "IA-Local-pessoal" / "conversas.json").read_text(encoding="utf-8")).get(cid)
        if par and not (Path.home() / "IA-Local-ficheiros" / limpo(cid)).is_dir():
            return limpo("app-" + par)
    except Exception:
        pass
    return limpo(cid)


def _entregar(f: Path, conversa: str, titulo: str = "") -> str:
    """Copia o MP4 para os ficheiros da conversa. Devolve o endereco para o abrir no chat do portatil ('' no telemovel, que o vai buscar sozinho)."""
    if not conversa or f.suffix.lower() != ".mp4":
        return ""
    try:
        d = Path.home() / "IA-Local-ficheiros" / conversa
        d.mkdir(parents=True, exist_ok=True)
        tel = conversa.startswith("web-app-")
        if not (d / "_conversa.json").exists():
            (d / "_conversa.json").write_text(json.dumps({"titulo": titulo[:60] or "Vídeo", "origem": "telemovel" if tel else "portatil"}, ensure_ascii=False), encoding="utf-8")
        import shutil
        shutil.copy2(f, d / f.name)
        return "" if tel else f"http://localhost:8765/f/{conversa}/{f.name}"
    except OSError:
        return ""


def _ler_filme(pasta) -> dict:
    try:
        return json.loads((_FILMES / pasta / "filme.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar_filme(j: dict) -> None:
    f = _FILMES / j["pasta"] / "filme.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.with_suffix(".tmp").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    f.with_suffix(".tmp").replace(f)


def _ultimo_filme(conversa: str, msgs: list) -> dict:
    """O filme desta conversa: pelo que esta escrito nela ou, se a resposta se perdeu com a ligacao, pela conversa guardada no filme."""
    for m in reversed(msgs):
        if m.get("role") == "assistant":
            achados = re.findall(r"\bfilme-\d{8}-\d{6}\b", _DATA_URI.sub("", _texto(m)))
            for p in reversed(achados):
                if j := _ler_filme(p):
                    return j
    if conversa and _FILMES.is_dir():
        for d in sorted(_FILMES.glob("filme-*"), reverse=True)[:15]:
            if d.is_dir() and (j := _ler_filme(d.name)).get("conversa") == conversa:
                return j
    return {}


def _guiao(intro: str, cenas: list) -> str:
    """Ficha fixa das personagens, do sitio e do estilo, em ingles. Vai igual em todas as cenas: e o que faz o heroi parecer o mesmo."""
    r = _perguntar("You prepare the look sheet of a short film made of separate AI video clips. " + _PT_EN + " From the scenes, write in English, in 40 to 90 words, only what must look the SAME in every clip: "
                   "each recurring character (species or age and build, hair or fur, exact clothes and colors), recurring objects and place, visual style, time of day. Characters are invented: no real names of people. "
                   "No actions, no camera, no scene numbers. Reply with the text only.", (intro + "\n" + "\n".join(f"{c['n']}. {c['texto']}" for c in cenas))[:5000], 220, 0.2)
    return re.sub(r"\s+", " ", r).strip(' "')[:700]


def _texto_da_cena(j: dict, k: int) -> str:
    c, antes, ltx = j["cenas"][k], j["cenas"][k - 1]["texto"] if k else "", j.get("motor") == "ltx"
    som = (" The generator also creates the SOUND: after the action, describe the ambient sounds and effects that are heard, in order. Dialogue: copy every line the user wrote between quotes exactly as it is, in Portuguese, "
           "between quotes, and say who speaks and how the voice sounds (European Portuguese accent). If the scene has no line between quotes, nobody speaks. No music unless the user asks for it." if ltx else " No sound.")
    r = _perguntar(f"You write the prompt of ONE 5-second clip for the video generator {'LTX-2.3' if ltx else 'Wan 2.2'}. " + _PT_EN + " Reply in English only" + (" (except the quoted lines)" if ltx else "") +
                   ", one paragraph of 60 to 110 words in natural sentences: start with who or what is in the frame, "
                   "then one clear and simple movement from start to end, the place, the camera (static, slow pan or tracking) and the light, with natural exposure. The generator knows nothing about the other clips: whenever something "
                   "from the look sheet appears, describe it again with the same words. Only what happens in THIS scene. No text on screen, no cuts, no scene numbers." + som + "\nLOOK SHEET: " + (j["ficha"] or j["intro"] or "none") +
                   ("\nPREVIOUS SCENE (only for context" + ("; this clip starts exactly on its last frame, so continue the same shot" if c["segue"] else "") + "): " + antes[:400] if antes else ""),
                   "Scene: " + c["texto"], 340, 0.3)
    r = re.sub(r"\s+", " ", r).strip()
    r = r if len(r) > 20 else f"{c['texto']}. {j['ficha'] or j['intro']}"
    if ltx:   # as falas sao as do Rui, palavra por palavra
        for f in _FALAS.findall(c["texto"]):
            if f not in r:
                r += f' The character says in European Portuguese: "{f}"'
    return _desporto(r, c["texto"])


def _dizer(t: str) -> None:
    _FILME["linhas"].append(t)


def _acordado(sim: bool) -> None:
    """O portatil nao adormece a meio de um filme."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if sim else 0x80000000)
    except Exception:
        pass


def _minutos(s: float) -> str:
    m = max(1, round(s / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}"


def _fazer_filme(j: dict) -> None:
    """Faz as cenas que faltam e une tudo. Corre na thread do filme e escreve o andamento em _FILME['linhas']."""
    pasta, cenas = _FILMES / j["pasta"], j["cenas"]
    ficheiro = lambda c: pasta / c["f"] if c.get("f") else None
    faltam = [k for k, c in enumerate(cenas) if not (ficheiro(c) and ficheiro(c).is_file())]
    pausado, erro = False, ""
    try:
        if faltam:
            _acordado(True)
            if not j.get("ficha"):
                j["ficha"] = _guiao(j["intro"], cenas)
            for k in faltam:
                if not cenas[k].get("prompt"):
                    cenas[k]["prompt"] = _texto_da_cena(j, k)
            _gravar_filme(j)
            _libertar_texto()
            pausado, apertada = _preparar_placa(95)
            if pausado:
                _dizer("*(O Qwen4 fica em pausa até o filme acabar e volta sozinho.)*\n\n")
            foto = (pasta / "inicio.png").read_bytes() if (pasta / "inicio.png").is_file() else b""
            if foto and 0 in faltam and (razao := _pode_animar(foto, j["intro"] + " " + cenas[0]["texto"])):
                _dizer(razao)
                return
            tempos = []
            for i, k in enumerate(faltam):
                if _FILME["parar"]:
                    break
                c, t0 = cenas[k], time.time()
                try:
                    if pausado:
                        _PAUSA.write_text(str(int(t0) + 95 * 60), encoding="utf-8")   # a bandeja nao religa o Qwen4 a meio
                except OSError:
                    pass
                anterior = ficheiro(cenas[k - 1]) if k and c["segue"] else None
                inicio = foto if k == 0 else b""
                if anterior and anterior.is_file():
                    _ajudante({"op": "ultima", "de": str(anterior), "para": str(pasta / "_ligar.png")})
                    inicio = (pasta / "_ligar.png").read_bytes()
                inicio = _carregar_comfy(inicio) if inicio else ""
                if j.get("motor") == "ltx":
                    if not (cfg := _ltx()):
                        raise RuntimeError("o LTX-2.3 já não está instalado")
                    wf = _fluxo_ltx(cfg, j["opcoes"], c["prompt"], c["quadros"], foto, inicio)
                else:
                    wf = json.loads((Path.home() / "ComfyUI" / "workflows-ia" / "wan22-ti2v-5b.json").read_text(encoding="utf-8"))
                    _afinar_video(wf, j["opcoes"], c["prompt"], foto)
                    wf["7"]["inputs"]["length"] = c["quadros"]
                    if "31" not in wf:
                        raise RuntimeError("este ComfyUI não grava em MP4: corre o instalador da IA Local para o atualizar")
                    wf.pop("10"), wf.pop("32", None)
                    if inicio:
                        wf["20"] = {"class_type": "LoadImage", "inputs": {"image": inicio}}
                        wf["7"]["inputs"]["start_image"] = ["20", 0]
                _dizer(f"\n**Cena {k + 1} de {len(cenas)}**: {c['texto'][:90]}{'…' if len(c['texto']) > 90 else ''}\n")
                saida = None
                limite = _limite_cena(j.get("motor") or "wan", _modo_video(j["opcoes"]), c["quadros"])
                for tipo, v in _executar(wf, limite, f"A gerar a cena {k + 1}..."):
                    if tipo == "p":
                        _dizer(v)
                    else:
                        saida = v
                bom = next((x for x in saida or [] if str(x["filename"]).lower().endswith(".mp4")), None)
                if _FILME["parar"] and not bom:
                    break
                if not bom:
                    raise RuntimeError("o ComfyUI não devolveu o vídeo")
                anterior_f = ficheiro(c)   # a cena antiga (refazer so muda o nome, nunca apaga sozinho): tirar do disco
                c["f"] = f"cena-{k + 1:02d}-{time.strftime('%H%M%S')}.mp4"
                ficheiro(c).write_bytes(_bytes(bom))
                if anterior_f and anterior_f != ficheiro(c) and anterior_f.is_file():
                    anterior_f.unlink(missing_ok=True)
                _gravar_filme(j)
                tempos.append(time.time() - t0)
                _anotar_tempo(j.get("motor") or "wan", _modo_video(j["opcoes"]), tempos[-1], c["quadros"])
                resto = len(faltam) - i - 1
                _dizer(f"Cena {k + 1} pronta em {_minutos(tempos[-1])}." + (f" Faltam {resto}, cerca de {_minutos(resto * sum(tempos) / len(tempos))}." if resto else "") + "\n")
    except Exception as e:
        erro = str(e)[:400]
    finally:
        _acordado(False)
        if faltam:
            _libertar_comfy()
            _retomar_qwen(pausado)
    prontas = [c for c in cenas if ficheiro(c) and ficheiro(c).is_file()]
    por = len(cenas) - len(prontas)
    if _FILME["parar"] and por:
        _dizer(f"\nParei o filme. {len(prontas)} de {len(cenas)} cenas ficaram guardadas: escreve «continua» para fazer as que faltam.\n")
    elif erro and por:
        _dizer(f"\nNão consegui acabar o filme: {erro}\n\n{len(prontas)} de {len(cenas)} cenas ficaram guardadas: escreve «continua» para fazer as que faltam.\n")
    if not prontas or por and _FILME["parar"]:
        return
    try:
        _dizer("\nA unir as cenas...\n" if len(prontas) > 1 else "\nA preparar o vídeo...\n")
        # o nome muda a cada montagem: o telemovel e o browser nao ficam com a versao antiga
        antiga = j.get("final")
        final = _FILMES / f"{j['pasta']}{'-parcial' if por else ''}-v{j.get('versao', 0) + 1}.mp4"
        feito = _ajudante({"op": "unir", "para": str(final), "de": [{"f": str(ficheiro(c)), "segue": bool(c["segue"] and i and cenas.index(c) and prontas[i - 1] is cenas[cenas.index(c) - 1])} for i, c in enumerate(prontas)]})
        leve = pasta / "_leve.webp"
        _ajudante({"op": "leve", "de": str(final), "para": str(leve)})
        j.update(versao=j.get("versao", 0) + 1, final=final.name, segundos=feito["segundos"], som=bool(feito.get("som")), entregue=False)
        _gravar_filme(j)
        if antiga and antiga != final.name:   # a montagem antiga fica sem utilidade: nao se acumulam versoes no disco
            (_FILMES / antiga).unlink(missing_ok=True)
    except Exception as e:
        _dizer(f"\nAs cenas estão feitas, mas não consegui uni-las: {str(e)[:300]}\nEstão em IA Local > Videos > {j['pasta']}. Escreve «continua» para tentar unir outra vez.\n")


def _mostrar_filme(j: dict):
    pasta, final = _FILMES / j["pasta"], _FILMES / str(j.get("final") or "-")
    if not final.is_file():
        return
    n, u = sum(1 for c in j["cenas"] if c.get("f")), _entregar(final, j.get("conversa") or "", j["cenas"][0]["texto"])
    if (pasta / "_leve.webp").is_file():
        yield "\n![filme](data:image/webp;base64," + base64.b64encode((pasta / "_leve.webp").read_bytes()).decode() + ")\n"
    yield f"\n**Filme pronto:** {n} cena{'s' if n > 1 else ''}, {round(j.get('segundos') or 0)} segundos{', com som' if j.get('som') else ''}. "
    if j.get("som"):
        yield "A cópia que vês aqui é muda: o som está no MP4. "
    yield (f"[Abrir o MP4 com a qualidade toda]({u})" if u else "O MP4 com a qualidade toda vai para os ficheiros desta conversa.") + f"\nNo portátil: IA Local > Videos > {final.name}\n"
    yield f"\nPara mudar só uma parte: «refaz a cena 2: …», «cena {len(j['cenas']) + 1}: …» para acrescentar, ou «tira a cena 3».\n"
    if getattr(_ligacao, "viva", {"v": True})["v"]:
        j["entregue"] = True
        _gravar_filme(j)


def _seguir_filme(j: dict, desde: int = 0):
    """Mostra o andamento do filme que esta a ser feito, ate acabar."""
    i = desde
    while True:
        fim = _FILME["fim"]
        while i < len(_FILME["linhas"]):
            yield _FILME["linhas"][i]
            i += 1
        if fim or _FILME["pasta"] != j["pasta"]:
            break
        if not getattr(_ligacao, "viva", {"v": True})["v"]:
            return   # ja ninguem esta a ouvir; o filme continua
        time.sleep(1)
    novo = _ler_filme(j["pasta"])
    if novo.get("final") and not novo.get("entregue"):
        yield from _mostrar_filme(novo)


def _arrancar_filme(j: dict):
    with _FILME["l"]:
        if not _FILME["fim"]:
            yield f"Já está um filme a ser feito ({_FILME['pasta']}). Espera que acabe ou escreve «para o filme» nessa conversa."
            return
        _FILME.update(pasta=j["pasta"], conversa=j.get("conversa") or "", linhas=[], fim=False, parar=False)
    j["entregue"] = True   # o que estava pronto antes ja foi mostrado; so a montagem nova se entrega
    _gravar_filme(j)

    def correr():
        try:
            _fazer_filme(j)
        except Exception as e:
            _dizer(f"\nErro: {type(e).__name__}: {str(e)[:300]}\n")
        finally:
            _FILME["fim"] = True
    threading.Thread(target=correr, daemon=True).start()
    yield from _seguir_filme(j)


_PARAR_FILME = re.compile(r"^\W*(para|p[aá]ra|parar|cancela\w*|interrompe\w*|desiste)\b.{0,25}$", re.IGNORECASE)
_CONTINUAR_FILME = re.compile(r"^\W*(continu\w*|retoma\w*|acaba\w*|termina\w*|(mostra|une|junta|monta|v[eê]|quero ver|faz)(-me)?( (tudo|outra vez|de novo|o (filme|resultado|v[ií]deo)|as cenas))*|ent[aã]o|(e |como )*(est[aá]|vai|ficou)( .{0,30})?|j[aá] est[aá]( \w+)?|falta muito|o filme)( (o|do) filme)?\W*$", re.IGNORECASE)
_TIRAR_CENA = re.compile(r"\b(tira|retira|apaga|remove|elimina|corta)\w*\s+(a\s+)?" + _NOME_CENA + r"\s*(\d{1,2})\b", re.IGNORECASE)
_REFAZER_CENA = re.compile(r"\b(refa[zç]\w*|repete\w*|faz\w*|muda\w*|altera\w*|corrig\w*|troca\w*|melhora\w*|na|a)\s+(?:de novo\s+|outra vez\s+)?(?:a\s+|na\s+)?" + _NOME_CENA + r"\s*(\d{1,2})\b\s*(\([^)\n]{1,60}\))?\s*[:,.–-]?\s*", re.IGNORECASE)
# "cria mais duas cenas", sem dizer o que la vai: inventa-se a continuar a historia (ao contrario de "Cena 4: ...", que ja traz o texto)
_NUM_PT = {"uma": 1, "um": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4, "cinco": 5, "seis": 6}
_MAIS_CENAS = re.compile(r"\bmais\s+(uma|um|dois|duas|tr[eê]s|quatro|cinco|seis|\d{1,2})\s*" + _NOME_CENA + r"s?\b", re.IGNORECASE)
# Pedido aberto de continuacao/adicao, sem numero de cena nem "mais N cenas" ("adiciona uma cena de perseguicao",
# "continua a historia com um final feliz", "mete mais acao"): o texto a seguir ao verbo e a direcao da cena nova,
# em vez de se inventar as cegas. So conta quando _CONTINUAR_FILME nao apanhou a mensagem toda (senao e só "continua").
_ACRESCENTA_LIVRE = re.compile(r"^\W*(continu\w*|acrescenta\w*|adiciona\w*|mete\w*|p[oõ]e\w*|inclui\w*|junta\w*)\b", re.IGNORECASE)


def _numero_pt(s: str) -> int:
    return _NUM_PT.get(s.lower()) or (int(s) if s.isdigit() else 2)


def _inventar_cenas(j: dict, n: int, direcao: str = "") -> list:
    """O pedido nao diz o que acontece nas cenas novas (ou diz em texto livre, em 'direcao'): inventa-se a continuar a acao, no mesmo sitio, personagens e estilo."""
    resumo = "\n".join(f"{c['n']}. {c['texto']}" for c in j["cenas"])
    extra = f" The user asked for this direction for the new scene(s): {direcao.strip()!r}. Follow it, while keeping the same place, characters and style." if direcao.strip() else ""
    r = _perguntar("You continue a short AI-generated film made of separate clips. " + _PT_EN +
                   f" Given the look sheet and the scenes so far, invent exactly {n} new consecutive scene beats that continue the action, "
                   "in the SAME place, characters and style." + extra + " Reply in European Portuguese, one short beat per line (a simple action, under 20 words each), "
                   "no numbering, no extra text, nothing else before or after.",
                   "LOOK SHEET: " + (j.get("ficha") or j.get("intro") or "nenhuma") + "\nCENAS ATE AGORA:\n" + resumo[-3000:], 260, 0.6)
    linhas = [re.sub(r"^\W+", "", l).strip() for l in r.splitlines() if l.strip()]
    linhas = (linhas + [f"A ação continua naturalmente"] * n)[:n]
    return linhas


def _mais_cenas(j: dict, n: int, direcao: str = ""):
    """Acrescenta n cenas novas, inventadas (ou guiadas por 'direcao') a continuar o filme, e volta a unir."""
    cenas = j["cenas"]
    n = max(0, min(n, _CENAS_MAX - len(cenas)))
    if n <= 0:
        yield f"O filme já tem o máximo de {_CENAS_MAX} cenas."
        return
    for t in _inventar_cenas(j, n, direcao):
        cenas.append({"n": len(cenas) + 1, "texto": t[:1200], "segue": True, "quadros": 121})
    yield f"Vou {'seguir essa ideia e ' if direcao.strip() else 'imaginar e '}acrescentar {n} cena{'s' if n > 1 else ''}, a continuar o filme no mesmo estilo.\n\n*{j['pasta']}*\n\n"
    yield from _arrancar_filme(j)


def _filme(pedido: str, msgs: list, body: dict, conversa: str, com_som: bool = False):
    """Trata do pedido se for de um filme por cenas; devolve None se for um video simples."""
    intro, cenas = _cenas(pedido)
    j = _ultimo_filme(conversa, msgs)
    a_correr = bool(j) and not _FILME["fim"] and _FILME["pasta"] == j["pasta"]
    if len(cenas) >= 2:
        # A mesma mensagem outra vez porque a ligacao caiu: mostra-se o andamento, nao se comeca outro
        if j and j.get("pedido") == pedido.strip() and (a_correr or not j.get("entregue")):
            return _seguir_filme(j) if a_correr else _mostrar_filme(j) if j.get("final") else _arrancar_filme(j)
        return _filme_novo(pedido, intro, cenas, msgs, body, conversa, _motor_video(pedido, com_som))
    # Um so video com som usa o mesmo caminho: um filme de uma cena
    simples = lambda: _filme_novo(pedido, "", [{"n": 1, "texto": pedido.strip()[:1200], "segue": False, "quadros": _quadros(pedido) if _SEGUNDOS.search(pedido) else 121}],
                                  msgs, body, conversa, "ltx") if _motor_video(pedido, com_som) == "ltx" else None
    if not j:
        return simples()
    if j.get("pedido") == pedido.strip() and (a_correr or not j.get("entregue")):
        return _seguir_filme(j) if a_correr else _mostrar_filme(j) if j.get("final") else _arrancar_filme(j)
    if _PARAR_FILME.match(pedido):
        return _parar_filme(a_correr)
    m, tira, mais = _REFAZER_CENA.search(pedido), _TIRAR_CENA.search(pedido), _MAIS_CENAS.search(pedido)
    continua_cheio = _CONTINUAR_FILME.match(pedido)
    livre = _ACRESCENTA_LIVRE.match(pedido) if not continua_cheio else None
    if not (cenas or m or tira or mais or continua_cheio or livre):
        return simples()
    if a_correr:
        return _seguir_filme(j)
    if tira:
        return _mudar_filme(j, int(tira[3]), None, False)
    if cenas:
        return _mudar_filme(j, cenas[0]["n"], cenas[0], False)
    if mais:
        return _mais_cenas(j, _numero_pt(mais[1]))
    if m:
        texto = re.sub(r"\s+", " ", pedido[m.end():]).strip()
        return _mudar_filme(j, int(m[2]), {"texto": texto, "segue": int(m[2]) > 1 and not _CORTE.search(m[3] or ""), "quadros": 0}, True)
    if livre:
        return _mais_cenas(j, 1, re.sub(r"\s+", " ", pedido[livre.end():]).strip())
    if j.get("final") and all(c.get("f") for c in j["cenas"]) and (_FILMES / j["final"]).is_file() and not j["final"].startswith(j["pasta"] + "-parcial"):
        return _mostrar_filme(j)
    return _arrancar_filme(j)


def _parar_filme(a_correr: bool):
    if not a_correr:
        yield "Não há nenhum filme a ser feito nesta conversa."
        return
    _FILME["parar"] = True
    try:
        httpx.post(f"{COMFY}/interrupt", json={}, timeout=10)
    except Exception:
        pass
    for _ in range(60):
        if _FILME["fim"]:
            break
        time.sleep(1)
    yield "Parei o filme. As cenas já feitas ficaram guardadas: escreve «continua» para fazer as que faltam."


def _filme_novo(pedido: str, intro: str, cenas: list, msgs: list, body: dict, conversa: str, motor: str = "wan"):
    if len(cenas) > _CENAS_MAX:
        yield f"São {len(cenas)} cenas e o máximo por filme são {_CENAS_MAX}. Divide em dois filmes, ou junta cenas."
        return
    if not _FILME["fim"]:
        yield f"Já está um filme a ser feito ({_FILME['pasta']}). Espera que acabe ou escreve «para o filme» nessa conversa."
        return
    for bocado in range(0, len(pedido), 1400):   # a verificacao le 1500 caracteres de cada vez
        if razao := _pode_filmar(pedido[bocado:bocado + 1500]):
            yield razao
            return
    for k, c in enumerate(cenas):
        c["n"] = k + 1
    cenas[0]["segue"] = False
    ult = next((m for m in reversed(msgs) if m.get("role") == "user"), {})
    fotos = _imagens_anexadas(body, msgs) or (_imagens_da_conversa([ult]) if ult else []) or (_imagens_da_conversa(msgs) if len(cenas) == 1 and _ANIMAR.search(pedido) else [])
    j = {"pasta": time.strftime("filme-%Y%m%d-%H%M%S"), "conversa": conversa, "pedido": pedido.strip(), "intro": intro, "opcoes": intro if len(cenas) > 1 else pedido, "ficha": "", "cenas": cenas, "motor": motor}
    (_FILMES / j["pasta"]).mkdir(parents=True, exist_ok=True)
    if fotos:
        (_FILMES / j["pasta"] / "inicio.png").write_bytes(_direita(fotos[0]))
    _gravar_filme(j)
    varias = len(cenas) > 1
    seg = round(sum(c["quadros"] for c in cenas) / 24)
    yield ((f"Vou fazer um filme com {len(cenas)} cenas (~{seg} segundos) e uni-las no fim" if varias else f"Vou fazer um vídeo de {seg} segundos") + (", **com som** (LTX-2.3). " if motor == "ltx" else ". ") +
           _quanto_demora(motor, _modo_video(j["opcoes"]), len(cenas)) +
           ("\n\n*(Pediste som, mas o gerador que o faz, o LTX-2.3, não está instalado: sai sem som. Instala-se em Portátil › Escolher modelos › comfyui:ltx-2.3-som.)*" if motor == "wan" and _COM_SOM.search(pedido) and not _SEM_SOM.search(pedido) else "") +
           f"\n\nPodes sair da app: o filme continua no portátil e basta escreveres «continua» para o veres. Para o cancelar, «para o filme».\n\n*{j['pasta']}*\n\n")
    yield from _arrancar_filme(j)


def _mudar_filme(j: dict, n: int, nova: dict | None, juntar: bool):
    """Refaz (ou tira, ou acrescenta) uma cena e volta a unir. As que continuam a partir dela refazem-se tambem."""
    cenas, pasta = j["cenas"], _FILMES / j["pasta"]

    def _largar_f(c: dict) -> None:
        # a cena vai ser refeita: a tentativa antiga ja nao serve para nada, e nao se acumula no disco
        if c.get("f"):
            (pasta / c["f"]).unlink(missing_ok=True)
        c.pop("f", None)
    if n < 1 or n > len(cenas) + (0 if nova is None or juntar else 1) or n > _CENAS_MAX:
        yield f"O filme tem {len(cenas)} cenas. Diz-me uma de 1 a {len(cenas)}" + ("." if nova is None or juntar else f", ou a {len(cenas) + 1} para acrescentar.")
        return
    if nova is None and len(cenas) == 1:
        yield "Só resta uma cena no filme."
        return
    if nova and nova["texto"] and (razao := _pode_filmar(nova["texto"])):
        yield razao
        return
    if nova is None:
        tirada = cenas.pop(n - 1)
        if tirada.get("f"):
            (pasta / tirada["f"]).unlink(missing_ok=True)
        partir = n - 1
        cenas[0]["segue"] = False
    else:
        if n > len(cenas):
            cenas.append(dict(nova, n=n))
        else:
            c = cenas[n - 1]
            if juntar:   # "refaz a cena 2: agora de noite" muda o que la esta; sem mais nada, so outra tentativa
                if nova["texto"]:
                    c["texto"] = f"{c['texto']} (Alteração pedida, que manda sobre o resto: {nova['texto']})"[:1500]
                c["segue"] = n > 1 and (c["segue"] or nova["segue"])
            else:
                c.update(texto=nova["texto"], segue=n > 1 and nova["segue"], quadros=nova["quadros"])
            _largar_f(c)
            if nova["texto"]:
                c.pop("prompt", None)
        partir = n
    while partir < len(cenas) and partir > 0 and cenas[partir]["segue"]:
        _largar_f(cenas[partir])
        partir += 1
    for k, c in enumerate(cenas):
        c["n"] = k + 1
    faltam = sum(1 for c in cenas if not c.get("f"))
    yield (f"Vou {'tirar' if nova is None else 'fazer'} a cena {n} e unir outra vez o filme." + (f" São {faltam} cenas a gerar." if faltam > 1 else "") + f" As outras ficam como estão.\n\n*{j['pasta']}*\n\n")
    yield from _arrancar_filme(j)


class Pipe:
    def __init__(self):
        self.id = "ia_local_media"
        self.name = "IA Local: "

    def pipes(self):
        return ([{"id": "flux3", "name": "FLUX 3 (criar e editar imagens)"}] if _flux3() else []) + [
            {"id": "imagem_auto", "name": "Imagem (automática: escolhe a melhor para o pedido)"},
            {"id": "imagem", "name": "Imagem (rápida)"},
            {"id": "imagem_flux", "name": "Imagem Flux (melhor qualidade, ~1 min)"},
            {"id": "editar", "name": "Editar imagem (Qwen-Image-Edit, estilo Nano Banana)"},
            {"id": "video", "name": "Vídeo (Wan 2.2)"},
        ] + ([{"id": "video_som", "name": "Vídeo com som (LTX-2.3)"}] if _ltx() else [])

    async def pipe(self, body: dict, __task__=None, __request__=None, __metadata__=None):
        ult = next((m for m in reversed(body.get("messages") or []) if m.get("role") == "user"), {})
        if _tarefa(body, _texto(ult), __task__):
            # O titulo e as sugestoes sao texto. Antes cada um destes pedidos gerava uma imagem as escondidas e desligava o Qwen4
            import asyncio
            return await asyncio.to_thread(_perguntar, "Responde exatamente no formato pedido, sem mais texto.", _DATA_URI.sub("(imagem)", _texto(ult))[-6000:], 400)
        return _em_fundo(self._pipe_sync, body, _conversa_de(__request__, __metadata__ or body.get("metadata")))

    def _pipe_sync(self, body: dict, conversa: str = ""):
        msgs = body.get("messages", [])
        pedido = ""
        for m in reversed(msgs):
            if m.get("role") == "user":
                pedido = _texto(m)
                break
        modelo = str(body.get("model", ""))
        if not pedido:
            return "Escreve o que queres gerar."
        try:
            httpx.get(f"{COMFY}/system_stats", timeout=5).raise_for_status()
        except Exception:
            return "O ComfyUI nao esta a correr. Liga-o pelo icone 'Imagens' junto ao relogio e tenta outra vez."
        if modelo.endswith(("video", "video_som")):
            return self._video(pedido, msgs, body, conversa, modelo.endswith("video_som"))
        ult = next((m for m in reversed(msgs) if m.get("role") == "user"), {})
        tem_foto = isinstance(ult.get("content"), list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in ult["content"])
        if modelo.endswith("editar") or tem_foto:   # com uma foto na mensagem e para a editar: os outros modelos ignoravam-na
            f3 = _flux3()   # "Editar imagem" continua a usar o Qwen-Image-Edit, para se poderem comparar os dois
            qwen = (Path.home() / "ComfyUI" / "workflows-ia" / "qwen-edit.json").exists()
            return self._editar(pedido, msgs, body, f3 if f3 and (not modelo.endswith("editar") or not qwen) else None)
        antes = _anteriores(msgs)
        # Ja ha uma imagem nesta conversa: "corrige os numeros", "so uma vez a frase", "melhora" sao para a mudar, nao para desenhar outra
        editor = _flux3() or (Path.home() / "ComfyUI" / "workflows-ia" / "qwen-edit.json").exists()
        if editor and antes and not _NOVA.search(pedido) and _imagens_da_conversa(msgs):
            return self._editar(pedido, msgs, body, _flux3(), modelo)
        if modelo.endswith("imagem_flux"):
            return self._imagem_flux(pedido, antes)
        if modelo.endswith("flux3") and _flux3():
            return self._imagem_flux(pedido, antes, None, _flux3())
        if modelo.endswith("imagem_auto"):
            return self._imagem_auto(pedido, antes)
        return self._imagem(pedido, antes)

    def _imagem_auto(self, pedido: str, antes: list):
        """Cenas com varios elementos, posicoes ou texto num objeto vao para o Flux, que segue muito melhor o que se pede; o resto fica no rapido."""
        yield "A perceber o pedido...\n\n"
        plano = _plano_criar(pedido, antes)
        rapido = re.search(r"\b(r[aá]pid[oa]|depressa)\b", pedido, re.IGNORECASE)
        melhor = re.search(r"\b(alta|m[aá]xima|mais|melhor|boa) qualidade\b|\bflux\b", pedido, re.IGNORECASE)
        f3 = _flux3()   # segue muito melhor o pedido e demora o mesmo: com ele instalado, o rapido so quando e pedido
        if f3 and not rapido or (f3 or (Path.home() / "ComfyUI" / "workflows-ia" / "flux-schnell-gguf.json").exists()) and (melhor or plano["complexo"] and not rapido):
            yield from self._imagem_flux(pedido, antes, plano, f3)
        else:
            yield from self._imagem(pedido, antes, plano)

    def _imagem(self, pedido: str, antes: list | None = None, plano: dict | None = None):
        yield "A preparar o pedido e a gerar a imagem...\n\n"
        original, plano = pedido, plano or _plano_criar(pedido, antes)
        textos, (w, h) = plano["textos"], FORMATOS[plano["formato"]]
        pedido = plano["prompt"]
        wf = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": _ckpt()}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": pedido, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": (plano["evitar"] + ", " if plano["evitar"] else "") + "blurry, low quality, watermark, distorted, extra limbs, bad anatomy" + ("" if plano["no_objeto"] else ", text, letters, words, typography, signature, logo") + (", american football, helmets, rugby ball" if "association football" in pedido else ""), "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
            "5": {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
                "seed": secrets.randbelow(2**31 - 1) + 1, "steps": 8, "cfg": 2.0,
                "sampler_name": "dpmpp_sde", "scheduler": "karras", "denoise": 1.0}},
            "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "IA-Local"}},
        }
        yield (f"*Percebi: {plano['resumo']}*\n\n" if plano["resumo"] else "") + f"*Desenho: {pedido}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if textos else "")
        _libertar_texto()
        try:
            saida = None
            for tipo, v in _executar(wf, 300, "A gerar a imagem..."):
                if tipo == "r":
                    saida = v
            limpa = _bytes(saida[0])
            png = _com_texto(limpa, textos, original)
            _guardar_base(png, limpa, textos, original)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"imagem-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"Nao consegui gerar a imagem: {e}"
        finally:
            _libertar_comfy()

    def _imagem_flux(self, pedido: str, antes: list | None = None, plano: dict | None = None, f3: dict | None = None):
        caminho = Path.home() / "ComfyUI" / "workflows-ia" / "flux-schnell-gguf.json"
        if not f3 and not caminho.exists():
            yield "O Flux nao esta instalado. Corre o instalador da IA Local e marca 'Imagens de alta qualidade (Flux.1 schnell)'."
            return
        yield f"A preparar o pedido e a gerar a imagem com o {'FLUX 3' if f3 else 'Flux'} (cerca de 1 minuto)...\n\n"
        original, plano = pedido, plano or _plano_criar(pedido, antes)
        textos, (w, h) = plano["textos"], FORMATOS[plano["formato"]]
        pedido = plano["prompt"]
        if f3:
            wf = _fluxo_flux3(f3, pedido, [], (w, h))
        else:
            wf = json.loads(caminho.read_text(encoding="utf-8"))
            wf["4"]["inputs"]["text"] = pedido
            wf["6"]["inputs"]["width"], wf["6"]["inputs"]["height"] = w, h
            wf["7"]["inputs"]["seed"] = secrets.randbelow(2**31 - 1) + 1
        yield (f"*Percebi: {plano['resumo']}*\n\n" if plano["resumo"] else "") + f"*Desenho: {pedido}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if textos else "")
        _libertar_texto()
        pausado, _ = _preparar_placa(20)   # liberta a placa, poe o Qwen4 em pausa, mede o que sobra livre
        try:
            if pausado:
                yield "*(O Qwen4 fica em pausa enquanto desenho e volta sozinho no fim.)*\n\n"
            saida = None
            for tipo, v in _executar(wf, 900, "A gerar a imagem..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            limpa = _bytes(saida[0])
            png = _com_texto(limpa, textos, original)
            _guardar_base(png, limpa, textos, original)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"flux-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"Nao consegui gerar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)

    def _editar(self, pedido: str, msgs: list, body: dict, f3: dict | None = None, seguimento: str = ""):
        cfg_p = Path.home() / "ComfyUI" / "workflows-ia" / "qwen-edit.json"
        if not f3 and not cfg_p.exists():
            yield "O editor de imagens nao esta instalado. Corre o instalador da IA Local e marca 'Editor de imagens (Qwen-Image-Edit)'."
            return
        cfg = {} if f3 else json.loads(cfg_p.read_text(encoding="utf-8-sig"))
        imagens = ([] if seguimento else _imagens_anexadas(body, msgs)) or _imagens_da_conversa(msgs)
        base = _base_de(imagens[0]) if len(imagens) == 1 else None
        if imagens:
            yield f"A editar {len(imagens)} imagem(ns) (1-3 minutos)...\n\n"
        else:
            yield "Sem imagem anexada: vou criar uma imagem nova a partir do texto (1-3 minutos)...\n\n"
        # Primeiro o Qwen4 percebe o pedido (com os anteriores: "mais pequeno", "o outro"); sem resposta dele, valem as regras simples
        novo = _plano_criar(pedido, _anteriores(msgs)) if not imagens else None
        plano = _plano_editar(pedido, _anteriores(msgs), len(imagens)) if imagens else None
        if seguimento and (plano["nova"] if plano else not _CONTINUA.search(pedido)):
            yield "E outra imagem: vou desenha-la de novo.\n\n"
            if seguimento.endswith("imagem"):
                yield from self._imagem(pedido, _anteriores(msgs))
            else:
                yield from self._imagem_flux(pedido, _anteriores(msgs), None, None if seguimento.endswith("imagem_flux") else f3)
            return
        estilo = pedido
        so_texto_certo = bool(_SO_O_TEXTO.search(pedido))
        if base:
            # O texto desta imagem foi escrito pelo programa: edita-se o desenho limpo e volta a escrever-se o texto certo no fim
            imagens = [base["png"]]
            novos = plano["textos"] if plano else []
            troca = bool(novos) and not so_texto_certo and (_citados(pedido) or _SOBRE_TEXTO.search(pedido))
            finais = [] if (_TIRA_TEXTO.search(pedido) or _nao_quer_texto(pedido)) and not troca and not so_texto_certo else novos if troca else base["textos"]
            estilo = pedido + ". " + base["pedido"]
            if plano:
                ins = ". ".join(x.rstrip(" .") for x in plano["mudancas"] if not re.search(r"(?i)remove all (the )?(text|letters|words)|\b(phrase|title|caption|sentence)\b", x) and not
                                (_nao_quer_texto(pedido) and re.search(r"(?i)\b(text|letter(s|ing)?|words?|typography)\b", x)))
            elif re.search(r"\bmelhora\w*\b", pedido, re.IGNORECASE):
                ins = "Improve the picture: sharper details, cleaner shapes, correct anatomy and better light, with exactly the same content"
            else:
                ins = _traduzir_edicao(_so_a_cena(pedido)).rstrip(" .") if _so_a_cena(pedido) or not _SOBRE_TEXTO.search(pedido) else ""
                ins = ins or ("" if _SOBRE_TEXTO.search(pedido) else _traduzir_edicao(pedido).rstrip(" ."))
            letras = "" if re.search(r"(?i)\b(numbers?|numbering|letters?|written|reads?)\b", ins) else " Do not add any text, letters or signs."
            if so_texto_certo:   # queixou-se de letras a mais: sao as que o modelo desenhou
                ins = _LIMPAR_TUDO + (". " + ins if ins and ins != _LIMPAR_TUDO else "")
            plano = {"instrucao": ins + ". " + _MANTER["local"] + letras if ins else "", "textos": finais, "so_texto": not ins, "nova": False, "resumo": (plano or {}).get("resumo") or ""}
        elif plano and so_texto_certo and "Remove all text" not in plano["instrucao"]:
            plano["instrucao"], plano["so_texto"] = _LIMPAR_TUDO + ". " + (plano["instrucao"] or _MANTER["local"]), False
        resumo = (plano or novo or {}).get("resumo") or ""
        tam = FORMATOS[novo["formato"]] if novo else (1024, 1024)
        if resumo:
            yield f"*Percebi: {resumo}*\n\n"
        # Texto: num cartaz (titulo) o editor so apaga as letras erradas e o programa escreve as certas; numa camisola, placa, etc.
        # e o proprio editor que as desenha no sitio, com o texto exato em portugues
        textos = [] if plano or novo else _textos_da_imagem(pedido) if _COM_TEXTO.search(pedido) or _citados(pedido) else []
        por_cima = bool(textos) and not _NUM_OBJETO.search(pedido)
        if novo:
            textos, por_cima, pedido_en = novo["textos"], bool(novo["textos"]), novo["prompt"]
        elif plano:
            textos, por_cima, pedido_en = plano["textos"], bool(plano["textos"]), plano["instrucao"]
            if plano["so_texto"]:
                if len(imagens) == 1:
                    limpa = _direita(imagens[0])
                    png = _com_texto(limpa, textos, estilo)   # so escrever um texto: por cima da original, sem a redesenhar
                    _guardar_base(png, limpa, textos, estilo)
                    pasta = Path.home() / "Imagens IA"
                    pasta.mkdir(parents=True, exist_ok=True)
                    (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
                    yield (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if textos else "") + "![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
                    return
                pedido_en = "Combine the pictures into one single natural photo. " + _MANTER["combine"]
        elif por_cima and imagens:
            cena, velho = _so_a_cena(pedido), bool(_TEXTO_VELHO.search(_ASPAS.sub(" ", pedido)))
            if len(imagens) == 1 and not cena and not velho:
                # So escrever um texto na foto: escreve-se por cima da original, sem a redesenhar (imediato e a foto fica igual)
                png = _com_texto(_direita(imagens[0]), textos, pedido)
                pasta = Path.home() / "Imagens IA"
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
                yield f"*Texto na imagem: {' / '.join(textos)}*\n\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
                return
            pedido_en = ("Remove all text, letters, words and numbers from the image and fill those areas naturally with the surrounding background. " if velho else "")
            pedido_en += (_traduzir_edicao(cena).rstrip(" .") + ". " if cena else "") + "Keep everything else exactly the same. Do not add any text, letters or signs."
        else:
            pedido_en = _traduzir_edicao(pedido)
        yield f"*Instrucao usada: {pedido_en}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if por_cima else "")
        _libertar_texto()
        pausado, _ = _preparar_placa(20)   # liberta a placa, poe o Qwen4 em pausa, mede o que sobra livre
        try:
            if pausado:
                yield "*(O Qwen4 fica em pausa enquanto desenho e volta sozinho no fim.)*\n\n"
            nomes = [_carregar_comfy(b) for b in imagens]
            wf = _fluxo_flux3(f3, pedido_en, nomes, tam) if f3 else _fluxo_qwen_edit(cfg, pedido_en, nomes, bool(re.search(r"\b(alta|m[aá]xima|mais|melhor) qualidade\b", pedido, re.IGNORECASE)), tam)
            saida = None
            for tipo, v in _executar(wf, 900, "A processar..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            limpa = _bytes(saida[0])
            png = _com_texto(limpa, textos if por_cima else [], estilo)
            _guardar_base(png, limpa, textos if por_cima else [], estilo)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"\nNao consegui editar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)

    def _video(self, pedido: str, msgs: list | None = None, body: dict | None = None, conversa: str = "", com_som: bool = False):
        caminho = Path.home() / "ComfyUI" / "workflows-ia" / "wan22-ti2v-5b.json"
        if not caminho.exists() and not _ltx():
            yield "O gerador de vídeos não está instalado. Na app: menu › Portátil › Escolher modelos a instalar no portátil › comfyui:wan2.2-video (18 GB, sem som) ou comfyui:ltx-2.3-som (27 GB, com som). No computador: instalador da IA Local › Gerador de vídeos."
            return
        filme = _filme(pedido, msgs or [], body or {}, conversa, com_som)
        if filme is not None:
            yield from filme
            return
        if not _FILME["fim"]:
            yield f"Está um filme a ser feito ({_FILME['pasta']}) e a placa só dá para um de cada vez. Espera que acabe ou escreve «para o filme» na conversa dele."
            return
        wf = json.loads(caminho.read_text(encoding="utf-8"))
        # Com uma imagem junta, ou "anima esta imagem" depois de uma ja feita nesta conversa, o video comeca nela
        ult = next((m for m in reversed(msgs or []) if m.get("role") == "user"), {})
        imagens = _imagens_anexadas(body or {}, msgs or []) or (_imagens_da_conversa([ult]) if ult else []) or (_imagens_da_conversa(msgs or []) if _ANIMAR.search(pedido) else [])
        original, foto = pedido, _direita(imagens[0]) if imagens else b""
        if not foto:
            razao = _pode_filmar(original)
            if razao:
                yield razao
                return
        seg = f"{_quadros(original) / 24:.1f}".replace(".", ",").replace(",0", "")
        modo = _modo_video(original)
        yield f"A {'animar a imagem' if foto else 'gerar o vídeo'} (~{seg} segundos de filme" + {"rapido": ", versão rápida", "turbo": "", "maximo": ", qualidade máxima"}[modo] + "). " + _quanto_demora("wan", modo, 1) + " Podes sair da app.\n\n"
        pedido = _melhorar_pedido(pedido, "image-to-video (the picture already exists: describe mainly the MOVEMENT of the subject, the camera and the mood; never change who or what is in it)" if foto else "video")
        _afinar_video(wf, original, pedido, foto)
        yield f"*Pedido usado: {pedido}*\n\n"
        _libertar_texto()
        pausado, apertada = _preparar_placa(95)   # liberta a placa, poe o Qwen4 em pausa, mede o que sobra livre
        try:
            if pausado:
                yield "*(O Qwen4 fica em pausa enquanto desenho e volta sozinho no fim.)*\n\n"
            if apertada:
                yield "*(A placa tem pouca memória livre agora: o vídeo pode demorar mais.)*\n\n"
            if foto:
                razao = _pode_animar(foto, original)
                if razao:
                    yield razao
                    return
                wf["20"] = {"class_type": "LoadImage", "inputs": {"image": _carregar_comfy(foto)}}
                wf["7"]["inputs"]["start_image"] = ["20", 0]
            saida, t0 = None, time.time()
            for tipo, v in _executar(wf, _limite_cena("wan", modo, wf["7"]["inputs"]["length"]), "A gerar o vídeo..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            _anotar_tempo("wan", modo, time.time() - t0, wf["7"]["inputs"]["length"])
            leve = next((x for x in saida if str(x["filename"]).lower().endswith(".webp")), saida[0])
            bom = next((x for x in saida if str(x["filename"]).lower().endswith(".mp4")), leve)
            dados = _bytes(leve)
            pasta = Path.home() / "Desktop" / "IA Local" / "Videos"
            pasta.mkdir(parents=True, exist_ok=True)
            nome = f"video-{time.strftime('%Y%m%d-%H%M%S')}{Path(bom['filename']).suffix or '.webp'}"
            (pasta / nome).write_bytes(dados if bom is leve else _bytes(bom))
            yield "\n![video](data:image/webp;base64," + base64.b64encode(dados).decode() + ")\n"
            yield f"\nGuardado em IA Local > Videos > {nome}" + (" (com a qualidade toda; aqui vês uma cópia mais leve)" if bom is not leve else "") + "\n"
            if u := _entregar(pasta / nome, conversa, original):
                yield f"[Abrir o MP4]({u})\n"
        except Exception as e:
            yield f"\nNão consegui gerar o vídeo: {e}"
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)
