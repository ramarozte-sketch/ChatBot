"""
Conectores do Rui - servidor MCP (Streamable HTTP) para o modelo local.

Ferramentas: Tesla (Tessie), producao solar (Growatt), TV Sony Bravia,
soundbar Samsung (SmartThings), GitHub e ficheiros do portatil.

Configuracao: config.json na mesma pasta (criado pelo script de instalacao).
Endereco: http://<portatil>:8765/mcp  (protegido pela "token" do config.json)
"""
from __future__ import annotations

import asyncio
import contextvars
import base64
import io
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
import threading
import wave
from pathlib import Path
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

PASTA = Path(__file__).resolve().parent
CONFIG_PATH = PASTA / "config.json"
_lock = threading.Lock()


def cfg() -> dict:
    """Le o config.json sempre de novo (podes edita-lo sem reiniciar)."""
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def save_cfg(c: dict) -> None:
    if not c.get("token") and CONFIG_PATH.exists() and CONFIG_PATH.stat().st_size > 20:
        raise RuntimeError("O config.json dos conectores esta ilegivel: nao escrevo por cima (corre o instalador para o reparar)")
    with _lock:
        tmp = CONFIG_PATH.with_name("config.json.tmp")
        tmp.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)


def need(key: str, what: str) -> str:
    v = str(cfg().get(key) or "").strip()
    if not v:
        raise RuntimeError(f"Falta configurar {what} ('{key}') no ficheiro {CONFIG_PATH}")
    return v


READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
ACT = ToolAnnotations(readOnlyHint=False, destructiveHint=True)

# O mcp >= 1.23 so aceita por defeito pedidos com Host "localhost" (protecao contra DNS rebinding) e responde
# "421 Invalid Host header" ao telemovel, que usa o IP de casa ou do Tailscale. O acesso ja esta protegido pela chave.
try:
    from mcp.server.transport_security import TransportSecuritySettings
    _SEGURANCA = {"transport_security": TransportSecuritySettings(enable_dns_rebinding_protection=False)}
except Exception:
    _SEGURANCA = {}

mcp = FastMCP(
    "Conectores do Rui",
    instructions="Conectores para o Tesla (Tessie), a casa (solar Growatt, TV Sony Bravia, soundbar Samsung), "
                 "o GitHub e os ficheiros do portatil do Rui. Responde em portugues de Portugal.",
    stateless_http=True,
    json_response=True,
    **_SEGURANCA,
)

# ----------------------------------------------------------------------
# Modo automatico / manual das ACOES para o chat web (Open WebUI do PC).
# O Open WebUI executa as ferramentas sem perguntar. No modo "manual" (por defeito) a primeira chamada de uma acao
# devolve um pedido de autorizacao; so se o utilizador disser que sim e o modelo repetir a MESMA chamada
# (passados uns segundos, dentro de 5 minutos) e que a acao e executada. A app do telemovel tem a sua propria
# confirmacao e nao e afetada. Muda em config.json: "aceitar_acoes_web": "manual" ou "auto".
# ----------------------------------------------------------------------
import functools
import re as _re

_pendentes: dict = {}
try:
    import pessoal   # notas, memoria, e-mail, luz, Home Assistant, historico, fila e definicoes
except Exception as _e_pessoal:   # sem ele o resto dos conectores continua a funcionar
    pessoal = None
    print("pessoal.py nao carregado:", _e_pessoal)
try:
    import espaco    # para onde vai o espaco em disco
except Exception as _e_espaco:
    espaco = None
    print("espaco.py nao carregado:", _e_espaco)
try:
    import revisao   # revisao completa de um projeto, por etapas
except Exception as _e_revisao:
    revisao = None
    print("revisao.py nao carregado:", _e_revisao)
_ESPERA_MIN_S = 6      # uma repeticao imediata do modelo nao conta como autorizacao do utilizador
_VALIDADE_S = 300


def _cliente_web() -> bool:
    try:
        req = mcp.get_context().request_context.request
        return req is not None and req.query_params.get("cliente") == "web"
    except Exception:
        return False


def _guarda_web(nome: str, args: tuple, kwargs: dict):
    if not _cliente_web():
        return None
    # Depois de ler e-mails pede-se sempre autorizacao, mesmo no modo automatico: um e-mail pode trazer ordens escondidas
    if str(cfg().get("aceitar_acoes_web", "manual")).strip().lower() == "auto" and not (pessoal and pessoal.email_recente()):
        return None
    agora = time.time()
    for k in [k for k, v in _pendentes.items() if v[1] < agora]:
        del _pendentes[k]
    chave = nome + json.dumps([list(args), kwargs], sort_keys=True, default=str)
    pend = _pendentes.get(chave)
    if pend and agora - pend[0] >= _ESPERA_MIN_S:
        del _pendentes[chave]
        return None
    if not pend:
        _pendentes[chave] = (agora, agora + _VALIDADE_S)
    pedido = ", ".join(f"{k}={v!r}" for k, v in kwargs.items())
    return (f"AUTORIZACAO NECESSARIA (modo manual). A acao '{nome}' ({pedido}) ainda NAO foi executada. "
            "Explica ao utilizador o que vais fazer e pergunta se autoriza. So se ele disser que sim, chama outra vez "
            "esta mesma ferramenta com exatamente os mesmos argumentos (a autorizacao vale 5 minutos). "
            "Nao a repitas sem ele responder.")


_tool_original = mcp.tool


def _tool_com_guarda(*a, **kw):
    dec = _tool_original(*a, **kw)
    if kw.get("annotations") is not ACT:
        return dec

    def aplicar(fn):
        @functools.wraps(fn)
        def envolvido(*args, **kwargs):
            r = _guarda_web(fn.__name__, args, kwargs)
            return r if r is not None else fn(*args, **kwargs)
        return dec(envolvido)
    return aplicar


mcp.tool = _tool_com_guarda

# ======================================================================
# Tesla (Tessie)
# ======================================================================
TESSIE = "https://api.tessie.com"


def _tessie_headers() -> dict:
    return {"Authorization": f"Bearer {need('tessie_token', 'o token do Tessie')}"}


def _vin() -> str:
    vin = str(cfg().get("tessie_vin") or "").strip()
    if vin:
        return vin
    r = httpx.get(f"{TESSIE}/vehicles", headers=_tessie_headers(), params={"only_active": "true"}, timeout=30)
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        raise RuntimeError("O Tessie nao devolveu nenhum carro")
    vin = results[0].get("vin")
    c = cfg()
    c["tessie_vin"] = vin
    save_cfg(c)
    return vin


def _tessie_cmd(command: str, **params: Any) -> str:
    q = {"wait_for_completion": "true", **{k: v for k, v in params.items() if v is not None}}
    r = httpx.post(f"{TESSIE}/{_vin()}/command/{command}", headers=_tessie_headers(), params=q, timeout=90)
    if r.status_code >= 400:
        return f"Falhou ({r.status_code}): {r.text[:300]}"
    ok = r.json().get("result")
    return "Feito." if ok else f"O carro nao confirmou o comando: {r.text[:300]}"


def _km(miles: Optional[float]) -> Optional[float]:
    return None if miles is None else round(miles * 1.609344, 1)


@mcp.tool(title="Tesla: estado", annotations=READ)
def tesla_estado() -> str:
    """Estado atual do Tesla: bateria, autonomia, carregamento, temperatura, climatizacao, trancas, quilometros e se esta em andamento."""
    r = httpx.get(f"{TESSIE}/{_vin()}/state", headers=_tessie_headers(), params={"use_cache": "true"}, timeout=30)
    r.raise_for_status()
    s = r.json()
    ch, cl, vs, dr = s.get("charge_state", {}), s.get("climate_state", {}), s.get("vehicle_state", {}), s.get("drive_state", {})
    info = {
        "estado": s.get("state"),
        "bateria_%": ch.get("battery_level"),
        "autonomia_km": _km(ch.get("battery_range")),
        "carregamento": ch.get("charging_state"),
        "limite_carga_%": ch.get("charge_limit_soc"),
        "amperes_carga": ch.get("charge_amps"),
        "potencia_carga_kw": ch.get("charger_power"),
        "minutos_para_carga_completa": ch.get("minutes_to_full_charge"),
        "temperatura_interior_c": cl.get("inside_temp"),
        "temperatura_exterior_c": cl.get("outside_temp"),
        "climatizacao_ligada": cl.get("is_climate_on"),
        "temperatura_definida_c": cl.get("driver_temp_setting"),
        "trancado": vs.get("locked"),
        "conta_km": _km(vs.get("odometer")),
        "sentinela": vs.get("sentry_mode"),
        "mudanca": dr.get("shift_state"),
        "velocidade_kmh": _km(dr.get("speed")),
    }
    return json.dumps({k: v for k, v in info.items() if v is not None}, ensure_ascii=False)


@mcp.tool(title="Tesla: localização", annotations=READ)
def tesla_localizacao() -> str:
    """Onde esta o Tesla (morada e coordenadas)."""
    r = httpx.get(f"{TESSIE}/{_vin()}/location", headers=_tessie_headers(), timeout=30)
    r.raise_for_status()
    return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool(title="Tesla: climatização", annotations=ACT)
def tesla_climatizacao(ligar: bool, temperatura_c: Optional[float] = None) -> str:
    """Liga ou desliga o ar condicionado/aquecimento do Tesla. Opcionalmente define a temperatura (15 a 28 C)."""
    out = []
    if temperatura_c is not None:
        out.append(_tessie_cmd("set_temperatures", temperature=temperatura_c))
    out.append(_tessie_cmd("start_climate" if ligar else "stop_climate"))
    return " ".join(out)


@mcp.tool(title="Tesla: trancar / destrancar", annotations=ACT)
def tesla_trancas(trancar: bool) -> str:
    """Tranca (trancar=true) ou destranca (trancar=false) o Tesla."""
    return _tessie_cmd("lock" if trancar else "unlock")


@mcp.tool(title="Tesla: carregamento", annotations=ACT)
def tesla_carregamento(
    acao: str,
    limite_percent: Optional[int] = None,
    amperes: Optional[int] = None,
) -> str:
    """Controla o carregamento. acao: 'iniciar', 'parar', 'limite' (usa limite_percent, 50-100), 'amperes' (usa amperes, 5-32),
    'abrir_porta' ou 'fechar_porta'."""
    a = acao.lower().strip()
    if a == "iniciar":
        return _tessie_cmd("start_charging")
    if a == "parar":
        return _tessie_cmd("stop_charging")
    if a == "limite":
        if limite_percent is None:
            return "Indica limite_percent."
        return _tessie_cmd("set_charge_limit", percent=max(50, min(100, int(limite_percent))))
    if a == "amperes":
        if amperes is None:
            return "Indica amperes."
        return _tessie_cmd("set_charging_amps", amps=max(1, min(48, int(amperes))))
    if a == "abrir_porta":
        return _tessie_cmd("open_charge_port")
    if a == "fechar_porta":
        return _tessie_cmd("close_charge_port")
    return "Acao desconhecida. Usa: iniciar, parar, limite, amperes, abrir_porta, fechar_porta."


@mcp.tool(title="Tesla: luzes, buzina e janelas", annotations=ACT)
def tesla_sinal(acao: str) -> str:
    """acao: 'luzes' (pisca as luzes), 'buzina', 'ventilar_janelas' ou 'fechar_janelas'."""
    mapa = {"luzes": "flash", "buzina": "honk", "ventilar_janelas": "vent_windows", "fechar_janelas": "close_windows"}
    cmd = mapa.get(acao.lower().strip())
    return _tessie_cmd(cmd) if cmd else "Acao desconhecida. Usa: luzes, buzina, ventilar_janelas, fechar_janelas."


# ======================================================================
# Solar (Growatt)
# ======================================================================
@mcp.tool(title="Solar: produção", annotations=READ)
def solar_producao() -> str:
    """Producao solar do inversor Growatt: potencia atual (W), energia de hoje e total (kWh)."""
    import growattServer  # type: ignore

    api = growattServer.GrowattApi(add_random_user_id=True, agent_identifier="ConectoresRui")
    login = api.login(need("growatt_user", "o utilizador Growatt (ShinePhone)"), need("growatt_password", "a palavra-passe Growatt"))
    if not login.get("success"):
        return f"Login Growatt falhou: {login.get('msg') or login.get('error') or login}"
    user_id = login["user"]["id"]
    plants = api.plant_list(user_id)
    data = plants.get("data") or []
    out = []
    for p in data:
        out.append({
            "central": p.get("plantName"),
            "potencia_atual": p.get("currentPower"),
            "energia_hoje": p.get("todayEnergy"),
            "energia_total": p.get("totalEnergy"),
        })
    totals = plants.get("totalData") or {}
    return json.dumps({"centrais": out, "totais": totals}, ensure_ascii=False)


# ======================================================================
# TV Sony Bravia (rede local, chave pre-partilhada)
# ======================================================================
def _bravia(service: str, method: str, params: Optional[list] = None, version: str = "1.0") -> Any:
    ip = need("bravia_ip", "o IP da TV Sony")
    psk = need("bravia_psk", "a chave pre-partilhada (PSK) da TV")
    body = {"method": method, "id": 1, "params": params or [], "version": version}
    r = httpx.post(f"http://{ip}/sony/{service}", json=body, headers={"X-Auth-PSK": psk}, timeout=10)
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(f"A TV respondeu com erro: {j['error']}")
    return j.get("result")


@mcp.tool(title="TV: estado", annotations=READ)
def tv_estado() -> str:
    """Estado da TV Sony Bravia: ligada ou nao, volume e o que esta a dar."""
    info: dict[str, Any] = {}
    try:
        info["energia"] = (_bravia("system", "getPowerStatus") or [{}])[0].get("status")
    except Exception as e:
        return f"Nao consegui falar com a TV: {e}"
    try:
        vols = (_bravia("audio", "getVolumeInformation") or [[]])[0]
        info["volume"] = [{"saida": v.get("target"), "volume": v.get("volume"), "mudo": v.get("mute")} for v in vols]
    except Exception:
        pass
    try:
        info["a_dar"] = (_bravia("avContent", "getPlayingContentInfo") or [{}])[0]
    except Exception:
        info["a_dar"] = "app ou ecra inicial"
    return json.dumps(info, ensure_ascii=False)


@mcp.tool(title="TV: ligar / desligar", annotations=ACT)
def tv_energia(ligar: bool) -> str:
    """Liga (ligar=true) ou desliga a TV Sony Bravia."""
    _bravia("system", "setPowerStatus", [{"status": bool(ligar)}])
    return "TV ligada." if ligar else "TV desligada."


@mcp.tool(title="TV: volume", annotations=ACT)
def tv_volume(volume: Optional[int] = None, mudo: Optional[bool] = None) -> str:
    """Define o volume da TV (0-100) e/ou silencia (mudo=true) ou tira o silencio (mudo=false)."""
    out = []
    if volume is not None:
        _bravia("audio", "setAudioVolume", [{"target": "speaker", "volume": str(max(0, min(100, int(volume))))}])
        out.append(f"Volume {volume}.")
    if mudo is not None:
        _bravia("audio", "setAudioMute", [{"status": bool(mudo)}])
        out.append("Silenciada." if mudo else "Som ativo.")
    return " ".join(out) or "Nada a fazer."


@mcp.tool(title="TV: abrir app", annotations=ACT)
def tv_abrir_app(nome: str) -> str:
    """Abre uma app na TV pelo nome (ex.: YouTube, Netflix, Prime Video, Disney+, Cockpit TV)."""
    apps = _bravia("appControl", "getApplicationList") or [[]]
    lista = apps[0] if apps and isinstance(apps[0], list) else []
    alvo = nome.lower().strip()
    escolhido = next((a for a in lista if alvo in str(a.get("title", "")).lower()), None)
    if not escolhido:
        nomes = ", ".join(sorted({str(a.get("title")) for a in lista})[:60])
        return f"Nao encontrei '{nome}'. Apps disponiveis: {nomes}"
    _bravia("appControl", "setActiveApp", [{"uri": escolhido["uri"]}])
    return f"A abrir {escolhido.get('title')}."


# ======================================================================
# Soundbar Samsung (SmartThings)
# ======================================================================
ST = "https://api.smartthings.com/v1"


def _st_token() -> str:
    return need("smartthings_token", "o token SmartThings")


def _st_refresh() -> bool:
    """Renova o token SmartThings por OAuth, se houver client_id/secret/refresh_token no config."""
    c = cfg()
    cid, sec, rt = c.get("smartthings_client_id"), c.get("smartthings_client_secret"), c.get("smartthings_refresh_token")
    if not (cid and sec and rt):
        return False
    basic = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    r = httpx.post(
        "https://api.smartthings.com/oauth/token",
        data={"grant_type": "refresh_token", "client_id": cid, "refresh_token": rt},
        headers={"Authorization": f"Basic {basic}"},
        timeout=20,
    )
    if r.status_code != 200:
        return False
    j = r.json()
    c["smartthings_token"] = j.get("access_token", c.get("smartthings_token"))
    if j.get("refresh_token"):
        c["smartthings_refresh_token"] = j["refresh_token"]
    save_cfg(c)
    return True


def _st(method: str, path: str, body: Optional[dict] = None) -> Any:
    for tentativa in range(2):
        r = httpx.request(method, ST + path, json=body, headers={"Authorization": f"Bearer {_st_token()}"}, timeout=20)
        if r.status_code == 401 and tentativa == 0 and _st_refresh():
            continue
        if r.status_code == 401:
            raise RuntimeError("Token SmartThings expirado ou invalido. Gera outro em account.smartthings.com/tokens e poe-no no config.json.")
        r.raise_for_status()
        return r.json() if r.content else {}
    return {}


def _soundbar_id() -> str:
    dev = str(cfg().get("soundbar_device_id") or "").strip()
    if dev:
        return dev
    items = _st("GET", "/devices").get("items", [])
    for d in items:
        caps = {c.get("id") for comp in d.get("components", []) for c in comp.get("capabilities", [])}
        nome = f"{d.get('label', '')} {d.get('name', '')}".lower()
        if "audioVolume" in caps and ("soundbar" in nome or "q990" in nome or "hw-" in nome):
            c = cfg()
            c["soundbar_device_id"] = d["deviceId"]
            save_cfg(c)
            return d["deviceId"]
    raise RuntimeError("Nao encontrei a soundbar na conta SmartThings")


def _st_cmd(capability: str, command: str, args: Optional[list] = None) -> None:
    c = {"component": "main", "capability": capability, "command": command}
    if args is not None:
        c["arguments"] = args
    _st("POST", f"/devices/{_soundbar_id()}/commands", {"commands": [c]})


@mcp.tool(title="Soundbar: estado", annotations=READ)
def soundbar_estado() -> str:
    """Estado da soundbar Samsung HW-Q990B: ligada, volume, silencio e entrada."""
    st = _st("GET", f"/devices/{_soundbar_id()}/status").get("components", {}).get("main", {})

    def val(cap: str, attr: str) -> Any:
        return (st.get(cap, {}).get(attr) or {}).get("value")

    info = {
        "ligada": val("switch", "switch"),
        "volume": val("audioVolume", "volume"),
        "mudo": val("audioMute", "mute"),
        "entrada": val("samsungvd.audioInputSource", "inputSource") or val("mediaInputSource", "inputSource"),
        "a_tocar": val("audioTrackData", "audioTrackData"),
    }
    return json.dumps({k: v for k, v in info.items() if v is not None}, ensure_ascii=False)


@mcp.tool(title="Soundbar: controlo", annotations=ACT)
def soundbar_controlo(
    ligar: Optional[bool] = None,
    volume: Optional[int] = None,
    mudo: Optional[bool] = None,
    entrada: Optional[str] = None,
) -> str:
    """Controla a soundbar: ligar (true/false), volume (0-100), mudo (true/false), entrada (ex.: HDMI1, HDMI2, digital, wifi, bluetooth)."""
    out = []
    if ligar is not None:
        _st_cmd("switch", "on" if ligar else "off")
        out.append("Ligada." if ligar else "Desligada.")
    if volume is not None:
        _st_cmd("audioVolume", "setVolume", [max(0, min(100, int(volume)))])
        out.append(f"Volume {volume}.")
    if mudo is not None:
        _st_cmd("audioMute", "mute" if mudo else "unmute")
        out.append("Silenciada." if mudo else "Som ativo.")
    if entrada:
        try:
            _st_cmd("samsungvd.audioInputSource", "setInputSource", [entrada])
        except Exception:
            _st_cmd("mediaInputSource", "setInputSource", [entrada])
        out.append(f"Entrada {entrada}.")
    return " ".join(out) or "Nada a fazer."


# ======================================================================
# GitHub
# ======================================================================
GH = "https://api.github.com"
import mimetypes as _mt
_mt.add_type("application/vnd.android.package-archive", ".apk")   # sem isto o telemovel recebia o APK como texto


def _gh(method: str, path: str, **kw: Any) -> httpx.Response:
    h = {"Authorization": f"Bearer {need('github_token', 'o token do GitHub')}",
         "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    r = httpx.request(method, GH + path, headers=h, timeout=60, follow_redirects=True, **kw)
    if r.status_code >= 400:
        dica = ""
        if r.status_code == 403 or (r.status_code == 404 and method != "GET"):
            falta = "Workflows: Read and write" if "workflow" in r.text.lower() else "Actions: Read and write" if "/actions/" in path else "Contents: Read and write"
            dica = f" (o token do GitHub guardado no portatil precisa da permissao '{falta}' neste repositorio. Diz isto ao Rui e para: com git ou outros comandos da o mesmo)"
        raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}{dica}")
    return r


# Codigo de um projeto: tanto pode estar solto no repositorio como dentro de um .zip (ex.: Raspadinha). Dentro de um zip o caminho
# escreve-se "raspadinha.zip/raspadinha/app/build.gradle.kts".
_LIXO_REPO = re.compile(r"(^|/)(node_modules|build|\.gradle|\.idea|__pycache__|dist)/")


def _nome_repo(repositorio: str) -> str:
    r = str(repositorio or "").strip().strip("/")
    r = re.sub(r"^(https?://)?github\.com/", "", r).removesuffix(".git")
    return r if re.fullmatch(r"[\w.-]+/[\w.-]+", r) else _achar_repo(r)["full_name"]


def _gh_bytes(repo: str, caminho: str, ref: str = "") -> bytes:
    from urllib.parse import quote
    h = {"Authorization": f"Bearer {need('github_token', 'o token do GitHub')}", "Accept": "application/vnd.github.raw+json", "X-GitHub-Api-Version": "2022-11-28"}
    r = httpx.get(f"{GH}/repos/{repo}/contents/{quote(caminho)}", params={"ref": ref} if ref else None, headers=h, timeout=120, follow_redirects=True)
    if r.status_code >= 400:
        raise RuntimeError(f"GitHub {r.status_code}: nao consegui ler {caminho}")
    return r.content


def _arvore(repo: str, ref: str = "") -> list:
    """Ficheiros do repositorio: [(caminho, sha, tamanho)]."""
    ref = ref or _gh("GET", f"/repos/{repo}").json().get("default_branch") or "main"
    try:
        t = _gh("GET", f"/repos/{repo}/git/trees/{ref}", params={"recursive": "1"}).json().get("tree") or []
    except RuntimeError as e:
        if "GitHub 409" in str(e):   # "Git Repository is empty": acabado de criar
            return []
        raise
    return [(i["path"], i["sha"], i.get("size") or 0) for i in t if i["type"] == "blob"]


def _abrir_zip(dados: bytes):
    import zipfile
    return zipfile.ZipFile(io.BytesIO(dados))


def _partir(caminho: str) -> tuple:
    """'x.zip/a/b.kt' -> ('x.zip', 'a/b.kt'); sem zip -> (caminho, '')."""
    c = caminho.strip().replace("\\", "/").strip("/").removeprefix("./")
    m = re.match(r"(?i)(.+?\.zip)(?:!?/+(.*))?$", c)
    return (m.group(1), m.group(2) or "") if m and m.group(2) else (c, "")


def _localizar(repo: str, caminho: str, ref: str = "") -> tuple:
    """Onde esta mesmo o ficheiro: (caminho no git, sha, caminho dentro do zip). Aceita so o nome ou o fim do caminho."""
    git, dentro = _partir(caminho)
    arv = _arvore(repo, ref)
    por = {p: sha for p, sha, _ in arv}
    if not dentro and git in por:
        return git, por[git], ""
    zips = [p for p in por if p.lower().endswith(".zip")]
    if dentro:
        zips = [z for z in zips if z.lower() == git.lower()] or [z for z in zips if z.lower().endswith("/" + git.lower())]
        if not zips:
            raise RuntimeError(f"Nao existe {git} em {repo}")
    alvo = dentro or git
    achados = [] if dentro else [(p, por[p], "") for p in por if p.lower().endswith("/" + alvo.lower()) and not _LIXO_REPO.search(p)]
    if not achados:
        for z in zips:
            nomes = [n for n in _abrir_zip(_gh_bytes(repo, z, ref)).namelist() if not n.endswith("/")]
            exato = [n for n in nomes if n == alvo]
            achados += [(z, por[z], n) for n in exato or [n for n in nomes if n.lower().endswith("/" + alvo.lower()) and not _LIXO_REPO.search(n)]]
    if len(achados) == 1:
        return achados[0]
    if achados:
        raise RuntimeError("Ha varios ficheiros com esse nome, diz qual: " + "; ".join(f"{a}/{c}" if c else a for a, _, c in achados[:10]))
    raise RuntimeError(f"Nao encontrei '{caminho}' em {repo}. Ve os caminhos com github_listar.")


def _ler_repo(repo: str, caminho: str, ref: str = "") -> tuple:
    git, sha, dentro = _localizar(repo, caminho, ref)
    dados = _gh_bytes(repo, git, ref)
    return git, sha, dentro, (_abrir_zip(dados).read(dentro) if dentro else dados), dados


def _verificar_codigo(caminho: str, antes: bytes, novo: str) -> tuple:
    """(recusar, nota). So recusa o que estraga: um ficheiro que ja estava partido pode ser arranjado aos poucos."""
    nav = getattr(pessoal, "navegador", None)
    if revisao and caminho.lower().endswith((".xml", ".json", ".py", ".kt", ".java")):
        partido = lambda t: next((a["texto"] for a in revisao._escrita({caminho: t}, None)), "")
        e = partido(novo)
        if e and not (antes and partido(antes.decode("utf-8", "replace"))):
            return f"NAO gravei: {e}. Corrige e tenta outra vez.", ""
        return "", ""
    if not nav or not caminho.lower().endswith((".html", ".htm", ".js", ".mjs")):
        return "", ""
    try:
        e = nav.erros_codigo(caminho, novo)
        if not e:
            return "", ""
        if antes and nav.erros_codigo(caminho, antes.decode("utf-8", "replace")):
            return "", f" ATENCAO: o ficheiro ainda tem um erro de escrita que o impede de funcionar ({e}). Corrige-o antes de compilar."
        return f"NAO gravei: com esta alteracao o codigo deixava de funcionar. {e} Corrige o excerto e tenta outra vez.", ""
    except Exception as x:
        print("verificar codigo:", x)
        return "", ""


_CDN = re.compile(r"https://(?:cdnjs\.cloudflare\.com|cdn\.jsdelivr\.net|unpkg\.com)/[^\s\"']+")


def _montar_pagina(repo: str, sha: str, d: str) -> tuple | None:
    """Poe em d os ficheiros da pagina de um projeto. (pasta, pagina, deitado, pontes) ou None se nao for uma pagina nem uma app com WebView."""
    import zipfile
    with zipfile.ZipFile(io.BytesIO(_gh("GET", f"/repos/{repo}/zipball/{sha}").content)) as z:
        nomes = [n for n in z.namelist() if not n.endswith("/")]
        fonte = "\n".join(z.read(n).decode("utf-8", "replace") for n in nomes if n.endswith((".kt", ".java")) and "/src/main/" in n)
        m = re.search(r"file:///android_asset/([\w./-]+\.html?)", fonte)
        pag = next((n for n in nomes if m and n.endswith("/src/main/assets/" + m[1])), "")
        if pag:
            base, dentro = pag[:pag.index("/src/main/assets/")] + "/src/main/assets/", m[1]
        elif not fonte:
            topo = nomes[0].split("/", 1)[0] + "/" if nomes else ""
            dentro = next((c for c in ("index.html", "docs/index.html", "public/index.html", "src/index.html") if topo + c in nomes), "")
            if not dentro:
                return None
            base = topo
        else:
            return None
        raiz = (Path(d) / "app").resolve()
        for n in nomes:
            alvo = (raiz / n[len(base):]).resolve() if n.startswith(base) else None
            if alvo and raiz in alvo.parents and z.getinfo(n).file_size < 30_000_000:
                alvo.parent.mkdir(parents=True, exist_ok=True)
                alvo.write_bytes(z.read(n))
        yml = "\n".join(z.read(n).decode("utf-8", "replace") for n in nomes if "/.github/workflows/" in n)
        man = "\n".join(z.read(n).decode("utf-8", "replace") for n in nomes if n.endswith("/src/main/AndroidManifest.xml"))
    # Ficheiros que so aparecem na compilacao (ex.: curl ... -o app/src/main/assets/three.min.js)
    for linha in yml.splitlines():
        u, o = _CDN.search(linha), re.search(r"/src/main/assets/([\w./-]+)", linha)
        if u and o and ("curl" in linha or "wget" in linha):
            alvo = (raiz / o[1]).resolve()
            if raiz in alvo.parents and not alvo.exists():
                g = httpx.get(u[0], timeout=30, follow_redirects=True)
                if g.status_code == 200 and len(g.content) < 10_000_000:
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    alvo.write_bytes(g.content)
    return raiz, dentro, "landscape" in man.lower(), re.findall(r"addJavascriptInterface\([^\"]*\"(\w+)\"", fonte)   # as pontes so existem dentro do Android


def _experimentar_projeto(repo: dict, sha: str) -> str:
    """Se a app for uma pagina dentro de um WebView, abre-a no Chrome do portatil: compilar nao apanha os erros de JavaScript, nem um jogo que nao se ve."""
    nav = getattr(pessoal, "navegador", None)
    if not nav or int(repo.get("size") or 0) > 60_000:
        return ""
    visto: dict = {}
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            m = _montar_pagina(repo["full_name"], sha, d)
            if not m:
                return ""
            n, erros = nav.experimentar_app(m[0], m[0] / m[1], m[2], m[3], visto)
    except Exception as x:
        print("experimentar projeto:", x)
        return ""
    curto = repo["full_name"].split("/")[-1]
    if erros:
        return (" ATENCAO: a app ainda NAO funciona, nao digas que esta pronta. Experimentei-a no Chrome do portatil e deu erro " + "; ".join(erros)
                + f". Le essa zona com github_ler e corrige com github_editar. Se a causa nao for clara, mede antes de mudar: github_experimentar(projeto='{curto}', medir='({{a: variavel1, b: variavel2}})') corre em segundos e sem compilar. "
                "Confirma com github_experimentar que ficou bem, e so entao chama github_compilar outra vez.")
    if visto.get("pintado"):
        return f" Experimentei-a no Chrome do portatil: respondeu a {n} toques sem erros" + (f", comecei a jogar ({', '.join(visto['tocou'])})" if visto.get("tocou") else "") + " e a zona de desenho aparece no ecra" + (f", mas {visto['notas'][0]}" if visto.get("notas") else "") + ". Falta o Rui dizer se faz o que queria."
    return f" Experimentei-a no Chrome do portatil: abriu e respondeu a {n} toques sem erros (so vi erros de codigo, nao se o jogo esta bem feito)." if n else " Abri-a no Chrome do portatil sem erros."


_MEDIDO: dict = {}      # (conversa, repositorio) -> {sha, n, vistas}: o que ja se mediu neste mesmo codigo
_MEDIR_MAX = 12


def _norm_toques(t: str) -> str:
    return ",".join(x.strip().lower() for x in str(t or "").split(",") if x.strip())


@mcp.tool(title="GitHub: experimentar e medir", annotations=READ)
def github_experimentar(projeto: str = "", medir: str = "", toques: str = "") -> str:
    """Abre o codigo atual de um jogo ou app em HTML do GitHub no Chrome do portatil, comeca uma partida e diz o que se ve: se aparece desenho, se fica fora do ecra ou cortado, e erros. Leva segundos e nao precisa de compilar.
    Usa-a ANTES de mudar codigo quando algo nao aparece, aparece cortado, nao se mexe ou esta no sitio errado, e DEPOIS de cada correcao para confirmar.
    medir = expressao JavaScript a calcular durante a partida, para ver os valores verdadeiros em vez de adivinhar (ex.: '({W, H, camara: CAM.pos})' ou 'proj(0,0,0)'). toques = botoes a carregar, por ordem e separados por virgulas (vazio = comeca sozinho)."""
    nav = getattr(pessoal, "navegador", None)
    if not nav:
        return "Falta o conector do Chrome neste portatil: corre o instalador da IA local."
    r = _achar_repo(_da_conversa(projeto))
    repo, ramo = r["full_name"], r.get("default_branch") or "main"
    _passo("codigo", "A experimentar no Chrome")
    sha = _gh("GET", f"/repos/{repo}/commits/{ramo}").json()["sha"]
    pasta = _contexto_conversa()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        m = _montar_pagina(repo, sha, d)
        if not m:
            return f"{repo} nao e uma pagina nem uma app feita com uma pagina, por isso nao abre no Chrome. Usa github_rever, que a experimenta num telemovel virtual."
        return _medir_pagina(nav, f"{repo} no commit {sha[:7]}", m, medir, toques, pasta, repo, sha, "github_editar", "compila com github_compilar (se mudaste codigo desde a ultima compilacao) e ")


def _medir_pagina(nav, titulo: str, m: tuple, medir: str, toques: str, pasta: tuple, alvo: str, sha: str, editar: str, acabar: str) -> str:
    """Abre a pagina, joga, mede e conta. m = (pasta, pagina, deitado, pontes do Android); sha = versao do codigo."""
    # O modelo chegou a alternar entre as mesmas duas medidas 40 vezes sem mexer no codigo: a terceira ja nao se corre
    if (pasta[0], alvo) not in _MEDIDO or _MEDIDO[pasta[0], alvo]["sha"] != sha:
        _MEDIDO[pasta[0], alvo] = {"sha": sha, "n": 0, "vistas": {}}
    feito, chave = _MEDIDO[pasta[0], alvo], (re.sub(r"\s+", "", medir), _norm_toques(toques))
    vezes, antes = feito["vistas"].get(chave, (0, ""))
    if vezes >= 2 or feito["n"] >= _MEDIR_MAX:
        return ((f"NAO REPETI: ja mediste isto {vezes} vezes" if vezes >= 2 else f"NAO MEDI: ja experimentaste {feito['n']} vezes") + " neste mesmo codigo e nada mudou desde entao. "
                f"Decide com o que ja sabes: se ha um erro, corrige-o ja com {editar}; se esta bem, {acabar}responde ao Rui. "
                "O que nao conseguiste confirmar, diz que nao testaste." + (f"\nUltimo resultado desta medida:\n{antes[:1500]}" if antes else ""))
    v = nav.medir_app(m[0], Path(m[0]) / m[1], m[2], [t.strip() for t in toques.split(",") if t.strip()], medir, pasta)
    js = [e for e in v["js"] if not any(re.search(r"\b" + re.escape(i) + r"\b", e) for i in m[3])]
    ls = [f"Codigo de {titulo}. Toquei em: {', '.join(v['tocou']) or 'nada (nao vi nenhum botao de comecar)'}."]
    ls += ["ERRO DE CODIGO: " + e for e in js] + ["PROBLEMA " + e for e in v["erros"]]
    if not js and not v["erros"]:
        ls.append("Sem erros. " + ("A zona de desenho aparece no ecra (" + f"{v['pintado']:.1f}% com desenho)" if v["pintado"] else "Nao ha uma zona de desenho (canvas) com alguma coisa la dentro") + ("; " + v["notas"][0] if v["notas"] else "") + ".")
    ls.append("Medidas: " + json.dumps(v["medidas"], ensure_ascii=False, default=str)[:900])
    if medir.strip():
        ls.append(f"medir deu erro: {v['valor_erro']}" if v.get("valor_erro") else "medir = " + json.dumps(v.get("valor"), ensure_ascii=False, default=str)[:3000])
    ls.append("Textos no ecra: " + v["textos"])
    ls.append("Imagem: " + (f"http://localhost:{cfg().get('porta') or 8765}/f/{pasta[0]}/{v['imagem']}" if pasta[2] == "web" else f"[ficheiro:{pasta[0]}/{v['imagem']}]"))
    if js or v["erros"]:
        ls.append(f"Corrige a causa com {editar} e experimenta outra vez para confirmar." + (" So depois compila." if acabar else ""))
    feito["n"] += 1
    if feito["n"] >= _MEDIR_MAX - 4:
        ls.append(f"Ja vao {feito['n']} experiencias neste mesmo codigo (maximo {_MEDIR_MAX}): corrige o que falta ou conclui.")
    feito["vistas"][chave] = (vezes + 1, "\n".join(l for l in ls if not l.startswith("Imagem: ")))
    if hasattr(nav, "_ram_livre_mb") and nav._ram_livre_mb() < 5000:
        nav.fechar_ja()
    return "\n".join(ls)


def _historico(tipo: str, alvo: dict, antes: bytes | None, depois: bytes, conversa: str | None = None) -> None:
    """Para se poder ver a diferenca e anular (pagina Alteracoes)."""
    if pessoal:
        pessoal.registar_alteracao(tipo, alvo, antes, depois, _contexto_conversa()[0] if conversa is None else conversa)


def _gravar_repo(repo: str, git: str, sha: str, dentro: str, novo: bytes, dados_git: bytes, mensagem: str, ref: str = "") -> str:
    """Commit de um ficheiro; se estiver dentro de um zip, refaz o zip mantendo tudo o resto igual."""
    import zipfile
    if dentro:
        saida, trocou = io.BytesIO(), False
        with _abrir_zip(dados_git) as z, zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as o:
            for i in z.infolist():
                e = i.filename == dentro
                trocou |= e
                o.writestr(i, novo if e else z.read(i))   # (o ZipInfo guarda data, permissoes e compressao)
            if not trocou:
                o.writestr(dentro, novo)
        novo = saida.getvalue()
    from urllib.parse import quote
    corpo: dict[str, Any] = {"message": mensagem.strip() or "Alteracao pedida na IA local", "content": base64.b64encode(novo).decode()}
    if sha:
        corpo["sha"] = sha
    if ref:
        corpo["branch"] = ref
    return str(_gh("PUT", f"/repos/{repo}/contents/{quote(git)}", json=corpo).json().get("commit", {}).get("sha") or "")


@mcp.tool(title="GitHub: repositórios", annotations=READ)
def github_repositorios() -> str:
    """Lista os repositorios do Rui (mais recentes primeiro)."""
    repos = _gh("GET", "/user/repos", params={"per_page": 100, "sort": "pushed"}).json()
    return "\n".join(f"{r['full_name']} ({'privado' if r['private'] else 'publico'})" for r in repos)


@mcp.tool(title="GitHub: listar pasta", annotations=READ)
def github_listar(repositorio: str = "", pasta: str = "") -> str:
    """Lista os ficheiros de um projeto do GitHub, incluindo os que estao dentro de ficheiros .zip. repositorio = nome do projeto
    (ex.: 'raspadinha' ou 'ramarozte-sketch/ChatBot'); sem ele, usa o desta conversa. Sem pasta mostra o projeto todo; com pasta, so essa (ex.: 'app/src')."""
    repo = _nome_repo(_da_conversa(repositorio))
    git, dentro = _partir(pasta)
    linhas = []
    for p, _, tam in _arvore(repo):
        if p.lower().endswith(".zip"):
            if pasta and not p.lower().startswith(git.lower()):
                continue
            try:
                linhas += [f"{p}/{i.filename} ({i.file_size})" for i in _abrir_zip(_gh_bytes(repo, p)).infolist()
                           if not i.is_dir() and not _LIXO_REPO.search(i.filename) and i.filename.startswith(dentro)]
            except Exception as e:
                linhas.append(f"{p} (zip que nao consegui abrir: {type(e).__name__})")
        elif not _LIXO_REPO.search(p) and (not pasta or (not dentro and (p == git or p.startswith(git + "/")))):
            linhas.append(f"{p} ({tam})")
    if not linhas and not pasta:
        return f"O repositorio {repo} existe mas esta vazio. Cria os ficheiros um a um com github_escrever (comeca pelo README.md) e no fim usa github_compilar."
    if not linhas:
        return f"Nada em '{pasta}' no repositorio {repo}."
    if len(linhas) > 400:
        from collections import Counter
        base = len(pasta.strip("/").split("/")) if pasta.strip("/") else 0
        c = Counter("/".join(l.split("/")[:base + 2]) if l.count("/") > base + 1 else l for l in linhas)
        return f"{repo}: {len(linhas)} ficheiros; pastas (pede uma com pasta=...):\n" + "\n".join(f"{k}{f'/ ({n} ficheiros)' if n > 1 else ''}" for k, n in list(c.items())[:300])
    return f"{repo} (caminho e tamanho em bytes):\n" + "\n".join(linhas)


@mcp.tool(title="GitHub: ler ficheiro", annotations=READ)
def github_ler(repositorio: str = "", caminho: str = "", procurar: str = "", linha_inicial: int = 1) -> str:
    """Le um ficheiro de um projeto do GitHub (tambem dentro de um .zip: 'raspadinha.zip/raspadinha/app/build.gradle.kts'; chega o fim do
    caminho, ex.: 'MainActivity.kt'). Num ficheiro grande usa procurar='texto' para ver so as zonas onde aparece, ou linha_inicial para continuar."""
    if not caminho.strip():
        return "Falta o campo caminho. Usa github_listar para veres os ficheiros."
    repo = _nome_repo(_da_conversa(repositorio))
    git, _, dentro, dados, _ = _ler_repo(repo, caminho)
    onde = f"{git}/{dentro}" if dentro else git
    if b"\0" in dados[:4000]:
        return f"{onde} e um ficheiro binario ({len(dados)} bytes)."
    ls = dados.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n")
    if procurar.strip():
        q = procurar.strip().lower()
        nl = [k for k, l in enumerate(ls) if q in l.lower()]
        if not nl:
            return f"'{procurar}' nao aparece em {onde} ({len(ls)} linhas)."
        zonas: list = []
        for k in nl:
            a, b = max(0, k - 12), min(len(ls), k + 13)
            if zonas and a <= zonas[-1][1]:
                zonas[-1][1] = b
            else:
                zonas.append([a, b])
        txt = ""
        for n, (a, b) in enumerate(zonas):
            z = f"--- linhas {a + 1}-{b} ---\n" + "\n".join(l[:2000] for l in ls[a:b]) + "\n"
            if len(txt) + len(z) > 24000:
                txt += f"(mais {len(zonas) - n} zonas: usa um texto mais especifico)"
                break
            txt += z
        return f"{onde} ({len(ls)} linhas, {len(nl)} ocorrencias)\n{txt}"
    a = max(1, int(linha_inicial)) - 1
    txt, k = "", a
    while k < len(ls) and len(txt) + len(ls[k]) < 26000:
        txt += ls[k] + "\n"
        k += 1
    if k == a and k < len(ls):
        txt, k = ls[k][:26000] + " (linha cortada)\n", k + 1
    return f"{onde} (linhas {a + 1}-{k} de {len(ls)})\n{txt}" + (f"(continua: linha_inicial={k + 1}, ou usa procurar)" if k < len(ls) else "")


@mcp.tool(title="GitHub: estado das compilações", annotations=READ)
def github_compilacoes(repositorio: str = "") -> str:
    """Ultimas execucoes do GitHub Actions de um repositorio (estado e resultado). Sem repositorio, usa o desta conversa."""
    repositorio = _nome_repo(_da_conversa(repositorio))
    runs = _gh("GET", f"/repos/{repositorio}/actions/runs", params={"per_page": 5}).json().get("workflow_runs", [])
    return "\n".join(
        f"#{r['run_number']} {r['name']} [{r['head_branch']}] {r['status']}/{r.get('conclusion')} - {r['display_title'][:60]} ({r['created_at']})"
        for r in runs
    ) or "Sem execucoes."


@mcp.tool(title="GitHub: erro da última compilação", annotations=READ)
def github_ultimo_erro(repositorio: str = "") -> str:
    """Linhas com erros do log da ultima compilacao falhada no GitHub Actions. Sem repositorio, usa o desta conversa."""
    repo = _nome_repo(_da_conversa(repositorio))
    runs = _gh("GET", f"/repos/{repo}/actions/runs", params={"status": "failure", "per_page": 1}).json().get("workflow_runs", [])
    return _erros_run(repo, runs[0]["id"]) if runs else "Nao ha compilacoes falhadas."


def _erros_run(repo: str, run_id: int, limite: int = 20000) -> str:
    jobs = _gh("GET", f"/repos/{repo}/actions/runs/{run_id}/jobs").json().get("jobs", [])
    job = next((j for j in jobs if j.get("conclusion") == "failure"), None)
    if not job:
        return "Nao encontrei o passo que falhou."
    log = [re.sub(r"^\S+Z ", "", l) for l in _gh("GET", f"/repos/{repo}/actions/jobs/{job['id']}/logs").text.splitlines()]
    # Primeiro os erros do compilador (dizem o ficheiro e a linha); so se nao houver, tudo o que fala de erros
    comp = list(dict.fromkeys(l.strip() for l in log if re.search(r"^\s*(e: |error:|ERROR:)|\.(kt|java|xml|kts|gradle):\d+.*error|error: ", l)))
    errado = re.compile(r"(?i)(error|exception|failed|unresolved|FAILURE|what went wrong)")
    keep = set(range(max(0, len(log) - (10 if comp else 30)), len(log)))
    if not comp:
        for i, l in enumerate(log):
            if errado.search(l):
                keep.update(range(max(0, i - 3), min(len(log), i + 6)))
    passo = next((p["name"] for p in job.get("steps") or [] if p.get("conclusion") == "failure"), "")
    resto = "\n".join(log[i] for i in sorted(keep))
    return f"Falhou no passo: {passo or job['name']}\n" + ("\n".join(comp)[:limite * 3 // 4] + "\n...\n" if comp else "") + resto[-(limite // 4 if comp else limite):]


def _simples(t: str) -> str:
    import unicodedata
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower())


def _achar_repo(projeto: str) -> dict:
    """Repositorio do Rui pelo nome (completo, parcial ou com pequenas diferencas)."""
    import difflib
    alvo = str(projeto or "").strip().strip("/")
    if re.fullmatch(r"[\w.-]+/[\w.-]+", alvo):
        try:
            return _gh("GET", f"/repos/{alvo}").json()
        except RuntimeError:
            alvo = alvo.split("/")[-1]
    repos = _gh("GET", "/user/repos", params={"per_page": 100, "sort": "pushed"}).json()
    a = _simples(alvo)
    if not a:
        raise RuntimeError("Diz de que projeto queres o APK. Repositorios: " + ", ".join(r["name"] for r in repos[:20]))
    for igual in (lambda n: n == a, lambda n: n.startswith(a) or a.startswith(n) and len(n) > 3, lambda n: len(a) > 3 and a in n):
        r = next((r for r in repos if igual(_simples(r["name"]))), None)   # a lista vem do mais recente para o mais antigo
        if r:
            return r
    perto = difflib.get_close_matches(a, [_simples(r["name"]) for r in repos], 3, 0.7)
    if perto:
        return next(r for r in repos if _simples(r["name"]) == perto[0])
    raise RuntimeError(f"Nao encontrei nenhum repositorio parecido com '{projeto}'. Os mais recentes: " + ", ".join(r["name"] for r in repos[:15]))


_APK_MAX = 300_000_000


def _baixar_gh(caminho: str, destino: Path, aceitar: str) -> None:
    h = {"Authorization": f"Bearer {need('github_token', 'o token do GitHub')}", "Accept": aceitar, "X-GitHub-Api-Version": "2022-11-28"}
    with httpx.stream("GET", GH + caminho, headers=h, timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as r:
        if r.status_code >= 400:
            r.read()
            raise RuntimeError(f"GitHub {r.status_code} ao descarregar" + (" (o token precisa da permissao 'Actions: Read')" if r.status_code in (401, 403) and "artifacts" in caminho else ""))
        tam = 0
        with open(destino, "wb") as f:
            for b in r.iter_bytes(1 << 18):
                tam += len(b)
                if tam > _APK_MAX:
                    raise RuntimeError("Ficheiro demasiado grande (mais de 300 MB)")
                f.write(b)


def _melhor_apk(nomes: list) -> str:
    """Entre varios APK: o de producao e para todos os telemoveis, antes dos de teste ou de um so processador."""
    def pts(n):
        x = n.lower()
        return (("debug" in x or "unsigned" in x or "androidtest" in x) * 4 + ("x86" in x) * 3 + ("armeabi" in x) * 2 + ("arm64" in x) - ("universal" in x) - ("release" in x), len(x))
    return min(nomes, key=pts)


@mcp.tool(title="GitHub: obter APK", annotations=READ)
async def github_apk(projeto: str) -> str:
    """Vai buscar o APK mais recente de um projeto Android do Rui (releases ou compilacoes do GitHub Actions) e entrega-o nesta conversa,
    pronto a instalar. Usa SEMPRE esta ferramenta quando pedirem o APK, a app compilada ou o instalador Android de um projeto.
    projeto = nome do projeto ou do repositorio (ex.: 'raspadinha')."""
    return await asyncio.to_thread(_obter_apk, projeto)   # o download demora: nao pode parar os outros conectores


def _obter_apk(projeto: str, run: dict | None = None) -> str:
    """run = compilacao acabada de fazer: so interessa o APK dela (ou a release que ela publicou)."""
    import tempfile
    import zipfile
    repo = _achar_repo(projeto)
    nome, ramo = repo["full_name"], repo.get("default_branch") or "main"
    pasta, titulo, origem = _contexto_conversa()
    d = FICHEIROS_DIR / pasta
    d.mkdir(parents=True, exist_ok=True)
    cands, erros = [], []   # (data, tipo, versao, dados)
    try:
        for r in _gh("GET", f"/repos/{nome}/releases", params={"per_page": 15}).json():
            apks = {a["name"]: a for a in r.get("assets") or [] if a["name"].lower().endswith(".apk")}
            if run and apks and max(a.get("updated_at") or "" for a in apks.values()) < run["created_at"]:
                break
            if apks and not r.get("draft"):
                a = apks[_melhor_apk(list(apks))]
                cands.append((a.get("updated_at") or r.get("published_at") or "", "release", r.get("tag_name") or r.get("name") or "", a))
                break
    except RuntimeError as e:
        erros.append(str(e))
    try:
        todos = _gh("GET", f"/repos/{nome}/actions/" + (f"runs/{run['id']}/artifacts" if run else "artifacts"), params={"per_page": 50}).json().get("artifacts") or []
        arts = [a for a in todos if not a.get("expired")]
        if todos and not arts:
            erros.append(f"o APK da compilacao de {todos[0]['created_at'][:10]} ja foi apagado pelo GitHub (guarda-os 90 dias); e preciso compilar outra vez em Actions > Run workflow")
        do_ramo = [a for a in arts if (a.get("workflow_run") or {}).get("head_branch") == ramo] or arts
        # primeiro os que dizem "apk" ou "release" no nome; os relatorios de testes ficam para o fim
        do_ramo.sort(key=lambda a: a["created_at"], reverse=True)
        do_ramo.sort(key=lambda a: not re.search(r"apk|release|app", a["name"], re.I))
        cands += [(a["created_at"], "compilacao", f"compilacao de {a['created_at'][:10]}", a) for a in do_ramo[:3]]
    except RuntimeError as e:
        erros.append(str(e))
    # A release e publicada segundos depois do artefacto da mesma compilacao: so conta como mais recente o que passar de 10 minutos
    from datetime import datetime
    def quando(c):
        try:
            return datetime.fromisoformat(c[0].replace("Z", "+00:00")).timestamp() + (600 if c[1] == "release" else 0)
        except ValueError:
            return 0.0
    cands.sort(key=quando, reverse=True)
    for data, tipo, versao, a in cands:
        fd, tmp_nome = tempfile.mkstemp(suffix=".tmp", dir=str(PASTA))
        os.close(fd)   # no Windows um ficheiro aberto nao se pode mudar de nome
        tmp, de_teste = Path(tmp_nome), "debug" in a["name"].lower()
        try:
            if tipo == "release":
                _baixar_gh(f"/repos/{nome}/releases/assets/{a['id']}", tmp, "application/octet-stream")
            else:
                _baixar_gh(f"/repos/{nome}/actions/artifacts/{a['id']}/zip", tmp, "application/vnd.github+json")
                with zipfile.ZipFile(tmp) as z:
                    apks = [i.filename for i in z.infolist() if i.filename.lower().endswith(".apk") and 0 < i.file_size <= _APK_MAX]
                    if not apks:
                        continue
                    tmp2 = tmp.with_suffix(".apk")
                    de_teste = "debug" in _melhor_apk(apks).lower()
                    with z.open(_melhor_apk(apks)) as e, open(tmp2, "wb") as s:
                        while b := e.read(1 << 20):
                            s.write(b)
                tmp.unlink()
                tmp = tmp2
            valido = zipfile.is_zipfile(tmp)
            if valido:
                with zipfile.ZipFile(tmp) as z:
                    valido = "AndroidManifest.xml" in z.namelist()
            if not valido:
                erros.append(f"{a['name']} nao e um APK valido")
                continue
            fim = d / (_slug(f"{repo['name']}-{versao if tipo == 'release' else data[:16].replace(':', '').replace('T', '-')}", 80) + ".apk")
            tmp.replace(fim)
            if not (d / "_conversa.json").exists():
                (d / "_conversa.json").write_text(json.dumps({"titulo": titulo, "origem": origem}, ensure_ascii=False), encoding="utf-8")
            res = f"Aqui esta o APK mais recente de {repo['name']}: {fim.name} ({fim.stat().st_size / 1048576:.1f} MB, {versao}, publicado a {data[8:10]}/{data[5:7]}/{data[:4]})."
            if de_teste:
                res += " Se o Android disser que ha um conflito com a app instalada, desinstala primeiro a versao antiga (os APK de teste mudam de assinatura em cada compilacao)."
            if origem == "web":
                from urllib.parse import quote
                res += f" Descarregar: http://localhost:{cfg().get('porta') or 8765}/f/{pasta}/{quote(fim.name)}?dl=1"
            return res + ("" if origem == "web" else f" [ficheiro:{pasta}/{fim.name}]")   # a app troca a marca por um botao
        except (RuntimeError, OSError, zipfile.BadZipFile, httpx.HTTPError) as e:
            erros.append(f"{type(e).__name__}: {str(e)[:150]}")
        finally:
            tmp.unlink(missing_ok=True)
    try:
        runs = _gh("GET", f"/repos/{nome}/actions/runs", params={"per_page": 1}).json().get("workflow_runs", [])
        estado = (f" A ultima compilacao ({runs[0]['created_at'][:10]}) ficou: {runs[0].get('conclusion') or runs[0]['status']}." if runs
                  else " Este repositorio nunca foi compilado no GitHub Actions (nao tem compilacao automatica).")
    except RuntimeError:
        estado = ""
    return f"O projeto {nome} nao tem nenhum APK publicado (nem em Releases, nem nas compilacoes recentes).{estado}" + (" Detalhe: " + "; ".join(erros[:3]) if erros else "")


def _copiar_pasta_repo(origem: str, pasta: str, destino: str, ramo: str) -> int:
    """Passa os ficheiros de uma pasta de um repositorio para a raiz de outro, num so commit. Nao mexe na origem."""
    ro = _gh("GET", f"/repos/{origem}").json()
    pre = pasta.strip("/") + "/" if pasta.strip("/") else ""
    arv = _gh("GET", f"/repos/{origem}/git/trees/{ro.get('default_branch') or 'main'}", params={"recursive": "1"}).json()
    fs = [i for i in arv.get("tree") or [] if i["type"] == "blob" and i["path"].startswith(pre)]
    if not fs:
        raise RuntimeError(f"A pasta {pasta or '(raiz)'} nao existe em {origem}")
    if arv.get("truncated") or len(fs) > 400 or sum(i.get("size") or 0 for i in fs) > 40_000_000:
        raise RuntimeError("A pasta e grande demais para copiar de uma vez (mais de 400 ficheiros ou 40 MB)")
    novos = []
    for i in fs:
        b = _gh("GET", f"/repos/{origem}/git/blobs/{i['sha']}").json()
        sha = _gh("POST", f"/repos/{destino}/git/blobs", json={"content": b["content"], "encoding": b.get("encoding") or "base64"}).json()["sha"]
        novos.append({"path": i["path"][len(pre):], "mode": i.get("mode") or "100644", "type": "blob", "sha": sha})
    topo = _gh("GET", f"/repos/{destino}/git/ref/heads/{ramo}").json()["object"]["sha"]
    base = _gh("GET", f"/repos/{destino}/git/commits/{topo}").json()["tree"]["sha"]
    if not any(n["path"].startswith(".github/workflows/") for n in novos) and any(n["path"].startswith("settings.gradle") for n in novos):
        sha = _gh("POST", f"/repos/{destino}/git/blobs", json={"content": _YAML_APK, "encoding": "utf-8"}).json()["sha"]
        novos.append({"path": ".github/workflows/apk.yml", "mode": "100644", "type": "blob", "sha": sha})
    arvore = _gh("POST", f"/repos/{destino}/git/trees", json={"base_tree": base, "tree": novos}).json()["sha"]
    c = _gh("POST", f"/repos/{destino}/git/commits", json={"message": f"Copia de {origem}/{pasta}", "tree": arvore, "parents": [topo]}).json()["sha"]
    _gh("PATCH", f"/repos/{destino}/git/refs/heads/{ramo}", json={"sha": c})
    return len(novos)


@mcp.tool(title="GitHub: criar repositório", annotations=ACT)
def github_criar_repositorio(nome: str, descricao: str = "", publico: bool = False, copiar_de: str = "") -> str:
    """Cria um repositorio novo na conta do Rui. Usa-a no INICIO de cada projeto, app ou jogo novo, em vez de o por dentro de um repositorio de outro projeto.
    nome = nome curto sem espacos (ex.: voltflip). publico = so se o Rui pedir. copiar_de = opcional, para passar um projeto que ficou numa pasta de outro repositorio
    para um so dele, num passo: 'repositorio/pasta' (ex.: 'Raspadinha/voltflip'). A origem nao e alterada."""
    import unicodedata
    n = unicodedata.normalize("NFKD", str(nome or "").split("/")[-1]).encode("ascii", "ignore").decode()
    n = re.sub(r"[^A-Za-z0-9._-]+", "-", n).strip("-.")[:80]
    if not n:
        return "Falta o nome do repositorio."
    origem = pasta = ""
    if copiar_de.strip():   # confirma a origem antes de criar, para nao deixar um repositorio vazio
        x = re.sub(r"^(https?://)?github\.com/", "", copiar_de.strip().strip("/")).replace("/tree/main/", "/").split("/")
        if len(x) >= 3 and x[0].lower() == str(_gh("GET", "/user").json().get("login") or "").lower():
            x = x[1:]
        origem, pasta = _achar_repo(x[0])["full_name"], "/".join(x[1:])
        if pasta and not any(p.startswith(pasta + "/") for p, _, _ in _arvore(origem)):
            return f"Nao criei nada: a pasta {pasta} nao existe em {origem}."
    dono = str(_gh("GET", "/user").json().get("login") or "")
    try:
        ja = _gh("GET", f"/repos/{dono}/{n}").json()
        return f"O repositorio {ja['full_name']} ja existe. Se e deste projeto, usa-o; se nao, escolhe outro nome."
    except RuntimeError as e:
        if "GitHub 404" not in str(e):
            raise
    try:
        rep = _gh("POST", "/user/repos", json={"name": n, "description": str(descricao or "")[:300], "private": not publico, "auto_init": True}).json()
    except RuntimeError as e:
        if "GitHub 403" in str(e) or "GitHub 404" in str(e):
            return ("NAO criei: o token do GitHub guardado no portatil nao pode criar repositorios. Diz ao Rui para, em github.com/settings/personal-access-tokens, abrir o token e por "
                    "'Administration' (ou 'Repository creation') em Read and write, com 'All repositories'. Nao ponhas o projeto dentro de outro repositorio.")
        raise
    cheio, ramo = rep["full_name"], rep.get("default_branch") or "main"
    _lembrar_repo(cheio)   # daqui para a frente a conversa trabalha neste
    fim = f"Repositorio {cheio} criado ({'publico' if publico else 'privado'}): https://github.com/{cheio}. "
    if origem:
        for k in range(5):   # acabado de criar, o ramo demora uns segundos a aparecer
            try:
                _gh("GET", f"/repos/{cheio}/git/ref/heads/{ramo}")
                break
            except RuntimeError:
                time.sleep(1 + k)
        try:
            q = _copiar_pasta_repo(origem, pasta, cheio, ramo)
        except RuntimeError as e:
            return fim + f"Mas nao consegui copiar os ficheiros de {copiar_de}: {e}. O repositorio ficou criado e vazio."
        return fim + f"Copiei {q} ficheiros de {origem}/{pasta}, que ficou como estava. Agora usa github_compilar com o projeto '{n}'."
    return fim + (f"Escreve la os ficheiros com github_escrever (repositorio '{n}'), um de cada vez. Numa app Android: settings.gradle.kts, build.gradle.kts, app/build.gradle.kts, gradle.properties, o manifesto e o codigo. "
                  "NAO escrevas .github/workflows, gradlew nem gradle-wrapper: o github_compilar trata da compilacao. O icone e um desenho vetorial em res/drawable (um .png nao se escreve em texto). "
                  "Divide o codigo por varios ficheiros com menos de 300 linhas cada, para depois se poderem alterar.")


# Em que repositorio cada conversa tem estado a trabalhar. O modelo trocava-os: escreveu um jogo dentro do repositorio de outro, e
# continuava a mexer na copia antiga depois de o projeto ja ter um so dele.
_REPOS_CONVERSA = Path.home() / "IA-Local-registos" / "repos-conversas.json"
_trinco_repos = threading.Lock()
_PASTAS_COMUNS = {"app", "src", "gradle", "docs", "portatil", "assets", "public", "server", "client", "web", "android", "lib", "test", "tests", "scripts", "tools"}


def _repos_conversas() -> dict:
    try:
        d = json.loads(_REPOS_CONVERSA.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _lembrar_repo(repo: str) -> None:
    conversa = _contexto_conversa()[0]
    if conversa.startswith("geral-"):
        return
    with _trinco_repos:
        d = _repos_conversas()
        d.pop(conversa, None)
        d[conversa] = repo
        try:
            _REPOS_CONVERSA.parent.mkdir(parents=True, exist_ok=True)
            tmp = _REPOS_CONVERSA.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(list(d.items())[-300:]), ensure_ascii=False, indent=0), encoding="utf-8")
            tmp.replace(_REPOS_CONVERSA)
        except OSError:
            pass


_BINARIO = re.compile(r"(?i)\.(png|jpe?g|webp|gif|ico|jar|apk|aar|so|dex|keystore|jks|ttf|otf|woff2?|mp3|ogg|wav|m4a|mp4|zip|pdf)$")
_GRADLE_A_SERIO = re.compile(r"(?m)^\s*(?:-\s*)?(?:run:\s*)?(?!#)[^#\n]*\bgradlew?\b[^\n]*\b\w*(assemble|bundle|build|package)\w*", re.I)


def _so_gradle(repo: str, ramo: str) -> list:
    """Caminhos do projeto, se for uma app Android na raiz do repositorio; senao, lista vazia."""
    cam = [p for p, _, _ in _arvore(repo, ramo)]
    return cam if any(re.fullmatch(r"settings\.gradle(\.kts)?", p) for p in cam) and any(re.fullmatch(r"[^/]+/build\.gradle(\.kts)?", p) for p in cam) else []


def _nao_se_escreve(repo: str, git: str, conteudo: str, ramo: str) -> str:
    """O que um modelo de texto nao pode escrever: imagens e outros binarios, o Gradle do projeto, e uma "compilacao" que so finge que faz o APK."""
    if _BINARIO.search(git):
        img = re.search(r"/res/(mipmap|drawable)[^/]*/(\w+)\.\w+$", git)
        return (f"NAO gravei {git}: e um ficheiro binario e daqui so sai texto; ficava estragado e a app nao compilava. " +
                (f"Faz o icone em desenho vetorial: res/drawable/{img[2]}.xml com <vector>, e no manifesto android:icon=\"@drawable/{img[2]}\". Nao cries versoes por densidade." if img else
                 "Desenha ou gera isso no codigo (Canvas, som sintetizado) em vez de um ficheiro."))
    if re.search(r"(^|/)(gradlew(\.bat)?|gradle/wrapper/[^/]+)$", git):
        return f"NAO gravei {git}: nao faz falta. O github_compilar ja traz o Gradle dele; continua com o resto."
    if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", git) and re.search(r"apk|android", git + conteudo, re.I) and not _GRADLE_A_SERIO.search(conteudo) and _so_gradle(repo, ramo):
        return (f"NAO gravei {git}: isso nao compila a app (falta o Gradle), so produzia um ficheiro com nome de APK que nenhum telemovel instala. "
                "Nao escrevas ficheiros de compilacao: chama github_compilar, que trata disso sozinho. Se a compilacao falhar, o erro esta no codigo e e la que se corrige.")
    return ""


def _por_compilacao(repo: str, ramo: str) -> str:
    """Garante que uma app Android tem uma compilacao a serio no GitHub. Devolve o que mudou, ou "". """
    cam = _so_gradle(repo, ramo)
    if not cam:
        return ""
    ymls = [p for p in cam if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", p) and "revisao-ia" not in p]
    alvo, porque = "", ""
    if not ymls:
        alvo, porque = ".github/workflows/apk.yml", "pus a compilacao no GitHub, que faltava"
    else:
        txt = {p: _gh_bytes(repo, p, ramo).decode("utf-8", "replace") for p in ymls}
        do_apk = [p for p in ymls if re.search(r"apk|android|gradle", p + txt[p], re.I)]
        sem_wrapper = not any(p == "gradle/wrapper/gradle-wrapper.jar" and t > 20_000 for p, _, t in _arvore(repo, ramo))   # um .jar escrito em texto nao conta
        bons = [p for p in do_apk if _GRADLE_A_SERIO.search(txt[p]) and not (sem_wrapper and re.search(r"\./gradlew|gradlew\b", txt[p]))]
        if do_apk and not bons:
            p = do_apk[0]
            if re.search(r"\b(curl|wget|secrets\.)", txt[p]):
                return ""   # tem passos proprios que se iam perder
            alvo, porque = p, ("troquei a compilacao que la estava, porque usava um Gradle que o projeto nao tem" if _GRADLE_A_SERIO.search(txt[p])
                               else "troquei a compilacao que la estava, porque nao compilava nada: so criava um ficheiro com nome de APK")
        elif not do_apk:
            return ""
    if not alvo:
        return ""
    agp = max([int(x) for p in cam if p.endswith((".gradle", ".gradle.kts", ".versions.toml")) for x in
               re.findall(r"(?:com\.android\.(?:application|tools\.build:gradle)[^\n\d]{0,30}|\bagp\s*=\s*[\"'])(\d+)\.", _gh_bytes(repo, p, ramo).decode("utf-8", "replace"))] or [8])
    s = next((s for p, s, _ in _arvore(repo, ramo) if p == alvo), "")
    _gravar_repo(repo, alvo, s, "", (_YAML_APK if agp < 9 else _YAML_APK.replace("8.11.1", "9.1.0")).encode("utf-8"), b"", "Compilacao do APK (posta pela IA local)", ramo)
    return porque


def _da_conversa(repositorio: str) -> str:
    """O modelo esquece-se de dizer o repositorio a meio do trabalho: vale o desta conversa."""
    if str(repositorio or "").strip():
        return repositorio
    if r := _repos_conversas().get(_contexto_conversa()[0], ""):
        return r
    raise RuntimeError("Falta dizer o repositorio (campo repositorio).")


def _repo_para_escrever(repositorio: str) -> tuple:
    """(repositorio, recusa). Para gravar, o nome tem de ser mesmo o de um repositorio: "parecido" serve para ler, nao para escrever."""
    repositorio = _da_conversa(repositorio)
    r = re.sub(r"^(https?://)?github\.com/", "", str(repositorio or "").strip().strip("/")).removesuffix(".git")
    achado = _achar_repo(r)["full_name"]
    if _simples(achado.split("/")[-1]) != _simples(r.split("/")[-1]):
        return "", (f"NAO gravei: nao ha nenhum repositorio chamado '{r}'. O mais parecido e {achado}: se e esse, repete com o nome completo; "
                    f"se o projeto e novo, cria-o com github_criar_repositorio(nome='{r.split('/')[-1]}').")
    return achado, ""


def _repo_proprio(repo: str, git: str) -> str:
    """Se a pasta onde se vai mexer (Raspadinha/voltflip/...) ja tem um repositorio com o nome dela, devolve-o."""
    pasta = git.split("/")[0] if "/" in git else ""
    if len(_simples(pasta)) < 4 or pasta.startswith(".") or pasta.lower() in _PASTAS_COMUNS or _simples(pasta) == _simples(repo.split("/")[-1]):
        return ""
    try:
        repos = _gh("GET", "/user/repos", params={"per_page": 100, "sort": "pushed"}).json()
    except (RuntimeError, httpx.HTTPError):
        return ""
    return next((r["full_name"] for r in repos if _simples(r["name"]) == _simples(pasta) and r["full_name"] != repo), "")


def _repo_errado(repo: str, git: str, mudar: bool) -> str:
    """Razao para nao gravar aqui, ou "" se esta tudo bem."""
    if proprio := _repo_proprio(repo, git):
        return (f"NAO gravei: a pasta {git.split('/')[0]} de {repo} e a copia antiga de um projeto que ja tem repositorio proprio, {proprio}. "
                f"Trabalha nesse: repositorio='{proprio}', caminho='{git.split('/', 1)[1]}'.")
    antes = _repos_conversas().get(_contexto_conversa()[0], "")
    if antes and antes != repo and not mudar:
        return (f"NAO gravei: nesta conversa o projeto tem sido {antes}, e isto ia para {repo}. Se foi engano, repete com repositorio='{antes}'. "
                "So se o Rui pediu agora para mexer no outro, repete com mudar_de_repositorio=true.")
    return ""


def _outro_projeto(repo: str, ramo: str, sha: str) -> str:
    """O ultimo commit so mexeu num projeto que esta numa pasta: o GitHub ignora a compilacao que la esteja dentro, e o APK que sai e o do
    projeto da raiz (foi assim que um pinball foi entregue como raspadinha)."""
    try:
        cam = [p for p, _, _ in _arvore(repo, ramo)]
        pastas = {p.split("/")[0] for p in cam if re.fullmatch(r"[^/]+/settings\.gradle(\.kts)?", p)}
        if not pastas or any(re.fullmatch(r"settings\.gradle(\.kts)?", p) for p in cam):
            return ""
        mexidos = {f["filename"].split("/")[0] if "/" in f["filename"] else "" for f in _gh("GET", f"/repos/{repo}/commits/{sha}").json().get("files") or []}
        if len(mexidos) != 1 or not mexidos <= pastas:
            return ""
        pasta = mexidos.pop()
        yml = "\n".join(_gh_bytes(repo, p, ramo).decode("utf-8", "replace") for p in cam if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", p))
    except (RuntimeError, httpx.HTTPError):
        return ""
    if pasta in yml or "settings.gradle" in yml and ".zip" not in yml:
        return ""
    if proprio := _repo_proprio(repo, pasta + "/x"):
        return f"NAO COMPILEI: o projeto {pasta} ja tem repositorio proprio, {proprio}. Usa github_compilar com projeto='{proprio}'."
    return (f"NAO COMPILEI: a ultima alteracao foi na pasta {pasta} de {repo}, mas a compilacao deste repositorio e de outro projeto e o APK nao era o do {pasta}. "
            f"Passa-o para um repositorio so dele com github_criar_repositorio(nome='{pasta}', copiar_de='{repo.split('/')[-1]}/{pasta}') e compila esse.")


def _projeto_estranho(repo: str, git: str, ramo: str) -> str:
    """Um projeto novo a nascer numa pasta de um repositorio que ja e de outra coisa."""
    if "/" not in git or not re.fullmatch(r"(settings\.gradle(\.kts)?|package\.json|pubspec\.yaml|gradle\.properties)", git.split("/")[-1]):
        return ""
    cam = [p for p, _, _ in _arvore(repo, ramo)]
    pasta = git.split("/")[0] + "/"
    if any(p.startswith(pasta) for p in cam) or not any(not re.match(r"(?i)readme|licen|\.git", p) for p in cam):
        return ""
    return (f"NAO gravei: isto parece um projeto novo ({pasta[:-1]}), e {repo} ja e de outro projeto; aqui nem sequer compilava. Cria primeiro um repositorio so para ele com "
            f"github_criar_repositorio(nome='{pasta[:-1]}') e escreve la os ficheiros, na raiz. So se o Rui pediu mesmo para ficar nesta pasta, repete com mesmo_nesta_pasta=true.")


@mcp.tool(title="GitHub: escrever ficheiro", annotations=ACT)
def github_escrever(repositorio: str = "", caminho: str = "", conteudo: str = "", mensagem: str = "", ramo: str = "", mesmo_nesta_pasta: bool = False, mudar_de_repositorio: bool = False) -> str:
    """Cria um ficheiro NOVO (ou substitui um pequeno por inteiro) num projeto do GitHub e faz commit. Para alterar um ficheiro que ja existe
    usa github_editar. Um projeto novo leva um repositorio novo (github_criar_repositorio). Aceita caminhos dentro de um .zip do repositorio. Depois das alteracoes, github_compilar compila e entrega o APK."""
    repo, recusa = _repo_para_escrever(repositorio)
    if recusa:
        return recusa
    if not caminho.strip() or not conteudo.strip():
        return (f"NAO gravei: faltou o campo {'caminho' if not caminho.strip() else 'conteudo'}. Se estavas a reescrever um ficheiro grande que ja existe, nao o mandes inteiro: "
                "usa github_editar, uma zona de cada vez (procurar = o excerto atual, substituir = o novo). Para acrescentar muito codigo, poe-no num ficheiro novo a parte.")
    git, dentro = _partir(caminho)
    conteudo = _com_motor(conteudo)
    if recusa := _repo_errado(repo, git, mudar_de_repositorio):
        return recusa
    if recusa := _nao_se_escreve(repo, git, conteudo, ramo):
        return recusa
    if not dentro and not mesmo_nesta_pasta and (estranho := _projeto_estranho(repo, git, ramo)):
        return estranho
    sha, atual, dados = "", b"", b""
    try:
        git, sha, dentro, atual, dados = _ler_repo(repo, caminho, ramo)
    except RuntimeError as e:
        if "Ha varios" in str(e):
            raise
        por = {p: h for p, h, _ in _arvore(repo, ramo)}
        if not dentro and "/" in git and not any(p.startswith(git.split("/")[0] + "/") for p in por):
            # Ficheiro novo num projeto que vive dentro de um zip: fica ao lado dos outros
            for z in [p for p in por if p.lower().endswith(".zip")]:
                raiz = next((n[:n.index(git.split("/")[0] + "/")] for n in _abrir_zip(_gh_bytes(repo, z, ramo)).namelist()
                             if re.match(r"([^/]+/)?" + re.escape(git.split("/")[0]) + "/", n)), None)
                if raiz is not None:
                    git, dentro = z, raiz + git
                    break
        if dentro:
            sha, dados = por.get(git, ""), _gh_bytes(repo, git, ramo)
    if len(atual) > 3000 and len(conteudo) < len(atual) * 0.4:
        return (f"NAO gravei: o ficheiro atual tem {len(atual)} caracteres e o novo so {len(conteudo)}, por isso ia perder-se codigo. "
                "Usa github_editar para mudar so as partes necessarias.")
    recusa, nota = _verificar_codigo(dentro or git, atual if atual or not dentro else b"", conteudo)
    if recusa:
        return recusa
    c = _gravar_repo(repo, git, sha, dentro, conteudo.encode("utf-8"), dados, mensagem, ramo)
    _lembrar_repo(repo)
    _historico("github", {"repo": repo, "git": git, "dentro": dentro, "ramo": ramo}, atual if atual or (sha and not dentro) else None, conteudo.encode("utf-8"))
    _passo("codigo", f"Gravei {git.rsplit('/', 1)[-1]}")
    return f"Commit {c[:7]} feito em {repo}: {git}{'/' + dentro if dentro else ''}. Para obter o APK com esta alteracao usa github_compilar." + nota


def _trocar(texto: str, procurar: str, substituir: str) -> tuple:
    """Troca um excerto que tem de existir uma so vez. Devolve (texto novo, erro). Tolera diferencas de espacos no inicio e fim das linhas."""
    import difflib
    procurar, substituir = procurar.replace("\r\n", "\n"), substituir.replace("\r\n", "\n")
    if not procurar.strip():
        return "", "O campo procurar esta vazio."
    n = texto.count(procurar)
    if n == 1:
        return texto.replace(procurar, substituir), ""
    if n > 1:
        return "", f"Esse excerto aparece {n} vezes: junta mais linhas a volta para ser unico."
    ls, ps = texto.split("\n"), procurar.strip("\n").split("\n")
    alvo = [p.strip() for p in ps]
    pos = [k for k in range(len(ls) - len(ps) + 1) if [l.strip() for l in ls[k:k + len(ps)]] == alvo]
    if len(pos) == 1:
        k = pos[0]
        ind = lambda l: l[:len(l) - len(l.lstrip())]
        falta = ind(ls[k])[len(ind(ps[0])):] if ind(ls[k]).startswith(ind(ps[0])) else ""
        sub = [(falta + l if l.strip() else l) for l in substituir.strip("\n").split("\n")]
        return "\n".join(ls[:k] + sub + ls[k + len(ps):]), ""
    if len(pos) > 1:
        return "", f"Esse excerto aparece {len(pos)} vezes: junta mais linhas a volta para ser unico."
    chave = max(alvo, key=len)
    perto = difflib.get_close_matches(chave, [l.strip() for l in ls if l.strip()], 1, 0.5)
    dica = ""
    if perto:
        k = next(k for k, l in enumerate(ls) if l.strip() == perto[0])
        dica = f" O mais parecido (linhas {max(1, k - 3)}-{min(len(ls), k + 6)}):\n" + "\n".join(l[:500] for l in ls[max(0, k - 4):k + 6])
    return "", "Esse excerto nao existe no ficheiro. Copia-o exatamente como esta la." + dica


# Trocas certas que ficaram a espera das que falharam: (conversa, repositorio, ramo) -> (quando, lista)
_POR_ESCREVER: dict = {}


_MOTOR = re.compile(r"<script[^>]*\bsrc\s*=\s*[\"']?[^\"'>]*\bcubo3d(?:\.min)?\.js[\"']?[^>]*>\s*</script>", re.IGNORECASE)


def _com_motor(texto: str) -> str:
    """<script src="cubo3d.js"></script> passa a ser o motor a serio, dentro da pagina: assim funciona em qualquer lado e o modelo nao o copia (nem o estraga)."""
    if not _MOTOR.search(texto):
        return texto
    try:
        js = (Path(__file__).resolve().parent / "cubo3d.js").read_text(encoding="utf-8")
    except OSError:
        return texto
    return _MOTOR.sub(lambda m: "" if "/*motor:cubo3d*/" in texto else "<script>\n" + js + "</script>", texto, count=1)


def _testes_perto(p: Path) -> Path | None:
    """Acha uma pasta 'testes' com testar_*.py perto do ficheiro mudado (ao lado, ou ate 3 pastas acima): so avisa quando ha mesmo testes para correr."""
    if p.suffix.lower() != ".py" or "__pycache__" in p.parts or "testes" in p.parts:
        return None
    d = p.parent
    for _ in range(4):
        t = d / "testes"
        if t.is_dir() and any(t.glob("testar_*.py")):
            return t
        if d.parent == d:
            break
        d = d.parent
    return None


# Estes falam a serio com o Ollama/ComfyUI ao vivo ou abrem um Chrome/Edge verdadeiro: nao correm sozinhos a
# seguir a uma edicao (seriam lentos e podiam competir com uma conversa a decorrer), so quando os corres tu a mao.
_TESTES_SO_A_MAO = {"testar_ia.py", "testar_chrome.py", "testar_cubo.py"}
TESTES_EXAUSTIVOS = Path.home() / "IA-Local-registos" / "testes-exaustivos.json"
_a_testar_exaustivo = threading.Lock()


def correr_testes_exaustivos() -> dict:
    """Corre os testes de _TESTES_SO_A_MAO (Ollama/ComfyUI ao vivo, Chrome/Edge verdadeiro) um de cada vez, para
    lancar tu mesmo pelo painel do browser, sem competir pela placa grafica com uma conversa a decorrer. Fica em
    testes-exaustivos.json."""
    if not _a_testar_exaustivo.acquire(blocking=False):
        return {"erro": "ja ha uma corrida destes testes a decorrer"}
    try:
        pasta = PASTA.parent / "testes"
        res: dict = {"a_correr": True, "comecou": time.strftime("%Y-%m-%d %H:%M")}
        TESTES_EXAUSTIVOS.parent.mkdir(parents=True, exist_ok=True)
        TESTES_EXAUSTIVOS.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        testes, falharam = sorted(n for n in _TESTES_SO_A_MAO if (pasta / n).is_file()), []
        for n in testes:
            _, ok, saida = _correr_um_teste(pasta / n, pasta, 420)
            res[n] = {"ok": ok, "saida": _tapar(saida)[-2000:]}
            if not ok:
                falharam.append(n)
        res["a_correr"], res["acabou"] = False, time.strftime("%Y-%m-%d %H:%M")
        res["resumo"] = "Passaram todos." if not falharam else f"Falharam: {', '.join(falharam)}."
        TESTES_EXAUSTIVOS.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return res
    finally:
        _a_testar_exaustivo.release()


def _correr_um_teste(f: Path, pasta: Path, tempo_cada_s: int) -> tuple:
    """Corre um testar_*.py num processo a parte. (nome, ok, saida)."""
    amb = {**os.environ, "PYTHONIOENCODING": "utf-8", "CI": "true"}
    try:
        extra: dict = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {"start_new_session": True}
        r = subprocess.run([sys.executable, str(f)], cwd=str(pasta), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, timeout=tempo_cada_s, env=amb, text=True, errors="replace", **extra)
        return f.name, r.returncode == 0, r.stdout or ""
    except subprocess.TimeoutExpired as e:
        return f.name, False, (e.output or "") + f"\n(parei: passou de {tempo_cada_s}s)"
    except Exception as x:
        return f.name, False, f"nao consegui correr: {x}"


def _correr_testes(pasta: Path, tempo_cada_s: int = 180, paralelo: int = 4) -> tuple:
    """Corre em paralelo os testar_*.py de uma pasta que nao tocam o Ollama/GPU a serio nem abrem um browser
    verdadeiro (ficam de fora os de _TESTES_SO_A_MAO). (passou, relatorio)."""
    ficheiros = sorted(f for f in pasta.glob("testar_*.py") if f.name not in _TESTES_SO_A_MAO)
    if not ficheiros:
        return True, ""
    falharam, pedacos = [], []
    with ThreadPoolExecutor(max_workers=min(paralelo, len(ficheiros))) as executor:
        for nome, ok, saida in executor.map(lambda f: _correr_um_teste(f, pasta, tempo_cada_s), ficheiros):
            if not ok:
                falharam.append(nome)
                pedacos.append(f"--- {nome} ---\n{_tapar(saida)[-1500:]}")
    if falharam:
        falharam.sort()
        return False, f"{len(falharam)} de {len(ficheiros)} testes falharam ({', '.join(falharam)}):\n" + "\n".join(pedacos)[-4000:]
    return True, f"{len(ficheiros)} teste{'s' if len(ficheiros) > 1 else ''} da pasta {pasta.name} passaram."


def _editar_local(p: Path, alteracoes: list, tipo: str = "pc") -> str:
    """Troca excertos num ficheiro do portatil. Ou entram todas, ou nenhuma."""
    lista = [(str(a.get("procurar") or ""), str(a.get("substituir") or "")) for a in alteracoes or [] if isinstance(a, dict)]
    if not lista:
        return "Falta a lista de alteracoes: cada uma com procurar (excerto exato do ficheiro) e substituir."
    if not p.is_file():
        return f"Nao encontrei {p}."
    antes = p.read_bytes()
    try:
        t0 = antes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "Esse ficheiro nao e texto UTF-8."
    t, mas = t0.replace("\r\n", "\n"), []
    for k, (a, b) in enumerate(lista, 1):
        novo, erro = _trocar(t, a, b)
        if erro:
            mas.append(f"{k}. a procurar \u00ab{(a.strip().splitlines() or [''])[0][:80]}\u00bb: {erro[:1200]}")
        else:
            t = novo
    if mas:
        return f"NAO gravei nada: {len(mas)} de {len(lista)} alteracoes falharam. Corrige-as e manda outra vez a lista toda.\n" + "\n".join(mas)
    t = _com_motor(t)
    recusa, nota = _verificar_codigo(p.name, antes, t)
    if recusa:
        return recusa
    final = (t.replace("\n", "\r\n") if "\r\n" in t0 else t).encode("utf-8")
    if final == antes:
        return "Nada mudou: os textos novos sao iguais aos que la estavam."
    bak = p.with_name(p.name + (".anterior" if tipo == "ficheiros" else ".bak"))
    bak.write_bytes(antes)
    p.write_bytes(final)
    pasta_testes = _testes_perto(p) if tipo == "pc" else None
    if pasta_testes:
        passou, relatorio = _correr_testes(pasta_testes)
        if not passou:
            p.write_bytes(antes)
            try:
                bak.unlink()
            except OSError:
                pass
            return f"NAO fica: com esta alteracao, {relatorio}\nRevertido (o ficheiro ficou como estava). Corrige o excerto e tenta outra vez."
    _historico("pc", {"caminho": str(p)}, antes, final)
    nota_testes = f" Testes: {relatorio}" if pasta_testes else ""
    return f"Alterado: {p.name}, {len(lista)} troca(s), {len(t)} caracteres." + nota + nota_testes


def _encolheu(antes: bytes | None, novo: str, nome: str) -> str:
    """Um ficheiro de codigo reescrito de memoria que perdeu um bocado: nao se grava por cima do bom."""
    if not antes or len(antes) < 6000 or not nome.lower().endswith((".html", ".htm", ".js", ".ts", ".py", ".kt", ".java", ".css")):
        return ""
    velho = antes.decode("utf-8", "replace")
    if len(novo) >= len(velho) * 0.75:
        return ""
    fs = lambda t: set(re.findall(r"\b(?:function|def|fun|class)\s+([A-Za-z_$][\w$]*)", t))
    foi = sorted(f for f in fs(velho) if not re.search(r"\b" + re.escape(f) + r"\b", novo))
    if not foi and len(novo) >= len(velho) * 0.5:
        return ""
    return (f"NAO gravei: o ficheiro atual tem {len(velho)} caracteres e o teu so {len(novo)}" + (f"; perdiam-se {len(foi)} funcoes ({', '.join(foi[:8])})" if foi else "") +
            ". Nao reescrevas o ficheiro inteiro: muda so as zonas erradas com ficheiros_editar (ficheiros desta conversa) ou pc_editar. Se e mesmo para comecar de novo, grava com outro nome.")


def _editar_varias(repo: str, lista: list, mensagem: str, ramo: str, mudar: bool, chave: tuple) -> str:
    """Varias trocas, num so commit. Se alguma falhar nao grava nenhuma, mas guarda as certas: o modelo so repete as que falharam."""
    fs: dict = {}      # caminho no pedido -> [git, sha, dentro, bytes de antes, dados do git, texto agora, crlf]
    onde: dict = {}    # (git, dentro) -> caminho: o mesmo ficheiro escrito de duas maneiras
    boas, mas = [], []
    for k, a in enumerate(lista, 1):
        c = a["caminho"]
        try:
            if not c:
                raise ValueError("faltou o caminho.")
            if c not in fs:
                git, sha, dentro, atual, dados = _ler_repo(repo, c, ramo)
                if recusa := _repo_errado(repo, git, mudar):
                    return recusa
                if (git, dentro) in onde:
                    fs[c] = fs[onde[(git, dentro)]]
                else:
                    t = atual.decode("utf-8")
                    onde[(git, dentro)] = c
                    fs[c] = [git, sha, dentro, atual, dados, t.replace("\r\n", "\n"), "\r\n" in t]
            novo, erro = _trocar(fs[c][5], a["procurar"], a["substituir"])
            if erro:
                raise ValueError(erro)
            fs[c][5] = novo
            boas.append(a)
        except UnicodeDecodeError:
            mas.append(f"{k}. {c}: o ficheiro nao e texto UTF-8.")
        except (ValueError, RuntimeError) as e:
            mas.append(f"{k}. {c or '(sem caminho)'}, a procurar \u00ab{a['procurar'].strip().splitlines()[0][:80] if a['procurar'].strip() else ''}\u00bb: {str(e)[:1200]}")
    if mas:
        if boas:
            _POR_ESCREVER[chave] = (time.time(), boas)
        return (f"NAO gravei nada: {len(mas)} de {len(lista)} alteracoes falharam.\n" + "\n".join(mas) +
                (f"\nAs outras {len(boas)} estao certas e ficaram guardadas: chama github_editar outra vez SO com as que falharam, corrigidas, e gravo tudo junto." if boas else ""))
    mexidos, notas = [], []
    for f in {id(f): f for f in fs.values()}.values():
        git, sha, dentro, atual, dados, t, crlf = f
        t = _com_motor(t)
        final = (t.replace("\n", "\r\n") if crlf else t).encode("utf-8")
        if final == atual:
            continue
        recusa, nota = _verificar_codigo(dentro or git, atual, t)
        if recusa := (not dentro and _nao_se_escreve(repo, git, t, ramo)) or recusa:
            return recusa
        notas.append(nota)
        mexidos.append((git, sha, dentro, atual, dados, final))
    if not mexidos:
        return "Nada mudou: os textos novos sao iguais aos que la estavam."
    msg = mensagem.strip() or "Altera " + ", ".join((m[2] or m[0]).rsplit("/", 1)[-1] for m in mexidos[:3])
    if len(mexidos) == 1 or any(m[2] for m in mexidos):
        zips: dict = {}
        for git, sha, dentro, atual, dados, final in mexidos:
            if dentro and git in zips:      # o mesmo .zip ja mudou: parte do que ficou la
                sha, dados = _ler_repo(repo, f"{git}/{dentro}", ramo)[1::3]
            c = _gravar_repo(repo, git, sha, dentro, final, dados, msg, ramo)
            zips[git] = 1
    else:
        c = _gravar_varios(repo, [(m[0], m[5]) for m in mexidos], msg, ramo)
    _lembrar_repo(repo)
    for git, sha, dentro, atual, dados, final in mexidos:
        _historico("github", {"repo": repo, "git": git, "dentro": dentro, "ramo": ramo}, atual, final)
    _passo("codigo", f"Fiz {len(lista)} alterações")
    return (f"Commit {c[:7]} feito em {repo}: {len(lista)} alteracoes em {', '.join(m[0] + ('/' + m[2] if m[2] else '') for m in mexidos)}. "
            "Se nao faltar mais nenhuma alteracao, usa github_compilar para obter o APK." + "".join(notas))


def _gravar_varios(repo: str, ficheiros: list, mensagem: str, ramo: str = "") -> str:
    """Um so commit com varios ficheiros de texto."""
    ramo = ramo or str(_gh("GET", f"/repos/{repo}").json().get("default_branch") or "main")
    pai = _gh("GET", f"/repos/{repo}/git/ref/heads/{ramo}").json()["object"]["sha"]
    base = _gh("GET", f"/repos/{repo}/git/commits/{pai}").json()["tree"]["sha"]
    modos = {x["path"]: x["mode"] for x in _gh("GET", f"/repos/{repo}/git/trees/{base}", params={"recursive": "1"}).json().get("tree") or [] if x.get("type") == "blob"}
    arv = _gh("POST", f"/repos/{repo}/git/trees", json={"base_tree": base, "tree": [{"path": g, "mode": modos.get(g, "100644"), "type": "blob", "content": b.decode("utf-8")} for g, b in ficheiros]}).json()["sha"]
    c = _gh("POST", f"/repos/{repo}/git/commits", json={"message": mensagem, "tree": arv, "parents": [pai]}).json()["sha"]
    _gh("PATCH", f"/repos/{repo}/git/refs/heads/{ramo}", json={"sha": c})
    return c


@mcp.tool(title="GitHub: alterar código", annotations=ACT)
def github_editar(repositorio: str = "", caminho: str = "", procurar: str = "", substituir: str = "", mensagem: str = "", ramo: str = "", mudar_de_repositorio: bool = False,
                  alteracoes: Optional[list[dict]] = None) -> str:
    """Altera o codigo de um projeto do GitHub: troca excertos por outros e faz um so commit (tambem dentro de um .zip).
    alteracoes = lista com TODAS as trocas que ja sabes fazer, no mesmo ou em varios ficheiros, cada uma com caminho, procurar (excerto EXATO e unico do ficheiro: le-o antes com github_ler) e substituir (o texto que fica no lugar dele).
    Manda-as juntas numa so chamada, em vez de uma chamada por zona. No fim usa github_compilar, que compila e entrega o APK."""
    repo, recusa = _repo_para_escrever(repositorio)
    if recusa:
        return recusa
    lista = [{"caminho": str(a.get("caminho") or caminho).strip(), "procurar": str(a.get("procurar") or ""), "substituir": str(a.get("substituir") or "")} for a in alteracoes or [] if isinstance(a, dict)]
    if procurar.strip():
        lista.append({"caminho": caminho.strip(), "procurar": procurar, "substituir": substituir})
    chave, guardadas = (_contexto_conversa()[0], repo, ramo), []
    if chave in _POR_ESCREVER:
        t, antigas = _POR_ESCREVER.pop(chave)
        if time.time() - t < 1800:
            novas = {(a["caminho"], a["procurar"].strip()) for a in lista}
            guardadas = [a for a in antigas if (a["caminho"], a["procurar"].strip()) not in novas]
    if len(lista) + len(guardadas) > 1:
        return _editar_varias(repo, guardadas + lista, mensagem, ramo, mudar_de_repositorio, chave)
    if lista:
        caminho, procurar, substituir = lista[0]["caminho"], lista[0]["procurar"], lista[0]["substituir"]
    if not caminho.strip():
        return "NAO alterei nada: faltou o campo caminho."
    git, sha, dentro, atual, dados = _ler_repo(repo, caminho, ramo)
    if recusa := _repo_errado(repo, git, mudar_de_repositorio):
        return recusa
    try:
        texto = atual.decode("utf-8")
    except UnicodeDecodeError:
        return "NAO alterei: o ficheiro nao e texto UTF-8."
    crlf = "\r\n" in texto
    novo, erro = _trocar(texto.replace("\r\n", "\n"), procurar, substituir)
    if erro:
        return "NAO alterei nada. " + erro
    if novo == texto.replace("\r\n", "\n"):
        return "Nada mudou: o texto novo e igual ao que la estava."
    novo = _com_motor(novo)
    final = (novo.replace("\n", "\r\n") if crlf else novo).encode("utf-8")
    if recusa := not dentro and _nao_se_escreve(repo, git, novo, ramo):
        return recusa
    recusa, nota = _verificar_codigo(dentro or git, atual, novo)
    if recusa:
        return recusa
    c = _gravar_repo(repo, git, sha, dentro, final, dados, mensagem or f"Altera {(dentro or git).split('/')[-1]}", ramo)
    _lembrar_repo(repo)
    _historico("github", {"repo": repo, "git": git, "dentro": dentro, "ramo": ramo}, atual, final)
    _passo("codigo", f"Alterei {git.rsplit('/', 1)[-1]}")
    return f"Commit {c[:7]} feito em {repo}: {git}{'/' + dentro if dentro else ''} alterado. Se nao faltar mais nenhuma alteracao, usa github_compilar para obter o APK." + nota


@mcp.tool(title="GitHub: apagar ficheiro", annotations=ACT)
def github_apagar(repositorio: str = "", caminho: str = "", mensagem: str = "") -> str:
    """Apaga UM ficheiro de um projeto do GitHub (ex.: uma imagem estragada ou um ficheiro que ja nao se usa). caminho = completo.
    Fica no historico do Git. Sem repositorio, usa o desta conversa."""
    repo, recusa = _repo_para_escrever(repositorio)
    git = caminho.strip().strip("/")
    if recusa := recusa or _repo_errado(repo, git, False):
        return recusa
    sha = next((s for p, s, _ in _arvore(repo) if p == git), "")
    if not sha:
        return f"Nao apaguei nada: {git} nao existe em {repo} (e preciso o caminho completo de um ficheiro)."
    from urllib.parse import quote
    c = str(_gh("DELETE", f"/repos/{repo}/contents/{quote(git)}", json={"message": mensagem.strip() or f"Apaga {git}", "sha": sha}).json().get("commit", {}).get("sha") or "")
    _lembrar_repo(repo)
    return f"Commit {c[:7]} feito em {repo}: {git} apagado."


_YAML_APK = """name: Compilar APK
on:
  push:
  workflow_dispatch:
concurrency: {group: "apk-${{ github.ref }}", cancel-in-progress: true}
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with: {distribution: temurin, java-version: 17}
      - uses: gradle/actions/setup-gradle@v4
        with: {gradle-version: 8.11.1}
      - run: gradle assembleDebug --console=plain
      - uses: actions/upload-artifact@v4
        with: {name: apk, path: "**/build/outputs/apk/**/*.apk"}"""


# Nao altera codigo nem apaga nada (so pede ao GitHub que compile), por isso nao pede confirmacao
@mcp.tool(title="GitHub: compilar e obter APK", annotations=READ)
async def github_compilar(projeto: str = "", repositorio: str = "") -> str:
    """Compila no GitHub o codigo atual de um projeto Android do Rui, espera que acabe e entrega o APK nesta conversa, pronto a instalar.
    Usa-a depois de github_editar/github_escrever ou quando pedirem para compilar. Se a compilacao falhar devolve os erros: corrige-os com
    github_editar e volta a chama-la. projeto = nome do projeto (ex.: 'raspadinha'). Se o projeto nao tiver ficheiro de compilacao, esta ferramenta cria-o."""
    origem, projeto = _contexto_conversa()[2], _da_conversa(projeto or repositorio)
    # O Open WebUI desiste de uma ferramenta ao fim de 5 minutos; a app do telemovel espera 15
    return await asyncio.to_thread(lambda: _fim_passo("compilar", _compilar(projeto, 240 if origem == "web" else 720)))


def _falta_kotlin(repo: str, ramo: str) -> str:
    """Um projeto com ficheiros .kt mas sem o plugin de Kotlin compila sem erros, so que o codigo nao entra no APK e a app fecha-se ao abrir."""
    try:
        cam = [p for p, _, _ in _arvore(repo, ramo)]
        gradle = [p for p in cam if p.endswith((".gradle", ".gradle.kts", ".versions.toml"))]
        if not gradle or len(gradle) > 12 or not any(p.endswith(".kt") and "/src/main/" in "/" + p for p in cam):
            return ""
        txt = "\n".join(_gh_bytes(repo, p, ramo).decode("utf-8", "replace") for p in gradle)
    except (RuntimeError, httpx.HTTPError):
        return ""
    if "com.android.application" not in txt or re.search(r"kotlin[.-]android|kotlin\(\s*[\"']android|kotlin[.-]multiplatform|kotlin\(\s*[\"']multiplatform", txt):
        return ""
    v = re.search(r"com\.android\.application[\"']?\)?\s*version\s*[\"'(]*\s*(\d+)\.|com\.android\.tools\.build:gradle:(\d+)\.|\bagp\s*=\s*[\"'](\d+)\.", txt)
    if not v or int(next(g for g in v.groups() if g)) >= 9:   # a partir do 9 o Android ja traz o Kotlin
        return ""
    return ("NAO COMPILEI: o projeto tem codigo Kotlin (.kt) mas falta o plugin de Kotlin. Assim compilava sem erros, mas a app fechava-se logo ao abrir, porque o codigo nao entrava no APK. "
            "Em app/build.gradle.kts, dentro de plugins { }, junta a linha: id(\"org.jetbrains.kotlin.android\") version \"1.9.24\" . No fim do mesmo ficheiro, numa linha nova, junta: kotlin { jvmToolchain(17) } . "
            "Depois chama github_compilar outra vez.")


# ---- em que passo vai o trabalho num projeto (mostrado na app e no chat do PC) ----
_PASSOS: dict = {}      # pasta da conversa -> {etapa, texto, erro, t}
_EM_REVISAO = contextvars.ContextVar("em_revisao", default=False)


def _passo(etapa: str, texto: str, erro: bool = False) -> None:
    try:
        if len(_PASSOS) > 60:
            for k in sorted(_PASSOS, key=lambda k: _PASSOS[k]["t"])[:30]:
                _PASSOS.pop(k, None)
        _PASSOS[_contexto_conversa()[0]] = {"etapa": "rever" if _EM_REVISAO.get() else etapa, "texto": texto[:140], "erro": erro, "t": time.time()}
    except Exception as e:
        print("passo:", e)


def _com_idade(p: dict | None) -> dict:
    return {**p, "ha": int(time.time() - p["t"])} if p else {}


def _fim_passo(etapa: str, res: str) -> str:
    """Como acabou a compilacao ou a revisao, para se ver sem ler a resposta."""
    if res.startswith("AINDA A "):
        return res
    if m := re.search(r"PAROU NA ETAPA (\d) DE 5, ([^:.]+)", res):
        _passo("rever", f"A revisão encontrou o que corrigir (etapa {m[1]} de 5)", True)
    elif res.startswith("PAROU"):
        _passo(etapa, "O GitHub não acabou a compilação", True)
    elif res.startswith(("A COMPILACAO FALHOU", "NAO COMPILEI", "NAO HA APK", "A compilacao terminou")):
        _passo(etapa, "A compilação falhou: a corrigir", True)
    elif res.startswith("REVISAO COMPLETA"):
        _EM_REVISAO.set(False)
        _passo("entregar", "Revisto e pronto")
    elif "FALTA A REVISAO" in res:
        _passo("compilar", "APK compilado, falta rever")
    elif "Compilado com sucesso" in res or "ja estava compilado" in res:
        _passo("entregar", "APK pronto")
    return res


def _a_fazer(repo: str, run: dict) -> str:
    """O que a compilacao esta a fazer agora, em portugues."""
    if run["status"] != "in_progress":
        return "À espera de vez no GitHub"
    try:
        js = _gh("GET", f"/repos/{repo}/actions/runs/{run['id']}/jobs").json().get("jobs") or []
        n = next((s["name"] for j in js for s in j.get("steps") or [] if s.get("status") == "in_progress"), "")
    except Exception:
        n = ""
    m = _ha_minutos(run)
    return "A compilar no GitHub" + (f" há {m} min" if m else "") + (f" ({n[:50]})" if n else "")


def _ha_minutos(run: dict) -> int:
    import calendar
    try:
        return int((time.time() - calendar.timegm(time.strptime(str(run.get("run_started_at") or run["created_at"])[:19], "%Y-%m-%dT%H:%M:%S"))) / 60)
    except (KeyError, ValueError):
        return 0


def _sem_apk(repo: str, sha: str, detalhe: str) -> str:
    return (f"NAO HA APK ({repo}, commit {sha[:7]}): a compilacao do GitHub acabou sem erros, mas nao produziu nenhum APK que se possa instalar. {detalhe} "
            "Nao digas que esta pronto. Quase sempre e o ficheiro em .github/workflows que nao corre 'gradle assembleDebug' ou nao publica o resultado de **/build/outputs/apk.")


def _antes_de_compilar(repo: str, sha: str) -> str:
    """Erros que se veem logo e que so apareciam ao fim de uns minutos de compilacao: XML e JSON que nao se leem, imagens que nao sao imagens."""
    if not revisao:
        return ""
    try:
        fs = _codigo_do_commit(repo, sha)
    except Exception as e:
        print("antes de compilar:", e)
        return ""
    ach = [a for a in revisao._escrita({c: t for c, t in fs.items() if "/src/main/" in "/" + c and c.endswith((".xml", ".json"))}, None)] + revisao._binarios(fs)
    return f"NAO COMPILEI {repo}: ha ficheiros que nao deixam a app compilar. Corrige-os e chama github_compilar outra vez.\n{revisao.lista(ach)}" if ach else ""


def _compilar(projeto: str, espera: float, passo: float = 6, entregar: bool = True) -> str:
    """entregar=False: so interessa saber se compila; devolve 'COMPILOU <numero da compilacao>'."""
    fim = time.time() + espera
    _passo("compilar", "A preparar a compilação")
    repo = _achar_repo(projeto)
    nome, ramo = repo["full_name"], repo.get("default_branch") or "main"
    if falta := _falta_kotlin(nome, ramo):
        return falta
    try:
        arranjo = _por_compilacao(nome, ramo)
    except (RuntimeError, httpx.HTTPError) as e:
        if "GitHub 403" in str(e) or "GitHub 404" in str(e):
            return ("NAO COMPILEI: o projeto precisa do ficheiro .github/workflows/apk.yml e o token do GitHub guardado no portatil nao o pode criar. Diz ao Rui para, em "
                    "github.com/settings/personal-access-tokens, dar ao token a permissao 'Workflows: Read and write'. Nao tentes outra maneira.")
        raise
    arranjo = f" ({arranjo[0].upper() + arranjo[1:]}.)" if arranjo else ""
    sha = _gh("GET", f"/repos/{nome}/commits/{ramo}").json()["sha"]
    if outro := _outro_projeto(nome, ramo, sha):
        return outro
    eh_apk = re.compile(r"apk|android|build|compil", re.I)

    def procurar(evento: str = "", desde: str = "") -> dict | None:
        rs = [r for r in _gh("GET", f"/repos/{nome}/actions/runs", params={"head_sha": sha, "per_page": 30}).json().get("workflow_runs") or []
              if r.get("head_branch") == ramo and "revisao-ia" not in str(r.get("path")) and (not evento or r["event"] == evento) and r["created_at"] >= desde]
        bons = [r for r in rs if re.search(r"apk|android", r["name"] + r.get("path", ""), re.I)] or [r for r in rs if eh_apk.search(r["name"] + r.get("path", ""))] or rs
        return max(bons, key=lambda r: r["created_at"], default=None)

    def lancar() -> dict | None:
        wfs = [w for w in _gh("GET", f"/repos/{nome}/actions/workflows").json().get("workflows") or [] if w.get("state") == "active" and "revisao-ia" not in str(w.get("path"))]
        if not wfs:
            raise RuntimeError(f"O projeto {nome} nao tem compilacao automatica no GitHub. Cria o ficheiro .github/workflows/apk.yml com github_escrever "
                               "(o token precisa da permissao 'Workflows: Read and write') e volta a chamar github_compilar. Conteudo:\n" + _YAML_APK)
        w = next((w for w in wfs if re.search(r"apk|android", w["name"] + w["path"], re.I)), None) or next((w for w in wfs if eh_apk.search(w["name"] + w["path"])), wfs[0])
        desde = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 90))   # folga para relogios desacertados
        velhos = {r["id"] for r in _gh("GET", f"/repos/{nome}/actions/runs", params={"per_page": 30}).json().get("workflow_runs") or []}
        _gh("POST", f"/repos/{nome}/actions/workflows/{w['id']}/dispatches", json={"ref": ramo})
        while time.time() < fim:
            time.sleep(passo / 2)
            r = procurar("workflow_dispatch", desde)
            if r and r["id"] not in velhos:
                return r
        return None

    run = procurar()
    # O commit acabou de ser feito: a compilacao que ele lanca demora uns segundos a aparecer
    ate = time.time() + min(20, 4 * passo)
    while not run and time.time() < ate:
        time.sleep(passo / 2)
        run = procurar()
    if run and run["status"] == "completed" and run.get("conclusion") != "failure":
        if run.get("conclusion") == "success":
            arts = _gh("GET", f"/repos/{nome}/actions/runs/{run['id']}/artifacts").json().get("artifacts") or []
            if not entregar and (not arts or any(not a.get("expired") for a in arts)):
                return f"COMPILOU {run['id']}"
            if not arts or any(not a.get("expired") for a in arts):
                r = _obter_apk(nome, run)
                if not r.startswith("Aqui"):
                    return _sem_apk(nome, sha, r)
                if r.startswith("Aqui"):
                    return f"O codigo atual de {nome} (commit {sha[:7]}) ja estava compilado.{arranjo} " + r + _experimentar_uma_vez(repo, sha) + _falta_rever(repo, sha)
                return r
        run = None   # cancelada, ou o APK ja foi apagado pelo GitHub: compila outra vez
    if run and run["status"] == "completed" and run.get("conclusion") == "failure" and (run.get("updated_at") or "") < time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1800)):
        try:
            run = lancar()   # falha antiga: pode ter sido passageira, por isso compila outra vez
        except RuntimeError:
            pass
    if not run:
        if partidos := _antes_de_compilar(nome, sha):
            return partidos
        run = lancar()
    voltas = 0
    while run and run["status"] != "completed" and time.time() < fim and not _larga():
        if voltas % 4 == 0:
            _passo("compilar", _a_fazer(nome, run))
        voltas += 1
        time.sleep(passo)
        run = _gh("GET", f"/repos/{nome}/actions/runs/{run['id']}").json()
    if run and run["status"] != "completed" and (parado := _ha_minutos(run)) >= 20:
        fila = run["status"] != "in_progress"
        if not fila:
            try:
                _gh("POST", f"/repos/{nome}/actions/runs/{run['id']}/cancel")
            except RuntimeError:
                pass
        return (f"PAROU: a compilacao de {nome} esta ha {parado} minutos " + ("a espera de vez no GitHub, que hoje esta lento ou sem minutos disponiveis na conta. " if fila else
                "a correr sem acabar, e isso nao e normal; cancelei-a. ") + f"NAO chames github_compilar outra vez agora. Diz ao Rui que o codigo ficou guardado, que falta o APK, e que daqui a um bocado basta "
                f"pedir para compilar. Pode ver o estado em {run.get('html_url')}")
    if not run or run["status"] != "completed":
        return f"AINDA A COMPILAR no GitHub ({nome}). Chama github_compilar outra vez com o mesmo projeto para continuar a espera; nao digas que ja esta pronto."
    if run.get("conclusion") == "success":
        if not entregar:
            return f"COMPILOU {run['id']}"
        r = _obter_apk(nome, run)
        if not r.startswith("Aqui"):
            return _sem_apk(nome, sha, r)
        return f"Compilado com sucesso: {nome}, commit {sha[:7]}.{arranjo} " + r + _experimentar_uma_vez(repo, sha) + _falta_rever(repo, sha)
    if run.get("conclusion") == "failure":
        return (f"A COMPILACAO FALHOU ({nome}, commit {sha[:7]}).{arranjo} Corrige estes erros com github_editar e volta a chamar github_compilar; "
                "nao entregues um APK antigo como se fosse o novo.\n" + _erros_run(nome, run["id"], 9000))
    return f"A compilacao terminou sem APK (estado: {run.get('conclusion')}). Ve em {run.get('html_url')}"


# ======================================================================
# Revisao completa por etapas (revisao.py)
# ======================================================================
REVISOES = Path.home() / "IA-Local-registos" / "revisoes"
_a_rever = threading.Lock()
_PARAR_REVISAO = threading.Event()     # o Rui escreveu, ou veio outro pedido: a revisao guarda onde vai e larga


def pausar_revisao() -> str:
    if not _a_rever.locked():
        return "Nao ha nenhuma revisao a decorrer."
    _PARAR_REVISAO.set()
    return "A revisao fica guardada onde vai."


def _larga() -> bool:
    return _EM_REVISAO.get() and _PARAR_REVISAO.is_set()


# O que a experiencia no Chrome deu em cada commit: compilar e rever fazem a mesma pergunta
_VISTOS: dict = {}


def _experimentar_uma_vez(repo: dict, sha: str) -> str:
    k = (repo["full_name"], sha)
    if k not in _VISTOS:
        r = _experimentar_projeto(repo, sha)
        if not r:
            return r
        if len(_VISTOS) > 20:
            _VISTOS.clear()
        _VISTOS[k] = r
    return _VISTOS[k]


def _falta_rever(repo: dict, sha: str) -> str:
    """Compilar nao chega: lembra a revisao completa num projeto novo ou depois de uma alteracao grande."""
    if not revisao:
        return ""
    try:
        nome, feita = repo["full_name"], revisao.Estado(REVISOES, repo["full_name"]).d.get("completa") or ""
        if feita == sha:
            return ""
        if feita:
            fs = _gh("GET", f"/repos/{nome}/compare/{feita}...{sha}").json().get("files") or []
            mudou = sum(int(f.get("changes") or 0) for f in fs if "revisao-ia" not in f.get("filename", ""))
            if mudou < 60:
                return ""
            porque = f"desde a ultima revisao mudaram {mudou} linhas"
        elif time.time() - time.mktime(time.strptime(str(repo.get("created_at"))[:19], "%Y-%m-%dT%H:%M:%S")) < 14 * 86400:
            porque = "o projeto e novo e nunca foi revisto"
        else:
            return ""
        return f" FALTA A REVISAO: compilar nao prova que funciona, e {porque}. Antes de dizeres que esta pronto, chama github_rever com projeto='{nome.split('/')[-1]}'."
    except Exception as e:
        print("falta rever:", e)
        return ""


def _modelo_revisor():
    """(nome, funcao) do modelo local que faz a leitura: o que estiver carregado, para nao trocar modelos na placa."""
    def limpo(t: str) -> str:
        return re.sub(r"<think>.*?</think>", "", t or "", flags=re.S)
    try:
        if httpx.get("http://127.0.0.1:8081/health", timeout=3).status_code == 200:
            nome = _llama_alias()

            def q4(sis: str, ped: str, maximo: int) -> str:
                r = httpx.post("http://127.0.0.1:8081/v1/chat/completions", timeout=100, json={
                    "model": nome, "temperature": 0.1, "max_tokens": maximo + 1500, "reasoning_budget_tokens": 1500,
                    "messages": [{"role": "system", "content": sis}, {"role": "user", "content": ped}]})
                r.raise_for_status()
                return limpo(r.json()["choices"][0]["message"].get("content"))
            q4.onde = "8081"
            return nome, q4
    except httpx.HTTPError:
        pass
    ps = [m.get("name") for m in httpx.get("http://127.0.0.1:11434/api/ps", timeout=4).json().get("models") or [] if "nomic" not in str(m.get("name"))]
    try:
        rapido = json.loads((Path.home() / "open-webui" / "auto-modelos.json").read_text(encoding="utf-8-sig")).get("rapido")
    except (OSError, ValueError):
        rapido = None
    nome = ps[0] if ps else rapido
    if not nome:
        raise RuntimeError("nao ha nenhum modelo local ligado")

    def ol(sis: str, ped: str, maximo: int) -> str:
        r = httpx.post("http://127.0.0.1:11434/api/chat", timeout=100, json={
            "model": nome, "stream": False, "think": False, "format": "json", "options": {"temperature": 0.1, "num_predict": maximo},
            "messages": [{"role": "system", "content": sis}, {"role": "user", "content": ped}]})
        r.raise_for_status()
        return limpo(r.json()["message"].get("content"))
    return nome, ol


PROVA_REVISAO = Path.home() / "IA-Local-registos" / "prova-revisao.json"


def _provas() -> dict:
    try:
        return json.loads(PROVA_REVISAO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _confia(modelo: str) -> bool:
    """Na prova com codigo conhecido, o modelo apontou erros em codigo certo? Entao as suspeitas dele passam a notas e nao travam a revisao."""
    p = _provas().get(modelo)
    return not p or p["falsos"] * 2 < p["certos"]


def provar_revisao() -> dict:
    """Mede a leitura (etapa 3) com os modelos deste portatil: codigo com um erro conhecido e codigo certo. Fica em prova-revisao.json."""
    if not _a_rever.acquire(blocking=False):
        return {"erro": "ha uma revisao a decorrer"}
    try:
        res = _provas()
        nome, perguntar = _modelo_revisor()
        vai = [(nome, perguntar)]
        parou = False
        if "8081" in getattr(perguntar, "onde", ""):
            for m in vai:
                res[m[0]] = {**revisao.prova(m[1]), "quando": time.strftime("%Y-%m-%d %H:%M"), "versao": revisao.VERSAO_PROVA}
            # O Automatico usa o modelo rapido nos projetos do GitHub: mede-se esse tambem, com a placa livre
            libertar_gpu(True)
            parou, vai = True, []
            for _ in range(10):
                time.sleep(3)
                n2, p2 = _modelo_revisor()
                if n2 != nome:
                    vai = [(n2, p2)]
                    break
        try:
            for n2, p2 in vai:
                res[n2] = {**revisao.prova(p2), "quando": time.strftime("%Y-%m-%d %H:%M"), "versao": revisao.VERSAO_PROVA}
        finally:
            if parou:
                retomar_llama()
        PROVA_REVISAO.parent.mkdir(parents=True, exist_ok=True)
        PROVA_REVISAO.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return res
    finally:
        _a_rever.release()


def _codigo_do_commit(repo: str, sha: str) -> dict:
    """{caminho: texto} do projeto inteiro; '//todos' tem os nomes de todos os ficheiros."""
    out: dict = {}
    with _abrir_zip(_gh("GET", f"/repos/{repo}/zipball/{sha}").content) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        todos, falsos = [], []
        for i in infos:
            c = i.filename.split("/", 1)[-1]
            todos.append(c)
            if re.search(r"(?i)\.(png|jpe?g|webp|jar)$", c) and not c.endswith("gradle-wrapper.jar") and not revisao.binario_certo(c, z.open(i).read(16)):
                falsos.append(c)
            if revisao.interessa(c, i.file_size):
                out[c] = z.read(i).decode("utf-8", "replace").replace("\r\n", "\n")
            elif c.lower().endswith(".zip") and i.file_size < 30_000_000:   # projeto guardado dentro de um zip do repositorio
                try:
                    with _abrir_zip(z.read(i)) as dentro:
                        nomes = [k for k in dentro.infolist() if not k.is_dir()]
                        if any(re.search(r"(^|/)(settings\.gradle(\.kts)?|index\.html)$", k.filename) for k in nomes):
                            for k in nomes:
                                todos.append(f"{c}/{k.filename}")
                                if revisao.interessa(k.filename, k.file_size):
                                    out[f"{c}/{k.filename}"] = dentro.read(k).decode("utf-8", "replace").replace("\r\n", "\n")
                except Exception as e:
                    print("zip por ler na revisao:", c, e)
        out["//todos"], out["//falsos"] = todos, falsos
    return out


def _guardar_imagens(z, repo: str) -> str:
    """As imagens do telemovel virtual ficam nos ficheiros da conversa, para o Rui ver."""
    pasta, titulo, origem = _contexto_conversa()
    d, res = FICHEIROS_DIR / pasta, []
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "_conversa.json").exists():
        (d / "_conversa.json").write_text(json.dumps({"titulo": titulo, "origem": origem}, ensure_ascii=False), encoding="utf-8")
    for n in sorted(x for x in z.namelist() if x.lower().endswith(".jpg"))[:3]:
        f = d / _slug(f"{repo.split('/')[-1]}-teste-{Path(n).stem}.jpg", 80)
        f.write_bytes(z.read(n))
        res.append(f"http://localhost:{cfg().get('porta') or 8765}/f/{pasta}/{f.name}" if origem == "web" else f"[ficheiro:{pasta}/{f.name}]")
    return " ".join(res)


def _por_yml_revisao(repo: str, ramo: str) -> str:
    """Poe no projeto o ficheiro que o GitHub corre para usar a app. Antes de compilar, porque muda o commit. Devolve a razao se nao conseguir."""
    cam = ".github/workflows/revisao-ia.yml"
    try:
        s = next((s for p, s, _ in _arvore(repo, ramo) if p == cam), "")
        if not s or _gh_bytes(repo, cam, ramo).decode("utf-8", "replace") != revisao.YAML:
            _gravar_repo(repo, cam, s, "", revisao.YAML.encode("utf-8"), b"", "Revisao da IA: usar a app num telemovel virtual", ramo)
        return ""
    except (RuntimeError, httpx.HTTPError) as e:
        return f"nao consegui por no projeto o ficheiro do telemovel virtual; o token do GitHub precisa da permissao 'Workflows: Read and write' ({str(e)[:160]})"


def _largar_virtual(repo: str, est) -> None:
    """O codigo vai mudar: o teste que esta a correr no GitHub ja nao serve, e gastava minutos da conta."""
    u = est.d["uso"]
    if not u.get("id") or "resultado" in u:
        return
    try:
        rs = _gh("GET", f"/repos/{repo}/actions/runs", params={"event": "workflow_dispatch", "per_page": 20}).json().get("workflow_runs") or []
        run = next((r for r in rs if u["id"] in (str(r.get("display_title")) + str(r.get("name")))), None)
        if run and run["status"] != "completed":
            _gh("POST", f"/repos/{repo}/actions/runs/{run['id']}/cancel")
            u.clear()
            est.gravar()
    except (RuntimeError, httpx.HTTPError) as e:
        print("largar o telemovel virtual:", e)


def _usar_no_telemovel_virtual(repo: str, ramo: str, sha: str, compilacao: str, est, fim: float, passo: float) -> tuple:
    """(estado, achados, texto). estado: 'espera', 'feito' ou 'nao' (nao se conseguiu experimentar)."""
    u = est.d["uso"]
    if u.get("compilacao") != compilacao:
        u.clear()
        u["compilacao"] = compilacao
    if "resultado" not in u:
        if not u.get("id"):
            try:
                ident = f"{sha[:7]}-{int(time.time())}"
                for t in range(6):      # um ficheiro de compilacao acabado de criar demora uns segundos a ser aceite
                    try:
                        _gh("POST", f"/repos/{repo}/actions/workflows/revisao-ia.yml/dispatches", json={"ref": ramo, "inputs": {"compilacao": str(compilacao), "id": ident}})
                        break
                    except RuntimeError as e:
                        if t == 5 or not re.search(r"GitHub (404|422)", str(e)):
                            raise
                        time.sleep(passo / 2 + t)
                u["id"], u["desde"] = ident, time.time()
                est.gravar()
            except (RuntimeError, httpx.HTTPError) as e:
                return "nao", [], f"nao consegui pedir o telemovel virtual ao GitHub ({str(e)[:260]})"
        run = None
        while True:
            rs = _gh("GET", f"/repos/{repo}/actions/runs", params={"event": "workflow_dispatch", "per_page": 20}).json().get("workflow_runs") or []
            run = next((r for r in rs if u["id"] in (str(r.get("display_title")) + str(r.get("name")))), None)
            if run and run["status"] == "completed":
                break
            if time.time() - float(u.get("desde") or 0) > 40 * 60:
                u.clear()
                est.gravar()
                return "nao", [], "o telemovel virtual do GitHub nao respondeu em 40 minutos"
            if time.time() + passo > fim or _larga():
                return "espera", [], ""
            time.sleep(passo)
        art = next((a for a in _gh("GET", f"/repos/{repo}/actions/runs/{run['id']}/artifacts").json().get("artifacts") or [] if a["name"].startswith("revisao-ia")), None)
        txt, imagens = "", ""
        if art:
            with _abrir_zip(_gh("GET", f"/repos/{repo}/actions/artifacts/{art['id']}/zip").content) as z:
                n = next((x for x in z.namelist() if x.endswith("resultado.txt")), "")
                txt = z.read(n).decode("utf-8", "replace") if n else ""
                imagens = _guardar_imagens(z, repo)
        if not re.search(r"(?m)^(FIM|FECHOU|BLOQUEOU|SAIU|NAOINSTALA)", txt):
            u.clear()
            est.gravar()
            return "nao", [], f"o telemovel virtual nao chegou ao fim do teste (ve {run.get('html_url')})"
        u["resultado"], u["imagens"] = txt, imagens
        est.gravar()
    ach, bem = revisao.resultado_uso(u["resultado"])
    return "feito", ach, ("sem se fechar " + ", ".join(bem) if bem else "") + (f". Imagens do teste: {u['imagens']}" if u.get("imagens") else "")


def _usar_pagina(repo: str, sha: str, ficheiros: dict) -> tuple:
    """Projeto que e uma pagina: abre-a no Chrome do portatil e carrega nos botoes."""
    nav = getattr(pessoal, "navegador", None)
    pag = next((c for c in ("index.html", "docs/index.html", "public/index.html", "src/index.html") if c in ficheiros), "")
    if not nav or not pag:
        return "nao", [], "este tipo de projeto nao se consegue abrir sozinho para o experimentar"
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, _abrir_zip(_gh("GET", f"/repos/{repo}/zipball/{sha}").content) as z:
            raiz = (Path(d) / "p").resolve()
            for i in z.infolist():
                alvo = (raiz / i.filename.split("/", 1)[-1]).resolve()
                if not i.is_dir() and raiz in alvo.parents and i.file_size < 30_000_000:
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    alvo.write_bytes(z.read(i))
            n, erros = nav.experimentar_app(raiz, raiz / pag, False, [])
    except Exception as e:
        return "nao", [], f"o Chrome do portatil nao abriu a pagina ({type(e).__name__})"
    return "feito", [revisao._achado(pag, 0, "a pagina deu erro no Chrome " + e, "chrome " + e[:60]) for e in erros], f"abriu no Chrome e respondeu a {n} toques sem erros"


def _rever(projeto: str, passo_n: int, aceitar: str, espera: float, passo: float = 8) -> str:
    fim = time.time() + espera
    r = _achar_repo(projeto)
    repo, ramo, curto = r["full_name"], r.get("default_branch") or "main", r["name"]
    sha = _gh("GET", f"/repos/{repo}/commits/{ramo}").json()["sha"]
    est = revisao.Estado(REVISOES, repo)
    est.dispensar(aceitar)
    est.gravar()
    outra = f"github_rever(projeto='{curto}', passo={int(passo_n or 0) + 1})"

    def parou(etapa: int, nome: str, ach: list, extra: str = "") -> str:
        ab = est.abertos(ach)
        disp = any(not a["certo"] for a in ab)
        return (f"REVISAO DE {repo} (commit {sha[:7]}): PAROU NA ETAPA {etapa} DE 5, {nome}: {len(ab)} coisa(s) a resolver.\n{revisao.lista(ab)}\n{extra}"
                "Resolve cada uma no codigo com github_ler e github_editar (o que ficou por ligar liga-se; nao apagues uma funcao so para o aviso desaparecer se o Rui a pediu). " +
                (f"Se depois de leres o codigo tiveres a certeza de que uma nao e um problema, dispensa-a com aceitar='codigo: razao' (ex.: aceitar='{next(a['id'] for a in ab if not a['certo'])}: so se usa nos testes'); o Rui ve essa lista. " if disp else "") +
                f"Depois chama {outra}. O que ja passou nao se repete.")

    _passo("rever", "1 de 5: a ver as ligações entre ficheiros")
    fs = _codigo_do_commit(repo, sha)
    feitas = []
    nav = getattr(pessoal, "navegador", None)
    # 1. Ligacoes
    ach = revisao.ligacoes(fs, nav.erros_codigo if nav else None)
    for aviso in (_outro_projeto(repo, ramo, sha), _falta_kotlin(repo, ramo)):
        if aviso:
            ach.insert(0, revisao._achado("projeto", 0, aviso.replace("NAO COMPILEI: ", ""), aviso[:40], True))
    if est.abertos(ach):
        return parou(1, "ligacoes entre ficheiros", ach)
    feitas.append(f"1. Ligacoes: {len(fs) - 2} ficheiros vistos, nada partido nem por ligar.")

    # 2. Compilacao
    android = any(re.search(r"(^|/)build\.gradle(\.kts)?$", c) for c in fs)
    compilacao = sem_virtual = ""
    if android:
        sem_virtual = _por_yml_revisao(repo, ramo)
        sha = _gh("GET", f"/repos/{repo}/commits/{ramo}").json()["sha"]
        c = _compilar(repo, max(20, fim - time.time() - 20), min(passo, 6), entregar=False)
        if c.startswith("AINDA A COMPILAR"):
            return f"AINDA A REVER {repo}: a etapa 2 (compilacao) continua no GitHub. Chama ja {outra}; nao digas que esta pronto."
        if not c.startswith("COMPILOU "):
            return f"REVISAO DE {repo}: PAROU NA ETAPA 2 DE 5, compilacao.\n{c}\nDepois de corrigires chama {outra}."
        compilacao = c.split()[1]
        feitas.append("2. Compilacao: sem erros.")
    else:
        feitas.append("2. Compilacao: nao se aplica (nao e uma app Android).")

    # Uso real, primeira parte: no Chrome demora segundos e apanha o que se ve logo. Depois o telemovel virtual fica a trabalhar no GitHub enquanto se le o codigo
    if android and not sem_virtual:
        _passo("rever", "4 de 5: a experimentar no Chrome")
        if "ATENCAO" in (visto := _experimentar_uma_vez(r, sha)):
            return f"REVISAO DE {repo} (commit {sha[:7]}): PAROU NA ETAPA 4 DE 5, uso real.{visto} Depois chama {outra}."
        _usar_no_telemovel_virtual(repo, ramo, sha, compilacao, est, 0, passo)

    # 3. Leitura, ficheiro a ficheiro
    ler, lidos, falhou = revisao.para_ler(fs), est.d["lidos"], ""
    for c in [c for c in lidos if c not in fs]:
        lidos.pop(c)
    alvo = ler[:60]
    impressao = lambda c: revisao._id(fs[c]) + str(len(fs[c]))
    falta = [c for c in alvo if (lidos.get(c) or {}).get("v") != impressao(c)]
    if falta:
        try:
            nome_m, modelo = _modelo_revisor()
            respostas = est.d.setdefault("respostas", {})

            def perguntar(sis: str, ped: str, maximo: int) -> str:
                """As respostas ficam guardadas: se o tempo acabar a meio de um ficheiro, a chamada seguinte continua dali."""
                chave = hashlib.sha1((sis + ped).encode()).hexdigest()[:16]
                if chave not in respostas:
                    if time.time() + 60 > fim or _larga():
                        raise revisao.Pausa()
                    respostas[chave] = modelo(sis, ped, maximo)
                    est.gravar()
                return respostas[chave]
            for k, c in enumerate(falta):
                _passo("rever", f"3 de 5: a ler {c.rsplit('/', 1)[-1]} ({len(alvo) - len(falta) + k + 1} de {len(alvo)})")
                antes = lidos.get(c) or {}
                voltas = int(antes.get("voltas") or 0) + 1
                try:
                    # So as partes que mudaram desde a ultima leitura (e as que tinham achados): reler um ficheiro grande inteiro leva minutos
                    velhos = (antes.get("achados") or []) + (antes.get("notas") or [])
                    marcas = revisao.marcas(fs[c])
                    so = revisao.por_reler(antes["marcas"], marcas, velhos) if antes.get("marcas") else None
                    novos = revisao.ler(c, fs, perguntar, so)
                except revisao.Pausa:
                    return f"AINDA A REVER {repo}: etapa 3, li {len(alvo) - len(falta) + k} de {len(alvo)} ficheiros. Chama ja {outra} para continuar; nao digas que esta pronto."
                respostas.clear()
                # A terceira leitura do mesmo ficheiro ja nao trava: um modelo pequeno arranja sempre mais qualquer coisa para apontar
                trava = voltas < 3 and _confia(nome_m)
                lidos[c] = {"v": impressao(c), "marcas": marcas, "voltas": voltas, "achados": novos if trava else [], "notas": [] if trava else novos}
                est.d["leitor"] = nome_m
                est.gravar()
        except (RuntimeError, httpx.HTTPError, KeyError, ValueError) as e:
            falhou = f"{type(e).__name__}: {str(e)[:120]}"
    ach = [a for c in alvo for a in (lidos.get(c) or {}).get("achados") or [] if (lidos.get(c) or {}).get("v") == impressao(c)]
    if est.abertos(ach):
        if android and not sem_virtual:
            _largar_virtual(repo, est)
        return parou(3, "leitura do codigo", ach, "Sao suspeitas do modelo que passaram numa contraprova, mas pode enganar-se: confirma no codigo antes de mudar.\n")
    if falhou:
        return f"REVISAO DE {repo}: a etapa 3 (leitura) nao se conseguiu fazer agora: {falhou}. As etapas 1 e 2 passaram. Diz ao Rui que a revisao ficou a meio e tenta {outra} uma vez."
    feitas.append(f"3. Leitura: {len(alvo)} ficheiros lidos por {est.d.get('leitor') or 'modelo local'}, sem erros por resolver." + (f" Ficaram {len(ler) - len(alvo)} por ler (o projeto e grande)." if len(ler) > len(alvo) else ""))

    # 4. Uso real
    _passo("rever", "4 de 5: a usar a app num telemóvel virtual" if android else "4 de 5: a experimentar a página")
    if sem_virtual:
        estado, ach, txt = "nao", [], sem_virtual
    elif android:
        estado, ach, txt = _usar_no_telemovel_virtual(repo, ramo, sha, compilacao, est, fim, passo)
    else:
        estado, ach, txt = _usar_pagina(repo, sha, fs)
    if estado == "espera":
        return f"AINDA A REVER {repo}: etapa 4, a app esta a ser usada num telemovel virtual (costuma levar 4 a 8 minutos). Chama ja {outra} para continuar a espera; nao digas que esta pronto."
    if ab := est.abertos(ach):
        # O mesmo problema em compilacoes diferentes: as alteracoes feitas nao o resolveram, e repetir custa 10 minutos de cada vez
        ids, p4 = sorted(a["id"] for a in ab), est.d.get("parou4") or {}
        feitas4 = [x for x in (p4.get("em") or []) if x != compilacao] + [compilacao] if p4.get("ids") == ids else [compilacao]
        est.d["parou4"] = {"ids": ids, "em": feitas4}
        est.gravar()
        aviso4 = ""
        if len(feitas4) >= 3:
            return (f"REVISAO DE {repo}: PAROU NA ETAPA 4 DE 5, uso real, pela {len(feitas4)}.a vez com o MESMO problema:\n{revisao.lista(ab)}\n{txt}\n"
                    "As ultimas alteracoes nao o resolveram. Para aqui: nao mudes mais nada nem chames github_rever outra vez nesta resposta. Diz ao Rui o que o teste mostrou, o que ja tentaste e a causa mais provavel, "
                    "e pede-lhe que abra o APK e diga o que ve no telemovel dele antes de continuares.")
        if len(feitas4) == 2:
            aviso4 = "E o MESMO problema da vez anterior: a alteracao que fizeste nao o resolveu. Nao tentes outra igual: le o codigo que corre ao abrir a app, do principio ao fim, e so muda quando souberes a causa.\n"
        return parou(4, "uso real", ach, (txt + "\n" if txt else "") + aviso4)
    est.d.pop("parou4", None)
    feitas.append("4. Uso real: " + txt.lstrip(". ") + "." if estado == "feito" else "4. Uso real: NAO FEITO: " + txt + ".")

    # 5. Entrega
    _passo("rever", "5 de 5: a preparar a entrega")
    entrega = ""
    if android:
        entrega = _compilar(repo, max(30, fim - time.time()), min(passo, 6))
        if "ATENCAO" in entrega:
            return f"REVISAO DE {repo}: PAROU NA ETAPA 4 DE 5, uso real. {entrega} Depois chama {outra}."
        entrega = entrega.split(" FALTA A REVISAO")[0]
    est.d["completa"] = sha
    est.gravar()
    vivos = {a["id"] for a in revisao.ligacoes(fs, None)} | {a["id"] for x in lidos.values() for a in x.get("achados") or []}
    disp = [f"{i}: {t}" for i, t in est.d["dispensados"].items() if i in vivos]
    notas = [a for x in lidos.values() for a in x.get("notas") or []]
    return (f"REVISAO {'COMPLETA' if estado == 'feito' else 'FEITA SO EM PARTE'} de {repo} (commit {sha[:7]}).\n" + "\n".join(feitas) + f"\n5. Entrega: {entrega or 'o codigo esta no GitHub.'}" +
            (f"\nAvisos que dispensaste (diz ao Rui quais e porque): {'; '.join(disp)}" if disp else "") + (f"\nPor confirmar pelo Rui (nao travou):\n{revisao.lista(notas, 5)}" if notas else "") +
            "\nResume isto ao Rui, etapa a etapa. Nao digas que nao tem erros: diz o que foi verificado e que falta ele experimentar se faz o que queria.")


@mcp.tool(title="GitHub: rever o projeto por etapas", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
async def github_rever(projeto: str = "", passo: int = 0, aceitar: str = "") -> str:
    """Revisao completa de um projeto do GitHub, em 5 etapas: ligacoes entre ficheiros, compilacao, leitura de cada ficheiro a procura de erros, uso num telemovel virtual (ou no Chrome) e entrega.
    Usa-a quando pedirem para rever ou garantir que nao ha erros, e no fim de um projeto novo ou de uma alteracao grande. Para na primeira etapa com problemas: corrige-os e volta a chama-la com o passo que
    a resposta indicar, ate dizer REVISAO COMPLETA. aceitar = dispensar um aviso que confirmaste nao ser problema ('codigo: razao'). Acrescenta ao projeto o ficheiro .github/workflows/revisao-ia.yml."""
    if not revisao:
        return "Falta o revisao.py na pasta dos conectores: corre o instalador da IA local."
    origem, projeto = _contexto_conversa()[2], _da_conversa(projeto)

    def f() -> str:
        # Se a ligacao do telemovel caiu, a revisao anterior continua aqui: espera que acabe e segue do ponto onde ficou
        t0, total = time.time(), 230 if origem == "web" else 700
        if not _a_rever.acquire(blocking=False):
            _PARAR_REVISAO.set()       # a anterior guarda onde vai; esta continua dali, ja com o codigo de agora
            if not _a_rever.acquire(timeout=total - 60):
                return "Ja ha uma revisao a decorrer. Espera um minuto e chama outra vez com o passo seguinte."
        _PARAR_REVISAO.clear()
        _EM_REVISAO.set(True)
        try:
            return _fim_passo("rever", _rever(projeto, passo, aceitar, max(60, total - (time.time() - t0))))
        finally:
            _a_rever.release()
    return await asyncio.to_thread(f)


# O modelo ve estes campos como obrigatorios; se mesmo assim faltar um, a ferramenta resolve ou explica, em vez de dar um erro que ele nao percebe
for _f, _c in {"github_ler": ["repositorio", "caminho"], "github_escrever": ["repositorio", "caminho", "conteudo", "mensagem"],
               "github_editar": ["repositorio", "alteracoes"], "github_compilar": ["projeto"], "github_rever": ["projeto"], "github_experimentar": ["projeto"]}.items():
    try:
        mcp._tool_manager._tools[_f].parameters["required"] = _c
    except (AttributeError, KeyError) as _e_req:
        print("campos obrigatorios:", _f, _e_req)
# O modelo so ve a forma com a lista: com as duas a vista continuava a fazer uma chamada por zona (a antiga continua a ser aceite)
try:
    _p = mcp._tool_manager._tools["github_editar"].parameters["properties"]
    for _c in ("caminho", "procurar", "substituir"):
        _p.pop(_c, None)
    _p["alteracoes"] = {"type": "array", "minItems": 1, "description": "Todas as trocas a fazer, juntas", "items": {"type": "object", "required": ["caminho", "procurar", "substituir"], "properties": {
        "caminho": {"type": "string", "description": "Ficheiro"}, "procurar": {"type": "string", "description": "Excerto exato e unico do ficheiro"}, "substituir": {"type": "string", "description": "O que fica no lugar dele"}}}}
except (AttributeError, KeyError) as _e_req:
    print("github_editar:", _e_req)


# ======================================================================
# Ficheiros do portatil (so nas pastas autorizadas)
# ======================================================================
def _roots() -> list[Path]:
    pastas = cfg().get("pastas") or [str(Path.home() / "Projetos")]
    return [Path(p).expanduser().resolve() for p in pastas]


# As chaves (GitHub, Tesla, e-mail...) usam-nas os conectores; o modelo nunca precisa de as ver, e o que ele le fica escrito na conversa
_NOME_CHAVE = re.compile(r"token|senha|password|psk|secret|api_?key", re.I)
_PARECE_CHAVE = re.compile(r"\b(github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})")
_PROCURA_CHAVES = re.compile(r"conectores[\\/]+(\*|config)[\w.*]*|\bcmdkey\b|\bvaultcmd\b|git[ -]credential|\.git-credentials|\b_?\.?netrc\b|gh[\\/]+hosts\.yml|\bgh\s+auth\s+token|"
                             r"\$env:(GITHUB_TOKEN|GH_TOKEN)", re.I)
_SEM_CHAVES = ("Nao fiz: as chaves e palavras-passe do portatil estao protegidas e nao precisas delas. Para o GitHub usa github_listar, github_ler, github_escrever, github_editar e github_compilar, "
               "que ja usam o token certo. Se uma delas der erro de permissao, para e diz ao Rui que permissao falta; nao procures outra forma.")


def _tapar(texto: str) -> str:
    """Tira as chaves do que vai para a conversa."""
    texto = str(texto or "")
    for k, v in cfg().items():
        if isinstance(v, str) and len(v) >= 6 and _NOME_CHAVE.search(k):
            for x in {v, json.dumps(v)[1:-1]}:
                texto = texto.replace(x, "***")
    return _PARECE_CHAVE.sub("***", texto)


def _e_chaves(p: Path) -> bool:
    return p.resolve().parent == CONFIG_PATH.resolve().parent and p.name.lower().startswith("config.json")


def _safe(caminho: str) -> Path:
    p = _safe0(caminho)
    if _e_chaves(p):
        raise RuntimeError(_SEM_CHAVES)
    return p


def _safe0(caminho: str) -> Path:
    p = Path(caminho).expanduser()
    if not p.is_absolute():
        p = _roots()[0] / p
    p = p.resolve()
    for r in _roots():
        if p == r or r in p.parents:
            return p
    # Qualquer caminho completo dado pelo utilizador (ex.: D:\\Fotos\\a.txt) e aceite, salvo se "disco_todo" estiver a falso em config.json
    if cfg().get("disco_todo", True) and Path(caminho).expanduser().is_absolute():
        return p
    raise RuntimeError("Fora das pastas autorizadas: " + ", ".join(str(r) for r in _roots()))


_ESCRITA_PROIBIDA = ("windows", "program files", "program files (x86)", "programdata")


def _safe_escrita(caminho: str) -> Path:
    p = _safe(caminho)
    partes = [x.lower() for x in p.parts[1:3]]
    if any(x in _ESCRITA_PROIBIDA for x in partes) and not any(r == p or r in p.parents for r in _roots()):
        raise RuntimeError("Nao escrevo em pastas do sistema (Windows, Program Files).")
    return p


@mcp.tool(title="PC: pastas autorizadas", annotations=READ)
def pc_pastas() -> str:
    """Pastas do portatil a que os conectores podem aceder."""
    return "\n".join(str(r) for r in _roots())


@mcp.tool(title="PC: listar pasta", annotations=READ)
def pc_listar(pasta: str = "") -> str:
    """Lista o conteudo de uma pasta do portatil. Aceita qualquer caminho completo (ex.: C:\\Users\\...\\Documentos ou D:\\)."""
    p = _safe(pasta) if pasta else _roots()[0]
    if not p.is_dir():
        return f"E um ficheiro ({p.stat().st_size} bytes): usa pc_ler." if p.is_file() else f"A pasta {p} nao existe."
    linhas = []
    for f in sorted((x for x in p.iterdir() if x.name not in (".git", "node_modules", ".gradle", "build", "__pycache__")), key=lambda x: (not x.is_dir(), x.name.lower()))[:150]:
        linhas.append(("[pasta] " if f.is_dir() else "") + f.name + ("" if f.is_dir() else f"  ({f.stat().st_size} bytes)"))
    return f"{p}\n" + "\n".join(linhas)


@mcp.tool(title="PC: ler ficheiro", annotations=READ)
def pc_ler(caminho: str, inicio: int = 0) -> str:
    """Le um ficheiro de texto do portatil a partir do caminho completo; para um ficheiro desta conversa basta o nome (jogo.html). Devolve no maximo ~24000 caracteres por chamada; se o ficheiro for maior, indica o valor de `inicio` para ler a seguir."""
    p = _safe(caminho)
    if not p.exists() and not re.search(r"[\\/]", caminho.strip()):
        p = _desta_conversa(caminho)
    if p.is_dir():
        return "E uma pasta. " + pc_listar(str(p))
    if p.stat().st_size > 20_000_000:
        return "Ficheiro demasiado grande (mais de 20 MB). Usa pc_procurar para encontrar a parte que interessa."
    txt = p.read_text(encoding="utf-8", errors="replace")
    inicio = max(0, int(inicio or 0))
    parte = _tapar(txt[inicio:inicio + 24000])
    if inicio + 24000 < len(txt):
        parte += f"\n\n[... cortado: {len(txt)} caracteres no total; para continuar chama pc_ler com inicio={inicio + 24000}]"
    return parte


@mcp.tool(title="PC: procurar texto", annotations=READ)
def pc_procurar(texto: str, pasta: str = "", extensoes: str = ".kt,.java,.js,.ts,.html,.css,.json,.xml,.md,.py,.txt,.yml,.kts") -> str:
    """Procura um texto nos ficheiros de uma pasta do portatil. Devolve ficheiro:linha."""
    base = _safe(pasta) if pasta else _roots()[0]
    if base.is_file():
        try:
            achado = [f"{base}:{n}: {l.strip()[:160]}" for n, l in enumerate(base.read_text(encoding="utf-8", errors="ignore").splitlines(), 1) if texto.lower() in l.lower()]
        except OSError as e:
            return f"Nao consegui ler: {e}"
        return _tapar("\n".join(achado[:40])) or "Nada encontrado."
    exts = {e.strip().lower() for e in extensoes.split(",") if e.strip()}
    res = []
    for f in base.rglob("*"):
        if len(res) >= 40:
            break
        if not f.is_file() or f.suffix.lower() not in exts or any(x in f.parts for x in (".git", "build", "node_modules", ".gradle")) or _e_chaves(f):
            continue
        try:
            for n, l in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if texto.lower() in l.lower():
                    res.append(f"{f}:{n}: {l.strip()[:160]}")
                    if len(res) >= 40:
                        break
        except Exception:
            continue
    return _tapar("\n".join(res)) or "Nada encontrado."


@mcp.tool(title="PC: escrever ficheiro", annotations=ACT)
def pc_escrever(caminho: str, conteudo: str) -> str:
    """Cria ou substitui um ficheiro de texto no portatil, em qualquer pasta (guarda uma copia .bak do anterior)."""
    p = _safe_escrita(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    antes = p.read_bytes() if p.exists() else None
    conteudo = _com_motor(conteudo)
    if recusa := _encolheu(antes, conteudo, p.name):
        return recusa
    if antes is not None:
        p.with_suffix(p.suffix + ".bak").write_bytes(antes)
    p.write_text(conteudo, encoding="utf-8")
    _historico("pc", {"caminho": str(p)}, antes, p.read_bytes())
    return f"Guardado: {p} ({len(conteudo)} caracteres)." + _espelhar(str(p))


@mcp.tool(title="PC: alterar ficheiro", annotations=ACT)
def pc_editar(caminho: str, alteracoes: list[dict]) -> str:
    """Altera um ficheiro de texto do portatil sem o reescrever: troca excertos por outros (guarda uma copia .bak). E a forma certa de corrigir codigo que ja existe; para os ficheiros desta conversa usa ficheiros_editar.
    alteracoes = lista com todas as trocas, cada uma com procurar (excerto EXATO e unico: le-o antes com pc_ler) e substituir (o texto que fica no lugar dele)."""
    return _editar_local(_safe_escrita(caminho), alteracoes)


# ======================================================================
# Ficheiros criados pela IA: ficam no portatil, numa pasta por conversa (IA-Local-ficheiros), e vem-se
# na aba "Ficheiros" da app e do painel do portatil. So escreve aqui dentro; nunca fora desta pasta.
# ======================================================================
FICHEIROS_DIR = Path.home() / "IA-Local-ficheiros"
_EXT_PROIBIDAS = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".msi", ".com", ".lnk", ".reg", ".jar", ".sh"}
_FICH_MAX = 25_000_000
_INFO_FICH: dict = {}   # o que foi mesmo construido no ultimo ficheiro (diapositivos, imagens...), para a resposta nao inventar

IMG_LINHA = re.compile(r"^\s*(?:!\[([^\]]*)\]\([^)]*\)|(?:imagem|image|img|foto)\s*:\s*(.+))\s*$", re.IGNORECASE)


def _imagem_bytes(descricao: str, w: int = 1216, h: int = 832) -> bytes | None:
    """Gera uma imagem no ComfyUI (portatil) e devolve os bytes PNG; None se o ComfyUI nao estiver ligado ou falhar."""
    try:
        if not descricao.strip() or not _comfy_ativo():
            return None
        wf = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": _ckpt_imagem()}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": descricao + ", professional photography, high quality, no text", "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, low quality, watermark, text, letters, logo, distorted", "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
            "5": {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
                "seed": _secrets.randbelow(2**31 - 1) + 1, "steps": 8, "cfg": 2.0,
                "sampler_name": "dpmpp_sde", "scheduler": "karras", "denoise": 1.0}},
            "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "IA-Local-doc"}},
        }
        saida = _comfy_fila(wf, 240)
        if not saida:
            return None
        item = saida[0]
        params = {"filename": item["filename"], "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")}
        r = httpx.get(f"{COMFY}/view", params=params, timeout=60)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None


def _pptx(texto: str) -> bytes:
    """Apresentacao com design (fundo, barra de cor, titulo, pontos, imagem a direita, rodape). Linhas 'Imagem: descricao'
    num diapositivo geram uma imagem no ComfyUI do portatil."""
    import io
    from pptx import Presentation
    from pptx.util import Pt, Emu, Inches
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    escuro, acento, claro, texto_cor = RGBColor(0x0B, 0x2A, 0x4A), RGBColor(0xE0, 0x9B, 0x2D), RGBColor(0xF7, 0xF4, 0xEE), RGBColor(0x22, 0x2B, 0x36)
    diapos, atual, titulo_geral = [], None, ""
    for linha in texto.splitlines():
        t = linha.rstrip()
        mi = IMG_LINHA.match(t)
        if re.match(r"^#{1,2} ", t):
            atual = {"titulo": re.sub(r"^#+ ", "", t).replace("**", "").strip(), "pontos": [], "imagem": "", "sub": ""}
            diapos.append(atual)
        elif not t.strip():
            continue
        else:
            if atual is None:
                atual = {"titulo": "", "pontos": [], "imagem": "", "sub": ""}
                diapos.append(atual)
            if mi:
                atual["imagem"] = (mi.group(1) or mi.group(2) or "").strip()
            elif re.match(r"^\s*(subt[ií]tulo|subtitle)\s*:", t, re.IGNORECASE):
                atual["sub"] = t.split(":", 1)[1].strip()
            else:
                atual["pontos"].append(((len(t) - len(t.lstrip())) // 2, re.sub(r"^\s*([-*\u2022]|\d+[.)])\s+", "", t).replace("**", "").strip()))
    diapos = diapos or [{"titulo": "", "pontos": [], "imagem": "", "sub": ""}]
    titulo_geral = diapos[0]["titulo"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    W, H = prs.slide_width, prs.slide_height
    info = {"diapositivos": len(diapos), "imagens": 0, "imagens_pedidas": 0, "imagens_falhadas": 0}

    def fundo(sl, cor):
        f = sl.background.fill
        f.solid()
        f.fore_color.rgb = cor

    def caixa(sl, x, y, w, h, txt, tam, cor, negrito=False, alinhar=PP_ALIGN.LEFT):
        tb = sl.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = txt
        p.alignment = alinhar
        p.font.size, p.font.bold, p.font.color.rgb = Pt(tam), negrito, cor
        return tf

    def imagem(sl, desc, x, y, w, h):
        info["imagens_pedidas"] += 1
        if info["imagens"] >= 8:
            return False
        b = _imagem_bytes(desc, 1216, 832)
        if not b:
            info["imagens_falhadas"] += 1
            return False
        sl.shapes.add_picture(io.BytesIO(b), x, y, w, h)
        info["imagens"] += 1
        return True

    for i, d in enumerate(diapos):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        if i == 0:
            fundo(sl, escuro)
            if d["imagem"]:
                imagem(sl, d["imagem"], 0, 0, W, H)
                faixa = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Emu(int(H * 0.58)), W, Emu(int(H * 0.30)))
                faixa.fill.solid(); faixa.fill.fore_color.rgb = escuro; faixa.line.fill.background()
            barra = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Emu(int(H * 0.62)), Inches(0.12), Inches(1.6))
            barra.fill.solid(); barra.fill.fore_color.rgb = acento; barra.line.fill.background()
            caixa(sl, Inches(1.1), Emu(int(H * 0.60)), Inches(11), Inches(1.2), d["titulo"], 44, RGBColor(255, 255, 255), True)
            sub = d["sub"] or (d["pontos"][0][1] if d["pontos"] else "")
            if sub:
                caixa(sl, Inches(1.1), Emu(int(H * 0.60)) + Inches(1.15), Inches(11), Inches(0.8), sub, 20, RGBColor(0xDD, 0xE6, 0xEE))
            continue
        fundo(sl, claro)
        topo = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, Inches(1.25))
        topo.fill.solid(); topo.fill.fore_color.rgb = escuro; topo.line.fill.background()
        linha_ac = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(1.25), W, Inches(0.07))
        linha_ac.fill.solid(); linha_ac.fill.fore_color.rgb = acento; linha_ac.line.fill.background()
        tt = caixa(sl, Inches(0.6), Inches(0.25), Inches(12), Inches(0.9), d["titulo"], 32, RGBColor(255, 255, 255), True)
        tt.vertical_anchor = MSO_ANCHOR.MIDDLE
        tem_img = bool(d["imagem"]) and imagem(sl, d["imagem"], Inches(7.4), Inches(1.75), Inches(5.4), Inches(3.7))
        larg = Inches(6.5) if tem_img else Inches(12)
        tb = sl.shapes.add_textbox(Inches(0.7), Inches(1.75), larg, Inches(5))
        tf = tb.text_frame
        tf.word_wrap = True
        for j, (nivel, txt) in enumerate(d["pontos"] or [(0, "")]):
            par = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            par.text = ("\u2022  " if nivel == 0 else "\u2013  ") + txt if txt else ""
            par.level = min(nivel, 4)
            par.font.size = Pt(22 if nivel == 0 else 18)
            par.font.color.rgb = texto_cor
            par.space_after = Pt(10)
        caixa(sl, Inches(0.6), H - Inches(0.55), Inches(8), Inches(0.4), titulo_geral, 11, RGBColor(0x8A, 0x93, 0x9E))
        caixa(sl, W - Inches(1.6), H - Inches(0.55), Inches(1), Inches(0.4), f"{i + 1}/{len(diapos)}", 11, RGBColor(0x8A, 0x93, 0x9E), alinhar=PP_ALIGN.RIGHT)
    _INFO_FICH.clear()
    _INFO_FICH.update(info)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()



from urllib.parse import quote as _quote


def _slug(t: str, n: int = 40) -> str:
    return (_re.sub(r"[^A-Za-z0-9._-]+", "-", t).strip("-._") or "x")[:n]


PARES = Path.home() / "IA-Local-pessoal" / "conversas.json"


def _pasta_web(chat: str) -> str:
    """Pasta dos ficheiros de uma conversa do chat web. Se a conversa comecou no telemovel e continuou no PC, e a do telemovel."""
    p = "web-" + _slug(chat)
    try:
        par = json.loads(PARES.read_text(encoding="utf-8")).get(chat)
        if par and not (FICHEIROS_DIR / p).is_dir():
            return "web-" + _slug("app-" + par)
    except (OSError, ValueError, AttributeError):
        pass
    return p


def _emparelhar(pares: dict) -> dict:
    """{id no chat web: id no telemovel}"""
    with _lock:
        try:
            m = json.loads(PARES.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            m = {}
        novos = {str(k): str(v) for k, v in pares.items() if re.fullmatch(r"[A-Za-z0-9-]{8,60}", str(k)) and re.fullmatch(r"[A-Za-z0-9-]{8,60}", str(v))}
        if any(m.get(k) != v for k, v in novos.items()):
            m = dict(list({**m, **novos}.items())[-3000:])
            PARES.parent.mkdir(parents=True, exist_ok=True)
            tmp = PARES.with_suffix(".tmp")
            tmp.write_text(json.dumps(m), encoding="utf-8")
            os.replace(tmp, PARES)
    return {"pares": len(novos)}


def _contexto_conversa() -> tuple[str, str, str]:
    """(pasta, titulo, origem) da conversa que chamou a ferramenta (a app manda ?conversa=&titulo=; o Open WebUI manda um cabecalho)."""
    try:
        req = mcp.get_context().request_context.request
        q = req.query_params if req is not None else {}
        h = req.headers if req is not None else {}
    except Exception:
        q, h = {}, {}
    cid = q.get("conversa") or ""
    if cid:
        titulo = (q.get("titulo") or "")[:80]
        if q.get("pc"):   # conversa comecada no chat do PC e continuada no telemovel: os ficheiros ficam com os dela
            return "web-" + _slug(cid), titulo, "telemovel"
        # A mesma pasta onde o filtro do chat guarda os ficheiros desta conversa (as conversas antigas continuam na sua)
        velha, nova = "telemovel-" + _slug(cid), "web-" + _slug("app-" + cid)
        return (velha if (FICHEIROS_DIR / velha).is_dir() and not (FICHEIROS_DIR / nova).is_dir() else nova), titulo, "telemovel"
    web = h.get("x-openwebui-chat-id") or ""
    if web:
        return _pasta_web(web), "", "web"
    return "geral-" + time.strftime("%Y-%m-%d"), "Sem conversa identificada", "geral"


def _nome_ficheiro(nome: str) -> str:
    n = _slug(Path(str(nome).replace("\\", "/")).name, 120)
    if "." not in n:
        n += ".txt"
    if Path(n).suffix.lower() in _EXT_PROIBIDAS:
        raise RuntimeError(f"Nao crio ficheiros {Path(n).suffix} (executaveis); usa .txt, .html, .py, .md, .json, .csv, etc.")
    return n


def _sem_cerca(t: str) -> str:
    t = t.strip()
    t = re.sub(r"^```[a-zA-Z0-9_+-]*[^\n]*\n", "", t)
    return re.sub(r"\n?```\s*$", "", t).strip()


def _num(v):
    if isinstance(v, str):
        s = v.strip().replace(" ", "")
        if re.fullmatch(r"-?\d+([.,]\d+)?", s):
            return float(s.replace(",", ".")) if ("." in s or "," in s) else int(s)
    return v


def _construir(nome: str, conteudo: str) -> bytes:
    """Converte o conteudo escrito pela IA no formato do ficheiro (xlsx/docx/pptx/pdf); os restantes ficam como texto."""
    ext = Path(nome).suffix.lower()
    _INFO_FICH.clear()
    if ext == ".xlsx":
        import io
        import csv as _csv
        from openpyxl import Workbook
        from openpyxl.styles import Font
        src = _sem_cerca(conteudo)
        try:
            spec = json.loads(src)
        except ValueError:
            spec = {"folhas": [{"nome": "Folha1", "linhas": list(_csv.reader(io.StringIO(src)))}]}
        if isinstance(spec, list):
            spec = {"folhas": [{"nome": "Folha1", "linhas": spec}]}
        folhas = spec.get("folhas") or spec.get("sheets") or []
        wb = Workbook()
        wb.remove(wb.active)
        for i, fo in enumerate(folhas or [{"nome": "Folha1", "linhas": []}]):
            ws = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", "-", str(fo.get("nome") or f"Folha{i + 1}"))[:31])
            for r in (fo.get("linhas") or fo.get("rows") or []):
                ws.append([_num(c) for c in (r if isinstance(r, list) else [r])])
            if ws.max_row >= 1:
                for c in ws[1]:
                    c.font = Font(bold=True)
            for col in ws.columns:
                w = max((len(str(c.value)) for c in col if c.value is not None and not str(c.value).startswith("=")), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, w + 2), 60)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    if ext == ".docx":
        import io
        from docx import Document
        doc = Document()
        from docx.shared import Cm
        info = {"imagens": 0, "imagens_pedidas": 0, "imagens_falhadas": 0}
        for linha in _sem_cerca(conteudo).splitlines():
            t = linha.rstrip()
            if not t.strip():
                continue
            mi = IMG_LINHA.match(t)
            if mi:
                info["imagens_pedidas"] += 1
                b = _imagem_bytes((mi.group(1) or mi.group(2) or "").strip()) if info["imagens"] < 8 else None
                if b:
                    doc.add_picture(io.BytesIO(b), width=Cm(15))
                    info["imagens"] += 1
                else:
                    info["imagens_falhadas"] += 1
                continue
            if t.startswith("### "):
                doc.add_heading(t[4:], level=3)
            elif t.startswith("## "):
                doc.add_heading(t[3:], level=2)
            elif t.startswith("# "):
                doc.add_heading(t[2:], level=1)
            elif re.match(r"^\s*[-*] ", t):
                doc.add_paragraph(re.sub(r"^\s*[-*] ", "", t), style="List Bullet")
            elif re.match(r"^\s*\d+[.)] ", t):
                doc.add_paragraph(re.sub(r"^\s*\d+[.)] ", "", t), style="List Number")
            else:
                doc.add_paragraph(t.replace("**", ""))
        _INFO_FICH.clear()
        _INFO_FICH.update(info)
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()
    if ext == ".pptx":
        return _pptx(_sem_cerca(conteudo))
    if ext == ".pdf":
        from fpdf import FPDF
        pdf = FPDF()
        pdf.set_auto_page_break(True, margin=15)
        pdf.add_page()
        fonte = "helvetica"
        win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        if (win / "arial.ttf").is_file():
            pdf.add_font("arial", "", str(win / "arial.ttf"))
            if (win / "arialbd.ttf").is_file():
                pdf.add_font("arial", "B", str(win / "arialbd.ttf"))
            fonte = "arial"

        def limpo(x: str) -> str:
            return x if fonte == "arial" else x.replace("\u20ac", "EUR").encode("latin-1", "replace").decode("latin-1")
        import io
        info = {"imagens": 0, "imagens_pedidas": 0, "imagens_falhadas": 0}
        for linha in _sem_cerca(conteudo).splitlines():
            t = linha.rstrip().replace("**", "")
            if not t.strip():
                pdf.ln(4)
                continue
            mi = IMG_LINHA.match(t)
            if mi:
                info["imagens_pedidas"] += 1
                b = _imagem_bytes((mi.group(1) or mi.group(2) or "").strip()) if info["imagens"] < 8 else None
                if b:
                    if pdf.get_y() > 170:
                        pdf.add_page()
                    pdf.image(io.BytesIO(b), w=170)
                    pdf.ln(3)
                    info["imagens"] += 1
                else:
                    info["imagens_falhadas"] += 1
                continue
            m = re.match(r"^(#{1,3}) (.*)", t)
            if m:
                pdf.set_font(fonte, "B" if fonte == "helvetica" or (win / "arialbd.ttf").is_file() else "", {1: 18, 2: 15, 3: 13}[len(m.group(1))])
                pdf.multi_cell(0, 9, limpo(m.group(2)), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(1)
            elif re.match(r"^\s*([-*]|\d+[.)]) ", t):
                pdf.set_font(fonte, "", 11)
                marca = "- " if re.match(r"^\s*[-*] ", t) else re.match(r"^\s*(\d+[.)]) ", t).group(1) + " "
                pdf.multi_cell(0, 6, limpo("   " + marca + re.sub(r"^\s*([-*]|\d+[.)]) ", "", t)), new_x="LMARGIN", new_y="NEXT")
            else:
                pdf.set_font(fonte, "", 11)
                pdf.multi_cell(0, 6, limpo(t), new_x="LMARGIN", new_y="NEXT")
        _INFO_FICH.clear()
        _INFO_FICH.update(info)
        return bytes(pdf.output())
    return conteudo.encode("utf-8")


def _gravar_ficheiro(nome: str, conteudo: str, pasta: str, titulo: str, origem: str) -> tuple[str, int, Path]:
    n = _nome_ficheiro(nome)
    if n.lower().endswith((".html", ".htm")):
        conteudo = _com_motor(conteudo)
    b = _construir(n, conteudo)
    if len(b) > _FICH_MAX:
        raise RuntimeError("Ficheiro demasiado grande (mais de 5 MB)")
    d = FICHEIROS_DIR / pasta
    d.mkdir(parents=True, exist_ok=True)
    meta = d / "_conversa.json"
    if titulo or not meta.exists():
        meta.write_text(json.dumps({"titulo": titulo, "origem": origem}, ensure_ascii=False), encoding="utf-8")
    f = d / n
    antes = f.read_bytes() if f.exists() else None
    if antes is not None:
        f.with_name(f.name + ".anterior").write_bytes(antes)
    f.write_bytes(b)
    _historico("ficheiro", {"nome": n, "caminho": str(f)}, antes, b, pasta)
    if Path(n).suffix.lower() in (".xlsx", ".docx", ".pptx", ".pdf"):
        (d / ("_fonte_" + n + ".txt")).write_text(conteudo, encoding="utf-8")   # texto de origem, para a IA poder alterar o ficheiro depois
    return n, len(b), f


_EXT_ESPELHO = r"xlsx|xlsm|docx|pptx|csv|pdf|html?|txt|md|json|py|zip|png|jpe?g|webp|svg|js|mjs|ts|css|kt|kts|java|xml|gradle|mp3|wav|mp4|apk"


def _espelhar(texto: str, cwd: Path | None = None) -> str:
    """Se uma ferramenta do PC acabou de criar ficheiros (ex.: um Excel feito com openpyxl numa pasta qualquer), copia-os para
    a pasta desta conversa em IA-Local-ficheiros, para aparecerem na aba Ficheiros (telemovel e portatil). Devolve uma nota."""
    try:
        texto = (texto or "").replace("\\\\", "\\")
        cands = set()
        for m in re.finditer(r"[\"'`]([^\"'`\n]{3,260}?\.(?:%s))[\"'`]" % _EXT_ESPELHO, texto, re.I):
            cands.add(m.group(1).strip())
        for m in re.finditer(r"([A-Za-z]:[\\/][^\"'`<>|*?\n]{2,260}?\.(?:%s))(?![A-Za-z0-9])" % _EXT_ESPELHO, texto, re.I):
            cands.add(m.group(1).strip())
        pasta = titulo = origem = None
        feitos = []
        bases = [b for b in (cwd, Path.home() / "Desktop", Path.home() / "Documents", Path.home() / "Downloads") if b]
        agora = time.time()
        for c in cands:
            alvos = [Path(c)] if re.match(r"^[A-Za-z]:|^/", c) else [b / c for b in bases]
            for a in alvos:
                try:
                    a = a.expanduser()
                    if not a.is_file() or agora - a.stat().st_mtime > 600 or a.stat().st_size > _FICH_MAX:
                        continue
                    if FICHEIROS_DIR.resolve() in a.resolve().parents or Path(a.name).suffix.lower() in _EXT_PROIBIDAS:
                        break
                    if pasta is None:
                        pasta, titulo, origem = _contexto_conversa()
                    d = FICHEIROS_DIR / pasta
                    d.mkdir(parents=True, exist_ok=True)
                    meta = d / "_conversa.json"
                    if titulo or not meta.exists():
                        meta.write_text(json.dumps({"titulo": titulo, "origem": origem}, ensure_ascii=False), encoding="utf-8")
                    nome = _nome_ficheiro(a.name)
                    destino = d / nome
                    if destino.exists():
                        destino.with_name(destino.name + ".anterior").write_bytes(destino.read_bytes())
                    destino.write_bytes(a.read_bytes())
                    feitos.append(nome)
                    break
                except Exception:
                    continue
        if feitos:
            return "\n[Copia na aba Ficheiros desta conversa (abre no telemovel e no portatil): " + ", ".join(sorted(set(feitos))) + "]"
    except Exception:
        pass
    return ""


@mcp.tool(title="Ficheiros: criar", annotations=READ)  # so escreve na pasta IA-Local-ficheiros (nao destrutivo), por isso nao pede confirmacao
def ficheiros_criar(nome: str, conteudo: str) -> str:
    """Cria um ficheiro COMPLETO no portatil (ex.: nome='snake.html', conteudo=o codigo inteiro). Para Excel (.xlsx) usa conteudo em JSON {"folhas":[{"nome":"Folha1","linhas":[["A","B"],[1,"=A2*2"]]}]}; para Word (.docx) ou PDF (.pdf) usa texto com # titulos e - listas; para PowerPoint (.pptx) usa '# Titulo' por diapositivo e '- ' para os pontos; para CSV usa texto CSV. Usa SEMPRE a extensao do formato que o utilizador pediu. Fica na aba "Ficheiros" desta conversa, na app e no painel do portatil. Usa isto sempre que o utilizador pedir um ficheiro, jogo, pagina, script ou documento final; escreve o conteudo todo, sem abreviar."""
    pasta, titulo, origem = _contexto_conversa()
    n, tam, f = _gravar_ficheiro(nome, conteudo, pasta, titulo, origem)
    return f"Ficheiro criado: {n} ({tam} bytes). Abre-se na aba \"Ficheiros\" desta conversa (app) ou no painel do portatil; fica em {f}." + ("" if origem == "web" else f" [ficheiro:{pasta}/{n}]")


@mcp.tool(title="Ficheiros: entregar", annotations=READ)   # so copia para a pasta desta conversa; o original nao muda
def ficheiros_entregar(caminho: str = "", nome: str = "") -> str:
    """Entrega nesta conversa (no telemovel ou no PC) ficheiros que ja existem no portatil. caminho de uma PASTA = faz um .zip com tudo o que la esta;
    caminho de um ficheiro = entrega esse ficheiro; vazio = .zip com todos os ficheiros desta conversa. Usa-a quando pedirem "da-me o zip",
    "envia-me os ficheiros" ou "quero a pasta toda". nome = nome do ficheiro a entregar (opcional)."""
    import zipfile
    pasta, titulo, origem = _contexto_conversa()
    d = FICHEIROS_DIR / pasta
    p = _safe(caminho) if caminho.strip() else d
    if not p.exists():
        raise RuntimeError(f"Nao encontrei {p}")
    d.mkdir(parents=True, exist_ok=True)
    limite = 300_000_000
    if p.is_file():
        if p.stat().st_size > limite:
            raise RuntimeError("Ficheiro demasiado grande para entregar (mais de 300 MB)")
        n = _slug(nome or p.name, 120)
        n += p.suffix if Path(n).suffix.lower() != p.suffix.lower() else ""
        if (d / n).resolve() != p.resolve():
            shutil.copyfile(p, d / n)
        q = 1
    else:
        fora = {"node_modules", ".git", ".gradle", ".idea", "__pycache__", "venv", ".venv", "build"}
        fs, tam = [], 0
        for raiz, subs, nomes in os.walk(p):
            subs[:] = [s for s in subs if s.lower() not in fora and not (p == d and s.startswith("_"))]
            for x in nomes:
                f = Path(raiz) / x
                if x.endswith((".anterior", ".bak")) or f.is_symlink() or (p == d and (x.startswith("_") or x.endswith(".zip"))):
                    continue
                tam += f.stat().st_size
                fs.append(f)
                if tam > limite or len(fs) > 20000:
                    raise RuntimeError("A pasta e demasiado grande para um zip (mais de 300 MB ou 20000 ficheiros); indica uma subpasta")
        if not fs:
            return f"A pasta {p} esta vazia: nao ha nada para entregar."
        n = _slug(Path(nome).stem if nome else ("ficheiros-" + (titulo or "conversa") if p == d else p.name), 80) + ".zip"
        tmp = d / ("_" + n + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
                for f in fs:
                    z.write(f, (Path(p.name) if p != d else Path()) / f.relative_to(p))
            tmp.replace(d / n)
        finally:
            tmp.unlink(missing_ok=True)
        q = len(fs)
    if not (d / "_conversa.json").exists():
        (d / "_conversa.json").write_text(json.dumps({"titulo": titulo, "origem": origem}, ensure_ascii=False), encoding="utf-8")
    res = f"Entregue nesta conversa: {n} ({q} ficheiro{'s' if q != 1 else ''}, {(d / n).stat().st_size / 1024:.0f} KB)."
    if origem == "web":
        from urllib.parse import quote
        return res + f" Descarregar: http://localhost:{cfg().get('porta') or 8765}/f/{pasta}/{quote(n)}?dl=1"
    return res + f" [ficheiro:{pasta}/{n}]"


def _arrumar_lixo() -> int:
    """Tira das listas os ficheiros sem sentido criados a partir do pedido de titulo da app (um .html minusculo que so tem o JSON do titulo).
    Nada e apagado: passam para a subpasta _lixo da mesma conversa."""
    n = 0
    for f in FICHEIROS_DIR.glob("web-tel-*/*.html") if FICHEIROS_DIR.is_dir() else []:
        try:
            if f.stat().st_size < 3000 and re.search(r'"title"\s*:', t := f.read_text(encoding="utf-8", errors="replace")) and ('"followups"' in t or t.lstrip().startswith("{")) and "<body" not in t.lower():
                (f.parent / "_lixo").mkdir(exist_ok=True)
                f.replace(f.parent / "_lixo" / f.name)
                n += 1
        except OSError:
            continue
    return n


@mcp.tool(title="Ficheiros: listar", annotations=READ)
def ficheiros_listar() -> str:
    """Lista os ficheiros que ja foram criados nesta conversa."""
    pasta, _t, _o = _contexto_conversa()
    d = FICHEIROS_DIR / pasta
    fs = [f for f in sorted(d.iterdir()) if f.is_file() and not f.name.startswith("_") and not f.name.endswith((".anterior", ".bak"))] if d.is_dir() else []
    return "\n".join(f"{f.name} ({f.stat().st_size} bytes)" for f in fs) + f"\nPasta: {d}. Para mudar codigo: ficheiros_editar; para experimentar uma pagina ou jogo: ficheiros_experimentar." if fs else "Ainda nao ha ficheiros nesta conversa."


def _desta_conversa(nome: str = "", so_paginas: bool = False) -> Path:
    """Ficheiro desta conversa pelo nome (ou o mais recente)."""
    pasta = _contexto_conversa()[0]
    d = FICHEIROS_DIR / pasta
    fs = [f for f in d.iterdir() if f.is_file() and not f.name.startswith("_") and not f.name.endswith((".anterior", ".bak"))] if d.is_dir() else []
    if so_paginas:
        fs = [f for f in fs if f.suffix.lower() in (".html", ".htm")]
    alvo = Path(str(nome).replace("\\", "/")).name.lower()
    cs = [f for f in fs if f.name.lower() == alvo] or [f for f in fs if alvo and (alvo in f.name.lower() or _slug(alvo) in _slug(f.name))] if alvo else fs
    if not cs:
        raise RuntimeError(f"Nao ha nenhum ficheiro {nome or 'desses'} nesta conversa." + (f" Ha: {', '.join(f.name for f in fs[:10])}." if fs else ""))
    return max(cs, key=lambda f: f.stat().st_mtime)


@mcp.tool(title="Ficheiros: alterar", annotations=READ)   # so mexe nos ficheiros desta conversa e guarda a versao anterior
def ficheiros_editar(nome: str, alteracoes: list[dict]) -> str:
    """Corrige ou altera um ficheiro desta conversa (jogo.html, script.py...) sem o reescrever: troca excertos por outros e guarda a versao anterior. Usa-a sempre que o ficheiro ja existe.
    alteracoes = lista com todas as trocas, cada uma com procurar (excerto EXATO e unico: le-o antes com pc_ler, basta o nome) e substituir (o texto que fica no lugar dele). No fim confirma com ficheiros_experimentar."""
    f = _desta_conversa(nome)
    r = _editar_local(f, alteracoes, "ficheiros")
    pasta, _t, origem = _contexto_conversa()
    return r + ("" if origem == "web" or not r.startswith("Alterado") else f" [ficheiro:{pasta}/{f.name}]")


@mcp.tool(title="Ficheiros: experimentar e medir", annotations=READ)
def ficheiros_experimentar(nome: str = "", medir: str = "", toques: str = "") -> str:
    """Abre uma pagina ou jogo HTML desta conversa no Chrome do portatil, em tamanho de telemovel, carrega no botao de comecar e diz o que se ve: erros, se aparece desenho, se fica cortado, e uma imagem. Leva segundos.
    Usa-a ANTES de corrigir (para ver o que se passa mesmo) e DEPOIS de cada correcao. nome vazio = a pagina mais recente.
    medir = expressao JavaScript a calcular durante o jogo, para confirmar a logica com valores verdadeiros (ex.: '({pontos, vidas})'). toques = botoes a carregar, por ordem e separados por virgulas."""
    nav = getattr(pessoal, "navegador", None)
    if not nav:
        return "Falta o conector do Chrome neste portatil: corre o instalador da IA local."
    f, pasta = _desta_conversa(nome, True), _contexto_conversa()
    _passo("codigo", "A experimentar no Chrome")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        for x in f.parent.iterdir():   # a pagina pode usar outros ficheiros desta conversa
            if x.is_file() and not x.name.startswith("_") and x.suffix.lower() in (".html", ".htm", ".js", ".css", ".json", ".png", ".jpg", ".svg", ".webp", ".mp3", ".wav") and x.stat().st_size < 20_000_000:
                shutil.copy2(x, d)
        return _medir_pagina(nav, f.name, (Path(d), f.name, False, []), medir, toques, pasta, "ficheiros:" + f.name, str(f.stat().st_mtime_ns), "ficheiros_editar", "")


def ficheiro_recebido(pasta: str, nome: str, t: int) -> None:
    """O telemovel ja guardou este ficheiro. A copia de trabalho fica, para a IA o poder alterar, mas sai do painel do portatil."""
    f = ficheiro_caminho(pasta, nome)
    reg = f.parent / "_telemovel.json"
    try:
        d = json.loads(reg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[f.name] = int(t)
    reg.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def ficheiros_agrupados(todos: bool = False) -> list:
    """todos=False (painel do portatil): sem os que ja estao guardados no telemovel."""
    grupos = []
    if not FICHEIROS_DIR.is_dir():
        return grupos
    for d in sorted(FICHEIROS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue
        try:
            meta = json.loads((d / "_conversa.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        fs = [{"nome": f.name, "tamanho": f.stat().st_size, "mtime": int(f.stat().st_mtime)}
              for f in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
              if f.is_file() and not f.name.startswith("_") and not f.name.endswith((".anterior", ".bak"))]
        if not todos and (d / "_telemovel.json").is_file():
            try:
                tel = json.loads((d / "_telemovel.json").read_text(encoding="utf-8"))
                fs = [x for x in fs if tel.get(x["nome"]) != x["mtime"]]
            except (OSError, ValueError):
                pass
        if fs:
            grupos.append({"pasta": d.name, "titulo": meta.get("titulo") or d.name, "origem": meta.get("origem", ""), "ficheiros": fs})
    return grupos


def abrir_pasta(pasta: str = "") -> str:
    """Abre no Explorador do Windows (no portatil) a pasta dos ficheiros de uma conversa, ou a pasta geral."""
    FICHEIROS_DIR.mkdir(parents=True, exist_ok=True)
    d = FICHEIROS_DIR
    if pasta:
        c = (FICHEIROS_DIR / pasta).resolve()
        if FICHEIROS_DIR.resolve() in c.parents and c.is_dir():
            d = c
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", str(d)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return str(d)


def ficheiro_caminho(pasta: str, nome: str) -> Path:
    p = (FICHEIROS_DIR / pasta / nome).resolve()
    if FICHEIROS_DIR.resolve() not in p.parents or not p.is_file() or p.name.startswith("_"):
        raise FileNotFoundError("Ficheiro nao encontrado")
    return p



# ======================================================================
# Executar codigo no portatil (com confirmacao na app)
# ======================================================================
def _matar_arvore(p: subprocess.Popen) -> None:
    """O comando e tudo o que ele abriu."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            import signal
            os.killpg(p.pid, signal.SIGKILL)
    except Exception:
        p.kill()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


def _run(cmd: list, cwd: Path, timeout: int) -> str:
    if not cfg().get("permitir_executar", True):
        return "Executar codigo esta desligado (\"permitir_executar\": false no config.json)."
    limite = max(5, min(900, int(timeout)))
    # Ninguem ve as perguntas de um comando que corre escondido: git, npm, gradle, etc. falham logo em vez de ficarem a espera
    amb = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_EDITOR": "true", "CI": "true", "PYTHONIOENCODING": "utf-8"}
    # A saida vai para ficheiros: com canos, um programa deixado em segundo plano (ex.: o do Gradle) prendia tudo mesmo depois de o comando acabar
    with tempfile.TemporaryFile() as fo, tempfile.TemporaryFile() as fe:
        extra: dict = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {"start_new_session": True}
        p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, env=amb, **extra)
        passou = False
        try:
            p.wait(limite)
        except subprocess.TimeoutExpired:
            passou = True
            _matar_arvore(p)

        def ler(f, n: int) -> str:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n * 4))
            return f.read().decode("utf-8", errors="replace").replace("\r\n", "\n")[-n:]
        saida, erros = ler(fo, 15000), ler(fe, 6000)
    saida, erros = _tapar(saida), _tapar(erros)
    if re.search(r"terminal prompts disabled|could not read (Username|Password)|Authentication failed for .{0,20}github|Permission to .{0,80} denied|Write access to repository not granted", saida + erros, re.I):
        erros += "\nO git deste portatil nao tem acesso ao GitHub. Nao tentes outra vez nem procures senhas: usa github_escrever, github_editar e github_compilar."
    if passou:
        return (f"Parei o comando: passou dos {limite} s. Nao o repitas igual. Se precisa mesmo de mais tempo, usa tempo_max_s (ate 900); se estava a espera de uma resposta, usa uma opcao que nao pergunte."
                f"\nSaida ate ai:\n{saida[-8000:]}" + (f"\nERROS:\n{erros[-3000:]}" if erros.strip() else ""))
    partes = [f"Codigo de saida: {p.returncode}"]
    if saida:
        partes.append(saida)
    if erros:
        partes.append("ERROS:\n" + erros)
    return "\n".join(partes)


@mcp.tool(title="PC: executar comando", annotations=ACT)
def pc_executar(comando: str, pasta: str = "", tempo_max_s: int = 120) -> str:
    """Executa um comando no portatil (PowerShell no Windows) numa pasta autorizada e devolve a saida.
    Util para testar e correr scripts no portatil. Para um projeto do GitHub usa github_listar, github_ler, github_escrever, github_editar e
    github_compilar (que compila e entrega o APK), e nao git nem gradle aqui. Os comandos correm escondidos: nao podem fazer perguntas."""
    if _PROCURA_CHAVES.search(comando):
        return _SEM_CHAVES
    cwd = _safe(pasta) if pasta else _roots()[0]
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", comando]
    else:
        cmd = ["bash", "-lc", comando]
    saida = _run(cmd, cwd, tempo_max_s)
    return saida + _espelhar(comando + "\n" + saida, cwd)


@mcp.tool(title="PC: correr Python", annotations=ACT)
def pc_python(codigo: str, pasta: str = "", tempo_max_s: int = 120) -> str:
    """Corre um programa Python no portatil (numa pasta autorizada) e devolve o que ele escreve. Para criar um Excel/Word/CSV pede antes a ferramenta "Ficheiros: criar"; os ficheiros que este programa gravar tambem sao copiados para a aba Ficheiros da conversa."""
    if _PROCURA_CHAVES.search(codigo.replace("\\\\", "\\")):
        return _SEM_CHAVES
    cwd = _safe(pasta) if pasta else _roots()[0]
    if not os.path.isdir(cwd):
        # Antes o Windows devolvia "[WinError 267] O nome do diretorio e invalido" sem explicar nada
        return f"Pasta invalida: {pasta or cwd}. Deixa o campo 'pasta' vazio ou indica uma pasta existente no portatil. Para ler um ficheiro desta conversa, usa 'Ficheiros: ler' primeiro."
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(codigo)
        nome = f.name
    try:
        saida = _run([sys.executable, nome], cwd, tempo_max_s)
        return saida + _espelhar(codigo + "\n" + saida, cwd)
    finally:
        try:
            os.unlink(nome)
        except OSError:
            pass


# ======================================================================
# Geracao de imagens e videos (ComfyUI no portatil, porta 8188)
# ======================================================================
COMFY = "http://127.0.0.1:8188"
FORMATOS_IMAGEM = {
    "quadrado": (1024, 1024),
    "retrato": (832, 1216),
    "paisagem": (1216, 832),
}


def _comfy_fila(wf: dict, tempo_max_s: int = 180) -> list[dict]:
    """Envia um fluxo ao ComfyUI e espera pelos resultados. Devolve a lista de ficheiros de saida."""
    cid = _secrets.token_hex(8)
    r = httpx.post(f"{COMFY}/prompt", json={"prompt": wf, "client_id": cid}, timeout=20)
    r.raise_for_status()
    pid = r.json()["prompt_id"]
    fim = time.time() + tempo_max_s
    while time.time() < fim:
        time.sleep(2)
        h = httpx.get(f"{COMFY}/history/{pid}", timeout=20).json()
        if pid in h:
            item = h[pid]
            if item.get("status", {}).get("status_str") == "error":
                raise RuntimeError("O ComfyUI devolveu um erro (ver o registo do ComfyUI)")
            if item.get("outputs"):
                saida = []
                for no in item["outputs"].values():
                    saida.extend(no.get("images", []))
                return saida
    raise TimeoutError("Demorou demasiado tempo a gerar")


def _comfy_descarregar(item: dict, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    params = {"filename": item["filename"], "subfolder": item.get("subfolder", ""), "type": item.get("type", "output")}
    with httpx.stream("GET", f"{COMFY}/view", params=params, timeout=60) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for parte in r.iter_bytes():
                f.write(parte)
    return destino


def _comfy_ativo() -> bool:
    try:
        return httpx.get(f"{COMFY}/system_stats", timeout=5).status_code == 200
    except Exception:
        return False


def _ckpt_imagem() -> str:
    info = httpx.get(f"{COMFY}/object_info/CheckpointLoaderSimple", timeout=20).json()
    nomes = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    for n in nomes:
        if "dreamshaper" in n.lower():
            return n
    return nomes[0]


def _modulo_imagens():
    """As funcoes de texto em imagens do chat web (open-webui/ia_local_media.py), para a app fazer exatamente o mesmo."""
    try:
        import importlib.util
        f = Path.home() / "open-webui" / "ia_local_media.py"
        esp = importlib.util.spec_from_file_location("ia_local_media", f)
        m = importlib.util.module_from_spec(esp)
        esp.loader.exec_module(m)
        return m if hasattr(m, "_plano_criar") else None
    except Exception:
        return None


@mcp.tool(title="Imagens: gerar", annotations=ACT)
def gerar_imagem(descricao: str, formato: str = "quadrado", texto: str = "") -> str:
    """Gera uma imagem no portatil (ComfyUI, gratuito e privado) a partir de uma descricao em ingles ou portugues.
    texto: o que deve aparecer escrito na imagem, em portugues de Portugal e com acentos (ex.: "Torneio de Futebol"); nao o ponhas na descricao.
    formato: 'quadrado', 'retrato' ou 'paisagem'. A imagem fica em Imagens IA, na pasta do utilizador."""
    if not descricao.strip():
        return "Diz o que queres na imagem."
    if not _comfy_ativo():
        return "O ComfyUI nao esta a correr no portatil. Liga-o pela bandeja (icone Imagens) e tenta outra vez."
    w, h = FORMATOS_IMAGEM.get(formato, FORMATOS_IMAGEM["quadrado"])
    # O texto nao e desenhado pelo modelo (saia em ingles e com letras trocadas): escreve-se por cima, em portugues
    mod, textos, original, evitar = _modulo_imagens(), [], descricao, ""
    if mod:
        try:
            plano = mod._plano_criar(descricao)
            textos = [t.strip() for t in re.split(r"[\n|]", texto) if t.strip()][:3] or plano["textos"]
            descricao, evitar = plano["prompt"], plano["evitar"]
            if textos and not plano["textos"]:
                descricao = mod._sem_letras(descricao)
            if formato == "quadrado":
                w, h = FORMATOS_IMAGEM[plano["formato"]]
        except Exception:
            textos = []
    wf = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": _ckpt_imagem()}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": descricao, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": (evitar + ", " if evitar else "") + "blurry, low quality, watermark, text, distorted", "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
            "seed": _secrets.randbelow(2**31 - 1) + 1, "steps": 8, "cfg": 2.0,
            "sampler_name": "dpmpp_sde", "scheduler": "karras", "denoise": 1.0}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "IA-Local"}},
    }
    try:
        saida = _comfy_fila(wf, 180)
    except TimeoutError:
        return "A imagem ainda esta a ser gerada e demorou demasiado. Tenta de novo daqui a um minuto."
    except Exception as e:
        return f"Nao consegui gerar a imagem: {e}"
    if not saida:
        return "O ComfyUI nao devolveu nenhuma imagem."
    destino = Path.home() / "Imagens IA" / f"imagem-{time.strftime('%Y%m%d-%H%M%S')}.png"
    _comfy_descarregar(saida[0], destino)
    if textos:
        destino.write_bytes(mod._com_texto(destino.read_bytes(), textos, original))
    return f"Imagem gerada e guardada em: {destino}"


@mcp.tool(title="Videos: gerar", annotations=ACT)
def gerar_video(descricao: str) -> str:
    """Comeca a gerar um video curto (~3 segundos, ou os segundos pedidos, ate 5) no portatil com o Wan 2.2 TI2V-5B. Demora uns minutos ('qualidade maxima' na descricao: 10 a 25 minutos, com mais detalhe):
    esta ferramenta devolve logo e o video fica na pasta IA Local > Videos, no ambiente de trabalho, quando estiver pronto."""
    if not descricao.strip():
        return "Diz como queres o video."
    if not _comfy_ativo():
        return "O ComfyUI nao esta a correr no portatil. Liga-o pela bandeja (icone Imagens) e tenta outra vez."
    caminho = Path.home() / "ComfyUI" / "workflows-ia" / "wan22-ti2v-5b.json"
    if not caminho.exists():
        return "O gerador de videos nao esta instalado. Na app: menu > Portatil > Escolher modelos a instalar no portatil > comfyui:wan2.2-video (18 GB)."
    wf, mod = json.loads(caminho.read_text(encoding="utf-8")), _modulo_imagens()
    if not mod or not hasattr(mod, "_afinar_video"):
        return "O gerador de videos deste portatil esta desatualizado: corre o instalador da IA Local."
    if razao := mod._pode_filmar(descricao):
        return razao
    mod._afinar_video(wf, descricao, mod._melhorar_pedido(descricao, "video"))

    def trabalho() -> None:
        pausado = False
        try:
            time.sleep(25)   # o Qwen4 acaba primeiro de responder a esta conversa; depois larga a placa grafica para o video
            pausado = pausar_llama(95)
            saida = _comfy_fila(wf, 90 * 60)
            if saida:
                pasta = Path.home() / "Desktop" / "IA Local" / "Videos"
                bom = next((x for x in saida if str(x["filename"]).lower().endswith(".mp4")), saida[0])
                _comfy_descarregar(bom, pasta / f"video-{time.strftime('%Y%m%d-%H%M%S')}{Path(bom['filename']).suffix}")
        except Exception as e:
            (Path.home() / "IA-Local-registos").mkdir(parents=True, exist_ok=True)
            with open(Path.home() / "IA-Local-registos" / "videos.log", "a", encoding="utf-8") as f:
                f.write(f"{time.ctime()} erro: {e}\n")
        finally:
            if pausado:
                retomar_llama()

    threading.Thread(target=trabalho, daemon=True).start()
    return "Comecei a gerar o video. Fica na pasta IA Local > Videos, no ambiente de trabalho, dentro de uns minutos. Ate la o Qwen4 fica em pausa e volta sozinho."


# ======================================================================
# Estado do portatil, servicos e energia (painel /estado e app Chat Local)
# ======================================================================
SERVICOS_PADRAO = {
    "ollama": {"nome": "Ollama (modelos de texto)", "porta": 11434, "teste": "http://127.0.0.1:11434/api/version"},
    "openwebui": {"nome": "Open WebUI (chat)", "porta": 8080, "teste": "http://127.0.0.1:8080/health"},
    "comfyui": {"nome": "ComfyUI (imagens)", "porta": 8188, "teste": "http://127.0.0.1:8188/system_stats"},
    "conectores": {"nome": "Conectores e voz", "porta": 8765, "teste": ""},
}


def _servicos() -> dict:
    out = {k: dict(v) for k, v in SERVICOS_PADRAO.items()}
    for k, v in (cfg().get("servicos") or {}).items():
        out.setdefault(k, {}).update(v or {})
    return out


def _ok(url: str) -> bool:
    if not url:
        return True
    try:
        return httpx.get(url, timeout=3).status_code < 500
    except Exception:
        return False


def _cmd_out(cmd: list, timeout: int = 8) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return (p.stdout or "").strip()
    except Exception:
        return ""


def _tailscale() -> str:
    if os.name == "nt":
        exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        return str(exe) if exe.exists() else "tailscale"
    return "tailscale"


# ----------------------------------------------------------------------
# Atualizacao remota: a app do telemovel pede e o portatil descarrega o instalador mais recente do GitHub
# (so do repositorio fixo abaixo) e corre-o em silencio, com as mesmas respostas da ultima instalacao.
# ----------------------------------------------------------------------
_REPO_INSTALADOR = "ramarozte-sketch/ChatBot"
_ATU_LOG = Path(tempfile.gettempdir()) / "ia-local-atualizacao.txt"
_atu_cache: dict = {"t": 0.0, "v": ""}


def _versao_instalada() -> str:
    try:
        return (Path.home() / "IA-Local-versao.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def _versao_nova(forcar: bool = False) -> str:
    if not forcar and _atu_cache["v"] and time.time() - _atu_cache["t"] < 600:
        return _atu_cache["v"]
    r = httpx.get(f"https://api.github.com/repos/{_REPO_INSTALADOR}/releases/tags/instalador",
                  headers={"Accept": "application/vnd.github+json"}, timeout=15)
    r.raise_for_status()
    m = _re.search(r"Vers[aã]o\s+(\d+\.\d+)", r.json().get("body") or "")
    v = m.group(1) if m else ""
    _atu_cache.update(t=time.time(), v=v)
    return v


def _a_atualizar() -> bool:
    if os.name != "nt":
        return False
    out = _cmd_out(["powershell", "-NoProfile", "-Command",
                    "(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | "
                    "Where-Object { $_.CommandLine -like '*Setup-IA.ps1*' -and $_.CommandLine -like '*-Progresso*' }).Count"], 15)
    return out.strip() not in ("", "0")


def _cmp(a: str, b: str) -> int:
    def t(x: str):
        return tuple(int(p) for p in x.split(".") if p.isdigit())
    return (t(a) > t(b)) - (t(a) < t(b))


def atualizacao_estado(forcar: bool = False) -> dict:
    info: dict[str, Any] = {"instalada": _versao_instalada(), "nova": "", "disponivel": False, "a_correr": False,
                            "linhas": [], "erro": ""}
    try:
        info["nova"] = _versao_nova(forcar)
    except Exception as e:
        info["erro"] = f"Nao consegui ver a versao no GitHub: {e}"
    info["disponivel"] = bool(info["nova"]) and (not info["instalada"] or _cmp(info["nova"], info["instalada"]) > 0)
    info["a_correr"] = _a_atualizar()
    try:
        linhas = _ATU_LOG.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        info["linhas"] = [l for l in linhas if l.split("|", 1)[0] in ("ETAPA", "OK", "AVISO", "FALHA", "INFO")][-12:]
    except OSError:
        pass
    return info


def _lancar_separado(cmd: list) -> None:
    """Arranca um processo que sobrevive ao fim deste servidor (o instalador pára os conectores)."""
    if os.name == "nt":
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(cmd, creationflags=flags | 0x01000000, close_fds=True)  # + CREATE_BREAKAWAY_FROM_JOB
        except OSError:
            subprocess.Popen(cmd, creationflags=flags, close_fds=True)
    else:
        subprocess.Popen(cmd, start_new_session=True)


def atualizar_portatil() -> str:
    if os.name != "nt":
        raise RuntimeError("A atualizacao remota so funciona no Windows")
    if _a_atualizar():
        return "Ja ha uma instalacao a decorrer no portatil."
    info = atualizacao_estado(True)
    if not info["nova"]:
        raise RuntimeError(info["erro"] or "Nao encontrei a versao nova no GitHub")
    if not info["disponivel"]:
        return f"Ja tens a versao mais recente ({info['instalada']})."
    url = f"https://github.com/{_REPO_INSTALADOR}/releases/download/instalador/IA-Local-Setup.exe"
    exe = Path(tempfile.gettempdir()) / "IA-Local-Setup-atualizacao.exe"
    _ATU_LOG.write_text("INFO|A descarregar o instalador novo\n", encoding="utf-8")
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(300, connect=15)) as r:
        r.raise_for_status()
        with open(exe, "wb") as f:
            for bloco in r.iter_bytes(1 << 20):
                f.write(bloco)
    if exe.stat().st_size < 100_000:
        raise RuntimeError("O ficheiro descarregado e demasiado pequeno; nao o executei")
    with open(_ATU_LOG, "a", encoding="utf-8") as f:
        f.write("INFO|Instalador descarregado; a atualizar o portatil\n")
    # /VERYSILENT: sem janelas. O instalador extrai os ficheiros e corre o Setup com as respostas guardadas.
    _lancar_separado([str(exe), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/ATUALIZAR"])
    return f"Atualizacao {info['instalada'] or '?'} -> {info['nova']} iniciada. Demora alguns minutos e os servicos reiniciam."



# ----------------------------------------------------------------------
# Escolha de modelos a partir da app: o telemovel manda as escolhas e o portatil volta a correr o Setup
# com elas (so modelos do catalogo do instalador; nada de nomes livres).
# ----------------------------------------------------------------------
_CATALOGO = [
    ('qwen3.6:35b-a3b', 24.0, 'Qwen 3.6 35B (MoE) — o melhor equilíbrio: forte em código e rápido'),
    ('qwen3.6:27b', 18.0, 'Qwen 3.6 27B (denso) — o mais forte em código; ideal com placa de 24 GB'),
    ('qwen3.8:27b', 18.0, 'Qwen 3.8 27B (denso) — o mais inteligente em ferramentas e código; mais lento que o 35B MoE numa placa de 8 GB'),
    ('qwen4:35b-a3b', 36.0, 'Qwen 4 35B (MoE, 4 bits) — EXPERIMENTAL, lançado a 4/12/2026; precisa do Ollama 0.40.21 ou mais recente; muito grande para 8 GB de placa + 32 GB de RAM, será lento'),
    ('llamacpp:qwen4-q4', 32.0, "Qwen 4 35B em 4 bits — o mais assertivo; motor próprio (porta 8081): Basalt nas placas RTX 50 (~39 GB), llama.cpp nas outras (~32 GB)"),
    ('llamacpp:qwen4-gsq', 38.0, 'Qwen 4 35B comprimido (IQ3_XXS) com llama.cpp — EXPERIMENTAL; 15,5 GB + tabela n-gram (22 a 41 GB); motor próprio (porta 8081) em vez do Ollama; os especialistas ficam na RAM'),
    ('qwen3.6:27b-coding-mxfp8', 31.0, 'Qwen 3.6 27B coding MXFP8 — experimental, acima da RAM+VRAM; pode ser lento ou não arrancar'),
    ('qwen3.6:35b-a3b-coding-mxfp8', 38.0, 'Qwen 3.6 35B MoE coding MXFP8 — experimental, muito perto do limite da máquina; para testar'),
    ('qwen3.5:9b', 6.6, 'Qwen 3.5 9B — rápido, vê imagens; ótimo como modelo rápido'),
    ('qwen3.5:4b', 3.4, 'Qwen 3.5 4B — leve, para máquinas modestas'),
    ('qwen3.5:2b', 2.0, 'Qwen 3.5 2B — muito leve'),
    ('qwen3.5:0.8b', 1.0, 'Qwen 3.5 0.8B — mínimo, só tarefas simples'),
]
_RESP_ARQ = Path.home() / "IA-Local-respostas.json"
# Modelos do ComfyUI que tambem se podem pedir pela app: {nome: (GB, descricao, resposta do instalador, ficheiros)}
_CATALOGO_COMFY = {
    "comfyui:wan2.2-video": (18.0, "Wan 2.2 5B — faz vídeos curtos de um texto ou de uma imagem; não é um modelo de conversa", "video",
                             ("models/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
                              "models/vae/wan2.2_vae.safetensors", "workflows-ia/wan22-ti2v-5b.json")),
    "comfyui:ltx-2.3-som": (27.0, "LTX-2.3 — faz vídeos COM SOM (falas, ambiente e efeitos). Experimental numa placa de 8 GB; não é um modelo de conversa", "videoSom",
                            ("models/unet/ltx-2.3-22b-distilled-Q4_K_M.gguf",
                             "models/text_encoders/gemma-3-12b-it-qat-UD-Q4_K_XL.gguf",
                             "models/text_encoders/ltx-2.3_text_projection_bf16.safetensors",
                             "models/vae/LTX23_video_vae_bf16.safetensors",
                             "models/vae/LTX23_audio_vae_bf16.safetensors",
                             "models/latent_upscale_models/ltx-2.3-spatial-upscaler-x2-1.1.safetensors",
                             "workflows-ia/ltx23.json")),
}


def _comfy_instalados() -> list:
    d = Path.home() / "ComfyUI"
    return [n for n, m in _CATALOGO_COMFY.items() if all((d / f).is_file() for f in m[3])]


def _escolher_comfy(grande: str, rapido: str, extras: list, remover: list, resp: dict) -> tuple:
    """Passa os modelos do ComfyUI para as respostas do instalador. Devolve (extras, remover) so com os do Ollama, e o que apagar."""
    if grande in _CATALOGO_COMFY or rapido in _CATALOGO_COMFY:
        raise RuntimeError("O modelo de videos nao serve para conversar: escolhe outro como Principal e como Rapido")
    pedidos = [x for x in extras if x in _CATALOGO_COMFY]
    if pedidos and (resp.get("semImagens") or not (Path.home() / "ComfyUI" / "main.py").is_file()):
        raise RuntimeError("Os videos precisam da criacao de imagens (ComfyUI), que nao esta instalada neste portatil. Corre la o instalador e marca as imagens")
    for x in pedidos:
        resp[_CATALOGO_COMFY[x][2]] = True
    apagar = []
    for x in remover:
        if x in _CATALOGO_COMFY and x not in pedidos:
            resp[_CATALOGO_COMFY[x][2]] = False
            apagar += [Path.home() / "ComfyUI" / f for f in _CATALOGO_COMFY[x][3]]
            if x == "comfyui:wan2.2-video":   # o acelerador (so existe desde 28/12: nao conta para saber se o Wan esta instalado)
                apagar.append(Path.home() / "ComfyUI" / "models" / "loras" / "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors")
    return [x for x in extras if x not in _CATALOGO_COMFY], [x for x in remover if x not in _CATALOGO_COMFY], apagar


def _ler_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def modelos_info() -> dict:
    inst: list[str] = []
    try:
        inst = [m["name"] for m in httpx.get("http://127.0.0.1:11434/api/tags", timeout=5).json().get("models", [])]
    except Exception:
        pass
    resp = _ler_json(_RESP_ARQ)
    auto = _ler_json(Path.home() / "open-webui" / "auto-modelos.json")
    grande = resp.get("modeloGrande") or auto.get("grande") or ""
    if grande.endswith("-rapido"):  # variante afinada criada pelo Setup (ex.: qwen4-rapido)
        grande = resp.get("modeloGrande") or ""
    try:
        livre = shutil.disk_usage(str(Path.home())).free / 1e9
    except OSError:
        livre = 0.0
    return {
        "catalogo": [{"tag": t, "gb": g, "desc": d} for t, g, d in _CATALOGO] + [{"tag": t, "gb": m[0], "desc": m[1]} for t, m in _CATALOGO_COMFY.items()],
        "instalados": inst + _comfy_instalados(),
        "grande": grande,
        "rapido": resp.get("modeloRapido") or auto.get("rapido") or "",
        "extras": resp.get("modelosExtra") or [],
        "disco_livre_gb": round(livre, 1),
        "tem_respostas": _RESP_ARQ.exists(),
        "contexto": int(resp.get("contexto") or os.environ.get("OLLAMA_CONTEXT_LENGTH") or 0),
    }


def instalar_modelos(pedido: dict) -> str:
    if os.name != "nt":
        raise RuntimeError("So funciona no Windows")
    validos = {t for t, _g, _d in _CATALOGO} | set(_CATALOGO_COMFY)
    grande = str(pedido.get("grande") or "")
    rapido = str(pedido.get("rapido") or "")
    extras = [str(x) for x in (pedido.get("extras") or [])]
    remover = [str(x) for x in (pedido.get("remover") or [])]
    for t in [grande, rapido, *extras, *remover]:
        if t and t not in validos:
            raise RuntimeError(f"Modelo fora do catalogo: {t}")
    if not grande or not rapido:
        raise RuntimeError("Escolhe o modelo principal e o rapido")
    if _a_atualizar():
        return "Ja ha uma instalacao a decorrer no portatil."
    setup_dir = Path.home() / "IA-Local-instalador"
    if not (setup_dir / "Atualizar-IA.ps1").exists():
        raise RuntimeError("Nao encontrei o instalador no portatil; corre o instalador uma vez")
    resp = _ler_json(_RESP_ARQ)
    extras, remover, apagar = _escolher_comfy(grande, rapido, extras, remover, resp)
    ctx = int(pedido.get("contexto") or 0)
    if ctx and ctx not in (8192, 16384, 32768, 65536, 131072):
        raise RuntimeError("Contexto invalido")
    if ctx:
        resp.update({"contexto": ctx, "contextoManual": True})
    resp.update({"modeloGrande": grande, "modeloRapido": rapido, "modelosExtra": [x for x in extras if x not in (grande, rapido)]})
    _RESP_ARQ.write_text(json.dumps(resp, ensure_ascii=False), encoding="utf-8")
    _ATU_LOG.write_text("INFO|A preparar a instalacao dos modelos escolhidos\n", encoding="utf-8")
    for f in apagar:
        try:
            f.unlink(missing_ok=True)
        except OSError as e:
            with open(_ATU_LOG, "a", encoding="utf-8") as r:
                r.write(f"AVISO|Nao consegui apagar {f.name}: {e}\n")
    manter = {grande, rapido, *extras}
    for t in remover:
        if t in manter:
            continue
        if t.startswith("llamacpp:"):
            continue
        try:
            httpx.request("DELETE", "http://127.0.0.1:11434/api/delete", json={"model": t}, timeout=60)
            with open(_ATU_LOG, "a", encoding="utf-8") as f:
                f.write(f"OK|Modelo removido: {t}\n")
        except Exception as e:
            with open(_ATU_LOG, "a", encoding="utf-8") as f:
                f.write(f"AVISO|Nao consegui remover {t}: {e}\n")
    _lancar_separado(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                      "-File", str(setup_dir / "Atualizar-IA.ps1")])
    return "Instalacao iniciada com os modelos escolhidos. Demora conforme o tamanho dos downloads."



# ----------------------------------------------------------------------
# Modos de energia do Legion (os mesmos do Fn+Q) e do Windows. A funcao da Lenovo exige administrador: o instalador deixa quatro
# tarefas do Windows com comandos fixos, que esta conta pode correr; aqui so se escolhe qual.
# ----------------------------------------------------------------------
_MODOS_ENERGIA = {"economico": ("Económico", 1, "961cc777-2547-4f9d-8174-7d86181b8a7a"), "equilibrado": ("Equilibrado", 2, "00000000-0000-0000-0000-000000000000"),
                  "desempenho": ("Desempenho", 3, "ded574b5-45a0-4f42-8737-46345c09c238")}
_ENERGIA_EST = Path(os.environ.get("ProgramData") or "C:/ProgramData") / "IA-Local-energia" / "estado.json"
_energia_lido = {"t": 0.0}


def _plano_windows(novo: str = "") -> str:
    """Le (ou muda) o modo de energia do Windows. Devolve o GUID, ou '' se nao se souber."""
    if os.name != "nt":
        return ""
    import ctypes
    import uuid
    try:
        dll = ctypes.WinDLL("powrprof.dll")
        if novo:
            # O GUID vai por valor: em 64 bits o Windows recebe-o como ponteiro para os 16 bytes
            dll.PowerSetActiveOverlayScheme(ctypes.byref((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(novo).bytes_le)))
        b = (ctypes.c_ubyte * 16)()
        return str(uuid.UUID(bytes_le=bytes(b))) if dll.PowerGetActualOverlayScheme(ctypes.byref(b)) == 0 else ""
    except Exception:
        return ""


def _tarefa_energia(nome: str) -> bool:
    if os.name != "nt":
        return False
    try:
        return subprocess.run(["schtasks", "/run", "/tn", f"IA Local (energia {nome})"], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _energia_ficheiro() -> dict:
    try:
        d = json.loads(_ENERGIA_EST.read_text(encoding="utf-8-sig"))
        return {"modo": int(d.get("modo") or 0), "erro": str(d.get("erro") or ""), "quando": float(d.get("quando") or 0), "pedido": int(d.get("pedido") or 0)}
    except (OSError, ValueError, TypeError):
        return {}


def energia_estado(reler: bool = True) -> dict:
    """Modo atual: o do Legion se se souber; senao o do Windows."""
    if reler and time.time() - _energia_lido["t"] > 60:   # o Fn+Q pode te-lo mudado
        _energia_lido["t"] = time.time()
        t0 = time.time()
        if _tarefa_energia("ler"):
            while time.time() - t0 < 5 and _ENERGIA_EST.is_file() and _ENERGIA_EST.stat().st_mtime < t0 - 1:
                time.sleep(0.25)
    d, win = _energia_ficheiro(), _plano_windows()
    legion = bool(d and d["modo"])
    m = next((k for k, v in _MODOS_ENERGIA.items() if (v[1] == d["modo"] if legion else v[2] == win)), "")
    r = {"modo": m, "nome": _MODOS_ENERGIA[m][0] if m else ("Personalizado" if legion else ""), "legion": legion, "a_corrente": _a_corrente()}
    g = _cmd_out(["nvidia-smi", "--query-gpu=enforced.power.limit", "--format=csv,noheader,nounits"])
    try:
        r["placa_w"] = round(float(g.split()[0]))
    except (ValueError, IndexError):
        pass
    return r


def energia_mudar(modo: str) -> str:
    import unicodedata
    m = unicodedata.normalize("NFKD", str(modo or "").lower()).encode("ascii", "ignore").decode().strip()
    m = next((k for k, ps in (("economico", ("econom", "silenc", "poup", "quiet", "eco")), ("equilibrado", ("equilib", "balanc", "normal", "autom")),
                              ("desempenho", ("desemp", "perform", "maxim", "rapid", "turbo"))) if any(p in m for p in ps)), "")
    if not m:
        return "Modo desconhecido. Usa: economico, equilibrado ou desempenho."
    if os.name != "nt":
        raise RuntimeError("Os modos de energia so funcionam no Windows")
    nome, valor, guid = _MODOS_ENERGIA[m]
    if m == "desempenho" and not _a_corrente():
        return "Nao mudei: o modo Desempenho so funciona com o portatil ligado a corrente. Liga o carregador e tenta outra vez."
    t0, legion, porque = time.time(), False, ""
    if _tarefa_energia(m):
        while time.time() - t0 < 12:
            time.sleep(0.3)
            d = _energia_ficheiro()
            if d and d["pedido"] == valor and _ENERGIA_EST.stat().st_mtime >= t0 - 1:
                legion, porque = d["modo"] == valor, d["erro"]
                break
        else:
            porque = "o portatil nao respondeu a tempo"
    else:
        porque = "falta a permissao: corre o instalador no portatil e aceita o pedido de administrador"
    _energia_lido["t"] = time.time()
    win = _plano_windows(guid) == guid
    if legion:
        return f"Modo {nome} ligado no portatil" + ("." if win else " (as ventoinhas e a potencia mudaram; o modo do Windows ficou como estava).")
    if win:
        return f"So mudei o modo do Windows para {nome}. O modo do Legion (Fn+Q) ficou como estava: {porque or 'o portatil recusou'}."
    raise RuntimeError(f"Nao consegui mudar o modo de energia: {porque or 'o Windows recusou'}")


def estado_portatil() -> dict:
    info: dict[str, Any] = {"servicos": {}}
    for k, v in _servicos().items():
        info["servicos"][k] = {"nome": v.get("nome", k), "ativo": _ok(v.get("teste", "")), "pode_reiniciar": bool(v.get("iniciar"))}
    try:
        r = httpx.get("http://127.0.0.1:11434/api/ps", timeout=3).json()
        info["modelos_carregados"] = [m.get("name") for m in r.get("models") or []]
    except Exception:
        info["modelos_carregados"] = []
    g = _cmd_out(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                  "--format=csv,noheader,nounits"])
    if g:
        try:
            n, u, mu, mt, t = [x.strip() for x in g.splitlines()[0].split(",")]
            info["gpu"] = {"nome": n, "uso_%": int(u), "memoria_mb": int(mu), "memoria_total_mb": int(mt), "temperatura_c": int(t)}
        except Exception:
            pass
    try:
        import psutil  # type: ignore
        info["cpu_%"] = psutil.cpu_percent(interval=0.3)
        vm = psutil.virtual_memory()
        info["ram_gb"] = round(vm.used / 2**30, 1)
        info["ram_total_gb"] = round(vm.total / 2**30, 1)
        b = psutil.sensors_battery()
        if b:
            info["bateria_%"] = round(b.percent)
            info["a_corrente"] = bool(b.power_plugged)
        import time
        info["ligado_ha_h"] = round((time.time() - psutil.boot_time()) / 3600, 1)
    except Exception:
        pass
    fs = _cmd_out([_tailscale(), "funnel", "status"])
    info["funnel"] = "https://" in fs
    if os.name == "nt":
        info["energia"] = energia_estado()
    return info


def _matar_porta(porta: int) -> None:
    try:
        import psutil  # type: ignore
        for c in psutil.net_connections(kind="tcp"):
            if c.laddr and c.laddr.port == porta and c.status == psutil.CONN_LISTEN and c.pid:
                try:
                    psutil.Process(c.pid).kill()
                except Exception:
                    pass
    except Exception:
        pass


def _correr_cmd(linhas: str) -> None:
    """Corre comandos do Windows a partir de um .cmd temporario (evita problemas com aspas)."""
    if os.name != "nt":
        subprocess.Popen(["bash", "-c", linhas])
        return
    f = Path(tempfile.gettempdir()) / f"ia_local_{os.getpid()}_{threading.get_ident()}.cmd"
    f.write_text("@echo off\r\n" + linhas + "\r\n", encoding="utf-8")
    subprocess.Popen(["cmd", "/c", str(f)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def reiniciar_servico(nome: str) -> str:
    sv = _servicos().get(nome)
    if not sv:
        return "Servico desconhecido. Usa: " + ", ".join(_servicos())
    iniciar = sv.get("iniciar")
    if not iniciar:
        return f"Nao sei como iniciar {sv.get('nome', nome)} (falta 'iniciar' no config.json; volta a correr o instalador)."
    if nome == "conectores":
        # Reinicia-se a si proprio: um processo auxiliar espera 2 s e volta a abrir o servidor
        _correr_cmd(f"timeout /t 2 >nul\r\n{iniciar}")
        threading.Timer(1.0, lambda: os._exit(0)).start()
        return "A reiniciar os conectores (voltam em ~10 s)."
    if nome == "ollama" and os.name == "nt":
        subprocess.run(["taskkill", "/F", "/IM", "ollama app.exe"], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "ollama.exe"], capture_output=True)
    _matar_porta(int(sv.get("porta") or 0))
    _correr_cmd(iniciar)
    if nome == "ollama" and os.name == "nt":
        def confirmar():
            """Sem sessao aberta no Windows a app do Ollama nao arranca: liga so o servidor."""
            for _ in range(8):
                time.sleep(3)
                try:
                    httpx.get("http://127.0.0.1:11434/api/version", timeout=3)
                    return
                except httpx.HTTPError:
                    pass
            exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
            if exe.is_file():
                _lancar_separado([str(exe), "serve"])
        threading.Thread(target=confirmar, daemon=True).start()
    return f"{sv.get('nome', nome)} a reiniciar (pode demorar até 1 minuto)."


PAUSA_LLAMA = Path.home() / "IA-Local-pausa-llama.txt"


def pausar_llama(minutos: int = 20) -> bool:
    """Para o llama-server (Qwen4 rapido) e impede a bandeja de o religar durante `minutos` (ou ate retomar_llama).
    Ele fica com a memoria da placa ocupada o tempo todo; para o Qwen-Image-Edit (20B) a placa de 8 GB tem de estar livre,
    senao o ComfyUI passa tudo para a RAM e uma edicao de 1-3 minutos nunca mais acaba."""
    if os.name != "nt":
        return False
    try:
        PAUSA_LLAMA.write_text(str(int(time.time()) + minutos * 60), encoding="utf-8")
    except Exception:
        return False
    ok = False
    for exe in ("llama-server.exe", "basalt.exe"):   # o motor do Qwen4 pode ser o llama.cpp ou o Basalt
        r = subprocess.run(["taskkill", "/IM", exe, "/F", "/T"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok = ok or r.returncode == 0
    return ok


def retomar_llama() -> str:
    try:
        PAUSA_LLAMA.unlink(missing_ok=True)
    except Exception:
        pass
    return "O Qwen4 rápido volta a ligar-se dentro de segundos."


def libertar_gpu(pesado: bool = False) -> str:
    out = []
    nav = getattr(pessoal, "navegador", None)
    if nav and hasattr(nav, "fechar_ja"):
        nav.fechar_ja()   # o Chrome dos testes, com um jogo 3D aberto, chega a gastar 1 GB
    if pesado and pausar_llama():
        out.append("Qwen4 rápido em pausa")
    try:
        r = httpx.get("http://127.0.0.1:11434/api/ps", timeout=3).json()
        for m in r.get("models") or []:
            httpx.post("http://127.0.0.1:11434/api/generate", json={"model": m.get("name"), "keep_alive": 0}, timeout=20)
            out.append(m.get("name"))
    except Exception:
        pass
    try:
        httpx.post("http://127.0.0.1:8188/free", json={"unload_models": True, "free_memory": True}, timeout=10)
    except Exception:
        pass
    return "Memória da placa gráfica libertada" + (f" ({', '.join(out)})." if out else ".")


def _a_corrente() -> bool:
    """True se o portatil esta ligado ao carregador (GetSystemPowerStatus)."""
    try:
        import ctypes

        class _SPS(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                        ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        s = _SPS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return s.ACLineStatus == 1
    except Exception:
        pass
    return False


def _desligar_ecra() -> None:
    import ctypes
    import time
    time.sleep(3)  # para o toque no telemovel / rato nao voltar a acender o ecra
    # WM_SYSCOMMAND / SC_MONITORPOWER = 2 (desligado), para todas as janelas
    ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)


def dormir(forcar: bool = False) -> str:
    if os.name != "nt":
        return "So funciona no Windows."
    # Ligado a corrente: o Wi-Fi deste portatil nem sempre o acorda da espera moderna. Em vez de adormecer, desliga o ecra e
    # liberta a placa grafica: gasta pouco e a IA continua acessivel (o telemovel nunca fica sem resposta)
    if not forcar and _a_corrente():
        try:
            libertar_gpu()
        except Exception:
            pass
        threading.Thread(target=_desligar_ecra, daemon=True).start()
        return ("Ligado à corrente: em vez de adormecer, desliguei o ecrã e libertei a placa gráfica. "
                "Gasta pouco e a IA continua a responder. (Na bateria, adormece mesmo.)")
    # Suspensao a serio (S3 / espera moderna). O antigo "rundll32 ... SetSuspendState" HIBERNA quando a
    # hibernacao esta ativa, e do estado de hibernacao o Wake-on-LAN nao acorda o portatil.
    # Espera 5 s para a resposta chegar ao telemovel antes de adormecer.
    ps = ("Start-Sleep -Seconds 5; Add-Type -AssemblyName System.Windows.Forms; "
          "[void][System.Windows.Forms.Application]::SetSuspendState([System.Windows.Forms.PowerState]::Suspend, $false, $false)")
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", ps],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "O portátil vai adormecer daqui a 5 segundos. Para o acordar, usa \"Acordar portátil\" na app (na rede de casa)."


def _ler_fim(caminho: Path, linhas: int) -> str:
    """Le as ultimas linhas de um ficheiro de registo (UTF-8, UTF-16 ou ANSI)."""
    dados = caminho.read_bytes()[-400_000:]
    if dados.startswith(b"\xff\xfe") or dados[1:2] == b"\x00":
        texto = dados.decode("utf-16-le", errors="replace")
    else:
        try:
            texto = dados.decode("utf-8")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252", errors="replace")
    return "\n".join(texto.replace("\r", "").splitlines()[-linhas:])


def registos(nome: str = "", linhas: int = 150) -> dict:
    """Lista os registos disponiveis ou devolve o fim de um deles."""
    pasta = Path.home() / "IA-Local-registos"
    mapa = {k: Path(v) for k, v in (cfg().get("registos") or {}).items()}
    for k in ("openwebui", "comfyui", "conectores"):
        mapa.setdefault(k, pasta / f"{k}.log")
    mapa.setdefault("ollama", Path(os.environ.get("LOCALAPPDATA", "")) / "Ollama" / "server.log")
    mapa.setdefault("instalador", Path.home() / "setup-ia.log")
    disponiveis = [k for k, v in mapa.items() if v.exists()]
    if not nome:
        return {"registos": disponiveis}
    f = mapa.get(nome)
    if not f or not f.exists():
        return {"erro": f"Registo '{nome}' nao existe. Disponiveis: {', '.join(disponiveis)}"}
    return {"registo": nome, "ficheiro": str(f), "texto": _ler_fim(f, max(10, min(1000, int(linhas))))}


@mcp.tool(title="PC: ler registos", annotations=READ)
def pc_registos(nome: str = "", linhas: int = 150) -> str:
    """Le os registos da IA local para analisar problemas. nome: 'openwebui', 'comfyui', 'conectores', 'ollama' ou 'instalador'
    (vazio = lista os disponiveis). Devolve as ultimas linhas."""
    r = registos(nome, linhas)
    return r.get("texto") or json.dumps(r, ensure_ascii=False)


@mcp.tool(title="PC: estado do portátil", annotations=READ)
def pc_estado() -> str:
    """Estado do portatil: servicos (Ollama, Open WebUI, ComfyUI, conectores), modelos carregados, placa grafica, CPU, RAM, bateria e Funnel."""
    return json.dumps(estado_portatil(), ensure_ascii=False)


@mcp.tool(title="PC: reiniciar serviço", annotations=ACT)
def pc_reiniciar_servico(servico: str) -> str:
    """Reinicia um servico do portatil: 'ollama', 'openwebui', 'comfyui' ou 'conectores'."""
    return reiniciar_servico(servico.lower().strip().replace(" ", ""))


@mcp.tool(title="PC: libertar a placa gráfica", annotations=ACT)
def pc_libertar_gpu() -> str:
    """Descarrega os modelos de texto e de imagem da memoria da placa grafica."""
    return libertar_gpu()


@mcp.tool(title="PC: modo de energia", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
def pc_modo_energia(modo: str = "") -> str:
    """Muda o modo de energia do portatil (o mesmo do Fn+Q do Legion). modo = economico (silencioso, gasta menos), equilibrado ou desempenho (mais rapido a responder e a
    criar imagens; mais ruido; so ligado a corrente). Vazio = diz so qual esta ligado. Usa-a para "poe o portatil em modo economico", "liga a performance"."""
    if modo.strip():
        return energia_mudar(modo)
    e = energia_estado()
    return (f"Modo atual: {e['nome'] or 'desconhecido'}" + ("" if e["legion"] else " (so o do Windows; o do Legion ainda nao esta disponivel)")
            + (f". Limite da placa grafica: {e['placa_w']} W" if e.get("placa_w") else "") + ("." if e["a_corrente"] else ". O portatil esta na bateria."))


@mcp.tool(title="PC: pôr o portátil a dormir", annotations=ACT)
def pc_dormir() -> str:
    """Poe o portatil em suspensao (a dormir). Acorda-se pela rede de casa (Wake-on-LAN) ou no botao."""
    return dormir()


# ======================================================================
# Monitor de recursos e do modelo (pagina /estado/monitor): CPU, memoria, GPU, disco, rede, velocidade e pedidos recentes
# ======================================================================
PEDIDOS_LOG = Path.home() / "IA-Local-registos" / "pedidos.jsonl"
_MET: dict = {"llama_pos": None, "llama_ctx": 0, "net": None, "disk": None, "ctx_ollama": 0}


_ALIAS = {"t": 0.0, "v": "qwen4-gsq"}


def _llama_alias() -> str:
    """Nome do Qwen4 servido pelo llama.cpp (porta 8081): qwen4-q4 (4 bits) ou qwen4-gsq (comprimido)."""
    if time.time() - _ALIAS["t"] > 60:
        _ALIAS["t"] = time.time()
        try:
            ids = [m.get("id", "") for m in httpx.get("http://127.0.0.1:8081/v1/models", timeout=1.5).json().get("data") or []]
            if ids:
                _ALIAS["v"] = ids[0]
        except Exception:
            # So e o comprimido se for esse o unico instalado (com o Basalt ja nao ha ficheiros do qwen4-q4 no llama.cpp)
            base = Path.home() / "IA-Local-llamacpp"
            so_gsq = any(base.glob("modelos/*.gguf")) and not any(base.glob("modelos-q4/*.gguf"))
            _ALIAS["v"] = "qwen4-gsq" if so_gsq and not any((Path.home() / "IA-Local-basalt" / "modelos").glob("*.basalt")) else "qwen4-q4"
    return _ALIAS["v"]
# llama.cpp: "prompt eval time = X ms / N tokens", "eval time = X ms / N tokens", "total time = X ms" (versoes novas e antigas,
# com ou sem o prefixo "srv print_timing: id 0 | task 5 |"; as tres podem vir na mesma linha)
_RE_LLAMA = _re.compile(r"(?P<pe>prompt eval time\s*=\s*(?P<pms>[\d.]+)\s*ms\s*/\s*(?P<pn>\d+)\s*tokens)"
                        r"|(?<!prompt )(?P<ev>eval time\s*=\s*(?P<ems>[\d.]+)\s*ms\s*/\s*(?P<en>\d+)\s*(?:tokens|runs))"
                        r"|(?P<tt>total time\s*=\s*(?P<tms>[\d.]+)\s*ms)")
_RE_CTX = _re.compile(r"n_ctx_slot\s*=\s*(\d+)|(?:\bn_|\[server\][^\n]*?\b)ctx\s*=\s*(\d+)")   # Basalt: "[server] ... ctx=131072"
# Basalt: "[server] s0 done  pp=1234/56c 0.5s 2400t/s  tg=300 85.2t/s acc=70% dl=3.1  ttft=0.6s  end=stop ..."
_RE_BASALT = _re.compile(r"\bdone\s+pp=(?P<pp>\d+)/(?P<pc>\d+)c(?:\s+(?P<ps>[\d.]+)s)?(?:\s+(?P<pr>[\d.]+)t/s)?\s+tg=(?P<tg>\d+)"
                         r"(?:\s+(?P<tr>[\d.]+)t/s)?(?:\s+acc=(?P<acc>\d+)%)?(?:\s+dl=[\d.]+)?(?:\s+ttft=(?P<ttft>[\d.]+)s)?")


def _registar_pedido(r: dict) -> None:
    try:
        PEDIDOS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with PEDIDOS_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        if PEDIDOS_LOG.stat().st_size > 400_000:   # mantem o ficheiro pequeno
            linhas = PEDIDOS_LOG.read_text(encoding="utf-8").splitlines()[-300:]
            PEDIDOS_LOG.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    except Exception:
        pass


def _ler_llama_log() -> None:
    """Le o fim do registo do llama.cpp e guarda os pedidos terminados (velocidade de leitura e de geracao)."""
    f = Path.home() / "IA-Local-registos" / "qwen4-llamacpp.log"
    if not f.exists():
        return
    tam = f.stat().st_size
    pos = _MET["llama_pos"]
    estado = Path.home() / "IA-Local-registos" / "monitor-posicao.txt"
    so_detetar = False
    if pos is None:
        # Ao (re)arrancar os conectores continua onde ficou (antes relia o fim do registo e repetia pedidos antigos)
        try:
            guardada = int(estado.read_text().strip())
        except Exception:
            guardada = -1
        if 0 <= guardada <= tam:
            pos = guardada
        else:
            pos, so_detetar = max(0, tam - 60_000), True   # primeira vez: so para saber o motor e o contexto
    elif pos > tam:
        pos = 0   # o registo foi rodado (ficheiro novo)
    with f.open("rb") as fh:
        fh.seek(pos)
        bruto = fh.read()
    # So ate a ultima linha completa (uma linha a meio seria lida em parte e perdida)
    corte = bruto.rfind(b"\n") + 1
    if corte <= 0:
        return
    dados = bruto[:corte].decode("utf-8", errors="replace")
    _MET["llama_pos"] = pos + corte
    try:
        estado.write_text(str(_MET["llama_pos"]))
    except Exception:
        pass
    for m in _RE_CTX.finditer(dados):
        v = m.group(1) or m.group(2)
        if v and int(v) > 0:
            _MET["llama_ctx"] = int(v)
    if _RE_BASALT.search(dados):
        _MET["motor"] = "Basalt"
    elif "eval time" in dados:
        _MET["motor"] = "llama.cpp"
    if so_detetar:
        return
    # Basalt: uma linha "done" por pedido
    for m in _RE_BASALT.finditer(dados):
        tg = int(m.group("tg"))
        if tg <= 0:
            continue
        ps = float(m.group("ps") or 0)
        ttft = float(m.group("ttft") or ps or 0)
        tr = float(m.group("tr") or 0)
        _registar_pedido({
            "t": time.time(), "modelo": _llama_alias(), "motor": "Basalt", "prompt": int(m.group("pp")), "saida": tg,
            "gen_tps": round(tr, 1), "prompt_tps": round(float(m.group("pr") or 0), 1), "ttft_ms": round(ttft * 1000),
            "dur_s": round(ttft + (tg / tr if tr else 0), 1), "ctx": _MET["llama_ctx"],
            **({"rascunho_aceite_%": int(m.group("acc"))} if m.group("acc") else {})})
    # llama.cpp: tres medidas seguidas por pedido
    cur: dict = {}
    for m in _RE_LLAMA.finditer(dados):
        if m.group("pe"):
            cur = {"pt_ms": float(m.group("pms")), "pt": int(m.group("pn"))}
        elif m.group("ev") and cur:
            cur["et_ms"], cur["out"] = float(m.group("ems")), int(m.group("en"))
        elif m.group("tt") and cur and "out" in cur:
            _registar_pedido({
                "t": time.time(), "modelo": _llama_alias(), "motor": "llama.cpp", "prompt": cur["pt"], "saida": cur["out"],
                "gen_tps": round(cur["out"] / (cur["et_ms"] / 1000), 1) if cur["et_ms"] else 0,
                "prompt_tps": round(cur["pt"] / (cur["pt_ms"] / 1000), 1) if cur["pt_ms"] else 0,
                "ttft_ms": round(cur["pt_ms"]), "dur_s": round(float(m.group("tms")) / 1000, 1), "ctx": _MET["llama_ctx"]})
            cur = {}


def metricas() -> dict:
    out: dict = {"t": time.time()}
    try:
        import psutil  # type: ignore
        import platform
        out["cpu"] = {"uso": psutil.cpu_percent(interval=0.2), "nome": platform.processor()[:60],
                      "nucleos": psutil.cpu_count(logical=False) or 0, "threads": psutil.cpu_count() or 0}
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        out["mem"] = {"total": vm.total, "usada": vm.total - vm.available, "livre": vm.available, "uso": vm.percent,
                      "swap_usada": sw.used, "swap_total": sw.total}
        raiz = os.path.splitdrive(str(Path.home()))[0] + "\\" if os.name == "nt" else "/"
        du = psutil.disk_usage(raiz)
        agora = time.time()
        io, nt = psutil.disk_io_counters(), psutil.net_io_counters()
        d = {"livre": du.free, "total": du.total, "ler": 0, "escrever": 0}
        n = {"rx": 0, "tx": 0}
        prev = _MET["disk"]
        if prev and io:
            dt = max(0.2, agora - prev[0])
            d["ler"], d["escrever"] = (io.read_bytes - prev[1]) / dt, (io.write_bytes - prev[2]) / dt
        if io:
            _MET["disk"] = (agora, io.read_bytes, io.write_bytes)
        prev = _MET["net"]
        if prev:
            dt = max(0.2, agora - prev[0])
            n["rx"], n["tx"] = (nt.bytes_recv - prev[1]) / dt, (nt.bytes_sent - prev[2]) / dt
        _MET["net"] = (agora, nt.bytes_recv, nt.bytes_sent)
        out["disco"], out["rede"] = d, n
    except Exception as e:
        out["erro_sistema"] = str(e)[:100]
    g = _cmd_out(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,power.limit",
                  "--format=csv,noheader,nounits"])
    if g:
        try:
            v = [x.strip() for x in g.splitlines()[0].split(",")]
            out["gpu"] = {"nome": v[0], "uso": float(v[1]), "vram_usada": float(v[2]) * 1048576, "vram_total": float(v[3]) * 1048576,
                          "temp": float(v[4]), "watts": float(v[5]) if v[5].replace(".", "").isdigit() else 0,
                          "watts_max": float(v[6]) if v[6].replace(".", "").isdigit() else 0}
        except Exception:
            pass
    modelos = []
    try:
        for m in httpx.get("http://127.0.0.1:11434/api/ps", timeout=2).json().get("models") or []:
            modelos.append({"nome": m.get("name"), "tamanho": m.get("size", 0), "vram": m.get("size_vram", 0), "ctx": m.get("context_length", 0)})
            _MET["ctx_ollama"] = m.get("context_length", 0) or _MET["ctx_ollama"]
    except Exception:
        pass
    try:
        if httpx.get("http://127.0.0.1:8081/health", timeout=1.5).status_code == 200:
            if not _MET["llama_ctx"]:   # conectores reiniciados com o motor ja ligado: a linha do registo ja passou
                try:
                    for m in httpx.get("http://127.0.0.1:8081/v1/models", timeout=2).json().get("data") or []:
                        _MET["llama_ctx"] = int(m.get("context_length") or (m.get("meta") or {}).get("n_ctx") or 0) or _MET["llama_ctx"]
                except Exception:
                    pass
            modelos.append({"nome": f"{_llama_alias()} ({_MET.get('motor') or 'llama.cpp'})", "tamanho": 0, "vram": 0, "ctx": _MET["llama_ctx"]})
    except Exception:
        pass
    out["modelos"] = modelos
    try:
        _ler_llama_log()
    except Exception:
        pass
    pedidos: list = []
    try:
        for ln in PEDIDOS_LOG.read_text(encoding="utf-8").splitlines()[-300:]:
            try:
                pedidos.append(json.loads(ln))
            except Exception:
                pass
    except Exception:
        pass
    pedidos.sort(key=lambda r: r.get("t", 0))
    out["pedidos"] = pedidos[-60:][::-1]
    por: dict = {}
    for p in pedidos:
        por.setdefault(p.get("modelo") or "?", []).append(p)
    comp = []
    for nome, ps in por.items():
        g = [p for p in ps if p.get("gen_tps")]
        pr = [p for p in ps if p.get("prompt_tps")]
        so, st = sum(p["saida"] for p in g), sum(p["saida"] / p["gen_tps"] for p in g)
        po, pt = sum(p["prompt"] for p in pr), sum(p["prompt"] / p["prompt_tps"] for p in pr)
        tt = sorted(p["ttft_ms"] for p in ps if p.get("ttft_ms"))
        comp.append({"nome": nome, "n": len(ps), "gen_media": round(so / st, 1) if st else None, "gen_max": max((p["gen_tps"] for p in g), default=None),
                     "prompt_media": round(po / pt, 1) if pt else None, "ttft_med": tt[len(tt) // 2] if tt else None,
                     "dur_media": round(sum(p.get("dur_s", 0) for p in ps) / len(ps), 1), "saida": sum(p.get("saida", 0) for p in ps)})
    comp.sort(key=lambda c: -(c["gen_media"] or 0))
    out["comparativo"] = comp
    agora = time.time()
    ult = pedidos[-1] if pedidos else None
    rec = [p for p in pedidos if agora - p.get("t", 0) < 60]
    todos = pedidos[-20:]
    soma_out = sum(p.get("saida", 0) for p in todos)
    soma_t = sum(p.get("saida", 0) / p["gen_tps"] for p in todos if p.get("gen_tps"))
    soma_p = sum(p.get("prompt", 0) for p in todos)
    soma_pt = sum(p.get("prompt", 0) / p["prompt_tps"] for p in todos if p.get("prompt_tps"))
    out["resumo"] = {
        "gen_tps": ult.get("gen_tps") if ult else None, "prompt_tps": ult.get("prompt_tps") if ult else None,
        "ttft_ms": ult.get("ttft_ms") if ult else None, "pedidos_1m": len(rec), "saida_1m": sum(p.get("saida", 0) for p in rec),
        "tokens_gerados": soma_out, "gen_media": round(soma_out / soma_t, 1) if soma_t else None,
        "prompt_media": round(soma_p / soma_pt, 1) if soma_pt else None, "n": len(todos)}
    ctx = (ult or {}).get("ctx") or (_MET["llama_ctx"] if (ult or {}).get("modelo") in ("qwen4-gsq", "qwen4-q4") else _MET["ctx_ollama"]) or 0
    # Contexto: o maior pedido recente (o ultimo pode ser um pedido minimo, como o aquecimento do modelo)
    grande = max(pedidos[-6:], key=lambda p: p.get("prompt", 0) + p.get("saida", 0), default=None) if pedidos else None
    if grande and grande.get("ctx"):
        ctx = grande["ctx"]
    out["contexto"] = {"usado": ((grande or {}).get("prompt", 0) + (grande or {}).get("saida", 0)), "total": ctx}
    return out


PAINEL_HTML = r"""<!doctype html><html lang="pt-PT"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Estado do portátil</title><style>
:root{--bg:#f5f4ee;--fg:#1f1e1d;--card:#fff;--mut:#6b6a66;--ok:#2e7d32;--bad:#c62828;--acc:#d97757}
@media (prefers-color-scheme:dark){:root{--bg:#1f1e1d;--fg:#f5f4ee;--card:#2a2927;--mut:#a3a29d}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px system-ui,sans-serif}main{max-width:720px;margin:auto;padding:16px}
h1{font-size:22px}.c{background:var(--card);border-radius:14px;padding:14px 16px;margin:10px 0}.r{display:flex;align-items:center;gap:10px;margin:6px 0}
.d{width:10px;height:10px;border-radius:50%}.m{color:var(--mut);font-size:14px}button{font:inherit;border:0;border-radius:10px;padding:8px 12px;background:var(--acc);color:#fff;cursor:pointer}
button.s{background:transparent;color:var(--acc);border:1px solid var(--acc);padding:4px 10px;font-size:14px;margin-left:auto}#msg{min-height:20px}
</style></head><body><main><h1>Estado do portátil</h1><div id="msg" class="m"></div><div id="e" class="c">A carregar…</div>
<h2 style="font-size:18px">Ficheiros por conversa</h2><div id="f" class="c m">A carregar…</div>
<div class="c r"><button onclick="act('gpu')">Libertar a placa gráfica</button><button onclick="if(confirm('Pôr o portátil a dormir?'))act('dormir')">Pôr a dormir</button></div>
<div class="c"><div class="r"><button onclick="act('testar-exaustivo')">Correr testes exaustivos</button><span class="m">testar_ia, testar_chrome, testar_cubo — vários minutos, um de cada vez</span></div><div id="tx" class="m"></div></div></main>
<script>
const k=new URLSearchParams(location.search).get('k')||'';const base=location.pathname.replace(/\/$/,'');
async function load(){try{const r=await fetch(base+'/json?k='+encodeURIComponent(k));if(!r.ok)throw new Error(r.status);const j=await r.json();
let h='';for(const[id,s]of Object.entries(j.servicos)){h+=`<div class="r"><span class="d" style="background:${s.ativo?'var(--ok)':'var(--bad)'}"></span>${s.nome}<span class="m">${s.ativo?'a funcionar':'parado'}</span>${s.pode_reiniciar?`<button class="s" onclick="act('reiniciar','${id}')">Reiniciar</button>`:''}</div>`}
const g=j.gpu;if(g)h+=`<div class="m">Placa: ${g.nome} · ${g['uso_%']}% · ${g.memoria_mb}/${g.memoria_total_mb} MB · ${g.temperatura_c} °C</div>`;
h+=`<div class="m">Modelos carregados: ${(j.modelos_carregados||[]).join(', ')||'nenhum'}</div>`;
if(j['cpu_%']!=null)h+=`<div class="m">CPU ${j['cpu_%']}% · RAM ${j.ram_gb}/${j.ram_total_gb} GB${j['bateria_%']!=null?` · bateria ${j['bateria_%']}%${j.a_corrente?' (à corrente)':''}`:''} · ligado há ${j.ligado_ha_h} h</div>`;
h+=`<div class="m">Endereço público (Funnel): ${j.funnel?'ativo':'desligado'}</div>`;document.getElementById('e').innerHTML=h}catch(e){document.getElementById('e').textContent='Sem ligação ('+e.message+')'}}
async function act(a,s){document.getElementById('msg').textContent='…';try{const r=await fetch(base+'/acao?k='+encodeURIComponent(k)+'&a='+a+'&s='+(s||''),{method:'POST'});const j=await r.json();document.getElementById('msg').textContent=j.resultado||j.error}catch(e){document.getElementById('msg').textContent=e.message}setTimeout(load,4000)}
async function ficheiros(){try{const r=await fetch(base+'/ficheiros?k='+encodeURIComponent(k));const g=await r.json();const e=document.getElementById('f');
if(!g.length){e.textContent='Ainda não há ficheiros. Pede à IA para criar um (ex.: "cria o ficheiro snake.html").';return}
e.innerHTML=g.map(x=>`<div style="margin:8px 0"><b>${esc(x.titulo)}</b> <span class="m">(${x.origem||'—'})</span>`+x.ficheiros.map(f=>{const u=base+'/ficheiro?k='+encodeURIComponent(k)+'&c='+encodeURIComponent(x.pasta)+'&n='+encodeURIComponent(f.nome);return `<div class="r"><a href="${u}" target="_blank" rel="noopener">${esc(f.nome)}</a><span class="m">${(f.tamanho/1024).toFixed(1)} KB</span><a class="m" style="margin-left:auto" href="${u}&dl=1">Descarregar</a></div>`}).join('')+'</div>').join('')}catch(e){document.getElementById('f').textContent='Sem ligação'}}
function esc(t){return String(t).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function testesExaustivos(){try{const r=await fetch(base+'/testes-exaustivos?k='+encodeURIComponent(k));const j=await r.json();const e=document.getElementById('tx');
if(!j.comecou){e.textContent='';return}
let h=j.a_correr?`A correr (começou às ${j.comecou})…`:`${j.resumo||''} (acabou às ${j.acabou||'—'})`;
for(const n of['testar_ia.py','testar_chrome.py','testar_cubo.py']){if(j[n])h+=`<div class="r"><span class="d" style="background:${j[n].ok?'var(--ok)':'var(--bad)'}"></span>${n}${j[n].ok?'':` <span class="m">${esc(j[n].saida.slice(-300))}</span>`}</div>`}
e.innerHTML=h}catch(e){}}
load();ficheiros();testesExaustivos();setInterval(load,15000);setInterval(ficheiros,20000);setInterval(testesExaustivos,8000);
</script></body></html>"""


# ======================================================================
# Indice dos projetos (pesquisa por significado nos ficheiros das apps)
# ======================================================================
import hashlib
import re as _re
import sqlite3

INDICE = PASTA / "indice-projetos.sqlite"
EMB_MODELO = "nomic-embed-text"
EXTS = {".kt", ".kts", ".java", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".xml", ".md", ".py",
        ".yml", ".yaml", ".gradle", ".txt", ".ps1", ".bat", ".cmd", ".sh", ".toml", ".properties", ".sql"}
IGNORAR = {".git", "node_modules", "build", ".gradle", ".idea", "venv", ".venv", "dist", "out", "__pycache__",
           "emu", "libav", "decoder", "musica", "sons", "voz", ".next", "coverage", "generated"}
_indice_lock = threading.Lock()


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(str(INDICE))
    c.execute("CREATE TABLE IF NOT EXISTS ficheiros (caminho TEXT PRIMARY KEY, mtime REAL, projeto TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS pedacos (caminho TEXT, projeto TEXT, ini INTEGER, fim INTEGER, texto TEXT, vec BLOB)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_p ON pedacos(caminho)")
    return c


def _embed(textos: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(textos), 32):
        r = httpx.post("http://127.0.0.1:11434/api/embed", json={"model": EMB_MODELO, "input": textos[i:i + 32]}, timeout=300)
        if r.status_code == 404 or "not found" in r.text.lower():
            raise RuntimeError(f"Falta o modelo {EMB_MODELO} no Ollama (corre 'ollama pull {EMB_MODELO}' ou 'Reparar IA Local').")
        r.raise_for_status()
        out.extend(r.json().get("embeddings") or [])
    return out


def _ficheiros_projetos(projeto: str = "") -> list[tuple[Path, str]]:
    res = []
    for raiz in _roots():
        if not raiz.exists():
            continue
        for proj in sorted(p for p in raiz.iterdir() if p.is_dir() and p.name not in IGNORAR):
            if projeto and proj.name.lower() != projeto.lower():
                continue
            for dirpath, dirs, files in os.walk(proj):
                dirs[:] = [d for d in dirs if d not in IGNORAR and not d.startswith(".")]
                for f in files:
                    fp = Path(dirpath) / f
                    if fp.suffix.lower() in EXTS:
                        try:
                            if fp.stat().st_size <= 8_000_000:
                                res.append((fp, proj.name))
                        except OSError:
                            pass
    return res


def _pedacos(texto: str, janela: int = 60, passo: int = 50) -> list[tuple[int, int, str]]:
    linhas = texto.splitlines()
    out = []
    for ini in range(0, max(1, len(linhas)), passo):
        bloco = linhas[ini:ini + janela]
        if not "".join(bloco).strip():
            continue
        out.append((ini + 1, ini + len(bloco), "\n".join(bloco)[:6000]))
        if ini + janela >= len(linhas):
            break
    return out


def indexar(projeto: str = "") -> str:
    import numpy as np  # type: ignore
    with _indice_lock:
        db = _db()
        atuais = _ficheiros_projetos(projeto)
        vistos = set()
        novos = 0
        for fp, proj in atuais:
            k = str(fp)
            vistos.add(k)
            mt = fp.stat().st_mtime
            row = db.execute("SELECT mtime FROM ficheiros WHERE caminho=?", (k,)).fetchone()
            if row and abs(row[0] - mt) < 0.5:
                continue
            try:
                texto = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            ped = _pedacos(texto)
            raiz = next((r for r in _roots() if r in fp.parents), fp.parent)
            rel = str(fp.relative_to(raiz))
            vecs = _embed([f"search_document: {rel}\n{t}" for _, _, t in ped]) if ped else []
            db.execute("DELETE FROM pedacos WHERE caminho=?", (k,))
            for (ini, fim, t), v in zip(ped, vecs):
                db.execute("INSERT INTO pedacos VALUES (?,?,?,?,?,?)",
                           (k, proj, ini, fim, t, np.asarray(v, dtype=np.float32).tobytes()))
            db.execute("INSERT OR REPLACE INTO ficheiros VALUES (?,?,?)", (k, mt, proj))
            novos += 1
            if novos % 20 == 0:
                db.commit()
        # Ficheiros apagados
        q = "SELECT caminho FROM ficheiros" + (" WHERE lower(projeto)=lower(?)" if projeto else "")
        for (k,) in db.execute(q, (projeto,) if projeto else ()).fetchall():
            if k not in vistos:
                db.execute("DELETE FROM pedacos WHERE caminho=?", (k,))
                db.execute("DELETE FROM ficheiros WHERE caminho=?", (k,))
        db.commit()
        total = db.execute("SELECT COUNT(*) FROM ficheiros").fetchone()[0]
        db.close()
    return f"Indice atualizado: {novos} ficheiro(s) novo(s) ou alterado(s), {total} no total."


def procurar(pergunta: str, projeto: str = "", resultados: int = 6) -> str:
    import numpy as np  # type: ignore
    indexar(projeto)  # rapido: so trata o que mudou
    db = _db()
    q = "SELECT caminho, projeto, ini, fim, texto, vec FROM pedacos" + (" WHERE lower(projeto)=lower(?)" if projeto else "")
    rows = db.execute(q, (projeto,) if projeto else ()).fetchall()
    db.close()
    if not rows:
        return "Nao ha ficheiros indexados" + (f" no projeto '{projeto}'" if projeto else "") + \
            f". Projetos ficam em: {', '.join(str(r) for r in _roots())} (usa projetos_sincronizar_github para trazer um repositorio)."
    qv = np.asarray(_embed([f"search_query: {pergunta}"])[0], dtype=np.float32)
    m = np.stack([np.frombuffer(r[5], dtype=np.float32) for r in rows])
    sims = (m @ qv) / (np.linalg.norm(m, axis=1) * (np.linalg.norm(qv) or 1) + 1e-9)
    palavras = [w.lower() for w in _re.findall(r"[\w.]{4,}", pergunta)]
    for i, r in enumerate(rows):
        t = r[4].lower()
        sims[i] += 0.04 * sum(1 for w in palavras if w in t)
    top = np.argsort(-sims)[: max(1, min(15, int(resultados)))]
    partes = []
    for i in top:
        c, proj, ini, fim, texto, _ = rows[int(i)]
        partes.append(f"### {proj}: {c} (linhas {ini}-{fim})\n```\n{texto[:2500]}\n```")
    return "\n\n".join(partes)


def sincronizar_github(repositorio: str) -> str:
    import shutil
    import zipfile
    dono = str(cfg().get("github_owner") or "")
    nome = repositorio.strip().strip("/")
    if "/" not in nome:
        if not dono:
            dono = _gh("GET", "/user").json().get("login", "")
        nome = f"{dono}/{nome}"
    r = _gh("GET", f"/repos/{nome}/zipball")
    destino = _roots()[0] / nome.split("/")[1]
    tmpd = Path(tempfile.mkdtemp(prefix="repo-"))
    try:
        zipfile.ZipFile(io.BytesIO(r.content)).extractall(tmpd)
        raiz = next(tmpd.iterdir())
        destino.mkdir(parents=True, exist_ok=True)
        for item in destino.iterdir():
            if item.name == ".git":
                continue
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        for item in raiz.iterdir():
            shutil.move(str(item), str(destino / item.name))
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    return f"{nome} copiado para {destino}. " + indexar(destino.name)


def projetos_contexto(pergunta: str) -> dict:
    """Para o chat: se a mensagem fala de um dos projetos (pelo nome da pasta, ex. 'Cockpit', 'SolarCharge', 'Kiko'),
    devolve os excertos de codigo mais relacionados, para o modelo responder sem teres de colar nada."""
    def norm(s: str) -> str:
        return _re.sub(r"[^a-z0-9]", "", s.lower())
    genericas = {"app", "apps", "android", "web", "site", "main", "teste", "testes", "projeto", "projetos", "chat", "local", "ia"}
    q = pergunta.lower()
    qn = norm(pergunta)
    palavras = set(_re.findall(r"[a-z0-9à-ú]{4,}", q))
    nomes = []
    for raiz in _roots():
        if raiz.exists():
            nomes += [p.name for p in raiz.iterdir() if p.is_dir() and p.name not in IGNORAR]
    achados = []
    for n in sorted(set(nomes), key=len, reverse=True):
        nn = norm(n)
        partes = [w for w in _re.split(r"[^a-z0-9]+", n.lower()) if len(w) >= 4 and w not in genericas]
        if (len(nn) >= 4 and nn in qn) or any(w in palavras for w in partes):
            achados.append(n)
    if not achados:
        return {"projetos": [], "excertos": ""}
    partes_txt = []
    for n in achados[:2]:
        try:
            partes_txt.append(procurar(pergunta, n, 5))
        except Exception as e:
            partes_txt.append(f"(nao consegui procurar em {n}: {e})")
    return {"projetos": achados[:2], "excertos": "\n\n".join(partes_txt)[:14000]}


def _sincronizar_projetos_diario() -> None:
    """Uma vez por dia traz do GitHub as versoes novas dos repositorios que ja estao na pasta de projetos."""
    marca = Path.home() / "IA-Local-registos" / "projetos-sincronizados.txt"
    while True:
        try:
            ultimo = float(marca.read_text().strip()) if marca.exists() else 0.0
            if time.time() - ultimo > 20 * 3600 and cfg().get("github_token"):
                locais = {p.name.lower() for r in _roots() if r.exists() for p in r.iterdir() if p.is_dir()}
                repos = _gh("GET", "/user/repos?per_page=100&affiliation=owner&sort=pushed").json()
                for r in repos:
                    if r.get("name", "").lower() not in locais or r.get("archived"):
                        continue
                    try:
                        pasta = next(p for raiz in _roots() for p in raiz.iterdir() if p.name.lower() == r["name"].lower())
                        empurrado = r.get("pushed_at") or ""
                        feito = (pasta / ".ia-local-sincronizado").read_text().strip() if (pasta / ".ia-local-sincronizado").exists() else ""
                        if empurrado and empurrado == feito:
                            continue
                        sincronizar_github(r["full_name"])
                        (pasta / ".ia-local-sincronizado").write_text(empurrado)
                    except Exception:
                        pass
                marca.parent.mkdir(parents=True, exist_ok=True)
                marca.write_text(str(time.time()))
        except Exception:
            pass
        time.sleep(3600)


threading.Thread(target=_sincronizar_projetos_diario, daemon=True).start()


@mcp.tool(title="Projetos: procurar no código", annotations=READ)
def projetos_procurar(pergunta: str, projeto: str = "", resultados: int = 6) -> str:
    """Procura nos ficheiros das apps do Rui (Cockpit, Chat Local, etc.) os excertos de codigo mais relacionados com a pergunta.
    Usa SEMPRE antes de responder a perguntas sobre o codigo das apps. projeto: nome da pasta (vazio = todos)."""
    return procurar(pergunta, projeto, resultados)


@mcp.tool(title="Projetos: lista", annotations=READ)
def projetos_lista() -> str:
    """Lista os projetos (pastas) disponiveis para pesquisa e quantos ficheiros tem cada um no indice."""
    out = []
    for raiz in _roots():
        if raiz.exists():
            out += [p.name for p in raiz.iterdir() if p.is_dir() and p.name not in IGNORAR]
    db = _db()
    cont = dict(db.execute("SELECT projeto, COUNT(*) FROM ficheiros GROUP BY projeto").fetchall())
    db.close()
    return "\n".join(f"{p}: {cont.get(p, 0)} ficheiros no indice" for p in sorted(set(out))) or "Sem projetos."


@mcp.tool(title="Projetos: atualizar índice", annotations=READ)
def projetos_indexar(projeto: str = "") -> str:
    """Atualiza o indice de pesquisa dos projetos (so os ficheiros novos ou alterados)."""
    return indexar(projeto)


@mcp.tool(title="Projetos: trazer do GitHub", annotations=ACT)
def projetos_sincronizar_github(repositorio: str) -> str:
    """Descarrega a versao mais recente de um repositorio do GitHub (ex.: 'cockpit' ou 'ramarozte-sketch/ChatBot')
    para a pasta de projetos e atualiza o indice. Substitui os ficheiros dessa pasta (exceto .git)."""
    return sincronizar_github(repositorio)


# ======================================================================
# Ditado (Whisper no portatil)
# ======================================================================
_whisper = None
_whisper_lock = threading.Lock()


def transcrever(audio: bytes) -> str:
    global _whisper
    with _whisper_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel  # type: ignore
            _whisper = WhisperModel(str(cfg().get("whisper_modelo") or "small"), device="cpu", compute_type="int8")
    with tempfile.NamedTemporaryFile(suffix=".m4a", delete=False) as f:
        f.write(audio)
        nome = f.name
    try:
        segs, _info = _whisper.transcribe(nome, language="pt", vad_filter=True, beam_size=5,
                                          initial_prompt="Português de Portugal.")
        return " ".join(s.text.strip() for s in segs).strip()
    finally:
        try:
            os.unlink(nome)
        except OSError:
            pass


# ======================================================================
# Emparelhar o telemovel (codigo de 6 digitos mostrado no portatil)
# ======================================================================
import secrets as _secrets

_ligar = {"codigo": "", "falhas": 0, "bloqueado_ate": 0.0}
CODIGO_PATH = PASTA / "codigo-ligacao.txt"
LIGACAO_PATH = PASTA / "ligacao.json"


def novo_codigo() -> str:
    _ligar["codigo"] = f"{_secrets.randbelow(1_000_000):06d}"
    _ligar["falhas"] = 0
    try:
        CODIGO_PATH.write_text(_ligar["codigo"], encoding="utf-8")
    except OSError:
        pass
    return _ligar["codigo"]


# ======================================================================
# Voz natural (Piper) - usada pela app Chat Local e pelo Cockpit
# ======================================================================
_voz = None
_voz_lock = threading.Lock()


def _carregar_voz():
    global _voz
    with _voz_lock:
        if _voz is None:
            from piper import PiperVoice  # type: ignore
            modelo = cfg().get("voz_modelo") or str(next((PASTA / "voz").glob("*.onnx"), ""))
            if not modelo or not Path(modelo).exists():
                raise RuntimeError("Modelo de voz Piper nao encontrado na pasta conectores\\voz")
            _voz = PiperVoice.load(modelo)
        return _voz


def _wav_para_mp3(wav: bytes) -> tuple[bytes, bytes]:
    """O Open WebUI guarda a voz como .mp3: converte o WAV do Piper (PyAV, que ja vem com o Whisper); se falhar, devolve o WAV."""
    try:
        import av  # type: ignore
        entrada = av.open(io.BytesIO(wav), format="wav")
        saida_buf = io.BytesIO()
        saida = av.open(saida_buf, mode="w", format="mp3")
        fluxo_in = entrada.streams.audio[0]
        fluxo = saida.add_stream("mp3", rate=fluxo_in.rate or 22050)
        fluxo.bit_rate = 64000
        for quadro in entrada.decode(fluxo_in):
            quadro.pts = None
            for p in fluxo.encode(quadro):
                saida.mux(p)
        for p in fluxo.encode(None):
            saida.mux(p)
        saida.close()
        entrada.close()
        return saida_buf.getvalue(), b"audio/mpeg"
    except Exception:
        return wav, b"audio/wav"


def sintetizar(texto: str, velocidade: float = 1.0) -> bytes:
    voz = _carregar_voz()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        try:
            from piper import SynthesisConfig  # type: ignore
            voz.synthesize_wav(texto, wf, syn_config=SynthesisConfig(length_scale=1.0 / max(0.5, min(2.0, velocidade))))
        except ImportError:
            voz.synthesize(texto, wf, length_scale=1.0 / max(0.5, min(2.0, velocidade)))
    return buf.getvalue()


# ======================================================================
# Arranque (com chave de acesso)
# ======================================================================
_RSS_CACHE: dict = {}


def _rss_ler(url: str) -> tuple:
    """Leitor de RSS/Atom para paginas criadas pela IA (os browsers bloqueiam ler feeds de outros sites, e os "proxies" publicos
    gratuitos falham muito). So http(s), so enderecos publicos (nada da rede de casa), so XML de feed, max. 3 MB, 5 min em cache.
    Devolve (estado, corpo)."""
    import ipaddress
    import socket
    import time as _t
    import urllib.request
    from urllib.parse import urlparse
    u = urlparse(url or "")
    if u.scheme not in ("http", "https") or not u.hostname:
        return 400, b"Endereco invalido"
    try:
        for info in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80)):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
                return 403, b"Endereco nao permitido"
    except Exception:
        return 502, b"Nao encontrei esse site"
    agora = _t.time()
    em_cache = _RSS_CACHE.get(url)
    if em_cache and agora - em_cache[0] < 300:
        return 200, em_cache[1]
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) IA-Local-RSS/1.0",
                                                   "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"})
        with urllib.request.urlopen(req, timeout=15) as r:
            corpo = r.read(3_000_001)
    except Exception as e:
        return 502, f"O site nao respondeu: {e}".encode()
    if len(corpo) > 3_000_000:
        return 413, b"Feed demasiado grande"
    inicio = corpo[:2000].lstrip().lower()
    if not (inicio.startswith(b"<?xml") or b"<rss" in inicio or b"<feed" in inicio or b"<rdf" in inicio):
        return 415, b"Isto nao e um feed RSS/Atom"
    if len(_RSS_CACHE) > 200:
        _RSS_CACHE.clear()
    _RSS_CACHE[url] = (agora, corpo)
    return 200, corpo


CORS = [
    (b"access-control-allow-origin", b"*"),
    (b"access-control-allow-headers", b"*"),
    (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
    (b"access-control-expose-headers", b"Mcp-Session-Id"),
]


FICHEIROS_HTML = r"""<!doctype html><html lang="pt-PT"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ficheiros gerados pela IA</title>
<style>
:root{--bg:#1b1b1c;--card:#262627;--tx:#ececec;--mut:#9a9a9f;--ac:#e07a5f;--bd:#38383a}
@media (prefers-color-scheme:light){:root{--bg:#f6f5f2;--card:#fff;--tx:#1d1d1f;--mut:#6b6b70;--ac:#c4572e;--bd:#dcdad4}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:16px system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);padding:14px 16px;border-bottom:1px solid var(--bd);z-index:2}
h1{font-size:19px;margin:0 0 10px}input{width:100%;padding:11px 12px;border-radius:10px;border:1px solid var(--bd);background:var(--card);color:var(--tx);font-size:16px}
main{padding:12px 16px 40px;max-width:900px;margin:auto}.g{margin:18px 0 6px;font-size:13px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.f{display:flex;align-items:center;gap:12px;background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:12px;margin:8px 0}
.i{font-size:26px;width:34px;text-align:center}.n{flex:1;min-width:0}.n b{display:block;overflow-wrap:anywhere}.n small{color:var(--mut)}
a.b{padding:9px 13px;border-radius:9px;text-decoration:none;font-weight:600;font-size:14px;border:1px solid var(--ac);color:var(--ac);white-space:nowrap}
a.p{background:var(--ac);color:#fff}.v{color:var(--mut);text-align:center;margin-top:40px}
</style></head><body>
<header><h1 style="display:flex;justify-content:space-between;align-items:center;gap:10px">Ficheiros gerados pela IA <a class="b p" href="#" onclick="return pasta('')">📂 Abrir pasta</a></h1><input id="q" placeholder="Pesquisar por nome ou conversa" autocomplete="off"></header>
<main id="m"><div class="v">A carregar…</div></main>
<script>
var K=new URLSearchParams(location.search).get('k')||'';
var ICONE={html:'🌐',xlsx:'📊',csv:'📊',docx:'📝',md:'📝',txt:'📄',py:'🐍',json:'🧾',js:'🟨',css:'🎨',pdf:'📕',ps1:'⚙️',sh:'⚙️'};
var DADOS=[];
function q(u){return u+(u.indexOf('?')<0?'?':'&')+'k='+encodeURIComponent(K)}
function tam(b){return b>1048576?(b/1048576).toFixed(1)+' MB':Math.max(1,Math.round(b/1024))+' KB'}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function desenhar(){
  var t=document.getElementById('q').value.toLowerCase(),h='';
  DADOS.forEach(function(g){
    var fs=g.ficheiros.filter(function(f){return !t||f.nome.toLowerCase().indexOf(t)>=0||String(g.titulo).toLowerCase().indexOf(t)>=0});
    if(!fs.length)return;
    h+='<div class="g" style="display:flex;justify-content:space-between;align-items:center">'+esc(g.titulo)+' <a class="b" href="#" data-p="'+esc(g.pasta)+'" onclick="return pasta(this.dataset.p)">📂 Pasta</a></div>';
    fs.forEach(function(f){
      var ext=(f.nome.split('.').pop()||'').toLowerCase(),base='/estado/ficheiro?c='+encodeURIComponent(g.pasta)+'&n='+encodeURIComponent(f.nome);
      var abre=(ext==='html'||ext==='txt'||ext==='md'||ext==='json'||ext==='csv'||ext==='py')?'<a class="b p" target="_blank" href="'+esc(q(base))+'">Abrir</a>':'';
      h+='<div class="f"><div class="i">'+(ICONE[ext]||'📄')+'</div><div class="n"><b>'+esc(f.nome)+'</b><small>'+tam(f.tamanho)+' · '+new Date(f.mtime*1000).toLocaleString('pt-PT')+'</small></div>'+abre+'<a class="b'+(abre?'':' p')+'" href="'+esc(q(base+'&dl=1'))+'">Descarregar</a></div>';
    });
  });
  document.getElementById('m').innerHTML=h||'<div class="v">Ainda não há ficheiros.</div>';
}
function pasta(p){fetch(q('/estado/abrir-pasta?c='+encodeURIComponent(p))).then(function(r){return r.json()}).then(function(d){aviso(d.aberta?'Pasta aberta no Explorador do portátil':'Não consegui abrir a pasta')}).catch(function(){aviso('Não consegui abrir a pasta')});return false}
function aviso(t){var e=document.getElementById('av');if(!e){e=document.createElement('div');e.id='av';e.style.cssText='position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--ac);color:#fff;padding:10px 16px;border-radius:10px;z-index:9';document.body.appendChild(e)}e.textContent=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(function(){e.style.display='none'},3000)}
document.getElementById('q').addEventListener('input',desenhar);
function carregar(){fetch(q('/estado/ficheiros')).then(function(r){return r.json()}).then(function(d){DADOS=d;desenhar()}).catch(function(){document.getElementById('m').innerHTML='<div class="v">Não consegui ler os ficheiros (chave inválida?).</div>'})}
carregar();setInterval(carregar,15000);
</script></body></html>"""


MONITOR_HTML = r"""<!doctype html><html lang="pt-PT"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Monitor IA Local</title><style>
:root{--bg:#141414;--card:#1c1c1c;--bd:#2a2a2a;--tx:#e8e8e8;--mu:#8a8a8a;--a:#e5c15a;--b:#5ec9a8;--c:#d68fb4;--d:#7aa7e0}
@media (prefers-color-scheme:light){:root{--bg:#f3f3f1;--card:#fff;--bd:#e2e2de;--tx:#1d1d1d;--mu:#6b6b6b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px system-ui,Segoe UI,sans-serif;padding:14px}
h1{font-size:15px;margin:0 0 12px;font-weight:600;display:flex;justify-content:space-between;color:var(--mu)}
.g{display:grid;gap:10px;margin-bottom:10px}.g4{grid-template-columns:repeat(4,1fr)}.g3{grid-template-columns:repeat(3,1fr)}.g6{grid-template-columns:repeat(6,1fr)}.g2{grid-template-columns:1fr 2fr}
@media(max-width:900px){.g4,.g3,.g6{grid-template-columns:repeat(2,1fr)}.g2{grid-template-columns:1fr}}
.c{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:14px;overflow:hidden;position:relative;min-height:70px}
.t{font-size:11px;color:var(--mu);margin-bottom:6px;display:flex;justify-content:space-between;gap:6px}
.v{font-size:30px;font-weight:600;line-height:1.1}.v small{font-size:13px;font-weight:400;color:var(--mu);margin-left:3px}
.s{font-size:11px;color:var(--mu);margin-top:4px}.bar{height:6px;border-radius:3px;background:var(--bd);margin:8px 0 4px}.bar i{display:block;height:100%;border-radius:3px}
svg.sp{width:100%;height:70px;display:block;margin-top:8px}.row{display:flex;justify-content:space-between;gap:10px}
table{width:100%;border-collapse:collapse;font-size:12px}th{color:var(--mu);font-weight:400;text-align:right;padding:5px 4px}td{padding:6px 4px;text-align:right;border-top:1px solid var(--bd)}
th:first-child,td:first-child{text-align:left}.ring{width:130px;height:130px;margin:6px auto;display:block}.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px}
</style></head><body>
<h1><span>Monitor IA Local &nbsp; <select id="sel" style="background:var(--card);color:var(--tx);border:1px solid var(--bd);border-radius:8px;padding:4px 8px"><option value="">Todos os modelos</option></select></span><span id="est">a ligar...</span></h1>
<div class="g g4">
 <div class="c"><div class="t">Geração</div><div class="v" id="gen">–<small>tok/s</small></div><div class="s">última resposta</div></div>
 <div class="c"><div class="t">Leitura do pedido</div><div class="v" id="prm">–<small>tok/s</small></div><div class="s">última resposta</div></div>
 <div class="c"><div class="t">Tempo até ao 1.º token</div><div class="v" id="ttft">–<small>ms</small></div><div class="s">última resposta</div></div>
 <div class="c"><div class="t">Pedidos</div><div class="v" id="p1">0</div><div class="s" id="p1s">0 tokens no último minuto</div></div>
</div>
<div class="c" style="margin-bottom:10px"><div class="t"><span>Comparativo de modelos — qual é o mais rápido?</span><span>geração média (tok/s)</span></div><div id="cmp"></div>
 <table style="margin-top:10px"><thead><tr><th>Modelo</th><th>Pedidos</th><th>Geração média</th><th>Melhor</th><th>Leitura média</th><th>1.º token (mediana)</th><th>Duração média</th></tr></thead><tbody id="cmpt"></tbody></table></div>
<div class="g g4">
 <div class="c"><div class="t">CPU</div><div class="v" id="cpu">–<small>%</small></div><div class="s" id="cpun"></div><svg class="sp" id="spc"></svg></div>
 <div class="c"><div class="t"><span>Memória</span><span id="memp"></span></div><div class="v" id="mem">–<small id="memt"></small></div><div class="bar"><i id="memb" style="background:var(--b)"></i></div><div class="s" id="mems"></div><svg class="sp" id="spm"></svg></div>
 <div class="c"><div class="t"><span id="gpun">GPU</span></div><div class="v" id="gpu">–<small>% carga</small></div><div class="s" id="gpus"></div><svg class="sp" id="spg"></svg></div>
 <div class="c"><div class="t">Disco e rede</div><div class="bar"><i id="dsk" style="background:var(--a)"></i></div><div class="s" id="dsks"></div>
  <div class="row" style="margin-top:8px"><div><div class="s">Leitura</div><b id="dr">–</b></div><div><div class="s">Escrita</div><b id="dw">–</b></div></div>
  <div class="row" style="margin-top:8px"><div><div class="s">Rede ↓</div><b id="nr">–</b></div><div><div class="s">Rede ↑</div><b id="nt">–</b></div></div></div>
</div>
<div class="g g3">
 <div class="c"><div class="t">Temperatura da GPU</div><div class="v" id="gt">–<small>°C</small></div><svg class="sp" id="spt"></svg></div>
 <div class="c"><div class="t">Potência da GPU</div><div class="v" id="gw">–<small id="gwm"></small></div><svg class="sp" id="spw"></svg></div>
 <div class="c"><div class="t">VRAM da GPU</div><div class="v" id="gv">–<small id="gvt"></small></div><div class="s" id="gvs"></div><svg class="sp" id="spv"></svg></div>
</div>
<div class="g g6">
 <div class="c"><div class="t">Tokens gerados</div><div class="v" style="font-size:22px" id="k1">–</div><div class="s" id="k1s"></div></div>
 <div class="c"><div class="t">Geração média</div><div class="v" style="font-size:22px" id="k2">–</div><div class="s">pesada pelo tamanho</div></div>
 <div class="c"><div class="t">Leitura média</div><div class="v" style="font-size:22px" id="k3">–</div><div class="s">só tokens novos</div></div>
 <div class="c"><div class="t">Modelos carregados</div><div class="v" style="font-size:16px" id="k4">–</div></div>
 <div class="c"><div class="t">Contexto usado</div><div class="v" style="font-size:22px" id="k5">–</div></div>
 <div class="c"><div class="t">Estado</div><div class="v" style="font-size:16px" id="k6">–</div></div>
</div>
<div class="g g2">
 <div class="c"><div class="t"><span>Janela de contexto</span><span>último pedido</span></div>
  <svg class="ring" viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" fill="none" stroke="var(--bd)" stroke-width="9"/><circle id="rg" cx="60" cy="60" r="50" fill="none" stroke="var(--a)" stroke-width="9" stroke-linecap="round" stroke-dasharray="0 314" transform="rotate(-90 60 60)"/><text id="rt" x="60" y="66" text-anchor="middle" fill="currentColor" font-size="22">–</text></svg>
  <div class="s" id="cx" style="text-align:center"></div></div>
 <div class="c"><div class="t">Pedidos recentes</div><table><thead><tr><th>Hora</th><th>Modelo</th><th>Pedido</th><th>Saída</th><th>Tok/s</th><th>1.º token</th><th>Duração</th></tr></thead><tbody id="tb"></tbody></table></div>
</div>
<div class="c"><div class="t"><span>A trabalhar agora</span><span><a style="color:inherit" id="lat">ver e parar</a> · <a style="color:inherit" id="lal">alterações</a> · <a style="color:inherit" id="lde">conectores</a> · <a style="color:inherit" id="ldi">espaço em disco</a> · <a style="color:inherit" id="lno">notas</a></span></div><div id="fila">livre</div></div>
<script>
let SEL='';const K=new URLSearchParams(location.search).get('k')||'';const H={cpu:[],mem:[],gpu:[],t:[],w:[],v:[]};
const $=id=>document.getElementById(id);
[['lat','atividade'],['lal','alteracoes'],['lde','definicoes'],['ldi','disco-pagina'],['lno','notas']].forEach(([i,u])=>$(i).href='/estado/'+u+'?k='+encodeURIComponent(K));
const fl=()=>fetch('/estado/fila?k='+encodeURIComponent(K)).then(r=>r.json()).then(L=>{const e=$('fila');e.textContent=L.map(p=>(p.pedido||'Pedido')+' ('+p.fase+')').join('  ·  ')||'livre'}).catch(()=>{});fl();setInterval(fl,3000);
const gb=b=>(b/1073741824).toFixed(1),mb=b=>b>=1048576?(b/1048576).toFixed(1)+' MB/s':(b/1024).toFixed(0)+' KB/s';
function sp(id,a,cor,max){const s=$(id);if(!a.length){s.innerHTML='';return}const w=300,h=70,m=max||Math.max(1,...a),pts=a.map((v,i)=>(i/(Math.max(1,a.length-1))*w).toFixed(1)+','+(h-3-(v/m)*(h-8)).toFixed(1));
 s.setAttribute('viewBox','0 0 '+w+' '+h);s.setAttribute('preserveAspectRatio','none');s.innerHTML='<polyline fill="none" stroke="'+cor+'" stroke-width="1.6" vector-effect="non-scaling-stroke" points="'+pts.join(' ')+'"/>'}
function push(k,v){H[k].push(v);if(H[k].length>90)H[k].shift()}
const f=(v,d=0)=>v==null?'–':Number(v).toFixed(d);
async function tick(){try{const r=await fetch('/estado/metricas?k='+encodeURIComponent(K));if(!r.ok)throw new Error(r.status);const d=await r.json();$('est').textContent='ao vivo · '+new Date().toLocaleTimeString('pt-PT');
 const sel=$('sel');const nomes=(d.comparativo||[]).map(c=>c.nome);if(sel.options.length-1!==nomes.length){sel.innerHTML='<option value="">Todos os modelos</option>'+nomes.map(n=>'<option>'+n+'</option>').join('');sel.value=SEL}
 sel.onchange=()=>{SEL=sel.value};
 const PED=(d.pedidos||[]).filter(p=>!SEL||p.modelo===SEL);let s=d.resumo||{};
 if(SEL){const u=PED[0]||{};const g=PED.filter(p=>p.gen_tps),pr=PED.filter(p=>p.prompt_tps),so=g.reduce((a,p)=>a+p.saida,0),st=g.reduce((a,p)=>a+p.saida/p.gen_tps,0),po=pr.reduce((a,p)=>a+p.prompt,0),pt=pr.reduce((a,p)=>a+p.prompt/p.prompt_tps,0);
  s={gen_tps:u.gen_tps,prompt_tps:u.prompt_tps,ttft_ms:u.ttft_ms,pedidos_1m:PED.filter(p=>d.t-p.t<60).length,saida_1m:PED.filter(p=>d.t-p.t<60).reduce((a,p)=>a+p.saida,0),tokens_gerados:PED.reduce((a,p)=>a+p.saida,0),gen_media:st?so/st:null,prompt_media:pt?po/pt:null,n:PED.length}}
 const cm=d.comparativo||[],mx=Math.max(1,...cm.map(c=>c.gen_media||0));
 $('cmp').innerHTML=cm.map((c,i)=>'<div style="display:flex;align-items:center;gap:10px;margin:6px 0"><div style="width:190px;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+(i==0&&cm.length>1?'🏆 ':'')+c.nome+'</div><div style="flex:1;height:14px;background:var(--bd);border-radius:7px"><i style="display:block;height:100%;width:'+(100*(c.gen_media||0)/mx)+'%;background:'+(i==0?'var(--b)':'var(--d)')+';border-radius:7px"></i></div><b style="width:70px;text-align:right">'+f(c.gen_media,1)+'</b></div>').join('')||'<div class="s">Ainda sem pedidos. Usa os vários modelos no chat e volta aqui.</div>';
 $('cmpt').innerHTML=cm.map(c=>'<tr><td>'+c.nome+'</td><td>'+c.n+'</td><td>'+f(c.gen_media,1)+' tok/s</td><td>'+f(c.gen_max,1)+'</td><td>'+f(c.prompt_media,0)+' tok/s</td><td>'+(c.ttft_med?(c.ttft_med>=1000?(c.ttft_med/1000).toFixed(2)+' s':c.ttft_med+' ms'):'–')+'</td><td>'+(c.dur_media>=60?Math.floor(c.dur_media/60)+'m '+Math.round(c.dur_media%60)+'s':f(c.dur_media,1)+' s')+'</td></tr>').join('');
 $('gen').firstChild.nodeValue=f(s.gen_tps,1);$('prm').firstChild.nodeValue=f(s.prompt_tps,0);$('ttft').firstChild.nodeValue=f(s.ttft_ms,0);$('p1').textContent=s.pedidos_1m||0;$('p1s').textContent=(s.saida_1m||0)+' tokens no último minuto';
 $('k1').textContent=(s.tokens_gerados>=1000?(s.tokens_gerados/1000).toFixed(1)+'k':s.tokens_gerados||0);$('k1s').textContent='em '+(s.n||0)+' pedidos';$('k2').textContent=f(s.gen_media,1)+' tok/s';$('k3').textContent=f(s.prompt_media,0)+' tok/s';
 if(d.cpu){$('cpu').firstChild.nodeValue=f(d.cpu.uso,0);$('cpun').textContent=d.cpu.nome+' · '+d.cpu.nucleos+' núcleos';push('cpu',d.cpu.uso);sp('spc',H.cpu,'var(--b)',100)}
 if(d.mem){$('memp').textContent=f(d.mem.uso,0)+'% usada';$('mem').firstChild.nodeValue=gb(d.mem.usada);$('memt').textContent=' / '+gb(d.mem.total)+' GiB';$('memb').style.width=d.mem.uso+'%';$('mems').textContent=gb(d.mem.livre)+' GiB livres · troca '+gb(d.mem.swap_usada)+'/'+gb(d.mem.swap_total)+' GiB';push('mem',d.mem.uso);sp('spm',H.mem,'var(--b)',100)}
 if(d.gpu){const g=d.gpu;$('gpun').textContent=g.nome;$('gpu').firstChild.nodeValue=f(g.uso,0);$('gpus').textContent='VRAM '+gb(g.vram_usada)+' / '+gb(g.vram_total)+' GiB';push('gpu',g.uso);sp('spg',H.gpu,'var(--c)',100);
  $('gt').firstChild.nodeValue=f(g.temp,0);push('t',g.temp);sp('spt',H.t,'var(--c)',100);$('gw').firstChild.nodeValue=f(g.watts,0);$('gwm').textContent=g.watts_max>0?' / '+f(g.watts_max,0)+' W':' W';push('w',g.watts);sp('spw',H.w,'var(--a)',g.watts_max||undefined);
  $('gv').firstChild.nodeValue=gb(g.vram_usada);$('gvt').textContent=' / '+gb(g.vram_total)+' GiB';$('gvs').textContent=f(100*g.vram_usada/g.vram_total,0)+'% em uso';push('v',g.vram_usada/g.vram_total*100);sp('spv',H.v,'var(--d)',100)}
 if(d.disco){$('dsk').style.width=(100-100*d.disco.livre/d.disco.total)+'%';$('dsks').textContent=gb(d.disco.livre)+' GiB livres de '+gb(d.disco.total);$('dr').textContent=mb(d.disco.ler);$('dw').textContent=mb(d.disco.escrever)}
 if(d.rede){$('nr').textContent=mb(d.rede.rx);$('nt').textContent=mb(d.rede.tx)}
 $('k4').innerHTML=(d.modelos||[]).map(m=>'<div><span class="dot" style="background:var(--b)"></span>'+m.nome+'</div>').join('')||'nenhum';
 const c=d.contexto||{};$('k5').textContent=c.total?Math.round(100*c.usado/c.total)+'%':'–';
 const pc=c.total?Math.min(100,100*c.usado/c.total):0;$('rg').setAttribute('stroke-dasharray',(pc*3.14).toFixed(1)+' 314');$('rt').textContent=c.total?Math.round(pc)+'%':'–';$('cx').textContent=c.total?c.usado+' de '+c.total+' tokens':'sem dados ainda';
 $('k6').innerHTML='<span class="dot" style="background:'+((d.modelos||[]).length?'var(--b)':'var(--mu)')+'"></span>'+((d.modelos||[]).length?'pronto':'sem modelo na memória');
 $('tb').innerHTML=PED.slice(0,10).map(p=>'<tr><td>'+new Date(p.t*1000).toLocaleTimeString('pt-PT')+'</td><td>'+(p.modelo||'')+'</td><td>'+(p.prompt||0)+'</td><td>'+(p.saida||0)+'</td><td>'+f(p.gen_tps,1)+'</td><td>'+(p.ttft_ms?(p.ttft_ms>=1000?(p.ttft_ms/1000).toFixed(2)+' s':Math.round(p.ttft_ms)+' ms'):'–')+'</td><td>'+(p.dur_s>=60?Math.floor(p.dur_s/60)+'m '+Math.round(p.dur_s%60)+'s':f(p.dur_s,1)+' s')+'</td></tr>').join('')||'<tr><td colspan="7" style="text-align:center;color:var(--mu)">Ainda sem pedidos. Faz uma pergunta no chat.</td></tr>';
}catch(e){$('est').textContent='sem ligação ('+e.message+') — falta a chave (?k=) no endereço?'}}
tick();setInterval(tick,2000);
</script></body></html>"""


class ChaveDeAcesso:
    """Recusa pedidos sem 'Authorization: Bearer <token do config.json>'. Permite chamadas do browser (Cockpit)
    e serve tambem a voz natural em POST /tts."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def _resp(self, send: Any, status: int, body: bytes, ctype: bytes = b"application/json") -> None:
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", ctype)] + CORS})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("method") == "OPTIONS":
            await send({"type": "http.response.start", "status": 204, "headers": CORS})
            await send({"type": "http.response.body", "body": b""})
            return
        token = str(cfg().get("token") or "")
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers") or []}
        path = scope.get("path", "")
        from urllib.parse import parse_qs
        query = parse_qs((scope.get("query_string") or b"").decode())
        chave_q = (query.get("k") or [""])[0]
        # Emparelhar: so na rede de casa (o Funnel nao publica /ligar)
        if path.rstrip("/").endswith("/ligar/info"):
            await self._resp(send, 200, json.dumps({"app": "ia-local", "nome": os.environ.get("COMPUTERNAME", "portatil")}).encode())
            return
        if path.rstrip("/").endswith("/ligar") and scope.get("method") == "POST":
            import time as _t
            if _t.time() < _ligar["bloqueado_ate"]:
                await self._resp(send, 429, json.dumps({"erro": "Demasiadas tentativas. Espera um minuto."}, ensure_ascii=False).encode())
                return
            cod = (query.get("codigo") or [""])[0].strip().replace(" ", "")
            if not _ligar["codigo"] or not _secrets.compare_digest(cod, _ligar["codigo"]):
                _ligar["falhas"] += 1
                if _ligar["falhas"] >= 5:
                    _ligar["bloqueado_ate"] = _t.time() + 60
                    novo_codigo()
                await self._resp(send, 403, json.dumps({"erro": "Codigo errado. Ve o codigo no Painel IA Local."}, ensure_ascii=False).encode())
                return
            try:
                dados = LIGACAO_PATH.read_text(encoding="utf-8")
            except OSError:
                await self._resp(send, 404, json.dumps({"erro": "Falta o ligacao.json: corre 'Reparar IA Local'."}, ensure_ascii=False).encode())
                return
            novo_codigo()  # cada codigo so serve uma vez
            await self._resp(send, 200, dados.encode())
            return
        if espaco and path.rstrip("/").endswith("/estado/disco-pagina") and scope.get("method") == "GET":
            await self._resp(send, 200, espaco.PAGINA.encode(), b"text/html; charset=utf-8")
            return
        if path.rstrip("/").endswith("/estado/monitor") and scope.get("method") == "GET":
            await self._resp(send, 200, MONITOR_HTML.encode(), b"text/html; charset=utf-8")
            return
        if pessoal and scope.get("method") == "GET" and (pag := pessoal.pagina(path)):
            await self._resp(send, 200, pag, b"text/html; charset=utf-8")
            return
        if path.rstrip("/").endswith("/estado/aba-ficheiros") and scope.get("method") == "GET":
            await self._resp(send, 200, FICHEIROS_HTML.encode(), b"text/html; charset=utf-8")
            return
        if "/estado" in path and path.rstrip("/").endswith("/estado") and scope.get("method") == "GET":
            # A pagina em si nao tem dados; os dados pedem a chave (?k=)
            await self._resp(send, 200, PAINEL_HTML.encode(), b"text/html; charset=utf-8")
            return
        # Leitor de RSS para as paginas criadas pela IA (sem chave: so le feeds publicos; o Funnel nao publica /rss)
        if path.rstrip("/") == "/rss" and scope.get("method") == "GET":
            estado, corpo = await asyncio.to_thread(_rss_ler, (query.get("url") or [""])[0])
            tipo = b"application/xml; charset=utf-8" if estado == 200 else b"text/plain; charset=utf-8"
            await send({"type": "http.response.start", "status": estado,
                        "headers": [(b"content-type", tipo), (b"cache-control", b"max-age=300")] + CORS})
            await send({"type": "http.response.body", "body": corpo})
            return
        # Aba "Ficheiros" de uma conversa do chat web: /f/web-<id da conversa>/ (o id e um UUID, por isso o endereco nao se adivinha;
        # o Funnel so publica /mcp, /tts, /estado e /stt, por isso isto so abre no portatil e na rede de casa)
        if path == "/f/passo" and scope.get("method") == "GET":   # em que passo vai o trabalho (chat do PC): so quem sabe o id da conversa
            p = _com_idade(_PASSOS.get(_pasta_web((query.get("c") or ["-"])[0])))
            await self._resp(send, 200, json.dumps(p, ensure_ascii=False).encode())
            return
        if path.startswith("/f/web-") and scope.get("method") == "GET":
            from urllib.parse import unquote as _unq
            import html as _html
            partes = [x for x in path.split("/") if x]
            pasta = partes[1] if len(partes) > 1 else ""
            if not _re.fullmatch(r"web-[A-Za-z0-9._-]{1,60}", pasta) or not (FICHEIROS_DIR / pasta).is_dir():
                await self._resp(send, 404, b"Sem ficheiros nesta conversa.", b"text/plain; charset=utf-8")
                return
            if len(partes) == 2:
                fs = [f for f in sorted((FICHEIROS_DIR / pasta).iterdir()) if f.is_file() and not f.name.startswith("_") and not f.name.endswith((".anterior", ".bak"))]
                linhas = "".join(
                    f'<div class="r"><span>{_html.escape(f.name)} <small>{f.stat().st_size // 1024 or 1} KB</small></span>'
                    f'<a href="/f/{pasta}/{_quote(f.name)}" target="_blank">Abrir</a>'
                    f'<a href="/f/{pasta}/{_quote(f.name)}?dl=1">Descarregar</a></div>' for f in fs
                ) or "<p>Ainda nao ha ficheiros nesta conversa.</p>"
                pag = ('<!doctype html><html lang="pt"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                       '<title>Ficheiros</title><style>:root{color-scheme:light dark}body{font:16px system-ui;margin:0;padding:24px;max-width:640px;margin:auto}'
                       'h1{font-size:22px}.r{display:flex;gap:14px;align-items:center;padding:12px 0;border-bottom:1px solid #8884}.r span{flex:1}'
                       'small{opacity:.6}a{color:#d97757;text-decoration:none;font-weight:600}</style></head><body>'
                       f'<h1>Ficheiros desta conversa</h1>{linhas}</body></html>')
                await self._resp(send, 200, pag.encode("utf-8"), b"text/html; charset=utf-8")
                return
            try:
                f = ficheiro_caminho(pasta, _unq(partes[2]))
            except Exception:
                await self._resp(send, 404, b"Ficheiro nao encontrado.", b"text/plain; charset=utf-8")
                return
            import mimetypes
            tipo = (mimetypes.guess_type(f.name)[0] or "text/plain")
            if tipo.startswith("text/") or tipo in ("application/json", "application/javascript", "application/xml"):
                tipo += "; charset=utf-8"
            cab = [(b"content-type", tipo.encode()), (b"x-content-type-options", b"nosniff"),
                   (b"content-security-policy", b"sandbox allow-scripts allow-pointer-lock allow-modals")]
            if (query.get("dl") or [""])[0] == "1":
                cab.append((b"content-disposition", f'attachment; filename="{f.name}"'.encode()))
            cab.append((b"content-length", str(f.stat().st_size).encode()))
            await send({"type": "http.response.start", "status": 200, "headers": cab})
            await send({"type": "http.response.body", "body": f.read_bytes()})
            return
        if token and headers.get("authorization", "") != f"Bearer {token}" and chave_q != token:
            await self._resp(send, 401, b'{"error":"chave invalida"}')
            return
        ultimo = path.rstrip("/").rsplit("/", 1)[-1]
        if "/estado/" in path and (ultimo == "conversa-par" or (pessoal and ultimo in pessoal.ROTAS)):
            body = b""
            while scope.get("method") == "POST":
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                corpo = json.loads(body or b"{}")
                res = await asyncio.to_thread(_emparelhar, corpo) if ultimo == "conversa-par" else await asyncio.to_thread(pessoal.rota, ultimo, scope.get("method"), query, corpo)
                await self._resp(send, 200, json.dumps(res, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 400, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/projetos-contexto") and scope.get("method") == "GET":
            info = await asyncio.to_thread(projetos_contexto, (query.get("q") or [""])[0][:2000])
            await self._resp(send, 200, json.dumps(info, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/atualizacao") and scope.get("method") == "GET":
            info = await asyncio.to_thread(atualizacao_estado, (query.get("f") or [""])[0] == "1")
            await self._resp(send, 200, json.dumps(info, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/modelos") and scope.get("method") == "GET":
            info = await asyncio.to_thread(modelos_info)
            await self._resp(send, 200, json.dumps(info, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/instalar-modelos") and scope.get("method") == "POST":
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                res = await asyncio.to_thread(instalar_modelos, json.loads(body or b"{}"))
                await self._resp(send, 200, json.dumps({"resultado": res}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/prova-revisao") and scope.get("method") == "GET":
            await self._resp(send, 200, json.dumps({"provas": _provas(), "versao": revisao.VERSAO_PROVA if revisao else 0, "a_medir": _a_rever.locked()}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/testes-exaustivos") and scope.get("method") == "GET":
            try:
                res = json.loads(TESTES_EXAUSTIVOS.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                res = {}
            res["a_correr"] = _a_testar_exaustivo.locked()
            await self._resp(send, 200, json.dumps(res, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/passo") and scope.get("method") == "GET":
            cid = (query.get("c") or [""])[0]
            velha, nova = "telemovel-" + _slug(cid), "web-" + _slug("app-" + cid)
            p = _com_idade(_PASSOS.get("web-" + _slug(cid)) or _PASSOS.get(nova) or _PASSOS.get(velha))
            await self._resp(send, 200, json.dumps(p, ensure_ascii=False).encode())
            return
        if espaco and path.rstrip("/").endswith("/estado/limpar") and scope.get("method") == "GET":
            await self._resp(send, 200, json.dumps(await asyncio.to_thread(espaco.lista_limpar), ensure_ascii=False).encode())
            return
        if espaco and path.rstrip("/").endswith("/estado/disco") and scope.get("method") == "GET":
            await self._resp(send, 200, json.dumps(await asyncio.to_thread(espaco.estado), ensure_ascii=False).encode())
            return
        if espaco and path.rstrip("/").endswith("/estado/disco-telemovel") and scope.get("method") == "POST":
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body") or len(body) > 200_000:
                    break
            try:
                await asyncio.to_thread(espaco.guardar_telemovel, json.loads(body or b"{}"))
                await self._resp(send, 200, b'{"ok": true}')
            except Exception as e:
                await self._resp(send, 400, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/ficheiro-criar") and scope.get("method") == "POST":
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                d = json.loads(body or b"{}")
                chat = (query.get("chat") or [""])[0]
                if not chat:
                    raise RuntimeError("falta o id da conversa")
                n, tam, _f = await asyncio.to_thread(_gravar_ficheiro, str(d.get("nome") or ""), str(d.get("conteudo") or ""),
                                                     _pasta_web(chat), "", "web")
                await self._resp(send, 200, json.dumps({"nome": n, "bytes": tam, "info": dict(_INFO_FICH)}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 400, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/abrir-pasta") and scope.get("method") in ("GET", "POST"):
            try:
                d = await asyncio.to_thread(abrir_pasta, (query.get("c") or [""])[0])
                await self._resp(send, 200, json.dumps({"aberta": d}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/ficheiros") and scope.get("method") == "GET":
            await self._resp(send, 200, json.dumps(await asyncio.to_thread(ficheiros_agrupados, (query.get("todos") or [""])[0] == "1"), ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/ficheiro-recebido") and scope.get("method") == "POST":
            try:
                await asyncio.to_thread(ficheiro_recebido, (query.get("c") or [""])[0], (query.get("n") or [""])[0], int((query.get("t") or ["0"])[0]))
                await self._resp(send, 200, b"{}")
            except Exception:
                await self._resp(send, 404, b'{"error":"nao encontrado"}')
            return
        if path.rstrip("/").endswith("/estado/ficheiro") and scope.get("method") == "GET":
            try:
                f = ficheiro_caminho((query.get("c") or [""])[0], (query.get("n") or [""])[0])
            except Exception:
                await self._resp(send, 404, b'{"error":"nao encontrado"}')
                return
            import mimetypes
            tipo = (mimetypes.guess_type(f.name)[0] or "text/plain")
            if tipo.startswith("text/") or tipo in ("application/json", "application/javascript", "application/xml"):
                tipo += "; charset=utf-8"
            cab = [(b"content-type", tipo.encode()), (b"x-content-type-options", b"nosniff"),
                   # paginas HTML correm isoladas (sem acesso a chave, cookies ou ao portatil)
                   (b"content-security-policy", b"sandbox allow-scripts allow-pointer-lock allow-modals")] + CORS
            if (query.get("dl") or [""])[0] == "1":
                cab.append((b"content-disposition", f'attachment; filename="{f.name}"'.encode()))
            cab.append((b"content-length", str(f.stat().st_size).encode()))
            await send({"type": "http.response.start", "status": 200, "headers": cab})
            await send({"type": "http.response.body", "body": f.read_bytes()})
            return
        if path.rstrip("/").endswith("/estado/metricas") and scope.get("method") == "GET":
            await self._resp(send, 200, json.dumps(await asyncio.to_thread(metricas), ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/pedido-registar") and scope.get("method") == "POST":
            corpo = b""
            while True:
                msg = await receive()
                corpo += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                r = json.loads(corpo.decode("utf-8"))
                r["t"] = time.time()
                await asyncio.to_thread(_registar_pedido, r)
            except Exception:
                pass
            await self._resp(send, 200, b"{}")
            return
        if path.rstrip("/").endswith("/estado/json"):
            info = await asyncio.to_thread(estado_portatil)
            await self._resp(send, 200, json.dumps(info, ensure_ascii=False).encode())
            return
        # Voz do chat web (Open WebUI) no formato da OpenAI: ditado com o Whisper e leitura com a voz Piper do portatil
        if path.rstrip("/").endswith("/v1/audio/transcriptions") and scope.get("method") == "POST":
            try:
                from starlette.requests import Request as _Req
                form = await _Req(scope, receive).form()
                f = form.get("file")
                dados = await f.read() if hasattr(f, "read") else bytes(f or b"")
                texto = await asyncio.to_thread(transcrever, dados)
                await self._resp(send, 200, json.dumps({"text": texto}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": {"message": str(e)}}).encode())
            return
        if path.rstrip("/").endswith("/v1/audio/speech") and scope.get("method") == "POST":
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                pedido = json.loads(body or b"{}")
                texto = str(pedido.get("input") or "")[:4000]
                vel = float(pedido.get("speed") or 1.0)
                wav = await asyncio.to_thread(sintetizar, texto, vel)
                audio, tipo = await asyncio.to_thread(_wav_para_mp3, wav)
                await self._resp(send, 200, audio, tipo)
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": {"message": str(e)}}).encode())
            return
        if path.rstrip("/").endswith("/stt") and scope.get("method") == "POST":
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                texto = await asyncio.to_thread(transcrever, body)
                await self._resp(send, 200, json.dumps({"texto": texto}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": str(e)}).encode())
            return
        if path.rstrip("/").endswith("/estado/registos"):
            nome = (query.get("f") or [""])[0]
            n = int((query.get("n") or ["200"])[0] or 200)
            info = await asyncio.to_thread(registos, nome, n)
            await self._resp(send, 200, json.dumps(info, ensure_ascii=False).encode())
            return
        if path.rstrip("/").endswith("/estado/acao") and scope.get("method") == "POST":
            a = (query.get("a") or [""])[0]
            sv = (query.get("s") or [""])[0]
            try:
                if a == "reiniciar":
                    res = await asyncio.to_thread(reiniciar_servico, sv)
                elif a == "gpu":
                    res = await asyncio.to_thread(libertar_gpu)
                elif a == "fechar-chrome":
                    nv = getattr(pessoal, "navegador", None)
                    if nv and hasattr(nv, "fechar_ja"):
                        nv.fechar_ja()
                    res = "Feito."
                elif a == "gpu-pesado":
                    res = await asyncio.to_thread(libertar_gpu, True)
                elif a == "retomar-llama":
                    res = retomar_llama()
                elif a == "disco" and espaco:
                    res = await asyncio.to_thread(espaco.comecar)
                elif a == "provar-revisao" and revisao:
                    threading.Thread(target=provar_revisao, daemon=True).start()
                    res = "A medir a revisao de codigo."
                elif a == "testar-exaustivo":
                    if _a_testar_exaustivo.locked():
                        res = "Ja ha uma corrida destes testes a decorrer."
                    else:
                        threading.Thread(target=correr_testes_exaustivos, daemon=True).start()
                        res = "A correr os testes exaustivos (testar_ia, testar_chrome, testar_cubo) — pode demorar varios minutos."
                elif a == "pausar-revisao":
                    res = pausar_revisao()
                elif a == "limpar" and espaco:
                    res = await asyncio.to_thread(espaco.limpar, sv)
                elif a == "energia":
                    res = await asyncio.to_thread(energia_mudar, sv)
                elif a == "dormir":
                    res = dormir()
                elif a == "atualizar":
                    res = await asyncio.to_thread(atualizar_portatil)
                else:
                    res = "Acao desconhecida"
                await self._resp(send, 200, json.dumps({"resultado": res}, ensure_ascii=False).encode())
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": str(e)}).encode())
            return
        if path.rstrip("/").endswith("/tts"):
            body = b""
            while True:
                msg = await receive()
                body += msg.get("body", b"")
                if not msg.get("more_body"):
                    break
            try:
                pedido = json.loads(body or b"{}")
                texto = str(pedido.get("texto") or pedido.get("text") or "")[:4000]
                wav = await asyncio.to_thread(sintetizar, texto, float(pedido.get("velocidade") or 1.0))
                await self._resp(send, 200, wav, b"audio/wav")
            except Exception as e:
                await self._resp(send, 500, json.dumps({"error": str(e)}).encode())
            return

        async def send_cors(message: dict) -> None:
            if message.get("type") == "http.response.start":
                message = dict(message)
                message["headers"] = list(message.get("headers") or []) + CORS
            await send(message)

        await self.app(scope, receive, send_cors)


def _ferramentas_em_threads(limite_s: int = 600) -> None:
    """As ferramentas sao funcoes normais (nao async): o FastMCP corria-as dentro do ciclo principal do servidor. Uma ferramenta
    que ficasse presa (um programa que nao acaba, um site que nao responde) bloqueava TUDO: o chat deixava de ter conectores,
    a app deixava de ver o portatil e a pagina /estado nao abria, ate reiniciar. Agora cada uma corre numa thread propria,
    com limite de tempo; o servidor continua a responder mesmo com uma ferramenta presa."""
    try:
        ferramentas = mcp._tool_manager._tools  # mcp 1.x
    except AttributeError:
        return
    for t in list(ferramentas.values()):
        if getattr(t, "is_async", True):
            continue
        original = t.fn

        async def _em_thread(*a, _orig=original, _nome=t.name, **k):
            try:
                return await asyncio.wait_for(asyncio.to_thread(_orig, *a, **k), limite_s)
            except asyncio.TimeoutError:
                raise RuntimeError(f"A ferramenta {_nome} demorou mais de {limite_s // 60} minutos e foi abandonada "
                                   "(o portatil continua a funcionar). Tenta de novo ou pede de outra forma.")

        functools.update_wrapper(_em_thread, original)
        try:
            t.fn = _em_thread
            t.is_async = True
        except Exception:
            pass


if pessoal:
    pessoal.iniciar(sys.modules[__name__], READ, ACT)


if __name__ == "__main__":
    import uvicorn

    if not CONFIG_PATH.exists():
        print(f"Falta o ficheiro {CONFIG_PATH}")
        sys.exit(1)
    porta = int(cfg().get("porta") or 8765)
    novo_codigo()
    _ferramentas_em_threads()
    try:
        _arrumar_lixo()
    except Exception as e:
        print("arrumar ficheiros:", e)
    app = ChaveDeAcesso(mcp.streamable_http_app())
    print(f"Conectores do Rui a correr em http://0.0.0.0:{porta}/mcp")
    uvicorn.run(app, host="0.0.0.0", port=porta, log_level="warning")
