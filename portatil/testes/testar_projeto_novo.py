"""Um jogo Android novo feito pelo chat, com os enganos que o modelo ja cometeu (24/12): python testar_projeto_novo.py"""
import base64
import hashlib
import io
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp()
sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "conectores"), str(Path(__file__).resolve().parent.parent)]
import revisao as R   # noqa: E402
import server as S    # noqa: E402

maus = 0


def ok(nome, certo, extra=""):
    global maus
    maus += not certo
    print("OK  " if certo else "MAU ", nome, "" if certo else str(extra)[:900])


class X:
    def __init__(s, j=None, content=b""):
        s.j, s.content, s.text = j, content, ""

    def json(s):
        return s.j


h = lambda x: hashlib.sha1(x).hexdigest()
agora = lambda menos=0: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - menos))
FI, RUNS, PEDIDOS = {"README.md": b"#"}, [], []
E = {"estado": "completed", "idade": 0}
topo = lambda: h(repr(sorted((k, h(v)) for k, v in FI.items())).encode())


def empurrar():
    if any(k.startswith(".github/workflows/") for k in FI):
        RUNS.append({"id": len(RUNS) + 1, "name": "Compilar APK", "path": ".github/workflows/apk.yml", "head_sha": topo(), "head_branch": "main", "event": "push", "status": E["estado"],
                     "conclusion": "success" if E["estado"] == "completed" else None, "created_at": agora(E["idade"]), "html_url": "https://github.com/r/snake/actions"})


def gh(m, p, json=None, params=None, **k):
    PEDIDOS.append(m + " " + p)
    q = p.split("/", 4)[4] if p.count("/") > 3 else ""
    if p == "/user/repos":
        return X([{"name": "snake", "full_name": "r/snake", "default_branch": "main"}])
    if p == "/user":
        return X({"login": "r"})
    if not q:
        return X({"name": "snake", "full_name": "r/snake", "default_branch": "main", "created_at": agora()})
    if q.startswith("git/trees/"):
        return X({"tree": [{"path": a, "sha": h(b), "size": len(b), "type": "blob"} for a, b in FI.items()]})
    if q.startswith("commits/"):
        return X({"sha": topo(), "files": []})
    if q.startswith("zipball/"):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for a, c in FI.items():
                z.writestr("r-snake-abc/" + a, c)
        return X(content=b.getvalue())
    if m == "PUT":
        FI[q[9:]] = base64.b64decode(json["content"])
        empurrar()
        return X({"commit": {"sha": topo()}})
    if m == "DELETE":
        FI.pop(q[9:])
        empurrar()
        return X({"commit": {"sha": topo()}})
    if q == "actions/runs":
        return X({"workflow_runs": [r for r in RUNS[::-1] if not (params or {}).get("head_sha") or r["head_sha"] == params["head_sha"]]})
    if q.endswith("/artifacts"):
        return X({"artifacts": [{"id": 5, "name": "apk", "expired": False}]})
    if q.endswith("/cancel"):
        return X({})
    if q.startswith("actions/runs/"):
        return X(next(r for r in RUNS if str(r["id"]) == q.split("/")[2]))
    raise RuntimeError("GitHub 404: " + p)


S._gh = gh
S._gh_bytes = lambda r, p, ref="": FI[p] if p in FI else (_ for _ in ()).throw(RuntimeError("GitHub 404"))
S._contexto_conversa = lambda: ("app-1", "Snake", "app")
bom = [True]
S._obter_apk = lambda nome, run=None: "Aqui esta o APK. [ficheiro:c/snake.apk]" if bom[0] else "O projeto r/snake nao tem nenhum APK publicado. Detalhe: snake-debug-apk nao e um APK valido"
S._experimentar_projeto = lambda *a: ""
Y = ".github/workflows/apk.yml"

r = S.github_escrever("snake", "settings.gradle.kts", 'include(":app")', "x")
ok("escreve", "Commit" in r, r)
S.github_escrever("snake", "app/build.gradle.kts", 'plugins { id("com.android.application") version "8.7.0"; id("org.jetbrains.kotlin.android") version "2.0.21" }', "x")
MAN = '<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application/></manifest>'
r = S.github_escrever("", "app/src/main/AndroidManifest.xml", MAN, "x")
ok("sem dizer o repositorio usa o da conversa", "Commit" in r, r)
r = S.github_escrever("snake", "app/src/main/assets/game.html", "", "x")
ok("sem conteudo explica o que fazer", "NAO gravei" in r and "github_editar" in r, r)
r = S.github_escrever("snake", "app/src/main/res/mipmap-hdpi/ic_launcher.png", "iVBORw0KGgo=", "x")
ok("imagem escrita em texto recusada", "NAO gravei" in r and "res/drawable/ic_launcher.xml" in r, r)
ok("gradlew recusado", "NAO gravei" in S.github_escrever("snake", "gradlew", "#!/bin/sh", "x"))
FALSO = "name: Compilar APK\non: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: mkdir -p out && echo apk > out/app-debug.apk\n      - uses: actions/upload-artifact@v4\n        with: {name: snake-debug-apk, path: out}\n"
r = S.github_escrever("snake", Y, FALSO, "x")
ok("compilacao a fingir recusada", "NAO gravei" in r and Y not in FI, r)
r = S.github_escrever("snake", "app/src/main/res/values/strings.xml", "<resources><string></resources>", "x")
ok("XML partido recusado", "NAO gravei" in r and "strings.xml" not in str(list(FI)), r)

r = S._compilar("snake", 5, 0.02)
ok("cria a compilacao que falta", "Compilado com sucesso" in r and FI.get(Y) == S._YAML_APK.encode() and "faltava" in r, r)
FI[Y] = FALSO.encode(); empurrar()
r = S._compilar("snake", 5, 0.02)
ok("compilacao a fingir trocada", FI[Y] == S._YAML_APK.encode() and "nao compilava nada" in r, r)
FI[Y] = S._YAML_APK.replace("gradle assembleDebug", "./gradlew assembleDebug").encode(); FI["gradle/wrapper/gradle-wrapper.jar"] = b"texto"; empurrar()
r = S._compilar("snake", 5, 0.02)
ok("gradlew que nao existe trocado", FI[Y] == S._YAML_APK.encode(), r)
proprio = S._YAML_APK.replace("      - run: gradle", "      - run: curl -L https://x/three.js -o a.js\n      - run: gradle").encode()
FI[Y] = proprio; empurrar(); S._compilar("snake", 5, 0.02)
ok("compilacao com passos proprios fica como esta", FI[Y] == proprio)
FI[Y] = S._YAML_APK.encode(); FI["app/build.gradle.kts"] = FI["app/build.gradle.kts"].replace(b"8.7.0", b"9.0.1"); del FI[Y]
S._compilar("snake", 5, 0.02)
ok("Android 9 leva o Gradle 9", b"9.1.0" in FI[Y], FI[Y])

bom[0] = False
r = S._compilar("snake", 5, 0.02)
ok("sem APK a serio nao diz que compilou", r.startswith("NAO HA APK") and "sucesso" not in r, r)
bom[0] = True
FI["app/src/main/res/mipmap-hdpi/ic_launcher.png"] = b"iVBORw0"; FI["app/src/main/res/x.xml"] = b"<a>"
r = S._compilar("snake", 5, 0.02)
ok("erros vistos antes de compilar", "NAO COMPILEI" in r and "ic_launcher.png" in r and "x.xml" in r, r)
for f in ("app/src/main/res/mipmap-hdpi/ic_launcher.png", "app/src/main/res/x.xml"):
    r = S.github_apagar("snake", f)
ok("apaga ficheiros", "apagado" in r and "app/src/main/res/x.xml" not in FI, r)
ok("nao apaga pastas", "Nao apaguei" in S.github_apagar("snake", "app"))

E["estado"], E["idade"] = "queued", 25 * 60
FI["a.txt"] = b"1"; empurrar()
r = S._compilar("snake", 0.1, 0.02)
ok("fila parada: manda parar", r.startswith("PAROU") and "a espera de vez" in r and not any("/cancel" in p for p in PEDIDOS), r)
E["estado"] = "in_progress"; FI["a.txt"] = b"2"; empurrar()
r = S._compilar("snake", 0.1, 0.02)
ok("compilacao presa: cancela", r.startswith("PAROU") and any("/cancel" in p for p in PEDIDOS), r)
E["idade"] = 60; FI["a.txt"] = b"3"; empurrar()
ok("a decorrer: continua a esperar", S._compilar("snake", 0.1, 0.02).startswith("AINDA A COMPILAR"))
esq = S.mcp._tool_manager._tools["github_escrever"].parameters
ok("o modelo continua a ver os campos obrigatorios", esq["required"] == ["repositorio", "caminho", "conteudo", "mensagem"], esq.get("required"))
ok("png a serio aceite", R.binario_certo("a.png", b"\x89PNG\r\n") and not R.binario_certo("a.png", b"iVBOR"))
print("\n" + ("TUDO CERTO" if not maus else f"{maus} FALHARAM"))
sys.exit(bool(maus))
