# -*- coding: utf-8 -*-
"""Filmes por cenas: perceber o texto, gerar, unir a serio (PyAV), refazer, retomar. O ComfyUI e o modelo de texto sao a fingir."""
import sys,os,json,tempfile,time,io,re,shutil,asyncio
from pathlib import Path
H=tempfile.mkdtemp(); os.environ['HOME']=os.environ['USERPROFILE']=H; AQ=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(AQ)); sys.stdout.reconfigure(encoding='utf-8')
import av, numpy as np
from fractions import Fraction
from PIL import Image
import ia_local_media as M, ia_local_ficheiros as F
wd=Path(H)/'ComfyUI'/'workflows-ia'; wd.mkdir(parents=True); s=(AQ/'Setup-IA.ps1').read_text(encoding='utf-8-sig')
(wd/'wan22-ti2v-5b.json').write_text(re.search(r"wan22-ti2v-5b\.json'\) @'\r?\n(.*?)\r?\n'@",s,re.S)[1],encoding='utf-8')
(Path(H)/'open-webui').mkdir(); shutil.copy(AQ/'ia_local_media.py',Path(H)/'open-webui'/'ia_local_media.py')
maus=0
def ok(n,c,e=''):
    global maus; maus+=not c; print('OK  ' if c else 'MAU ',n,'' if c else str(e)[:900],flush=True)
# ---- perceber o texto
C=lambda t:M._cenas(t)
i,c=C('Quero um filme ao alto. Estilo desenho animado.\nCena 1: Um gato laranja acorda.\nCena 2 (continua): O gato salta da cama.\n\n**Cena 3 (3 segundos)**: O gato come.\nPersonagem: gato laranja com lenço azul')
ok('cenas em linhas',[x['texto'] for x in c]==['Um gato laranja acorda.','O gato salta da cama.','O gato come.'] and [x['segue'] for x in c]==[False,True,True] and [x['quadros'] for x in c]==[121,121,73] and 'ao alto' in i and 'lenço azul' in i,(i,c))
ok('tudo seguido numa linha',[x['texto'] for x in C('Faz um filme. Cena 1: um barco parte. Cena 2: chega a uma ilha. Cena 3: anoitece.')[1]]==['um barco parte.','chega a uma ilha.','anoitece.'],C('Faz um filme. Cena 1: um barco parte. Cena 2: chega a uma ilha. Cena 3: anoitece.'))
ok('numerada',len(C('Vídeo com estas sequências:\n1. um cão corre\n2. o cão nada\n3) o cão dorme')[1])==3); ok('com pontos',len(C('Filme:\n- um cão corre\n- o cão nada')[1])==2)
ok('sequencia, titulo na linha de cima',[x['texto'] for x in C('Sequência 1\num cão corre\nSequência 2\no cão nada')[1]]==['um cão corre','o cão nada'],C('Sequência 1\num cão corre\nSequência 2\no cão nada'))
ok('por omissao ja continua sem precisar de dizer',[x['segue'] for x in C('Filme\nCena 1: açafrão ao vento\nCena 2: o vento para')[1]]==[False,True])
ok('corte explicito corta a continuidade',[x['segue'] for x in C('Filme\nCena 1: açafrão ao vento\nCena 2 (corte, cena nova): outra cidade, de noite')[1]]==[False,False])
for t in ('um gato a correr na praia','explica a parte 1 do livro','1. leite\n2. pão','um carro na cena do crime'): ok('nao e filme: '+t[:20],len(C(t)[1])<2 and not M._pede_filme(t),C(t))
# ---- a fingir
pedidos,feitos,taref=[],[],{'falha':0}
W,Hh=96,64
def mp4(cor,n,hz=0):
    b=io.BytesIO()
    with av.open(b,'w',format='mp4') as o:
        a=o.add_stream('aac',rate=24000) if hz else None
        if hz: a.layout='stereo'
        v=o.add_stream('libx264',rate=24); v.width,v.height,v.pix_fmt=W,Hh,'yuv420p'
        for k in range(n):
            for p in v.encode(av.VideoFrame.from_image(Image.new('RGB',(W,Hh),cor))): o.mux(p)
        for p in v.encode(): o.mux(p)
        if hz:
            N=n*1000; s=(np.sin(np.arange(N)*2*np.pi*hz/24000)*.5).astype('float32')
            for i in range(0,N,1024):
                q=av.AudioFrame.from_ndarray(np.ascontiguousarray(np.stack([s[i:i+1024]]*2)),format='fltp',layout='stereo'); q.sample_rate=24000; q.pts=i; q.time_base=Fraction(1,24000)
                for p in a.encode(q): o.mux(p)
            for p in a.encode(): o.mux(p)
    return b.getvalue()
cores=[(255,0,0),(0,200,0),(0,0,255),(255,255,0),(255,0,255),(0,255,255)]; dados={}
def ex(wf,t,a):
    k=len(feitos); feitos.append(json.loads(json.dumps(wf))); yield ('p',a+' 20s\n'); time.sleep(.3)
    if taref['falha'] and k+1==taref['falha']: raise RuntimeError('placa cheia')
    ltx=wf['1']['class_type']=='UnetLoaderGGUF'; dados[f'v{k}.mp4']=mp4(cores[k%6],wf['8']['inputs']['length'] if ltx else wf['7']['inputs']['length'],(400,800,1600)[k%3] if ltx else 0); yield ('r',[{'filename':f'v{k}.mp4'}])
carregadas=[]
class R:
    status_code=200
    def __init__(s,j): s.j=j
    def json(s): return s.j
    def raise_for_status(s): pass
M._executar=ex; M._bytes=lambda i:dados[i['filename']]; M._carregar_comfy=lambda d:(carregadas.append(d),'x.png')[1]
M.httpx.get=lambda u,**k:R({'CreateVideo':1,'SaveVideo':1}); M.httpx.post=lambda u,**k:R({})
retomas=[]; M._preparar_placa=lambda n:(True,False); M._retomar_qwen=lambda p:retomas.append(p); M._libertar_texto=M._libertar_comfy=lambda:None
real=[False]
def perg(sis,p,*a):
    pedidos.append((sis,p))
    if 'real_person' in sis: return json.dumps({'real_person':real[0],'sexual':False})
    return 'An orange cat with a blue scarf, cartoon style.' if 'look sheet of a short' in sis else 'Prompt for '+p
M._perguntar=perg
conv=[]
def pede(t,conversa='web-app-c1',nova=False):
    if nova: conv.clear()
    feitos.clear(); pedidos.clear(); retomas.clear(); carregadas.clear(); conv.append({'role':'user','content':t})
    r=''.join(M.Pipe()._pipe_sync({'model':'ia_local_media.video','messages':list(conv)},conversa)); conv.append({'role':'assistant','content':r}); return r
def info(f):
    with av.open(str(f)) as e:
        q=[x.to_image().resize((1,1)).getpixel((0,0)) for x in e.decode(video=0)]
    return q
perto=lambda a,b:all(abs(x-y)<40 for x,y in zip(a,b))
V=Path(H)/'Desktop'/'IA Local'/'Videos'; FI=Path(H)/'IA-Local-ficheiros'/'web-app-c1'
TXT='Quero um filme de um gato laranja.\nCena 1 (2 segundos): o gato acorda\nCena 2 (2 segundos, continua): o gato salta\nCena 3 (2 segundos): o gato come'
r=pede(TXT); fs=list(FI.glob('*.mp4')); q=info(fs[0]) if fs else []
ok('gera as 3 cenas e une',len(feitos)==3 and len(fs)==1 and '![filme](data:image/webp' in r and '3 cenas' in r and len(q)==145 and perto(q[10],cores[0]) and perto(q[60],cores[1]) and perto(q[-5],cores[2]),(len(feitos),fs,len(q),r[-600:]))
ok('a cena que continua parte da ultima imagem da anterior (por omissao, todas menos a 1a)','start_image' not in feitos[0]['7']['inputs'] and feitos[1]['7']['inputs'].get('start_image') and feitos[2]['7']['inputs'].get('start_image') and perto(Image.open(io.BytesIO(carregadas[0])).convert('RGB').getpixel((5,5)),cores[0]))
ok('ficha igual em todas as cenas',sum('LOOK SHEET: An orange cat with a blue scarf' in a for a,_ in pedidos)==3 and all(w['7']['inputs']['width']==1280 for w in feitos) and retomas==[True],pedidos)
ok('tempo que falta e cartao da conversa','cerca de' in r and 'ficheiros desta conversa' in r and json.loads((FI/'_conversa.json').read_text(encoding='utf-8'))['origem']=='telemovel',r[:900]); ok('copia leve pequena',len(r)<4_900_000)
r=pede('refaz a cena 2: agora com chuva'); j=M._ultimo_filme('web-app-c1',[]); ok('refaz a cena 2 e tambem a 3, que continua dela',len(feitos)==2 and 'chuva' in j['cenas'][1]['texto'] and 'salta' in j['cenas'][1]['texto'] and j['versao']==2 and len(info(V/j['final']))==145 and '![filme]' in r,(len(feitos),r[-400:]))
ok('refazer apaga do disco a cena e a montagem antigas (nao se acumulam)',len(list((V/j['pasta']).glob('cena-02-*.mp4')))==1 and len(list((V/j['pasta']).glob('cena-03-*.mp4')))==1 and len(list(V.glob(f"{j['pasta']}-v*.mp4")))==1,list(V.glob('*')))
r=pede('refaz a cena 1'); ok('refazer a 1 refaz tambem as que continuam dela (agora todas, por omissao)',len(feitos)==3,len(feitos))
r=pede('Cena 4: o gato adormece'); j=M._ultimo_filme('web-app-c1',[]); ok('acrescenta a cena 4, a continuar por omissao',len(feitos)==1 and len(j['cenas'])==4 and j['cenas'][3]['quadros']==121 and j['cenas'][3]['segue'] and feitos[0]['7']['inputs'].get('start_image'),(len(feitos),r))
r=pede('tira a cena 3'); j=M._ultimo_filme('web-app-c1',[]); ok('tira a cena 3 (a seguinte continua dela, por omissao, e refaz-se)',len(feitos)==1 and [c['texto'][-9:] for c in j['cenas']][2]=='o adormece'[-9:] and len(info(V/j['final']))==217,(len(feitos),r))
r=pede('mostra o filme'); ok('mostra sem gerar nada',not feitos and '![filme]' in r,r[:300]); r=pede('refaz a cena 9'); ok('cena que nao existe',not feitos and 'tem 3 cenas' in r,r)
r=pede('um cao na praia'); ok('outro assunto: video simples',len(feitos)==1 and 'start_image' not in feitos[0]['7']['inputs'] and '10' in feitos[0] ,r[:300])
# falha a meio e retoma
taref['falha']=2; r=pede('Rápido: filme\nCena 1: mar\nCena 2: vento e areia\nCena 3: noite','web-app-c2',True); ok('falha a meio: guarda o que ha','placa cheia' in r and '1 de 3' in r and 'continua' in r and '-parcial' in r and feitos[0]['7']['inputs']['width']==832,r[-700:])
taref['falha']=0; r=pede('continua','web-app-c2'); ok('continua: so as que faltam',len(feitos)==2 and '3 cenas' in r and 'parcial' not in r,(len(feitos),r[-500:]))
# "cria mais duas cenas", sem dizer o que la vai: continua O MESMO filme (nao comeca um novo, com esse texto por prompt, como acontecia antes)
r=pede(TXT,'web-app-c7',True); n0=len(list(V.glob('filme-*/filme.json')))
r=pede('cria mais duas cenas','web-app-c7'); j=M._ultimo_filme('web-app-c7',[])
ok('"mais duas cenas" continua o filme existente, nao comeca outro',len(list(V.glob('filme-*/filme.json')))==n0 and len(j['cenas'])==5 and j['cenas'][3]['segue'] and j['cenas'][4]['segue'] and len(feitos)==2,(len(feitos),j.get('cenas'),r[-400:]))
# pedido aberto, sem numero de cena nem "mais N cenas" ("adiciona uma cena de X", "continua a historia com Y"): tambem continua o mesmo filme
r=pede(TXT,'web-app-c8',True); n0=len(list(V.glob('filme-*/filme.json')))
r=pede('adiciona uma cena de uma tempestade','web-app-c8'); j=M._ultimo_filme('web-app-c8',[])
ok('pedido aberto ("adiciona uma cena de...") continua o filme existente',len(list(V.glob('filme-*/filme.json')))==n0 and len(j['cenas'])==4 and j['cenas'][3]['segue'] and len(feitos)==1,(len(feitos),j.get('cenas'),r[-400:]))
r=pede('continua a história com um final feliz','web-app-c8'); j=M._ultimo_filme('web-app-c8',[])
ok('pedido aberto ("continua a historia com...") tambem continua, nao so "continua" sozinho',len(list(V.glob('filme-*/filme.json')))==n0 and len(j['cenas'])==5 and j['cenas'][4]['segue'] and len(feitos)==1,(len(feitos),j.get('cenas'),r[-400:]))
# a ligacao cai a meio: o filme continua, e a mesma mensagem outra vez nao comeca outro
async def cai():
    feitos.clear(); g=M._em_fundo(M.Pipe()._pipe_sync,{'model':'ia_local_media.video','messages':[{'role':'user','content':TXT}]},'web-app-c3'); t=''
    async for x in g:
        t+=x
        if 'Cena 1 pronta' in t: break
    await g.aclose()
asyncio.run(cai()); n0=len(list(V.glob('filme-*/filme.json'))); conv.clear(); f0=list(feitos); conv.append({'role':'user','content':TXT})
r=''.join(M.Pipe()._pipe_sync({'model':'ia_local_media.video','messages':list(conv)},'web-app-c3')); ok('ligacao caida: segue o mesmo filme',len(list(V.glob('filme-*/filme.json')))==n0 and len(feitos)==3 and 'Cena 1 pronta' in r and '![filme]' in r,(len(feitos),r[-500:]))
time.sleep(1.1); r=pede(TXT,'web-app-c3',True); ok('ja entregue e pedido de novo: filme novo',len(feitos)==3 and len(list(V.glob('filme-*/filme.json')))==n0+1,len(feitos))
# parar
import threading
threading.Timer(.5,lambda:M._FILME.update(parar=True)).start(); r=pede(TXT,'web-app-c4',True); ok('parar guarda o feito','Parei o filme' in r and len(feitos)<3 and '![filme]' not in r,(len(feitos),r[-400:]))
real[0]=True; r=pede(TXT,'web-app-c5',True); ok('pessoa real: nao comeca','pessoa real' in r and not feitos,r); real[0]=False
r=pede('Filme\n'+'\n'.join(f'Cena {k}: mar azul' for k in range(1,23)),'web-app-c6',True); ok('cenas a mais','máximo' in r and not feitos,r)
# chat do portatil: link, e qualquer modelo leva ao gerador
class P: headers={}
ok('pasta da conversa',M._conversa_de(P(),{'chat_id':'abc-123'})=='web-abc-123' and M._conversa_de(type('X',(),{'headers':{'x-ia-local-conversa':'app-12345678'}})(),{})=='web-app-12345678')
r=pede('Filme\nCena 1 (2 segundos): mar\nCena 2 (2 segundos): vento','web-abc-123',True); ok('no portatil da o link do MP4','http://localhost:8765/f/web-abc-123/filme-' in r,r[-500:])
for t,a,e in ((TXT,[],True),('continua',conv,True),('refaz a cena 2 com sol',conv,True),('que horas sao?',conv,False),('continua',[],False),('Resume a cena 1 do livro',[],False)):
    b={'model':'ia_local_auto.auto','metadata':{},'tools':[1],'messages':[*a,{'role':'user','content':t}]}
    ok(f'automatico: «{t[:20]}» {"vai" if e else "nao vai"} para os videos',F._e_filme(b['messages'])==e)
b=asyncio.run(F.Filter().inlet({'model':'ia_local_auto.auto','metadata':{},'tools':[1],'messages':[{'role':'user','content':TXT}]},{'id':'u'},None,None)); ok('o filtro muda o modelo',b['model']=='ia_local_media.video' and 'tools' not in b,b.get('model'))
# ---- com som (LTX-2.3)
def tom(f,t0,t1):
    with av.open(str(f)) as e:
        if not e.streams.audio: return None
        rs=av.AudioResampler(format='flt',layout='mono',rate=24000); x=np.concatenate([y.to_ndarray().ravel() for q in e.decode(audio=0) for y in rs.resample(q)])
    s=x[int(t0*24000):int(t1*24000)]; return round(np.argmax(abs(np.fft.rfft(s)))*24000/len(s)),len(x)/24000
SOM='Filme com som.\nPersonagem: Kaela\nCena 1 (2 segundos): Kaela diz: "Estou pronta"\nCena 2 (2 segundos, continua): o vento sopra\nCena 3 (2 segundos): chove'
r=pede(SOM,'web-app-s0',True); j=M._ultimo_filme('web-app-s0',[]); ok('por instalar: avisa e sai mudo','não está instalado' in r and j['motor']=='wan' and tom(V/j['final'],0,1) is None and len(feitos)==3,r[:900])
ids=lambda:[p['id'] for p in M.Pipe().pipes()]; ok('por instalar: nao aparece no seletor','video_som' not in ids())
m=re.search(r"\$cfgL = @\{ (.*?) \} \| Conv",s)[1]; cfg=dict(re.findall(r"(\w+) = '([^']+)'",m)); (wd/'ltx23.json').write_text(json.dumps(cfg),encoding='utf-8'); ok('instalado: aparece no seletor','video_som' in ids())
r=pede(SOM,'web-app-s1',True); j=M._ultimo_filme('web-app-s1',[]); f=V/j['final']
ok('usa o LTX (cena 3 tambem continua, por omissao)',j['motor']=='ltx' and len(feitos)==3 and feitos[0]['8']['inputs']['width']==640 and '40' not in feitos[0] and feitos[1]['10']['inputs']['video_latent']==['42',0] and feitos[1]['19']['inputs']['video_latent']==['43',0] and feitos[2]['10']['inputs']['video_latent']==['42',0] and feitos[2]['19']['inputs']['video_latent']==['43',0],[list(w) for w in feitos])
ok('som certo em cada cena',[abs(tom(f,a,b)[0]-h)<8 for a,b,h in ((.3,1.8,400),(2.3,3.8,800),(4.4,5.8,1600))]==[True]*3 and abs(tom(f,0,1)[1]-145/24)<.06 and len(info(f))==145,(tom(f,.3,1.8),tom(f,2.3,3.8),tom(f,4.4,5.8)))
ok('diz que o som esta no MP4','com som' in r and 'cópia que vês aqui é muda' in r,r[-600:]); ok('a fala vai tal e qual','"Estou pronta"' in feitos[0]['5']['inputs']['text'] and 'the SOUND' in [a for a,_ in pedidos if 'LOOK SHEET' in a][0],feitos[0]['5'])
r=pede('refaz a cena 3','web-app-s1'); j=M._ultimo_filme('web-app-s1',[]); ok('refazer mantem o motor e o som',len(feitos)==1 and feitos[0]['1']['class_type']=='UnetLoaderGGUF' and tom(V/j['final'],.3,1.8)[0]-400<8,r[-300:])
r=pede('um cao a ladrar na praia, com som','web-app-s2',True); j=M._ultimo_filme('web-app-s2',[]); ok('um video so com som',len(feitos)==1 and j['motor']=='ltx' and feitos[0]['8']['inputs']['length']==121 and 'Vou fazer um vídeo de 5 segundos' in r and '![filme]' in r,r[:500])
r=pede('um cao na praia','web-app-s3',True); ok('sem pedir som: Wan','7' in feitos[0] and feitos[0]['7']['class_type']=='Wan22ImageToVideoLatent',feitos)
conv.clear(); feitos.clear(); r=''.join(M.Pipe()._pipe_sync({'model':'ia_local_media.video_som','messages':[{'role':'user','content':'um cao na praia, ao alto'}]},'web-app-s4')); ok('modelo com som escolhido',feitos[0]['8']['inputs']['height']==640,feitos)
(wd/'wan22-ti2v-5b.json').rename(wd/'x'); r=pede('um cao na praia','web-app-s5',True); ok('so o LTX instalado',feitos and feitos[0]['1']['class_type']=='UnetLoaderGGUF' and F._e_filme([{'role':'user','content':TXT}]),r[:300]); (wd/'x').rename(wd/'wan22-ti2v-5b.json')
for w0,h0 in ((1920,1080),(600,900),(1000,1000)): a,b=M._tamanho_video((lambda q:(Image.new('RGB',(w0,h0)).save(q,'PNG'),q.getvalue())[1])(io.BytesIO()),901120,64); ok(f'LTX {w0}x{h0} -> {a}x{b}',a%64==0==b%64)
sys.path.insert(0,str(AQ/'conectores')); import server as S
fs=S._CATALOGO_COMFY['comfyui:ltx-2.3-som'][3]; bl=s[s.index('$ltxFicheiros = @('):s.index('foreach ($f in $ltxFicheiros)')]
ok('catalogo, instalador e fluxo com os mesmos ficheiros',sorted(Path(x).name for x in fs if 'models/' in x)==sorted(re.findall(r"nome = '([^']+)'",bl))==sorted(cfg.values()) and all(u.endswith('/'+n) for u,n in re.findall(r"url = '([^']+)'; pasta = '[^']+'; nome = '([^']+)'",bl)),(cfg,bl))
print('\nTUDO CERTO' if not maus else f'\n{maus} FALHAS',flush=True); os._exit(1 if maus else 0)
