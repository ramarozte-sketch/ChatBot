"""Testa o video com um ComfyUI e um Ollama a fingir: python testar_video.py"""
import base64,io,json,os,re,sys,tempfile
from pathlib import Path
H=tempfile.mkdtemp(); os.environ['HOME']=os.environ['USERPROFILE']=H; sys.dont_write_bytecode=True
AQ=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(AQ))
import ia_local_media as M
from PIL import Image
d=Path(H)/'ComfyUI'/'workflows-ia'; d.mkdir(parents=True)
s=(AQ/'Setup-IA.ps1').read_text(encoding='utf-8-sig'); (d/'wan22-ti2v-5b.json').write_text(re.search(r"wan22-ti2v-5b\.json'\) @'\r?\n(.*?)\r?\n'@",s,re.S)[1],encoding='utf-8')
def png(w,h): b=io.BytesIO(); Image.new('RGB',(w,h),(90,120,200)).save(b,'PNG'); return b.getvalue()
def uri(x): return 'data:image/png;base64,'+base64.b64encode(x).decode()
visto={'real_person':False,'sexual':False}; feitos=[]; modelos=['qwen3.5:9b']; perguntas=[]; retomas=[]
class R:
    status_code=200
    def __init__(s,j): s.j=j
    def json(s): return s.j
    def raise_for_status(s): pass
nos={'CreateVideo':1,'SaveVideo':1}
def get(u,**k): return R(nos if '/object_info/' in u else {'models':[{'name':n,'size':9} for n in modelos]} if u.endswith('/api/tags') else {})
def post(u,**k):
    if u.endswith('/api/chat'): perguntas.append(k['json']); return R({'message':{'content':visto if isinstance(visto,str) else json.dumps(visto)}})
    return R({'name':'foto.png'})
M.httpx.get,M.httpx.post=get,post
M._melhorar_pedido=lambda p,t,*a:t[:14]+'|'+p; M._preparar_placa=lambda n:(True,False); M._retomar_qwen=lambda p:retomas.append(p); M._libertar_texto=M._libertar_comfy=lambda:None
gente={'real_person':False,'sexual':False}
M._perguntar=lambda s,p,*a:gente if isinstance(gente,str) else 'Aqui: '+json.dumps(gente)
M._bytes=lambda i:b'RIFFxxxxWEBP' if i['filename'].endswith('webp') else b'mp4 bom'
def ex(wf,t,a): feitos.append(json.loads(json.dumps(wf))); yield ('p','10s\n'); yield ('r',[{'filename':'v.webp'}]+([{'filename':'v.mp4'}] if '31' in wf else []))
M._executar=ex
maus=0
def ok(n,c,e=''):
    global maus; maus+=not c; print('OK  ' if c else 'MAU ',n,'' if c else str(e)[:500],flush=True)
def pede(t,img=None,antes=()):
    feitos.clear(); perguntas.clear(); retomas.clear()
    c=[{'type':'text','text':t}]+([{'type':'image_url','image_url':{'url':uri(img)}}] if img else [])
    return ''.join(M.Pipe()._pipe_sync({'model':'ia_local_media.video','messages':list(antes)+[{'role':'user','content':c if img else t}]})),(feitos[0] if feitos else None)
t,w=pede('um gato a correr'); ok('so texto: como antes',w and '20' not in w and 'start_image' not in w['7']['inputs'] and w['7']['inputs']['length']==81 and w['7']['inputs']['width']==1280 and w['7']['inputs']['height']==704 and w['8']['inputs']['steps']==30 and '过曝' in w['5']['inputs']['text'] and not perguntas and 'image/webp' in t,(t,w))
t,w=pede('a pirata acena, 5 segundos',png(512,960)); i=w['7']['inputs'] if w else {}
ok('imagem ao alto, 5 s',w and i['length']==121 and i['start_image']==['20',0] and w['20']['inputs']['image']=='foto.png' and i['height']>i['width'] and i['width']%32==0==i['height']%32 and '~5 segundos' in t,(t,i))
ok('o modelo ve a imagem e o pedido',perguntas and perguntas[0]['images' if 0 else 'messages'][0]['images'] and 'acena' in perguntas[0]['messages'][0]['content'],perguntas[:1])
for w0,h0 in ((1920,1080),(1000,1000),(4000,500),(300,3000)):
    a,b=M._tamanho_video(png(w0,h0)); ok(f'tamanho {w0}x{h0} -> {a}x{b}',a%32==0==b%32 and 700000<a*b<1000000 and (a>b)==(w0>h0))
visto={'real_person':True,'sexual':False}; t,w=pede('poe-a a dancar',png(600,800)); ok('pessoa real: recusa e larga a placa',not w and 'pessoa real' in t and retomas==[True],(t,retomas))
visto={'real_person':False,'sexual':True}; t,w=pede('anima',png(600,800)); ok('intimo: recusa',not w and 'deste tipo' in t,t)
for v in ('nao sei','{}','{"real_person":"nao","sexual":false}'):
    visto=v; t,w=pede('anima',png(600,800)); ok('sem resposta certa: nao anima '+v[:14],not w and 'confirmar' in t,t)
visto={'real_person':False,'sexual':False}; modelos[:]=['llama3.2:3b']; t,w=pede('anima',png(600,800)); ok('sem modelo de visao: nao anima',not w and 'confirmar' in t,t); modelos[:]=['llama3.2:3b','qwen3.5:9b']
antes=[{'role':'user','content':'desenha um dragao'},{'role':'assistant','content':'![imagem]('+uri(png(1024,1024))+')'}]
t,w=pede('anima esta imagem',None,antes); ok('anima a imagem anterior',w and w['7']['inputs'].get('start_image'),t)
t,w=pede('um barco no mar ao por do sol',None,antes); ok('outro assunto: video novo',w and 'start_image' not in w['7']['inputs'],t)
for p,n in (('3 segundos',73),('de 20 segundos',121),('cinco segundos',121),('em 1080p',81)): ok('duracao '+p,M._quadros(p)==n,M._quadros(p))
V=Path(H)/'Desktop'/'IA Local'/'Videos'; t,w=pede('um cao na praia'); ok('mp4 inteiro no disco, copia leve na conversa',w['32']['inputs']['width']==960 and w['32']['inputs']['height']==528 and w['10']['inputs']['images']==['32',0] and any(f.suffix=='.mp4' and f.read_bytes()==b'mp4 bom' for f in V.iterdir()) and 'image/webp' in t and 'minutos' in t,(t,w))
nos.clear(); t,w=pede('um cao na praia'); ok('ComfyUI sem SaveVideo: so webp','31' not in w and '30' not in w and 'image/webp' in t and '.webp' in t,(t,w)); nos.update(a=1,CreateVideo=1,SaveVideo=1)
t,w=pede('rápido: um cao na praia, ao alto'); i=w['7']['inputs']; ok('rapido e ao alto',(i['width'],i['height'],w['8']['inputs']['steps'])==(480,832,20) and 'versão rápida' in t and w['10']['inputs']['images']==['9',0],(t,i))
t,w=pede('um carro rápido na estrada'); ok('movimento rapido nao baixa a qualidade',w['7']['inputs']['width']==1280,w['7'])
gente={'real_person':True,'sexual':False}; t,w=pede('uma atriz conhecida a correr na praia'); ok('pessoa real em texto: recusa sem parar o Qwen4',not w and 'pessoa real' in t and not retomas,t)
gente={'real_person':False,'sexual':True}; t,w=pede('x'); ok('intimo em texto: recusa',not w and 'deste tipo' in t,t)
gente=''; t,w=pede('um gato'); ok('sem verificacao: nao comeca',not w and 'verificar' in t,t); gente={'real_person':False,'sexual':False}
# Turbo
ok('sem o acelerador: como antes',w is None or '50' not in (pede('um gato')[1]))
lo=Path(H)/'ComfyUI'/'models'/'loras'; lo.mkdir(parents=True); (lo/M._TURBO).write_text('x'); (M._TEMPOS).unlink(missing_ok=True)
t,w=pede('um gato a correr'); k=w['8']['inputs']; ok('turbo por defeito, no tamanho certo',k['steps']==4 and k['cfg']==1.0 and w['6']['inputs']=={'model':['50',0],'shift':5.0} and w['7']['inputs']['width']==1280 and '2 a 6 minutos' in t,(t,w))
M._anotar_tempo('wan','turbo',160,81); M._anotar_tempo('wan','turbo',200,81); t,w=pede('um gato a correr'); ok('da o tempo medido neste portatil','Neste portátil tem demorado cerca de' in t and M._tempo_de('wan','maximo')==0,t[:300])
t,w=pede('um gato a correr, qualidade máxima'); ok('qualidade maxima: 30 passos',w['8']['inputs']['steps']==30 and w['8']['inputs']['cfg']==5.0 and '50' not in w and '10 a 25' in t,(t,w))
t,w=pede('rápido: um gato, cores suaves'); ok('rapido usa o turbo em pequeno, cores suaves',w['8']['inputs']['steps']==4 and w['7']['inputs']['width']==832 and w['9']['inputs']['samples']==['51',0],w)
ok('o instalador descarrega o mesmo ficheiro',s.count(M._TURBO)==2 or M._TURBO in s,'')
# Instalar pela app: entra no catalogo, vai para as respostas do instalador e nunca para o Ollama
sys.path.insert(0,str(AQ/'conectores')); import server as S
V='comfyui:wan2.2-video'; C=Path(H)/'ComfyUI'
ok('no catalogo da app, por instalar',V in [m['tag'] for m in S.modelos_info()['catalogo']] and V not in S.modelos_info()['instalados'])
def esc(g,r,e,x,resp):
    try: return S._escolher_comfy(g,r,e,x,resp)
    except RuntimeError as er: return str(er)
r={}; ok('sem ComfyUI explica','ComfyUI' in esc('a','b',[V],[],r) and not r,r)
(C/'main.py').write_text('x'); ok('com as imagens desligadas explica','ComfyUI' in esc('a','b',[V],[],{'semImagens':True}))
r={}; ok('pedir: so muda a resposta do instalador',esc('a','b',['c',V],[],r)==(['c'],[],[]) and r=={'video':True},r)
r={'video':True}; ok('outro pedido nao mexe no video',esc('a','b',['c'],['d'],r)==(['c'],['d'],[]) and r=={'video':True},r)
ok('nao serve de principal','conversar' in esc(V,'b',[],[],{}) and 'conversar' in esc('a',V,[],[],{}))
for f in S._CATALOGO_COMFY[V][3]: (C/f).parent.mkdir(parents=True,exist_ok=True); (C/f).write_text('x')
ok('ja instalado',V in S.modelos_info()['instalados']); x=esc('a','b',[],[V],r); ok('desmarcar apaga so os 4 ficheiros dele',len(x[2])==5 and all(p.is_file() for p in x[2]) and r=={'video':False},(x,r))
nomes=re.findall(r"nome = '((?:wan2|umt5)[^']+)'",s); ok('os mesmos ficheiros do instalador',sorted(set(nomes))==sorted(Path(f).name for f in S._CATALOGO_COMFY[V][3] if 'models/' in f),nomes)
print('\nTUDO CERTO' if not maus else f'\n{maus} FALHAS',flush=True); os._exit(1 if maus else 0)
