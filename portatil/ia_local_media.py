"""
title: IA Local - Imagens e Videos
author: IA Local
description: Dois modelos novos no seletor do chat: "Imagem (ComfyUI)" e "Video (Wan 2.2)". Escreve o que queres e o resultado aparece na conversa.
version: 2.5
"""
import base64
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
        r = httpx.post(f"{OLLAMA}/api/chat", timeout=120, json={
            "model": min(modelos, key=lambda m: m.get("size", 1 << 60))["name"], "stream": False, "think": False, "keep_alive": 0,
            "options": {"num_predict": maximo, "temperature": temp}, "messages": msgs})
        return (r.json().get("message", {}).get("content") or "").strip()
    except Exception:
        return ""


# ---------------------------------------------------------------------------------------------
# Texto dentro das imagens. Os modelos de imagem desenham as letras "de cabeca": saem trocadas e em ingles. Por isso o
# desenho e gerado SEM letras e o texto, em portugues e com acentos, e escrito por cima pelo programa: sai sempre certo.
# ---------------------------------------------------------------------------------------------
_ASPAS = re.compile(r"[\"\u201c\u201d\u201e\u00ab\u00bb]\s*([^\"\u201c\u201d\u201e\u00ab\u00bb\n]{1,120}?)\s*[\"\u201c\u201d\u201e\u00ab\u00bb]")
_COM_TEXTO = re.compile(r"\b(cartaz\w*|p[oó]ster\w*|poster\w*|convite\w*|flyer\w*|panfleto\w*|folheto\w*|capa|banner\w*|an[uú]ncio\w*|diploma\w*|certificado\w*|postal|"
                        r"t[ií]tulo|texto|letras|legenda|frase|palavras?|escrit[oa]|a dizer|que diga|escreve\w*|escrever)\b", re.IGNORECASE)
_SEM_TEXTO = re.compile(r"\bsem (texto|letras|palavras|t[ií]tulo|legendas?)\b", re.IGNORECASE)
# Texto que pertence a um objeto da cena (camisola, placa...): tem de ser o modelo a desenha-lo nesse sitio
_NUM_OBJETO = re.compile(r"\b(n[ao]s?|numa?)\s+(\w+\s+)?(camisol\w*|camis\w*|t-?shirt\w*|placa\w*|sinal|parede|porta|montra|carro\w*|caixa\w*|garrafa\w*|caneca\w*|bon[eé]\w*|quadro|livro|ecr[aã]|"
                         r"bandeira\w*|matr[ií]cula|embalagem|r[oó]tulo|loja)\b", re.IGNORECASE)


def _citados(pedido: str) -> list:
    return [t.strip() for t in _ASPAS.findall(pedido) if t.strip()]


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
    if _SEM_TEXTO.search(pedido):
        return []
    c = _citados(pedido)
    if c:
        return c[:4]
    m = re.search(r"\b(?:a dizer|que diga|escreve|com o (?:t[ií]tulo|texto)|com a frase)\s*:?\s+(?!n[ao]\b|em\b|o texto|um\b)([^.,;\n]{3,80})", pedido, re.IGNORECASE)
    if m:
        return [re.sub(r"\s+(na|nesta|à|a)\s+(imagem|foto\w*|cartaz)$", "", m.group(1).strip(), flags=re.IGNORECASE)]
    if not _COM_TEXTO.search(pedido):
        return []
    r = _perguntar("Escreves o texto de cartazes em portugues de Portugal, sem erros e com todos os acentos. A partir do pedido, responde APENAS com JSON: "
                   "{\"titulo\": \"2 a 5 palavras\", \"subtitulo\": \"ate 8 palavras, ou vazio\"}. Usa so informacao que esta no pedido: nao inventes datas, horas, "
                   "locais nem nomes. O pedido pode ter sido ditado: corrige palavras mal ouvidas (ex.: 'nonio ano' = '9.\u00ba ano').", pedido[:1500], 120)
    try:
        j = json.loads(re.search(r"\{.*?\}", r, re.S).group(0))
        t = [_anos(str(j.get(k) or "").strip())[:80] for k in ("titulo", "subtitulo") if str(j.get(k) or "").strip()]
        return t or _titulo_simples(pedido)
    except Exception:
        return _titulo_simples(pedido)   # sem resposta do modelo o cartaz tem na mesma o texto em portugues


def _fonte(tam: int):
    from PIL import ImageFont
    for f in ("C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, tam)
        except Exception:
            continue
    return ImageFont.load_default(tam)


def _escrever_texto(png: bytes, textos: list, em_baixo: bool = False) -> bytes:
    """Escreve os textos na imagem (o primeiro grande, os outros mais pequenos), centrados, sobre uma faixa escurecida."""
    import io
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = im.size
    d0 = ImageDraw.Draw(im)
    linhas = []   # (texto, fonte, altura, cor)
    for i, t in enumerate(textos):
        tam = int(min(H, W) * (0.12 if i == 0 else 0.05))   # pelo lado menor: numa foto ao alto o titulo tapava metade
        while True:
            f = _fonte(tam)
            partes, atual = [], ""
            for p in t.split():
                n = (atual + " " + p).strip()
                if d0.textlength(n, font=f) <= W * 0.9 or not atual:
                    atual = n
                else:
                    partes.append(atual)
                    atual = p
            partes.append(atual)
            if (len(partes) <= (2 if i == 0 else 2) and all(d0.textlength(x, font=f) <= W * 0.9 for x in partes)) or tam <= 16:
                break
            tam = int(tam * 0.93)
        linhas += [(x, f, int(tam * 1.18), "#FFFFFF" if i == 0 else "#FFE27A") for x in partes]
    margem = int(H * 0.035)
    alt = sum(l[2] for l in linhas) + margem * 2
    y0 = H - alt if em_baixo else 0
    # faixa escura que se desvanece para dentro da imagem (o texto le-se sobre qualquer fundo)
    fx = int(alt * 1.35)
    masc = Image.new("L", (1, H), 0)
    for y in range(H):
        d = (H - 1 - y) if em_baixo else y
        masc.putpixel((0, y), 0 if d >= fx else int(175 * min(1.0, (fx - d) / (fx - alt * 0.75))))
    im.paste(Image.new("RGB", (W, H), "#0B1530"), (0, 0), masc.resize((W, H)))
    sombra = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds, y = ImageDraw.Draw(sombra), y0 + margem
    pos = []
    for t, f, h, cor in linhas:
        x = (W - d0.textlength(t, font=f)) / 2
        pos.append((x, y, t, f, cor))
        ds.text((x + H * 0.004, y + H * 0.006), t, font=f, fill=(0, 0, 0, 200))
        y += h
    im = Image.alpha_composite(im.convert("RGBA"), sombra.filter(ImageFilter.GaussianBlur(H * 0.005)))
    d1 = ImageDraw.Draw(im)
    for x, y, t, f, cor in pos:
        d1.text((x, y), t, font=f, fill=cor, stroke_width=max(1, int(f.size * 0.035)), stroke_fill="#0B1530")
    s = io.BytesIO()
    im.convert("RGB").save(s, "PNG")
    return s.getvalue()


def _direita(dados: bytes) -> bytes:
    """A foto na orientacao certa (os telemoveis guardam-na deitada e com uma marca de rotacao)."""
    import io
    from PIL import Image, ImageOps
    s = io.BytesIO()
    ImageOps.exif_transpose(Image.open(io.BytesIO(dados))).convert("RGB").save(s, "PNG")
    return s.getvalue()


def _com_texto(png: bytes, textos: list, pedido: str) -> bytes:
    if not textos:
        return png
    try:
        return _escrever_texto(png, textos, bool(re.search(r"\b(em baixo|no fundo|rodap[eé]|na parte de baixo)\b", pedido, re.IGNORECASE)))
    except Exception as e:
        print(f"[ia_local_media] nao escrevi o texto: {type(e).__name__}: {e}", flush=True)
        return png


def _melhorar_pedido(pedido: str, tipo: str, sem_letras: bool = False) -> str:
    """Traduz e enriquece o pedido para ingles com o modelo de texto mais pequeno (os geradores percebem mal portugues:
    'caturra' saia gato). Se algo falhar, usa o pedido original."""
    try:
        if sem_letras:
            # As letras sao escritas depois pelo programa: aqui so interessa a ilustracao (falar em "cartaz" fazia o modelo inventar letras)
            pedido = _ASPAS.sub(" ", pedido)
        sistema = (
            f"You rewrite a user's request into a prompt for an AI {tipo} generator. Reply with ONE line in English only: "
            "a vivid comma-separated visual description (subject, colors, setting, lighting, style). Keep every detail the user "
            "gave (subject, colors, count). Portuguese animal names: caturra = cockatiel (a small crested parrot, Nymphicus hollandicus), "
            "periquito = budgerigar, gato = cat, cao = dog. No explanations, no quotes."
            + (" Describe ONLY the illustration, as a full-bleed scene with a calm, simple sky or background in the upper third. NEVER mention a poster, flyer, "
               "banner, sign, title, words, letters or typography." if sem_letras else "")
        )
        txt = _perguntar(sistema, pedido, 200, 0.3).strip('"').splitlines()[0].strip()
        if len(txt) <= 8:
            raise ValueError("sem resposta")
    except Exception:
        txt = _anos(pedido)
        if sem_letras:
            txt = re.sub(r"\b(cria\w*|faz\w*|gera\w*|quero)\b", " ", _COM_TEXTO.sub("ilustra\u00e7\u00e3o", txt), flags=re.IGNORECASE)
    if sem_letras:   # qualquer palavra destas faz o modelo inventar letras
        txt = re.sub(r"\b(posters?|flyers?|banners?|invitations?|typography|lettering|titles?|headlines?|captions?|signs?|slogans?)\b", "illustration", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s+", " ", txt).strip(" .,") + ". Pure illustration without any writing: no text, no letters, no numbers, no logos; empty simple sky in the upper third."
    return txt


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
        return [u for u in achadas if u.startswith("data:image")]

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

        def trabalho():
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
        while True:
            x = await fila.get()
            if x is fim:
                break
            yield x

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


def _fluxo_qwen_edit(cfg: dict, pedido: str, nomes: list, lento: bool = False) -> dict:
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
        wf["9"] = {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}}
    wf["10"] = {"class_type": "KSampler", "inputs": {
        "model": ["4", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0],
        "seed": secrets.randbelow(2**31 - 1) + 1, "steps": 12 if lento else 4, "cfg": 2.5 if lento else 1.0,
        "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}}
    wf["30"] = {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["6", 0]}}
    wf["31"] = {"class_type": "SaveImage", "inputs": {"images": ["30", 0], "filename_prefix": "IA-Local-Edit"}}
    return wf


class Pipe:
    def __init__(self):
        self.id = "ia_local_media"
        self.name = "IA Local: "

    def pipes(self):
        return [
            {"id": "imagem", "name": "Imagem (rapida)"},
            {"id": "imagem_flux", "name": "Imagem Flux (melhor qualidade, ~1 min)"},
            {"id": "editar", "name": "Editar imagem (Qwen-Image-Edit, estilo Nano Banana)"},
            {"id": "video", "name": "Video (Wan 2.2)"},
        ]

    async def pipe(self, body: dict):
        return _em_fundo(self._pipe_sync, body)

    def _pipe_sync(self, body: dict):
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
        if modelo.endswith("video"):
            return self._video(pedido)
        ult = next((m for m in reversed(msgs) if m.get("role") == "user"), {})
        tem_foto = isinstance(ult.get("content"), list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in ult["content"])
        if modelo.endswith("editar") or tem_foto:   # com uma foto na mensagem e para a editar: os outros modelos ignoravam-na
            return self._editar(pedido, msgs, body)
        if modelo.endswith("imagem_flux"):
            return self._imagem_flux(pedido)
        return self._imagem(pedido)

    def _imagem(self, pedido: str):
        formato = "quadrado"
        for f in FORMATOS:
            if f in pedido.lower():
                formato = f
        w, h = FORMATOS[formato]
        wf = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": _ckpt()}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": pedido, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, low quality, watermark, text, distorted", "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
            "5": {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
                "seed": secrets.randbelow(2**31 - 1) + 1, "steps": 8, "cfg": 2.0,
                "sampler_name": "dpmpp_sde", "scheduler": "karras", "denoise": 1.0}},
            "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "IA-Local"}},
        }
        yield "A preparar o pedido e a gerar a imagem...\n\n"
        original, textos = pedido, _textos_da_imagem(pedido)
        pedido = _melhorar_pedido(pedido, "image", bool(textos or _COM_TEXTO.search(pedido)) and not _NUM_OBJETO.search(pedido))
        wf["2"]["inputs"]["text"] = pedido
        yield f"*Desenho: {pedido}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if textos else "")
        _libertar_texto()
        try:
            saida = None
            for tipo, v in _executar(wf, 300, "A gerar a imagem..."):
                if tipo == "r":
                    saida = v
            png = _com_texto(_bytes(saida[0]), textos, original)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"imagem-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"Nao consegui gerar a imagem: {e}"
        finally:
            _libertar_comfy()

    def _imagem_flux(self, pedido: str):
        caminho = Path.home() / "ComfyUI" / "workflows-ia" / "flux-schnell-gguf.json"
        if not caminho.exists():
            yield "O Flux nao esta instalado. Corre o instalador da IA Local e marca 'Imagens de alta qualidade (Flux.1 schnell)'."
            return
        formato = "quadrado"
        for f in FORMATOS:
            if f in pedido.lower():
                formato = f
        w, h = FORMATOS[formato]
        wf = json.loads(caminho.read_text(encoding="utf-8"))
        yield "A preparar o pedido e a gerar a imagem com o Flux (cerca de 1 minuto)...\n\n"
        original, textos = pedido, _textos_da_imagem(pedido)
        pedido = _melhorar_pedido(pedido, "image (FLUX, natural-language sentence style)", bool(textos or _COM_TEXTO.search(pedido)) and not _NUM_OBJETO.search(pedido))
        wf["4"]["inputs"]["text"] = pedido
        wf["6"]["inputs"]["width"], wf["6"]["inputs"]["height"] = w, h
        wf["7"]["inputs"]["seed"] = secrets.randbelow(2**31 - 1) + 1
        yield f"*Desenho: {pedido}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if textos else "")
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
            png = _com_texto(_bytes(saida[0]), textos, original)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"flux-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"Nao consegui gerar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)

    def _editar(self, pedido: str, msgs: list, body: dict):
        cfg_p = Path.home() / "ComfyUI" / "workflows-ia" / "qwen-edit.json"
        if not cfg_p.exists():
            yield "O editor de imagens nao esta instalado. Corre o instalador da IA Local e marca 'Editor de imagens (Qwen-Image-Edit)'."
            return
        cfg = json.loads(cfg_p.read_text(encoding="utf-8-sig"))
        imagens = _imagens_anexadas(body, msgs) or _imagens_da_conversa(msgs)
        if imagens:
            yield f"A editar {len(imagens)} imagem(ns) (1-3 minutos)...\n\n"
        else:
            yield "Sem imagem anexada: vou criar uma imagem nova a partir do texto (1-3 minutos)...\n\n"
        # Texto: num cartaz (titulo) o editor so apaga as letras erradas e o programa escreve as certas; numa camisola, placa, etc.
        # e o proprio editor que as desenha no sitio, com o texto exato em portugues
        textos = _textos_da_imagem(pedido) if _COM_TEXTO.search(pedido) or _citados(pedido) else []
        por_cima = bool(textos) and not _NUM_OBJETO.search(pedido)
        if por_cima and imagens:
            resto = re.sub(r"\b(corrig\w+|troca|muda|altera|escreve|p[oõ]e|coloca)?\s*(o )?texto\b[^.]*?(todo errado|errado|para|por|:)?", " ", _ASPAS.sub(" ", pedido), flags=re.IGNORECASE)
            resto = re.sub(r"\b(escreve|est[aá]|todo|errado|e|para)\b|[,.:;]", " ", resto, flags=re.IGNORECASE).strip()
            pedido_en = ("Remove all text, letters, words and numbers from the image and fill those areas naturally with the surrounding background. "
                         "Keep the people, objects, colors and composition exactly the same.")
            if len(resto) > 12:
                pedido_en += " Also: " + _traduzir_edicao(_ASPAS.sub(" ", pedido) if len(resto) > 40 else resto)
        elif not imagens and not _NUM_OBJETO.search(pedido):
            pedido_en = _melhorar_pedido(pedido, "image", bool(_COM_TEXTO.search(pedido)))   # imagem nova: descricao do desenho, sem letras
        else:
            pedido_en = _traduzir_edicao(pedido)
        if por_cima and len(imagens) == 1 and len(resto) <= 12 and not re.search(r"\b(corrig|troca|substitu|muda|alter|errad|apaga|remov|tira)\w*", pedido, re.IGNORECASE):
            # So escrever um texto na foto: escreve-se por cima da original, sem a redesenhar (imediato e a foto fica igual)
            try:
                png = _escrever_texto(_direita(imagens[0]), textos, bool(re.search(r"\b(em baixo|no fundo|rodap[eé]|na parte de baixo)\b", pedido, re.IGNORECASE)))
                pasta = Path.home() / "Imagens IA"
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
                yield f"*Texto na imagem: {' / '.join(textos)}*\n\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
                return
            except Exception as e:
                print(f"[ia_local_media] texto direto falhou, sigo pelo editor: {type(e).__name__}: {e}", flush=True)
        yield f"*Instrucao usada: {pedido_en}*\n\n" + (f"*Texto na imagem: {' / '.join(textos)}*\n\n" if por_cima else "")
        _libertar_texto()
        pausado, _ = _preparar_placa(20)   # liberta a placa, poe o Qwen4 em pausa, mede o que sobra livre
        try:
            if pausado:
                yield "*(O Qwen4 fica em pausa enquanto desenho e volta sozinho no fim.)*\n\n"
            nomes = [_carregar_comfy(b) for b in imagens]
            wf = _fluxo_qwen_edit(cfg, pedido_en, nomes, bool(re.search(r"\b(alta|m[aá]xima|mais|melhor) qualidade\b", pedido, re.IGNORECASE)))
            saida = None
            for tipo, v in _executar(wf, 900, "A processar..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            png = _com_texto(_bytes(saida[0]), textos if por_cima else [], pedido)
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"\nNao consegui editar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)

    def _video(self, pedido: str):
        caminho = Path.home() / "ComfyUI" / "workflows-ia" / "wan22-ti2v-5b.json"
        if not caminho.exists():
            yield "O gerador de videos nao esta instalado. Corre o instalador da IA Local e marca 'Gerador de videos'."
            return
        wf = json.loads(caminho.read_text(encoding="utf-8"))
        wf["4"]["inputs"]["text"] = pedido
        wf["8"]["inputs"]["seed"] = secrets.randbelow(2**31 - 1) + 1
        yield "A gerar o video (~3 segundos de filme). Demora varios minutos; podes esperar aqui.\n\n"
        pedido = _melhorar_pedido(pedido, "video")
        wf["4"]["inputs"]["text"] = pedido
        yield f"*Pedido usado: {pedido}*\n\n"
        _libertar_texto()
        pausado, apertada = _preparar_placa(45)   # liberta a placa, poe o Qwen4 em pausa, mede o que sobra livre
        try:
            if pausado:
                yield "*(O Qwen4 fica em pausa enquanto desenho e volta sozinho no fim.)*\n\n"
            if apertada:
                yield "*(A placa tem pouca memória livre agora: o vídeo pode demorar mais.)*\n\n"
            saida = None
            for tipo, v in _executar(wf, 40 * 60, "A gerar o video..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            dados = _bytes(saida[0])
            pasta = Path.home() / "Desktop" / "IA Local" / "Videos"
            pasta.mkdir(parents=True, exist_ok=True)
            nome = f"video-{time.strftime('%Y%m%d-%H%M%S')}.webp"
            (pasta / nome).write_bytes(dados)
            yield "\n![video](data:image/webp;base64," + base64.b64encode(dados).decode() + ")\n"
            yield f"\nGuardado em IA Local > Videos > {nome}\n"
        except Exception as e:
            yield f"\nNao consegui gerar o video: {e}"
        finally:
            _libertar_comfy()
            _retomar_qwen(pausado)
