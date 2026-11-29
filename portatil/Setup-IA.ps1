#Requires -Version 5.1
<#
  Setup-IA.ps1 - IA local completa no portatil (Lenovo Legion 5i, RTX 5070 8 GB, 32 GB RAM)

  Instala e configura:
    - Ollama + modelos qwen3.6:35b-a3b (principal) e qwen3.5:9b (rapido)
    - Open WebUI (chat no browser e servidor da app Chat Local)        porta 8080
    - ComfyUI + modelo DreamShaper XL Lightning (gerar imagens)       porta 8188
    - Conectores do Rui (servidor MCP: Tesla, solar, TV, soundbar,
      GitHub, ficheiros do PC)                                         porta 8765
    - Tailscale (usar tudo fora de casa)
    - Firewall, atalho "IA Local" e arranque automatico com o Windows

  Opcoes:
    -SemModeloGrande         nao descarrega o qwen3.6:35b-a3b
    -SemImagens              nao instala o ComfyUI nem o modelo de imagem (~11 GB)
    -SemConectores           nao instala o servidor de conectores
    -SemTailscale            nao instala o Tailscale
    -SemArranqueAutomatico   nao arranca com o Windows
#>
param(
  [switch]$SemModeloGrande,
  [switch]$SemImagens,
  [switch]$SemConectores,
  [switch]$SemTailscale,
  [switch]$SemArranqueAutomatico
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$log = Join-Path $HOME 'setup-ia.log'
Start-Transcript -Path $log -Append | Out-Null
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRaw = 'https://raw.githubusercontent.com/ramarozte-sketch/ChatBot/main/portatil'

function Titulo($t) { Write-Host ""; Write-Host "=== $t ===" -ForegroundColor Cyan }
function Ok($t)     { Write-Host "  [OK] $t" -ForegroundColor Green }
function Aviso($t)  { Write-Host "  [!]  $t" -ForegroundColor Yellow }
function Falha($t)  { Write-Host "  [X]  $t" -ForegroundColor Red; Stop-Transcript | Out-Null; exit 1 }

function Atualizar-Path {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
              [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Instalar-Winget($id, $nome) {
  winget list --id $id -e --accept-source-agreements *> $null
  if ($LASTEXITCODE -eq 0) { Ok "$nome ja estava instalado"; return $true }
  Write-Host "  A instalar $nome..."
  winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements | Out-Host
  if ($LASTEXITCODE -ne 0) { Aviso "Nao foi possivel instalar $nome (codigo $LASTEXITCODE)."; return $false }
  Ok "$nome instalado"
  return $true
}

function Escrever-Utf8($caminho, $texto) {
  [IO.File]::WriteAllText($caminho, $texto, (New-Object Text.UTF8Encoding $false))
}

function Descarregar($url, $destino) {
  # curl.exe retoma downloads interrompidos (-C -)
  & curl.exe -L --fail --retry 3 -C - -o $destino $url
  return ($LASTEXITCODE -eq 0 -and (Test-Path $destino))
}

# ---------------------------------------------------------------
Titulo "1/9  Verificacoes"
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
  Falha "winget nao encontrado. Instala 'App Installer' na Microsoft Store e volta a correr."
}
Ok "winget disponivel"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  $gpu = (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader) -join '; '
  Ok "GPU: $gpu"
} else {
  Aviso "Driver NVIDIA nao detetado. Atualiza pelo Lenovo Vantage ou app NVIDIA, senao a IA fica muito lenta."
}
$livreGB = [math]::Round((Get-PSDrive -Name ($env:USERPROFILE.Substring(0,1))).Free / 1GB)
Ok "Espaco livre no disco: $livreGB GB"
if ($livreGB -lt 50) { Aviso "Pouco espaco: tudo junto pode ocupar ~50 GB." }

# ---------------------------------------------------------------
Titulo "2/9  Ollama"
if (-not (Instalar-Winget 'Ollama.Ollama' 'Ollama')) { Falha "Sem o Ollama nao e possivel continuar." }
Atualizar-Path
[Environment]::SetEnvironmentVariable('OLLAMA_CONTEXT_LENGTH', '32768', 'User')
$env:OLLAMA_CONTEXT_LENGTH = '32768'
Ok "Contexto definido para 32768 tokens"

$ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
if (-not (Test-Path $ollama)) {
  $c = Get-Command ollama -ErrorAction SilentlyContinue
  if ($c) { $ollama = $c.Source } else { Falha "ollama.exe nao encontrado depois da instalacao." }
}
$ollamaApp = Join-Path (Split-Path $ollama) 'ollama app.exe'
Get-Process 'ollama app', 'ollama' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
if (Test-Path $ollamaApp) { Start-Process $ollamaApp } else { Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden }
$pronto = $false
for ($i = 0; $i -lt 40; $i++) {
  try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $pronto = $true; break }
  catch { Start-Sleep -Seconds 1 }
}
if (-not $pronto) { Falha "O Ollama nao arrancou. Abre-o pelo menu Iniciar e volta a correr o script." }
Ok "Ollama a correr"

# ---------------------------------------------------------------
Titulo "3/9  Modelos de texto (download grande)"
function Puxar-Modelo($m) {
  Write-Host "  A descarregar $m..."
  & $ollama pull $m | Out-Host
  if ($LASTEXITCODE -ne 0) { Aviso "Nao foi possivel descarregar $m"; return $false }
  Ok "$m pronto"; return $true
}
$okRapido = Puxar-Modelo 'qwen3.5:9b'
$okGrande = $false
if (-not $SemModeloGrande) {
  $okGrande = Puxar-Modelo 'qwen3.6:35b-a3b'
  if ($okGrande -and ((& $ollama list) -match 'qwen3-coder:30b')) {
    & $ollama rm 'qwen3-coder:30b' | Out-Host
    Ok "Modelo antigo qwen3-coder:30b removido (espaco libertado)"
  }
}
if (-not $okRapido -and -not $okGrande) { Falha "Nenhum modelo foi descarregado. Verifica a internet e volta a correr." }
$modeloPrincipal = if ($okGrande) { 'qwen3.6:35b-a3b' } else { 'qwen3.5:9b' }
Ok "Modelo principal: $modeloPrincipal"

# ---------------------------------------------------------------
Titulo "4/9  Python e Open WebUI"
Instalar-Winget 'Python.Python.3.11' 'Python 3.11' | Out-Null
Atualizar-Path
$base = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
if (-not (Test-Path $base)) {
  try { $base = (& py -3.11 -c "import sys; print(sys.executable)").Trim() } catch { $base = $null }
}
if (-not $base -or -not (Test-Path $base)) { Falha "Python 3.11 nao encontrado depois da instalacao." }

$webDir = Join-Path $HOME 'open-webui'
$pyWeb = Join-Path $webDir 'Scripts\python.exe'
if (-not (Test-Path $pyWeb)) { & $base -m venv $webDir | Out-Host }
Write-Host "  A instalar/atualizar o Open WebUI (5 a 10 minutos)..."
& $pyWeb -m pip install --upgrade pip | Out-Host
& $pyWeb -m pip install --upgrade open-webui | Out-Host
if ($LASTEXITCODE -ne 0) { Falha "Falhou a instalacao do Open WebUI. Ve o registo em $log" }
New-Item -ItemType Directory -Force (Join-Path $webDir 'data') | Out-Null
Ok "Open WebUI instalado"

# ---------------------------------------------------------------
Titulo "5/9  Imagens: ComfyUI + DreamShaper XL Lightning"
$comfyDir = Join-Path $HOME 'ComfyUI'
$okImagens = $false
if ($SemImagens) {
  Aviso "Ignorado (-SemImagens)"
} else {
  if (-not (Test-Path (Join-Path $comfyDir 'main.py'))) {
    Write-Host "  A descarregar o ComfyUI..."
    $zip = Join-Path $env:TEMP 'comfyui.zip'
    if (Descarregar 'https://github.com/comfyanonymous/ComfyUI/archive/refs/heads/master.zip' $zip) {
      $tmp = Join-Path $env:TEMP 'comfyui-extr'
      Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive $zip -DestinationPath $tmp -Force
      $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
      Move-Item $src.FullName $comfyDir
      Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
    } else { Aviso "Nao foi possivel descarregar o ComfyUI." }
  }
  if (Test-Path (Join-Path $comfyDir 'main.py')) {
    $pyComfy = Join-Path $comfyDir 'venv\Scripts\python.exe'
    if (-not (Test-Path $pyComfy)) { & $base -m venv (Join-Path $comfyDir 'venv') | Out-Host }
    Write-Host "  A instalar o PyTorch para a RTX 5070 (~3 GB, pode demorar)..."
    & $pyComfy -m pip install --upgrade pip | Out-Host
    & $pyComfy -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128 | Out-Host
    & $pyComfy -m pip install -r (Join-Path $comfyDir 'requirements.txt') | Out-Host
    if ($LASTEXITCODE -ne 0) { Aviso "Algumas dependencias do ComfyUI falharam (ve $log)." }
    $ckptDir = Join-Path $comfyDir 'models\checkpoints'
    New-Item -ItemType Directory -Force $ckptDir | Out-Null
    $ckpt = Join-Path $ckptDir 'DreamShaperXL_Lightning-SFW.safetensors'
    if ((Test-Path $ckpt) -and ((Get-Item $ckpt).Length -gt 6GB)) {
      Ok "Modelo de imagem ja existe"
      $okImagens = $true
    } else {
      Write-Host "  A descarregar o modelo de imagem DreamShaper XL Lightning (~7 GB)..."
      $url = 'https://huggingface.co/Lykon/dreamshaper-xl-lightning/resolve/main/DreamShaperXL_Lightning-SFW.safetensors'
      if (Descarregar $url $ckpt) { Ok "Modelo de imagem pronto"; $okImagens = $true } else { Aviso "Falhou o download do modelo de imagem. Volta a correr o script para retomar." }
    }
  }
}

# ---------------------------------------------------------------
Titulo "6/9  Conectores do Rui (servidor MCP)"
$conDir = Join-Path $HOME 'conectores'
$okConectores = $false
$tokenConectores = ''
if ($SemConectores) {
  Aviso "Ignorado (-SemConectores)"
} else {
  New-Item -ItemType Directory -Force $conDir | Out-Null
  $srvLocal = Join-Path $aqui 'conectores\server.py'
  $srvDest = Join-Path $conDir 'server.py'
  if (Test-Path $srvLocal) { Copy-Item $srvLocal $srvDest -Force; Ok "server.py copiado" }
  elseif (Descarregar "$repoRaw/conectores/server.py" $srvDest) { Ok "server.py descarregado do GitHub" }
  else { Aviso "Nao encontrei o server.py (poe a pasta 'conectores' ao lado deste script)." }

  $pyCon = Join-Path $conDir 'venv\Scripts\python.exe'
  if (-not (Test-Path $pyCon)) { & $base -m venv (Join-Path $conDir 'venv') | Out-Host }
  & $pyCon -m pip install --upgrade pip | Out-Host
  & $pyCon -m pip install --upgrade "mcp>=1.12,<2" httpx uvicorn growattServer | Out-Host
  if ($LASTEXITCODE -ne 0) { Aviso "Falhou a instalacao das dependencias dos conectores." }

  $cfgPath = Join-Path $conDir 'config.json'
  if (-not (Test-Path $cfgPath)) {
    $chars = (48..57) + (65..90) + (97..122)
    $tok = -join ($chars | Get-Random -Count 32 | ForEach-Object { [char]$_ })
    $proj = Join-Path $HOME 'Projetos'
    New-Item -ItemType Directory -Force $proj | Out-Null
    $cfg = [ordered]@{
      token = $tok
      porta = 8765
      pastas = @($proj)
      tessie_token = ''
      tessie_vin = ''
      growatt_user = ''
      growatt_password = ''
      bravia_ip = ''
      bravia_psk = ''
      smartthings_token = ''
      smartthings_client_id = ''
      smartthings_client_secret = ''
      smartthings_refresh_token = ''
      soundbar_device_id = ''
      github_token = ''
    }
    Escrever-Utf8 $cfgPath ($cfg | ConvertTo-Json -Depth 4)
    Ok "config.json criado"
  }
  try { $tokenConectores = (Get-Content $cfgPath -Raw | ConvertFrom-Json).token } catch { }
  if (Test-Path $srvDest) { $okConectores = $true }
}

# ---------------------------------------------------------------
Titulo "7/9  Tailscale (acesso fora de casa)"
if ($SemTailscale) { Aviso "Ignorado (-SemTailscale)" }
else {
  if (Instalar-Winget 'Tailscale.Tailscale' 'Tailscale') {
    Aviso "Abre o Tailscale (junto ao relogio) e entra com a tua conta. Instala tambem a app Tailscale no telemovel com a mesma conta."
  }
}

# ---------------------------------------------------------------
Titulo "8/9  Firewall e lancador"
$portas = @(8080)
if ($okImagens) { $portas += 8188 }
if ($okConectores) { $portas += 8765 }
$lista = ($portas -join ',')
$fw = @"
Get-NetConnectionProfile | Where-Object { `$_.NetworkCategory -eq 'Public' -and `$_.IPv4Connectivity -eq 'Internet' } | Set-NetConnectionProfile -NetworkCategory Private
Remove-NetFirewallRule -DisplayName 'IA Local (Open WebUI)' -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName 'IA Local (rede de casa)' -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName 'IA Local (Tailscale)' -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName 'IA Local (rede de casa)' -Direction Inbound -Protocol TCP -LocalPort $lista -Action Allow -Profile Private | Out-Null
New-NetFirewallRule -DisplayName 'IA Local (Tailscale)' -Direction Inbound -Protocol TCP -LocalPort $lista -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any | Out-Null
"@
try {
  $p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $fw
  if ($p.ExitCode -eq 0) { Ok "Firewall: portas $lista abertas na rede de casa e no Tailscale" }
  else { Aviso "Nao foi possivel configurar a firewall." }
} catch { Aviso "Permissao de administrador recusada. O telemovel pode nao conseguir ligar." }

$launcher = Join-Path $webDir 'Iniciar-IA.cmd'
$linhasExtra = ''
if ($okImagens) {
  $linhasExtra += "start `"ComfyUI`" /min /d `"%USERPROFILE%\ComfyUI`" `"%USERPROFILE%\ComfyUI\venv\Scripts\python.exe`" main.py --listen 0.0.0.0 --port 8188`r`n"
}
if ($okConectores) {
  $linhasExtra += "start `"Conectores`" /min /d `"%USERPROFILE%\conectores`" `"%USERPROFILE%\conectores\venv\Scripts\python.exe`" server.py`r`n"
}
$cmd = @"
@echo off
title IA Local - Open WebUI (fecha esta janela para desligar o chat)
set OLLAMA_BASE_URL=http://127.0.0.1:11434
set WEBUI_AUTH=True
set ENABLE_SIGNUP=True
set ENABLE_API_KEY=True
set DATA_DIR=%USERPROFILE%\open-webui\data
set DEFAULT_MODELS=$modeloPrincipal
tasklist /FI "IMAGENAME eq ollama.exe" | find /I "ollama.exe" >nul || start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
$linhasExtra
if /I not "%1"=="/semjanela" start "" /min cmd /c "timeout /t 15 >nul & start http://localhost:8080"
echo A iniciar a IA local...
"%USERPROFILE%\open-webui\Scripts\open-webui.exe" serve --host 0.0.0.0 --port 8080
"@
Escrever-Utf8 $launcher $cmd
Ok "Lancador criado"

# ---------------------------------------------------------------
Titulo "9/9  Atalhos"
$ws = New-Object -ComObject WScript.Shell
$desk = [Environment]::GetFolderPath('Desktop')
$lnk = $ws.CreateShortcut((Join-Path $desk 'IA Local.lnk'))
$lnk.TargetPath = $launcher
$lnk.WorkingDirectory = $webDir
$lnk.WindowStyle = 7
if (Test-Path $ollamaApp) { $lnk.IconLocation = "$ollamaApp,0" }
$lnk.Description = 'IA local: chat, imagens e conectores'
$lnk.Save()
Ok "Atalho 'IA Local' no ambiente de trabalho"
if ($okConectores) {
  $l2 = $ws.CreateShortcut((Join-Path $desk 'Configurar conectores.lnk'))
  $l2.TargetPath = 'notepad.exe'
  $l2.Arguments = "`"$(Join-Path $conDir 'config.json')`""
  $l2.Save()
  Ok "Atalho 'Configurar conectores' (abre o config.json)"
}
$startupLnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'IA Local (arranque).lnk'
if ($SemArranqueAutomatico) { Remove-Item $startupLnk -ErrorAction SilentlyContinue }
else {
  $s = $ws.CreateShortcut($startupLnk)
  $s.TargetPath = $launcher
  $s.Arguments = '/semjanela'
  $s.WorkingDirectory = $webDir
  $s.WindowStyle = 7
  $s.Save()
  Ok "Arranca sozinho ao ligar o Windows"
}

# ---------------------------------------------------------------
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
       Select-Object -First 1).IPv4Address.IPAddress
Titulo "Concluido"
& $ollama list | Out-Host
Write-Host ""
Write-Host "  CHAT NO PORTATIL: duplo clique em 'IA Local' -> http://localhost:8080" -ForegroundColor White
if ($ip) { Write-Host "  APP CHAT LOCAL (mesmo Wi-Fi): endereco http://$($ip):8080" -ForegroundColor White }
Write-Host "  FORA DE CASA: na app, 'Endereco fora de casa' = http://<IP do Tailscale do portatil>:8080" -ForegroundColor White
if ($okImagens) { Write-Host "  IMAGENS: a app usa o ComfyUI na porta 8188 automaticamente." -ForegroundColor White }
if ($okConectores) {
  Write-Host ""
  Write-Host "  CONECTORES:" -ForegroundColor Cyan
  Write-Host "   1. Duplo clique em 'Configurar conectores' e preenche os tokens (Tessie, Growatt, TV, SmartThings, GitHub)." -ForegroundColor White
  Write-Host "   2. Na app: Definicoes > Conectores > 'Conectores do Rui' > Chave:" -ForegroundColor White
  Write-Host "        $tokenConectores" -ForegroundColor Yellow
  Write-Host "   3. (Opcional) No Open WebUI do PC: Painel de administracao > Definicoes > Integracoes >" -ForegroundColor White
  Write-Host "      Ferramentas externas > + > Tipo 'MCP (Streamable HTTP)' > URL http://localhost:8765/mcp > Auth Bearer com a chave acima." -ForegroundColor White
}
Write-Host ""
Write-Host "  Registo completo em: $log" -ForegroundColor DarkGray
Stop-Transcript | Out-Null
