"""
title: IA Local - Automatico
author: IA Local
description: Modelo "Automatico" no seletor do chat: decide sozinho entre o modelo rapido e o modelo grande conforme a pergunta (igual ao modo Automatico da app do telemovel).
version: 2.3
"""
import json
import re
import threading
import time
from pathlib import Path

import httpx
from pydantic import BaseModel

OLLAMA = "http://127.0.0.1:11434"
LLAMA = "http://127.0.0.1:8081"

# Mesmas pistas que a app do telemovel usa para escolher o modelo grande
CODE_HINT = re.compile(
    r"(c[oó]digo|kotlin|java|javascript|\bjs\b|html|css|python|script|fun[cç][aã]o|classe|compil|gradle|erro|exception|bug|"
    r"app\b|apk|cockpit|github|commit|reposit[oó]rio|refator|implement|analisa|explica(-me)? (em detalhe|porqu)|compara|plano|"
    r"resum[eo] (este|o) (documento|ficheiro)|```)",
    re.IGNORECASE,
)


_fio = threading.local()   # em cada resposta: a ligacao ao motor, para a poder cortar


def _cortar(ctrl: dict) -> None:
    """Fecha a ligacao ao motor a partir de outra thread. Sem isto, parar durante a leitura do pedido nao parava nada:
    o motor lia tudo (minutos, em conversas grandes) antes de dar pela falta de quem pediu."""
    import socket
    try:
        for c in list(ctrl["cliente"]._transport._pool.connections):
            s = c._connection._network_stream.get_extra_info("socket")
            if s is not None:
                s.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass


def _registada(cliente):
    ctrl = getattr(_fio, "ctrl", None)
    if ctrl is not None:
        ctrl["cliente"] = cliente
    return cliente


def _em_fundo(fn, *args):
    """Corre um pipe sincrono (pedidos HTTP bloqueantes, minutos a gerar) numa thread e entrega o que ele produz ao Open
    WebUI como gerador assincrono. Antes corria dentro do ciclo principal do Open WebUI e congelava-o todo enquanto o
    modelo carregava ou gerava (o chat, a app e o /health deixavam de responder)."""
    import asyncio

    async def gerar():
        loop = asyncio.get_running_loop()
        fila: asyncio.Queue = asyncio.Queue()
        fim = object()
        parou = threading.Event()
        ctrl: dict = {}

        def por(x):
            loop.call_soon_threadsafe(fila.put_nowait, x)

        def trabalho():
            _fio.ctrl = ctrl
            try:
                res = fn(*args)
                if res is None:
                    pass
                elif isinstance(res, (str, bytes, dict)):
                    por(res if not isinstance(res, bytes) else res.decode("utf-8", "replace"))
                else:
                    for x in res:
                        if parou.is_set():
                            break   # carregaste em Parar: fecha a ligacao ao motor (antes ele continuava a escrever ate ao fim, ocupado)
                        por(x)
                    if hasattr(res, "close"):
                        res.close()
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
            parou.set()
            _cortar(ctrl)

    return gerar()


def _texto(msg) -> str:
    c = msg.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return str(c).strip()


def _tem_imagem(msg) -> bool:
    c = msg.get("content", "")
    return isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in c)


def _config() -> dict:
    """Modelos escolhidos no instalador (open-webui/auto-modelos.json)."""
    try:
        return json.loads((Path.home() / "open-webui" / "auto-modelos.json").read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def _modelos_instalados() -> list:
    r = httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])
    return [m for m in r if "embed" not in m["name"].lower()]


def _vram_livre_mb() -> int:
    try:
        import subprocess
        s = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return int(s.split()[0])
    except Exception:
        return 0


def _afinado(modelo: str) -> str:
    """A forma mais rapida de correr este modelo, medida pelo instalador (ex.: todo na placa), se agora couber. Senao, o proprio modelo."""
    try:
        d = json.loads((Path.home() / "open-webui" / "ollama-afinado.json").read_text(encoding="utf-8-sig"))
        v = d.get("variante") or ""
        if not v or d.get("modelo") != modelo:
            return modelo
        ps = httpx.get(f"{OLLAMA}/api/ps", timeout=4).json().get("models") or []
        if any(str(m.get("name")).startswith(v) for m in ps) or not int(d.get("vram_min") or 0):
            return v
        livre = _vram_livre_mb() + sum(int(m.get("size_vram") or 0) for m in ps) // 1048576   # o que o Ollama tem carregado sai para dar lugar
        return v if livre >= int(d["vram_min"]) else modelo
    except Exception:
        return modelo


def _pausar_qwen4() -> None:
    """Num projeto do GitHub trabalha o modelo rapido; os dois nao cabem na placa, por isso o Qwen4 espera (volta sozinho depois)."""
    f = Path.home() / "IA-Local-pausa-llama.txt"
    try:
        if httpx.get(f"{LLAMA}/health", timeout=3).status_code == 200:
            c = json.loads((Path.home() / "conectores" / "config.json").read_text(encoding="utf-8-sig"))
            httpx.post(f"http://127.0.0.1:{c.get('porta') or 8765}/estado/acao", params={"a": "gpu-pesado"}, headers={"Authorization": f"Bearer {c.get('token')}"}, timeout=60)
    except Exception:
        pass
    try:
        ate = time.time() + 15 * 60
        if f.exists() and float(f.read_text(encoding="utf-8").strip() or 0) < ate:
            f.write_text(str(int(ate)), encoding="utf-8")
    except Exception:
        pass


def _escolher_modelos(instalados: list) -> tuple:
    """(rapido, grande): do ficheiro de configuracao se existirem no Ollama; senao pelo tamanho."""
    nomes = {m["name"] for m in instalados}
    cfg = _config()
    rapido = cfg.get("rapido") if cfg.get("rapido") in nomes else None
    grande = cfg.get("grande") if cfg.get("grande") in nomes else None
    # Modelo principal no llama.cpp (Qwen4 4 bits ou comprimido, porta 8081): usa-o se o servidor estiver a responder
    g = str(cfg.get("grande") or "")
    if g.startswith("llamacpp:"):
        try:
            if httpx.get(f"{LLAMA}/health", timeout=5).status_code == 200:   # a meio de um pedido demora mais a responder
                grande = g.split(":", 1)[1]
        except Exception:
            pass
    por_tamanho = sorted(instalados, key=lambda m: m.get("size", 0))
    if not rapido and por_tamanho:
        rapido = por_tamanho[0]["name"]
    if not grande and por_tamanho:
        grande = por_tamanho[-1]["name"]
    return rapido, grande


MAX_FERRAMENTAS = 60   # chamadas de ferramentas num so pedido


def _presa(msgs: list) -> str:
    """O modelo esta a repetir a mesma ferramenta (chegou a chama-la 618 vezes seguidas) ou ja usou demasiadas neste pedido?"""
    inicio = max((i for i, m in enumerate(msgs) if m.get("role") == "user"), default=-1)
    ch = [(str((t.get("function") or {}).get("name")), str((t.get("function") or {}).get("arguments")))
          for m in msgs[inicio + 1:] if m.get("role") == "assistant" for t in m.get("tool_calls") or []]
    # Compilar e rever demoram e pedem para ser chamadas outra vez: ai repetir e normal
    seguidas = 8 if ch and ch[-1][0].endswith(("github_rever", "github_compilar", "github_experimentar")) else 3
    if len(ch) >= seguidas and len(set(ch[-seguidas:])) == 1:
        return "Ja chamaste esta ferramenta varias vezes com o mesmo pedido e o resultado nao muda."
    if len(ch) >= MAX_FERRAMENTAS:
        return "Ja usaste ferramentas que cheguem neste pedido."
    return ""


class Pipe:
    class Valves(BaseModel):
        preferir: str = "auto"        # "auto", "rapido" ou "grande"
        mostrar_modelo: bool = True   # escreve no inicio da resposta qual o modelo usado

    def __init__(self):
        self.id = "ia_local_auto"
        self.name = "IA Local: "
        self.valves = self.Valves()

    def pipes(self):
        return [{"id": "auto", "name": "✦ Automático (escolhe o modelo sozinho)"}]

    async def pipe(self, body: dict):
        return _em_fundo(self._pipe_sync, body)

    def _pipe_sync(self, body: dict):
        msgs = body.get("messages", [])
        ultima = next((m for m in reversed(msgs) if m.get("role") == "user"), None)
        if ultima is None:
            return "Escreve uma pergunta."
        try:
            instalados = _modelos_instalados()
        except Exception as e:
            instalados, _erro = [], e   # sem Ollama, o Qwen4 (outro motor) responde na mesma
        rapido, grande = _escolher_modelos(instalados)
        if not rapido and not grande:
            return "Nao ha modelos de texto instalados no Ollama."
        rapido = rapido or grande
        grande = grande or rapido

        # Sem os resultados da pesquisa web que o filtro juntou (senao qualquer pergunta com pesquisa parecia longa/de codigo)
        texto = re.split(r"\n\n\[(?:Resultados de uma pesquisa na web|Pesquisa na web feita agora|Codigo do projeto |Conteudo lido do portatil|Partes antigas desta conversa|Instrucoes para esta resposta)", _texto(ultima), maxsplit=1)[0]
        com_pasta = "\n\n[Conteudo lido do portatil" in _texto(ultima)   # pasta do disco lida pelo filtro
        pref = str(getattr(self.valves, "preferir", "auto")).lower()
        github = "[Isto faz-se no projeto do GitHub" in _texto(ultima)   # marca do filtro
        parado = str(_config().get("grande") or "").startswith("llamacpp:") and grande == rapido
        if pref == "grande":
            escolhido, motivo = grande, "grande"
        elif pref == "rapido":
            escolhido, motivo = rapido, "rapido"
        elif _tem_imagem(ultima):
            escolhido, motivo = rapido, "rapido (ve imagens)"
        elif github and any(m["name"] == rapido for m in instalados):
            # Nos projetos do GitHub usa melhor as ferramentas; o Qwen4 insistia em comandos no portatil
            escolhido, motivo = rapido, "projeto do GitHub"
            if grande != rapido:
                _pausar_qwen4()
        elif com_pasta or body.get("tools") or len(texto) > 350 or CODE_HINT.search(texto):
            escolhido, motivo = grande, "grande"
        elif grande in ("qwen4-q4", "qwen4-gsq"):
            # O Qwen4 do llama.cpp ja esta carregado e escreve a ~60 tok/s: para perguntas simples e mais rapido do que
            # carregar o modelo pequeno no Ollama (que tem de disputar a placa com ele: 30-90 s so para carregar)
            escolhido, motivo = grande, "rapido, resposta direta"
        else:
            escolhido, motivo = rapido, "rapido"
        if parado and motivo == "grande":
            motivo = "o Qwen4 esta parado"
        simples = motivo.startswith("rapido") and not _tem_imagem(ultima) and len(texto) <= 350 and not CODE_HINT.search(texto)
        return self._responder(body, escolhido, motivo, simples)

    def _responder(self, body: dict, modelo: str, motivo: str, simples: bool = False):
        # Depois de usar uma ferramenta, o chat volta a chamar esta funcao: so se anuncia o modelo da primeira vez
        if getattr(self.valves, "mostrar_modelo", True) and (body.get("messages") or [{}])[-1].get("role") != "tool":
            yield f"*✦ Automatico → {modelo} ({motivo})*\n\n"
        msgs = list(body.get("messages", []))
        primeira = _texto(msgs[0]) if msgs and msgs[0].get("role") == "system" else ""
        presa = _presa(msgs)
        if presa or "a resposta final ao utilizador" in primeira[:200] or primeira.startswith("Responde EXATAMENTE com o texto"):
            # So falta a resposta em texto: sem ferramentas a mao, o modelo nao pode voltar a chama-las
            body = {k: v for k, v in body.items() if k not in ("tools", "tool_choice")}
            if presa:
                print(f"[ia_local_auto] ferramentas cortadas: {presa}", flush=True)
                msgs.append({"role": "user", "content": presa + " Responde agora em texto com o que ja tens; se falta alguma coisa, diz o que."})
        llama = modelo in ("qwen4-gsq", "qwen4-q4")
        url = f"{LLAMA}/v1/chat/completions" if llama else f"{OLLAMA}/v1/chat/completions"
        if llama:
            # O llama.cpp nao ve imagens, e duas copias de modelos grandes nao cabem na RAM: liberta o Ollama
            for m in msgs:
                if isinstance(m.get("content"), list):
                    m["content"] = " ".join(p.get("text", "") for p in m["content"] if isinstance(p, dict) and p.get("type") == "text")
            try:
                for m in httpx.get(f"{OLLAMA}/api/ps", timeout=5).json().get("models") or []:
                    httpx.post(f"{OLLAMA}/api/generate", json={"model": m.get("name"), "keep_alive": 0}, timeout=10)
            except Exception:
                pass
        motor = modelo if llama else _afinado(modelo)
        # Modelos que so raciocinam e nao escrevem resposta: repete uma vez sem raciocinio
        for tentativa in (0, 1):
            pedido = {"model": motor, "messages": msgs, "stream": True}
            for k in ("temperature", "top_p", "max_tokens", "stop", "seed", "presence_penalty", "frequency_penalty",
                      *(("chat_template_kwargs", "reasoning_effort", "reasoning_budget_tokens") if llama else ()),
                      *(("tools", "tool_choice") if tentativa == 0 else ())):
                if body.get(k) is not None:
                    pedido[k] = body[k]
            if llama and pedido.get("reasoning_effort") != "none":
                pedido.setdefault("reasoning_budget_tokens", 1500)   # sem isto o Basalt deixava pensar ate ~95 000 tokens
            if simples and tentativa == 0:
                # Pergunta simples: sem raciocinio longo (a resposta chega em segundos em vez de meio minuto)
                if llama:
                    pedido["chat_template_kwargs"] = {"enable_thinking": False}
                    pedido["reasoning_effort"] = "none"   # motor Basalt
                else:
                    pedido["think"] = False
            if tentativa == 1:
                if llama:
                    pedido["chat_template_kwargs"] = {"enable_thinking": False}
                    pedido["reasoning_effort"] = "none"   # motor Basalt
                else:
                    pedido["think"] = False
                pedido["messages"] = msgs + [{"role": "user", "content": "Responde agora, de forma direta, ao que te pedi."}]
            escreveu = False
            pensando = False
            try:
                if motor != modelo:
                    # Carrega ja a forma afinada: se a placa entretanto encheu, usa a normal em vez de falhar a resposta
                    try:
                        if httpx.post(f"{OLLAMA}/api/generate", json={"model": motor}, timeout=120).status_code != 200:
                            raise RuntimeError("nao carregou")
                    except Exception as e:
                        print(f"[ia_local_auto] {motor}: {e}; uso {modelo}", flush=True)
                        motor = pedido["model"] = modelo
                with httpx.Client(timeout=httpx.Timeout(600, connect=10)) as cliente, _registada(cliente).stream("POST", url, json=pedido) as r:
                    if r.status_code != 200:
                        yield f"O Ollama respondeu {r.status_code}: {r.read().decode('utf-8', 'ignore')[:300]}"
                        return
                    for linha in r.iter_lines():
                        if not linha or not linha.startswith("data:"):
                            continue
                        dados = linha[5:].strip()
                        if dados == "[DONE]":
                            break
                        try:
                            delta = json.loads(dados)["choices"][0].get("delta", {})
                        except Exception:
                            continue
                        raciocinio = delta.get("reasoning") or delta.get("reasoning_content")
                        if raciocinio:
                            if not pensando:
                                pensando = True
                                yield "<think>\n"
                            yield raciocinio
                        if delta.get("tool_calls"):
                            # O modelo pediu uma ferramenta (disco, GitHub...): quem a executa e o Open WebUI, que volta a chamar-nos
                            if pensando:
                                pensando = False
                                yield "\n</think>\n\n"
                            escreveu = True
                            yield {"id": "auto", "object": "chat.completion.chunk", "model": str(body.get("model") or modelo),
                                   "choices": [{"index": 0, "delta": {"tool_calls": delta["tool_calls"]}, "finish_reason": None}]}
                        conteudo = delta.get("content")
                        if conteudo:
                            if pensando:
                                pensando = False
                                yield "\n</think>\n\n"
                            escreveu = True
                            yield conteudo
                if pensando:
                    yield "\n</think>\n"
            except Exception as e:
                yield f"\n\nNao consegui obter resposta de {modelo}: {e}"
                return
            if escreveu:
                return
