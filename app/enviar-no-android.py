# Escreve e envia uma mensagem na app aberta no emulador, contra um portatil a fingir
import subprocess,re,threading,json,sys,time
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
pedidos=[]
class H(BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def j(s,b,t='application/json'):
        s.send_response(200); s.send_header('Content-Type',t); s.end_headers(); s.wfile.write(b.encode())
    def do_GET(s):
        s.j('{"data":[{"id":"qwen4-q4"}]}' if 'models' in s.path else '{}')
    def do_POST(s):
        s.rfile.read(int(s.headers.get('Content-Length') or 0)); pedidos.append(s.path)
        s.j('data: {"choices":[{"delta":{"content":"RESPOSTA CERTA do portatil"}}]}\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n','text/event-stream')
threading.Thread(target=ThreadingHTTPServer(('0.0.0.0',8099),H).serve_forever,daemon=True).start()
def sh(*a): return subprocess.run(['adb',*a],capture_output=True,text=True).stdout
def ecra():
    sh('shell','uiautomator','dump','/sdcard/u.xml'); return sh('shell','cat','/sdcard/u.xml')
def toca(padrao,x):
    m=re.search(r'<node[^>]*(?:text|content-desc)="[^"]*(?:%s)[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'%padrao,x)
    if m: a,b,c,d=map(int,m.groups()); sh('shell','input','tap',str((a+c)//2),str((b+d)//2))
    return bool(m)
x=ecra(); print('textos:',re.findall(r'(?:text|content-desc)="([^"]+)"',x)[:60])
for _ in range(3):
    if not toca('Agora não|Mais tarde|Saltar|Fechar|Entendi',x): break
    time.sleep(2); x=ecra()
if not toca('Enviar',x): print('MAU nao encontrei o botao Enviar'); sys.exit(1)
time.sleep(12); x=ecra(); print('depois:',re.findall(r'(?:text|content-desc)="([^"]+)"',x)[:40]); print('pedidos:',pedidos)
ok='RESPOSTA CERTA' in x; print('OK resposta no ecra' if ok else 'MAU sem resposta'); sys.exit(0 if ok else 1)
