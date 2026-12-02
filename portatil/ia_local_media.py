"""
title: IA Local - Imagens e Videos
author: IA Local
description: Dois modelos novos no seletor do chat: "Imagem (ComfyUI)" e "Video (Wan 2.2)". Escreve o que queres e o resultado aparece na conversa.
version: 1.0
"""
import base64
import json
import secrets
import time
from pathlib import Path

import httpx

COMFY = "http://127.0.0.1:8188"
OLLAMA = "http://127.0.0.1:11434"
FORMATOS = {"quadrado": (1024, 1024), "retrato": (832, 1216), "paisagem": (1216, 832)}


def _texto(msg) -> str:
    c = msg.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return str(c).strip()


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


def _fila(wf: dict, tempo_max_s: int):
    r = httpx.post(f"{COMFY}/prompt", json={"prompt": wf, "client_id": secrets.token_hex(8)}, timeout=20)
    r.raise_for_status()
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


class Pipe:
    def __init__(self):
        self.id = "ia_local_media"
        self.name = "IA Local: "

    def pipes(self):
        return [
            {"id": "imagem", "name": "Imagem (rapida)"},
            {"id": "imagem_flux", "name": "Imagem Flux (melhor qualidade, ~1 min)"},
            {"id": "video", "name": "Video (Wan 2.2)"},
        ]

    def pipe(self, body: dict):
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
