# -*- coding: utf-8 -*-
"""Cubo de Rubik do principio ao fim, com um Chrome verdadeiro e um modelo a fingir: motor, criar, corrigir, experimentar (corre no GitHub, em Windows)."""
import sys,os,json,tempfile,asyncio,shutil,time
from pathlib import Path
casa=tempfile.mkdtemp(); Path.home=staticmethod(lambda: Path(casa))   # sem mudar USERPROFILE: no Windows o Chrome precisa do verdadeiro para arrancar
AQ=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[os.path.join(AQ,'..','conectores'),os.path.join(AQ,'..')]; sys.stdout.reconfigure(encoding='utf-8')
import server as S, pessoal as P, navegador as N, ia_local_ficheiros as F
(Path(casa)/'conectores').mkdir(); shutil.copy(os.path.join(AQ,'..','conectores','cubo3d.js'),Path(casa)/'conectores'/'cubo3d.js')
S.CONFIG_PATH=Path(casa)/'conectores'/'config.json'; S.CONFIG_PATH.write_text('{"token":"t","aceitar_acoes_web":"auto"}'); S._ferramentas_em_threads()
bad=0
def ok(n,c,e=''):
    global bad; bad+=not c; print('OK ' if c else 'MAU',n,str(e)[:1200] if not c else '',flush=True)
def tool(n,**a):
    try: return str(asyncio.run(S.mcp._tool_manager.call_tool(n,a)))
    except Exception as e: return 'EXC '+str(e)
JOGO='''<!doctype html><html lang=pt><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Rubik's Cube 3D</title>
<style>body{margin:0;background:#101626;color:#fff;font:16px system-ui;text-align:center}#cubo{width:100%;height:55vh}button{padding:12px;margin:4px}</style></head><body>
<p>Jogadas: <b id="j">0</b> Tempo: <b id="t">0</b></p><div id="cubo"></div><button id="jogar">Jogar</button><button id="anular">Anular</button><p id="fim"></p>
<script src="cubo3d.js"></script>
<script>
let inicio=0, vitorias=0;
const cubo = new Cubo3D(document.getElementById('cubo'), {
  aoMudar(c, mov) { document.getElementById('j').textContent = c.jogadas; if (mov && !c.bloqueado && !inicio) inicio = Date.now(); },
  aoResolver(c) { vitorias++; document.getElementById('fim').textContent = 'Resolvido em ' + c.jogadas + ' jogadas'; }
});
document.getElementById('jogar').addEventListener('click', () => { inicio = 0; cubo.baralhar(22); });
document.getElementById('anular').addEventListener('click', () => cubo.anular());
setInterval(() => { if (inicio) document.getElementById('t').textContent = Math.round((Date.now() - inicio) / 1000); }, 250);
</script></body></html>'''
pedidos=[]
async def passo(self,c,modelo,conv):
    s='\n'.join(F._texto(m) for m in conv); pedidos.append((modelo,s))
    return (RESP.pop(0) if RESP else ''),'stop'
F.Filter._passo=passo; F._ram_livre_mb=lambda:9000; F._ctx_llama=lambda:131072; F._e_llama=lambda m:'qwen4-q4' if m=='qwen4-q4' else ''; F.Filter._modelo_real=staticmethod(lambda m:'qwen4-q4' if 'auto' in m else m); F._contador_llama=lambda:(lambda s:len(s)//4)
class R:
    status_code,text=200,'{}'
    def __init__(s,j): s.j=j
    def json(s): return s.j
    def raise_for_status(s): pass
vistas=[]
class Cli:
    def __init__(s,**k): pass
    async def __aenter__(s): return s
    async def __aexit__(s,*a): return False
    async def get(s,u,**k): return R({'models':[{'name':'qwen3.5:9b'}]} if 'tags' in u else {})
    async def post(s,u,**k):
        if 'ficheiro-criar' in u: n,_,_=S._gravar_ficheiro(k['json']['nome'],k['json']['conteudo'],PASTA,'','telemovel'); return R({'nome':n,'info':{}})
        if u.endswith('/api/chat'): vistas.append(k['json']); return R({'message':{'content':'- As peças do cubo aparecem desalinhadas\n- O botão Jogar está cortado'}})
        return R({})
F.httpx.AsyncClient=Cli
class Req: headers={'x-ia-local-conversa':'app-cubo1'}
PASTA=F._pasta_chat('app-cubo1'); D=S.FICHEIROS_DIR/PASTA
S._contexto_conversa=lambda:(PASTA,'','telemovel')
T=[{'type':'function','function':{'name':'ficheiros_editar','parameters':{}}}]
def pede(t,img=False,antes=(),modelo='qwen4-q4'):
    pedidos.clear(); vistas.clear(); c=[{'type':'text','text':t},{'type':'image_url','image_url':{'url':'data:image/png;base64,AAAA'}}] if img else t
    b=asyncio.run(F.Filter().inlet({'model':modelo,'tools':T,'metadata':{'ia_local_conversa':'app-cubo1'},'messages':[{'role':'system','content':'s'},*antes,{'role':'user','content':c}]},{'id':'u'},None,Req())); return b,'\n'.join(F._texto(m) for m in b['messages'])
fich=lambda: next((f for f in D.glob('*.html')),None) if D.is_dir() else None
# 1. criar
RESP=[JOGO]; b,x=pede('Cria um jogo do cubo de Rubik em 3D para o telemóvel, com cronómetro'); f=fich(); t=f.read_text(encoding='utf-8') if f else ''
ok('a receita vai no pedido',pedidos and 'Cubo3D' in pedidos[0][1] and 'cubo3d.js' in pedidos[0][1],pedidos[:1]); ok('o motor entra na pagina',t.count('/*motor:cubo3d*/')==1 and 'src="cubo3d.js"' not in t and 'Criei o ficheiro' in x,x)
ok('o verificador nao se queixa','ainda encontrou' not in x,x)
# 2. jogar no Chrome
r=tool('ficheiros_experimentar',medir="(async()=>{await cubo.fila;const a=!cubo.resolvido();await cubo.rodar('R U');cubo.anular();await cubo.fila;cubo.repor();cubo.baralhado=true;await cubo.rodar(\"F F'\");return {baralhado:a,vitorias,j:document.getElementById('j').textContent}})()")
ok('joga-se e ganha-se','"baralhado": true' in r and '"vitorias": 1' in r and '"j": "2"' in r and 'ERRO' not in r and '[ficheiro:' in r,r)
r=tool('chrome_testar',url=f.name,passos='tamanho: telemovel\nclicar: Jogar\nesperar: 3\nclicar: Anular\nsem erros'); ok('teste no Chrome',r.startswith('PASSOU'),r)
# 3. alterar: o modelo nao ve o motor e ele continua la
antes=[{'role':'user','content':'Cria um jogo do cubo de Rubik'},{'role':'assistant','content':'Criei o ficheiro: '+f.name}]
RESP=["<<<<<<< PROCURAR\n<button id=\"anular\">Anular</button>\n=======\n<button id=\"anular\">Voltar atrás</button>\n>>>>>>> FIM"]; b,x=pede('Muda o texto do botão Anular para Voltar atrás',antes=antes); t=f.read_text(encoding='utf-8')
ok('altera sem mexer no motor','Voltar atrás' in t and t.count('/*motor:cubo3d*/')==1 and '_applicar' not in t and 'static _rot' not in pedidos[0][1] and 'Alterei so' in x,(x,len(pedidos)))
# 4. captura junta ao pedido, com o modelo das imagens escolhido: descreve, e altera o Qwen4
RESP=["<<<<<<< PROCURAR\n<button id=\"jogar\">Jogar</button>\n=======\n<button id=\"jogar\">Baralhar</button>\n>>>>>>> FIM"]; b,x=pede('As peças estão desalinhadas, corrige',True,antes,'qwen3.5:9b')
ok('imagem: o Qwen4 altera com a descricao',vistas and pedidos and pedidos[0][0]=='qwen4-q4' and 'desalinhadas\n- O botão' in pedidos[0][1] and 'Baralhar' in f.read_text(encoding='utf-8'),(len(vistas),[p[0] for p in pedidos],x))
# 5. pergunta com ferramentas: sabe logo onde esta o ficheiro
b,x=pede('Porque é que o cronómetro às vezes parece atrasado?',antes=antes); ok('diz onde esta o ficheiro',f.name in x and 'ficheiros_editar' in x and b.get('tools'),x)
# 6. jogo antigo, sem o motor: escreve-se de novo com ele, e o antigo fica guardado
velho='<!doctype html><title>Rubik</title><body><button id=a onclick="x()">Rodar</button><script>\n'+'\n'.join(f'function peca{i}(){{return {i}*{i}+{i}}}' for i in range(300))+'\nfunction x(){}\n</script></body></html>'
f.write_text(velho,encoding='utf-8'); RESP=[JOGO]; b,x=pede('As faces não rodam bem, corrige',antes=antes); t=f.read_text(encoding='utf-8')
ok('jogo antigo passa a usar o motor','/*motor:cubo3d*/' in t and 'peca299' not in t and 'peca299' not in pedidos[0][1],x); RESP=[]; b,x=pede('volta à versão anterior',antes=antes); ok('e pode-se voltar atras','peca299' in f.read_text(encoding='utf-8'),x)
# 7. ferramentas de corrigir
r=tool('ficheiros_editar',nome=f.name,alteracoes=[{'procurar':'function peca5(){return 5*5+5}','substituir':'function peca5(){return 505}'},{'procurar':'isto nao existe','substituir':'x'}]); ok('uma troca errada: nao grava nada','NAO gravei' in r and '505}' not in f.read_text(encoding='utf-8'),r)
r=tool('ficheiros_editar',nome='rubik',alteracoes=[{'procurar':'function peca5(){return 5*5+5}','substituir':'function peca5(){return 505}'}]) if 'rubik' in f.name else tool('ficheiros_editar',nome=f.name,alteracoes=[{'procurar':'function peca5(){return 5*5+5}','substituir':'function peca5(){return 505}'}]); ok('altera pelo nome',r.startswith('Alterado') and 'return 505}' in f.read_text(encoding='utf-8') and '[ficheiro:' in r,r)
r=tool('ficheiros_editar',nome=f.name,alteracoes=[{'procurar':'function peca6(){return 6*6+6}','substituir':'function peca6({return 606}'}]); ok('nao grava com a sintaxe partida','return 606' not in f.read_text(encoding='utf-8'),r)
r=tool('pc_escrever',caminho=str(f),conteudo=velho[:4000]); ok('reescrita que perde metade: recusa','NAO gravei' in r and 'funcoes' in r and 'peca299' in f.read_text(encoding='utf-8'),r)
r=tool('pc_editar',caminho=str(f),alteracoes=[{'procurar':'>Rodar<','substituir':'>Virar<'}]); ok('pc_editar',r.startswith('Alterado') and 'Virar' in f.read_text(encoding='utf-8'),r)
r=tool('pc_ler',caminho=f.name); ok('le pelo nome','peca1' in r,r); r=tool('ficheiros_listar'); ok('lista com a pasta',str(D) in r and f.name in r,r)
# 8. pouca RAM: o Chrome fecha
N._ram_livre_mb=lambda:2000; r=tool('chrome_testar',url=f.name,passos='sem erros'); ok('pouca RAM: fecha o Chrome','Fechei o Chrome' in r and not N._e['nav'],r)
N._ram_livre_mb=lambda:9000; tool('chrome_testar',url=f.name,passos='sem erros'); N._e['t']=0; S.libertar_gpu(); [time.sleep(1) for _ in range(40) if N._e['nav']]; ok('libertar tambem fecha o Chrome',not N._e['nav'])
print('\nTUDO CERTO' if not bad else f'\n{bad} FALHAS',flush=True); os._exit(1 if bad else 0)
