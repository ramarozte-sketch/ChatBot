"""
Conectores do Rui - servidor MCP (Streamable HTTP) para o modelo local.

Ferramentas: Tesla (Tessie), producao solar (Growatt), TV Sony Bravia,
soundbar Samsung (SmartThings), GitHub e ficheiros do portatil.

Configuracao: config.json na mesma pasta (criado pelo script de instalacao).
Endereco: http://<portatil>:8765/mcp  (protegido pela "token" do config.json)
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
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
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cfg(c: dict) -> None:
    with _lock:
        CONFIG_PATH.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")


def need(key: str, what: str) -> str:
    v = str(cfg().get(key) or "").strip()
    if not v:
        raise RuntimeError(f"Falta configurar {what} ('{key}') no ficheiro {CONFIG_PATH}")
    return v


READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
ACT = ToolAnnotations(readOnlyHint=False, destructiveHint=True)

mcp = FastMCP(
    "Conectores do Rui",
    instructions="Conectores para o Tesla (Tessie), a casa (solar Growatt, TV Sony Bravia, soundbar Samsung), "
                 "o GitHub e os ficheiros do portatil do Rui. Responde em portugues de Portugal.",
    stateless_http=True,
    json_response=True,
)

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


def _gh(method: str, path: str, **kw: Any) -> httpx.Response:
    h = {"Authorization": f"Bearer {need('github_token', 'o token do GitHub')}",
         "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    r = httpx.request(method, GH + path, headers=h, timeout=60, follow_redirects=True, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}")
    return r


@mcp.tool(title="GitHub: repositórios", annotations=READ)
def github_repositorios() -> str:
    """Lista os repositorios do Rui (mais recentes primeiro)."""
    repos = _gh("GET", "/user/repos", params={"per_page": 100, "sort": "pushed"}).json()
    return "\n".join(f"{r['full_name']} ({'privado' if r['private'] else 'publico'})" for r in repos)


@mcp.tool(title="GitHub: listar pasta", annotations=READ)
def github_listar(repositorio: str, pasta: str = "") -> str:
    """Lista ficheiros e pastas de um repositorio (ex.: repositorio='ramarozte-sketch/ChatBot', pasta='app/src')."""
    itens = _gh("GET", f"/repos/{repositorio}/contents/{pasta.strip('/')}").json()
    if isinstance(itens, dict):
        itens = [itens]
    return "\n".join(f"{'[pasta] ' if i['type'] == 'dir' else ''}{i['path']}" for i in itens)


@mcp.tool(title="GitHub: ler ficheiro", annotations=READ)
def github_ler(repositorio: str, caminho: str) -> str:
    """Le o conteudo de um ficheiro de um repositorio."""
    j = _gh("GET", f"/repos/{repositorio}/contents/{caminho.strip('/')}").json()
    if j.get("encoding") == "base64" and j.get("content"):
        texto = base64.b64decode(j["content"]).decode("utf-8", errors="replace")
    else:
        dl = j.get("download_url")
        texto = httpx.get(dl, timeout=60, follow_redirects=True).text if dl else "(ficheiro vazio)"
    return texto[:60000]


@mcp.tool(title="GitHub: estado das compilações", annotations=READ)
def github_compilacoes(repositorio: str) -> str:
    """Ultimas execucoes do GitHub Actions de um repositorio (estado e resultado)."""
    runs = _gh("GET", f"/repos/{repositorio}/actions/runs", params={"per_page": 5}).json().get("workflow_runs", [])
    return "\n".join(
        f"#{r['run_number']} {r['name']} [{r['head_branch']}] {r['status']}/{r.get('conclusion')} - {r['display_title'][:60]} ({r['created_at']})"
        for r in runs
    ) or "Sem execucoes."


@mcp.tool(title="GitHub: erro da última compilação", annotations=READ)
def github_ultimo_erro(repositorio: str) -> str:
    """Linhas com erros do log da ultima compilacao falhada no GitHub Actions."""
    runs = _gh("GET", f"/repos/{repositorio}/actions/runs", params={"status": "failure", "per_page": 1}).json().get("workflow_runs", [])
    if not runs:
        return "Nao ha compilacoes falhadas."
    jobs = _gh("GET", f"/repos/{repositorio}/actions/runs/{runs[0]['id']}/jobs").json().get("jobs", [])
    job = next((j for j in jobs if j.get("conclusion") == "failure"), None)
    if not job:
        return "Nao encontrei o passo que falhou."
    log = _gh("GET", f"/repos/{repositorio}/actions/jobs/{job['id']}/logs").text.splitlines()
    import re
    err = re.compile(r"(?i)(error|exception|failed|e: |unresolved|FAILURE)")
    keep = set()
    for i, l in enumerate(log):
        if err.search(l):
            keep.update(range(max(0, i - 3), min(len(log), i + 6)))
    keep.update(range(max(0, len(log) - 30), len(log)))
    return "\n".join(log[i] for i in sorted(keep))[-20000:]


@mcp.tool(title="GitHub: escrever ficheiro", annotations=ACT)
def github_escrever(repositorio: str, caminho: str, conteudo: str, mensagem: str, ramo: str = "") -> str:
    """Cria ou substitui um ficheiro num repositorio e faz commit (isto lanca a compilacao no Actions)."""
    path = caminho.strip("/")
    params = {"ref": ramo} if ramo else None
    sha = None
    try:
        sha = _gh("GET", f"/repos/{repositorio}/contents/{path}", params=params).json().get("sha")
    except RuntimeError:
        pass
    body: dict[str, Any] = {"message": mensagem, "content": base64.b64encode(conteudo.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    if ramo:
        body["branch"] = ramo
    j = _gh("PUT", f"/repos/{repositorio}/contents/{path}", json=body).json()
    return f"Commit feito: {j.get('commit', {}).get('html_url', '')}"


# ======================================================================
# Ficheiros do portatil (so nas pastas autorizadas)
# ======================================================================
def _roots() -> list[Path]:
    pastas = cfg().get("pastas") or [str(Path.home() / "Projetos")]
    return [Path(p).expanduser().resolve() for p in pastas]


def _safe(caminho: str) -> Path:
    p = Path(caminho).expanduser()
    if not p.is_absolute():
        p = _roots()[0] / p
    p = p.resolve()
    for r in _roots():
        if p == r or r in p.parents:
            return p
    raise RuntimeError("Fora das pastas autorizadas: " + ", ".join(str(r) for r in _roots()))


@mcp.tool(title="PC: pastas autorizadas", annotations=READ)
def pc_pastas() -> str:
    """Pastas do portatil a que os conectores podem aceder."""
    return "\n".join(str(r) for r in _roots())


@mcp.tool(title="PC: listar pasta", annotations=READ)
def pc_listar(pasta: str = "") -> str:
    """Lista o conteudo de uma pasta do portatil (dentro das pastas autorizadas)."""
    p = _safe(pasta) if pasta else _roots()[0]
    if not p.is_dir():
        return "Nao e uma pasta."
    linhas = []
    for f in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:300]:
        linhas.append(("[pasta] " if f.is_dir() else "") + f.name + ("" if f.is_dir() else f"  ({f.stat().st_size} bytes)"))
    return f"{p}\n" + "\n".join(linhas)


@mcp.tool(title="PC: ler ficheiro", annotations=READ)
def pc_ler(caminho: str) -> str:
    """Le um ficheiro de texto do portatil (ate 200 KB)."""
    p = _safe(caminho)
    if p.stat().st_size > 200_000:
        return "Ficheiro demasiado grande (mais de 200 KB)."
    return p.read_text(encoding="utf-8", errors="replace")


@mcp.tool(title="PC: procurar texto", annotations=READ)
def pc_procurar(texto: str, pasta: str = "", extensoes: str = ".kt,.java,.js,.ts,.html,.css,.json,.xml,.md,.py,.txt,.yml,.kts") -> str:
    """Procura um texto nos ficheiros de uma pasta do portatil. Devolve ficheiro:linha."""
    base = _safe(pasta) if pasta else _roots()[0]
    exts = {e.strip().lower() for e in extensoes.split(",") if e.strip()}
    res = []
    for f in base.rglob("*"):
        if len(res) >= 80:
            break
        if not f.is_file() or f.suffix.lower() not in exts or any(x in f.parts for x in (".git", "build", "node_modules", ".gradle")):
            continue
        try:
            for n, l in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if texto.lower() in l.lower():
                    res.append(f"{f}:{n}: {l.strip()[:160]}")
                    if len(res) >= 80:
                        break
        except Exception:
            continue
    return "\n".join(res) or "Nada encontrado."


@mcp.tool(title="PC: escrever ficheiro", annotations=ACT)
def pc_escrever(caminho: str, conteudo: str) -> str:
    """Cria ou substitui um ficheiro de texto no portatil (guarda uma copia .bak do anterior)."""
    p = _safe(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.with_suffix(p.suffix + ".bak").write_bytes(p.read_bytes())
    p.write_text(conteudo, encoding="utf-8")
    return f"Guardado: {p} ({len(conteudo)} caracteres)."


# ======================================================================
# Executar codigo no portatil (com confirmacao na app)
# ======================================================================
def _run(cmd: list, cwd: Path, timeout: int) -> str:
    if not cfg().get("permitir_executar", True):
        return "Executar codigo esta desligado (\"permitir_executar\": false no config.json)."
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=max(5, min(900, int(timeout))))
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or "") if isinstance(e.stdout, str) else ""
        return f"Excedeu o tempo maximo ({timeout} s). Saida parcial:\n{out[-8000:]}"
    partes = [f"Codigo de saida: {p.returncode}"]
    if p.stdout:
        partes.append(p.stdout[-15000:])
    if p.stderr:
        partes.append("ERROS:\n" + p.stderr[-6000:])
    return "\n".join(partes)


@mcp.tool(title="PC: executar comando", annotations=ACT)
def pc_executar(comando: str, pasta: str = "", tempo_max_s: int = 120) -> str:
    """Executa um comando no portatil (PowerShell no Windows) numa pasta autorizada e devolve a saida.
    Util para compilar, testar, correr scripts, git, etc."""
    cwd = _safe(pasta) if pasta else _roots()[0]
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", comando]
    else:
        cmd = ["bash", "-lc", comando]
    return _run(cmd, cwd, tempo_max_s)


@mcp.tool(title="PC: correr Python", annotations=ACT)
def pc_python(codigo: str, pasta: str = "", tempo_max_s: int = 120) -> str:
    """Corre um programa Python no portatil (numa pasta autorizada) e devolve o que ele escreve."""
    cwd = _safe(pasta) if pasta else _roots()[0]
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(codigo)
        nome = f.name
    try:
        return _run([sys.executable, nome], cwd, tempo_max_s)
    finally:
        try:
            os.unlink(nome)
        except OSError:
            pass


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
CORS = [
    (b"access-control-allow-origin", b"*"),
    (b"access-control-allow-headers", b"*"),
    (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
    (b"access-control-expose-headers", b"Mcp-Session-Id"),
]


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
        if token and headers.get("authorization", "") != f"Bearer {token}":
            await self._resp(send, 401, b'{"error":"chave invalida"}')
            return
        path = scope.get("path", "")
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


if __name__ == "__main__":
    import uvicorn

    if not CONFIG_PATH.exists():
        print(f"Falta o ficheiro {CONFIG_PATH}")
        sys.exit(1)
    porta = int(cfg().get("porta") or 8765)
    app = ChaveDeAcesso(mcp.streamable_http_app())
    print(f"Conectores do Rui a correr em http://0.0.0.0:{porta}/mcp")
    uvicorn.run(app, host="0.0.0.0", port=porta, log_level="warning")
