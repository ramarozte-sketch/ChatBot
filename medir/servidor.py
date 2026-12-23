import json,threading,http.server,sys
con=open('app/src/test/resources/conectores.json').read()
class H(http.server.BaseHTTPRequestHandler):
    def r(s):
        n=int(s.headers.get('Content-Length') or 0); s.rfile.read(n)
        p=s.path; c=200
        if p.startswith('/api/models'): b='{"data":[{"id":"qwen4-q4"},{"id":"ia_local_auto.auto"},{"id":"qwen3.5:9b"}]}'
        elif p.startswith('/estado/conectores'): b=con
        elif p.startswith('/api/v1/chats'): b='[]'
        else: b='{}'; c=404
        b=b.encode(); s.send_response(c); s.send_header('Content-Type','application/json'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    do_GET=do_POST=r
    def log_message(s,*a): pass
for p in (8080,8765): threading.Thread(target=http.server.ThreadingHTTPServer(('0.0.0.0',p),H).serve_forever).start()
