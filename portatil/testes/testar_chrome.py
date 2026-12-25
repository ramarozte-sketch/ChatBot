# -*- coding: utf-8 -*-
"""Testa o conector "Testes no Chrome" com um Chrome ou Edge verdadeiro (corre no GitHub, em Windows)."""
import sys,os,json,tempfile,time,asyncio,threading,http.server
casa=tempfile.mkdtemp(); from pathlib import Path
Path.home=staticmethod(lambda: Path(casa))   # sem mudar USERPROFILE: no Windows o Chrome precisa do verdadeiro para arrancar
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','conectores'))
sys.stdout.reconfigure(encoding='utf-8')
import server as S, pessoal as P, navegador as N
from pathlib import Path
S.CONFIG_PATH=Path(casa)/'config.json'; S.CONFIG_PATH.write_text('{"token":"t","aceitar_acoes_web":"auto"}')
S._ferramentas_em_threads()
bad=0
def ok(n,c,e=''):
    global bad; bad+=not c; print('OK ' if c else 'MAU',n,str(e)[:900] if not c else '')
def tool(n,**a):
    try: return str(asyncio.run(S.mcp._tool_manager.call_tool(n,a)))
    except Exception as e: return 'EXC '+str(e)
D=S.FICHEIROS_DIR/S._contexto_conversa()[0]; D.mkdir(parents=True,exist_ok=True)
(D/'app.html').write_text('''<!doctype html><meta charset=utf-8><title>Cockpit de teste</title><h1>Início</h1>
<label>Nome <input id=nome></label><input type=password placeholder="Palavra-passe"><select aria-label="Tema"><option>Claro</option><option value=e>Escuro</option></select>
<label><input type=checkbox id=ac>Aceito</label><button onclick="document.getElementById('r').textContent='Olá '+nome.value+(ac.checked?' (aceite)':'')">Entrar</button>
<button onclick="naoExiste()">Definições</button><button onclick="if(confirm('Tens a certeza?'))r.textContent='apagado'">Apagar tudo</button><button id=t onclick="setTimeout(()=>r.textContent='Chegou tarde',900)">Lento</button>
<a href="https://example.com/fora">Fora</a><a href="http://127.0.0.1:11434/api/tags">Ollama</a><p id=r>vazio</p><div style="height:3000px"></div><p>Rodapé</p>''',encoding='utf-8')
r=tool('chrome_testar',url='app.html',passos='1. escrever: Nome = Rui\n- marcar: Aceito\nescolher: Tema = Escuro\nclicar: Entrar\nver: olá rui (aceite)\nescrever: Palavra-passe = segredo99\nvalor: Nome = Rui\ntítulo: Cockpit\nnão ver: apagado\nclicar: Lento\nesperar: Chegou tarde\ndeslizar: fim\ncaptura: fundo\nsem erros',nome='Entrada')
ok('teste completo',r.startswith('PASSOU: 15 de 15'),r); ok('senha tapada','segredo99' not in r,r); ok('nao guarda teste com senha','Nao guardei' in r,r); ok('capturas',len(list(D.glob('*.jpg')))==2 and 'fundo' in r,r)
r=tool('chrome_testar',url='app.html',passos='ver: Isto não existe\nclicar: Definições\nsem erros\nclicar: Botão fantasma\nver: Início',nome='Com falhas')
ok('apanha falhas','FALHOU: 2 de 6' in r and 'naoExiste is not defined' in r and 'nao encontrei «Botão fantasma»' in r and '[1] campo: Nome' in r and 'ficaram 1 passos' in r,r)
r=tool('chrome_testar',url='app.html'); ok('explorar','«Definições»' in r and 'Apagar tudo' not in r.split('O que se pode')[0].replace('nao toquei',''),r)
r=tool('chrome_testar',url='app.html',passos='clicar: Apagar tudo\nnao ver: apagado\naceitar janelas\nclicar: Apagar tudo\nver: apagado'); ok('confirmacoes recusadas ate se pedir',r.startswith('PASSOU') and 'Recusei-a' in r,r)
for a,t in (('Fora','example.com nao esta na lista'),('Ollama','servico interno')):
    r=tool('chrome_testar',url='app.html',passos=f'clicar: {a}\nesperar: 1'); ok('bloqueia '+a,t in r,r)
for u,t in (('https://example.com','nao esta na lista'),('http://127.0.0.1:8765/estado','servico interno'),('file:///etc/passwd','ficheiros criados nas conversas'),('javascript:alert(1)','invalido'),('http://169.254.169.254/x','nao esta na lista'),('http://localhost:11434.evil.com/','invalido'),('nada.html','Nao ha nenhum ficheiro')):
    r=tool('chrome_testar',url=u,passos='ver: x'); ok('recusa '+u,t in r,r)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        if s.path=='/sai': s.send_response(302); s.send_header('Location','http://127.0.0.1:18188/' if 0 else 'http://foo.invalid.test/x'); s.end_headers(); return
        c=404 if s.path=='/falta.js' else 200; b=b'<title>Local</title><p>Servidor vivo</p><script src=/falta.js></script><a href=/sai>Sai</a>'; s.send_response(c); s.send_header('Content-Type','text/html'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s,*a): pass
threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1',18123),H).serve_forever,daemon=True).start()
r=tool('chrome_abrir',url='localhost:18123',tamanho='telemovel'); ok('abrir local','Servidor vivo' in r and '404 em' in r and '[1] ligacao: Sai' in r,r)
r=tool('chrome_fazer',passos='clicar: 1\nesperar: 1'); ok('reencaminhar para fora','foo.invalid.test' in r and 'nao esta na lista' in r or 'about:blank' in r or 'chrome-error' in r,r)
r=tool('chrome_testes_guardados'); ok('lista',r.count('\n- ')+r.startswith('- ')==1 and 'Com falhas' in r,r)
tool('chrome_testar',url='app.html',passos='ver: Início',nome='Simples')
r=tool('chrome_testes_guardados',nome='todos'); ok('repetir todos',r.startswith('1 de 2 testes'),r)
r=tool('chrome_testes_guardados',nome='com falhas',apagar=True); ok('apagar','Apaguei' in r and 'Com falhas' not in tool('chrome_testes_guardados'),r)
r=tool('chrome_testar',url='app.html',passos='dançar: muito'); ok('passo desconhecido','Nao percebi o passo' in r,r)
P.conectores_guardar({'id':'chrome','campos':{'chrome_sites':'https://ramarozte-sketch.github.io/x, *.exemplo.pt','chrome_visivel':'não'}})
ok('sites',N._sites()==['ramarozte-sketch.github.io','exemplo.pt'] and not N.permitido('https://a.exemplo.pt/') and N.permitido('https://maexemplo.pt') and N.permitido('https://exemplo.pt.mau.com'),N._sites())
ok('experimentar','pronto' in P.testar_conector('chrome'),'')
P.conectores_guardar({'id':'chrome','ligado':False}); ok('desligado','desligado' in tool('chrome_abrir',url='app.html'))
# codigo dos projetos: escrita e arranque
import zipfile,io
J="""<!doctype html><meta charset=utf-8><button onclick="jogar()">Jogar</button><div id=f style="display:none;width:90px;height:90px">FOGO</div>
<script src="motor.js"></script><script>
function jogar(){ document.getElementById('f').style.display='block'; }
function disparar(){ if(motor){ let x=1; x++; } }
document.getElementById('f').addEventListener('touchstart',()=>disparar());
</script>"""
ok('escrita boa',not N.erros_codigo('a.html',J)); x=N.erros_codigo('a.html',J.replace('x++; }','x++;')); ok('escrita partida','end of input' in x and 'function disparar' in x,x)
ok('recusa partir',S._verificar_codigo('a.html',J.encode(),J.replace('x++; }','x++;'))[0].startswith('NAO gravei'))
class Z:
    status_code=200
    def __init__(s,b): s.content=b
    def json(s): return {'sha':'abcdef123'}
def app(html,medir=None,toques=''):
    b=io.BytesIO(); z=zipfile.ZipFile(b,'w')
    for n,c in (('app/src/main/assets/j.html',html),('app/src/main/java/M.kt','w.loadUrl("file:///android_asset/j.html")'),('app/src/main/AndroidManifest.xml','landscape'),('.github/workflows/a.yml','- run: curl -fL https://unpkg.com/m.js -o app/src/main/assets/motor.js')): z.writestr('r-1/'+n,c)
    z.close(); g,h=S._gh,S.httpx.get; S._gh=lambda *a,**k:Z(b.getvalue()); S.httpx.get=lambda *a,**k:Z(b'var motor=1')
    a=S._achar_repo; S._achar_repo=lambda p:{'full_name':'r/x','size':9}
    try: return S._experimentar_projeto({'full_name':'r/x','size':9},'a') if medir is None else S.github_experimentar('x',medir,toques)
    finally: S._gh,S.httpx.get,S._achar_repo=g,h,a
x=app(J); ok('app boa','sem erros' in x and '3 toques' in x,x); x=app(J.replace('let x','const x')); ok('erro ao disparar','FOGO' in x and 'constant variable' in x and 'j.html, linha 4' in x,x)
# jogo que nao se ve: o menu esta bem e nao ha erros de codigo
G="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><style>body{margin:0;overflow:hidden;background:#000}#c{position:fixed;inset:0;width:100%;height:100%}button{position:fixed;top:5px;left:5px}</style>
<canvas id=c></canvas><button onclick="this.remove();ativo=true">JOGAR</button><script>
const x=c.getContext('2d'), CAM={desvio:0}; let ativo=false, k=0, hud=60;
c.width=innerWidth*devicePixelRatio; c.height=innerHeight*devicePixelRatio; x.scale(devicePixelRatio,devicePixelRatio);
function cobra(){ x.fillStyle='#3e6'; for(let i=0;i<9;i++) x.fillRect(40+i*22+k%60, 150+CAM.desvio, 20, 20); }
function ciclo(){ k++; x.fillStyle='#001'; x.fillRect(0,0,innerWidth,innerHeight);
if(ativo){ CAM.desvio = hud / 2;
cobra(); } requestAnimationFrame(ciclo); } ciclo();
</script>"""
x=app(G); ok('jogo que se ve','aparece no ecra' in x and 'ATENCAO' not in x,x)
x=app(G.replace('hud / 2','-hud * 0.5 * innerHeight')); ok('jogo fora do ecra','ATENCAO' in x and 'VAZIA' in x and 'cobra (j.html, linha 5)' in x and 'CAM.desvio = -' in x and 'linha 7' in x,x)
x=app(G.replace('width:100%;height:100%',''),'({ativo, d: CAM.desvio})'); ok('canvas sem tamanho no CSS','junta width:100%' in x and 'medir = {"ativo": true, "d": 30}' in x and 'experiencia-' in x,x)
x=app(G,'while(1){}'); ok('medir sem fim','5 segundos' in x,x)
S._MEDIDO.clear(); r=[app(G,m) for m in ('ativo','k','ativo ','k','ativo','k')]
ok('mesma medida so duas vezes',all('medir =' in x for x in r[:4]) and all('NAO REPETI' in x and 'medir =' in x for x in r[4:]),r[4])
r=[app(G,f'k+{i}') for i in range(12)]; ok('no maximo 12 no mesmo codigo','medir =' in r[7] and 'NAO MEDI' in r[8] and 'maximo 12' in r[6],r[6:9])
S._MEDIDO.clear()
x=app(G.replace('<script>','<div id=capa class=ver style="position:fixed;inset:0;z-index:9"></div><script>',1),'ativo','JOGAR'); ok('botao tapado','PROBLEMA' in x and 'JOGAR' in x and 'tapado por div#capa.ver' in x and 'medir = false' in x,x)
S._MEDIDO.clear()
x=app(G.replace('cobra(); }','}').replace('>JOGAR<','>Cor<')); ok('quadro vazio de proposito','ATENCAO' not in x,x)
ok('pasta do teste volta a fechar',N.permitido('file:///C:/x/j.html' if os.name=='nt' else 'file:///tmp/j.html')!='')
# comandos no portatil: programas deixados em segundo plano, perguntas e tempo esgotado
win=os.name=='nt'
def cmd(c,s): 
    t=time.time(); return S.pc_executar(c,casa if False else '',s),time.time()-t
S.save_cfg({**S.cfg(),'pastas':[casa]})
x,d=cmd("Write-Output 'Olá'; Start-Process -NoNewWindow ping -ArgumentList '-n','40','127.0.0.1'" if win else 'echo Olá; sleep 40 &',60); ok('programa em segundo plano nao prende',d<25 and 'de saida: 0' in x,(d,x))
x,d=cmd("Write-Output comecei; ping -n 60 127.0.0.1" if win else 'echo comecei; sleep 60',6); ok('para no tempo certo',d<20 and 'Parei o comando' in x and 'comecei' in x,(d,x))
x,d=cmd("git clone https://github.com/ramarozte-sketch/nao-existe-xyz.git",60); ok('git nao fica a perguntar',d<50 and 'Parei' not in x,(d,x))
x,d=cmd("Read-Host 'Nome'" if win else 'read -p Nome x; echo fim',30); ok('perguntas nao prendem',d<20,(d,x))
# as chaves nunca chegam a conversa
S.save_cfg({**S.cfg(),'github_token':'segredo-abc-123','tessie_token':'outra"chave\\x9'})
for c in ('Get-Content C:\\Users\\Miguel\\conectores\\config.json','Select-String -Path C:\\Users\\Miguel\\conectores\\*.json -Pattern token','cmdkey /list','git credential fill','type C:/x/conectores/config.json','gc ~/.git-credentials','$env:GITHUB_TOKEN'):
    ok('recusa '+c[:30],'protegidas' in S.pc_executar(c),c)
ok('python recusa','protegidas' in S.pc_python("print(open(r'C:\\\\Users\\\\M\\\\conectores\\\\config.json').read())"))
for c in ('git status','echo config.json','npm run build','Get-Content conectores.txt'): ok('deixa '+c,not S._PROCURA_CHAVES.search(c))
try: S.pc_ler(str(S.CONFIG_PATH)); ok('ler recusa',False)
except RuntimeError as e: ok('ler recusa','protegidas' in str(e))
x=S.pc_procurar('segredo',str(S.CONFIG_PATH.parent)); ok('procurar nao mostra','segredo-abc' not in x,x)
x,_=cmd("echo 'a segredo-abc-123 b github_pat_ABCDEFGHIJKLMNOPQRSTUV0123'",20); ok('saida tapada','segredo-abc' not in x and 'github_pat' not in x and '***' in x,x)
x,_=cmd("echo 'fatal: could not read Username for https://github.com: terminal prompts disabled'",20); ok('aponta o conector','github_escrever' in x,x)
# repositorio acabado de criar
class R:
    def __init__(s,c,j): s.status_code,s._j,s.text=c,j,json.dumps(j)
    def json(s): return s._j
feitos=[]
def http(m,u,**k):
    if '/git/trees/' in u: return R(409,{'message':'Git Repository is empty.'})
    if m=='PUT': feitos.append(u); return R(201,{'commit':{'sha':'abcdef1234'}})
    return R(200,{'default_branch':'main','full_name':'x/arma3d'})
S.httpx.request=http; S.save_cfg({**S.cfg(),'github_token':'t'})
ok('repositorio vazio','esta vazio' in S.github_listar('x/arma3d')); x=S.github_escrever('x/arma3d','README.md','ola','inicio'); ok('primeiro ficheiro','Commit abcdef1' in x and feitos[0].endswith('/contents/README.md'),x)
N._fio.submit(N._fechar).result(); print('Falhas:',bad,flush=True); os._exit(1 if bad else 0)
