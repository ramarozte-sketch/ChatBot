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
<map><string name="baseUrl">http://10.0.2.2:8080</string><string name="apiKey">x</string><string name="defaultModel">qwen4-q4</string><boolean name="syncPadrao2" value="true" /><boolean name="syncOpenWebUI" value="true" /></map>'''
open('/tmp/p.xml','w').write(prefs)
subprocess.run('adb root; sleep 3; adb wait-for-device',shell=True)
sh(f'pm clear {P}'); sh(f'am start -W -n {P}/.MainActivity'); time.sleep(6); sh(f'am force-stop {P}'); time.sleep(2); sh(f'pm grant {P} android.permission.POST_NOTIFICATIONS')
d=f'/data/data/{P}/shared_prefs'; sh(f'mkdir -p {d}')
subprocess.run(['adb','push','/tmp/p.xml',d+'/definicoes.xml'],capture_output=True)
sh(f'chown -R $(stat -c %u:%g /data/data/{P}) {d}; restorecon -R {d}')
sh(f'cmd package compile -m speed-profile -f {P}')

print('CONFIGURADA','10.0.2.2' in sh(f'cat {d}/definicoes.xml'), sh(f'ls -laZ {d}'))

def mem(q):
    o=sh(f'dumpsys meminfo {P}'); j=re.search(r'Dalvik Heap\s+(\d+)',o); t=re.search(r'TOTAL PSS:\s+(\d+)',o)
    print('MEDIDA',tag,q,'| Java',int(j[1])//1024 if j else '?','MB | total',int(t[1])//1024 if t else '?','MB',flush=True)
def n(): return int(sh(f'ls /data/data/{P}/files/chats | grep -c json').strip() or 0)
sh('logcat -c'); sh(f'am start -W -n {P}/.MainActivity')
for _ in range(50):
    time.sleep(5)
    if n()>=60: break
print('CONVERSAS',n()); time.sleep(5); mem('depois de importar')
sh(f'am force-stop {P}'); print('ARRANQUE',tag,re.findall(r'TotalTime: \d+',sh(f'am start -W -n {P}/.MainActivity'))); time.sleep(20); mem('ao abrir com 60 conversas')
if tag=='antiga': pass
else:
    tap('Menu',2); x=[q for q in re.findall(r'text="Conversa (\d+)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',nodes()) if int(q[0])%2==0]
    q=x[0]; sh('input tap %d %d'%((int(q[1])+int(q[3]))//2,(int(q[2])+int(q[4]))//2)); time.sleep(4); shot('conversa'); mem('com uma conversa aberta')
    print('PASTA',sh(f'du -sh /data/data/{P}/files/chats /data/data/{P}/files/midia'))
l=sh('logcat -d'); print('ERROS',tag,'\n'.join(re.findall(r'.*(?:FATAL|E AndroidRuntime: |OutOfMemory).*',l)[:12]) or 'nenhum')
print(sh(f'grep -a "conversas lidas" /data/data/{P}/no_backup/registo/app.log'))
