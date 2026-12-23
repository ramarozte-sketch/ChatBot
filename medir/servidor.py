import json,threading,http.server,random,base64,io,time,re
from PIL import Image
con=open('app/src/test/resources/conectores.json').read()
random.seed(1)
def foto(i,w=1600,h=1200):
    im=Image.effect_noise((w//4,h//4),90).resize((w,h)).convert('RGB'); o=io.BytesIO(); im.save(o,'JPEG',quality=88); return base64.b64encode(o.getvalue()).decode()
fotos=[foto(i) for i in range(12)]
print('foto KB',len(fotos[0])//1024)
chats={}
def msg(id,role,c,par): return {'id':id,'role':role,'content':c,'parentId':par,'childrenIds':[],'done':True,'timestamp':1766480000}
for n in range(60):
    cid='%08d-0000-0000-0000-000000000000'%n; m={}; par=None
    for k in range(12):
        r='user' if k%2==0 else 'assistant'
        c='Pergunta %d da conversa %d'%(k,n) if r=='user' else ('## Resposta\n\n'+'Texto **forte** com `codigo` e explicacao. '*30+'\n\n- ponto um\n- ponto dois\n\n```kotlin\n'+'val x = listOf(1, 2, 3).map { it * 2 }\n'*40+'```\n')
        if n%2==0 and k in(1,5,11): c+='\n![Imagem](data:image/jpeg;base64,%s)\n'%fotos[(n*3+k)%12]
        i='m%d-%d'%(n,k); m[i]=msg(i,r,c,par)
        if par: m[par]['childrenIds'].append(i)
        par=i
    chats[cid]={'id':cid,'title':'Conversa %d'%n,'updated_at':1766480000+n,'archived':False,'chat':{'title':'Conversa %d'%n,'models':['qwen4-q4'],'history':{'messages':m,'currentId':par}}}
def mexer():   # o PC continua a ser usado: de 5 em 5 s mudam 3 conversas
    k=0
    while True:
        time.sleep(5)
        for _ in range(3): k+=1; c=list(chats.values())[k%60]; c['updated_at']+=1000
class H(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def r(s):
        n=int(s.headers.get('Content-Length') or 0); body=s.rfile.read(n); p=s.path; c=200
        if p.startswith('/api/models'): o={'data':[{'id':'qwen4-q4'},{'id':'ia_local_auto.auto'},{'id':'qwen3.5:9b'}]}
        elif p.startswith('/estado/conectores'): o=json.loads(con)
        elif p.startswith('/api/v1/chats/?'): o=[{k:x[k] for k in('id','title','updated_at')} for x in chats.values()] if 'page' not in p or 'page=1' in p else []
        elif p.startswith('/api/v1/chats/'):
            x=chats.get(p.split('/')[4].split('?')[0]); o=x or {}; c=200 if x else 404
        else: o={}; c=404
        b=json.dumps(o).encode(); s.send_response(c); s.send_header('Content-Type','application/json'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    do_GET=do_POST=r
    def log_message(s,*a): pass
threading.Thread(target=mexer,daemon=True).start()
for p in (8080,8765): threading.Thread(target=http.server.ThreadingHTTPServer(('0.0.0.0',p),H).serve_forever).start()
