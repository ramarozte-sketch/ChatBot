"""
title: IA Local - Imagens e Videos
author: IA Local
description: Dois modelos novos no seletor do chat: "Imagem (ComfyUI)" e "Video (Wan 2.2)". Escreve o que queres e o resultado aparece na conversa.
version: 1.5
"""
import base64
import json
import os
import re
import secrets
import time
from pathlib import Path

import httpx

COMFY = "http://127.0.0.1:8188"
OLLAMA = "http://127.0.0.1:11434"
FORMATOS = {"quadrado": (1024, 1024), "retrato": (832, 1216), "paisagem": (1216, 832)}


_ANEXOS = re.compile(r"<attached_files>.*?</attached_files>", re.S)


def _texto(msg) -> str:
    c = msg.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return _ANEXOS.sub("", str(c)).strip()


def _melhorar_pedido(pedido: str, tipo: str) -> str:
    """Traduz e enriquece o pedido para ingles com o modelo de texto mais pequeno (os geradores percebem mal portugues:
    'caturra' saia gato). Se algo falhar, usa o pedido original."""
    try:
        modelos = httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])
        modelos = [m for m in modelos if "embed" not in m["name"].lower()]
        if not modelos:
            return pedido
        modelo = min(modelos, key=lambda m: m.get("size", 1 << 60))["name"]
        sistema = (
            f"You rewrite a user's request into a prompt for an AI {tipo} generator. Reply with ONE line in English only: "
            "a vivid comma-separated visual description (subject, colors, setting, lighting, style). Keep every detail the user "
            "gave (subject, colors, count). Portuguese animal names: caturra = cockatiel (a small crested parrot, Nymphicus hollandicus), "
            "periquito = budgerigar, gato = cat, cao = dog. No explanations, no quotes."
        )
        r = httpx.post(
            f"{OLLAMA}/api/chat",
            json={"model": modelo, "stream": False, "think": False, "keep_alive": 0,
                  "options": {"num_predict": 160, "temperature": 0.3},
                  "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]},
            timeout=120,
        )
        txt = r.json().get("message", {}).get("content", "").strip().strip('"').splitlines()[0].strip()
        return txt if len(txt) > 8 else pedido
    except Exception:
        return pedido


def _libertar_texto() -> None:
    """Descarrega os modelos de texto da GPU para haver memoria para imagem/video."""
    try:
        for m in httpx.get(f"{OLLAMA}/api/ps", timeout=5).json().get("models", []):
            httpx.post(f"{OLLAMA}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=20)
    except Exception:
        pass


def _libertar_comfy() -> None:
    try:
        httpx.post(f"{COMFY}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
    except Exception:
        pass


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
    raise TimeoutError("demorou demasiado tempo")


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
    """Traduz a instrucao de edicao para ingles, sem a transformar numa descricao (o modelo obedece a instrucoes)."""
    try:
        modelos = httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])
        modelos = [m for m in modelos if "embed" not in m["name"].lower()]
        if not modelos or re.fullmatch(r"[\x00-\x7f]+", pedido):
            return pedido
        modelo = min(modelos, key=lambda m: m.get("size", 1 << 60))["name"]
        sistema = ("Translate the user's image-editing instruction from Portuguese to English. Keep it an instruction (imperative), "
                   "keep every detail, color and quoted text exactly. Reply with the translation only, one line.")
        r = httpx.post(f"{OLLAMA}/api/chat", json={"model": modelo, "stream": False, "think": False, "keep_alive": 0,
                       "options": {"num_predict": 200, "temperature": 0.1},
                       "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]}, timeout=120)
        txt = r.json().get("message", {}).get("content", "").strip().strip('"').splitlines()[0].strip()
        return txt if len(txt) > 3 else pedido
    except Exception:
        return pedido


def _fluxo_qwen_edit(cfg: dict, pedido: str, nomes: list) -> dict:
    wf = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": cfg["unet"]}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": cfg["lora"], "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.0}},
        "4": {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": cfg["clip"], "type": "qwen_image", "device": "default"}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": cfg["vae"]}},
    }
    pos = {"clip": ["5", 0], "prompt": pedido, "vae": ["6", 0]}
    neg = {"clip": ["5", 0], "prompt": "", "vae": ["6", 0]}
    for i, n in enumerate(nomes[:3], start=1):
        wf[f"1{i}"] = {"class_type": "LoadImage", "inputs": {"image": n}}
        wf[f"2{i}"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": [f"1{i}", 0], "upscale_method": "lanczos", "megapixels": 1.0, "resolution_steps": 1}}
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
        "seed": secrets.randbelow(2**31 - 1) + 1, "steps": 4, "cfg": 1.0,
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
        if modelo.endswith("editar"):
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
        pedido = _melhorar_pedido(pedido, "image")
        wf["2"]["inputs"]["text"] = pedido
        yield f"*Pedido usado: {pedido}*\n\n"
        _libertar_texto()
        try:
            saida = None
            for tipo, v in _executar(wf, 300, "A gerar a imagem..."):
                if tipo == "r":
                    saida = v
            png = _bytes(saida[0])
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
        pedido = _melhorar_pedido(pedido, "image (FLUX, natural-language sentence style)")
        wf["4"]["inputs"]["text"] = pedido
        wf["6"]["inputs"]["width"], wf["6"]["inputs"]["height"] = w, h
        wf["7"]["inputs"]["seed"] = secrets.randbelow(2**31 - 1) + 1
        yield f"*Pedido usado: {pedido}*\n\n"
        _libertar_texto()
        try:
            saida = None
            for tipo, v in _executar(wf, 900, "A gerar a imagem..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            png = _bytes(saida[0])
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"flux-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"Nao consegui gerar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()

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
        pedido_en = _traduzir_edicao(pedido)
        yield f"*Instrucao usada: {pedido_en}*\n\n"
        _libertar_texto()
        try:
            nomes = [_carregar_comfy(b) for b in imagens]
            wf = _fluxo_qwen_edit(cfg, pedido_en, nomes)
            saida = None
            for tipo, v in _executar(wf, 1800, "A processar..."):
                if tipo == "p":
                    yield v
                else:
                    saida = v
            png = _bytes(saida[0])
            pasta = Path.home() / "Imagens IA"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"edicao-{time.strftime('%Y%m%d-%H%M%S')}.png").write_bytes(png)
            yield "\n![imagem](data:image/png;base64," + base64.b64encode(png).decode() + ")\n"
        except Exception as e:
            yield f"\nNao consegui editar a imagem: {e}. Se for a primeira vez, reinicia o ComfyUI (icone I da bandeja > Desligar e Ligar)."
        finally:
            _libertar_comfy()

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
        try:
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
