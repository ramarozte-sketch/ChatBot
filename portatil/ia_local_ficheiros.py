"""
title: IA Local - Ficheiros
author: IA Local
description: Quando pedes um ficheiro (jogo, pagina, script...), a IA grava-o no portatil (aba Ficheiros) em vez de despejar o codigo no chat.
version: 1.0
"""
import json
import re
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
    "Quando o utilizador pedir um ficheiro, jogo, pagina, script, aplicacao ou documento final, NAO escrevas o codigo na resposta. "
    "Chama a ferramenta ficheiros_criar com o nome (ex.: snake.html) e o conteudo COMPLETO, sem abreviar nem cortar, e responde so com "
    "uma frase curta a dizer o nome do ficheiro criado e que o encontra na aba Ficheiros. Se a ferramenta nao estiver disponivel, "
    "escreve o ficheiro completo num unico bloco de codigo, ate ao fim."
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
                ids = list(body.get("tool_ids") or [])
                if self.valves.ferramenta_id and self.valves.ferramenta_id not in ids:
                    ids.append(self.valves.ferramenta_id)
                body["tool_ids"] = ids
        except Exception:
            pass
        return body

    def outlet(self, body: dict, __user__: dict | None = None) -> dict:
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
