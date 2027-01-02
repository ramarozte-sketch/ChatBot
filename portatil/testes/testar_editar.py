"""Testa as varias alteracoes de uma vez (github_editar) com um GitHub a fingir: python testar_editar.py"""
import asyncio
import hashlib
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp()
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "conectores"))
import server as S    # noqa: E402

maus = 0


def ok(nome, certo, extra=""):
    global maus
    maus += not certo
    print("OK  " if certo else "MAU ", nome, "" if certo else str(extra)[:900])


FI, commits, arvores = {}, [], {}


class X:
    def __init__(s, j=None):
        s.j, s.content, s.text = j, b"", ""

    def json(s):
        return s.j


def gh(m, p, json=None, params=None, **k):
    import base64
    q = p.split("/", 4)[4] if p.count("/") > 3 else ""
    if p == "/user/repos":
        return X([{"name": "jogo", "full_name": "r/jogo", "default_branch": "main"}])
    if p == "/user":
        return X({"login": "r"})
    if not q:
        return X({"name": "jogo", "full_name": "r/jogo", "default_branch": "main"})
    if m == "PUT":
        FI[q[9:]] = base64.b64decode(json["content"])
        commits.append([q[9:]])
        return X({"commit": {"sha": "c%06d" % len(commits)}})
    if q == "git/trees" and m == "POST":
        arvores["t"] = json["tree"]
        return X({"sha": "t"})
    if q == "git/commits":
        return X({"sha": "novo0001"})
    if q.startswith("git/refs/heads/") and m == "PATCH":
        for f in arvores["t"]:
            FI[f["path"]] = f["content"].encode()
        commits.append([f["path"] for f in arvores["t"]])
        return X({})
    if q.startswith("git/ref/"):
        return X({"object": {"sha": "pai"}})
    if q.startswith("git/commits/"):
        return X({"tree": {"sha": "base"}})
    if q.startswith("git/trees/"):
        return X({"tree": [{"path": a, "sha": hashlib.sha1(b).hexdigest(), "size": len(b), "type": "blob", "mode": "100644"} for a, b in FI.items()]})
    if q.startswith("commits"):
        return X({"sha": "s"} if "/" in q else [])
    raise RuntimeError("GitHub 404: " + m + " " + p)


S.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.json"
S.CONFIG_PATH.write_text('{"token":"t","github_token":"t"}')
S._gh = gh
S._gh_bytes = lambda r, p, ref="": FI[p] if p in FI else (_ for _ in ()).throw(RuntimeError("GitHub 404"))
S._contexto_conversa = lambda: ("c", "Jogo", "app")
S.FICHEIROS_DIR = Path(tempfile.mkdtemp())
A, B, C = "app/src/main/assets/a.js", "app/src/main/java/B.kt", "portatil/x.py"


def limpo():
    FI.clear()
    commits.clear()
    S._POR_ESCREVER.clear()
    FI[A] = b"let a = 1;\r\nlet b = 2;\r\nlet c = 3;\r\n"
    FI[B] = "class B {\n    val é = 1\n    val z = 2\n}\n".encode()
    FI[C] = b"def f():\n    return 1\n"


def ed(*al, **k):
    try:
        r = asyncio.run(S.mcp._tool_manager.call_tool("github_editar", {"repositorio": "r/jogo", "alteracoes": [dict(zip(("caminho", "procurar", "substituir"), a)) for a in al], **k}))
        return str(r)
    except Exception as e:
        return "EXC " + str(e)


limpo()
r = ed((A, "let a = 1;", "let a = 10;"), (A, "let c = 3;", "let c = 30;"), (A, "let a = 10;", "let a = 11;"))
ok("tres trocas no mesmo ficheiro, um commit", len(commits) == 1 and FI[A] == b"let a = 11;\r\nlet b = 2;\r\nlet c = 30;\r\n" and "3 alteracoes" in r, (r, FI, commits))
limpo()
r = ed((A, "let a = 1;", "let a = 5;"), (B, "val z = 2", "val z = 9"))
ok("dois ficheiros, um commit", len(commits) == 1 and sorted(commits[0]) == [A, B] and b"z = 9" in FI[B] and "val é = 1".encode() in FI[B] and FI[A].startswith(b"let a = 5;\r\n"), (r, commits))
limpo()
r = ed((A, "let a = 1;", "let a = 5;"), (A, "nao existe isto", "x"))
ok("uma falha: nao grava, guarda a certa", not commits and "NAO gravei nada: 1 de 2" in r and "nao existe isto" in r and "outras 1" in r, r)
r = ed((A, "let b = 2;", "let b = 7;"))
ok("a seguir so vai a corrigida e grava tudo", len(commits) == 1 and b"a = 5" in FI[A] and b"b = 7" in FI[A], (r, FI[A]))
limpo()
ed((A, "let a = 1;", "let a = 5;"), (A, "nao existe isto", "x"))
r = ed((A, "let a = 1;", "let a = 5;"), (A, "let b = 2;", "let b = 7;"))
ok("se repetir as certas, nao se fazem duas vezes", len(commits) == 1 and b"a = 5" in FI[A] and b"b = 7" in FI[A], (r, FI[A]))
limpo()
r = ed((B, "val z = 2", "val z = 3"))
ok("uma so na lista", len(commits) == 1 and b"z = 3" in FI[B], r)
r = S.github_editar("r/jogo", B, "val z = 3", "val z = 4")
ok("a forma antiga continua a servir", b"z = 4" in FI[B], r)
limpo()
r = ed((A, "let a = 1;", "let a = (1;"), (A, "let b = 2;", "let b = 3;"))
ok("codigo partido nao entra" if S.pessoal and getattr(S.pessoal, "navegador", None) else "sem Chrome nao se verifica o JavaScript", not commits or "Commit" in r, r)
limpo()
r = ed((C, "return 1", "return 1\n  x=2"))
ok("python partido nao entra", not commits and "NAO gravei" in r and "erro de escrita em Python" in r, (r, FI[C]))
r = ed((C, "return 1", "return 2"))
ok("python bom entra", len(commits) == 1 and FI[C] == b"def f():\n    return 2\n", (r, FI[C]))
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    z.writestr("p/a.txt", "um\ndois\n")
    z.writestr("p/b.txt", "tres\n")
limpo()
FI["cod.zip"] = b.getvalue()
r = ed(("cod.zip/p/a.txt", "um", "UM"), ("cod.zip/p/b.txt", "tres", "TRES"))
z = zipfile.ZipFile(io.BytesIO(FI["cod.zip"]))
ok("dentro de um zip, os dois ficam", z.read("p/a.txt") == b"UM\ndois\n" and z.read("p/b.txt") == b"TRES\n", (r, z.read("p/a.txt"), z.read("p/b.txt")))
e = S.mcp._tool_manager._tools["github_editar"].parameters
ok("o modelo so ve a lista", "procurar" not in e["properties"] and e["properties"]["alteracoes"]["type"] == "array" and e["required"] == ["repositorio", "alteracoes"], e)
ok("sem nada para mudar explica", "vazio" in ed() or "faltou" in ed(), ed())

# pc_editar num projeto com pasta "testes": corre mesmo os testes a seguir, e so fica se passarem (reverte sozinho se algo partir)
projetos = Path.home() / "Projetos"
(projetos / "testes").mkdir(parents=True, exist_ok=True)
(projetos / "testes" / "testar_algo.py").write_text(
    "import sys; sys.path.insert(0, '..')\nimport algo\nassert algo.f() > 0, 'f() deve ser positivo'\nprint('TUDO CERTO')\n", encoding="utf-8")
(projetos / "algo.py").write_text("def f():\n    return 1\n", encoding="utf-8")
(projetos / "conectores").mkdir(exist_ok=True)
(projetos / "conectores" / "servidor.py").write_text("x = 1\n", encoding="utf-8")
r = S.pc_editar("algo.py", [{"procurar": "return 1", "substituir": "return 2"}])
ok("corre os testes e fica, se passarem", r.startswith("Alterado") and "passaram" in r and (projetos / "algo.py").read_text() == "def f():\n    return 2\n", r)
r = S.pc_editar("conectores/servidor.py", [{"procurar": "x = 1", "substituir": "x = 2"}])
ok("tambem corre para uma sub-pasta", r.startswith("Alterado") and "passaram" in r, r)
r = S.pc_editar("algo.py", [{"procurar": "return 2", "substituir": "return -1"}])
ok("se os testes passarem a falhar, reverte e nao fica", r.startswith("NAO fica") and "testar_algo.py" in r and (projetos / "algo.py").read_text() == "def f():\n    return 2\n", (r, (projetos / "algo.py").read_text()))
r = S.pc_editar("testes/testar_algo.py", [{"procurar": "TUDO CERTO", "substituir": "TUDO CERTO!"}])
ok("editar o proprio ficheiro de teste nao se testa a si mesmo", r.startswith("Alterado") and "passaram" not in r, r)

# os testes correm em paralelo, nao um a um (senao 6 testes de 1.5s cada demorariam ~9s, nao ~3s)
import time
paralelo = Path.home() / "paralelo" / "testes"
paralelo.mkdir(parents=True, exist_ok=True)
for i in range(6):
    (paralelo / f"testar_p{i}.py").write_text("import time; time.sleep(1.5)\nprint('TUDO CERTO')\n", encoding="utf-8")
t0 = time.time()
passou, relatorio = S._correr_testes(paralelo)
dt = time.time() - t0
ok("6 testes de 1.5s correm em paralelo, nao em ~9s", passou and dt < 6, (dt, relatorio))

# testes que falam a serio com o Ollama/GPU ou abrem um browser verdadeiro ficam so para correr a mao
amao = Path.home() / "amao" / "testes"
amao.mkdir(parents=True, exist_ok=True)
(amao / "testar_ok.py").write_text("print('TUDO CERTO')\n", encoding="utf-8")
(amao / "testar_ia.py").write_text("raise SystemExit('nunca devia correr sozinho')\n", encoding="utf-8")
passou, relatorio = S._correr_testes(amao)
ok("testar_ia.py nao corre sozinho, so o resto da pasta", passou and "testar_ia" not in relatorio and "1 teste" in relatorio, relatorio)

# botao "Correr testes exaustivos" do painel: corre so os 3 "a mao", um de cada vez, e fica em testes-exaustivos.json
exaustivo_raiz = Path.home() / "exaustivo"
(exaustivo_raiz / "testes").mkdir(parents=True, exist_ok=True)
S.PASTA = exaustivo_raiz / "conectores"
(exaustivo_raiz / "testes" / "testar_ia.py").write_text("print('TUDO CERTO')\n", encoding="utf-8")
(exaustivo_raiz / "testes" / "testar_chrome.py").write_text("raise SystemExit('falhou de proposito')\n", encoding="utf-8")
(exaustivo_raiz / "testes" / "testar_cubo.py").write_text("print('TUDO CERTO')\n", encoding="utf-8")
S.TESTES_EXAUSTIVOS = Path(tempfile.mkdtemp()) / "testes-exaustivos.json"
r = S.correr_testes_exaustivos()
ok("corre so os 3 'a mao' e regista quem falhou", not r["a_correr"] and r["testar_ia.py"]["ok"] and not r["testar_chrome.py"]["ok"] and r["testar_cubo.py"]["ok"] and "testar_chrome.py" in r["resumo"], r)
ok("fica gravado em testes-exaustivos.json", "testar_chrome.py" in S.TESTES_EXAUSTIVOS.read_text(encoding="utf-8"))

print("\nTUDO CERTO" if not maus else f"\n{maus} FALHAS", flush=True)
os._exit(1 if maus else 0)
