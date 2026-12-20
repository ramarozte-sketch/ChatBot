"""Logotipo Chatbot IA no chat web (Open WebUI): copia os icones de marca/web para a pasta de onde o Open WebUI
copia os ficheiros estaticos ao arrancar. Corre antes de cada arranque, por isso sobrevive as atualizacoes do Open WebUI.
Uso pessoal (ate 50 utilizadores): permitido pela licenca do Open WebUI (clausula de marca, alinea i)."""
import importlib.util
import shutil
import sys
from pathlib import Path


def main() -> int:
    spec = importlib.util.find_spec("open_webui")
    if not spec or not spec.origin:
        return 0
    base = Path(spec.origin).parent
    src = Path(__file__).resolve().parent / "web"
    if not src.is_dir():
        return 0
    destinos = [d for d in (base / "frontend" / "static", base / "static", base / "build" / "static") if d.is_dir()]
    mudou = 0
    for d in destinos:
        for f in src.iterdir():
            if not f.is_file():
                continue
            alvo = d / f.name
            try:
                if not alvo.exists() or alvo.read_bytes() != f.read_bytes():
                    shutil.copyfile(f, alvo)
                    mudou += 1
            except OSError:
                pass
    # Icone do separador do browser na raiz do frontend
    for raiz in (base / "frontend", base / "build"):
        if (raiz / "favicon.png").exists():
            try:
                shutil.copyfile(src / "favicon.png", raiz / "favicon.png")
            except OSError:
                pass
    if mudou:
        print(f"[marca] logotipo Chatbot IA aplicado ({mudou} ficheiros)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
