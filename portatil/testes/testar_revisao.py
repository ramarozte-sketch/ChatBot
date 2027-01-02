"""Testa a revisao por etapas (github_rever) com um GitHub e um modelo a fingir: python testar_revisao.py"""
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp()
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "conectores"))
import revisao as R   # noqa: E402
import server as S    # noqa: E402

maus = 0


def ok(nome, certo, extra=""):
    global maus
    maus += not certo
    print("OK  " if certo else "MAU ", nome, "" if certo else str(extra)[:900])


KT = '''package pt.jogo

import android.app.Activity
import android.os.Bundle

class Main : Activity() {
    private var forca = 0f
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        lancar()
    }
    private fun lancar() {
        val v = forca * 10
        println(v / divisor())
    }
    private fun divisor(): Int = 0
    fun reiniciar() {
        println("de novo")
    }
}
'''
MAN = '<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application><activity android:name=".Main"/></application></manifest>'
F = {"settings.gradle.kts": "include(\":app\")", "app/build.gradle.kts": 'plugins { id("com.android.application") version "8.7.0"; id("org.jetbrains.kotlin.android") version "2.0.21" }',
     "app/src/main/AndroidManifest.xml": MAN, "app/src/main/java/pt/jogo/Main.kt": KT, ".github/workflows/apk.yml": "name: Compilar APK\non: push\n"}
MAIN = "app/src/main/java/pt/jogo/Main.kt"

# ---------- etapa 1 sozinha ----------
a = R.ligacoes(dict(F))
t = R.lista(a)
ok("funcao por ligar", "reiniciar()" in t, t)
ok("valor que nunca muda", "forca comeca em 0f" in t, t)
ok("so essas duas", len(a) == 2, t)
ok("ids estaveis", [x["id"] for x in a] == [x["id"] for x in R.ligacoes(dict(F))])
b = R.ligacoes({**F, MAIN: KT.replace("lancar()\n    }", "lancar(); reiniciar(); forca = 2f\n    }", 1)})
ok("ligado deixa de avisar", b == [], R.lista(b))
c = R.lista(R.ligacoes({"a.json": "{,}", "b.xml": "<a>", "c.py": "def f(:", "index.html": '<script src="x.js"></script><img src="https://a.b/c.png"><script src="tem.js"></script>', "tem.js": "1"}))
ok("json, xml e python partidos", all(x in c for x in ("a.json", "b.xml", "c.py")), c)
ok("ficheiro pedido que falta", "x.js" in c and "c.png" not in c and "tem.js" not in c, c)
ek = R._escrita({"D.kt": "class D {\n    fun f(): Int {\n        return 1\n    }\n", "E.kt": "class E {\n    fun f(): Int {\n        return 1\n    }\n}\n"}, None)
ok("kotlin com chaveta por fechar", len(ek) == 1 and ek[0]["ficheiro"] == "D.kt", ek)
ok("interpolacao kotlin nao da falso positivo", R._escrita({"F.kt": 'class F {\n    val s = "total: ${a + b}"\n    fun f() {}\n}\n'}, None) == [])
ok("manifesto com classe que falta", ".Main" in R.lista(R.ligacoes({"app/src/main/AndroidManifest.xml": MAN, "A.kt": "class Outra"})))
ok("asset que falta", "assets/som.ogg" in R.lista(R.ligacoes({"A.kt": 'class A { fun onX() { assets.open("som.ogg") } }'})))

# ---------- etapa 3 sozinha ----------
def modelo(sis, ped, maximo):
    if sis == R._SIS:
        return "<think>hum</think>```json\n" + json.dumps({"erros": [
            {"linha": 13, "codigo": "println(v / divisor())", "problema": "divide por zero", "acontece": "fecha-se", "correcao": "usar 1"},
            {"linha": 3, "codigo": "isto nao existe no ficheiro", "problema": "inventado"},
            {"linha": 12, "codigo": "val v = forca * 10", "problema": "duvidoso"}]}) + "\n```" if "divisor(): Int = 0" in ped else '{"erros":[]}'
    return '{"real": %s, "porque": "x"}' % ("true" if "divide por zero" in ped else "false")


r = R.ler(MAIN, {k: v for k, v in F.items()}, modelo)
ok("fica so a suspeita com prova", len(r) == 1 and r[0]["linha"] == 14 and "divide por zero" in r[0]["texto"], r)
ok("resposta estragada nao conta", R.ler(MAIN, F, lambda *_: "nao sei") == [])
g = ["x" * 60] * 1200
ps = R._bocados(g)
ok("ficheiro grande em partes, sem buracos", len(ps) > 2 and all(ps[i + 1][0] <= ps[i][0] + len(ps[i][1]) for i in range(len(ps) - 1)) and ps[-1][0] + len(ps[-1][1]) == 1200)

# ---------- a prova que mede o modelo ----------
def perfeito(sis, ped, maximo):
    if sis != R._SIS:
        return '{"real": true}'
    alvo = next((x for x in R.PROVAS if x[2].split("\n")[1].strip() in ped and x[2].split("\n")[0] in ped), None)
    return json.dumps({"erros": [{"linha": 1, "codigo": alvo[3], "problema": "p"}] if alvo and alvo[3] else []})


p = R.prova(perfeito)
ok("prova: modelo perfeito", (p["vistos"], p["falsos"], p["falhas"]) == (5, 0, 0), p)
p = R.prova(lambda s, q, m: '{"real": true}' if s != R._SIS else json.dumps({"erros": [{"linha": 4, "codigo": q.rstrip().split("\n")[-3][5:].strip() or "xxxxxxx", "problema": "p"}]}))
ok("prova: modelo que inventa", p["falsos"] >= 2, p)
S.PROVA_REVISAO.parent.mkdir(parents=True, exist_ok=True)
S.PROVA_REVISAO.write_text(json.dumps({"mau": {"falsos": 3, "certos": 4}, "bom": {"falsos": 1, "certos": 4}}))
ok("quem inventa nao trava a revisao", not S._confia("mau") and S._confia("bom") and S._confia("novo"))
S._PASSOS.clear()

# ---------- etapa 4 sozinha ----------
ach, bem = R.resultado_uso("APP x\nOK ao abrir\nFECHOU a carregar em todo o lado\nPILHA java.lang.NullPointerException\nPILHA \tat pt.jogo.Main.onX(Main.kt:9)\n")
ok("queda com a linha do codigo", len(ach) == 1 and "Main.kt:9" in ach[0]["texto"] and bem == ["ao abrir"], ach)


# ---------- tudo junto ----------
class X:
    def __init__(s, j=None, content=b""):
        s.j, s.content, s.text = j, content, ""

    def json(s):
        return s.j


h = lambda x: hashlib.sha1(x).hexdigest()
FI = {k: v.encode() for k, v in F.items()}
est = {"n": 1, "runs": [], "disp": [], "uso": "OK ao abrir\nFECHOU a carregar em todo o lado\nPILHA at pt.jogo.Main.lancar(Main.kt:13)\n", "falha": False, "nega": False, "lento": False}
topo = lambda: h(json.dumps(sorted((k, h(v)) for k, v in FI.items())).encode())


def zipar(d, raiz=""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in d.items():
            z.writestr(raiz + k, v)
    return b.getvalue()


def empurrar():
    est["n"] += 1
    est["runs"].append({"id": est["n"], "name": "Compilar APK", "path": ".github/workflows/apk.yml", "head_sha": topo(), "head_branch": "main", "event": "push", "status": "completed",
                        "conclusion": "failure" if est["falha"] else "success", "created_at": "2026-12-24T10:00:00Z"})


def gh(m, p, json=None, params=None, **k):
    q = p.split("/", 4)[4] if p.count("/") > 3 else ""
    if p in ("/user/repos",):
        return X([{"name": "jogo", "full_name": "r/jogo", "default_branch": "main"}])
    if p == "/user":
        return X({"login": "r"})
    if not q:
        return X({"name": "jogo", "full_name": "r/jogo", "default_branch": "main"})
    if q.startswith("git/trees/"):
        return X({"tree": [{"path": a, "sha": h(b), "size": len(b), "type": "blob"} for a, b in FI.items()]})
    if q.startswith("commits/"):
        return X({"sha": topo(), "files": [{"filename": MAIN}]})
    if q.startswith("zipball/"):
        return X(content=zipar(FI, "r-jogo-abc/"))
    if m == "PUT":
        if est["nega"] and ".github/workflows" in q:
            raise RuntimeError("GitHub 403: Resource not accessible by personal access token")
        FI[q[9:]] = base64.b64decode(json["content"])
        empurrar()
        return X({"commit": {"sha": topo()}})
    if q.endswith("/dispatches"):
        assert "revisao-ia.yml" in q, q
        est["disp"].append(json["inputs"])
        est["runs"].append({"id": 900 + len(est["disp"]), "name": "Revisao " + json["inputs"]["id"], "display_title": "Revisao " + json["inputs"]["id"], "path": ".github/workflows/revisao-ia.yml",
                            "head_sha": topo(), "head_branch": "main", "event": "workflow_dispatch", "status": "in_progress" if est["lento"] else "completed", "conclusion": "success", "created_at": "2026-12-24T11:00:00Z"})
        return X({})
    if q == "actions/runs":
        rs = est["runs"]
        if (params or {}).get("head_sha"):
            rs = [r for r in rs if r["head_sha"] == params["head_sha"]]
        if (params or {}).get("event"):
            rs = [r for r in rs if r["event"] == params["event"]]
        return X({"workflow_runs": rs[::-1]})
    if q.endswith("/artifacts"):
        return X({"artifacts": [{"id": 5, "name": "revisao-ia" if "/9" in q else "apk", "expired": False}]})
    if q == "actions/artifacts/5/zip":
        return X(content=zipar({"resultado.txt": est["uso"], "1-abrir.jpg": b"j"}))
    raise RuntimeError("GitHub 404: " + p)


S._gh = gh
S._gh_bytes = lambda r, p, ref="": FI[p] if p in FI else (_ for _ in ()).throw(RuntimeError("GitHub 404"))
S._obter_apk = lambda nome, run=None: "[ficheiro:c/jogo.apk]"
S._erros_run = lambda *a, **k: "e: Main.kt:3 erro"
S._contexto_conversa = lambda: ("c", "Jogo", "app")
S.FICHEIROS_DIR = Path(tempfile.mkdtemp())
perguntas = []
S._modelo_revisor = lambda: ("qwen-teste", lambda s, p, n: perguntas.append(1) or modelo(s, p, n))
empurrar()
rever = lambda n=0, aceitar="", espera=300: S._rever("jogo", n, aceitar, espera, passo=0.02)


def mudar(novo):
    FI[MAIN] = novo.encode()
    empurrar()


r = rever()
ok("para na etapa 1", "PAROU NA ETAPA 1" in r and "reiniciar" in r and "forca" in r and "passo=1" in r, r)
ident = next(x["id"] for x in R.ligacoes(dict(F)) if "forca" in x["texto"])
r = rever(1, aceitar=f"{ident}: a forca e fixa de proposito nesta versao")
ok("aviso dispensado com razao, o outro fica", "PAROU NA ETAPA 1" in r and "forca" not in r.split("dispensa-a")[0] and "reiniciar" in r, r)
mudar(KT.replace("lancar()\n    }", "lancar(); reiniciar()\n    }", 1))
est["falha"] = True
mudar(FI[MAIN].decode() + "\n")
r = rever(2)
ok("para na compilacao", "PAROU NA ETAPA 2" in r and "Main.kt:3" in r, r)
est["falha"] = False
mudar(FI[MAIN].decode() + "\n")
r = rever(3)
ok("para na leitura", "PAROU NA ETAPA 3" in r and "divide por zero" in r, r)
n = len(perguntas)
rever(4)
ok("ficheiro igual nao se le outra vez", len(perguntas) == n)
mudar(FI[MAIN].decode().replace("Int = 0", "Int = 1"))
r = rever(4, espera=50)
ok("sem tempo, continua depois", "AINDA A REVER" in r and "etapa 3" in r, r)
r = rever(5)
ok("para no uso real, com a linha", "PAROU NA ETAPA 4" in r and "Main.kt:13" in r, r)
ok("yml da revisao no projeto", FI.get(".github/workflows/revisao-ia.yml") == R.YAML.encode())
d = len(est["disp"])
rever(6)
ok("mesma compilacao nao repete o telemovel", len(est["disp"]) == d)
V3 = "OK ao abrir\nVAZIO 1-abrir\n"
ok("demorou a aparecer nao e avaria", not R.resultado_uso(V3 + "FIM")[0] and "demorou" in " ".join(R.resultado_uso(V3)[1]))
VZ = V3 + "VAZIO 2-usar\nVAZIO 3-voltar\nCONSOLA Uncaught TypeError: THREE is not defined\nFIM\n"
ok("sempre vazio diz a causa", "THREE is not defined" in R.resultado_uso(VZ)[0][0]["texto"])
est["uso"] = VZ
vz = []
for k in range(3):
    mudar(FI[MAIN].decode() + f"// tentativa {k}\n")
    vz.append(rever(6))
ok("1.a vez: resolve", "PAROU NA ETAPA 4" in vz[0] and "MESMO" not in vz[0], vz[0])
ok("2.a vez: avisa que nao resolveu", "MESMO problema da vez anterior" in vz[1], vz[1])
ok("3.a vez: para e pergunta", "Para aqui" in vz[2] and "3.a vez" in vz[2], vz[2])
est["uso"] = "OK ao abrir\nOK a carregar em todo o lado\nFIM\n"
est["lento"] = True
mudar(FI[MAIN].decode() + "// certo\n")
r = S._rever("jogo", 6, "", 61, passo=30)
ok("telemovel ocupado: espera", "AINDA A REVER" in r and "etapa 4" in r, r)
est["lento"] = False
est["runs"][-1]["status"] = "completed"
d = len(est["disp"])
r = rever(7)
ok("completa", "REVISAO COMPLETA" in r and "jogo.apk" in r and ident in r and "Nao digas que nao tem erros" in r and "1-abrir" in r, r)
ok("fim da revisao", S._fim_passo("rever", r) == r and S._PASSOS["c"]["texto"] == "Revisto e pronto", S._PASSOS)
S._fim_passo("compilar", "A COMPILACAO FALHOU (x)")
ok("falha a vista", S._PASSOS["c"]["erro"] and "falhou" in S._PASSOS["c"]["texto"])
ok("nao pediu outro telemovel", len(est["disp"]) == d)
ok("depois disso compilar nao pede revisao", "FALTA A REVISAO" not in S._compilar("jogo", 5, 0.02))
import time as _t   # noqa: E402
novo = {"full_name": "r/outro", "created_at": _t.strftime("%Y-%m-%dT%H:%M:%SZ")}
ok("projeto novo pede revisao", "github_rever com projeto='outro'" in S._falta_rever(novo, "abc"))
ok("projeto antigo nunca revisto nao incomoda", S._falta_rever({**novo, "created_at": "2024-01-01T00:00:00Z"}, "abc") == "")
FI.pop(".github/workflows/revisao-ia.yml")
est["nega"] = True
mudar(FI[MAIN].decode() + "// 2\n")
r = rever(8)
ok("sem permissao diz que nao experimentou", "FEITA SO EM PARTE" in r and "NAO FEITO" in r and "Workflows" in r, r)
# ---------- em paralelo, pausa e so o que mudou ----------
est["nega"] = False
grande = KT.replace("lancar()\n    }", "lancar(); reiniciar()\n    }", 1).replace("Int = 0", "Int = 1").rstrip()[:-1] + "".join(f"    fun conta{i}(): Int = {i} + conta{i + 1}()  // {'x' * 60}\n" for i in range(900)) + "    fun conta900(): Int = reiniciar().hashCode()\n    init { conta0() }\n}\n"
ordem = []
def ouvir(s, p, n):
    ordem.append("ler" if s == R._SIS else "contraprova")
    ordem.append(len(est["disp"]))
    return modelo(s, p, n)
S._modelo_revisor = lambda: ("qwen-teste", ouvir)
d = len(est["disp"])
mudar(grande)
r = rever(10)
ok("o telemovel virtual arranca antes da leitura", "REVISAO COMPLETA" in r and ordem and ordem[1] == d + 1 and len(est["disp"]) == d + 1, (r, ordem, d))
tudo = ordem.count("ler")
ordem.clear()
mudar(grande.replace("= 450 + conta451", "= 451 + conta451"))
r = rever(11)
ok("so rele a parte que mudou", "REVISAO COMPLETA" in r and tudo > 2 and 1 <= ordem.count("ler") <= 2, (tudo, ordem, r))
ok("linhas a reler: a que mudou e a que tinha achado", R.por_reler(list("abcdef"), list("abXcdeZf"), [{"linha": 4}]) == {2, 4, 6}, R.por_reler(list("abcdef"), list("abXcdeZf"), [{"linha": 4}]))
est["lento"] = True
cancelados = []
gh0 = S._gh
S._gh = lambda m, p, **k: (cancelados.append(p), X({}))[1] if p.endswith("/cancel") else gh0(m, p, **k)
e0 = S.revisao.Estado(S.REVISOES, "r/jogo")
e0.d["lidos"][MAIN]["voltas"] = 0
e0.gravar()
mudar(grande.replace("fun divisor(): Int = 1", "fun divisor(): Int = 0"))
r = rever(12)
ok("leitura com erros larga o telemovel virtual", "PAROU NA ETAPA 3" in r and len(cancelados) == 1 and not S.revisao.Estado(S.REVISOES, "r/jogo").d["uso"].get("id"), (r, cancelados))
S._gh = gh0
mudar(grande + "\n// pausa\n")
import threading   # noqa: E402
import asyncio     # noqa: E402
threading.Timer(1.0, S.pausar_revisao).start()
t0 = _t.time()
r = asyncio.run(S.github_rever("jogo", 13))
ok("o Rui escreveu: a revisao larga e guarda", "AINDA A REVER" in r and _t.time() - t0 < 20 and not S._a_rever.locked(), (r, _t.time() - t0))
est["lento"] = False
est["runs"][-1]["status"] = "completed"
r = asyncio.run(S.github_rever("jogo", 14))
ok("e depois continua de onde ia", "REVISAO COMPLETA" in r, r)
ok("sem revisao a correr, pausar nao faz nada", "nenhuma" in S.pausar_revisao() and not S._PARAR_REVISAO.is_set())
FI.clear()
FI["jogo.zip"] = zipar({**F, "index.html": "<img src='falta.png'>"}, "jogo/")
r = rever(9)
ok("projeto dentro de um zip", "jogo.zip/jogo/" in r and "falta.png" in r, r)
print("\n" + ("TUDO CERTO" if not maus else f"{maus} FALHARAM"))
sys.exit(bool(maus))
