import subprocess,re,time,sys,base64,os
def sh(c): return subprocess.run(['adb','shell',c],capture_output=True,text=True).stdout
P='pt.rui.chatlocal'
def nodes():
    for _ in range(4):
        sh('uiautomator dump /sdcard/u.xml'); x=sh('cat /sdcard/u.xml')
        if '<node' in x: return x
        time.sleep(1)
    return ''
def find(t,sub=False):
    x=nodes()
    for m in re.finditer(r'<node [^>]*?>',x):
        n=m[0]; vals=re.findall(r'(?:text|content-desc)="([^"]*)"',n)
        if any(v==t or (sub and t in v) for v in vals):
            a,b,c,d=map(int,re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',n).groups()); return (a+c)//2,(b+d)//2
def tap(t,wait=2.5,sub=False):
    p=find(t,sub)
    if not p: print('NAO ENCONTREI',t); return False
    sh('input tap %d %d'%p); time.sleep(wait); return True
def reset(): sh(f'dumpsys gfxinfo {P} reset')
def report(tag):
    o=sh(f'dumpsys gfxinfo {P} framestats')
    g=lambda k:(re.search(k+r': (.*)',o) or [0,'?'])[1]
    fr=[]
    for l in o.splitlines():
        c=l.split(',')
        if len(c)>14 and c[0]=='0' and c[1].isdigit():
            fr.append((int(c[13])-int(c[2]))/1e6 if int(c[13])>int(c[2]) else 0)
    fr.sort(reverse=True)
    print('MEDIDA',tag,'| frames',g('Total frames rendered'),'| p50',g('50th percentile'),'p90',g('90th percentile'),'p95',g('95th percentile'),'p99',g('99th percentile'),'| jank',g('Janky frames'),'| piores ms',[round(f) for f in fr[:4]],flush=True)
def shot(n):
    if os.environ.get('FOTOS')!='1': return
    subprocess.run(f'adb exec-out screencap -p > /tmp/{n}.png; convert /tmp/{n}.png -resize 45% -quality 72 /tmp/{n}.jpg',shell=True)
    print('IMG',n+'.jpg'); b=base64.b64encode(open(f'/tmp/{n}.jpg','rb').read()).decode()
    for i in range(0,len(b),3000): print('B64',b[i:i+3000])
    sys.stdout.flush()
def swipes(n=4):
    for _ in range(n): sh('input swipe 500 1500 500 500 250'); time.sleep(.6)
    for _ in range(n): sh('input swipe 500 500 500 1500 250'); time.sleep(.6)
tag=sys.argv[1]
prefs='''<?xml version='1.0' encoding='utf-8' standalone='yes' ?>
<map><string name="baseUrl">http://10.0.2.2:8080</string><string name="apiKey">x</string><string name="defaultModel">qwen4-q4</string><boolean name="syncPadrao2" value="true" /><boolean name="syncOpenWebUI" value="false" /></map>'''
open('/tmp/p.xml','w').write(prefs)
subprocess.run('adb root; sleep 3; adb wait-for-device',shell=True)
sh(f'pm clear {P}'); sh(f'am start -W -n {P}/.MainActivity'); time.sleep(6); sh(f'am force-stop {P}'); time.sleep(2); sh(f'pm grant {P} android.permission.POST_NOTIFICATIONS')
d=f'/data/data/{P}/shared_prefs'; sh(f'mkdir -p {d}')
subprocess.run(['adb','push','/tmp/p.xml',d+'/definicoes.xml'],capture_output=True)
sh(f'chown -R $(stat -c %u:%g /data/data/{P}) {d}; restorecon -R {d}')
sh(f'cmd package compile -m speed-profile -f {P}')

print('CONFIGURADA','10.0.2.2' in sh(f'cat {d}/definicoes.xml'), sh(f'ls -laZ {d}'))

def pid(): return sh(f'pidof {P}').strip()
sh('logcat -c'); sh(f'am start -W -n {P}/.MainActivity'); time.sleep(5); p0=pid(); print('PID',p0)
quedas=0
for k in range(8):
    toque=lambda x,y,w:(sh(f'input tap {x} {y}'),time.sleep(w))
    c=find('Como posso ajudar',True) or find('Responder',True)
    if not c: print('SEM CAIXA',k); sh(f'am start -n {P}/.MainActivity'); time.sleep(3); c=find('Como posso ajudar',True) or find('Responder',True) or (400,2100)
    toque(c[0],c[1],2.5); sh('input text ola%d'%k); time.sleep(1.5)
    e=find('Enviar')
    if not e: print('SEM ENVIAR',k); continue
    toque(e[0],e[1],2.5)
    if k==0: shot('enviado_'+tag)
    sh('input keyevent 4') if 'mInputShown=true' in sh('dumpsys input_method | grep mInputShown') else None; time.sleep(.5)
    p=pid()
    if p!=p0: quedas+=1; print('CAIU na pergunta',k,p0,'->',p); sh(f'am start -n {P}/.MainActivity'); time.sleep(4); p0=pid()
l=sh('logcat -d'); print('QUEDAS',tag,quedas); print('ERROS',tag,'\n'.join(re.findall(r'.*(?:FATAL|E AndroidRuntime: ).*',l)[:14]) or 'nenhum')
if tag=='nova':
    sh(f'am start -n {P}/.MainActivity'); time.sleep(2); sh(f'am crash {P}'); time.sleep(4); sh('input keyevent 3'); time.sleep(2); sh(f'am start -W -n {P}/.MainActivity'); time.sleep(6); shot('aviso')
    tap('Agora não',1.5); tap('Menu',1.5); tap('Definições',2)
    if not find('Registo e erros'): sh('input swipe 500 1700 500 500 250'); time.sleep(1)
    shot('def'); tap('Registo e erros',3); shot('registo'); tap('Enviar registo',4); shot('partilha')
    print('REGISTO'); print(sh(f'cat /data/data/{P}/no_backup/registo/app.log')[-6000:]); print('FIM REGISTO')
