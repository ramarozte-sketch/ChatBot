; Instalador da IA Local (Setup.exe). Compilado pelo GitHub Actions com o Inno Setup.
#ifndef Versao
  #define Versao "1.0"
#endif

[Setup]
AppId={{6E3C5B8A-3F0D-4C1E-9B5A-1A2B3C4D5E6F}
AppName=IA Local
AppVersion={#Versao}
AppPublisher=Rui
DefaultDirName={%USERPROFILE}\IA-Local-instalador
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\saida
OutputBaseFilename=IA-Local-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
UninstallDisplayName=IA Local
SetupLogging=yes
SetupIconFile=marca\chatbot-ia.ico
WizardSmallImageFile=marca\assistente-pequeno.bmp
UninstallDisplayIcon={app}\marca\chatbot-ia.ico

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"

[Messages]
pt.WelcomeLabel1=Bem-vindo à IA Local
pt.WelcomeLabel2=Isto instala e configura no teu portátil:%n%n• Ollama com os modelos Qwen (chat e programação)%n• Open WebUI (chat no browser)%n• ComfyUI (imagens)%n• Conectores (Tesla, casa, GitHub, ficheiros) e voz natural%n• Tailscale (acesso de fora de casa)%n%nDemora 30 a 90 minutos (downloads grandes). No fim, liga o telemóvel com o código QR ou com o código de 6 dígitos do Painel IA Local.
pt.FinishedHeadingLabel=Ficheiros prontos
pt.FinishedLabel=A seguir abre a janela onde escolhes a máquina, as funcionalidades e os modelos, e vês o progresso de cada etapa.

[Files]
Source: "Setup-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Instalar.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "Painel-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Bandeja-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Mostrar-Dados.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "ia_local_media.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "ia_local_auto.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "ia_local_ficheiros.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "criar_chave_api.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "ia_local_pasta.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "Testar-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "testes\testar_ia.py"; DestDir: "{app}\testes"; Flags: ignoreversion
Source: "verificador\testar.js"; DestDir: "{app}\verificador"; Flags: ignoreversion
Source: "Desinstalar-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Reverter-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Atualizar-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "versao.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "Gerar-Video.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Instalador-IA.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "conectores\server.py"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "conectores\pessoal.py"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "conectores\navegador.py"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "conectores\espaco.py"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "conectores\revisao.py"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "conectores\cubo3d.js"; DestDir: "{app}\conectores"; Flags: ignoreversion
Source: "marca\chatbot-ia.ico"; DestDir: "{app}\marca"; Flags: ignoreversion
Source: "marca\chatbot-ia-orbe.png"; DestDir: "{app}\marca"; Flags: ignoreversion
Source: "marca\aplicar_marca.py"; DestDir: "{app}\marca"; Flags: ignoreversion
Source: "marca\web\*"; DestDir: "{app}\marca\web"; Flags: ignoreversion
Source: "marca\fontes\*"; DestDir: "{app}\marca\fontes"; Flags: ignoreversion

[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File ""{app}\Instalador-IA.ps1"""; Description: "Escolher as opções e instalar agora"; Flags: postinstall nowait runhidden skipifsilent
; Atualizacao remota (pedida pela app do telemovel): sem janelas, corre o Setup com as respostas da ultima instalacao
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\Atualizar-IA.ps1"""; Flags: nowait runhidden; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File ""{app}\Desinstalar-IA.ps1"""; Flags: runhidden waituntilterminated; RunOnceId: "DesinstalarIA"
