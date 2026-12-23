# -*- coding: utf-8 -*-
"""Modos de energia a partir dos conectores (corre no GitHub, em Windows, depois do testar_energia.ps1)."""
import sys, os, tempfile, json, asyncio
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'conectores'))
sys.stdout.reconfigure(encoding='utf-8')
import server as S
S.CONFIG_PATH = Path(tempfile.mkdtemp()) / 'config.json'; S.CONFIG_PATH.write_text('{"token":"t"}')
bad = 0
def ok(n, c, e=''):
    global bad; bad += not c; print('OK ' if c else 'MAU', n, '' if c else str(e)[:600])
print('plano do Windows:', repr(S._plano_windows())); e = S.energia_estado(); print('estado:', e); ok('estado', 'modo' in e and e['legion'] is False, e)
S._a_corrente = lambda: True
for m in ('económico', 'desempenho', 'equilibrado'):
    try: r = S.energia_mudar(m)
    except Exception as x: r = 'EXC ' + str(x)
    print('  ', m, '->', r, '| plano', S._plano_windows()); ok(m, 'Legion' in r or 'GAMEZONE' in r or 'Invalid' in r or 'inv' in r.lower(), r)
ok('modo desconhecido', 'desconhecido' in S.energia_mudar('xpto'))
S._a_corrente = lambda: False; ok('bateria', 'ligado a corrente' in S.energia_mudar('performance'))
# um Legion a serio: a tarefa escreve o modo pedido
S._a_corrente = lambda: True; f = Path(tempfile.mkdtemp()) / 'estado.json'; S._ENERGIA_EST = f; atual = [2]
def tarefa(n):
    v = {'ler': 0, 'economico': 1, 'equilibrado': 2, 'desempenho': 3}[n]; atual[0] = v or atual[0]
    f.write_text(json.dumps({'pedido': v, 'modo': atual[0], 'erro': '', 'quando': 1})); return True
S._tarefa_energia = tarefa
r = S.energia_mudar('performance'); ok('legion', r.startswith('Modo Desempenho ligado'), r); e = S.energia_estado(); ok('legion estado', e['modo'] == 'desempenho' and e['legion'], e)
atual[0] = 1; S._energia_lido['t'] = 0; ok('nota o Fn+Q', S.energia_estado()['modo'] == 'economico'); ok('ferramenta', 'Económico' in S.pc_modo_energia())
atual[0] = 255; S._energia_lido['t'] = 0; ok('personalizado', S.energia_estado()['nome'] == 'Personalizado')
print('Falhas:', bad); sys.exit(1 if bad else 0)
