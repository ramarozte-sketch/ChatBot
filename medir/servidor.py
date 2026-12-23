import json,http.server,threading
class H(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def r(s):
        n=int(s.headers.get('Content-Length') or 0); s.rfile.read(n); p=s.path; c=200
        if p.startswith('/api/models'): o={'data':[{'id':'qwen4-q4'},{'id':'qwen3.5:9b'}]}
        elif p.startswith('/api/v1/chats'): o=[{'id':'aa','title':'Repetida','updated_at':1},{'id':'aa','title':'Repetida','updated_at':1}] if '?' in p else {}; c=200 if '?' in p else 404
        else: o={'detail':'falhou depressa'}; c=500
        b=json.dumps(o).encode(); s.send_response(c); s.send_header('Content-Type','application/json'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    do_GET=do_POST=r
    def log_message(s,*a): pass
threading.Thread(target=http.server.ThreadingHTTPServer(('0.0.0.0',8080),H).serve_forever).start()
