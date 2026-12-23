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
            fr.append((int(c[13])-int(c[6]))/1e6 if int(c[13])>int(c[6]) else 0)
    fr.sort(reverse=True)
    print('MEDIDA',tag,'| frames',g('Total frames rendered'),'| p50',g('50th percentile'),'p90',g('90th percentile'),'p95',g('95th percentile'),'p99',g('99th percentile'),'| jank',g('Janky frames'),'| TRABALHO DA APP ms: mediana',round(fr[len(fr)//2],1) if fr else '?','media',round(sum(fr)/max(1,len(fr)),1),'piores',[round(f) for f in fr[:4]],flush=True)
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
<map><string name="baseUrl">http://10.0.2.2:8080</string><string name="apiKey">x</string><string name="defaultModel">qwen4-q4</string><boolean name="syncOpenWebUI" value="false" /></map>'''
open('/tmp/p.xml','w').write(prefs)
subprocess.run('adb root; sleep 3; adb wait-for-device',shell=True)
sh(f'am force-stop {P}'); sh(f'pm grant {P} android.permission.POST_NOTIFICATIONS')
d=f'/data/data/{P}/shared_prefs'; sh(f'mkdir -p {d}')
subprocess.run(['adb','push','/tmp/p.xml',d+'/definicoes.xml'],capture_output=True)
sh(f'chown -R $(stat -c %u:%g /data/data/{P}) {d}; restorecon -R {d}')
sh(f'cmd package compile -m speed-profile -f {P}')
sh('logcat -c')
for i in range(3):
    sh(f'am force-stop {P}'); time.sleep(1)
    print('ARRANQUE',tag,re.findall(r'TotalTime: \d+',sh(f'am start -W -n {P}/.MainActivity')))
    time.sleep(4)
shot('chat')
for i in range(3):
    tap('Menu',2); p=find('Definições'); reset(); sh('input tap %d %d'%p); time.sleep(3); report(f'{tag} abrir definicoes {i+1}')
    if i==0: shot('inicio')
    if i<2: sh('input keyevent 4'); time.sleep(2)
reset(); swipes(); report(tag+' deslizar')
if tag=='nova':
    for t in ['Portátil','Modelo e respostas','Memória e instruções','Conectores','Rotinas','Imagens','Voz e assistente','Aspeto e notificações','Segurança','Cópia de segurança','Modelo na nuvem']:
        if not find(t): sh('input swipe 500 1500 500 600 250'); time.sleep(1)
        p=find(t); reset(); sh('input tap %d %d'%p); time.sleep(2.5); report('nova pagina '+t); shot('pag_'+re.sub(r'\W','',t.split()[0].encode('ascii','ignore').decode())+str(len(t)))
        if t=='Conectores':
            reset(); swipes(3); report('nova deslizar Conectores'); [sh('input swipe 500 1700 500 300 200') for _ in range(5)]; time.sleep(1); tap('Servidores MCP',1.5); sh('input swipe 500 1500 500 600 250'); time.sleep(1); tap('GitHub',1.5); sh('input swipe 500 1500 500 600 250'); time.sleep(1); shot('con_aberto')
        if t=='Portátil': tap('Endereços e chave',1.5); sh('input swipe 500 1500 500 700 250'); time.sleep(1); shot('port_aberto')
        if t=='Aspeto e notificações': tap('Escuro',1.5); shot('escuro')
        sh('input keyevent 4'); time.sleep(1.5)
        if not find('Definições'): print('NAO VOLTOU',t)
    print('TEMA GUARDADO', 'DARK' in sh(f'cat {d}/definicoes.xml'))
    shot('inicio_escuro')
    # escrever sem voltar atras e sair da app: tem de ficar guardado
    tap('Memória e instruções',2); x=find('Ex.: Chamo-me Rui',True)
    if x: sh('input tap %d %d'%x); time.sleep(1.5); reset(); sh('input text ola_teste_guardar'); time.sleep(1.5); report('nova escrever'); sh('input keyevent 3'); time.sleep(2)
    print('TEXTO GUARDADO','ola_teste_guardar' in sh(f'cat {d}/definicoes.xml'))
    sh(f'am start -n {P}/.MainActivity'); time.sleep(2); shot('volta')
    # resto da app com o R8: nada pode falhar
    for a in ('IMAGEM','VOZ','NOVA'): sh(f'am start -n {P}/.MainActivity -a pt.rui.chatlocal.{a}'); time.sleep(3); shot('acao_'+a); sh('input keyevent 4'); time.sleep(1)
else:
    x=None
    for _ in range(12):
        x=find('Ex.: Chamo-me Rui',True)
        if x: break
        sh('input swipe 500 1500 500 900 300'); time.sleep(.7)
    if x: sh('input tap %d %d'%x); time.sleep(1.5); reset(); sh('input text ola_teste_guardar'); time.sleep(1.5); report('antiga escrever')
l=sh('logcat -d')
print('ERROS',tag,'\n'.join(re.findall(r'.*(?:FATAL|E AndroidRuntime: |ClassNotFound|NoSuchMethod|VerifyError).*',l)[:40]) or 'nenhum')
