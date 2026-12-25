# -*- coding: utf-8 -*-
"""Espaco em disco (corre no GitHub, em Windows)."""
import sys, os, tempfile, json, time, subprocess, shutil
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'conectores'))
sys.stdout.reconfigure(encoding='utf-8')
import espaco as E
bad = 0
def ok(n, c, e=''):
    global bad; bad += not c; print('OK ' if c else 'MAU', n, '' if c else str(e)[:900])
d = Path(tempfile.mkdtemp()); E.RESULTADO, E.PROGRESSO, E.TELEMOVEL = d / 'r.json', d / 'p.json', d / 't.json'
MB = 1024 * 1024; t = Path(os.path.realpath(tempfile.mkdtemp())); E.MIN_PASTA = 2 * MB
def fich(p, mb): p = t / p; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'x' * int(mb * MB)); return p
fich('Programas/jogo/a.dat', 5); fich('Pessoal/Fotografias/férias.jpg', 3); fich('Pessoal/pequeno.txt', .5); fich('Pessoal/modelo.gguf', 60); fich('solto.bin', 4)
atalho = t / 'Atalho'
if os.name == 'nt': subprocess.run(['cmd', '/c', 'mklink', '/J', str(atalho), str(t / 'Programas')], check=True, capture_output=True)
else: atalho.symlink_to(t / 'Programas')
r = E.medir([(str(t), 100 * MB, 20 * MB)], {E._n(t / 'Programas'): 'apps', E._n(t / 'Pessoal'): 'pessoais'}); x = r['discos'][0]; c = {k: round(v / MB, 1) for k, v in x['categorias'].items()}
ok('categorias (sem contar o atalho duas vezes)', c == {'apps': 5, 'pessoais': 3.5, 'ia': 60, 'outros': 4}, c); ok('por medir', round(x['nao_medido'] / MB, 1) == 7.5, x['nao_medido'])
ok('pastas', [f['n'] for f in x['pastas']] == ['Pessoal', 'Programas'] and x['pastas'][0]['f'][0]['n'] == 'Fotografias', x['pastas']); ok('maiores', x['maiores'][0]['p'].endswith('modelo.gguf') and x['maiores'][0]['c'] == 'ia', x['maiores'])
x = E.medir([(str(t), 100 * MB, 50 * MB)], {})['discos'][0]; ok('nunca passa do usado', x['nao_medido'] == 0)
E.guardar_telemovel({'nome': 'T', 'total': 10, 'livre': 4, 'categorias': {'apps': 3}, 'apps': [{'n': 'A', 'b': 3}, 'lixo']}); s = E.estado(); ok('estado', s['telemovel']['apps'] == [{'n': 'A', 'b': 3, 'k': 0}] and s['discos'], s['telemovel'])
# jogos: pela pasta da loja, em qualquer disco, mas nunca dentro dos ficheiros pessoais
fich('Programas/Steam/steamapps/common/a.pak', 6); fich('Pessoal/Ubisoft/b.pak', 3); x = E.medir([(str(t), 100 * MB, 1 * MB)], {E._n(t / 'Programas'): 'apps', E._n(t / 'Pessoal'): 'pessoais'})['discos'][0]
ok('jogos', x['categorias'].get('jogos') == 6 * MB, x['categorias'])
# limpar: so o que e antigo, so dentro da pasta, e nunca pelos atalhos
lx = t / 'lixo'; velho = time.time() - 5 * 86400
for n, q in (('velho.tmp', velho), ('sub/velho2.tmp', velho), ('novo.tmp', time.time())): f = fich('lixo/' + n, 1); os.utime(f, (q, q))
fora = fich('fora/importante.txt', 1); os.utime(fora, (velho, velho)); os.utime(lx / 'sub', (velho, velho)); at = lx / 'atalho'
if os.name == 'nt': subprocess.run(['cmd', '/c', 'mklink', '/J', str(at), str(t / 'fora')], check=True, capture_output=True)
else: at.symlink_to(t / 'fora')
real, E.limpaveis = E.limpaveis, lambda: {'temp': {'n': 'T', 'd': '', 'p': [lx], 'dias': 2, 'sim': True}}; med, E.comecar = E.comecar, lambda: ''
if os.name == 'nt': E_ctime = 0   # no Windows a data de criacao tambem conta: os ficheiros acabados de criar ficam
else: E_ctime = 2
ok('limpar: ve sem apagar', E.lista_limpar()[0]['b'] == E_ctime * MB and (lx / 'velho.tmp').exists(), E.lista_limpar())
ok('limpar: chave desconhecida recusada', E.limpar('temp,C:').startswith('Nao limpei') and E.limpar('').startswith('Nao limpei') and (lx / 'velho.tmp').exists())
r = E.limpar('temp'); ok('limpar', (lx / 'novo.tmp').exists() and fora.exists() and (os.name == 'nt' or not (lx / 'velho.tmp').exists() and not (lx / 'sub').exists()), r)
E.limpaveis = lambda: {'falhas': {'n': 'F', 'd': '', 'p': [lx], 'dias': 0, 'sim': True}}; r = E.limpar('falhas'); ok('limpar tudo de uma pasta', not (lx / 'novo.tmp').exists() and fora.exists() and 'Libertei' in r, r)
E.limpaveis, E.comecar = real, med; L = E.lista_limpar(); print('  limpavel:', {x['k']: round(x['b'] / MB) for x in L}); ok('lista verdadeira', len(L) == 5 and all(x['b'] >= 0 for x in L))
pes = str(Path.home() / 'Documents').lower(); ok('nada de pessoal na lista', not any(str(p).lower().startswith(pes) or 'huggingface' in str(p).lower() or 'models' in str(p).lower() for x in real().values() for p in x['p']))
# o disco verdadeiro, no programa a parte
E.MIN_PASTA = 150 * MB
shutil.copy(E.__file__, d / 'espaco.py'); t0 = time.time(); p = subprocess.run([sys.executable, str(d / 'espaco.py'), '--medir'], capture_output=True, text=True, timeout=1500); f = d / 'espaco.json'
ok('disco verdadeiro', p.returncode == 0 and f.is_file() and not (d / 'espaco-progresso.json').exists(), p.stderr)
for x in json.loads(f.read_text(encoding='utf-8'))['discos']:
    print(f"  {x['raiz']} usado {(x['total']-x['livre'])/1e9:.1f} GB, {x['ficheiros']} ficheiros, por medir {x['nao_medido']/1e9:.1f} GB", {k: round(v / 1e9, 1) for k, v in x['categorias'].items()}, [f"{q['n']} {q['b']/1e9:.1f}" for q in x['pastas'][:6]])
    ok('soma ' + x['raiz'], abs(sum(x['categorias'].values()) + x['nao_medido'] - (x['total'] - x['livre'])) < 1e8)
print(f'demorou {time.time() - t0:.0f} s'); print('Falhas:', bad); sys.exit(1 if bad else 0)
