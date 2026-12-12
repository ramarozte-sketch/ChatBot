"""
title: IA Local - Ficheiros
author: IA Local
description: Quando pedes um ficheiro (jogo, pagina, script...), a IA grava-o no portatil (aba Ficheiros) em vez de despejar o codigo no chat.
version: 1.2
"""
import json
import re
import time
import urllib.request
from pathlib import Path

from pydantic import BaseModel

CONECTORES = "http://127.0.0.1:8765"
PEDIDO = re.compile(
    r"(ficheiro|jogo|p[aá]gina|html|script|aplica[cç][aã]o|app\b|programa|calculadora|quiz|cria(r)? (um|uma)|faz(er)? (um|uma)|d[aá]-?me (um|uma|o melhor))",
    re.IGNORECASE,
)
BLOCO = re.compile(r"```([a-zA-Z0-9_+-]*)[^\n]*\n(.*?)```", re.DOTALL)
EXT = {"html": "html", "htm": "html", "python": "py", "py": "py", "javascript": "js", "js": "js", "css": "css", "json": "json",
       "kotlin": "kt", "java": "java", "bash": "sh", "sh": "sh", "powershell": "ps1", "ps1": "ps1", "markdown": "md", "md": "md",
       "csv": "csv", "xml": "xml", "sql": "sql", "txt": "txt", "text": "txt", "c": "c", "cpp": "cpp", "yaml": "yml", "yml": "yml"}
INSTRUCAO = (
    "O utilizador pediu um ficheiro (jogo, pagina, script, aplicacao ou documento). Nao uses ferramentas. Escreve o ficheiro COMPLETO, do "
    "principio ao fim, num UNICO bloco de codigo (HTML com CSS e JavaScript no mesmo ficheiro), sem abreviar nem cortar. Faz isto mesmo que "
    "ja tenhas respondido antes a um pedido igual: nunca digas que o ficheiro ja foi criado sem escreveres o codigo. Depois do bloco escreve "
    "so uma frase curta; o sistema grava o ficheiro no portatil e mostra o link."
)


def _token() -> str:
    try:
        return str(json.loads((Path.home() / "conectores" / "config.json").read_text(encoding="utf-8-sig")).get("token") or "")
    except Exception:
        return ""


def _texto(m) -> str:
    c = m.get("content", "")
    if isinstance(c, list):
        c = " ".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return str(c)


def _chat_id(body: dict) -> str:
    md = body.get("metadata") or {}
    return str(md.get("chat_id") or body.get("chat_id") or "")


class Filter:
    class Valves(BaseModel):
        guardar_codigo_longo: bool = True
        linhas_minimas: int = 15
        ferramenta_id: str = "server:mcp:conectores_rui"

    def __init__(self):
        self.valves = self.Valves()

    def inlet(self, body: dict, __user__: dict | None = None) -> dict:
        try:
            msgs = body.get("messages") or []
            ultima = next((m for m in reversed(msgs) if m.get("role") == "user"), None)
            if ultima and PEDIDO.search(_texto(ultima)):
                msgs.insert(0, {"role": "system", "content": INSTRUCAO})
                body["messages"] = msgs
                # Sem ferramentas neste pedido: o modelo escreve o ficheiro e o filtro grava-o (mais fiavel e muito mais rapido,
                # porque as descricoes das ferramentas somavam milhares de tokens a cada pedido)
                body["tool_ids"] = []
        except Exception:
            pass
        return body

    def _guardar_codigo(self, body: dict) -> dict:
        """Rede de seguranca: se a IA mesmo assim despejou um ficheiro inteiro no chat, grava-o e troca-o por um aviso."""
        if not self.valves.guardar_codigo_longo:
            return body
        try:
            msgs = body.get("messages") or []
            if not msgs or msgs[-1].get("role") != "assistant":
                return body
            pedido = next((m for m in reversed(msgs[:-1]) if m.get("role") == "user"), None)
            if not pedido or not PEDIDO.search(_texto(pedido)):
                return body
            texto = _texto(msgs[-1])
            blocos = [b for b in BLOCO.finditer(texto) if b.group(2).count("\n") + 1 >= self.valves.linhas_minimas]
            chat = _chat_id(body)
            token = _token()
            if not blocos and re.search(r"(j[aá] (foi )?criad|est[aá] criad|aba .?ficheiros)", texto, re.IGNORECASE):
                msgs[-1]["content"] = texto + "\n\n\u26A0\uFE0F Nao foi gravado nenhum ficheiro (a resposta nao trouxe o codigo). Pede outra vez: \"escreve o ficheiro completo\"."
                body["messages"] = msgs
                return body
            if not blocos or not chat or not token:
                return body
            b = max(blocos, key=lambda x: len(x.group(2)))
            lang = (b.group(1) or "").lower()
            ext = EXT.get(lang, "txt")
            codigo = b.group(2)
            m = re.search(r"<title>\s*([^<]{2,60}?)\s*</title>", codigo, re.IGNORECASE)
            base = re.sub(r"[^a-z0-9]+", "-", (m.group(1) if m else "ficheiro").lower()).strip("-") or "ficheiro"
            nome = f"{base}.{ext}"
            req = urllib.request.Request(
                f"{CONECTORES}/estado/ficheiro-criar?chat={chat}",
                data=json.dumps({"nome": nome, "conteudo": codigo}).encode("utf-8"),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status != 200:
                    return body
            aviso = f"Ficheiro **{nome}** criado no portatil ({codigo.count(chr(10)) + 1} linhas). Abre-o na aba Ficheiros (app) ou no Painel IA Local."
            novo = texto[: b.start()] + aviso + texto[b.end():]
            msgs[-1]["content"] = novo
            body["messages"] = msgs
        except Exception:
            pass
        return body

    def outlet(self, body: dict, __user__: dict | None = None) -> dict:
        body = self._guardar_codigo(body)
        try:
            # "Aba Ficheiros": se acabou de ser criado um ficheiro nesta conversa, a resposta traz o link da pagina dos ficheiros
            chat = _chat_id(body)
            msgs = body.get("messages") or []
            if chat and msgs and msgs[-1].get("role") == "assistant" and "/f/web-" not in _texto(msgs[-1]):
                pasta = "web-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", chat).strip("-._") or "x")[:40]
                d = Path.home() / "IA-Local-ficheiros" / pasta
                if d.is_dir() and any(f.is_file() and not f.name.startswith("_") and time.time() - f.stat().st_mtime < 300 for f in d.iterdir()):
                    msgs[-1]["content"] = _texto(msgs[-1]) + f"\n\n\U0001F4C1 [Abrir os ficheiros desta conversa]({CONECTORES.replace('127.0.0.1', 'localhost')}/f/{pasta}/)"
                    body["messages"] = msgs
        except Exception:
            pass
        return body
