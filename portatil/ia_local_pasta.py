"""
title: Ficheiros
author: IA Local
version: 1.1
description: Abre no Explorador do portatil a pasta dos ficheiros gerados nesta conversa (ou a pasta geral).
icon_url: data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJjdXJyZW50Q29sb3IiIHN0cm9rZS13aWR0aD0iMiIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIiBzdHJva2UtbGluZWpvaW49InJvdW5kIj48cGF0aCBkPSJNMyA3YTIgMiAwIDAgMSAyLTJoNGwyIDJoOGEyIDIgMCAwIDEgMiAydjhhMiAyIDAgMCAxLTIgMkg1YTIgMiAwIDAgMS0yLTJ6Ii8+PC9zdmc+
"""
# Botao "Ficheiros" por baixo de cada resposta do chat web: abre a pasta IA-Local-ficheiros\web-<conversa> no portatil.

import json
import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path.home() / "IA-Local-ficheiros"


def _pasta_chat(chat: str) -> str:
    limpo = lambda c: "web-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", c).strip("-._") or "x")[:40]
    try:   # conversa comecada no telemovel: os ficheiros estao na pasta dela
        par = json.loads((Path.home() / "IA-Local-pessoal" / "conversas.json").read_text(encoding="utf-8")).get(chat)
        if par and not (RAIZ / limpo(chat)).is_dir():
            return limpo("app-" + par)
    except (OSError, ValueError):
        pass
    return limpo(chat)


class Action:
    def __init__(self):
        pass

    async def action(self, body: dict, __user__=None, __event_emitter__=None, __event_call__=None):
        chat = str(body.get("chat_id") or "")
        RAIZ.mkdir(parents=True, exist_ok=True)
        d = RAIZ / _pasta_chat(chat) if chat else RAIZ
        tem = d.is_dir() and any(f.is_file() and not f.name.startswith("_") for f in d.iterdir())
        alvo = d if tem else RAIZ
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer.exe", str(alvo)])
            msg = ("Pasta desta conversa aberta no Explorador do portatil" if tem
                   else "Esta conversa ainda nao tem ficheiros: abri a pasta com todos os ficheiros gerados")
            tipo = "success"
        except Exception as e:
            msg, tipo = f"Nao consegui abrir a pasta: {e}", "error"
        if __event_emitter__:
            await __event_emitter__({"type": "notification", "data": {"type": tipo, "content": msg + f" ({alvo})"}})
