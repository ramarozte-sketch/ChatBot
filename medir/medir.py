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
sh('setprop debug.choreographer.skipwarning 6')
def bloqueios(nome):
    l=sh('logcat -d -s Choreographer:I')
    pid=sh(f'pidof {P}').strip()
    v=[int(m[1]) for m in re.finditer(r'\(\s*'+pid+r'\).*Skipped (\d+) frames|\s'+pid+r'\s.*Skipped (\d+) frames',l) for m in [(0,m[1] or m[2])]]
    ms=[round(x*16.7) for x in v]
    print('MEDIDA',nome,'| paragens',len(ms),'| total parado',sum(ms),'ms | acima de 300 ms:',sum(x>300 for x in ms),'| piores',sorted(ms,reverse=True)[:6],flush=True)
    sh('logcat -c')
def toque(p,w): sh('input tap %d %d'%p); time.sleep(w)
sh(f'am force-stop {P}'); sh('logcat -c'); time.sleep(1)
sh('input keyevent 3'); time.sleep(8); sh(f'am start -W -n {P}/.MainActivity'); time.sleep(5)
menu=(70,210)
def volta(n):
    for k in range(n):
        sh(f'cmd statusbar collapse'); time.sleep(.2)
        toque(menu,1.0); toque((400,rec+110+145*(k%4)),1.6)      # abrir uma conversa da lista
        for _ in range(3): sh('input swipe 500 700 500 1700 200'); time.sleep(.4)
        toque(menu,1.0); toque(defs,1.2); toque((400,700),.8); toque(menu,.7); toque(menu,.9)
        toque(menu,1.0); toque(imgs,1.2); toque(menu,.9)
sh('cmd statusbar collapse'); toque(menu,1.5); defs=find('Definições'); imgs=find('Imagens'); rec=(find('Recentes') or (0,1230))[1]; print('pontos',defs,imgs,rec); shot('menu'); toque((1000,1200),1); time.sleep(1)
volta(4); bloqueios(tag+' a importar 30 conversas e a navegar')
for _ in range(10):
    n=int(sh(f'ls /data/data/{P}/files/chats | wc -l') or 0)
    if n>=30: break
    time.sleep(5)
print('CONVERSAS',n)
sh(f'am force-stop {P}'); time.sleep(1); sh('logcat -c')
print('ARRANQUE',tag,re.findall(r'TotalTime: \d+',sh(f'am start -W -n {P}/.MainActivity'))); time.sleep(4); bloqueios(tag+' abrir a app com as conversas')
shot('chat'); volta(8); print('ABERTA',P in sh('dumpsys activity activities | grep -m1 ResumedActivity')); bloqueios(tag+' navegar com sincronizacao')
toque(menu,1.5); shot('lista'); toque((400,rec+110),2.5); shot('conversa')
sh('input swipe 500 700 500 1700 200'); time.sleep(2); shot('conversa2')
l=sh('logcat -d'); shot('fim_'+tag); print('ERROS',tag,'\n'.join(re.findall(r'.*(?:FATAL|E AndroidRuntime: |ANR in|E ChatLocal|W ChatLocal).*',l)[:30]) or 'nenhum')
print('CONVERSAS',sh(f'ls /data/data/{P}/files/chats | grep -c json').strip())
