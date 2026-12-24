# -*- coding: utf-8 -*-
"""Espaco em disco do portatil: mede para onde vai o espaco e mostra-o na app e na pagina /estado/disco-pagina.
So le tamanhos e nomes: nunca apaga nem abre ficheiros. A medicao corre num programa a parte (python espaco.py --medir),
com prioridade baixa, para os conectores continuarem a responder."""
from __future__ import annotations

import heapq
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PASTA = Path(__file__).resolve().parent
RESULTADO = PASTA / "espaco.json"
PROGRESSO = PASTA / "espaco-progresso.json"
TELEMOVEL = PASTA / "espaco-telemovel.json"
CATEGORIAS = {"ia": "Modelos de IA", "ia_prog": "Programas da IA", "apps": "Aplicações", "pessoais": "Ficheiros pessoais",
              "sistema": "Windows", "caches": "Temporários e caches", "outros": "Outros"}
MIN_PASTA = 150 * 1024 * 1024
NIVEIS, FILHOS = 9, 14


def _n(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def _real(p) -> str:
    """As pastas da IA estao na pasta central e tem atalhos (juncoes) na pasta do utilizador: conta-se o sitio verdadeiro."""
    try:
        r = os.path.realpath(str(p))
        return r[4:] if r.startswith("\\\\?\\") and not r.startswith("\\\\?\\UNC") else r
    except OSError:
        return str(p)


def regras() -> dict:
    """Pasta -> categoria. A pasta mais funda ganha."""
    h, e = Path.home(), os.environ
    local, roam = Path(e.get("LOCALAPPDATA") or h / "AppData/Local"), Path(e.get("APPDATA") or h / "AppData/Roaming")
    sis, dados = e.get("SystemDrive", "C:") + "\\", e.get("ProgramData") or "C:\\ProgramData"
    win = e.get("SystemRoot") or "C:\\Windows"
    r: dict = {}

    def poe(cat, *ps):
        for p in ps:
            if p:
                r[_n(p)] = cat
                r[_n(_real(p))] = cat
    poe("apps", e.get("ProgramFiles"), e.get("ProgramFiles(x86)"), e.get("ProgramW6432"), dados, h / "AppData", sis + "Program Files", sis + "Program Files (x86)", sis + "XboxGames")
    poe("sistema", win, sis + "Recovery", sis + "System Volume Information", sis + "Windows.old", sis + "$WinREAgent", sis + "$Windows.~BT")
    poe("pessoais", *[h / x for x in ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Music", "OneDrive")], e.get("OneDrive"))
    poe("caches", local / "Temp", e.get("TEMP"), local / "pip" / "cache", local / "npm-cache", roam / "npm-cache", h / ".gradle" / "caches", h / ".cache", local / "CrashDumps",
        os.path.join(win, "Temp"), os.path.join(win, "SoftwareDistribution", "Download"), local / "uv" / "cache", local / "Microsoft" / "Windows" / "INetCache")
    try:
        central = (h / "IA-Local-pasta.txt").read_text(encoding="utf-8-sig").strip()
    except OSError:
        central = ""
    poe("ia_prog", central, *[h / x for x in ("open-webui", "ComfyUI", "conectores", "IA-Local-registos", "IA-Local-llamacpp", "IA-Local-basalt", "IA-Local-node", "IA-Local-instalador", ".ollama")],
        local / "Programs" / "Ollama")
    poe("pessoais", h / "IA-Local-ficheiros")
    poe("ia", e.get("OLLAMA_MODELS"), h / ".ollama" / "models", h / "ComfyUI" / "models", h / "IA-Local-llamacpp" / "modelos", h / "IA-Local-llamacpp" / "modelos-q4",
        h / "IA-Local-basalt" / "modelos", h / ".cache" / "huggingface", h / "open-webui" / "data" / "cache")
    return r


# Um modelo pode estar em qualquer pasta: estes tipos de ficheiro, quando sao grandes, sao sempre modelos de IA
_MODELO = (".gguf", ".safetensors", ".basalt", ".ckpt", ".onnx", ".pt", ".pth")


class Medir:
    def __init__(self, regras_: dict, avisar=None):
        self.regras, self.avisar = regras_, avisar or (lambda n: None)
        self.cats: dict = {}
        self.maiores: list = []
        self.n = self.recusadas = self.sxs = 0

    def pasta(self, caminho: str, cat: str, nivel: int = 0):
        """(bytes, filhos grandes) de uma pasta."""
        total, filhos = 0, []
        try:
            it = os.scandir(caminho)
        except OSError:
            self.recusadas += 1
            return 0, []
        with it:
            while True:
                try:
                    x = next(it)
                except StopIteration:
                    break
                except OSError:
                    break
                try:
                    st = x.stat(follow_symlinks=False)
                    tag = getattr(st, "st_reparse_tag", 0)
                    if x.is_symlink() or tag in (0xA0000003, 0xA000000C):   # atalhos para outra pasta: contavam duas vezes
                        continue
                    if x.is_dir(follow_symlinks=False):
                        c = self.regras.get(_n(x.path)) or ("caches" if x.name.lower() == "$recycle.bin" else cat)
                        t, f = self.pasta(x.path, c, nivel + 1)
                        total += t
                        if x.name.lower() == "winsxs":
                            self.sxs += t
                        if t >= MIN_PASTA and nivel < NIVEIS:
                            filhos.append({"n": x.name, "b": t, "c": c, "f": f})
                        continue
                    atr = getattr(st, "st_file_attributes", 0)
                    b = 0 if atr & 0x441000 else st.st_size   # OneDrive so na nuvem: nao ocupa disco
                    self.n += 1
                    if self.n % 20000 == 0:
                        self.avisar(self.n)
                    if not b:
                        continue
                    nome = x.name.lower()
                    c = "sistema" if nivel == 0 and nome in ("pagefile.sys", "hiberfil.sys", "swapfile.sys") else cat
                    if b > 50_000_000 and nome.endswith(_MODELO):
                        c = "ia"
                    total += b
                    self.cats[c] = self.cats.get(c, 0) + b
                    if b >= MIN_PASTA:
                        it_ = (b, x.path, c, int(st.st_mtime))
                        heapq.heappush(self.maiores, it_) if len(self.maiores) < 40 else heapq.heappushpop(self.maiores, it_)
                except (OSError, ValueError):
                    self.recusadas += 1
        filhos.sort(key=lambda f: -f["b"])
        return total, filhos[:FILHOS]


def discos() -> list:
    """[(raiz, total, livre)] dos discos fixos."""
    import shutil
    raizes = []
    if os.name == "nt":
        import ctypes
        for c in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            if ctypes.windll.kernel32.GetDriveTypeW(f"{c}:\\") == 3:
                raizes.append(f"{c}:\\")
    else:
        raizes = ["/"]
    r = []
    for x in raizes:
        try:
            u = shutil.disk_usage(x)
            if u.total > 1_000_000_000:
                r.append((x, u.total, u.free))
        except OSError:
            pass
    return r


def _grava(f: Path, d) -> None:
    t = f.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(t, f)


def _le(f: Path) -> dict:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def medir(raizes: list | None = None, regras_: dict | None = None) -> dict:
    sys.setrecursionlimit(5000)
    t0, r, ds = time.time(), regras() if regras_ is None else regras_, []
    lista = raizes or discos()
    for i, (raiz, total, livre) in enumerate(lista):
        m = Medir(r, lambda n, i=i, raiz=raiz: _grava(PROGRESSO, {"disco": raiz, "i": i + 1, "de": len(lista), "ficheiros": n, "quando": time.time(), "pid": os.getpid()}))
        m.avisar(0)
        b, filhos = m.pasta(raiz, "outros")
        usado = total - livre
        cats = dict(m.cats)
        # Falta: o que o Windows nao deixa ler (pontos de restauro, outras contas). A mais: os ficheiros do WinSxS sao quase todos ligacoes
        # para os do System32, e ha programas comprimidos pelo Windows; primeiro desconta-se o WinSxS, o resto por igual
        falta = usado - sum(cats.values())
        if falta < 0:
            tira = min(-falta, m.sxs, cats.get("sistema", 0))
            cats["sistema"] = cats.get("sistema", 0) - tira
            soma = sum(cats.values())
            if soma > usado:
                cats = {k: v * usado // soma for k, v in cats.items()}
        ds.append({"raiz": raiz, "total": total, "livre": livre, "categorias": {k: v for k, v in cats.items() if v > 0}, "nao_medido": max(0, falta), "pastas": filhos,
                   "maiores": [{"p": p, "b": x, "c": c, "t": q} for x, p, c, q in sorted(m.maiores, reverse=True)[:25]], "ficheiros": m.n, "recusadas": m.recusadas})
    d = {"quando": time.time(), "demorou_s": round(time.time() - t0), "discos": ds}
    _grava(RESULTADO, d)
    try:
        PROGRESSO.unlink()
    except OSError:
        pass
    return d


def a_medir() -> dict:
    p = _le(PROGRESSO)
    return p if p and time.time() - float(p.get("quando") or 0) < 180 else {}


def comecar() -> str:
    if a_medir():
        return "Ja estou a medir o disco."
    _grava(PROGRESSO, {"disco": "", "i": 0, "de": 0, "ficheiros": 0, "quando": time.time()})
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--medir"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)))
    return "A medir o disco do portatil. Demora uns minutos."


def estado() -> dict:
    d, agora = _le(RESULTADO), {r: (t, l) for r, t, l in discos()}
    if not a_medir() and time.time() - float(d.get("quando") or 0) > 86400:
        comecar()
    ds = d.get("discos") or []
    for x in ds:
        if x["raiz"] in agora:
            x["total"], x["livre"] = agora[x["raiz"]]
    if not ds:
        ds = [{"raiz": r, "total": t, "livre": l, "categorias": {}, "nao_medido": t - l, "pastas": [], "maiores": []} for r, (t, l) in agora.items()]
    return {"quando": d.get("quando") or 0, "discos": ds, "a_medir": a_medir() or None, "nomes": CATEGORIAS, "telemovel": _le(TELEMOVEL) or None}


def guardar_telemovel(dados: dict) -> None:
    """Resumo que a app envia (tamanhos por tipo e as maiores apps). Fica so neste portatil."""
    c = dados.get("categorias") if isinstance(dados.get("categorias"), dict) else {}
    apps = [{"n": str(a.get("n"))[:80], "b": int(a.get("b") or 0), "k": int(a.get("k") or 0)} for a in (dados.get("apps") or [])[:25] if isinstance(a, dict)]
    _grava(TELEMOVEL, {"nome": str(dados.get("nome") or "Telemóvel")[:60], "total": int(dados.get("total") or 0), "livre": int(dados.get("livre") or 0), "quando": time.time(),
                       "categorias": {str(k)[:20]: int(v) for k, v in list(c.items())[:12]}, "apps": apps})


PAGINA = r"""<!doctype html><html lang="pt-PT"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Espaço em disco</title><style>
:root{color-scheme:light;--bg:#f5f4ef;--card:#fff;--bd:#e2dfd6;--tx:#1f1e1d;--mu:#5e5d59;--livre:#e8e5dc;--ac:#c96442;--ia:#257de0;--ia_prog:#f47230;--apps:#00b894;--pessoais:#f2a600;--fotos:#f2a600;--sistema:#ee7fac;--caches:#008a17;--videos:#6a4ce2;--audio:#ec4647;--outros:#8f8d86}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#262624;--card:#30302e;--bd:#3f3e3b;--tx:#eceae3;--mu:#b7b4ab;--livre:#45443f;--ac:#d97757;--ia:#338ced;--ia_prog:#e76624;--apps:#00a888;--pessoais:#d28e05;--fotos:#d28e05;--sistema:#e24d8b;--caches:#0aac23;--videos:#9887ef;--audio:#eb6263;--outros:#8f8d86}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.45 system-ui,Segoe UI,sans-serif;padding:20px}main{max-width:1180px;margin:auto}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;margin-bottom:16px}h1{font-size:22px;margin:0}h2{font-size:16px;margin:0}
button{font:inherit;color:var(--tx);background:none;border:1px solid var(--bd);border-radius:10px;padding:8px 14px;cursor:pointer;min-height:40px}button:hover{border-color:var(--ac)}button:disabled{opacity:.55;cursor:default}:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
.duo{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:16px;align-items:start}.c{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:18px;margin-bottom:16px;min-width:0}
.gr{font-size:32px;font-weight:650;line-height:1.15;margin:8px 0 0}.mu{color:var(--mu);font-size:13px}.seg{display:flex;gap:2px;height:28px;margin:14px 0}.seg i{display:block;border-radius:4px;min-width:3px}
.l{display:grid;grid-template-columns:12px 1fr auto 46px;gap:10px;align-items:center;padding:6px 0;border-top:1px solid var(--bd)}.l b{width:12px;height:12px;border-radius:3px}.nu{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.f{display:block;width:100%;text-align:left;border:0;border-top:1px solid var(--bd);border-radius:0;padding:9px 0}.f span{display:flex;justify-content:space-between;gap:12px}.f span em{font-style:normal;overflow-wrap:anywhere}.f u{display:block;height:6px;border-radius:0 3px 3px 0;margin-top:6px;background:var(--mu)}
.cam{display:flex;flex-wrap:wrap;gap:4px;margin:10px 0}.cam button{min-height:32px;padding:3px 10px;font-size:13px}
#dica{position:fixed;pointer-events:none;background:var(--tx);color:var(--card);padding:6px 10px;border-radius:8px;font-size:13px;display:none;z-index:9;max-width:260px}
</style></head><body><main><header><div><h1>Espaço em disco</h1><div class="mu" id="q" role="status">A carregar…</div></div><button id="m">Medir de novo</button></header><div id="v"></div></main><div id="dica"></div><script>
const K=new URLSearchParams(location.search).get('k')||'',$=i=>document.getElementById(i),v=$('v');let D=null,cam={},ult='';
const NT={apps:'Aplicações',fotos:'Fotografias',sistema:'Android e outros',caches:'Caches das aplicações',videos:'Vídeos',audio:'Áudio',outros:'Outros ficheiros'};
const g=b=>b>=1e12?(b/1e12).toLocaleString('pt-PT',{maximumFractionDigits:2})+' TB':b>=1e9?(b/1e9).toLocaleString('pt-PT',{maximumFractionDigits:b>=1e11?0:1})+' GB':Math.round(b/1e6)+' MB';
const e=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
function dica(n,t){n.onpointermove=x=>{const d=$('dica');d.textContent=t;d.style.display='block';d.style.left=Math.min(innerWidth-d.offsetWidth-8,x.clientX+12)+'px';d.style.top=(x.clientY+16)+'px'};n.onpointerleave=()=>$('dica').style.display='none'}
function resumo(tit,tot,livre,cats,nomes,ordem,nota){const c=e('section','c');c.append(e('h2','',tit),e('p','gr',g(livre)+' livres'),e('div','mu','de '+g(tot)+' · '+Math.round((tot-livre)/tot*100)+'% ocupado'));
 const s=e('div','seg'),L=e('div');for(const k of ordem){const b=cats[k]||0;if(b<=0)continue;const i=e('i');i.style.cssText='flex:'+b+' 1 0;background:var(--'+k+')';dica(i,nomes[k]+': '+g(b));s.append(i);const l=e('div','l'),q=e('b');q.style.background='var(--'+k+')';const p=b/tot*100;l.append(q,e('span','',nomes[k]),e('span','nu',g(b)),e('span','nu mu',p<1?'<1%':Math.round(p)+'%'));L.append(l)}
 const i=e('i');i.style.cssText='flex:'+livre+' 1 0;background:var(--livre)';dica(i,'Livre: '+g(livre));s.append(i);c.append(s,L);if(nota)c.append(e('p','mu',nota));return c}
function linhas(c,L,max){for(const x of L){const b=e(x.go?'button':'div','f'),s=e('span');s.append(e('em','',x.n+(x.go?'  ›':'')),e('span','nu',g(x.b)));b.append(s);const u=e('u');u.style.width=Math.max(.6,x.b/max*100)+'%';b.append(u);if(x.s)b.append(e('div','mu',x.s));if(x.go)b.onclick=x.go;c.append(b)}}
function pastas(d){const c=e('section','c'),p=cam[d.raiz]||[];let L=d.pastas,tot=d.total-d.livre-(d.nao_medido||0);for(const n of p){const f=L.find(x=>x.n===n);if(!f)break;L=f.f||[];tot=f.b}
 c.append(e('h2','','Pastas maiores em '+d.raiz),e('div','mu','Carrega numa pasta para ver o que tem dentro.'));const m=e('div','cam');[d.raiz,...p].forEach((n,i)=>{const b=e('button','',n);b.disabled=i===p.length;b.onclick=()=>{cam[d.raiz]=p.slice(0,i);desenha()};m.append(b)});c.append(m);
 if(!L.length)c.append(e('p','mu','Aqui não há pastas com mais de 150 MB.'));linhas(c,L.map(f=>({n:f.n,b:f.b,s:f.c==='outros'?'':D.nomes[f.c],go:(f.f||[]).length?()=>{cam[d.raiz]=[...p,f.n];desenha()}:null})),L.length?L[0].b:1);
 const r=tot-L.reduce((a,f)=>a+f.b,0);if(L.length&&r>1e8)c.append(e('p','mu','Mais '+g(r)+' em ficheiros soltos e pastas pequenas.'));return c}
function desenha(){v.textContent='';const a=e('div','duo'),b=e('div','duo');for(const d of D.discos){const c={...d.categorias};c.outros=(c.outros||0)+(d.nao_medido||0);
  a.append(resumo('Portátil · disco '+d.raiz,d.total,d.livre,c,D.quando?D.nomes:{...D.nomes,outros:'Ocupado (ainda por medir)'},['ia','ia_prog','apps','pessoais','sistema','caches','outros'],D.quando&&d.nao_medido>2e9?'«Outros» inclui '+g(d.nao_medido)+' que o Windows não deixa ler, como pontos de restauro.':''));
  if(D.quando){b.append(pastas(d));if(d.maiores.length){const f=e('section','c');f.append(e('h2','','Ficheiros maiores em '+d.raiz));linhas(f,d.maiores.slice(0,15).map(x=>({n:x.p.split(/[\\/]/).pop(),b:x.b,s:x.p.replace(/[\\/][^\\/]*$/,'')})),d.maiores[0].b);b.append(f)}}}
 const t=D.telemovel;if(t&&t.total){a.append(resumo(t.nome,t.total,t.livre,t.categorias,NT,['apps','fotos','sistema','caches','videos','audio','outros'],'Enviado pela app em '+new Date(t.quando*1000).toLocaleString('pt-PT',{dateStyle:'short',timeStyle:'short'})+'.'));if(t.apps.length){const f=e('section','c');f.append(e('h2','','Aplicações maiores no telemóvel'));linhas(f,t.apps.slice(0,15).map(x=>({n:x.n,b:x.b,s:x.k>5e7?'Cache: '+g(x.k):''})),t.apps[0].b);b.append(f)}}
 else{const c=e('section','c');c.append(e('h2','','Telemóvel'),e('p','mu','Abre «Espaço em disco» na app Chat Local para o telemóvel aparecer aqui.'));a.append(c)}v.append(a,b)}
async function le(){try{const r=await fetch('/estado/disco?k='+encodeURIComponent(K));if(!r.ok)throw 0;D=await r.json();const a=D.a_medir;$('m').disabled=!!a;$('q').textContent=a?'A medir'+(a.disco?' '+a.disco:'')+'… '+(a.ficheiros||0).toLocaleString('pt-PT')+' ficheiros vistos':D.quando?'Medido em '+new Date(D.quando*1000).toLocaleString('pt-PT',{dateStyle:'short',timeStyle:'short'}):'Ainda por medir';
 const z=JSON.stringify([D.quando,D.telemovel&&D.telemovel.quando]);if(z!==ult){ult=z;desenha()}setTimeout(le,a?3000:30000)}catch(x){$('q').textContent='Sem ligação ao portátil. Volto a tentar.';setTimeout(le,8000)}}
$('m').onclick=()=>{$('m').disabled=true;$('q').textContent='A começar…';fetch('/estado/acao?a=disco&k='+encodeURIComponent(K),{method:'POST'}).then(()=>setTimeout(le,800)).catch(()=>{})};le();
</script></body></html>"""

if __name__ == "__main__" and "--medir" in sys.argv:
    try:
        medir()
    finally:
        try:
            PROGRESSO.unlink()
        except OSError:
            pass
