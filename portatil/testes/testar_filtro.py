"""Testa para onde o filtro do portatil manda cada pedido, numa conversa que trabalha num projeto do GitHub: python testar_filtro.py"""
import os,sys,tempfile,asyncio,json,time
from pathlib import Path
H=tempfile.mkdtemp(); os.environ['HOME']=os.environ['USERPROFILE']=H; sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import ia_local_ficheiros as F
C='app-conv1'
class Req:
    headers={'x-ia-local-conversa':C}
P=Path(H)/'IA-Local-ficheiros'/F._pasta_chat(C); P.mkdir(parents=True)
for n in ('snake-evolution-3d-teste-1-abrir.jpg','snake-evolution-3d-teste-3-voltar.jpg','experiencia-165200.jpg','snake-evolution-3d-2026-12-25-1652.apk'): (P/n).write_bytes(b'\xff\xd8\xff\xe0JFIF'+bytes(3000))
(Path(H)/'IA-Local-registos').mkdir(exist_ok=True)
(Path(H)/'IA-Local-registos'/'repos-conversas.json').write_text(json.dumps({F._pasta_chat(C):'ramarozte-sketch/snake-evolution-3d'}))
(Path(H)/'conectores').mkdir(); (Path(H)/'conectores'/'config.json').write_text('{"token":"t"}')
f=F.Filter()
async def ger(*a,**k): return 'GEROU FICHEIRO\n'*20
for n in ('_gerar','_editar','_rever'): 
    async def x(*a,_n=n,**k): usados.append(_n); return 'x\n'*30
    setattr(f,n,x)
usados=[]
T=[{'type':'function','function':{'name':'github_editar','parameters':{}}}]
HIST=[{'role':'system','content':'Tens acesso a conectores.'},{'role':'user','content':'verifica o jogo no github e compila'},{'role':'assistant','content':'Feito.\n\n[Conectores usados nesta resposta: GitHub: alterar código → Commit abc]'}]
def pede(t,hist=HIST):
    usados.clear()
    b={'model':'qwen4-q4','messages':json.loads(json.dumps(hist))+[{'role':'user','content':t}],'tools':T,'metadata':{}}
    try: r=asyncio.run(f.inlet(b,{'id':'u'},None,Req()))
    except Exception as e: return 'EXC '+repr(e)[:200]
    u=[m for m in r['messages'] if m['role']=='user'][-1]
    return ('COM ferramentas' if r.get('tools') else 'SEM FERRAMENTAS'), 'repo' if 'projeto do GitHub' in str(u['content']) else '-', usados[:], str(r['messages'][-1]['content'])[-160:].replace('\n',' ')
M='Faz isto no jogo: 1) o corpo da cobra deve ser um tubo contínuo, sem espaços; 2) em fitCamera, o desvio vertical deve ser (padTop - padBottom) * 0.5 nos dois sítios; 3) aproxima a câmara para a arena ficar maior, sem cortar os cantos; 4) em drawDust, o primeiro valor deve ser o tempo entre imagens e não o tempo total. No fim, compila.'
maus=0
def ok(n,c,e=''):
    global maus; maus+=not c; print('OK  ' if c else 'MAU ',n,'' if c else str(e)[:600],flush=True)
for t in (M,'Melhora o visual da cobra','Corrige o menu','A cobra não aparece','continua','No jogo muda a cor da cobra para azul'):
    r=pede(t); ok('vai para o repositorio: '+t[:30],r[0]=='COM ferramentas' and r[1]=='repo' and not r[2],r)
for t in ('Que melhorias recomendas?','Escreve um email ao diretor','O jogo já funciona?','Obrigado, está ótimo'):
    r=pede(t); ok('fica como conversa: '+t[:30],r[0]=='COM ferramentas' and r[1]=='-' and not r[2],r)
for t in ('Faz-me um postal de Natal em PDF','Cria um jogo novo de carros'):
    r=pede(t); ok('nao mexe no repositorio: '+t[:30],r[1]=='-',r)
ok('as imagens dos testes nunca sao o ficheiro a alterar',f._base(C,[])==('',''),f._base(C,[])[0])
(P/'quiz.html').write_text('<!doctype html><title>Quiz</title>'+'<p>x</p>\n'*30)
ok('um ficheiro feito aqui continua a ser',f._base(C,[])[0]=='quiz.html')
r=pede('Muda a cor do fundo para azul',HIST[:1]+[{'role':'user','content':'faz um quiz em html'},{'role':'assistant','content':'Criei o ficheiro: quiz.html'}]); ok('e altera-se esse, nao o repositorio',r[1]=='-' and r[2],r)
# pc_editar e MCP (chamada opaca, sem progresso a meio) e pode demorar (corre os testes a seguir): avisa assim que o
# pedido da ferramenta chega no stream, para nao ficar as escuras. Outras ferramentas nao avisam.
class _Estado: pass
class Req2:
    def __init__(self): self.state=_Estado()
def fila(): return {'id':'x','t':time.time(),'visto':time.time(),'dentro':True}
async def avisos_de(nome):
    req,avisos=Req2(),[]
    req.state.ia_fila=fila()
    async def emit(e): avisos.append(e)
    await f._fila_seguir({'choices':[{'delta':{'tool_calls':[{'index':0,'id':'c1','function':{'name':nome,'arguments':''}}]}}]},{},req,emit)
    await f._fila_seguir({'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':'{"caminho"'}}]}}]},{},req,emit)  # so os argumentos, sem nome: nao deve repetir
    return avisos
av=asyncio.run(avisos_de('pc_editar'))
ok('avisa uma vez quando pc_editar e chamado',len(av)==1 and av[0]['data']['description'].startswith('A gravar e a correr os testes') and av[0]['data']['done'] is False,av)
av=asyncio.run(avisos_de('github_editar'))
ok('nao avisa para outras ferramentas',av==[],av)

print('\nTUDO CERTO' if not maus else f'\n{maus} FALHAS',flush=True); os._exit(1 if maus else 0)
