"""Teste automatico da IA Local: experimenta o chatbot como um utilizador e escreve um relatorio.

Corre no portatil com o Python do Open WebUI (tem httpx, openpyxl, python-docx, python-pptx e pypdf).
O atalho "Testar IA Local" (ou a bandeja) chama-o atraves do Testar-IA.ps1, que passa as chaves por variaveis
de ambiente (IA_OW_KEY = chave API do Open WebUI, IA_CON_KEY = chave dos conectores).

Uso: python testar_ia.py [--rapido] [--saida PASTA]
Resultado: teste-AAAAMMDD-HHMM.json e .html na pasta de saida (por omissao ~/IA-Local-registos).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import httpx

OW = "http://127.0.0.1:8080"
CON = "http://127.0.0.1:8765"
LLAMA = "http://127.0.0.1:8081"
OLLAMA = "http://127.0.0.1:11434"
COMFY = "http://127.0.0.1:8188"
HOME = Path.home()
FICHEIROS = HOME / "IA-Local-ficheiros"
def _dpapi_bytes(dados: bytes, cifrar: bool) -> bytes:
    """DPAPI do Windows (so este utilizador, neste portatil): cifra ou decifra."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(dados, len(dados))
    entrada = BLOB(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    saida = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if cifrar else ctypes.windll.crypt32.CryptUnprotectData
    args = (ctypes.byref(entrada), None, None, None, None, 0, ctypes.byref(saida)) if not cifrar else \
           (ctypes.byref(entrada), "IA Local", None, None, None, 0, ctypes.byref(saida))
    if not fn(*args):
        raise OSError("DPAPI falhou")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(saida.pbData)


def _dpapi_securestring(cifrado: str) -> str:
    """Valor guardado com ConvertFrom-SecureString (hex de um bloco DPAPI com texto UTF-16)."""
    if not cifrado or os.name != "nt":
        return ""
    try:
        return _dpapi_bytes(bytes.fromhex(cifrado.strip()), False).decode("utf-16-le", "ignore").rstrip("\x00")
    except Exception:
        return ""


CHAVE_DAT = HOME / "open-webui" / "chave-api.dat"


def _ler_chave_dat() -> str:
    if os.name != "nt" or not CHAVE_DAT.is_file():
        return ""
    try:
        import base64
        return _dpapi_bytes(base64.b64decode(CHAVE_DAT.read_text(encoding="ascii").strip()), False).decode("utf-8").strip()
    except Exception:
        return ""


def _guardar_chave_dat(k: str) -> None:
    if os.name != "nt":
        return
    try:
        import base64
        CHAVE_DAT.write_text(base64.b64encode(_dpapi_bytes(k.encode("utf-8"), True)).decode("ascii"), encoding="ascii")
    except Exception:
        pass


def _chave_valida(k: str) -> bool:
    return bool(k) and k.isascii() and len(k) >= 16 and not any(ch.isspace() for ch in k)


def _chave_funciona(k: str) -> bool:
    try:
        return httpx.get(OW + "/api/v1/users/user/settings", headers={"Authorization": f"Bearer {k}"}, timeout=15).status_code == 200
    except Exception:
        return False


def _chave_ow() -> tuple[str, str]:
    """Chave API do Open WebUI, por esta ordem: a que o atalho passou, a guardada pelo instalador (chave-api.dat),
    a dos dados da IA Local; se nenhuma servir, pede-a uma vez e guarda-a cifrada (so este utilizador a le)."""
    tentativas = [("atalho", os.environ.get("IA_OW_KEY", "").strip()), ("chave-api.dat", _ler_chave_dat())]
    try:
        d = json.loads((HOME / "open-webui" / "dados-ia-local.json").read_text(encoding="utf-8-sig"))
        tentativas.append(("dados-ia-local.json", (_dpapi_securestring(str(d.get("api_key_dpapi") or "")) or str(d.get("api_key") or "")).strip()))
    except Exception:
        pass
    vistos = []
    for origem, k in tentativas:
        vistos.append(f"{origem}: {len(k)} caracteres{'' if k.isascii() else ', estragada'}")
        if _chave_valida(k) and _chave_funciona(k):
            if origem != "chave-api.dat":
                _guardar_chave_dat(k)
            return k, origem
    # Na instalacao ninguem ve a janela: uma pergunta aqui deixava-a parada para sempre
    if "--instalacao" not in sys.argv and sys.stdin and sys.stdin.isatty():
        print("\nNao encontrei uma chave API valida do Open WebUI (" + "; ".join(vistos) + ").")
        print("Cria uma em http://localhost:8080 > Definicoes > Conta > Chaves API > Criar, e cola-a aqui (fica guardada cifrada).")
        for _ in range(3):
            k = input("Chave API: ").strip()
            if _chave_valida(k) and _chave_funciona(k):
                _guardar_chave_dat(k)
                return k, "escrita agora (guardada para as proximas vezes)"
            print("Essa chave nao funcionou. Tenta de novo.")
    return "", "; ".join(vistos)


_A_CORRER = {"t0": time.time()}


def _tempo_maximo(segundos: float) -> None:
    """A instalacao nunca fica presa no teste: passado este tempo, diz em que ponto estava e acaba."""
    def fim():
        print(f"   FALHOU ({time.time() - _A_CORRER['t0']:.1f} s) demorou demais e foi interrompido (a instalacao esta feita)", flush=True)
        os._exit(3)
    t = threading.Timer(segundos, fim)
    t.daemon = True
    t.start()


if "--instalacao" in sys.argv:
    _tempo_maximo(float(os.environ.get("IA_TESTE_MAX") or 420))

OW_KEY, ORIGEM_CHAVE = _chave_ow()
CON_KEY = os.environ.get("IA_CON_KEY", "").strip()

INSTALACAO = "--instalacao" in sys.argv
RESULTADOS: list[dict] = []
CHATS_CRIADOS: list[str] = []
MODELOS: list[str] = []


def modelo_ficheiros() -> str:
    """O modelo que o Rui usa para criar ficheiros (qwen4-q4); sem ele, o Automatico."""
    return "qwen4-q4" if "qwen4-q4" in MODELOS else "ia_local_auto.auto"


def log(t: str) -> None:
    print(t, flush=True)


# ---------------------------------------------------------------- utilitarios

def ow(metodo: str, caminho: str, timeout: float = 30, **kw) -> httpx.Response:
    h = {"Authorization": f"Bearer {OW_KEY}"}
    with httpx.Client(timeout=timeout) as c:
        return c.request(metodo, OW + caminho, headers=h, **kw)


def novo_chat(titulo: str, modelo: str) -> str:
    r = ow("POST", "/api/v1/chats/new", json={"chat": {"title": f"[Teste] {titulo}", "models": [modelo], "messages": [], "history": {"messages": {}}}})
    r.raise_for_status()
    cid = r.json()["id"]
    CHATS_CRIADOS.append(cid)
    return cid


def perguntar(modelo: str, mensagens: list, chat_id: str | None = None, timeout: float = 900, extra: dict | None = None) -> tuple[str, float]:
    """Pergunta ao Open WebUI como a app/o site fazem. Devolve (texto da resposta, segundos).
    Numa conversa gravada (chat_id), o Open WebUI exige o id da mensagem da resposta; se responder em segundo plano
    (task_id), le a resposta da propria conversa quando estiver pronta."""
    import uuid
    corpo = {"model": modelo, "messages": mensagens, "stream": False}
    msg_id = str(uuid.uuid4())
    if chat_id:
        corpo["chat_id"] = chat_id
        corpo["id"] = msg_id
    if extra:
        corpo.update(extra)
    t0 = time.time()
    r = ow("POST", "/api/chat/completions", timeout=timeout, json=corpo)
    if r.status_code == 409 and chat_id:
        # Versoes que querem a pergunta gravada na conversa antes da resposta
        guardar_mensagens(chat_id, modelo, mensagens)
        msg_id = corpo["id"] = str(uuid.uuid4())
        r = ow("POST", "/api/chat/completions", timeout=timeout, json=corpo)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    d = r.json()
    if isinstance(d, dict) and d.get("error"):
        raise RuntimeError(str(d.get("error"))[:300])
    if isinstance(d, dict) and "choices" not in d and chat_id:
        texto = esperar_resposta(chat_id, msg_id, t0 + timeout)
    else:
        try:
            texto = d["choices"][0]["message"]["content"] or ""
        except Exception:
            texto = json.dumps(d)[:500]
    dur = time.time() - t0
    if re.search(r"exceeds the available context|context size|context length", texto, re.IGNORECASE):
        raise RuntimeError("Erro de contexto: " + texto[:200])
    return texto, dur


def guardar_mensagens(chat_id: str, modelo: str, mensagens: list) -> None:
    """Grava as mensagens na conversa, como o site faz antes de pedir a resposta."""
    import uuid
    hist, anterior, lista = {}, None, []
    for m in mensagens:
        mid = str(uuid.uuid4())
        item = {"id": mid, "parentId": anterior, "childrenIds": [], "role": m["role"], "content": m["content"],
                "timestamp": int(time.time())}
        if m["role"] == "assistant":
            item["model"] = modelo
        if anterior:
            hist[anterior]["childrenIds"].append(mid)
        hist[mid] = item
        lista.append(item)
        anterior = mid
    ow("POST", f"/api/v1/chats/{chat_id}", json={"chat": {"models": [modelo], "messages": lista,
                                                         "history": {"messages": hist, "currentId": anterior}}})


def esperar_resposta(chat_id: str, msg_id: str, limite: float) -> str:
    while time.time() < limite:
        time.sleep(4)
        try:
            c = ow("GET", f"/api/v1/chats/{chat_id}").json().get("chat") or {}
            m = ((c.get("history") or {}).get("messages") or {}).get(msg_id) or {}
            if m.get("done") or (m.get("content") and not m.get("statusHistory")):
                return m.get("content") or ""
        except Exception:
            pass
    raise RuntimeError("A resposta nao chegou a tempo")


def resposta_final(txt: str) -> str:
    """Tira o raciocinio (<think>...</think>) e a linha "Automatico -> modelo" para avaliar so a resposta."""
    t = re.sub(r"<think>[\s\S]*?(</think>|$)", "", txt or "")
    t = re.sub(r"^\*?✦ Automatico[^\n]*\n", "", t.strip())
    return t.strip()


REG_OW = HOME / "IA-Local-registos" / "openwebui.log"


def registo_desde(pos: int) -> list[str]:
    """Linhas importantes do registo do Open WebUI escritas desde a posicao pos (o que o filtro e os servicos disseram)."""
    try:
        with open(REG_OW, "rb") as f:
            f.seek(pos)
            linhas = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return []
    boas = [l for l in linhas if re.search(r"\[ia_local|ERROR|Traceback|Exception|Error:|exceeds|refused|timed out", l)]
    return boas[-40:]


def pasta_chat(chat_id: str) -> Path:
    return FICHEIROS / f"web-{chat_id}"


def ficheiros_do_chat(chat_id: str) -> list[Path]:
    p = pasta_chat(chat_id)
    if not p.is_dir():
        return []
    return sorted([f for f in p.iterdir() if f.is_file() and not f.name.startswith("_") and not f.name.endswith(".anterior")],
                  key=lambda f: f.stat().st_mtime)


def node_exe() -> str | None:
    for c in (HOME / "IA-Local-node" / "node.exe", HOME / "IA-Local-node" / "node"):
        if c.is_file():
            return str(c)
    return None


def verificar_pagina(f: Path) -> list[str]:
    """Erros de JavaScript da pagina (sintaxe com node --check e execucao com o verificador jsdom)."""
    node = node_exe()
    if not node:
        return []
    erros = []
    txt = f.read_text(encoding="utf-8", errors="replace")
    scripts = re.findall(r"<script\b(?![^>]*\bsrc=)[^>]*>(.*?)</script\s*>", txt, re.IGNORECASE | re.DOTALL)
    (HOME / "IA-Local-registos").mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(scripts):
        tmp = HOME / "IA-Local-registos" / f"_teste_script_{i}.js"
        tmp.write_text(s, encoding="utf-8")
        r = subprocess.run([node, "--check", str(tmp)], capture_output=True, text=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            linha = next((l for l in (r.stderr or "").splitlines() if "Error" in l), (r.stderr or "").strip()[:200])
            erros.append(f"Sintaxe (script {i + 1}): {linha}")
        tmp.unlink(missing_ok=True)
    corredor = HOME / "IA-Local-node" / "verificador" / "testar.js"
    if corredor.is_file() and not erros:
        r = subprocess.run([node, str(corredor), str(f)], capture_output=True, text=True, timeout=90, cwd=str(corredor.parent),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            erros += json.loads((r.stdout or "").strip().splitlines()[-1]).get("erros", [])
        except Exception:
            pass
    return erros


def funcoes_js(txt: str) -> set[str]:
    return set(re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", txt))


def mcp(metodo: str, params: dict | None = None, sessao: str | None = None, ident: int = 1) -> tuple[dict, str | None]:
    h = {"Authorization": f"Bearer {CON_KEY}", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if sessao:
        h["Mcp-Session-Id"] = sessao
    corpo = {"jsonrpc": "2.0", "method": metodo, "params": params or {}}
    if not metodo.startswith("notifications/"):
        corpo["id"] = ident
    with httpx.Client(timeout=120) as c:
        r = c.post(CON + "/mcp", headers=h, json=corpo)
    s = r.headers.get("mcp-session-id") or sessao
    if r.status_code >= 400:
        raise RuntimeError(f"MCP {metodo}: HTTP {r.status_code} {r.text[:200]}")
    txt = r.text.strip()
    if not txt:
        return {}, s
    if txt.startswith("{"):
        return json.loads(txt), s
    dados = [l[5:].strip() for l in txt.splitlines() if l.startswith("data:")]
    return (json.loads(dados[-1]) if dados else {}), s


# ---------------------------------------------------------------- registo dos testes

def teste(nome: str, descricao: str, rapido: bool = True):
    def deco(fn):
        fn._teste = (nome, descricao, rapido)
        return fn
    return deco


def correr(fn) -> None:
    nome, desc, _ = fn._teste
    log(f"\n>> {desc}")
    t0 = _A_CORRER["t0"] = time.time()
    res = {"nome": nome, "descricao": desc, "estado": "ok", "detalhe": "", "segundos": 0.0, "dados": {}}
    try:
        pos_reg = REG_OW.stat().st_size
    except OSError:
        pos_reg = 0
    try:
        out = fn(res)
        if out == "saltado":
            res["estado"] = "saltado"
    except AssertionError as e:
        res["estado"] = "falhou"
        res["detalhe"] = str(e)
    except Exception as e:
        res["estado"] = "erro"
        res["detalhe"] = f"{type(e).__name__}: {e}"
        res["dados"]["traceback"] = traceback.format_exc()[-1500:]
    res["segundos"] = round(time.time() - t0, 1)
    reg = registo_desde(pos_reg)
    if reg and (res["estado"] in ("falhou", "erro") or any("[ia_local" in l for l in reg)):
        res["dados"]["registo"] = reg
    simb = {"ok": "OK", "falhou": "FALHOU", "erro": "ERRO", "saltado": "saltado"}[res["estado"]]
    log(f"   {simb} ({res['segundos']} s) {res['detalhe'][:300]}")
    RESULTADOS.append(res)


# ---------------------------------------------------------------- os testes

@teste("servicos", "Servicos a responder (Ollama, Open WebUI, ComfyUI, conectores, Qwen4 rapido)")
def t_servicos(res):
    falhas, estado = [], {}
    for nome, url in (("Ollama", OLLAMA + "/api/version"), ("Open WebUI", OW + "/health"), ("ComfyUI", COMFY + "/system_stats"),
                      ("Conectores", CON + "/ligar/info"), ("Qwen4 rapido (llama.cpp/Basalt)", LLAMA + "/health")):
        try:
            r = httpx.get(url, timeout=8)
            estado[nome] = r.status_code
            if r.status_code != 200:
                falhas.append(f"{nome} ({r.status_code})")
        except Exception as e:
            estado[nome] = str(e)[:80]
            falhas.append(f"{nome} (sem resposta)")
    res["dados"] = estado
    assert not falhas, "Nao respondem: " + ", ".join(falhas)


@teste("modelos", "Modelos disponiveis no chat")
def t_modelos(res):
    r = ow("GET", "/api/models")
    r.raise_for_status()
    ids = [m.get("id") for m in (r.json().get("data") or [])]
    MODELOS[:] = ids
    res["dados"] = {"modelos": ids}
    falta = [m for m in ("ia_local_auto.auto", "qwen4-q4") if m not in ids]
    assert not falta, "Faltam no seletor: " + ", ".join(falta)


@teste("chat_auto", "Pergunta simples com o modelo Automatico (resposta certa e em portugues)")
def t_chat_auto(res):
    m = "ia_local_auto.auto" if "ia_local_auto.auto" in MODELOS else (MODELOS[0] if MODELOS else "")
    txt, dur = perguntar(m, [{"role": "user", "content": "Em que ano comecou a Segunda Guerra Mundial? Responde numa frase curta, em portugues."}], timeout=300)
    final = resposta_final(txt)
    res["dados"] = {"modelo": m, "resposta": final[:400], "cabecalho": txt.split("\n", 1)[0][:80],
                    "raciocinio_visivel": "<think>" in txt, "segundos_resposta": round(dur, 1)}
    assert "1939" in final, f"Resposta sem 1939: {final[:150]}"
    limite = 120 if INSTALACAO else 45   # acabado de instalar, o modelo ainda pode estar a carregar
    assert dur < limite, f"Demorou {dur:.0f} s para uma pergunta simples (esperado < {limite} s)"


@teste("chat_qwen4", "Qwen4 rapido responde depressa e so em portugues (sem palavras de outras linguas)")
def t_chat_qwen4(res):
    if "qwen4-q4" not in MODELOS:
        res["detalhe"] = "qwen4-q4 nao esta instalado"
        return "saltado"
    t0 = time.time()
    txt, dur = perguntar("qwen4-q4", [{"role": "user", "content": "Escreve 3 frases sobre o Algarve, em portugues de Portugal."}], timeout=300)
    palavras = len(txt.split())
    res["dados"] = {"resposta": resposta_final(txt)[:400], "segundos": round(dur, 1), "palavras": palavras}
    assert palavras >= 20, f"Resposta curta demais ({palavras} palavras)"
    estranhas = palavras_estrangeiras(resposta_final(txt))
    res["dados"]["palavras_de_outras_linguas"] = estranhas
    assert not estranhas, "Mistura de linguas na resposta: " + ", ".join(estranhas)


@teste("revisao", "Revisao de codigo: quantos erros conhecidos encontra e quantos inventa", rapido=False)
def t_revisao(res):
    h = {"Authorization": f"Bearer {CON_KEY}"}
    if os.environ.get("GITHUB_ACTIONS"):   # sem placa grafica demorava uma hora
        return "saltado"
    try:
        d = httpx.get(CON + "/estado/prova-revisao", headers=h, timeout=20).json()
    except ValueError:
        d = {}
    if "versao" not in d:
        res["detalhe"] = "os conectores ainda nao sabem isto"
        return "saltado"
    if INSTALACAO and any(p.get("versao") == d["versao"] for p in d["provas"].values()):
        return "saltado"   # ja foi medido neste portatil: so se repete no teste completo
    httpx.post(CON + "/estado/acao?a=provar-revisao", headers=h, timeout=20)
    time.sleep(3)
    fim = time.time() + 900
    while time.time() < fim:
        d = httpx.get(CON + "/estado/prova-revisao", headers=h, timeout=20).json()
        if not d.get("a_medir"):
            break
        time.sleep(5)
    res["dados"] = d.get("provas") or {}
    assert res["dados"], "A medicao nao deu resultado"
    res["detalhe"] = "; ".join(f"{m}: encontrou {p['vistos']} de {p['erros']} erros, {p['falsos']} falso(s) alarme(s) em {p['certos']} ficheiros certos, {p['segundos']} s" +
                               (f", {p['falhas']} sem resposta" if p.get("falhas") else "") for m, p in res["dados"].items())


# Palavras que nao existem em portugues mas aparecem quando o modelo mistura espanhol/ingles
_ESTRANGEIRAS = {"conocida", "conocido", "también", "muy", "pero", "ciudad", "playa", "playas", "aguas", "hermosa", "hermoso",
                 "nuestro", "nuestra", "puede", "tiene", "donde", "cuando", "julio", "agosto", "julyo", "junho de", "the", "and",
                 "with", "beaches", "region", "known", "también", "historia y", "pueblos", "y la", "y el", "ellos", "esta es"}


def palavras_estrangeiras(texto: str) -> list:
    import re as _r
    t = " " + _r.sub(r"[^\wáàâãéêíóôõúçñ]+", " ", texto.lower()) + " "
    achadas = sorted({w for w in _ESTRANGEIRAS if f" {w} " in t and w not in ("junho de", "agosto")})
    if "ñ" in t:
        achadas.append("ñ")
    return achadas


@teste("velocidade", "Velocidade do Qwen4 rapido (tokens por segundo, motor llama.cpp ou Basalt)")
def t_velocidade(res):
    try:
        h = httpx.get(LLAMA + "/health", timeout=5)
    except Exception:
        res["detalhe"] = "Qwen4 rapido desligado"
        return "saltado"
    motor = "basalt" if ("loaded" in h.text or "basalt" in h.text.lower()) else "llama.cpp"
    res["dados"]["motor"] = motor
    pedido = {"model": "qwen4-q4", "stream": False, "max_tokens": 500, "temperature": 0.7,
              "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}
    medidas = []
    for i, texto in enumerate(["Escreve uma lista numerada de 25 cidades portuguesas, uma por linha, com uma frase curta sobre cada uma.",
                               "Escreve em Python uma funcao que ordena uma lista de dicionarios por uma chave, com docstring e 3 exemplos."]):
        t0 = time.time()
        r = httpx.post(LLAMA + "/v1/chat/completions", json={**pedido, "messages": [{"role": "user", "content": texto}]}, timeout=300)
        dur = time.time() - t0
        assert r.status_code == 200, f"HTTP {r.status_code}: {r.text[:150]}"
        n = int(((r.json().get("usage") or {}).get("completion_tokens")) or 0)
        tm = r.json().get("timings") or {}
        vel = tm.get("predicted_per_second") or (n / dur if dur else 0)
        medidas.append({"tipo": ["lista", "codigo"][i], "tokens": n, "segundos": round(dur, 1), "tok_s": round(float(vel), 1)})
    res["dados"]["medidas"] = medidas
    media = sum(m["tok_s"] for m in medidas) / len(medidas)
    res["dados"]["tok_s_media"] = round(media, 1)
    res["detalhe"] = f"{motor}: {media:.0f} tok/s em media"
    assert media >= 20, f"Lento: {media:.0f} tok/s (esperado >= 20)"


@teste("contexto_longo", "Conversa muito longa (~120 mil tokens) nao da erro de contexto")
def t_contexto(res):
    m = "qwen4-q4" if "qwen4-q4" in MODELOS else "ia_local_auto.auto"
    bloco = "```html\n" + ("<div class=\"linha\">conteudo de teste para encher o contexto do modelo</div>\n" * 2500) + "```"
    msgs = []
    for i in range(3):
        msgs += [{"role": "user", "content": f"Faz a versao {i + 1} da pagina."}, {"role": "assistant", "content": "Aqui esta:\n" + bloco}]
    msgs.append({"role": "user", "content": "Responde so com a palavra OK."})
    res["dados"]["caracteres"] = sum(len(x["content"]) for x in msgs)
    txt, dur = perguntar(m, msgs, timeout=600)
    res["dados"].update({"modelo": m, "resposta": txt[:200], "segundos": round(dur, 1)})
    assert txt.strip(), "Resposta vazia"


@teste("conectores_mcp", "Conectores (MCP): lista de ferramentas e estado do portatil")
def t_mcp(res):
    if not CON_KEY:
        res["detalhe"] = "sem a chave dos conectores"
        return "saltado"
    _, s = mcp("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "teste-ia-local", "version": "1"}})
    mcp("notifications/initialized", {}, s)
    lista, s = mcp("tools/list", {}, s, 2)
    nomes = [t["name"] for t in (lista.get("result") or {}).get("tools", [])]
    res["dados"]["ferramentas"] = len(nomes)
    assert len(nomes) >= 10, f"So {len(nomes)} ferramentas"
    t0 = time.time()
    r, s = mcp("tools/call", {"name": "pc_estado", "arguments": {}}, s, 3)
    res["dados"]["pc_estado_s"] = round(time.time() - t0, 1)
    conteudo = json.dumps(r.get("result") or r.get("error") or {}, ensure_ascii=False)
    res["dados"]["pc_estado"] = conteudo[:500]
    assert "error" not in r and not (r.get("result") or {}).get("isError"), "pc_estado falhou: " + conteudo[:200]
    # O servidor tem de continuar a responder enquanto uma ferramenta corre (antes ficava preso)
    assert httpx.get(CON + "/ligar/info", timeout=5).status_code == 200, "Conectores deixaram de responder depois da ferramenta"


@teste("rss", "Leitor de RSS do portatil (para paginas de noticias)")
def t_rss(res):
    r = httpx.get(CON + "/rss", params={"url": "https://feeds.feedburner.com/PublicoRSS"}, timeout=40)
    res["dados"] = {"estado": r.status_code, "bytes": len(r.content), "cors": r.headers.get("access-control-allow-origin")}
    assert r.status_code == 200, f"HTTP {r.status_code}: {r.text[:150]}"
    assert b"<item" in r.content or b"<entry" in r.content, "Resposta sem noticias"
    assert r.headers.get("access-control-allow-origin") == "*", "Falta o cabecalho CORS"
    proib = httpx.get(CON + "/rss", params={"url": "http://192.168.1.1/"}, timeout=10)
    assert proib.status_code == 403, "Deixou ler um endereco da rede de casa"


@teste("html_criar", "Criar um jogo em HTML (ficheiro gravado, sem erros de JavaScript)")
def t_html_criar(res):
    m = modelo_ficheiros()
    cid = novo_chat("jogo", m)
    res["dados"]["chat"] = cid
    txt, dur = perguntar(m, [{"role": "user", "content": "Cria um jogo da cobra simples em HTML, com um botao Iniciar, pontuacao e controlo pelas setas."}], cid, timeout=1500)
    res["dados"].update({"resposta": txt[:300], "segundos": round(dur, 1)})
    fs = [f for f in ficheiros_do_chat(cid) if f.suffix == ".html"]
    assert fs, "Nenhum ficheiro .html gravado. Resposta: " + txt[:200]
    f = fs[-1]
    conteudo = f.read_text(encoding="utf-8", errors="replace")
    res["dados"].update({"ficheiro": f.name, "linhas": conteudo.count("\n") + 1, "funcoes": len(funcoes_js(conteudo))})
    assert "```" not in txt, "O codigo apareceu no chat em vez de ficar so no ficheiro"
    assert conteudo.count("\n") > 60, f"Ficheiro curto ({conteudo.count(chr(10))} linhas)"
    erros = verificar_pagina(f)
    res["dados"]["erros_js"] = erros
    assert not erros, "Erros de JavaScript: " + "; ".join(erros[:3])
    t_html_criar.chat = cid


@teste("html_editar", "Alterar o jogo (so o pedido muda; nada de codigo apagado nem erros novos)")
def t_html_editar(res):
    cid = getattr(t_html_criar, "chat", None)
    if not cid or not [f for f in ficheiros_do_chat(cid) if f.suffix == ".html"]:
        res["detalhe"] = "o teste anterior nao criou o jogo"
        return "saltado"
    f = [f for f in ficheiros_do_chat(cid) if f.suffix == ".html"][-1]
    antes = f.read_text(encoding="utf-8", errors="replace")
    h0 = hashlib.sha1(antes.encode()).hexdigest()
    msgs = [{"role": "user", "content": "Cria um jogo da cobra simples em HTML, com um botao Iniciar, pontuacao e controlo pelas setas."},
            {"role": "assistant", "content": f"Criei o ficheiro {f.name}."},
            {"role": "user", "content": "Acrescenta um botao Pausa e muda o fundo da pagina para azul escuro."}]
    txt, dur = perguntar(modelo_ficheiros(), msgs, cid, timeout=1500)
    f2 = [x for x in ficheiros_do_chat(cid) if x.suffix == ".html"][-1]
    depois = f2.read_text(encoding="utf-8", errors="replace")
    perdidas = sorted(funcoes_js(antes) - funcoes_js(depois))
    res["dados"].update({"resposta": txt[:300], "segundos": round(dur, 1), "linhas_antes": antes.count("\n") + 1,
                         "linhas_depois": depois.count("\n") + 1, "funcoes_perdidas": perdidas})
    assert hashlib.sha1(depois.encode()).hexdigest() != h0, "O ficheiro nao mudou"
    assert re.search(r"pausa|pause", depois, re.IGNORECASE), "Nao ha botao Pausa"
    assert depois.count("\n") > antes.count("\n") * 0.7, "O ficheiro encolheu muito (codigo apagado?)"
    assert len(perdidas) <= 1, "Funcoes que desapareceram: " + ", ".join(perdidas[:8])
    erros = verificar_pagina(f2)
    res["dados"]["erros_js"] = erros
    assert not erros, "Erros de JavaScript depois da alteracao: " + "; ".join(erros[:3])


@teste("anexo_corrigir", "Anexar um site com erro e pedir 'poe isto a funcionar' (corrige o ficheiro anexado)")
def t_anexo(res):
    m = modelo_ficheiros()
    pagina = ("<!DOCTYPE html>\n<html lang=\"pt\"><head><meta charset=\"utf-8\"><title>Contador</title></head><body>\n"
              "<h1>Contador</h1>\n<p id=\"valor\">0</p>\n<button id=\"mais\" onclick=\"somar()\">Mais 1</button>\n"
              "<button id=\"zero\" onclick=\"limpar()\">Zerar</button>\n<script>\nvar total = 0;\n"
              "function somar() {\n  total = total + 1;\n  document.getElementById('valr').textContent = total;\n}\n"
              "</script>\n</body></html>\n")
    cid = novo_chat("anexo", m)
    up = ow("POST", "/api/v1/files/", timeout=120, files={"file": ("contador.html", pagina.encode(), "text/html")})
    assert up.status_code == 200, f"Nao consegui anexar o ficheiro (HTTP {up.status_code}: {up.text[:150]})"
    fid = up.json().get("id")
    ficheiro = {"type": "file", "id": fid, "name": "contador.html", "file": up.json()}
    txt, dur = perguntar(m, [{"role": "user", "content": "poe este site a funcionar"}], cid, timeout=1500, extra={"files": [ficheiro]})
    fs = [f for f in ficheiros_do_chat(cid) if f.suffix == ".html"]
    res["dados"].update({"resposta": resposta_final(txt)[:300], "segundos": round(dur, 1), "ficheiros": [f.name for f in ficheiros_do_chat(cid)]})
    assert not re.search(r"n[aã]o recebi|nenhum ficheiro|n[aã]o tenho acesso", txt, re.IGNORECASE), "O modelo diz que nao recebeu o ficheiro"
    assert fs, "Nao gravou o ficheiro corrigido. Resposta: " + resposta_final(txt)[:200]
    c = fs[-1].read_text(encoding="utf-8", errors="replace")
    assert "function limpar" in c or "limpar =" in c, "O botao Zerar continua sem codigo (falta limpar())"
    erros = verificar_pagina(fs[-1])
    res["dados"]["erros_js"] = erros
    assert not erros, "Ainda tem erros: " + "; ".join(erros[:3])
    try:
        ow("DELETE", f"/api/v1/files/{fid}")
    except Exception:
        pass


def _formato(res, ext: str, pedido: str, validar) -> None:
    cid = novo_chat(ext, modelo_ficheiros())
    txt, dur = perguntar(modelo_ficheiros(), [{"role": "user", "content": pedido}], cid, timeout=1500)
    fs = [f for f in ficheiros_do_chat(cid) if f.suffix.lower() == "." + ext]
    res["dados"].update({"resposta": txt[:300], "segundos": round(dur, 1), "ficheiros": [f.name for f in ficheiros_do_chat(cid)]})
    assert fs, f"Nao gravou nenhum .{ext} (gravou: {', '.join(f.name for f in ficheiros_do_chat(cid)) or 'nada'})"
    validar(fs[-1], res)


@teste("excel", "Pedido em Excel gera um .xlsx valido com dados", rapido=False)
def t_excel(res):
    def v(f, res):
        import openpyxl
        wb = openpyxl.load_workbook(f)
        ws = wb.active
        cel = [c.value for row in ws.iter_rows() for c in row if c.value not in (None, "")]
        res["dados"]["celulas"] = len(cel)
        assert len(cel) >= 10, f"Folha quase vazia ({len(cel)} celulas)"
    _formato(res, "xlsx", "Faz um Excel com um orcamento mensal: 6 linhas de despesas (descricao e valor em euros) e uma linha de total.", v)


@teste("word", "Pedido em Word gera um .docx valido", rapido=False)
def t_word(res):
    def v(f, res):
        import docx
        d = docx.Document(str(f))
        texto = " ".join(p.text for p in d.paragraphs)
        res["dados"]["palavras"] = len(texto.split())
        assert len(texto.split()) >= 60, f"Documento curto ({len(texto.split())} palavras)"
    _formato(res, "docx", "Escreve um documento Word com uma carta de apresentacao para um emprego de tecnico de informatica.", v)


@teste("powerpoint", "Pedido em PowerPoint gera um .pptx com os diapositivos pedidos", rapido=False)
def t_pptx(res):
    def v(f, res):
        import pptx
        p = pptx.Presentation(str(f))
        n = len(p.slides)
        res["dados"]["diapositivos"] = n
        assert n == 4, f"{n} diapositivos (pedidos 4, contando o do titulo)"
    _formato(res, "pptx", "Faz uma apresentacao em PowerPoint sobre energia solar com 4 diapositivos.", v)


@teste("pdf", "Pedido em PDF gera um .pdf com texto", rapido=False)
def t_pdf(res):
    def v(f, res):
        from pypdf import PdfReader
        r = PdfReader(str(f))
        texto = " ".join((pg.extract_text() or "") for pg in r.pages)
        res["dados"].update({"paginas": len(r.pages), "palavras": len(texto.split())})
        assert len(texto.split()) >= 40, f"PDF quase sem texto ({len(texto.split())} palavras)"
    _formato(res, "pdf", "Cria um PDF com uma lista de verificacao para a manutencao de um carro (pelo menos 8 pontos).", v)


@teste("csv", "Pedido em CSV gera um .csv com colunas", rapido=False)
def t_csv(res):
    def v(f, res):
        linhas = [l for l in f.read_text(encoding="utf-8-sig", errors="replace").splitlines() if l.strip()]
        res["dados"]["linhas"] = len(linhas)
        assert len(linhas) >= 6 and ("," in linhas[0] or ";" in linhas[0]), "CSV sem linhas ou colunas"
    _formato(res, "csv", "Gera um ficheiro CSV com 8 cidades portuguesas e a populacao aproximada de cada uma.", v)


@teste("pesquisa_web", "Pesquisa na web quando pedida na mensagem (resultados reais do DuckDuckGo)", rapido=False)
def t_web(res):
    pos = REG_OW.stat().st_size if REG_OW.exists() else 0
    # Sem o botao de pesquisa: basta pedir na mensagem
    txt, dur = perguntar("ia_local_auto.auto", [{"role": "user", "content": "Procura na internet qual e a capital da Australia. Responde numa frase."}],
                         timeout=300)
    final = resposta_final(txt)
    pesquisa = [l for l in registo_desde(pos) if "pesquisa web" in l or "ddgs" in l or "duckduckgo" in l]
    res["dados"].update({"resposta": final[:300], "segundos": round(dur, 1), "pesquisa": pesquisa})
    assert "camberra" in final.lower() or "canberra" in final.lower(), "Resposta sem Camberra: " + final[:150]
    assert not re.search(r"n[aã]o tenho acesso|sem acesso [aà] internet|n[aã]o consigo (aceder|pesquisar)", final, re.IGNORECASE), \
        "O modelo diz que nao tem acesso a internet (a pesquisa nao foi feita): " + final[:150]
    feita = [l for l in pesquisa if re.search(r"-> [1-9]\d* resultados", l)]
    assert feita, "A pesquisa na web nao devolveu resultados: " + (" | ".join(pesquisa)[:300] or "nenhuma pesquisa no registo")


@teste("pesquisa_noticias", "Pesquisa na web de uma noticia de hoje (resultados reais e fontes citadas)", rapido=False)
def t_noticias(res):
    pos = REG_OW.stat().st_size if REG_OW.exists() else 0
    txt, dur = perguntar("ia_local_auto.auto", [{"role": "user", "content": "Quais sao as noticias de hoje em Portugal? Resume as 3 principais."}], timeout=600)
    final = resposta_final(txt)
    pesquisa = [l for l in registo_desde(pos) if "pesquisa web" in l or "ddgs" in l or "duckduckgo" in l]
    res["dados"].update({"resposta": final[:400], "segundos": round(dur, 1), "pesquisa": pesquisa})
    assert any(re.search(r"-> [1-9]\d* resultados", l) for l in pesquisa), \
        "A pergunta sobre noticias de hoje nao fez pesquisa (ou nao houve resultados): " + (" | ".join(pesquisa)[:300] or "nada no registo")
    assert not re.search(r"n[aã]o tenho acesso|sem acesso [aà] internet", final, re.IGNORECASE), "Diz que nao tem internet: " + final[:150]
    assert re.search(r"\[\d\]", final), "A resposta nao cita as fontes ([1], [2]...): " + final[:200]


def _png_teste() -> bytes:
    """Imagem 256x256 simples (quadrado vermelho em fundo branco), sem bibliotecas."""
    import struct
    import zlib
    w = h = 256
    linhas = bytearray()
    for y in range(h):
        linhas.append(0)
        for x in range(w):
            dentro = 64 <= x < 192 and 64 <= y < 192
            linhas += bytes((220, 40, 40)) if dentro else bytes((255, 255, 255))
    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(bytes(linhas), 9)) + bloco(b"IEND", b""))


@teste("editar_foto", "Editar uma foto anexada (Qwen-Image-Edit): devolve a imagem alterada", rapido=False)
def t_editar_foto(res):
    m = next((x for x in MODELOS if x.startswith("ia_local_media.editar")), None)
    if not m:
        res["detalhe"] = "editor de imagens nao instalado"
        return "saltado"
    import base64
    url = "data:image/png;base64," + base64.b64encode(_png_teste()).decode()
    msg = [{"role": "user", "content": [{"type": "text", "text": "muda o quadrado vermelho para azul"},
                                        {"type": "image_url", "image_url": {"url": url}}]}]
    txt, dur = perguntar(m, msg, timeout=1200)
    res["dados"].update({"modelo": m, "resposta": txt[:300], "segundos": round(dur, 1)})
    assert not re.search(r"n[aã]o (recebi|encontrei) (a |nenhuma )?(foto|imagem)|anexa uma", txt, re.IGNORECASE), "Nao usou a foto anexada: " + txt[:200]
    assert re.search(r"!\[|\.png|\.jpg|/files/|data:image", txt), "Resposta sem imagem editada: " + txt[:200]


@teste("conectores_casa", "Conectores da casa e do carro (Tesla, painel solar, TV, soundbar) respondem")
def t_casa(res):
    if not CON_KEY:
        res["detalhe"] = "sem a chave dos conectores"
        return "saltado"
    _, s = mcp("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "teste-ia-local", "version": "1"}})
    mcp("notifications/initialized", {}, s)
    estados, falhas, n = {}, [], 10
    for ferramenta in ("tesla_estado", "solar_producao", "tv_estado", "soundbar_estado"):
        n += 1
        t0 = time.time()
        try:
            r, s = mcp("tools/call", {"name": ferramenta, "arguments": {}}, s, n)
        except Exception as e:
            falhas.append(f"{ferramenta}: {e}")
            continue
        texto = json.dumps(r.get("result") or r.get("error") or {}, ensure_ascii=False)
        segundos = round(time.time() - t0, 1)
        if re.search(r"n[aã]o (est[aá]|foi) configurad|sem token|falta (o|a) (token|chave)|config\.json", texto, re.IGNORECASE):
            estados[ferramenta] = f"nao configurado ({segundos} s)"
        elif "error" in r or (r.get("result") or {}).get("isError") or re.search(r'"erro"|Traceback', texto):
            estados[ferramenta] = f"ERRO ({segundos} s)"
            falhas.append(f"{ferramenta}: {texto[:160]}")
        else:
            estados[ferramenta] = f"ok ({segundos} s)"
    res["dados"]["conectores"] = estados
    res["detalhe"] = ", ".join(f"{k.split('_')[0]}: {v}" for k, v in estados.items())
    assert not falhas, "Conectores com erro: " + " | ".join(falhas)[:400]


@teste("desligar_preparado", "O 'Desligar tudo' consegue fechar tudo (tarefa do sistema e nada preso noutra sessao)")
def t_desligar(res):
    if os.name != "nt":
        return "saltado"
    import subprocess
    q = subprocess.run(["schtasks", "/query", "/tn", "IA Local (libertar servicos)"], capture_output=True, text=True)
    res["dados"]["tarefa"] = "existe" if q.returncode == 0 else (q.stderr or q.stdout).strip()[:200]
    ps = ("$r=@(); foreach($p in 8080,8188,8765,8081,11434){ foreach($c in @(Get-NetTCPConnection -LocalPort $p -State Listen -EA 0)){ "
          "$pr=Get-Process -Id $c.OwningProcess -EA 0; if($pr -and $pr.SessionId -eq 0){ $r+=\"$p:$($pr.ProcessName)\" } } }; $r -join ','")
    s0 = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60).stdout.strip()
    res["dados"]["sessao_0"] = s0 or "nenhum"
    assert q.returncode == 0, "Falta a tarefa 'IA Local (libertar servicos)': volta a correr o instalador"
    res["detalhe"] = ("servicos da sessao de arranque (a tarefa fecha-os): " + s0) if s0 else "pronto"


@teste("imagem", "Gerar uma imagem no ComfyUI pelo chat", rapido=False)
def t_imagem(res):
    m = next((x for x in MODELOS if x.startswith("ia_local_media.imagem")), None)
    if m and "ia_local_auto.auto" in MODELOS:
        m = "ia_local_auto.auto"   # como se pede no dia a dia: o Automatico tem de passar o pedido ao gerador de imagens
    if not m:
        res["detalhe"] = "modelo de imagem nao disponivel no chat"
        return "saltado"
    txt, dur = perguntar(m, [{"role": "user", "content": "Quero uma imagem de um gato laranja a dormir ao sol, fotografia"}], timeout=600)
    res["dados"].update({"modelo": m, "resposta": txt[:300], "segundos": round(dur, 1)})
    assert re.search(r"!\[|\.png|\.jpg|/files/|data:image", txt), "Resposta sem imagem: " + txt[:200]


@teste("ficheiro", "Criar um ficheiro a partir do chat")
def t_ficheiro(res):
    m = modelo_ficheiros()
    cid = novo_chat("ficheiro", m)
    txt, dur = perguntar(m, [{"role": "user", "content": "Cria o ficheiro frutas.csv com 3 frutas e o preco de cada uma."}], cid, timeout=400)
    fs = [f for f in ficheiros_do_chat(cid) if f.suffix == ".csv"]
    res["dados"].update({"resposta": txt[:300], "ficheiros": [f.name for f in fs], "segundos": round(dur, 1)})
    assert fs and fs[-1].read_text(encoding="utf-8", errors="replace").count("\n") >= 2, "O ficheiro nao foi gravado. Resposta: " + txt[:200]


# Depois de instalar: o essencial, em poucos minutos
T_INSTALACAO = [t_servicos, t_modelos, t_chat_auto, t_ficheiro, t_mcp, t_imagem, t_revisao]
TESTES = [t_servicos, t_modelos, t_chat_auto, t_chat_qwen4, t_velocidade, t_contexto, t_mcp, t_rss, t_html_criar, t_html_editar, t_anexo,
          t_casa, t_desligar, t_excel, t_word, t_pptx, t_pdf, t_csv, t_web, t_noticias, t_imagem, t_editar_foto]


# ---------------------------------------------------------------- relatorio

def relatorio_html(meta: dict) -> str:
    cor = {"ok": "#2e9e5b", "falhou": "#d9534f", "erro": "#d9534f", "saltado": "#999"}
    linhas = []
    for r in RESULTADOS:
        dados = {k: v for k, v in r["dados"].items() if k != "traceback"}
        linhas.append(
            f'<tr><td><b style="color:{cor[r["estado"]]}">{r["estado"].upper()}</b></td><td>{html.escape(r["descricao"])}</td>'
            f'<td>{r["segundos"]} s</td><td>{html.escape(r["detalhe"])}<details><summary>dados</summary><pre>'
            f'{html.escape(json.dumps(dados, ensure_ascii=False, indent=1)[:3000])}</pre></details></td></tr>')
    ok = sum(1 for r in RESULTADOS if r["estado"] == "ok")
    tot = sum(1 for r in RESULTADOS if r["estado"] != "saltado")
    return f"""<!doctype html><html lang="pt"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Teste IA Local {meta['inicio']}</title><style>:root{{color-scheme:light dark}}body{{font:15px system-ui;max-width:1000px;margin:auto;padding:24px}}
table{{border-collapse:collapse;width:100%}}td{{border-bottom:1px solid #8884;padding:8px;vertical-align:top}}pre{{white-space:pre-wrap;font-size:12px}}
.r{{font-size:28px;font-weight:700}}</style></head><body><h1>Teste automatico da IA Local</h1>
<p class="r">{ok} de {tot} testes passaram</p><p>{html.escape(meta['inicio'])} · {meta['duracao_min']} min · modo {meta['modo']} · {html.escape(meta['maquina'])}</p>
<p>Envia este relatorio (ou o ficheiro .json ao lado) ao Claude para ele corrigir o que falhou.</p>
<table>{''.join(linhas)}</table></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true", help="so os testes rapidos (~5-10 min)")
    ap.add_argument("--instalacao", action="store_true", help="so o essencial, depois de instalar (~3 min)")
    ap.add_argument("--saida", default=str(HOME / "IA-Local-registos"))
    a = ap.parse_args()
    if not OW_KEY:
        log("Nao consegui obter a chave API do Open WebUI: " + ORIGEM_CHAVE + ". Corre 'Reparar IA Local' e tenta de novo.")
        return 2
    log(f"Chave do Open WebUI: {ORIGEM_CHAVE}")
    inicio = datetime.now()
    log(f"Teste automatico da IA Local ({'rapido' if a.rapido else 'completo'}) - {inicio:%d/%m/%Y %H:%M}")
    for fn in (T_INSTALACAO if a.instalacao else TESTES):
        if a.rapido and not fn._teste[2]:
            continue
        correr(fn)
    for cid in CHATS_CRIADOS:
        try:
            ow("DELETE", f"/api/v1/chats/{cid}")
        except Exception:
            pass
    meta = {"inicio": f"{inicio:%Y-%m-%d %H:%M}", "duracao_min": round((datetime.now() - inicio).total_seconds() / 60, 1),
            "modo": "instalacao" if a.instalacao else "rapido" if a.rapido else "completo", "maquina": f"{platform.node()} {platform.platform()}"}
    saida = Path(a.saida)
    saida.mkdir(parents=True, exist_ok=True)
    base = saida / f"teste-{inicio:%Y%m%d-%H%M}"
    base.with_suffix(".json").write_text(json.dumps({"meta": meta, "resultados": RESULTADOS}, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_suffix(".html").write_text(relatorio_html(meta), encoding="utf-8")
    ok = sum(1 for r in RESULTADOS if r["estado"] == "ok")
    tot = sum(1 for r in RESULTADOS if r["estado"] != "saltado")
    log(f"\n=== {ok} de {tot} testes passaram ({meta['duracao_min']} min) ===")
    log(f"Relatorio: {base.with_suffix('.html')}")
    print("RELATORIO=" + str(base.with_suffix(".html")), flush=True)
    return 0 if ok == tot else 1


if __name__ == "__main__":
    sys.exit(main())
