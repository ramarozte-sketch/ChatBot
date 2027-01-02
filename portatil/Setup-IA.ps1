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
    - Cria a tua conta e a chave API no Open WebUI, liga os conectores ao
      Open WebUI, entra no Tailscale e mostra um CODIGO QR para a app
      Chat Local se configurar sozinha.

  Todas as perguntas sao feitas no inicio; depois podes deixar o portatil a trabalhar.

  Opcoes:
    -SemModeloGrande         nao descarrega o modelo grande
    -RamGB 32 -VramGB 8      indica a RAM e a memoria da placa grafica (senao deteta sozinho)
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
  [switch]$SemArranqueAutomatico,
  [switch]$SemPerguntas,
  [int]$RamGB = 0,
  [int]$VramGB = 0,
  # Usado pelo instalador grafico: respostas em JSON e ficheiro de progresso
  [string]$Respostas = '',
  [string]$Progresso = ''
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$log = Join-Path $HOME 'setup-ia.log'
# Se uma instalacao anterior ficou presa com o registo aberto, esta escrevia para lado nenhum: usa entao um ficheiro proprio
try { $fsL = [IO.File]::Open($log, 'Append', 'Write', 'Read'); $fsL.Close(); Start-Transcript -Path $log -Append -ErrorAction Stop | Out-Null }
catch {
  $log = Join-Path $HOME ('IA-Local-registos\setup-ia-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
  New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
  try { Start-Transcript -Path $log -Append -ErrorAction Stop | Out-Null } catch { }
}
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRaw = 'https://raw.githubusercontent.com/ramarozte-sketch/ChatBot/main/portatil'

# Respostas do instalador grafico (tudo escolhido antes de comecar)
$R = $null
if ($Respostas -and (Test-Path $Respostas)) {
  try { $R = Get-Content $Respostas -Raw -Encoding UTF8 | ConvertFrom-Json; $SemPerguntas = $true } catch { $R = $null }
}
function Resp($chave, $atual) {
  if ($R -and $R.PSObject.Properties[$chave] -and $null -ne $R.$chave) { return $R.$chave }
  return $atual
}
if ($R) {
  if (Resp 'semImagens' $false) { $SemImagens = $true }
  if (Resp 'semConectores' $false) { $SemConectores = $true }
  if (Resp 'semTailscale' $false) { $SemTailscale = $true }
  if (Resp 'semArranque' $false) { $SemArranqueAutomatico = $true }
  if ((Resp 'ram' 0) -gt 0) { $RamGB = [int](Resp 'ram' 0) }
  if ((Resp 'vram' -1) -ge 0) { $VramGB = [int](Resp 'vram' 0); if ($VramGB -eq 0) { $VramGB = -1 } }
}

# Progresso para o instalador grafico (linhas "TIPO|texto" num ficheiro que a janela vai lendo)
function Emitir($tipo, $texto) {
  if (-not $Progresso) { return }
  try {
    $fs = [IO.File]::Open($Progresso, 'Append', 'Write', 'ReadWrite')
    $b = [Text.Encoding]::UTF8.GetBytes("$tipo|$texto`n"); $fs.Write($b, 0, $b.Length); $fs.Close()
  } catch { }
}
$script:ultimoPct = -1
function Progresso($pct, $texto) {
  $p = [int][math]::Floor($pct)
  if ($p -eq $script:ultimoPct) { return }
  $script:ultimoPct = $p
  if ($Progresso) { Emitir 'PROG' "$p|$texto" } elseif ($p % 10 -eq 0) { Write-Host "    $p% $texto" -ForegroundColor DarkGray }
}

function Titulo($t) { $script:ultimoPct = -1; Write-Host ""; Write-Host "=== $t ===" -ForegroundColor Cyan; Emitir 'ETAPA' $t }
function Ok($t)     { Write-Host "  [OK] $t" -ForegroundColor Green; Emitir 'OK' $t }
function Aviso($t)  { Write-Host "  [!]  $t" -ForegroundColor Yellow; Emitir 'AVISO' $t }
function Falha($t)  {
  Write-Host "  [X]  $t" -ForegroundColor Red; Emitir 'FALHA' $t
  # Nao deixar a IA desligada: tira o aviso de instalacao e volta a abrir a bandeja (que religa os servicos que foram parados)
  try {
    Remove-Item (Join-Path $HOME 'IA-Local-instalacao.lock') -Force -ErrorAction SilentlyContinue
    $b = Join-Path (Join-Path $HOME 'open-webui') 'Bandeja-IA.ps1'
    $ja = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Bandeja-IA.ps1*' }
    if ((Test-Path $b) -and -not $ja) { Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$b`"" -WindowStyle Hidden }
  } catch { }
  Stop-Transcript | Out-Null; exit 1
}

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

# O powercfg lista primeiro os modos disponiveis e depois os que NAO estao: so conta a primeira parte (antes dizia sempre que sim)
function Usa-EsperaModerna {
  foreach ($l in @(powercfg /a 2>$null)) {
    if ($l -match '(?i)not available|n.o est.o dispon') { return $false }
    if ($l -match 'S0') { return $true }
  }
  return $false
}

function Escrever-Utf8($caminho, $texto) {
  [IO.File]::WriteAllText($caminho, $texto, (New-Object Text.UTF8Encoding $false))
}

function Descarregar($url, $destino, $chave = '') {
  # Download com progresso e retoma (se for interrompido, continua de onde parou)
  $nome = Split-Path $destino -Leaf
  for ($tent = 1; $tent -le 3; $tent++) {
    try {
      Add-Type -AssemblyName System.Net.Http
      $h = New-Object System.Net.Http.HttpClientHandler
      $h.AllowAutoRedirect = $true
      $cli = New-Object System.Net.Http.HttpClient($h)
      $cli.Timeout = [TimeSpan]::FromHours(6)
      $ja = 0L
      if (Test-Path $destino) { $ja = (Get-Item $destino).Length }
      $req = New-Object System.Net.Http.HttpRequestMessage 'GET', $url
      if ($chave) { $req.Headers.Authorization = New-Object System.Net.Http.Headers.AuthenticationHeaderValue('Bearer', $chave) }   # o .NET nao a envia ao servidor para onde e redirecionado
      if ($ja -gt 0) { $req.Headers.Range = New-Object System.Net.Http.Headers.RangeHeaderValue($ja, $null) }
      $res = $cli.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).Result
      if ([int]$res.StatusCode -eq 416) { $cli.Dispose(); return $true }   # ja estava completo
      if (-not $res.IsSuccessStatusCode) { throw "HTTP $([int]$res.StatusCode)" }
      $parcial = ([int]$res.StatusCode -eq 206)
      if (-not $parcial) { $ja = 0L }
      $total = $ja + [long]($res.Content.Headers.ContentLength)
      $in = $res.Content.ReadAsStreamAsync().Result
      $out = [IO.File]::Open($destino, $(if ($parcial) { 'Append' } else { 'Create' }), 'Write', 'None')
      $buf = New-Object byte[] 1048576
      $feito = $ja
      while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
        $out.Write($buf, 0, $n); $feito += $n
        if ($total -gt 0) {
          $u = if ($total -ge 1GB) { 1GB } else { 1MB }; $un = if ($total -ge 1GB) { 'GB' } else { 'MB' }
          Progresso (100.0 * $feito / $total) ("{0} - {1:N1} de {2:N1} {3}" -f $nome, ($feito / $u), ($total / $u), $un)
        }
      }
      $out.Close(); $in.Close(); $cli.Dispose()
      return $true
    } catch {
      try { if ($out) { $out.Close() } } catch { }
      Write-Host "    Tentativa $tent falhou: $($_.Exception.Message)" -ForegroundColor DarkGray
      Start-Sleep -Seconds 5
    }
  }
  # Ultimo recurso: curl
  if ($chave) { return $false }   # a chave nao pode ficar na linha de comando
  & curl.exe -L --fail --retry 3 -C - -o $destino $url
  return ($LASTEXITCODE -eq 0 -and (Test-Path $destino))
}

# ---------------------------------------------------------------
# Pasta central: o Open WebUI, o ComfyUI, os conectores e os registos ficam numa pasta escolhida.
# Em %USERPROFILE% ficam so ligacoes (junções), por isso os programas funcionam como antes.
# Juncoes criadas SEM elevacao ficam "nao fidedignas" em versoes recentes do Windows 11
# (erro: o caminho contem um ponto de montagem nao fidedigno). Por isso sao criadas com elevacao.
function Juncoes-Elevadas($pares) {
  $cmds = @()
  foreach ($par in $pares) {
    $l = $par[0] -replace "'", "''"; $d = $par[1] -replace "'", "''"
    $cmds += "New-Item -ItemType Directory -Force '$d' | Out-Null; if (Test-Path -LiteralPath '$l') { try { [IO.Directory]::Delete('$l') } catch { } }; if (-not (Test-Path -LiteralPath '$l')) { New-Item -ItemType Junction -Path '$l' -Target '$d' | Out-Null }"
  }
  # Se a firewall ainda nao estiver configurada, vai no mesmo pedido de administrador (um so pedido em vez de dois)
  $comFw = [bool]$script:FwPendente
  if ($comFw) { $cmds += $script:FwScript }
  $ok = Executar-Admin ($cmds -join "`n")
  if ($comFw -and $ok) { $script:FwPendente = $false; $script:FwFeitoJunto = $true }
  return $ok
}
function E-Admin {
  try { return ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) } catch { return $false }
}
# Corre comandos de administrador: sem janela nenhuma se o instalador ja tiver permissao; senao um unico pedido do Windows
function Executar-Admin($comando) {
  try {
    $b64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($comando))
    if (E-Admin) { $p = Start-Process powershell -Wait -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $b64 }
    else { $p = Start-Process powershell -Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $b64 }
    return ($p.ExitCode -eq 0)
  } catch { return $false }
}
function Pasta-Escreve($pasta) {
  try { $s = Join-Path $pasta '.sonda.tmp'; [IO.File]::WriteAllText($s, 'x'); Remove-Item -LiteralPath $s -Force -ErrorAction SilentlyContinue; return $true } catch { return $false }
}
$pastaCentral = [string](Resp 'pasta' '')
$pastaCentral = $pastaCentral.Trim()
if (-not $pastaCentral) { try { $pastaCentral = ([IO.File]::ReadAllText((Join-Path $HOME 'IA-Local-pasta.txt'))).Trim() } catch { } }
# ---------------------------------------------------------------
# Estado ANTES de mexer em nada (usado por "Cancelar e reverter" no instalador grafico).
# Se uma tentativa anterior nao chegou ao fim, mantem-se o retrato mais antigo (o estado original).
$snapArq = Join-Path $HOME 'IA-Local-antes.json'
$snapAnterior = $null
if (Test-Path $snapArq) { try { $snapAnterior = Get-Content $snapArq -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $snapAnterior = $null } }
if (-not $snapAnterior -or $snapAnterior.concluido) {
  try {
    $ollamaExeAntes = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    $modelosAntes = @(); $modelosConhecidos = $true
    if (Test-Path $ollamaExeAntes) {
      $api = $false
      try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 | Out-Null; $api = $true } catch { }
      if (-not $api) {
        Start-Process $ollamaExeAntes -ArgumentList 'serve' -WindowStyle Hidden
        for ($i = 0; $i -lt 20 -and -not $api; $i++) { Start-Sleep -Seconds 1; try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $api = $true } catch { } }
      }
      if ($api) { try { $modelosAntes = @((Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 10).models | ForEach-Object { $_.name }) } catch { $modelosConhecidos = $false } }
      else { $modelosConhecidos = $false }
    }
    $nomesPastas = 'open-webui', 'ComfyUI', 'conectores', 'IA-Local-registos'
    $dirsAntes = [ordered]@{}; $centralAntes = [ordered]@{}
    foreach ($n in $nomesPastas) {
      $dirsAntes[$n] = [bool](Test-Path -LiteralPath (Join-Path $HOME $n))
      if ($pastaCentral) { $centralAntes[$n] = [bool](Test-Path -LiteralPath (Join-Path $pastaCentral $n)) }
    }
    $envAntes = [ordered]@{}
    foreach ($v in 'OLLAMA_MODELS', 'OLLAMA_CONTEXT_LENGTH', 'OLLAMA_FLASH_ATTENTION', 'OLLAMA_KV_CACHE_TYPE', 'OLLAMA_KEEP_ALIVE') { $envAntes[$v] = [Environment]::GetEnvironmentVariable($v, 'User') }
    $deskAntes = [Environment]::GetFolderPath('Desktop')
    $snap = [ordered]@{
      data = (Get-Date).ToString('s'); concluido = $false
      pastaCentral = $pastaCentral
      pastaCentralExistia = [bool]($pastaCentral -and (Test-Path -LiteralPath $pastaCentral))
      pastaPaiExistia = [bool]($pastaCentral -and (Test-Path -LiteralPath (Split-Path $pastaCentral -Parent)))
      ficheiroPastaExistia = [bool](Test-Path -LiteralPath (Join-Path $HOME 'IA-Local-pasta.txt'))
      ollamaPresente = [bool](Test-Path $ollamaExeAntes)
      pythonPresente = [bool](Test-Path (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'))
      tailscalePresente = [bool](Test-Path (Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'))
      modelosConhecidos = $modelosConhecidos; modelos = $modelosAntes
      dirs = $dirsAntes; central = $centralAntes; env = $envAntes
      pastaAtalhosExistia = [bool](Test-Path -LiteralPath (Join-Path $deskAntes 'IA Local'))
      arranqueExistia = [bool](Test-Path -LiteralPath (Join-Path ([Environment]::GetFolderPath('Startup')) 'IA Local (arranque).lnk'))
      tarefaExistia = [bool](Get-ScheduledTask -TaskName 'IA Local - copia semanal' -ErrorAction SilentlyContinue)
      firewallExistia = [bool](Get-NetFirewallRule -DisplayName 'IA Local*' -ErrorAction SilentlyContinue)
      copiasExistia = [bool](Test-Path -LiteralPath (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'IA-Local-copias'))
    }
    Escrever-Utf8 $snapArq ($snap | ConvertTo-Json -Depth 6)
  } catch { Write-Host "  (nao consegui guardar o estado anterior: $($_.Exception.Message))" -ForegroundColor DarkGray }
}

$portas = @(8080, 8188, 8765)
$lista = ($portas -join ',')
$fw = @"
Get-NetConnectionProfile | Where-Object { `$_.NetworkCategory -eq 'Public' -and `$_.InterfaceAlias -notmatch 'Tailscale' } | Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName 'IA Local (Open WebUI)' -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName 'IA Local (rede de casa)' -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName 'IA Local (Tailscale)' -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName 'IA Local (rede de casa)' -Direction Inbound -Protocol TCP -LocalPort $lista -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
New-NetFirewallRule -DisplayName 'IA Local (Tailscale)' -Direction Inbound -Protocol TCP -LocalPort $lista -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any | Out-Null
# Acordar pela rede (Wake-on-LAN): liga a opcao nas placas de rede, se existir
Get-NetAdapter -Physical -ErrorAction SilentlyContinue | ForEach-Object {
  `$n = `$_.Name
  Get-NetAdapterAdvancedProperty -Name `$n -ErrorAction SilentlyContinue | Where-Object { `$_.DisplayName -match 'Magic|Wake on|WoL|Acordar' } | ForEach-Object {
    `$v = `$_.ValidDisplayValues | Where-Object { `$_ -match 'Enabl|Ativ|On' } | Select-Object -First 1
    if (`$v) { Set-NetAdapterAdvancedProperty -Name `$n -DisplayName `$_.DisplayName -DisplayValue `$v -ErrorAction SilentlyContinue }
  }
  try { Set-NetAdapterPowerManagement -Name `$n -WakeOnMagicPacket Enabled -ErrorAction SilentlyContinue } catch { }
  powercfg /deviceenablewake "`$(`$_.InterfaceDescription)" 2>`$null | Out-Null
}
"@
$script:FwScript = $fw
# Ja configurado numa instalacao anterior (regras com as mesmas portas e o mesmo script): nao volta a pedir permissao
$fwMarca = Join-Path $HOME 'IA-Local-admin.txt'
$fwHash = [BitConverter]::ToString([Security.Cryptography.SHA1]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($fw))) -replace '-', ''
$fwOk = $false
try {
  $marca = if (Test-Path $fwMarca) { ([IO.File]::ReadAllText($fwMarca)).Trim() } else { '' }
  $r1 = Get-NetFirewallRule -DisplayName 'IA Local (rede de casa)' -ErrorAction SilentlyContinue | Get-NetFirewallPortFilter -ErrorAction SilentlyContinue | Select-Object -First 1
  $r2 = Get-NetFirewallRule -DisplayName 'IA Local (Tailscale)' -ErrorAction SilentlyContinue
  # Regras ja existentes com as mesmas portas chegam (instalacoes anteriores ja as criaram com permissao)
  $fwOk = [bool]($r1 -and $r2 -and ((@($r1.LocalPort) -join ',') -eq $lista))
} catch { }
$script:FwPendente = -not $fwOk
$script:FwFeitoJunto = $false
if ($pastaCentral) {
  New-Item -ItemType Directory -Force $pastaCentral | Out-Null
  Escrever-Utf8 (Join-Path $HOME 'IA-Local-pasta.txt') $pastaCentral
  $pares = @()
  foreach ($n in 'open-webui', 'ComfyUI', 'conectores', 'IA-Local-registos') {
    $dst = Join-Path $pastaCentral $n
    $lig = Join-Path $HOME $n
    New-Item -ItemType Directory -Force $dst | Out-Null
    if (-not (Test-Path -LiteralPath $lig)) { $pares += ,@($lig, $dst) }
    elseif (-not (Pasta-Escreve $lig)) { $pares += ,@($lig, $dst) }
  }
  if ($pares.Count -gt 0) {
    Write-Host "  A ligar as pastas a $pastaCentral..."
    [void](Juncoes-Elevadas $pares)
    foreach ($par in $pares) {
      if (Pasta-Escreve $par[0]) { Ok "Ligacao $($par[0]) -> $($par[1])" }
      else { Falha "Nao consegui ligar $($par[0]) a $($par[1]). Volta a correr o instalador e aceita o pedido do Windows, ou escolhe 'Por defeito' na pasta central." }
    }
  }
  $modelosOllama = Join-Path $pastaCentral 'ollama-modelos'
  New-Item -ItemType Directory -Force $modelosOllama | Out-Null
  [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $modelosOllama, 'User')
  $env:OLLAMA_MODELS = $modelosOllama
  Ok "Pasta central: $pastaCentral (modelos do Ollama em ollama-modelos; so instalacoes novas)"
}

Titulo "1/9  Verificacoes"
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
  Falha "winget nao encontrado. Instala 'App Installer' na Microsoft Store e volta a correr."
}
Ok "winget disponivel"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  $gpu = (& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader) -join '; '
  Ok "GPU: $gpu"
  # O PyTorch com CUDA 13 (mais rapido na RTX 50xx) precisa do driver 580 ou mais recente
  $drv = 0.0
  try { $drv = [double]((& nvidia-smi --query-gpu=driver_version --format=csv,noheader | Select-Object -First 1).Trim().Split('.')[0..1] -join '.') } catch { }
  if ($drv -gt 0 -and $drv -lt 580) {
    Aviso "Driver NVIDIA $drv e antigo (as imagens ficam lentas). A tentar atualizar..."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
      & winget upgrade --id Nvidia.GeForceExperience --silent --accept-package-agreements --accept-source-agreements 2>$null | Out-Null
    }
    Aviso "Se continuar antigo: abre o Lenovo Vantage (ou a NVIDIA App) > Atualizacoes > Driver da grafica, e volta a correr este instalador."
    try { Start-Process 'https://www.nvidia.com/pt-br/drivers/' } catch { }
  }
} else {
  Aviso "Driver NVIDIA nao detetado. Atualiza pelo Lenovo Vantage ou app NVIDIA, senao a IA fica muito lenta."
}
# RAM e memoria da placa grafica (para escolher os modelos certos para esta maquina)
$ramDet = 0; $vramDet = 0; $gpuNome = 'sem placa NVIDIA'
try { $ramDet = [int][math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB) } catch { }
try {
  $g0 = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
  if ($g0) { $gpuNome = $g0.Split(',')[0].Trim(); $vramDet = [int][math]::Round([double]$g0.Split(',')[1].Trim() / 1024) }
} catch { }
Ok "Detetado: $ramDet GB de RAM, $gpuNome com $vramDet GB"

$livreGB = [math]::Round((Get-PSDrive -Name ($env:USERPROFILE.Substring(0,1))).Free / 1GB)
Ok "Espaco livre no disco: $livreGB GB"
if ($livreGB -lt 50) { Aviso "Pouco espaco: tudo junto pode ocupar ~50 GB." }

# ---------------------------------------------------------------
Titulo "Perguntas (so agora; depois o resto e automatico)"
function Perguntar($texto, $padrao = '') {
  if ($SemPerguntas) { return $padrao }
  $sufixo = if ($padrao) { " [$padrao]" } else { " (Enter para saltar)" }
  $r = Read-Host "  $texto$sufixo"
  if ([string]::IsNullOrWhiteSpace($r)) { return $padrao } else { return $r.Trim() }
}
function PerguntarSimNao($texto, $padrao = $true) {
  if ($SemPerguntas) { return $padrao }
  $op = if ($padrao) { 'S/n' } else { 's/N' }
  $r = Read-Host "  $texto ($op)"
  if ([string]::IsNullOrWhiteSpace($r)) { return $padrao }
  return ($r.Trim().ToLower().StartsWith('s'))
}
function NovaPalavraPasse($n) {
  $chars = (48..57) + (65..90) + (97..122)
  return -join (1..$n | ForEach-Object { [char]($chars | Get-Random) })
}

# Confirma a maquina (ou deixa escrever outros valores) e escolhe os modelos
$ram = if ($RamGB -gt 0) { $RamGB } else { $ramDet }
$vram = if ($VramGB -gt 0) { $VramGB } else { $vramDet }
if ($VramGB -eq -1) { $vram = 0 }
if ($RamGB -le 0 -and $VramGB -le 0 -and -not $SemPerguntas) {
  if (-not (PerguntarSimNao "Esta maquina tem $ram GB de RAM e placa grafica com $vram GB ($gpuNome). Correto?" $true)) {
    $r1 = Perguntar "Quantos GB de RAM?" "$ram"; if ($r1 -match '^\d+$') { $ram = [int]$r1 }
    $r2 = Perguntar "Quantos GB tem a placa grafica (VRAM)? 0 se nao tiver NVIDIA" "$vram"; if ($r2 -match '^\d+$') { $vram = [int]$r2 }
  }
}
function Escolher-Modelos($ram, $vram) {
  $t = $ram + $vram
  # Placas grandes: o modelo cabe (quase) todo na placa, muito mais rapido e com mais contexto
  if ($vram -ge 24) {
    $ex = @(); if ($t -ge 56) { $ex = @('qwen3.6:35b-a3b') }
    return @{ grande = 'qwen3.6:27b'; rapido = 'qwen3.5:9b'; extras = $ex; contexto = 65536; nivel = 'topo (27B denso todo na placa + rapido 9B' + $(if ($ex) { ' + 35B MoE' } else { '' }) + ')' }
  }
  if ($vram -ge 16 -and $t -ge 32) {
    return @{ grande = 'qwen3.6:35b-a3b'; rapido = 'qwen3.5:9b'; extras = @('qwen3.6:27b'); contexto = $(if ($ram -ge 32) { 65536 } else { 32768 }); nivel = 'muito alto (35B MoE quase todo na placa + 27B denso + rapido 9B)' }
  }
  if ($vram -ge 6 -and $t -ge 36) { return @{ grande = 'qwen3.6:35b-a3b'; rapido = 'qwen3.5:9b'; contexto = 32768; nivel = 'alto (modelo grande MoE 35B + rapido 9B)' } }
  if ($t -ge 20) { return @{ grande = 'qwen3.5:9b'; rapido = 'qwen3.5:4b'; contexto = 32768; nivel = 'medio (9B + rapido 4B)' } }
  if ($t -ge 12) { return @{ grande = 'qwen3.5:4b'; rapido = 'qwen3.5:2b'; contexto = 16384; nivel = 'leve (4B + rapido 2B)' } }
  return @{ grande = 'qwen3.5:2b'; rapido = 'qwen3.5:0.8b'; contexto = 8192; nivel = 'muito leve (2B + 0.8B)' }
}
$escolha = Escolher-Modelos $ram $vram
# Modelos escolhidos no instalador grafico
if ($R) {
  if (Resp 'modeloGrande' $null) { $escolha.grande = [string](Resp 'modeloGrande' '') }
  if (Resp 'modeloRapido' $null) { $escolha.rapido = [string](Resp 'modeloRapido' '') }
  if ($null -ne (Resp 'modelosExtra' $null)) { $escolha.extras = @(Resp 'modelosExtra' @()) }
  if ((Resp 'contexto' 0) -gt 0) { $escolha.contexto = [int](Resp 'contexto' 0) }
  if (Resp 'contextoManual' $false) { $escolha.contextoManual = $true }
}
Ok "Modelos para esta maquina: nivel $($escolha.nivel)"
if ($vram -lt 6 -and -not $SemImagens) {
  Aviso "A placa grafica tem menos de 6 GB: as imagens no portatil ficam desligadas (a app usa as imagens na nuvem)."
  $SemImagens = $true
}

# Palavras-passe e chaves ficam cifradas com o DPAPI do Windows (so este utilizador as le)
function Proteger($t) { if (-not $t) { return '' }; try { return (ConvertFrom-SecureString (ConvertTo-SecureString ([string]$t) -AsPlainText -Force) -ErrorAction Stop) } catch { return '' } }
# Nunca troca um segredo guardado por nada: sem sessao do Windows aberta o DPAPI falha, e a palavra-passe e a chave ficavam em branco
function Proteger-Ou($novo, $antigo) { $c = Proteger $novo; if ($c) { return $c }; return [string]$antigo }
function Desproteger($t) {
  if (-not $t) { return '' }
  try { $s = ConvertTo-SecureString $t -ErrorAction Stop; return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)) } catch { return '' }
}
$dadosPath = Join-Path $HOME 'open-webui\dados-ia-local.json'
$dados = $null
if (Test-Path $dadosPath) { try { $dados = Get-Content $dadosPath -Raw | ConvertFrom-Json } catch { $dados = $null } }
if ($dados -and $dados.email) {
  Ok "Conta do Open WebUI ja definida ($($dados.email))"
  $owEmail = $dados.email; $owPass = $(if ($dados.password_dpapi) { Desproteger $dados.password_dpapi } else { $dados.password }); $owNome = $dados.nome
} else {
  Write-Host "  Conta para o Open WebUI (fica so no teu portatil):" -ForegroundColor White
  $owNome = Resp 'nome' (Perguntar "Nome" "Rui")
  $owEmail = Resp 'email' (Perguntar "Email (pode ser inventado)" "rui@ia.local")
  $owPass = Resp 'password' (Perguntar "Palavra-passe (Enter = gerar uma segura)" "")
  if (-not $owPass) { $owPass = NovaPalavraPasse 16 }
}

$conCfgPath = Join-Path $HOME 'conectores\config.json'
$conAtual = $null
if (Test-Path $conCfgPath) { try { $conAtual = Get-Content $conCfgPath -Raw | ConvertFrom-Json } catch { } }
function Atual($campo) { if ($conAtual -and $conAtual.$campo) { return [string]$conAtual.$campo } else { return '' } }
$resp = @{}
if (-not $SemConectores) {
  Write-Host ""
  Write-Host "  Conectores (podes saltar qualquer um; mais tarde edita 'Configurar conectores' no ambiente de trabalho):" -ForegroundColor White
  if (-not (Atual 'tessie_token')) {
    Write-Host "   - Tesla: token do Tessie em https://dash.tessie.com/settings/api" -ForegroundColor DarkGray
    $resp.tessie_token = Perguntar "Token do Tessie"
  }
  if (-not (Atual 'growatt_user')) {
    Write-Host "   - Solar: os mesmos dados da app ShinePhone" -ForegroundColor DarkGray
    $resp.growatt_user = Perguntar "Utilizador Growatt"
    if ($resp.growatt_user) { $resp.growatt_password = Perguntar "Palavra-passe Growatt" }
  }
  if (-not (Atual 'bravia_ip')) {
    Write-Host "   - TV Sony: na TV, Definicoes > Rede > Controlo IP: Autenticacao 'Normal e chave pre-partilhada' e define a chave" -ForegroundColor DarkGray
    $resp.bravia_ip = Perguntar "IP da TV (ex.: 192.168.1.40)"
    if ($resp.bravia_ip) { $resp.bravia_psk = Perguntar "Chave pre-partilhada da TV" }
  }
  if (-not (Atual 'smartthings_token')) {
    Write-Host "   - Soundbar: token em https://account.smartthings.com/tokens (Devices: todas as permissoes)" -ForegroundColor DarkGray
    $resp.smartthings_token = Perguntar "Token SmartThings"
  }
  if (-not (Atual 'github_token')) {
    Write-Host "   - GitHub: token em https://github.com/settings/personal-access-tokens (Contents, Actions e Workflows: Read and write)" -ForegroundColor DarkGray
    $resp.github_token = Perguntar "Token do GitHub"
  }
}
foreach ($k in 'tessie_token', 'growatt_user', 'growatt_password', 'bravia_ip', 'bravia_psk', 'smartthings_token', 'github_token', 'hf_token') {
  $v = Resp $k ''
  if ($v) { $resp[$k] = [string]$v }
}
$permitirExecutar = $true
if (-not $SemConectores) {
  $padraoExec = $true
  if ($conAtual -and $conAtual.PSObject.Properties['permitir_executar']) { $padraoExec = [bool]$conAtual.permitir_executar }
  $permitirExecutar = [bool](Resp 'permitirExecutar' (PerguntarSimNao "Permitir que a IA execute comandos e programas no portatil (pede sempre a tua confirmacao)?" $padraoExec))
}
$querFunnel = $false
if (-not $SemTailscale) {
  $querFunnel = [bool](Resp 'funnel' (PerguntarSimNao "Criar um endereco publico seguro (Tailscale Funnel) para usar a IA no Cockpit do Tesla e na app fora de casa?" $true))
}
$querRealVis = [bool](Resp 'realvis' (PerguntarSimNao "Instalar tambem um segundo modelo de imagens, fotorrealista (RealVisXL, ~7 GB)?" $true))
$querFlux = [bool](Resp 'flux' (PerguntarSimNao "Instalar tambem o Flux.1 schnell (imagens de muito melhor qualidade e que percebem melhor o pedido, ~12 GB; mais lento)?" $false))
$querFlux3 = [bool](Resp 'flux3' (PerguntarSimNao "Instalar o FLUX 3 Image Klein (cria e edita imagens; o melhor para 8 GB, ~11 GB; pede uma conta gratuita no Hugging Face)?" (Test-Path (Join-Path $HOME 'ComfyUI\workflows-ia\flux3-klein.json'))))
$querQwenEdit = [bool](Resp 'qwenedit' (PerguntarSimNao "Instalar tambem o editor de imagens Qwen-Image-Edit 2511 (equivalente aberto ao Nano Banana: edita fotos por instrucoes, ~24 GB; 1-3 min por imagem)?" $false))
$querVideoSom = [bool](Resp 'videoSom' (PerguntarSimNao "Instalar tambem o gerador de videos COM SOM LTX-2.3 (~27 GB; experimental numa placa de 8 GB, precisa de 32 GB de RAM)?" $false))
$querVideo = [bool](Resp 'video' (PerguntarSimNao "Instalar tambem o gerador de videos Wan 2.2 TI2V-5B (~18 GB; lento numa placa de 8 GB)?" $false))
# Basalt por defeito nas placas RTX 50 (Blackwell): mais rapido que o llama.cpp com a mesma qualidade (60-140 tok/s vs 20-40);
# o llama.cpp so se instala se desmarcares a opcao no instalador (o Basalt nao leva copia de reserva)
$UsarBasalt = [bool](Resp 'basalt' ($gpuNome -match 'RTX\s*50\d\d|RTX PRO \d+ Blackwell|Blackwell'))
$UsarMfa = [bool](Resp 'mfa' $true)
$Contexto128 = [bool](Resp 'contexto128' $true)
# Modelo grande opcional (Qwen3.8-Flash-Next, 176B MoE; pacote mais pequeno 65,6 GiB): so com 96 GB de RAM e o motor Basalt
$UsarFlashNext = [bool](Resp 'flashnext' $false) -and $UsarBasalt -and ($ramDet -ge 88)
$acordado = [bool](Resp 'acordado' (PerguntarSimNao "Manter o portatil sempre acordado quando ligado a corrente (para o telemovel o encontrar)?" $true))
$tampaFechada = [bool](Resp 'tampa' (PerguntarSimNao "Continuar a funcionar com a tampa fechada (so ligado a corrente)?" $false))
$querWhisper = [bool](Resp 'whisper' $true)
$querRepos = [bool](Resp 'repos' $true)
Ok "Obrigado! A partir daqui e tudo automatico (pode demorar 30-90 minutos)."

# ---------------------------------------------------------------
Titulo "A preparar a atualizacao"
# Se a IA ja estiver a correr, para o chat, as imagens e os conectores (os ficheiros ficam bloqueados enquanto correm).
# No fim do instalador volta tudo a arrancar.
Titulo "Firewall e rede"
if ($script:FwFeitoJunto) {
  Ok "Firewall: portas $lista abertas (feito no mesmo pedido de administrador das pastas)"
  Escrever-Utf8 $fwMarca $fwHash
} elseif (-not $script:FwPendente) {
  Ok "Firewall ja configurada (portas $lista): nao e preciso pedir permissao de administrador"
} elseif (Executar-Admin $fw) {
  Ok "Firewall: portas $lista abertas na rede de casa e no Tailscale (feito so desta vez)"
  Escrever-Utf8 $fwMarca $fwHash
} else { Aviso "Nao foi possivel configurar a firewall (permissao recusada?). O telemovel pode nao conseguir ligar." }

# Aviso para a bandeja: enquanto este ficheiro existir (e este processo estiver vivo) nao religa os servicos parados
$script:bloqueio = Join-Path $HOME 'IA-Local-instalacao.lock'
try { Set-Content -Path $script:bloqueio -Value $PID -Encoding ASCII } catch { }
# Instalar volta a ligar tudo: esquece o que foi desligado no Painel ("Desligar tudo")
Remove-Item (Join-Path $HOME 'IA-Local-desligado.txt') -Force -ErrorAction SilentlyContinue
# Fecha a bandeja (a versao em memoria ainda religava os servicos); volta a abrir no fim
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Bandeja-IA.ps1*' } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch { } }
# Servicos arrancados pela tarefa de arranque antes de entrares na conta correm noutra sessao do Windows (sessao 0) e o
# Windows recusa fecha-los a partir da tua sessao ("Acesso negado"). A tarefa "IA Local (libertar servicos)" (corre como
# sistema, so com um comando fixo) fecha-os; a bandeja volta a ligar na tua sessao os que nao estiverem desligados.
function Libertar-Sessao0 {
  try { Start-ScheduledTask -TaskName 'IA Local (libertar servicos)' -ErrorAction Stop } catch { return $false }
  Start-Sleep -Milliseconds 800
  for ($i = 0; $i -lt 40; $i++) {
    $st = (Get-ScheduledTask -TaskName 'IA Local (libertar servicos)' -ErrorAction SilentlyContinue).State
    if ("$st" -ne 'Running') { break }
    Start-Sleep -Milliseconds 500
  }
  Start-Sleep -Seconds 1
  return $true
}
# Primeiro os da sessao 0 (arrancados pela tarefa de arranque): senao ficavam a correr com o codigo antigo
if (Get-ScheduledTask -TaskName 'IA Local (libertar servicos)' -ErrorAction SilentlyContinue) { [void](Libertar-Sessao0) }
$parados = 0
foreach ($porta in 8080, 8188, 8765, 8081) {
  Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
    try { Stop-Process -Id $_.OwningProcess -Force -ErrorAction Stop; $parados++ } catch { }
  }
}
if ($parados -gt 0) { Ok "Servicos parados para atualizar (voltam a arrancar no fim)"; Start-Sleep -Seconds 3 } else { Ok "Nada a correr" }

Titulo "2/9  Ollama"
if (-not (Instalar-Winget 'Ollama.Ollama' 'Ollama')) { Falha "Sem o Ollama nao e possivel continuar." }
Atualizar-Path
[Environment]::SetEnvironmentVariable('OLLAMA_CONTEXT_LENGTH', "$($escolha.contexto)", 'User')
$env:OLLAMA_CONTEXT_LENGTH = "$($escolha.contexto)"
Ok "Contexto definido para $($escolha.contexto) tokens"
# Mais rapido e com mais contexto na placa de 8 GB: flash attention e cache da conversa comprimida (q8_0);
# o modelo fica carregado 30 min depois de cada uso (a app liberta-o sozinha antes de gerar imagens)
# Com menos de 40 GB de RAM o modelo rapido e o Qwen4 juntos enchem a memoria (o Ollama fechava-se com 0xc0000409): sai ao fim de 1 minuto
$ramOl = try { [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB) } catch { 32 }
$manter = if ($ramOl -lt 40) { '1m' } else { '10m' }
foreach ($par in @(@('OLLAMA_FLASH_ATTENTION', '1'), @('OLLAMA_KV_CACHE_TYPE', 'q8_0'), @('OLLAMA_KEEP_ALIVE', $manter), @('OLLAMA_MAX_LOADED_MODELS', '1'))) {
  [Environment]::SetEnvironmentVariable($par[0], $par[1], 'User')
  Set-Item -Path "env:$($par[0])" -Value $par[1]
}
Ok "Ollama otimizado para a RTX 5070 (flash attention, cache q8_0, so um modelo carregado de cada vez, $manter)"

$ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
if (-not (Test-Path $ollama)) {
  $c = Get-Command ollama -ErrorAction SilentlyContinue
  if ($c) { $ollama = $c.Source } else { Falha "ollama.exe nao encontrado depois da instalacao." }
}
$ollamaApp = Join-Path (Split-Path $ollama) 'ollama app.exe'
# Para TUDO o que seja Ollama, incluindo o que estiver a ocupar a porta 11434 (ex.: um "ollama serve" ligado pela tarefa de
# arranque antes de entrares na conta, ou um processo preso que aceita ligacoes mas nao responde) e espera que a porta fique livre
function Parar-Ollama {
  Get-Process 'ollama app', 'ollama' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  cmd /c 'taskkill /F /T /IM ollama.exe >nul 2>&1 & taskkill /F /T /IM "ollama app.exe" >nul 2>&1'
  for ($i = 0; $i -lt 20 -and (Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
}
function Esperar-Ollama($segundos) {
  $fim = (Get-Date).AddSeconds($segundos)
  while ((Get-Date) -lt $fim) {
    try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 5 | Out-Null; return $true } catch { Start-Sleep -Seconds 2 }
  }
  return $false
}
# O Ollama descarrega atualizacoes sozinho e instala-as quando volta a arrancar, com uma janela propria (e sem responder
# entretanto). Se houver uma atualizacao a espera, instala-a ja, sem janela, e espera que acabe; se o instalador do Ollama
# ja estiver a correr, espera por ele.
function Esperar-AtualizacaoOllama {
  $t0 = Get-Date
  $avisou = $false
  while (((Get-Date) - $t0).TotalMinutes -lt 10) {
    $inst = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'OllamaSetup*' -or $_.ProcessName -like 'Ollama*Setup*' -or ($_.ProcessName -like 'unins*' -and $_.Path -like '*Ollama*') }
    if (-not $inst) { return }
    if (-not $avisou) { Write-Host "  O Ollama esta a atualizar-se sozinho; a aguardar que termine..."; $avisou = $true }
    Start-Sleep -Seconds 3
  }
}
Esperar-AtualizacaoOllama
$pendente = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Ollama\updates') -Recurse -Filter 'OllamaSetup*.exe' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($pendente) {
  Parar-Ollama
  Write-Host "  A instalar a atualizacao do Ollama que estava a espera (sem janela)..."
  try {
    $pa = Start-Process $pendente.FullName -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-' -PassThru -WindowStyle Hidden
    if (-not $pa.WaitForExit(600000)) { Aviso "A atualizacao do Ollama esta a demorar; continuo." }
    Esperar-AtualizacaoOllama
    Remove-Item $pendente.Directory.FullName -Recurse -Force -ErrorAction SilentlyContinue
    Ok "Ollama atualizado"
  } catch { Aviso "Nao consegui instalar a atualizacao do Ollama agora ($($_.Exception.Message)); fica para depois." }
  Atualizar-Path
  if (-not (Test-Path $ollama)) { $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe' }
}
Parar-Ollama
Start-Sleep -Seconds 1
if (Test-Path $ollamaApp) { Start-Process $ollamaApp } else { Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden }
$pronto = Esperar-Ollama 60
if (-not $pronto -and (Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'OllamaSetup*' })) {
  # A app do Ollama decidiu atualizar-se agora: espera pela atualizacao e da-lhe mais tempo
  Esperar-AtualizacaoOllama
  if (-not (Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)) { Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden }
  $pronto = Esperar-Ollama 90
}
if (-not $pronto) {
  # Plano B: sem a app do Ollama (que as vezes fica presa a arrancar), so o servidor, escondido
  $quem = Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; "$($p.ProcessName) pid $($_.OwningProcess) sessao $($p.SessionId)" }
  Aviso "O Ollama nao respondeu em 60 s$(if ($quem) { " (porta ocupada por: $($quem -join ', '))" }). A reiniciar so o servidor..."
  Parar-Ollama
  Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden
  $pronto = Esperar-Ollama 90
}
if (-not $pronto) { Falha "O Ollama nao arrancou. Reinicia o portatil e volta a correr o instalador (a IA volta a ligar-se sozinha entretanto)." }
Ok "Ollama a correr"

# ---------------------------------------------------------------
Titulo "3/9  Modelos de texto (download grande)"
# Qwen4 35B comprimido (ISTA-DASLab, GSQ-RCO, IQ3_XXS ~14 GB): nao esta na biblioteca do Ollama; descarrega-se o GGUF do Hugging Face
# e importa-se com um Modelfile. EXPERIMENTAL: se o Ollama recusar o ficheiro, avisa e continua com os outros modelos.
$script:GsqTag = 'llamacpp:qwen4-gsq'
$script:Q4Tag = 'llamacpp:qwen4-q4'
$script:LlamaCfg = $null
function Baixar-Ficheiro($url, $destino, $rotulo) {
  try {
    Add-Type -AssemblyName System.Net.Http
    $cli = New-Object System.Net.Http.HttpClient
    $cli.Timeout = [TimeSpan]::FromHours(8)
    $ja = 0; if (Test-Path -LiteralPath $destino) { $ja = (Get-Item -LiteralPath $destino).Length }
    $req = New-Object System.Net.Http.HttpRequestMessage 'GET', $url
    if ($ja -gt 0) { $req.Headers.Range = New-Object System.Net.Http.Headers.RangeHeaderValue($ja, $null) }
    $res = $cli.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).Result
    if ([int]$res.StatusCode -eq 416) { $cli.Dispose(); return $true }   # ja estava completo
    if (-not $res.IsSuccessStatusCode) { $cli.Dispose(); return $false }
    $append = ([int]$res.StatusCode -eq 206)
    if (-not $append) { $ja = 0 }
    $total = $ja + [int64]$res.Content.Headers.ContentLength
    $fs = [IO.File]::Open($destino, $(if ($append) { 'Append' } else { 'Create' }), 'Write')
    $in = $res.Content.ReadAsStreamAsync().Result
    $buf = New-Object byte[] (4MB); $feito = $ja; $ult = -1
    while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
      $fs.Write($buf, 0, $n); $feito += $n
      $pct = [int](100.0 * $feito / [Math]::Max([long]1, [long]$total))
      if ($pct -ne $ult) { $ult = $pct; Progresso $pct ("{0} - {1:N1} de {2:N1} GB" -f $rotulo, ($feito / 1GB), ($total / 1GB)) }
    }
    $fs.Close(); $in.Close(); $cli.Dispose()
    return ($feito -ge $total)
  } catch { Aviso "Falhou o descarregamento: $($_.Exception.Message)"; return $false }
}
function Obter-LlamaBin($pasta, $bin) {
  # 3) llama.cpp para Windows com CUDA (versao mais recente)
  $tagFich = Join-Path $bin 'versao.txt'
  # Se o llama.cpp ja esta instalado, nao se descarrega de novo (nem se consulta o GitHub)
  $srv = Get-ChildItem -LiteralPath $bin -Recurse -Filter 'llama-server.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
  # Versao antiga sem a cache de especialistas (--moe-cache-mib, ~30% mais rapido em placas de 8 GB): atualiza
  $llamaVelho = $false
  if ($srv) { try { $llamaVelho = -not ((& $srv.FullName --help 2>&1 | Out-String) -match '--moe-cache-mib') } catch { } }
  if ($llamaVelho) {
    Write-Host "  O llama.cpp instalado e antigo (sem cache de especialistas): a atualizar..."
    Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Remove-Item -LiteralPath $tagFich -Force -ErrorAction SilentlyContinue
  }
  if ($srv -and -not $llamaVelho) { Ok "llama.cpp ja instalado (nao descarrego de novo)" } else {
  try {
    $rels = @(Invoke-RestMethod 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15' -Headers @{ 'User-Agent' = 'IA-Local' } -TimeoutSec 30)
    # a versao mais recente pode ainda nao ter os ficheiros carregados: usa a mais recente que ja os tenha
    $rel = $rels | Where-Object { @($_.assets | Where-Object { $_.name -match '^llama-.*-bin-win-cuda-[\d.]+-x64\.zip$' }).Count -gt 0 } | Select-Object -First 1
    if (-not $rel) { throw 'nenhuma das ultimas versoes do llama.cpp tem o pacote CUDA para Windows' }
    $tagAtual = if (Test-Path $tagFich) { (Get-Content $tagFich -Raw).Trim() } else { '' }
    if (-not (Test-Path (Join-Path $bin 'llama-server.exe')) -or $tagAtual -ne $rel.tag_name) {
      $cands = @($rel.assets | Where-Object { $_.name -match '^llama-.*-bin-win-cuda-[\d.]+-x64\.zip$' })
      if ($cands.Count -eq 0) { throw 'nao encontrei o pacote CUDA do llama.cpp para Windows' }
      $zipA = $cands | Sort-Object { [version]([regex]::Match($_.name, 'cuda-([\d.]+)-x64').Groups[1].Value) } -Descending | Select-Object -First 1
      $ver = [regex]::Match($zipA.name, 'cuda-([\d.]+)-x64').Groups[1].Value
      $zipR = $rel.assets | Where-Object { $_.name -match "^cudart-llama-bin-win-cuda-$([regex]::Escape($ver))-x64\.zip$" } | Select-Object -First 1
      foreach ($a in @($zipA, $zipR)) {
        if (-not $a) { continue }
        Write-Host "  A descarregar $($a.name)..."
        $z = Join-Path $pasta $a.name
        if (-not (Baixar-Ficheiro $a.browser_download_url $z "llama.cpp ($($rel.tag_name))")) { throw "download de $($a.name) falhou" }
        Expand-Archive -LiteralPath $z -DestinationPath $bin -Force
        Remove-Item -LiteralPath $z -Force -ErrorAction SilentlyContinue
      }
      Set-Content -Path $tagFich -Value $rel.tag_name -Encoding ASCII
    }
    $srv = Get-ChildItem -LiteralPath $bin -Recurse -Filter 'llama-server.exe' | Select-Object -First 1
    if (-not $srv) { throw 'llama-server.exe nao encontrado no pacote' }
  } catch { Aviso "Nao consegui obter o llama.cpp: $($_.Exception.Message)"; return $null }
  }
  return $srv
}
function Obter-Q4 {
  # Qwen4 35B-A3B da Unsloth em 4 bits (UD-IQ4_XS, ~32 GB com a tabela engram): o do artigo da XDA (~40 tok/s numa placa de 8 GB
  # com a cache de especialistas). Corre no mesmo llama.cpp (porta 8081) que o comprimido.
  if ($UsarBasalt) {
    # O Basalt tem o seu proprio ficheiro do modelo e e preparado mais a frente (Obter-Basalt): aqui nao se descarrega nada
    $script:SoBasalt = $true
    $script:LlamaCfg = @{ exe = $null; alias = 'qwen4-q4'; q4 = $true }
    Ok "Qwen4: usa o motor Basalt (sem descarregar a copia de reserva do llama.cpp)"
    return $true
  }
  $pasta = Join-Path $HOME 'IA-Local-llamacpp'
  $bin = Join-Path $pasta 'bin'
  $mod = Join-Path $pasta 'modelos-q4'
  New-Item -ItemType Directory -Force -Path $bin, $mod | Out-Null
  $repo = 'unsloth/Qwen4-35B-A3B-GGUF'
  try {
    $info = Invoke-RestMethod "https://huggingface.co/api/models/${repo}?blobs=true" -TimeoutSec 30
    $todos = @($info.siblings | Where-Object { $_.rfilename -match '\.gguf$' -and $_.rfilename -match 'UD-IQ4_XS' -and $_.rfilename -notmatch 'mmproj' })
  } catch { Aviso "Nao consegui ler a lista de ficheiros do Hugging Face: $($_.Exception.Message)"; return $false }
  if ($todos.Count -eq 0) { Aviso "Nao encontrei o UD-IQ4_XS no repositorio $repo. Ignorado."; return $false }
  # Partes (-00001-of-0000N): descarregam-se todas, na mesma pasta (o llama.cpp junta-as sozinho); senao um so ficheiro
  $partes = @($todos | Where-Object { $_.rfilename -match '-\d{5}-of-\d{5}\.gguf$' } | Sort-Object rfilename)
  if ($partes.Count -eq 0) { $partes = @($todos | Sort-Object size -Descending | Select-Object -First 1) }
  $livre = 0
  try { $livre = (Get-PSDrive ((Split-Path -Qualifier $HOME).TrimEnd(':'))).Free / 1GB } catch { }
  $jaTem = 0
  foreach ($pt in $partes) { $d = Join-Path $mod (Split-Path $pt.rfilename -Leaf); if (Test-Path $d) { $jaTem += (Get-Item $d).Length } }
  $precisa = ((($partes | Measure-Object size -Sum).Sum) - $jaTem) / 1GB + 2
  if ($livre -gt 0 -and $livre -lt $precisa) { Aviso ("Espaco livre insuficiente para o Qwen4 4 bits ({0:N0} GB; preciso de {1:N0} GB). Ignorado." -f $livre, $precisa); return $false }
  $srv = Obter-LlamaBin $pasta $bin
  if (-not $srv) { return $false }
  $primeiro = $null
  foreach ($pt in $partes) {
    $dest = Join-Path $mod (Split-Path $pt.rfilename -Leaf)
    if (-not $primeiro) { $primeiro = $dest }
    $url = "https://huggingface.co/$repo/resolve/main/" + (($pt.rfilename -split '/' | ForEach-Object { [uri]::EscapeDataString($_) }) -join '/')
    Write-Host "  A descarregar $($pt.rfilename) (Hugging Face)..."
    if (-not (Baixar-Ficheiro $url $dest 'Qwen4 4 bits (UD-IQ4_XS)')) { Aviso "Download incompleto; volta a correr para continuar de onde parou."; return $false }
  }
  $script:LlamaCfg = @{ exe = $srv.FullName; modelo = $primeiro; ngram = $null; pasta = $pasta; alias = 'qwen4-q4'; q4 = $true }
  Ok "Qwen4 4 bits (llama.cpp) descarregado. O servidor arranca na porta 8081."
  return $true
}
function Obter-Gsq {
  # Qwen4 comprimido (ISTA-DASLab GSQ-RCO): nao corre no Ollama; precisa do llama.cpp (PR #33626) e da tabela n-gram (ficheiro "parte 2").
  # Descarrega o llama.cpp (CUDA), a parte 1 do IQ3_XXS e a tabela n-gram; o servidor e criado mais abaixo (porta 8081) e ligado ao Open WebUI.
  $pasta = Join-Path $HOME 'IA-Local-llamacpp'
  $bin = Join-Path $pasta 'bin'
  $mod = Join-Path $pasta 'modelos'
  New-Item -ItemType Directory -Force -Path $bin, $mod | Out-Null
  $repo = 'ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF'
  # 1) Lista de ficheiros do repositorio
  try {
    $info = Invoke-RestMethod "https://huggingface.co/api/models/${repo}?blobs=true" -TimeoutSec 30
    $todos = @($info.siblings | Where-Object { $_.rfilename -match '\.gguf$' })
  } catch { Aviso "Nao consegui ler a lista de ficheiros do Hugging Face: $($_.Exception.Message)"; return $false }
  $parte1 = $todos | Where-Object { $_.rfilename -match 'IQ3_XXS' -and $_.rfilename -match '-0*1-of-\d+\.gguf$' -and $_.rfilename -notmatch '^ngram/|mmproj' } | Select-Object -First 1
  $bf16 = $todos | Where-Object { $_.rfilename -match '^ngram/.*BF16\.gguf$' } | Select-Object -First 1
  $q8 = $todos | Where-Object { $_.rfilename -match '^ngram/.*Q8_0\.gguf$' } | Select-Object -First 1
  if (-not $parte1 -or (-not $bf16 -and -not $q8)) { Aviso "Nao encontrei no repositorio a parte 1 do IQ3_XXS e a tabela n-gram. Ignorado."; return $false }
  # 2) Espaco: BF16 (41 GB, recomendada) se houver folga, senao Q8_0 (22 GB)
  $livre = 0
  try { $livre = (Get-PSDrive ((Split-Path -Qualifier $HOME).TrimEnd(':'))).Free / 1GB } catch { }
  $ng = $bf16
  if (-not $ng -or ($q8 -and $livre -gt 0 -and $livre -lt 75)) { $ng = $q8 }
  $precisa = ([double]$parte1.size + [double]$ng.size) / 1GB + 2
  if ($livre -gt 0 -and $livre -lt $precisa) { Aviso ("Espaco livre insuficiente ({0:N0} GB; preciso de {1:N0} GB). Ignorado." -f $livre, $precisa); return $false }
  # 3) llama.cpp para Windows com CUDA (partilhado com o Qwen4 4 bits)
  $srv = Obter-LlamaBin $pasta $bin
  if (-not $srv) { return $false }
  # 4) Ficheiros do modelo (retomaveis)
  $dest1 = Join-Path $mod (Split-Path $parte1.rfilename -Leaf)
  $destN = Join-Path $mod (Split-Path $ng.rfilename -Leaf)
  foreach ($par in @(@($parte1.rfilename, $dest1, 'Qwen4 comprimido (IQ3_XXS)'), @($ng.rfilename, $destN, 'Qwen4 tabela n-gram'))) {
    $url = "https://huggingface.co/$repo/resolve/main/" + (($par[0] -split '/' | ForEach-Object { [uri]::EscapeDataString($_) }) -join '/')
    Write-Host "  A descarregar $($par[0]) (Hugging Face)..."
    if (-not (Baixar-Ficheiro $url $par[1] $par[2])) { Aviso "Download incompleto; volta a correr para continuar de onde parou."; return $false }
  }
  $script:LlamaCfg = @{ exe = $srv.FullName; modelo = $dest1; ngram = $destN; pasta = $pasta; alias = 'qwen4-gsq'; q4 = $false }
  Ok "Qwen4 comprimido (llama.cpp) descarregado. O servidor arranca na porta 8081."
  return $true
}

# ---------------------------------------------------------------- Motor Basalt (opcional, experimental)
# Basalt: motor de inferencia feito para placas NVIDIA Blackwell (RTX 50), com rascunho DFlash 2 (propoe varias palavras de uma vez
# e o modelo confirma: mesma resposta, mais depressa). Serve o Qwen4 na MESMA porta (8081) e com o MESMO nome (qwen4-q4): o chat,
# a app e o Automatico nao mudam. Se nao arrancar, o instalador volta ao llama.cpp.
$script:BasaltCfg = $null
# Com o Basalt nao se instala o Qwen4 do llama.cpp como reserva (32 GB so para o caso de o Basalt falhar): se ele nao arrancar,
# responde o modelo rapido do Ollama
$script:SoBasalt = $false
$script:SemBasalt = 'O Qwen4 fica por instalar; responde o modelo rapido.'
function Obter-Basalt {
  # Fecha o motor antes de mexer nele e impede que alguem o ligue a meio; o instalador volta a liga-lo no fim, ja com a configuracao nova
  Set-Content -LiteralPath (Join-Path $HOME 'IA-Local-motor-em-atualizacao.txt') -Value (Get-Date -Format o) -ErrorAction SilentlyContinue
  Get-Process -Name 'basalt' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
  $pasta = Join-Path $HOME 'IA-Local-basalt'
  $mod = Join-Path $pasta 'modelos'
  New-Item -ItemType Directory -Force -Path $pasta, $mod | Out-Null
  $regB = Join-Path $regDir 'basalt-instalacao.log'
  $exe = Get-ChildItem -LiteralPath $pasta -Recurse -Filter 'basalt.exe' -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\\.venv\\' -and $_.Directory.Name -eq 'bin' } | Select-Object -First 1
  $tagF = Join-Path $pasta 'versao.txt'
  # 1) Motor (ultima versao para Windows x64)
  try {
    $rel = Invoke-RestMethod 'https://api.github.com/repos/jesdga95/basalt/releases/latest' -Headers @{ 'User-Agent' = 'IA-Local' } -TimeoutSec 30
    $zipA = $rel.assets | Where-Object { $_.name -match 'windows-x64\.zip$' } | Select-Object -First 1
    $tagAtual = if (Test-Path $tagF) { (Get-Content $tagF -Raw).Trim() } else { '' }
    if (-not $zipA) { throw "a versao $($rel.tag_name) nao tem o pacote para Windows" }
    if (-not $exe -or $tagAtual -ne $rel.tag_name) {
      Get-Process -Name 'basalt' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
      $z = Join-Path $pasta $zipA.name
      Write-Host "  A descarregar o motor Basalt $($rel.tag_name)..."
      if (-not (Baixar-Ficheiro $zipA.browser_download_url $z "Basalt $($rel.tag_name)")) { throw 'o download do motor falhou' }
      $destM = Join-Path $pasta ("motor-" + ($rel.tag_name -replace '[^\w.-]', ''))
      Remove-Item -LiteralPath $destM -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive -LiteralPath $z -DestinationPath $destM -Force
      Remove-Item -LiteralPath $z -Force -ErrorAction SilentlyContinue
      $exe = Get-ChildItem -LiteralPath $destM -Recurse -Filter 'basalt.exe' | Where-Object { $_.Directory.Name -eq 'bin' } | Select-Object -First 1
      if (-not $exe) { throw 'basalt.exe nao encontrado no pacote' }
      Set-Content -Path $tagF -Value $rel.tag_name -Encoding ASCII
      Get-ChildItem -LiteralPath $pasta -Directory -Filter 'motor-*' | Where-Object { $_.FullName -ne $destM } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    } else { Ok "Motor Basalt ja instalado ($tagAtual)" }
  } catch { if (-not $exe) { Aviso "Nao consegui obter o motor Basalt: $($_.Exception.Message). $script:SemBasalt"; return $false } }
  $raiz = $exe.Directory.Parent.FullName
  $binB = $exe.Directory.FullName
  # 2) cuBLAS 13 (o Basalt carrega-o ao arrancar): do pacote do llama.cpp, se la estiver; senao do pacote oficial da NVIDIA (pip)
  foreach ($dll in 'cublas64_13.dll', 'cublasLt64_13.dll') {
    if (Test-Path (Join-Path $binB $dll)) { continue }
    $c = Get-ChildItem -LiteralPath (Join-Path $HOME 'IA-Local-llamacpp') -Recurse -Filter $dll -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { Copy-Item -LiteralPath $c.FullName -Destination $binB -Force }
  }
  if (-not (Test-Path (Join-Path $binB 'cublasLt64_13.dll'))) {
    try {
      $tmpW = Join-Path $pasta 'cublas-tmp'
      Remove-Item -LiteralPath $tmpW -Recurse -Force -ErrorAction SilentlyContinue
      & $base -m pip download 'nvidia-cublas>=13,<14' --no-deps --only-binary=:all: --platform win_amd64 -d $tmpW -q 2>&1 | Out-File -Append $regB
      $whl = Get-ChildItem -LiteralPath $tmpW -Filter '*.whl' -ErrorAction SilentlyContinue | Select-Object -First 1
      if ($whl) {
        $zw = Join-Path $tmpW 'w.zip'; Copy-Item -LiteralPath $whl.FullName $zw
        Expand-Archive -LiteralPath $zw -DestinationPath (Join-Path $tmpW 'x') -Force
        Get-ChildItem -LiteralPath (Join-Path $tmpW 'x') -Recurse -Filter 'cublas*64_13.dll' | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $binB -Force }
      }
      Remove-Item -LiteralPath $tmpW -Recurse -Force -ErrorAction SilentlyContinue
    } catch { }
  }
  if (-not (Test-Path (Join-Path $binB 'cublasLt64_13.dll'))) { Aviso "Falta o cuBLAS 13 para o Basalt (ver $regB). $script:SemBasalt"; return $false }
  # 3) Runtime do Visual C++ (o Basalt 0.9 precisa dele)
  if (-not (Test-Path (Join-Path $env:WINDIR 'System32\vcruntime140_1.dll')) -or -not (Test-Path (Join-Path $env:WINDIR 'System32\msvcp140.dll'))) {
    Instalar-Winget 'Microsoft.VCRedist.2015+.x64' 'Visual C++ Redistributable' | Out-Null
  }
  # 4) Ambiente Python do servidor do Basalt: o Basalt precisa de Python 3.12-3.14 (o da IA Local e o 3.11), por isso o uv
  # instala um 3.12 so para ele, dentro da pasta do motor. Corre pelo cmd (o PowerShell 5 trata o progresso do uv como erro).
  if (-not (Test-Path (Join-Path $raiz '.venv\Scripts\python.exe'))) {
    Write-Host "  A preparar o servidor do Basalt (Python 3.12 so para ele, 1-3 minutos)..."
    cmd /c "`"$base`" -m pip install --upgrade uv >> `"$regB`" 2>&1"
    $uv = Join-Path (Split-Path $base) 'Scripts\uv.exe'
    if (-not (Test-Path $uv)) { $uv = (Get-Command uv.exe -ErrorAction SilentlyContinue).Source }
    $uvCmd = if ($uv) { "`"$uv`"" } else { "`"$base`" -m uv" }
    Remove-Item -LiteralPath (Join-Path $raiz '.venv') -Recurse -Force -ErrorAction SilentlyContinue
    # Python 3.12 normal (winget), em vez do que o uv descarrega: o uv cria ligacoes de pasta no AppData e o Windows 11 recusa-as
    # quando o AppData passa por uma juncao ("os error 448: ponto de montagem nao fidedigno")
    $py12 = $null
    try { $py12 = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim() } catch { }
    if (-not $py12 -or -not (Test-Path $py12)) {
      Instalar-Winget 'Python.Python.3.12' 'Python 3.12 (para o Basalt)' | Out-Null
      try { $py12 = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim() } catch { }
      if (-not $py12 -or -not (Test-Path $py12)) { $py12 = @(Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe') -ErrorAction SilentlyContinue)[0].FullName }
    }
    if (-not $py12 -or -not (Test-Path $py12)) { Aviso "Nao consegui instalar o Python 3.12 para o Basalt. $script:SemBasalt"; return $false }
    # Cache e Pythons do uv dentro da pasta do Basalt (fora do AppData) e sem downloads de Python
    $uvAmb = "set UV_CACHE_DIR=$pasta\uv-cache&& set UV_PYTHON_INSTALL_DIR=$pasta\uv-python&& set UV_PYTHON_DOWNLOADS=never&& set UV_LINK_MODE=copy&&"
    cmd /c "$uvAmb cd /d `"$raiz`" && $uvCmd sync --python `"$py12`" >> `"$regB`" 2>&1"
    if (-not (Test-Path (Join-Path $raiz '.venv\Scripts\python.exe'))) {
      Aviso "Nao consegui preparar o servidor do Basalt. Ultimas linhas de $regB :"
      Get-Content $regB -Tail 6 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
      Aviso "$script:SemBasalt"
      return $false
    }
    Ok "Servidor do Basalt preparado (Python 3.12)"
  }
  # 5) Verificacao do proprio Basalt (placa, driver, cuBLAS, Python)
  $docF = Join-Path $pasta 'doctor.txt'
  # Com a porta dele (8081): sem isto verificava a 8080, que e a do chat, e dava erro sempre que o Open WebUI estava ligado
  cmd /c "cd /d `"$raiz`" && `"$($exe.FullName)`" doctor --host 127.0.0.1 --port 8081 > `"$docF`" 2>&1"
  $codDoc = $LASTEXITCODE
  $doc = Get-Content $docF -Raw -ErrorAction SilentlyContinue
  $doc | Out-File -Append $regB
  # Porta ocupada nao e um problema da maquina (e o proprio Qwen4 a correr: o instalador para-o e volta a arranca-lo)
  $errosDoc = @($doc -split "`n" | Where-Object { $_ -match 'error:' -and $_ -notmatch 'is not free|a problem above stops' })
  if ($codDoc -ne 0 -and $errosDoc.Count -eq 0) { $codDoc = 0; Ok "Basalt verificado (a porta 8081 estava ocupada pelo Qwen4 em uso; nao e problema)" }
  if ($codDoc -ne 0) { Aviso ("O Basalt diz que falta algo nesta maquina: " + (($doc -split "`n" | Where-Object { $_ -match '\S' } | Select-Object -Last 3) -join ' | ') + ". $script:SemBasalt"); return $false }
  # 6) Modelo: o pacote oficial NVFP4 do Qwen4-35B-A3B (mesma qualidade que o UD-IQ4_XS; ~39 GB)
  $repo = 'jesdga/Qwen4-35B-A3B-Basalt'; $nomeF = 'Qwen4-35B-A3B-NVFP4.basalt'
  $destF = Join-Path $mod $nomeF
  $tam = 0; $oidRemoto = ''
  try {
    $sib = @((Invoke-RestMethod "https://huggingface.co/api/models/${repo}?blobs=true" -TimeoutSec 30).siblings | Where-Object { $_.rfilename -eq $nomeF })[0]
    $tam = [int64]$sib.size; if ($sib.lfs) { $oidRemoto = $sib.lfs.oid }
  } catch { }
  $tem = if (Test-Path -LiteralPath $destF) { (Get-Item -LiteralPath $destF).Length } else { 0 }
  # Tamanho do modelo ja verificado: se o Hugging Face nao responder, um modelo completo continua a servir
  $fTam = Join-Path $pasta 'modelo-completo.txt'
  $fOid = Join-Path $pasta 'modelo-oid.txt'
  $oidLocal = if (Test-Path -LiteralPath $fOid) { (Get-Content -LiteralPath $fOid -Raw -ErrorAction SilentlyContinue).Trim() } else { '' }
  if (-not $tam -and $tem -gt 0) { try { if ([int64]((Get-Content -LiteralPath $fTam -Raw -ErrorAction Stop).Trim()) -eq $tem) { $tam = $tem } } catch { } }
  # Correcao do mesmo tamanho (ex.: Unsloth/jesdga substituem o ficheiro sem mudar o nome nem o tamanho): sem comparar o oid,
  # o download por bytes via-se "ja completo" (416) e nunca dava pela troca, ficando preso na versao antiga para sempre.
  if ($tam -and $tem -eq $tam -and $oidRemoto -and $oidLocal -and $oidRemoto -ne $oidLocal) {
    Write-Host "  Ha uma versao corrigida do modelo no Hugging Face (mesmo tamanho); a descarregar de novo..."
    Remove-Item -LiteralPath $destF -Force -ErrorAction SilentlyContinue; $tem = 0
  }
  if (-not $tam -or $tem -lt $tam) {
    $livre = 0; try { $livre = (Get-PSDrive ((Split-Path -Qualifier $HOME).TrimEnd(':'))).Free / 1GB } catch { }
    $precisa = ([Math]::Max($tam, 42GB) - $tem) / 1GB + 3
    if ($livre -gt 0 -and $livre -lt $precisa) { Aviso ("Espaco insuficiente para o modelo do Basalt ({0:N0} GB livres; preciso de {1:N0} GB). $script:SemBasalt" -f $livre, $precisa); return $false }
    Write-Host "  A descarregar o Qwen4 para o Basalt (~39 GB; continua de onde parou se for interrompido)..."
    if (-not (Baixar-Ficheiro "https://huggingface.co/$repo/resolve/main/$nomeF" $destF 'Qwen4 para o Basalt (NVFP4)')) { Aviso "Download do modelo do Basalt incompleto: volta a correr o instalador para continuar. $script:SemBasalt"; return $false }
  }
  try {
    Set-Content -LiteralPath $fTam -Value ([string](Get-Item -LiteralPath $destF).Length) -Encoding ASCII
    if ($oidRemoto) { Set-Content -LiteralPath $fOid -Value $oidRemoto -Encoding ASCII }
  } catch { }
  # 7) Configuracao: porta 8081, nome qwen4-q4 (o mesmo do llama.cpp), contexto 64k com a cache em 4 bits (cabe numa placa de 8 GB)
  $cfgB = Join-Path $pasta 'basalt_config.json'
  # Amostragem recomendada para o Qwen4 sem raciocinio (temp 0.7, top-p 0.8, top-k 20): sem ela o Basalt amostra com
  # temperatura 1 e sem cortes, e aparecem palavras de outras linguas ('conocida', 'Julyo') nas respostas em portugues
  # Contexto: 64k (predefinido) ou 128k (opcao "Contexto maior" no instalador; a cache em 4 bits custa ~0,5 GB a mais na placa)
  # Raciocinio: no maximo 2048 tokens por resposta (por omissao o Basalt deixava gastar ~95 000 a pensar, e a resposta vinha cortada)
  $ctxB = if ($Contexto128) { 131072 } else { 65536 }
  $j = [ordered]@{ version = 2; models = @([ordered]@{ model = $destF; alias = 'qwen4-q4'; gpu = 0; kv = 'nvfp4'; 'max-context' = $ctxB; temperature = 0.7; 'top-p' = 0.8; 'top-k' = 20; 'min-p' = 0.0; 'reasoning-budget-tokens' = 2048 }); server = [ordered]@{ host = '127.0.0.1'; port = 8081 } }
  # Modelo grande opcional: Qwen3.8-Flash-Next (176B MoE, ~6B ativos). So com RAM suficiente: o pacote mais pequeno
  # (UD-IQ1_S) tem 65,6 GiB; com 128 GB ou mais vai o NVFP4 (qualidade quase igual ao original). Fica no seletor como
  # 'qwen3.8-flash-next'; o Basalt troca de modelo quando o pedes (demora 1-2 minutos a carregar).
  if ($UsarFlashNext) {
    $repoFN = 'jesdga/Qwen3.8-Flash-Next-Basalt'
    $nomeFN = if ($ramDet -ge 120) { 'Qwen3.8-FN-NVFP4-DQ6_K.basalt' } else { 'Qwen3.8-FN-UD-IQ1_S.basalt' }
    $destFN = Join-Path $mod $nomeFN
    $tamFN = 0
    try { $tamFN = [int64](@((Invoke-RestMethod "https://huggingface.co/api/models/${repoFN}?blobs=true" -TimeoutSec 30).siblings | Where-Object { $_.rfilename -eq $nomeFN })[0].size) } catch { }
    $temFN = if (Test-Path -LiteralPath $destFN) { (Get-Item -LiteralPath $destFN).Length } else { 0 }
    $okFN = $true
    if (-not $tamFN -or $temFN -lt $tamFN) {
      $livre = 0; try { $livre = (Get-PSDrive ((Split-Path -Qualifier $HOME).TrimEnd(':'))).Free / 1GB } catch { }
      $precisa = ([Math]::Max($tamFN, 70GB) - $temFN) / 1GB + 5
      if ($livre -gt 0 -and $livre -lt $precisa) { Aviso ("Espaco insuficiente para o Qwen3.8-Flash-Next ({0:N0} GB livres; preciso de {1:N0} GB)." -f $livre, $precisa); $okFN = $false }
      elseif (-not (Baixar-Ficheiro "https://huggingface.co/$repoFN/resolve/main/$nomeFN" $destFN "Qwen3.8-Flash-Next ($nomeFN)")) { Aviso "Download do Qwen3.8-Flash-Next incompleto: volta a correr o instalador para continuar."; $okFN = $false }
    }
    if ($okFN) {
      $j.models += [ordered]@{ model = $destFN; alias = 'qwen3.8-flash-next'; gpu = 0; kv = 'nvfp4'; 'max-context' = 32768; temperature = 0.7; 'top-p' = 0.8; 'top-k' = 20; 'min-p' = 0.0 }
      Ok "Qwen3.8-Flash-Next pronto no Basalt (escolhe 'qwen3.8-flash-next' no seletor; a troca de modelo demora 1-2 minutos)"
    }
  }
  # Configuracao simples (sem cache no disco nem previsao escolhida): usada se o motor recusar a completa
  # RAM: por omissao o motor enche-a ate ~2,6 GB livres e recusa pedidos abaixo de 2 GB; bastava outro programa abrir para o chat
  # dar erro ("RAM low"). Agora so recusa abaixo de 1 GB, e (na configuracao completa) deixa ~1,5 GB a mais livres
  $j.models[0]['ram-reserve-mib'] = 1024
  $cfgS = Join-Path $pasta 'basalt_config_simples.json'
  [IO.File]::WriteAllText($cfgS, ($j | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
  # Conversas guardadas no SSD: o motor so atende um pedido de cada vez e, com pouca RAM livre, deitava fora a leitura da conversa
  # sempre que aparecia outro pedido (em 57 de 78 pedidos grandes releu tudo). Assim volta a le-la do disco. Maximo 8 GB.
  if ($ramDet -lt 40) { $j.models[0]['resident-budget-gib'] = 13 }
  $j.models[0]['conversation-cache-disk-mib'] = 8192
  $j.models[0]['conversation-cache-disk-min-tokens'] = 2048
  # Com 32 GB: 4 GB livres e nao 2. A 28/12 as conversas guardadas enchiam a RAM e bastava abrir o Chrome dos testes para o motor parar a meio
  $j.models[0]['conversation-cache-min-free-mib'] = $(if ($ramDet -lt 40) { 4096 } else { 2048 })
  # Previsao de palavras mais rapida nesta maquina (medida pelo instalador uma vez por versao do motor)
  $versaoB = try { ([string](Get-Content -LiteralPath $tagF -Raw -ErrorAction Stop)).Trim() } catch { '' }
  $fichPrev = Join-Path $pasta 'previsao.json'
  $prevB = $null
  try { $prevB = Get-Content -LiteralPath $fichPrev -Raw -ErrorAction Stop | ConvertFrom-Json } catch { }
  $medirPrev = -not ($prevB -and $prevB.versao -eq $versaoB)
  if (-not $medirPrev -and $prevB.escolha -eq 'mtp') { $j.models[0]['drafter'] = 'mtp' }
  [IO.File]::WriteAllText($cfgB, ($j | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
  $script:BasaltCfg = @{ exe = $exe.FullName; raiz = $raiz; config = $cfgB; simples = $cfgS; config32k = $null; versao = $versaoB; fichPrev = $fichPrev; medirPrev = $medirPrev }
  # Configuracao de reserva (contexto 32k e rascunho MTP, a recomendada para 8 GB), usada se a de 64k nao arrancar
  $cfgB2 = Join-Path $pasta 'basalt_config_32k.json'
  $j.models[0]['max-context'] = 32768; $j.models[0]['drafter'] = 'mtp'; $j.models[0].Remove('resident-budget-gib')
  [IO.File]::WriteAllText($cfgB2, ($j | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
  $script:BasaltCfg.config32k = $cfgB2
  Ok "Motor Basalt pronto (Qwen4 NVFP4, porta 8081)"
  return $true
}

# Velocidade a escrever: prosa, codigo e lista (o motor preve melhor umas do que outras), so o tempo de escrita
function Medir-Escrita {
  $tok = 0; $seg = 0.0
  foreach ($p in 'Explica em tres paragrafos como funciona a energia solar numa casa em Portugal.', 'Escreve uma pagina HTML com um relogio digital, um botao de alarme e o JavaScript necessario.', 'Resume em pontos as diferencas entre um carro eletrico e um carro a gasoleo, com precos, autonomia e manutencao.') {
    $c = @{ model = 'qwen4-q4'; messages = @(@{ role = 'user'; content = $p }); max_tokens = 350; temperature = 0; stream = $false; reasoning_effort = 'none' } | ConvertTo-Json -Depth 5
    $r = $null
    for ($t = 0; $t -lt 3 -and -not $r; $t++) {
      try { $r = Invoke-RestMethod 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body $c -TimeoutSec 180 } catch { if ($t -eq 2) { throw }; Start-Sleep -Seconds 12 }
    }
    $n = [int]$r.usage.completion_tokens
    if ($n -lt 50 -or -not $r.timings -or -not $r.timings.predicted_ms) { return 0 }
    $tok += $n; $seg += [double]$r.timings.predicted_ms / 1000
  }
  if ($seg -le 0) { return 0 }
  return [Math]::Round($tok / $seg, 1)
}

# Reinicia o Basalt sem que o arranque automatico passe para outra configuracao (usa a mesma pausa das imagens)
function Reiniciar-Basalt {
  $fp = Join-Path $HOME 'IA-Local-pausa-llama.txt'
  try {
    [IO.File]::WriteAllText($fp, [string]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + 120))
    Get-Process -Name 'basalt' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 6
  } finally { Remove-Item -LiteralPath $fp -Force -ErrorAction SilentlyContinue }
  Start-Process wscript -ArgumentList '//B', "`"$oculto`"", "`"$($script:LlamaLauncher)`"" -WindowStyle Hidden
  for ($n = 0; $n -lt 36; $n++) { Start-Sleep -Seconds 5; if (Pronto-8081) { return $true } }
  return $false
}

function Afinar-Previsao {
  $b = $script:BasaltCfg
  Write-Host "  A comparar as duas formas de prever palavras do Basalt (so uma vez por versao do motor, 2-3 minutos)..."
  $original = [IO.File]::ReadAllText($b.config)
  $v1 = Medir-Escrita
  if ($v1 -le 0) { return }
  $escolha = 'dflash2'; $v2 = 0
  try {
    $k = $original | ConvertFrom-Json
    @($k.models)[0] | Add-Member -NotePropertyName 'drafter' -NotePropertyValue 'mtp' -Force
    [IO.File]::WriteAllText($b.config, ($k | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
    if (Reiniciar-Basalt) { $v2 = Medir-Escrita }
    if ($v2 -gt $v1 * 1.05) { $escolha = 'mtp' }
  } finally {
    if ($escolha -ne 'mtp') {
      [IO.File]::WriteAllText($b.config, $original, (New-Object Text.UTF8Encoding $false))
      if (-not (Reiniciar-Basalt)) { Aviso "O Qwen4 esta a demorar a voltar; a bandeja liga-o sozinha." }
    }
  }
  # Fica registado mesmo que a segunda nao tenha arrancado, para nao repetir a experiencia em cada instalacao
  [IO.File]::WriteAllText($b.fichPrev, (@{ versao = $b.versao; escolha = $escolha; dflash2 = $v1; mtp = $v2 } | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
  Ok "Previsao de palavras: fica '$escolha' (dflash2 $v1 tokens/s, mtp $(if ($v2 -gt 0) { "$v2 tokens/s" } else { 'nao arrancou' }))"
}

function Puxar-Modelo($m) {
  if ($m -eq $script:GsqTag) { return (Obter-Gsq) }
  if ($m -eq $script:Q4Tag) { return (Obter-Q4) }
  Write-Host "  A descarregar $m..."
  $script:ultimoPct = -1
  # Pela API do Ollama, para mostrar o progresso real do download
  try {
    Add-Type -AssemblyName System.Net.Http
    $cli = New-Object System.Net.Http.HttpClient
    $cli.Timeout = [TimeSpan]::FromHours(8)
    $req = New-Object System.Net.Http.HttpRequestMessage 'POST', 'http://127.0.0.1:11434/api/pull'
    $req.Content = New-Object System.Net.Http.StringContent((@{ model = $m; stream = $true } | ConvertTo-Json), [Text.Encoding]::UTF8, 'application/json')
    $res = $cli.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).Result
    $rd = New-Object IO.StreamReader($res.Content.ReadAsStreamAsync().Result)
    $erro = $null; $fim = $false
    while ($null -ne ($linha = $rd.ReadLine())) {
      if (-not $linha.Trim()) { continue }
      $j = $linha | ConvertFrom-Json
      if ($j.error) { $erro = $j.error; break }
      if ($j.total -and $j.completed) {
        Progresso (100.0 * $j.completed / $j.total) ("{0} - {1:N1} de {2:N1} GB" -f $m, ($j.completed / 1GB), ($j.total / 1GB))
      } elseif ($j.status) {
        if ($Progresso) { Emitir 'INFO' "$m - $($j.status)" }
      }
      if ($j.status -eq 'success') { $fim = $true }
    }
    $rd.Close(); $cli.Dispose()
    if ($fim) { Ok "$m pronto"; return $true }
    if ($erro) { Aviso "Nao foi possivel descarregar ${m}: $erro"; return $false }
  } catch {
    Write-Host "    (a usar o ollama pull: $($_.Exception.Message))" -ForegroundColor DarkGray
  }
  & $ollama pull $m | Out-Host
  if ($LASTEXITCODE -ne 0) { Aviso "Nao foi possivel descarregar $m"; return $false }
  Ok "$m pronto"; return $true
}
$okRapido = Puxar-Modelo $escolha.rapido
$okGrande = $false
if (-not $SemModeloGrande) {
  $okGrande = Puxar-Modelo $escolha.grande
  if ($okGrande -and ((& $ollama list) -match 'qwen3-coder:30b')) {
    & $ollama rm 'qwen3-coder:30b' | Out-Host
    Ok "Modelo antigo qwen3-coder:30b removido (espaco libertado)"
  }
}
# Modelo de pesquisa nos projetos (a IA encontra as partes certas do codigo das tuas apps)
$okEmbed = Puxar-Modelo 'nomic-embed-text'
foreach ($x in @($escolha.extras)) {
  if (-not $x -or $SemModeloGrande) { continue }
  if ($x -match 'Qwen4' -and $x -notmatch '^llamacpp:') {
    # O Qwen4 precisa do Ollama 0.40.21 ou mais recente
    $verOk = $true
    try { $v = [version]((Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 5).version -replace '[^0-9.].*$', ''); $verOk = ($v -ge [version]'0.40.21') } catch { }
    if (-not $verOk) { Aviso "O $x precisa do Ollama 0.40.21 ou mais recente (atualiza o Ollama e volta a correr). Ignorado."; continue }
  }
  Puxar-Modelo $x | Out-Null
}
if (-not $okRapido -and -not $okGrande) { Falha "Nenhum modelo foi descarregado. Verifica a internet e volta a correr." }
$modeloPrincipal = if ($okGrande) { $escolha.grande } else { $escolha.rapido }
# Qwen4 (36 GB) numa placa de 8 GB: variante afinada (contexto mais pequeno e sem "rascunho" do Ollama),
# que o torna bem mais rapido do que com as definicoes por defeito
if ($okGrande -and $modeloPrincipal -match '^qwen4') {
  $nomeRapido = 'qwen4-rapido'
  $base = $modeloPrincipal
  $ctxQ = $(if ($escolha.contextoManual) { [int]$escolha.contexto } else { 16384 })
  $tentativas = @(
    @("PARAMETER num_ctx $ctxQ", 'PARAMETER draft_num_predict 0'),
    @("PARAMETER num_ctx $ctxQ")
  )
  $criado = $false
  foreach ($params in $tentativas) {
    $mf = Join-Path $env:TEMP 'Modelfile-qwen4-rapido'
    Escrever-Utf8 $mf ((@("FROM $base") + $params) -join "`n")
    & $ollama create $nomeRapido -f $mf 2>&1 | Out-Host
    if ($LASTEXITCODE -eq 0) { $criado = $true; break }
  }
  if ($criado) { $modeloPrincipal = $nomeRapido; Ok "Variante afinada criada: $nomeRapido (contexto $ctxQ)" }
  else { Aviso "Nao consegui criar a variante afinada do Qwen4; fica com as definicoes por defeito." }
}
Ok "Modelo principal: $modeloPrincipal"
# Modelo rapido na placa: por omissao o Ollama deixa camadas no processador (reserva ~1,9 GB da placa, sobretudo para ler imagens).
# Mede tres formas (como esta; so os nucleos rapidos do processador; tudo na placa, com a leitura de imagens no processador) e fica com a melhor.
function Medir-Ollama($modelo, $op) {
  $o = @{ num_predict = 220; temperature = 0 }
  foreach ($k in $op.Keys) { $o[$k] = $op[$k] }
  $melhor = 0.0
  foreach ($vez in 1, 2) {
    $c = @{ model = $modelo; prompt = 'Explica em varios paragrafos como funciona a energia solar numa casa em Portugal.'; stream = $false; think = $false; keep_alive = '2m'; options = $o } | ConvertTo-Json -Depth 5
    $r = Invoke-RestMethod 'http://127.0.0.1:11434/api/generate' -Method Post -ContentType 'application/json; charset=utf-8' -Body $c -TimeoutSec 240
    if ([int]$r.eval_count -ge 60 -and [double]$r.eval_duration -gt 0) { $melhor = [Math]::Max($melhor, [int]$r.eval_count / ([double]$r.eval_duration / 1e9)) }
  }
  return [Math]::Round($melhor, 1)
}
function Largar-Ollama { try { foreach ($m in @((Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 5).models)) { Invoke-RestMethod 'http://127.0.0.1:11434/api/generate' -Method Post -ContentType 'application/json' -Body (@{ model = $m.name; keep_alive = 0 } | ConvertTo-Json) -TimeoutSec 30 | Out-Null } } catch { }; Start-Sleep -Seconds 3 }
function Placa-Livre { try { return [int](((& nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits) | Select-Object -First 1).Trim()) } catch { return 0 } }
function Reiniciar-Ollama { Parar-Ollama; Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden; return (Esperar-Ollama 60) }
function Definir-Mmproj($v) { [Environment]::SetEnvironmentVariable('LLAMA_ARG_MMPROJ_OFFLOAD', $v, 'User'); if ($v) { $env:LLAMA_ARG_MMPROJ_OFFLOAD = $v } else { Remove-Item Env:LLAMA_ARG_MMPROJ_OFFLOAD -ErrorAction SilentlyContinue } }
function Afinar-Rapido {
  $mR = [string]$escolha.rapido
  if (-not $okRapido -or -not $mR -or $mR -match 'llamacpp') { return }
  $fAf = Join-Path $HOME 'open-webui\ollama-afinado.json'
  $nV = 'ia-placa-embed'   # (com "embed" no nome fica fora das listas de modelos para conversar)
  $info = (Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 15).models
  $dig = [string](@($info | Where-Object { $_.name -eq $mR })[0].digest)
  $vOl = [string](Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 5).version
  $chave = "$mR|$dig|$vOl|$($escolha.contexto)|1"
  try { $ant = Get-Content -LiteralPath $fAf -Raw -ErrorAction Stop | ConvertFrom-Json } catch { $ant = $null }
  if ($ant -and $ant.chave -eq $chave -and (-not $ant.variante -or @($info | Where-Object { $_.name -like "$nV*" }))) { Ok "Modelo rapido ja afinado ($($ant.resumo))"; return }
  Write-Host "  A medir a melhor forma de correr o $mR neste portatil (2 a 4 minutos)..."; Emitir 'INFO' "A medir a melhor forma de correr o $mR (2 a 4 minutos)"
  $ctx = [int]$escolha.contexto; if ($ctx -lt 4096) { $ctx = 32768 }
  Definir-Mmproj $null
  if (-not (Reiniciar-Ollama)) { return }
  $base = 0.0; $fios = 0.0; $placa = 0.0; $min = 0
  $nP = 0; try { $cpu = @(Get-CimInstance Win32_Processor)[0]; $nP = [int]($cpu.NumberOfLogicalProcessors - $cpu.NumberOfCores) } catch { }   # so os nucleos rapidos tem dois fios
  try { $base = Medir-Ollama $mR @{ num_ctx = $ctx } } catch { Write-Host "  medida base: $($_.Exception.Message)" }
  if ($base -le 0) { Aviso "Nao consegui medir o $mR; fica como estava."; return }
  if ($nP -ge 4 -and $nP -le 16) { try { $fios = Medir-Ollama $mR @{ num_ctx = $ctx; num_thread = $nP } } catch { Write-Host "  medida nucleos rapidos: $($_.Exception.Message)" } }
  Largar-Ollama
  Definir-Mmproj '0'
  if (Reiniciar-Ollama) {
    $l0 = Placa-Livre
    try {
      $placa = Medir-Ollama $mR @{ num_ctx = $ctx; num_gpu = 99 }
      $l1 = Placa-Livre
      $min = ($l0 - $l1) + 500
      if ($l0 -le 0 -or $l1 -lt 350) { Write-Host "  tudo na placa: so sobravam $l1 MB, nao uso"; $placa = 0.0 }
    } catch { Write-Host "  medida tudo na placa: $($_.Exception.Message)"; $placa = 0.0 }
  }
  $res = [ordered]@{ chave = $chave; modelo = $mR; variante = ''; opcoes = @{}; vram_min = 0; base = $base; nucleos_rapidos = $fios; placa = $placa; resumo = '' }
  if ($placa -gt $base * 1.08 -and $placa -ge $fios) { $res.opcoes = [ordered]@{ num_gpu = 99 }; $res.vram_min = $min }
  elseif ($fios -gt $base * 1.08) { $res.opcoes = [ordered]@{ num_thread = $nP } }
  if ($res.opcoes.Count) {
    $mfV = Join-Path $env:TEMP 'Modelfile-ia-placa'
    Escrever-Utf8 $mfV ((@("FROM $mR", "PARAMETER num_ctx $ctx") + @($res.opcoes.Keys | ForEach-Object { "PARAMETER $_ $($res.opcoes[$_])" })) -join "`n")
    & $ollama create $nV -f $mfV 2>&1 | Out-Host
    if ($LASTEXITCODE -eq 0) { $res.variante = $nV } else { $res.opcoes = @{} }
  }
  $med = "como estava $base, so nucleos rapidos $fios, tudo na placa $placa tok/s"
  $res.resumo = if ($res.opcoes.Contains('num_gpu')) { "tudo na placa; $med" } elseif ($res.opcoes.Contains('num_thread')) { "$nP nucleos rapidos; $med" } else { "fica como estava; $med" }
  if (-not $res.opcoes.Contains('num_gpu')) { Definir-Mmproj $null; [void](Reiniciar-Ollama) } else { Largar-Ollama }
  Escrever-Utf8 $fAf ($res | ConvertTo-Json -Depth 4)
  Ok "Modelo rapido afinado: $($res.resumo)"
}
try { Afinar-Rapido } catch { Aviso "Afinacao do modelo rapido: $($_.Exception.Message). Fica como estava."; try { Definir-Mmproj $null; [void](Reiniciar-Ollama) } catch { } }


# Opcional: remover do Ollama os modelos que nao foram escolhidos (so se tudo o que foi escolhido ficou instalado)
if ((Resp 'removerModelos' $false) -and -not $SemModeloGrande -and $okRapido -and $okGrande) {
  try {
    $norm = { param($n) ([string]$n) -replace ':latest$', '' }
    $manter = @(@($escolha.rapido, $escolha.grande, 'nomic-embed-text', 'ia-placa-embed', $modeloPrincipal) + $(if ($modeloPrincipal -match '^qwen4' -and $modeloPrincipal -notmatch 'llamacpp') { @('qwen4-rapido') } else { @() }) + @($escolha.extras)) | Where-Object { $_ -and $_ -notmatch 'llamacpp' } | ForEach-Object { & $norm $_ }
    $tags = (Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 15).models
    $libertado = 0
    foreach ($t in $tags) {
      $n = & $norm $t.name
      if ($manter -contains $n) { continue }
      & $ollama rm $t.name | Out-Host
      if ($LASTEXITCODE -eq 0) { $libertado += $t.size; Ok "Modelo removido: $($t.name)" } else { Aviso "Nao consegui remover $($t.name)" }
    }
    if ($libertado -gt 0) { Ok ("Espaco libertado: {0:N1} GB" -f ($libertado / 1GB)) } else { Ok "Nao havia modelos a remover" }
    # Qwen4 comprimido (llama.cpp): nao e do Ollama; se nao foi escolhido, para o servidor (porta 8081) e apaga a pasta com o modelo
    $escolhidos = @($escolha.rapido, $escolha.grande) + @($escolha.extras)
    $gsqEscolhido = $escolhidos -contains $script:GsqTag
    $q4Escolhido = $escolhidos -contains $script:Q4Tag
    $pastaGsq = Join-Path $HOME 'IA-Local-llamacpp'
    # So um dos dois Qwen4 do llama.cpp: apaga os ficheiros do outro (o llama.cpp fica)
    foreach ($par in @(@($gsqEscolhido, $q4Escolhido, 'modelos', 'Qwen4 comprimido'), @($q4Escolhido, $gsqEscolhido, 'modelos-q4', 'Qwen4 4 bits'))) {
      $sub = Join-Path $pastaGsq $par[2]
      if ($par[1] -and -not $par[0] -and (Test-Path -LiteralPath $sub)) {
        try {
          foreach ($c in @(Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue)) {
            $pr = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            if ($pr -and $pr.ProcessName -match 'llama') { Stop-Process -Id $pr.Id -Force -ErrorAction SilentlyContinue }
          }
          Start-Sleep -Seconds 2
          $tam = (Get-ChildItem -LiteralPath $sub -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
          Remove-Item -LiteralPath $sub -Recurse -Force -ErrorAction Stop
          Ok ("{0} removido: {1:N1} GB libertados" -f $par[3], ($tam / 1GB))
        } catch { Aviso "Nao consegui apagar $sub : $($_.Exception.Message)" }
      }
    }
    if (-not $gsqEscolhido -and -not $q4Escolhido -and (Test-Path -LiteralPath $pastaGsq)) {
      try {
        foreach ($c in @(Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue)) {
          $pr = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
          if ($pr -and $pr.ProcessName -match 'llama') { Stop-Process -Id $pr.Id -Force -ErrorAction SilentlyContinue }
        }
        Start-Sleep -Seconds 2
        $tam = (Get-ChildItem -LiteralPath $pastaGsq -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
        Remove-Item -LiteralPath $pastaGsq -Recurse -Force -ErrorAction Stop
        Ok ("Qwen4 comprimido (llama.cpp) removido: {0:N1} GB libertados" -f ($tam / 1GB))
      } catch { Aviso "Nao consegui apagar a pasta do Qwen4 comprimido ($pastaGsq): $($_.Exception.Message)" }
    }
  } catch { Aviso "Nao consegui limpar os modelos nao escolhidos: $($_.Exception.Message)" }
}

# ---------------------------------------------------------------
Titulo "Pastas de trabalho"
# Em alguns Windows 11 recentes, uma pasta que seja uma juncao/ligacao (ponto de reanalise) devolve
# "o caminho contem um ponto de montagem nao fidedigno" e nada la dentro pode ser escrito.
foreach ($nomePasta in 'open-webui', 'conectores', 'IA-Local-registos', 'ComfyUI') {
  $pp = Join-Path $HOME $nomePasta
  if (Test-Path -LiteralPath $pp) {
    $item = Get-Item -LiteralPath $pp -Force -ErrorAction SilentlyContinue
    $ehLink = $false
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $ehLink = $true }
    $escreve = $true
    try { $sonda = Join-Path $pp '.sonda.tmp'; [IO.File]::WriteAllText($sonda, 'x'); Remove-Item -LiteralPath $sonda -Force -ErrorAction SilentlyContinue } catch { $escreve = $false }
    $alvoOk = $true
    if ($ehLink -and $pastaCentral) {
      try { $alvoOk = ((@($item.Target) | Select-Object -First 1).TrimEnd('\') -ieq (Join-Path $pastaCentral $nomePasta).TrimEnd('\')) } catch { $alvoOk = $true }
    }
    if ($ehLink -and $escreve -and $alvoOk -and $pastaCentral) { }
    elseif (($ehLink -or -not $escreve) -and $pastaCentral) {
      # O utilizador escolheu uma pasta central: nunca a abandonamos; religa-se com elevacao
      [void](Juncoes-Elevadas @(,@($pp, (Join-Path $pastaCentral $nomePasta))))
      if (Pasta-Escreve $pp) { Ok "Ligacao $nomePasta reposta para $pastaCentral" }
      else { Falha "A pasta $pp (ligada a $pastaCentral) continua sem aceitar escrita. Volta a correr o instalador e aceita o pedido do Windows." }
    }
    elseif ($ehLink -or -not $escreve) {
      $alvo = ''
      try { $alvo = "$($item.LinkType) -> $($item.Target)" } catch { }
      Aviso "A pasta $pp nao e utilizavel ($alvo). Vou renomea-la e criar uma nova."
      # rmdir remove so a ligacao, nunca o conteudo para onde aponta
      if ($ehLink) { & cmd.exe /c rmdir "`"$pp`"" 2>$null }
      if (Test-Path -LiteralPath $pp) {
        try { Rename-Item -LiteralPath $pp -NewName ("$nomePasta-antiga-" + (Get-Date -Format 'yyyyMMddHHmmss')) -ErrorAction Stop } catch { Aviso "Nao consegui renomear ${pp}: $($_.Exception.Message)" }
      }
      New-Item -ItemType Directory -Force $pp | Out-Null
      try { [IO.File]::WriteAllText((Join-Path $pp '.sonda.tmp'), 'x'); Remove-Item -LiteralPath (Join-Path $pp '.sonda.tmp') -Force -ErrorAction SilentlyContinue; Ok "Pasta $nomePasta recriada" }
      catch { Falha "Nao consigo escrever em $pp ($($_.Exception.Message)). Apaga ou renomeia essa pasta no Explorador e volta a correr." }
    }
  }
}

Titulo "4/9  Python e Open WebUI"
Instalar-Winget 'Python.Python.3.11' 'Python 3.11' | Out-Null
Atualizar-Path
# Node.js portatil (sem instalador nem pedido de administrador): usado para verificar o JavaScript que a IA gera
$nodeDir = Join-Path $HOME 'IA-Local-node'
# (usa-se sempre o Node portatil proprio, com o npm completo: um Node instalado por outro programa pode nao ter o npm)
if ((Test-Path (Join-Path $nodeDir 'node.exe')) -and (Test-Path (Join-Path $nodeDir 'node_modules\npm\bin\npm-cli.js'))) { Ok "Node.js disponivel (verificador de codigo)" }
else {
  try {
    $idx = Invoke-RestMethod 'https://nodejs.org/dist/index.json' -TimeoutSec 30
    $v = ($idx | Where-Object { $_.lts } | Select-Object -First 1).version
    $zip = Join-Path $env:TEMP "node-$v-win-x64.zip"
    if (Descarregar "https://nodejs.org/dist/$v/node-$v-win-x64.zip" $zip) {
      $tmpN = Join-Path $env:TEMP 'ia-node-extr'
      Remove-Item -LiteralPath $tmpN -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive -LiteralPath $zip -DestinationPath $tmpN -Force
      $sub = Get-ChildItem -LiteralPath $tmpN -Directory | Select-Object -First 1
      Remove-Item -LiteralPath $nodeDir -Recurse -Force -ErrorAction SilentlyContinue
      Move-Item -LiteralPath $sub.FullName -Destination $nodeDir
      Remove-Item -LiteralPath $zip, $tmpN -Recurse -Force -ErrorAction SilentlyContinue
      Ok "Node.js $v instalado em $nodeDir (a IA passa a verificar o JavaScript que gera)"
    } else { Aviso "Nao consegui descarregar o Node.js: a IA gera ficheiros sem verificar o JavaScript." }
  } catch { Aviso "Nao consegui instalar o Node.js: $($_.Exception.Message)" }
}
# Verificador de paginas: abre o HTML gerado num browser simulado (jsdom) e apanha os erros de JavaScript ao carregar nos botoes
$verDir = Join-Path $nodeDir 'verificador'
try {
  New-Item -ItemType Directory -Force $verDir | Out-Null
  $tj = Join-Path $verDir 'testar.js'
  if (-not (Descarregar "$repoRaw/verificador/testar.js" $tj)) { $tjl = Join-Path $aqui 'verificador\testar.js'; if (Test-Path $tjl) { Copy-Item $tjl $tj -Force } }
  # npm chamado diretamente pelo node.exe portatil (sem o atalho npm.cmd, que falhava com "Cannot find module")
  $npm = Join-Path $nodeDir 'node_modules\npm\bin\npm-cli.js'
  $nodeExe = Join-Path $nodeDir 'node.exe' 
  $npmLog = Join-Path $verDir 'npm-instalacao.log'
  if ((Test-Path $tj) -and -not (Test-Path (Join-Path $verDir 'node_modules\jsdom\package.json')) -and (Test-Path $npm)) {
    Write-Host "  A preparar o verificador de paginas (jsdom, 1-2 minutos)..."
    # O npm precisa do node.exe no caminho; corre pelo cmd (o PowerShell 5 trata os avisos do npm como erros) e guarda o registo
    if (-not ((Test-Path (Join-Path $verDir 'package.json')))) { Escrever-Utf8 (Join-Path $verDir 'package.json') '{"name":"ia-local-verificador","private":true}' }
    $cmdNpm = "set `"PATH=$nodeDir;%PATH%`" && cd /d `"$verDir`" && `"$nodeExe`" `"$npm`" install jsdom@24 --no-audit --no-fund --loglevel=error > `"$npmLog`" 2>&1"
    $pn = Start-Process cmd.exe -ArgumentList '/d', '/c', $cmdNpm -WindowStyle Hidden -Wait -PassThru
  }
  if (Test-Path (Join-Path $verDir 'node_modules\jsdom\package.json')) { Ok "Verificador de paginas pronto (a IA testa os jogos e paginas que gera antes de tos entregar)" }
  else {
    $ult = ''
    try { $ult = ((Get-Content $npmLog -ErrorAction Stop | Where-Object { $_.Trim() } | Select-Object -Last 3) -join ' | ') } catch { }
    if (-not (Test-Path $npm)) { $ult = "npm nao encontrado em $nodeDir" }
    Aviso "Nao consegui preparar o verificador de paginas (jsdom). A IA verifica so a sintaxe. $ult"
  }
} catch { Aviso "Nao consegui preparar o verificador de paginas: $($_.Exception.Message)" }
$base = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
if (-not (Test-Path $base)) {
  try { $base = (& py -3.11 -c "import sys; print(sys.executable)").Trim() } catch { $base = $null }
}
if (-not $base -or -not (Test-Path $base)) { Falha "Python 3.11 nao encontrado depois da instalacao." }

$webDir = Join-Path $HOME 'open-webui'
$pyWeb = Join-Path $webDir 'Scripts\python.exe'
if (-not (Test-Path $pyWeb)) {
  # venv partido de uma tentativa anterior: recomeca do zero
  if (Test-Path $webDir) { try { Remove-Item $webDir -Recurse -Force -ErrorAction Stop } catch { } }
  $saidaVenv = (& $base -m venv $webDir 2>&1 | Out-String)
  Write-Host $saidaVenv
  if (-not (Test-Path $pyWeb)) {
    # Segunda tentativa com o lancador py
    try { $saidaVenv += (& py -3.11 -m venv $webDir 2>&1 | Out-String) } catch { $saidaVenv += $_.Exception.Message }
  }
  if (-not (Test-Path $pyWeb)) {
    $verBase = ''
    try { $verBase = (& $base --version 2>&1 | Out-String).Trim() } catch { $verBase = $_.Exception.Message }
    Falha ("Nao foi possivel criar o ambiente Python do Open WebUI." + [Environment]::NewLine + "    Python usado: $base ($verBase)" + [Environment]::NewLine + "    Pasta: $webDir" + [Environment]::NewLine + "    " + ($saidaVenv.Trim() -replace "`r?`n", ([Environment]::NewLine + "    ")))
  }
}
Write-Host "  A instalar/atualizar o Open WebUI (5 a 10 minutos)..."
& $pyWeb -m pip install --upgrade pip | Out-Host
$pipLog = Join-Path $env:TEMP 'pip-open-webui.log'
# Repeticoes rapidas: se o Open WebUI ja esta instalado, nao volta a verificar tudo (a atualizacao faz-se em "Atualizar tudo")
$jaInstalado = $false
try { & $pyWeb -m pip show open-webui *> $null; $jaInstalado = ($LASTEXITCODE -eq 0) } catch { $jaInstalado = $false }
if ($jaInstalado) {
  Ok "Open WebUI ja instalado (para atualizar usa 'Atualizar tudo' na bandeja)"
  $global:LASTEXITCODE = 0
} else {
  & $pyWeb -m pip install --upgrade open-webui 2>&1 | Tee-Object -FilePath $pipLog | Out-Host
}
if ($LASTEXITCODE -ne 0) {
  $fimPip = ''
  try { $fimPip = (Get-Content $pipLog -Tail 12 -ErrorAction Stop | ForEach-Object { "    $_" }) -join [Environment]::NewLine } catch { }
  $pyVer = ''
  try { $pyVer = (& $pyWeb --version 2>&1 | Out-String).Trim() } catch { }
  Falha ("Falhou a instalacao do Open WebUI ($pyVer). Ultimas linhas do pip:" + [Environment]::NewLine + $fimPip + [Environment]::NewLine + "Registo completo em $log")
}
New-Item -ItemType Directory -Force (Join-Path $webDir 'data') | Out-Null
Ok "Open WebUI instalado"

# ---------------------------------------------------------------
Titulo "5/9  Imagens: ComfyUI + DreamShaper XL Lightning"
$comfyDir = Join-Path $HOME 'ComfyUI'
$okImagens = $false
if ($SemImagens) {
  Aviso "Ignorado (-SemImagens)"
} else {
  # Se um passo anterior deixou o ComfyUI dentro de uma subpasta (ComfyUI-master), sobe-o um nivel
  $subMaster = Join-Path $comfyDir 'ComfyUI-master'
  if (-not (Test-Path (Join-Path $comfyDir 'main.py')) -and (Test-Path (Join-Path $subMaster 'main.py'))) {
    Get-ChildItem -LiteralPath $subMaster -Force | Move-Item -Destination $comfyDir -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $subMaster -Recurse -Force -ErrorAction SilentlyContinue
    Ok "ComfyUI arrumado na pasta certa"
  }
  if (-not (Test-Path (Join-Path $comfyDir 'main.py'))) {
    Write-Host "  A descarregar o ComfyUI..."
    $zip = Join-Path $env:TEMP 'comfyui.zip'
    if (Descarregar 'https://github.com/comfyanonymous/ComfyUI/archive/refs/heads/master.zip' $zip) {
      $tmp = Join-Path $env:TEMP 'comfyui-extr'
      Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive $zip -DestinationPath $tmp -Force
      $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
      # A pasta do ComfyUI pode ja existir (pasta central / ligacao): move o CONTEUDO, nao a pasta
      New-Item -ItemType Directory -Force $comfyDir | Out-Null
      Get-ChildItem -LiteralPath $src.FullName -Force | Move-Item -Destination $comfyDir -Force
      Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
    } else { Aviso "Nao foi possivel descarregar o ComfyUI." }
  }
  if (-not (Test-Path (Join-Path $comfyDir 'main.py'))) { Aviso "O ComfyUI nao ficou instalado em $comfyDir (falta o main.py). As imagens e os videos nao vao funcionar; corre 'Reparar IA Local'." }
  if (Test-Path (Join-Path $comfyDir 'main.py')) {
    $pyComfy = Join-Path $comfyDir 'venv\Scripts\python.exe'
    if (-not (Test-Path $pyComfy)) { & $base -m venv (Join-Path $comfyDir 'venv') | Out-Host }
    Write-Host "  A instalar o PyTorch para a RTX 5070 (~3 GB, pode demorar)..."
    & $pyComfy -m pip install --upgrade pip | Out-Host
    # RTX 5070 (Blackwell): o ComfyUI pede o PyTorch com CUDA 13 (cu130); se a placa nao o aceitar, volta ao cu128
    $cudaAtual = (& $pyComfy -c "import torch; print(torch.version.cuda or '')" 2>$null | Out-String).Trim()
    if (-not $cudaAtual.StartsWith('13')) {
      $extra = @(); if ($cudaAtual) { $extra = @('--force-reinstall', '--no-deps') }
      & $pyComfy -m pip install --upgrade @extra torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130 | Out-Host
      $gpuOk = (& $pyComfy -c "import torch; print(torch.cuda.is_available())" 2>$null | Out-String).Trim()
      if ($gpuOk -ne 'True') {
        Aviso "O PyTorch CUDA 13 nao funcionou com o driver atual (atualiza o driver NVIDIA). A usar CUDA 12.8."
        & $pyComfy -m pip install --force-reinstall --no-deps torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128 | Out-Host
      } else { Ok "PyTorch com CUDA 13 pronto (mais rapido na RTX 5070)" }
    } else { Ok "PyTorch com CUDA 13 ja instalado" }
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
    if ($querRealVis) {
      $rv = Join-Path $ckptDir 'RealVisXL_V5.0_Lightning_fp16.safetensors'
      if ((Test-Path $rv) -and ((Get-Item $rv).Length -gt 6GB)) { Ok "Modelo fotorrealista ja existe" }
      else {
        Write-Host "  A descarregar o modelo fotorrealista RealVisXL V5 Lightning (~7 GB)..."
        if (Descarregar 'https://huggingface.co/SG161222/RealVisXL_V5.0_Lightning/resolve/main/RealVisXL_V5.0_Lightning_fp16.safetensors' $rv) { Ok "Modelo fotorrealista pronto (escolhe-o na app em Imagens)" }
        else { Aviso "Falhou o modelo fotorrealista (opcional). Volta a correr para retomar." }
      }
    }
    $upDir = Join-Path $comfyDir 'models\upscale_models'
    New-Item -ItemType Directory -Force $upDir | Out-Null
    $up = Join-Path $upDir 'RealESRGAN_x4plus.pth'
    if (-not (Test-Path $up)) {
      if (Descarregar 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth' $up) { Ok "Modelo para aumentar a resolucao pronto" }
      else { Aviso "Falhou o modelo para aumentar a resolucao (opcional)." }
    }
  }
}

# Flux.1 schnell (GGUF Q4) no ComfyUI: imagens de qualidade superior (licenca Apache 2.0, sem login)
if ($querFlux -and $okImagens) {
  Write-Host "  A instalar o Flux.1 schnell (~12 GB)..."
  $fluxOk = $true
  # No ComfyUI-GGUF: permite carregar modelos .gguf
  $gguDir = Join-Path $comfyDir 'custom_nodes\ComfyUI-GGUF'
  if (-not (Test-Path (Join-Path $gguDir 'nodes.py'))) {
    $zipG = Join-Path $env:TEMP 'comfyui-gguf.zip'
    if (Descarregar 'https://github.com/city96/ComfyUI-GGUF/archive/refs/heads/main.zip' $zipG) {
      $tmpG = Join-Path $env:TEMP 'comfyui-gguf-extr'
      Remove-Item $tmpG -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive $zipG -DestinationPath $tmpG -Force
      New-Item -ItemType Directory -Force (Join-Path $comfyDir 'custom_nodes') | Out-Null
      Move-Item (Get-ChildItem $tmpG -Directory | Select-Object -First 1).FullName $gguDir
      Remove-Item $zipG, $tmpG -Recurse -Force -ErrorAction SilentlyContinue
    } else { $fluxOk = $false }
  }
  if ($fluxOk) { & $pyComfy -m pip install --upgrade gguf | Out-Host }
  $fluxFicheiros = @(
    @{ url = 'https://huggingface.co/city96/FLUX.1-schnell-gguf/resolve/main/flux1-schnell-Q4_K_S.gguf'; pasta = 'models\unet'; nome = 'flux1-schnell-Q4_K_S.gguf' },
    @{ url = 'https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors'; pasta = 'models\clip'; nome = 't5xxl_fp8_e4m3fn.safetensors' },
    @{ url = 'https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/clip_l.safetensors'; pasta = 'models\clip'; nome = 'clip_l.safetensors' },
    @{ url = 'https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors'; pasta = 'models\vae'; nome = 'ae.safetensors' }
  )
  foreach ($f in $fluxFicheiros) {
    $dirF = Join-Path $comfyDir $f.pasta
    New-Item -ItemType Directory -Force $dirF | Out-Null
    $destF = Join-Path $dirF $f.nome
    if (-not (Test-Path $destF)) { if (-not (Descarregar $f.url $destF)) { $fluxOk = $false } }
  }
  if ($fluxOk) {
    $wfPastaF = Join-Path $comfyDir 'workflows-ia'
    New-Item -ItemType Directory -Force $wfPastaF | Out-Null
    $wfFlux = @'
{
  "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux1-schnell-Q4_K_S.gguf"}},
  "2": {"class_type": "DualCLIPLoader", "inputs": {"clip_name1": "t5xxl_fp8_e4m3fn.safetensors", "clip_name2": "clip_l.safetensors", "type": "flux"}},
  "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
  "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "PROMPT", "clip": ["2", 0]}},
  "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
  "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
  "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0], "seed": 1, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
  "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
  "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "IA-Local-Flux"}}
}
'@
    [IO.File]::WriteAllText((Join-Path $wfPastaF 'flux-schnell-gguf.json'), $wfFlux, (New-Object Text.UTF8Encoding($false)))
    Ok "Flux.1 schnell pronto: escolhe 'Imagem Flux' no seletor de modelos do chat (reinicia o ComfyUI uma vez)"
  } else { Aviso "Falhou algum ficheiro do Flux. Volta a correr o instalador para retomar." }
}

# Atualiza o nucleo do ComfyUI sem mexer nos modelos, extensoes e imagens
function Atualizar-ComfyUI($para) {
  Write-Host "  A atualizar o ComfyUI (versao antiga sem suporte para $para)..."
  $zipU = Join-Path $env:TEMP 'comfyui-upd.zip'
  if (Descarregar 'https://github.com/comfyanonymous/ComfyUI/archive/refs/heads/master.zip' $zipU) {
    $tmpU = Join-Path $env:TEMP 'comfyui-upd-extr'
    Remove-Item $tmpU -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive $zipU -DestinationPath $tmpU -Force
    $srcU = (Get-ChildItem $tmpU -Directory | Select-Object -First 1).FullName
    # copia tudo menos os dados do utilizador (modelos, extensoes, ambiente Python, entradas/saidas)
    Get-ChildItem -LiteralPath $srcU -Force | Where-Object { $_.Name -notin @('models', 'custom_nodes', 'venv', 'input', 'output', 'user', 'workflows-ia') } | ForEach-Object {
      Copy-Item -LiteralPath $_.FullName -Destination $comfyDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    Remove-Item $zipU, $tmpU -Recurse -Force -ErrorAction SilentlyContinue
    & $pyComfy -m pip install -r (Join-Path $comfyDir 'requirements.txt') | Out-Host
    Ok "ComfyUI atualizado"
  } else { Aviso "Nao foi possivel atualizar o ComfyUI; $para pode falhar." }
}

# Estado de um ficheiro do Hugging Face: codigo HTTP e tamanho (sem o descarregar)
function Estado-HF($url, $chave) {
  try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $rq = [Net.HttpWebRequest]::Create($url)
    $rq.Method = 'HEAD'; $rq.AllowAutoRedirect = $false; $rq.Timeout = 30000; $rq.UserAgent = 'IA-Local'
    if ($chave) { $rq.Headers['Authorization'] = "Bearer $chave" }
    $rs = $null
    try { $rs = $rq.GetResponse() } catch [Net.WebException] { $rs = $_.Exception.Response; if (-not $rs) { return @{ codigo = 0; tamanho = 0L } } }
    $c = [int]$rs.StatusCode; $t = 0L; $msgHf = [string]$rs.Headers['X-Error-Message']
    if ($rs.Headers['X-Linked-Size']) { $t = [long]$rs.Headers['X-Linked-Size'] } elseif ($c -eq 200) { $t = [long]$rs.ContentLength }
    $rs.Close()
    return @{ codigo = $c; tamanho = $t; motivo = $msgHf }
  } catch { return @{ codigo = 0; tamanho = 0L } }
}

# FLUX 3 Image Klein (int8) no ComfyUI: cria e edita com o mesmo modelo. O repositorio so abre depois de a licenca ser aceite na conta do Hugging Face
if ($querFlux3 -and $okImagens) {
  Write-Host "  A instalar o FLUX 3 Image Klein (~11 GB)..."
  $hf = [string]$resp.hf_token
  if (-not $hf) { $hf = Atual 'hf_token' }
  $f3Pag = 'https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy'
  $f3Fich = @(
    @{ url = "$f3Pag/resolve/main/diffusion_models/flux3-image-klein-int8-convrot.safetensors"; pasta = 'models\diffusion_models'; nome = 'flux3-image-klein-int8-convrot.safetensors' },
    @{ url = "$f3Pag/resolve/main/text_encoders/qwen3vl_4b_int8_convrot.safetensors"; pasta = 'models\text_encoders'; nome = 'qwen3vl_4b_int8_convrot.safetensors' },
    @{ url = "$f3Pag/resolve/main/vae/flux2-vae.safetensors"; pasta = 'models\vae'; nome = 'flux2-vae.safetensors' }
  )
  $f3Wf = Join-Path $comfyDir 'workflows-ia\flux3-klein.json'
  $f3Tem = (Test-Path $f3Wf) -and -not @($f3Fich | Where-Object { -not (Test-Path (Join-Path $comfyDir (Join-Path $_.pasta $_.nome))) }).Count
  if ($f3Tem) { Ok "FLUX 3 Image Klein ja instalado" }
  else {
    $est = Estado-HF $f3Fich[0].url $hf
    if ($hf -and $est.codigo -eq 403) {
      # Token certo, mas a licenca ainda nao foi aceite: abre a pagina e espera
      Write-Host "  Falta aceitar a licenca do FLUX 3: no browser que abriu, entra na tua conta e carrega em 'Agree'. Espero no maximo 15 minutos..."
      if ($est.motivo) { Write-Host "  (resposta do Hugging Face: $($est.motivo))" }
      Start-Process $f3Pag
      for ($i = 0; $i -lt 180 -and $est.codigo -eq 403; $i++) { Start-Sleep -Seconds 5; $est = Estado-HF $f3Fich[0].url $hf }
    }
    $f3Ok = $est.codigo -in 200, 301, 302, 303, 307, 308
    if (-not $f3Ok) {
      if (-not $hf) { Aviso "FLUX 3 por instalar: falta o token do Hugging Face. Corre outra vez o instalador e cola-o no campo 'Hugging Face (FLUX 3)'." }
      elseif ($est.codigo -eq 401) { Aviso "FLUX 3 por instalar: o Hugging Face nao aceitou o token. Cria outro (tipo Read) em https://huggingface.co/settings/tokens e corre outra vez o instalador." }
      elseif ($est.codigo -eq 403) { Aviso "FLUX 3 por instalar: a licenca ainda nao foi aceite em $f3Pag (ou o token nao pode ler repositorios com licenca). Corre outra vez o instalador depois." }
      else { Aviso "FLUX 3 por instalar: o Hugging Face nao respondeu (codigo $($est.codigo)). Corre outra vez o instalador para retomar." }
    } else {
      # Precisa do ComfyUI 0.41 ou mais recente
      if (-not (Select-String -Path (Join-Path $comfyDir 'comfy\supported_models.py') -Pattern 'class Flux3' -Quiet -ErrorAction SilentlyContinue)) { Atualizar-ComfyUI 'FLUX 3' }
      foreach ($f in $f3Fich) {
        $dir3 = Join-Path $comfyDir $f.pasta
        New-Item -ItemType Directory -Force $dir3 | Out-Null
        $dest3 = Join-Path $dir3 $f.nome
        $tam3 = (Estado-HF $f.url $hf).tamanho
        # O tamanho e conferido: um download interrompido retoma onde ficou em vez de contar como completo
        if ((Test-Path $dest3) -and $tam3 -gt 0 -and (Get-Item $dest3).Length -gt $tam3) { Remove-Item $dest3 -Force }
        if (-not (Test-Path $dest3) -or ($tam3 -gt 0 -and (Get-Item $dest3).Length -ne $tam3)) {
          if (-not (Descarregar $f.url $dest3 $hf)) { $f3Ok = $false }
          elseif ($tam3 -gt 0 -and (Get-Item $dest3).Length -ne $tam3) { $f3Ok = $false }
        }
      }
      if ($f3Ok) {
        New-Item -ItemType Directory -Force (Split-Path $f3Wf) | Out-Null
        $cfg3 = @{ unet = $f3Fich[0].nome; clip = $f3Fich[1].nome; vae = $f3Fich[2].nome } | ConvertTo-Json
        [IO.File]::WriteAllText($f3Wf, $cfg3, (New-Object Text.UTF8Encoding($false)))
        Ok "FLUX 3 Image Klein pronto: 'FLUX 3 (criar e editar imagens)' no seletor de modelos"
      } else { Aviso "Falhou algum ficheiro do FLUX 3. Volta a correr o instalador para retomar." }
    }
  }
}

# Qwen-Image-Edit 2511 (GGUF Q4_K_S + Lightning 4 passos) no ComfyUI: editar fotos a partir de instrucoes (equivalente aberto ao Nano Banana)
if ($querQwenEdit -and $okImagens) {
  Write-Host "  A instalar o editor de imagens Qwen-Image-Edit 2511 (~24 GB)..."
  $qeOk = $true
  $gguDirQ = Join-Path $comfyDir 'custom_nodes\ComfyUI-GGUF'
  if (-not (Test-Path (Join-Path $gguDirQ 'nodes.py'))) {
    $zipQ = Join-Path $env:TEMP 'comfyui-gguf.zip'
    if (Descarregar 'https://github.com/city96/ComfyUI-GGUF/archive/refs/heads/main.zip' $zipQ) {
      $tmpQ = Join-Path $env:TEMP 'comfyui-gguf-extr'
      Remove-Item $tmpQ -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive $zipQ -DestinationPath $tmpQ -Force
      New-Item -ItemType Directory -Force (Join-Path $comfyDir 'custom_nodes') | Out-Null
      Move-Item (Get-ChildItem $tmpQ -Directory | Select-Object -First 1).FullName $gguDirQ
      Remove-Item $zipQ, $tmpQ -Recurse -Force -ErrorAction SilentlyContinue
    } else { $qeOk = $false }
  }
  if ($qeOk) { & $pyComfy -m pip install --upgrade gguf | Out-Host }
  # O Qwen-Image-Edit precisa de um ComfyUI recente (no TextEncodeQwenImageEditPlus): se faltar, atualiza o nucleo do ComfyUI
  if (-not (Select-String -Path (Join-Path $comfyDir 'comfy_extras\*.py') -Pattern 'TextEncodeQwenImageEditPlus' -Quiet -ErrorAction SilentlyContinue)) {
    Atualizar-ComfyUI 'Qwen-Image-Edit'
  }
  # nome exacto do ficheiro Q4_K_S (pergunta ao Hugging Face; se falhar usa o nome habitual)
  $qeGguf = 'qwen-image-edit-2511-Q4_K_S.gguf'
  try {
    $qeInfo = Invoke-RestMethod 'https://huggingface.co/api/models/unsloth/Qwen-Image-Edit-2511-GGUF' -TimeoutSec 30
    $qeN = @($qeInfo.siblings | ForEach-Object { $_.rfilename } | Where-Object { $_ -match 'Q4_K_S\.gguf$' -and $_ -notmatch 'mmproj' })
    if ($qeN.Count -ge 1) { $qeGguf = $qeN[0] }
  } catch { }
  $qeFicheiros = @(
    @{ url = "https://huggingface.co/unsloth/Qwen-Image-Edit-2511-GGUF/resolve/main/$qeGguf"; pasta = 'models\unet'; nome = $qeGguf },
    @{ url = 'https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors'; pasta = 'models\text_encoders'; nome = 'qwen_2.5_vl_7b_fp8_scaled.safetensors' },
    @{ url = 'https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors'; pasta = 'models\vae'; nome = 'qwen_image_vae.safetensors' },
    @{ url = 'https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors'; pasta = 'models\loras'; nome = 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors' }
  )
  foreach ($f in $qeFicheiros) {
    $dirQ = Join-Path $comfyDir $f.pasta
    New-Item -ItemType Directory -Force $dirQ | Out-Null
    $destQ = Join-Path $dirQ $f.nome
    if (-not (Test-Path $destQ)) { if (-not (Descarregar $f.url $destQ)) { $qeOk = $false } }
  }
  if ($qeOk) {
    $wfPastaQ = Join-Path $comfyDir 'workflows-ia'
    New-Item -ItemType Directory -Force $wfPastaQ | Out-Null
    # guarda os nomes dos ficheiros; o fluxo e montado pelo modelo "Editar imagem" do chat
    $cfgQ = @{ unet = $qeGguf; clip = 'qwen_2.5_vl_7b_fp8_scaled.safetensors'; vae = 'qwen_image_vae.safetensors'; lora = 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors' } | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $wfPastaQ 'qwen-edit.json'), $cfgQ, (New-Object Text.UTF8Encoding($false)))
    Ok "Qwen-Image-Edit pronto: escolhe 'Editar imagem' no seletor de modelos do chat (reinicia o ComfyUI uma vez)"
  } else { Aviso "Falhou algum ficheiro do Qwen-Image-Edit. Volta a correr o instalador para retomar." }
}

# Gerador de videos (Wan 2.2 TI2V-5B) no ComfyUI: um so instalador trata de tudo
if ($querVideo -and $okImagens) {
  Write-Host "  A instalar o gerador de videos Wan 2.2 TI2V-5B (~18 GB)..."
  $vidOk = $true
  $vidFicheiros = @(
    @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors'; pasta = 'models\diffusion_models'; nome = 'wan2.2_ti2v_5B_fp16.safetensors' },
    @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors'; pasta = 'models\text_encoders'; nome = 'umt5_xxl_fp8_e4m3fn_scaled.safetensors' },
    @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors'; pasta = 'models\vae'; nome = 'wan2.2_vae.safetensors' }
  )
  foreach ($f in $vidFicheiros) {
    $dirV = Join-Path $comfyDir $f.pasta
    New-Item -ItemType Directory -Force $dirV | Out-Null
    $destV = Join-Path $dirV $f.nome
    if (-not (Test-Path $destV)) { if (-not (Descarregar $f.url $destV)) { $vidOk = $false } }
  }
  # Turbo: 4 passos em vez de 30 (332 MB). Sem ele os videos fazem-se na mesma, muito mais devagar
  $turboV = Join-Path $comfyDir 'models\loras\Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors'
  New-Item -ItemType Directory -Force (Split-Path $turboV) | Out-Null
  if (-not (Test-Path $turboV)) {
    if (Descarregar 'https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/LoRAs/Wan22-Turbo/Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors' $turboV) { Ok "Acelerador dos videos (Turbo) instalado" }
    else { Aviso "Nao consegui descarregar o acelerador dos videos: ficam lentos ate correres outra vez o instalador" }
  }
  if ($vidOk) {
    $wfPastaV = Join-Path $comfyDir 'workflows-ia'
    New-Item -ItemType Directory -Force $wfPastaV | Out-Null
    Escrever-Utf8 (Join-Path $wfPastaV 'wan22-ti2v-5b.json') @'
{
  "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
  "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
  "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
  "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "PROMPT", "clip": ["2", 0]}},
  "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "\u8272\u8c03\u8273\u4e3d\uff0c\u8fc7\u66dd\uff0c\u9759\u6001\uff0c\u7ec6\u8282\u6a21\u7cca\u4e0d\u6e05\uff0c\u5b57\u5e55\uff0c\u98ce\u683c\uff0c\u4f5c\u54c1\uff0c\u753b\u4f5c\uff0c\u753b\u9762\uff0c\u9759\u6b62\uff0c\u6574\u4f53\u53d1\u7070\uff0c\u6700\u5dee\u8d28\u91cf\uff0c\u4f4e\u8d28\u91cf\uff0cJPEG\u538b\u7f29\u6b8b\u7559\uff0c\u4e11\u964b\u7684\uff0c\u6b8b\u7f3a\u7684\uff0c\u591a\u4f59\u7684\u624b\u6307\uff0c\u753b\u5f97\u4e0d\u597d\u7684\u624b\u90e8\uff0c\u753b\u5f97\u4e0d\u597d\u7684\u8138\u90e8\uff0c\u7578\u5f62\u7684\uff0c\u6bc1\u5bb9\u7684\uff0c\u5f62\u6001\u7578\u5f62\u7684\u80a2\u4f53\uff0c\u624b\u6307\u878d\u5408\uff0c\u9759\u6b62\u4e0d\u52a8\u7684\u753b\u9762\uff0c\u6742\u4e71\u7684\u80cc\u666f\uff0c\u4e09\u6761\u817f\uff0c\u80cc\u666f\u4eba\u5f88\u591a\uff0c\u5012\u7740\u8d70", "clip": ["2", 0]}},
  "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8}},
  "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["3", 0], "width": 1280, "height": 704, "length": 81, "batch_size": 1}},
  "8": {"class_type": "KSampler", "inputs": {"model": ["6", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["7", 0], "seed": 1, "steps": 30, "cfg": 5.0, "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
  "9": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["8", 0], "vae": ["3", 0], "tile_size": 512, "overlap": 128, "temporal_size": 64, "temporal_overlap": 16}},
  "10": {"class_type": "SaveAnimatedWEBP", "inputs": {"images": ["9", 0], "filename_prefix": "Wan22", "fps": 24, "lossless": false, "quality": 85, "method": "default"}}
}
'@
    if (Test-Path (Join-Path $aqui 'Gerar-Video.ps1')) { Copy-Item (Join-Path $aqui 'Gerar-Video.ps1') (Join-Path $comfyDir 'Gerar-Video.ps1') -Force }
    Ok "Gerador de videos pronto: powershell -File Gerar-Video.ps1 ""descricao do video"" (dentro de $comfyDir)"
  } else { Aviso "Falhou algum ficheiro do gerador de videos. Volta a correr o instalador para retomar." }
}

# Videos com som (LTX-2.3 22B destilado, GGUF Q4) no ComfyUI
if ($querVideoSom -and $okImagens) {
  Write-Host "  A instalar o gerador de videos com som LTX-2.3 (~27 GB)..."
  $ltxOk = $true
  $gguDirL = Join-Path $comfyDir 'custom_nodes\ComfyUI-GGUF'
  # O codificador de texto (Gemma 3) so abre com um ComfyUI-GGUF recente
  if (-not (Select-String -Path (Join-Path $gguDirL 'loader.py') -Pattern 'gemma3' -Quiet -ErrorAction SilentlyContinue)) {
    $zipL = Join-Path $env:TEMP 'comfyui-gguf.zip'
    if (Descarregar 'https://github.com/city96/ComfyUI-GGUF/archive/refs/heads/main.zip' $zipL) {
      $tmpL = Join-Path $env:TEMP 'comfyui-gguf-extr'
      Remove-Item $tmpL -Recurse -Force -ErrorAction SilentlyContinue
      Expand-Archive $zipL -DestinationPath $tmpL -Force
      New-Item -ItemType Directory -Force $gguDirL | Out-Null
      Copy-Item (Join-Path (Get-ChildItem $tmpL -Directory | Select-Object -First 1).FullName '*') $gguDirL -Recurse -Force
      Remove-Item $zipL, $tmpL -Recurse -Force -ErrorAction SilentlyContinue
    } else { $ltxOk = $false }
  }
  if ($ltxOk) { & $pyComfy -m pip install --upgrade gguf sentencepiece protobuf | Out-Host }
  # O som do 2.3 precisa de um ComfyUI recente
  if (-not (Select-String -Path (Join-Path $comfyDir 'comfy\sd.py') -Pattern 'vocoder.vocoder.resblocks' -SimpleMatch -Quiet -ErrorAction SilentlyContinue)) { Atualizar-ComfyUI 'LTX-2.3' }
  $ltxFicheiros = @(
    @{ url = 'https://huggingface.co/unsloth/LTX-2.3-GGUF/resolve/main/distilled/ltx-2.3-22b-distilled-Q4_K_M.gguf'; pasta = 'models\unet'; nome = 'ltx-2.3-22b-distilled-Q4_K_M.gguf' },
    @{ url = 'https://huggingface.co/unsloth/gemma-3-12b-it-qat-GGUF/resolve/main/gemma-3-12b-it-qat-UD-Q4_K_XL.gguf'; pasta = 'models\text_encoders'; nome = 'gemma-3-12b-it-qat-UD-Q4_K_XL.gguf' },
    @{ url = 'https://huggingface.co/Kijai/LTX2.3_comfy/resolve/main/text_encoders/ltx-2.3_text_projection_bf16.safetensors'; pasta = 'models\text_encoders'; nome = 'ltx-2.3_text_projection_bf16.safetensors' },
    @{ url = 'https://huggingface.co/Kijai/LTX2.3_comfy/resolve/main/vae/LTX23_video_vae_bf16.safetensors'; pasta = 'models\vae'; nome = 'LTX23_video_vae_bf16.safetensors' },
    @{ url = 'https://huggingface.co/Kijai/LTX2.3_comfy/resolve/main/vae/LTX23_audio_vae_bf16.safetensors'; pasta = 'models\vae'; nome = 'LTX23_audio_vae_bf16.safetensors' },
    @{ url = 'https://huggingface.co/Lightricks/LTX-2.3/resolve/main/ltx-2.3-spatial-upscaler-x2-1.1.safetensors'; pasta = 'models\latent_upscale_models'; nome = 'ltx-2.3-spatial-upscaler-x2-1.1.safetensors' }
  )
  foreach ($f in $ltxFicheiros) {
    $dirL = Join-Path $comfyDir $f.pasta
    New-Item -ItemType Directory -Force $dirL | Out-Null
    $destL = Join-Path $dirL $f.nome
    if ($ltxOk -and -not (Test-Path $destL)) { if (-not (Descarregar $f.url $destL)) { $ltxOk = $false } }
  }
  if ($ltxOk) {
    New-Item -ItemType Directory -Force (Join-Path $comfyDir 'workflows-ia') | Out-Null
    # guarda os nomes dos ficheiros; o fluxo e montado pelo modelo "Video" do chat
    $cfgL = @{ unet = 'ltx-2.3-22b-distilled-Q4_K_M.gguf'; texto = 'gemma-3-12b-it-qat-UD-Q4_K_XL.gguf'; projecao = 'ltx-2.3_text_projection_bf16.safetensors'; vae = 'LTX23_video_vae_bf16.safetensors'; vae_som = 'LTX23_audio_vae_bf16.safetensors'; ampliar = 'ltx-2.3-spatial-upscaler-x2-1.1.safetensors' } | ConvertTo-Json
    Escrever-Utf8 (Join-Path $comfyDir 'workflows-ia\ltx23.json') $cfgL
    Ok "LTX-2.3 pronto: escolhe 'Video com som (LTX-2.3)' no chat, ou escreve 'com som' no pedido do video"
  } else { Aviso "Falhou algum ficheiro do LTX-2.3. Volta a correr o instalador para retomar." }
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
  # Primeiro a versao mais recente do GitHub; se nao houver internet, a que vem com o instalador
  $srvTmp = "$srvDest.novo"
  Remove-Item $srvTmp -ErrorAction SilentlyContinue
  if (Descarregar "$repoRaw/conectores/server.py" $srvTmp) { Move-Item $srvTmp $srvDest -Force; Ok "server.py atualizado do GitHub" }
  elseif (Test-Path $srvLocal) { Remove-Item $srvTmp -ErrorAction SilentlyContinue; Copy-Item $srvLocal $srvDest -Force; Ok "server.py copiado" }
  else { Aviso "Nao encontrei o server.py (poe a pasta 'conectores' ao lado deste script)." }
  # Notas, memoria, e-mail, luz e meteorologia, Home Assistant, historico das alteracoes e escolha dos conectores
  $pesDest = Join-Path $conDir 'pessoal.py'; $pesLocal = Join-Path $aqui 'conectores\pessoal.py'
  if (Descarregar "$repoRaw/conectores/pessoal.py" "$pesDest.novo") { Move-Item "$pesDest.novo" $pesDest -Force; Ok "pessoal.py atualizado do GitHub" }
  elseif (Test-Path $pesLocal) { Remove-Item "$pesDest.novo" -ErrorAction SilentlyContinue; Copy-Item $pesLocal $pesDest -Force; Ok "pessoal.py copiado" }
  elseif (-not (Test-Path $pesDest)) { Aviso "Nao encontrei o pessoal.py: ficam a faltar as notas, a memoria e os conectores novos." }

  # Testes automaticos no Chrome
  $navDest = Join-Path $conDir 'navegador.py'; $navLocal = Join-Path $aqui 'conectores\navegador.py'
  if (Descarregar "$repoRaw/conectores/navegador.py" "$navDest.novo") { Move-Item "$navDest.novo" $navDest -Force; Ok "navegador.py atualizado do GitHub" }
  elseif (Test-Path $navLocal) { Remove-Item "$navDest.novo" -ErrorAction SilentlyContinue; Copy-Item $navLocal $navDest -Force; Ok "navegador.py copiado" }
  elseif (-not (Test-Path $navDest)) { Aviso "Nao encontrei o navegador.py: ficam a faltar os testes no Chrome." }

  # Motor do cubo de Rubik: o modelo so escreve o jogo a volta (a logica dos 26 cubos saia sempre mal)
  $cubDest = Join-Path $conDir 'cubo3d.js'; $cubLocal = Join-Path $aqui 'conectores\cubo3d.js'
  if (Descarregar "$repoRaw/conectores/cubo3d.js" "$cubDest.novo") { Move-Item "$cubDest.novo" $cubDest -Force; Ok "cubo3d.js atualizado do GitHub" }
  elseif (Test-Path $cubLocal) { Remove-Item "$cubDest.novo" -ErrorAction SilentlyContinue; Copy-Item $cubLocal $cubDest -Force; Ok "cubo3d.js copiado" }

  # Revisao completa de projetos, por etapas
  $revDest = Join-Path $conDir 'revisao.py'; $revLocal = Join-Path $aqui 'conectores\revisao.py'
  if (Descarregar "$repoRaw/conectores/revisao.py" "$revDest.novo") { Move-Item "$revDest.novo" $revDest -Force; Ok "revisao.py atualizado do GitHub" }
  elseif (Test-Path $revLocal) { Remove-Item "$revDest.novo" -ErrorAction SilentlyContinue; Copy-Item $revLocal $revDest -Force; Ok "revisao.py copiado" }
  elseif (-not (Test-Path $revDest)) { Aviso "Nao encontrei o revisao.py: fica a faltar a revisao de projetos por etapas." }

  # Espaco em disco (pagina e app)
  $espDest = Join-Path $conDir 'espaco.py'; $espLocal = Join-Path $aqui 'conectores\espaco.py'
  if (Descarregar "$repoRaw/conectores/espaco.py" "$espDest.novo") { Move-Item "$espDest.novo" $espDest -Force; Ok "espaco.py atualizado do GitHub" }
  elseif (Test-Path $espLocal) { Remove-Item "$espDest.novo" -ErrorAction SilentlyContinue; Copy-Item $espLocal $espDest -Force; Ok "espaco.py copiado" }
  elseif (-not (Test-Path $espDest)) { Aviso "Nao encontrei o espaco.py: fica a faltar a pagina do espaco em disco." }

  $pyCon = Join-Path $conDir 'venv\Scripts\python.exe'
  if (-not (Test-Path $pyCon)) { & $base -m venv (Join-Path $conDir 'venv') | Out-Host }
  & $pyCon -m pip install --upgrade pip | Out-Host
  & $pyCon -m pip install --upgrade "mcp>=1.12,<2" httpx uvicorn "growattServer<2" piper-tts psutil numpy faster-whisper openpyxl python-docx python-pptx fpdf2 | Out-Host
  if ($LASTEXITCODE -ne 0) { Aviso "Falhou a instalacao das dependencias dos conectores." }
  # A parte, para uma falha aqui nao impedir os outros conectores. Usa o Chrome ou o Edge que ja estao no portatil (nao descarrega nenhum)
  & $pyCon -m pip install --upgrade playwright | Out-Host
  if ($LASTEXITCODE -eq 0) { Ok "Testes no Chrome prontos" } else { Aviso "Falhou a instalacao do Playwright: os testes no Chrome ficam por instalar." }

  # Voz natural em portugues de Portugal (Piper)
  $vozDir = Join-Path $conDir 'voz'
  New-Item -ItemType Directory -Force $vozDir | Out-Null
  $vozBase = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_PT/tug%C3%A3o/medium/pt_PT-tug%C3%A3o-medium'
  $vozOnnx = Join-Path $vozDir 'pt_PT-tugao-medium.onnx'
  if (-not (Test-Path $vozOnnx)) {
    if ((Descarregar "$vozBase.onnx" $vozOnnx) -and (Descarregar "$vozBase.onnx.json" "$vozOnnx.json")) { Ok "Voz natural pt-PT pronta" }
    else { Aviso "Falhou o download da voz natural (a app usa a voz do telemovel)." }
  } else { Ok "Voz natural ja existe" }

  $cfgPath = Join-Path $conDir 'config.json'
  if ((Test-Path $cfgPath) -and $resp.Count -gt 0) {
    try {
      $cfgObj = Get-Content $cfgPath -Raw | ConvertFrom-Json
      foreach ($k in $resp.Keys) {
        if ($resp[$k]) {
          if ($cfgObj.PSObject.Properties[$k]) { $cfgObj.$k = $resp[$k] } else { $cfgObj | Add-Member -NotePropertyName $k -NotePropertyValue $resp[$k] }
        }
      }
      Escrever-Utf8 $cfgPath ($cfgObj | ConvertTo-Json -Depth 4)
      Ok "config.json atualizado com as tuas respostas"
    } catch { Aviso "Nao consegui atualizar o config.json" }
  }
  if (-not (Test-Path $cfgPath)) {
    $chars = (48..57) + (65..90) + (97..122)
    $tok = -join ($chars | Get-Random -Count 32 | ForEach-Object { [char]$_ })
    $proj = Join-Path $HOME 'Projetos'
    New-Item -ItemType Directory -Force $proj | Out-Null
    $cfg = [ordered]@{
      token = $tok
      porta = 8765
      pastas = @($proj)
      tessie_token = [string]$resp.tessie_token
      tessie_vin = ''
      growatt_user = [string]$resp.growatt_user
      growatt_password = [string]$resp.growatt_password
      bravia_ip = [string]$resp.bravia_ip
      bravia_psk = [string]$resp.bravia_psk
      smartthings_token = [string]$resp.smartthings_token
      smartthings_client_id = ''
      smartthings_client_secret = ''
      smartthings_refresh_token = ''
      soundbar_device_id = ''
      github_token = [string]$resp.github_token
      hf_token = [string]$resp.hf_token
      permitir_executar = $permitirExecutar
      aceitar_acoes_web = $(if ([bool](Resp 'acoesWebAuto' $false)) { 'auto' } else { 'manual' })
    }
    Escrever-Utf8 $cfgPath ($cfg | ConvertTo-Json -Depth 4)
    Ok "config.json criado com as tuas respostas"
  }
  try {
    $cfgObj = Get-Content $cfgPath -Raw | ConvertFrom-Json
    $tokenConectores = $cfgObj.token
    if ($cfgObj.PSObject.Properties['permitir_executar']) { $cfgObj.permitir_executar = $permitirExecutar }
    else { $cfgObj | Add-Member -NotePropertyName permitir_executar -NotePropertyValue $permitirExecutar }
    $respAuto = Resp 'acoesWebAuto' $null
    if ($null -ne $respAuto) {
      $modoWeb = if ([bool]$respAuto) { 'auto' } else { 'manual' }
      if ($cfgObj.PSObject.Properties['aceitar_acoes_web']) { $cfgObj.aceitar_acoes_web = $modoWeb }
      else { $cfgObj | Add-Member -NotePropertyName aceitar_acoes_web -NotePropertyValue $modoWeb }
    } elseif (-not $cfgObj.PSObject.Properties['aceitar_acoes_web']) { $cfgObj | Add-Member -NotePropertyName aceitar_acoes_web -NotePropertyValue 'manual' }
    Escrever-Utf8 $cfgPath ($cfgObj | ConvertTo-Json -Depth 4)
  } catch { }
  if (Test-Path $srvDest) { $okConectores = $true }

  # Ditado: descarrega ja o modelo Whisper (small, ~460 MB) para o primeiro ditado ser rapido
  if ($querWhisper) { & $pyCon -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')" 2>$null | Out-Null
  if ($LASTEXITCODE -eq 0) { Ok "Ditado (Whisper) pronto" } else { Aviso "O modelo de ditado sera descarregado no primeiro uso." } }

  # Os teus repositorios do GitHub na pasta de projetos, indexados para a IA os conhecer
  $temToken = $false
  try { $temToken = [bool]((Get-Content $cfgPath -Raw | ConvertFrom-Json).github_token) } catch { }
  if ($okConectores -and $temToken -and $querRepos) {
    Write-Host "  A copiar os teus repositorios do GitHub e a criar o indice de pesquisa (pode demorar uns minutos)..."
    $sync = Join-Path $env:TEMP 'ia_sync.py'
    Escrever-Utf8 $sync @'
import server
repos = server._gh("GET", "/user/repos?per_page=100&affiliation=owner&sort=pushed").json()
feitos = 0
for r in repos:
    if r.get("fork") or r.get("archived") or (r.get("size") or 0) > 300000:
        continue
    try:
        print("  " + server.sincronizar_github(r["full_name"]), flush=True)
        feitos += 1
    except Exception as e:
        print("  [!] " + r["full_name"] + ": " + str(e), flush=True)
    if feitos >= 20:
        break
'@
    Push-Location $conDir
    & $pyCon $sync | Out-Host
    Pop-Location
    Remove-Item $sync -ErrorAction SilentlyContinue
    Ok "Projetos do GitHub prontos para a pesquisa"
  }
}

# ---------------------------------------------------------------
Titulo "7/9  Tailscale (acesso fora de casa)"
if ($SemTailscale) { Aviso "Ignorado (-SemTailscale)" }
else {
  if (Instalar-Winget 'Tailscale.Tailscale' 'Tailscale') {
    $tsIpJa = try { (& "$env:ProgramFiles\Tailscale\tailscale.exe" ip -4 2>$null | Select-Object -First 1) } catch { '' }
    if ($tsIpJa -match '^100\.') { Ok "Tailscale ja esta com a conta iniciada ($tsIpJa)" }
    else { Aviso "Abre o Tailscale (junto ao relogio) e entra com a tua conta. Instala tambem a app Tailscale no telemovel com a mesma conta." }
  }
}

# ---------------------------------------------------------------
Titulo "8/9  Firewall e lancador"
# (a firewall e a rede foram configuradas no inicio da instalacao, para a janela do Windows aparecer enquanto estas presente)

# Confirma se a placa de rede em uso ficou "armada" para acordar o portatil (Wake-on-LAN)
try {
  $armadas = (powercfg /devicequery wake_armed 2>$null) -join "`n"
  $ativa = Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' } | Select-Object -First 1
  if ($ativa -and $armadas -match [regex]::Escape($ativa.InterfaceDescription)) {
    Ok "Acordar pela rede (Wake-on-LAN) ativo na placa '$($ativa.InterfaceDescription)'"
  } elseif ($ativa) {
    Aviso "A placa '$($ativa.InterfaceDescription)' nao ficou armada para acordar o portatil pela rede. Gestor de dispositivos > placa de rede > Gestao de energia: marca 'Permitir que este dispositivo acorde o computador' e 'Apenas pacote magico'. Em Wi-Fi isto depende da placa; com cabo funciona quase sempre."
  }
  if (Usa-EsperaModerna) {
    Aviso "Este portatil usa 'espera moderna' (S0). O Wake-on-LAN por Wi-Fi pode nao funcionar; se acontecer, liga o cabo de rede ou muda 'Sleep Mode' para 'Linux' na BIOS (Lenovo)."
  }
} catch { }

$launcher = Join-Path $webDir 'Iniciar-IA.cmd'
# Tudo o que e visivel (atalhos, dados, QR, diagnosticos) fica numa unica pasta no ambiente de trabalho
$pastaAtalhos = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local'
New-Item -ItemType Directory -Force $pastaAtalhos | Out-Null
# Limpa os atalhos soltos de versoes anteriores
# Atalho para o Monitor (CPU, memoria, GPU, velocidade do modelo, pedidos recentes)
try {
  $tokM = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token
  if ($tokM) { [IO.File]::WriteAllText((Join-Path $pastaAtalhos 'Monitor IA Local.url'), "[InternetShortcut]`r`nURL=http://localhost:8765/estado/monitor?k=$tokM`r`n", (New-Object Text.UTF8Encoding($false))) }
  if ($tokM) { [IO.File]::WriteAllText((Join-Path $pastaAtalhos 'Espaco em disco.url'), "[InternetShortcut]`r`nURL=http://localhost:8765/estado/disco-pagina?k=$tokM`r`n", (New-Object Text.UTF8Encoding($false))) }
  if ($tokM) { [IO.File]::WriteAllText((Join-Path $pastaAtalhos 'Ficheiros gerados pela IA.url'), "[InternetShortcut]`r`nURL=http://localhost:8765/estado/aba-ficheiros?k=$tokM`r`n", (New-Object Text.UTF8Encoding($false))) }
} catch { }
foreach ($n in 'IA Local.lnk','Painel IA Local.lnk','Configurar conectores.lnk','Diagnostico IA Local.lnk','Reparar IA Local.lnk','IA Local - dados.txt','Ligar telemovel.png') {
  Remove-Item (Join-Path ([Environment]::GetFolderPath('Desktop')) $n) -Force -ErrorAction SilentlyContinue
}
# Executa um comando com a janela oculta (so ficam os icones junto ao relogio)
$oculto = Join-Path $webDir 'Oculto.vbs'
$regDir = Join-Path $HOME 'IA-Local-registos'
New-Item -ItemType Directory -Force $regDir | Out-Null
# O Open WebUI recente cria uma pasta temporaria em "/tmp" (no Windows: C:\tmp); sem ela nao arranca
$tmpDrive = (Split-Path -Qualifier $HOME) + '\tmp'
if (-not (Test-Path $tmpDrive)) { New-Item -ItemType Directory -Force $tmpDrive | Out-Null; Ok "Pasta $tmpDrive criada (o Open WebUI precisa dela)" }

# Cada servico tem o seu .cmd, que guarda tudo o que o servico escreve num registo (IA-Local-registos\<id>.log)
function Novo-ServicoCmd($id, $nome, $pasta, $comando, $ambiente = '') {
  $f = Join-Path $webDir "Iniciar-$id.cmd"
  # Se a porta ja estiver em uso, o servico ja esta a correr: nao arranca outra copia
  $porta = @{ openwebui = 8080; comfyui = 8188; conectores = 8765; 'qwen4-llamacpp' = 8081 }[$id]
  $linhaPorta = ''
  if ($porta) { $linhaPorta = "netstat -ano | findstr /R /C:`":$porta .*LISTENING`" >nul 2>&1 && (echo Ja esta a correr. & exit /b 0)" }
  $txt = @"
@echo off
title IA Local - $nome
$linhaPorta
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
$ambiente
if not exist "%USERPROFILE%\IA-Local-registos" mkdir "%USERPROFILE%\IA-Local-registos"
set LOG=%USERPROFILE%\IA-Local-registos\$id.log
for %%F in ("%LOG%") do if %%~zF GTR 5000000 move /y "%LOG%" "%LOG%.antigo" >nul
echo.>> "%LOG%"
echo ===== %date% %time% a arrancar: $nome =====>> "%LOG%"
echo $nome a correr. Nao feches esta janela.
echo Registo: %LOG%
cd /d "$pasta"
if not exist "\tmp" mkdir "\tmp"
$comando >> "%LOG%" 2>&1
echo ===== %date% %time% $nome parou (codigo %errorlevel%) =====>> "%LOG%"
"@
  Escrever-Utf8 $f $txt
  return $f
}

$ambWeb = @"
set OLLAMA_BASE_URL=http://127.0.0.1:11434
set WEBUI_AUTH=True
rem Sem registo de contas novas (o chat esta aberto a internet pelo Funnel); a primeira conta, a tua, e sempre permitida
set ENABLE_SIGNUP=False
set ENABLE_API_KEY=True
set WEBUI_NAME=Chatbot IA
set ENABLE_API_KEYS=True
set USER_PERMISSIONS_FEATURES_API_KEYS=True
set CORS_ALLOW_ORIGIN=*
set DATA_DIR=%USERPROFILE%\open-webui\data
set DEFAULT_MODELS=qwen4-q4
rem Envia o id da conversa aos conectores (ficheiros criados pela IA ficam numa pasta por conversa)
set ENABLE_FORWARD_USER_INFO_HEADERS=True
rem Anexos: embeddings pelo Ollama (o modelo predefinido descarrega-se da internet e pode bloquear)
set RAG_EMBEDDING_ENGINE=ollama
set RAG_EMBEDDING_MODEL=nomic-embed-text
set RAG_OLLAMA_BASE_URL=http://127.0.0.1:11434
rem Respostas longas (ficheiros inteiros): o tempo limite predefinido (5 min) cortava a geracao a meio
set AIOHTTP_CLIENT_TIMEOUT=3600
rem Tarefas automaticas desligadas (cada uma gastava 1-2 s no modelo grande); o titulo mantem-se
set ENABLE_TAGS_GENERATION=False
set ENABLE_AUTOCOMPLETE_GENERATION=False
set ENABLE_FOLLOW_UP_GENERATION=True
rem Por omissao o chat deixava uma ferramenta ser chamada 1024 vezes seguidas no mesmo pedido
set CHAT_RESPONSE_MAX_TOOL_CALL_ITERATIONS=60
set ENABLE_SEARCH_QUERY_GENERATION=False
set ENABLE_RETRIEVAL_QUERY_GENERATION=False
set AIOHTTP_CLIENT_TIMEOUT_MODEL_LIST=15
"@
if ($script:LlamaCfg) {
  # Qwen4 comprimido: servidor llama.cpp local (OpenAI-compativel) ligado ao Open WebUI
  $ambWeb += "`r`nset ENABLE_OPENAI_API=True`r`nset OPENAI_API_BASE_URL=http://127.0.0.1:8081/v1`r`nset OPENAI_API_KEY=sem-chave"
}
# Antes de arrancar repoe o logotipo Chatbot IA (uma atualizacao do Open WebUI volta a por os icones originais)
$ambWeb += "`r`nif exist `"%USERPROFILE%\open-webui\marca\aplicar_marca.py`" `"%USERPROFILE%\open-webui\Scripts\python.exe`" `"%USERPROFILE%\open-webui\marca\aplicar_marca.py`""
$launcherWeb = Novo-ServicoCmd 'openwebui' 'Open WebUI (chat)' '%USERPROFILE%\open-webui' '"%USERPROFILE%\open-webui\Scripts\open-webui.exe" serve --host 0.0.0.0 --port 8080' $ambWeb
$launcherComfy = $null; $launcherCon = $null
$linhasExtra = ''
if ($script:LlamaCfg -and $script:LlamaCfg.exe) {
  $lc = $script:LlamaCfg
  $ajuda = ''
  try { $ajuda = (& $lc.exe --help 2>&1 | Out-String) } catch { }
  # As ferramentas e skills do chat somam facilmente 18 mil tokens por pedido: minimo de 32k (ou o contexto escolhido, se maior)
  $ctxL = [Math]::Max(65536, [int]$escolha.contexto)   # o ficheiro completo (16k de pedido + 16k+ de resposta) enchia 32k e cortava a meio
  $a = @('-m', "`"$($lc.modelo)`"", '--alias', $lc.alias, '--host', '127.0.0.1', '--port', '8081', '-c', "$ctxL", '-ngl', '99', '--jinja')
  if (-not $lc.ngram) { }
  elseif ($ajuda -match '--ple') { $a += @('--ple', "`"$($lc.ngram)`"") }
  elseif (-not (Test-Path ($lc.modelo -replace '-0*1-of-(\d+)\.gguf$', '-00002-of-$1.gguf'))) {
    # Sem --ple: a tabela n-gram faz de 2a parte (ligacao fisica, nao ocupa mais espaco)
    $seg = $lc.modelo -replace '-0*1-of-(\d+)\.gguf$', '-00002-of-$1.gguf'
    try { New-Item -ItemType HardLink -Path $seg -Target $lc.ngram | Out-Null } catch { Copy-Item -LiteralPath $lc.ngram -Destination $seg }
  }
  # Placa pequena: os especialistas do MoE ficam na RAM (so 3B ativos por token), o resto na placa
  $nMoe = if ($vram -ge 16) { 0 } elseif ($vram -ge 12) { 24 } else { 99 }
  if ($nMoe -gt 0) { if ($ajuda -match '--n-cpu-moe') { $a += @('--n-cpu-moe', "$nMoe") } else { $a += @('-ot', '"\.ffn_.*_exps\.=CPU"') } }
  # Arranque mais rapido da resposta: um so "slot" (usa o contexto todo), lotes maiores na leitura do pedido (as ferramentas do chat
  # somam milhares de tokens) e reaproveitamento da parte do pedido que nao muda entre mensagens
  $a += @('-np', '1', '-b', '2048', '-ub', '2048')
  if ($ajuda -match '--cache-reuse') { $a += @('--cache-reuse', '256') }
  # Sem "pensar" longo: o modelo gastava milhares de tokens a raciocinar antes de responder (muito lento e inutil para ficheiros)
  if ($ajuda -match '--reasoning-budget') { $a += @('--reasoning-budget', '512') }   # pensa pouco (max. 512 tokens) em vez de nada ou sem limite elseif ($ajuda -match '--reasoning ') { $a += @('--reasoning', 'off') }
  # Cache de especialistas na placa (llama.cpp recente): os mais usados ficam na VRAM em vez de irem sempre buscar a RAM (so acelera a geracao)
  # Valores do afinador do llama.cpp para 8 GB (XDA: 3264 MiB a 32k); aqui o contexto e os lotes sao maiores, por isso um pouco menos
  # Versao segura (sem as otimizacoes experimentais abaixo): usada se o servidor nao arrancar com elas
  $aSeguro = @($a)
  # Memoria do contexto em 8 bits (metade da VRAM, perda impercetivel): a VRAM libertada vai para a cache de especialistas
  $kv8 = $false
  if ($ajuda -match '--cache-type-k' -and $ajuda -match '--cache-type-v') {
    if ($ajuda -match '--flash-attn[^\n]*(on|auto)') { $a += @('-fa', 'on') } elseif ($ajuda -match '--flash-attn') { $a += @('-fa') }
    $a += @('-ctk', 'q8_0', '-ctv', 'q8_0')
    $kv8 = $true
  }
  if ($nMoe -ge 99 -and $ajuda -match '--moe-cache-mib') {
    $a += @('--moe-cache-mib', $(if ($vram -ge 10) { '4096' } elseif ($kv8) { '3072' } else { '2560' }))
    if ($ajuda -match '--moe-cache-cpu-share') { $a += @('--moe-cache-cpu-share', '0.9') }
    # Sem reajuste automatico da distribuicao (senao o llama.cpp pode desfazer o --n-cpu-moe e a cache)
    if ($ajuda -match '(?m)--fit[ ,=]') { $a += @('--fit', 'off') }
  }
  # Amostragem recomendada pela Unsloth para o Qwen4 (sem isto o llama.cpp usa valores gerais e o modelo fica menos assertivo)
  $a += @('--temp', '1.0', '--top-p', '0.95', '--top-k', '20', '--min-p', '0.0')
  # Qwen4 4 bits da Unsloth: a tabela engram (per_layer_token_embd) fica na RAM e carrega-se aos poucos, como na pagina da Unsloth
  if ($lc.q4) {
    $a += @('-ot', 'per_layer_token_embd=CPU')
    if ($ajuda -match '--load-mode') { $a += @('--load-mode', 'mmap') }
    if ($ajuda -match '--lazy-mode') { $a += @('--lazy-mode', 'on') }
  }
  if ($ajuda -match 'draft-mtp') { $a += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', '3') }
  else {
    # Descodificacao especulativa por n-gramas: ao corrigir um ficheiro o modelo reescreve linhas que ja existem; o llama.cpp
    # adivinha-as a partir do texto anterior e confirma varias de uma vez (so usa um tipo que a ajuda desta versao liste)
    $mt = [regex]::Match($ajuda, '--spec-type[^\n]*?(ngram[\w-]*)')
    if ($mt.Success) { $a += @('--spec-type', $mt.Groups[1].Value) }
  }
  $launcherLlama = Novo-ServicoCmd 'qwen4-llamacpp' 'Qwen4 comprimido (llama.cpp)' $lc.pasta ('"' + $lc.exe + '" ' + ($a -join ' '))
  $linhasExtra += "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherLlama`"`r`n"
  $script:LlamaLauncher = $launcherLlama
  # Lancador de reserva sem as otimizacoes novas (memoria de 8 bits, n-gramas): se o servidor nao arrancar, passa a usar-se este
  $aSeguro += @('--temp', '1.0', '--top-p', '0.95', '--top-k', '20', '--min-p', '0.0')
  if ($nMoe -ge 99 -and $ajuda -match '--moe-cache-mib') { $aSeguro += @('--moe-cache-mib', $(if ($vram -ge 10) { '4096' } else { '2560' })); if ($ajuda -match '(?m)--fit[ ,=]') { $aSeguro += @('--fit', 'off') } }
  if ($lc.q4) { $aSeguro += @('-ot', 'per_layer_token_embd=CPU') }
  # (gerado com o mesmo id, para usar o mesmo registo e a mesma verificacao da porta; depois guarda-se a parte e repoe-se o principal)
  $tmpSeg = Novo-ServicoCmd 'qwen4-llamacpp' 'Qwen4 (llama.cpp)' $lc.pasta ('"' + $lc.exe + '" ' + ($aSeguro -join ' '))
  $script:LlamaLauncherSeguro = Join-Path $webDir 'Iniciar-qwen4-llamacpp-seguro.cmd'
  Move-Item -LiteralPath $tmpSeg -Destination $script:LlamaLauncherSeguro -Force
  $script:LlamaLauncher = Novo-ServicoCmd 'qwen4-llamacpp' 'Qwen4 comprimido (llama.cpp)' $lc.pasta ('"' + $lc.exe + '" ' + ($a -join ' '))
}
if ($UsarBasalt) {
  try { Obter-Basalt | Out-Null } catch { Aviso "Basalt: $($_.Exception.Message). $script:SemBasalt" }
  finally { Remove-Item -LiteralPath (Join-Path $HOME 'IA-Local-motor-em-atualizacao.txt') -Force -ErrorAction SilentlyContinue }
}
if ($script:SoBasalt) {
  # O lancador de reserva das instalacoes anteriores deixa de ser usado
  Remove-Item -LiteralPath (Join-Path $webDir 'Iniciar-qwen4-llamacpp-llama.cmd') -Force -ErrorAction SilentlyContinue
  if (-not $script:BasaltCfg) {
    $script:LlamaCfg = $null; $okGrande = $false
    $modeloPrincipal = $escolha.rapido
    Aviso "O Qwen4 nao ficou pronto: o modelo principal passa a ser o $modeloPrincipal. Volta a correr o instalador para tentar de novo."
  }
}
if ($script:BasaltCfg) {
  # O lancador do llama.cpp fica guardado como reserva; o principal passa a arrancar o Basalt
  if ($script:LlamaLauncher -and (Test-Path $script:LlamaLauncher)) {
    $script:LlamaReserva = Join-Path $webDir 'Iniciar-qwen4-llamacpp-llama.cmd'
    Copy-Item -LiteralPath $script:LlamaLauncher -Destination $script:LlamaReserva -Force
  }
  $bc = $script:BasaltCfg
  $tmp32 = Novo-ServicoCmd 'qwen4-llamacpp' 'Qwen4 (Basalt, 32k)' $bc.raiz ('"' + $bc.exe + '" serve --config "' + $bc.config32k + '"')
  $script:BasaltLauncher32k = Join-Path $webDir 'Iniciar-qwen4-basalt-32k.cmd'
  Move-Item -LiteralPath $tmp32 -Destination $script:BasaltLauncher32k -Force
  # Arranque do Basalt com seguranca: antes de carregar tira da placa os modelos do ComfyUI e do Ollama (o Basalt precisa
  # de ~5,5 GB livres; com uma imagem acabada de gerar ficava "no VRAM is left" e repetia para sempre, sem Qwen4);
  # se mesmo assim nao carregar tenta com 32k e, por fim, passa para o llama.cpp (que funciona com pouca memoria na placa)
  $psBasalt = Join-Path $webDir 'Iniciar-Basalt.ps1'
  $reservaB = if ($script:LlamaReserva) { $script:LlamaReserva } else { '' }
  $txtB = @'
$ErrorActionPreference = 'SilentlyContinue'
$exe = '__EXE__'; $raiz = '__RAIZ__'; $reserva = '__RESERVA__'; $oculto = '__OCULTO__'
$configs = @('__CFG64__', '__CFGS__', '__CFG32__')
function Agora { [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
function Parar-Pedido {
  # Pausa para uma imagem pesada (os conectores fecham o Basalt) ou desligado no Painel: nao volta a arrancar
  $fp = Join-Path $HOME 'IA-Local-pausa-llama.txt'
  if (Test-Path $fp) { try { if ([double]((Get-Content $fp -Raw).Trim()) -gt (Agora)) { return $true } } catch { } }
  $fd = Join-Path $HOME 'IA-Local-desligado.txt'
  if ((Test-Path $fd) -and (@(Get-Content $fd) -contains 'qwen4-llamacpp')) { return $true }
  return $false
}
function Instalador-ACorrer {
  # O instalador fecha o motor para o atualizar e liga-o no fim (a variavel vem do proprio instalador quando e ele a ligar)
  if (Test-Path (Join-Path $HOME 'IA-Local-motor-em-atualizacao.txt')) {
    try { return ((Get-Date) - (Get-Item (Join-Path $HOME 'IA-Local-motor-em-atualizacao.txt')).LastWriteTime).TotalMinutes -lt 60 } catch { }
  }
  return $false
}
function VRAM-Livre {
  try { return [int](((& nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits) | Select-Object -First 1).Trim()) } catch { return 0 }
}
function RAM-Livre {
  try { return [int]((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024) } catch { return 0 }
}
function Libertar-RAM {
  # O Qwen4 precisa de ~21 GB de RAM livre para nao ler partes do modelo do SSD enquanto escreve. O ComfyUI e o Ollama guardam
  # modelos na RAM mesmo parados: manda-os largar (nunca a meio de uma imagem)
  $r = RAM-Livre
  if ($r -le 0 -or $r -ge 21000) { return }
  $ocupado = $false
  try { $q = Invoke-RestMethod 'http://127.0.0.1:8188/queue' -TimeoutSec 3; $ocupado = (@($q.queue_running).Count + @($q.queue_pending).Count) -gt 0 } catch { }
  if (-not $ocupado) { try { Invoke-RestMethod 'http://127.0.0.1:8188/free' -Method Post -ContentType 'application/json' -Body '{"unload_models": true, "free_memory": true}' -TimeoutSec 5 | Out-Null } catch { } }
  try {
    foreach ($m in @((Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 5).models)) {
      if ($m.name) { Invoke-RestMethod 'http://127.0.0.1:11434/api/generate' -Method Post -ContentType 'application/json' -Body (@{ model = $m.name; keep_alive = 0 } | ConvertTo-Json) -TimeoutSec 30 | Out-Null }
    }
  } catch { }
  Start-Sleep -Seconds 3
  Write-Output "[IA Local] RAM livre: $r MB antes, $(RAM-Livre) MB depois de libertar"
}
function Libertar-Placa {
  # So tira os modelos de imagem e do Ollama da placa se faltar espaco (o Basalt precisa de ~6 GB livres); assim a imagem
  # seguinte nao tem de voltar a carregar o modelo
  $livre = VRAM-Livre
  if ($livre -ge 6200) { Write-Output "[IA Local] placa grafica com $livre MB livres: nao e preciso libertar"; return }
  try { Invoke-RestMethod 'http://127.0.0.1:8188/free' -Method Post -ContentType 'application/json' -Body '{"unload_models": true, "free_memory": true}' -TimeoutSec 5 | Out-Null; Write-Output '[IA Local] ComfyUI: modelos tirados da placa grafica' } catch { }
  Start-Sleep -Seconds 2
  if ((VRAM-Livre) -ge 6200) { return }
  try {
    foreach ($m in @((Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 5).models)) {
      if (-not $m.name) { continue }
      Invoke-RestMethod 'http://127.0.0.1:11434/api/generate' -Method Post -ContentType 'application/json' -Body (@{ model = $m.name; keep_alive = 0 } | ConvertTo-Json) -TimeoutSec 30 | Out-Null
      Write-Output "[IA Local] Ollama: $($m.name) tirado da placa grafica"
    }
  } catch { }
  Start-Sleep -Seconds 3
}
foreach ($c in $configs) {
  if (-not (Test-Path $c)) { continue }
  if (Parar-Pedido) { exit 0 }
  Libertar-Placa
  Libertar-RAM
  Write-Output "[IA Local] a arrancar o Basalt ($c)"
  # So passa para uma configuracao mais pequena (menos contexto) se o motor recusar esta. Outra falha (motor a ser atualizado,
  # processo fechado) repete a mesma: antes bastava uma para ficar horas com 32k de contexto em vez de 128k
  for ($t = 1; $t -le 3; $t++) {
    if (Instalador-ACorrer) { exit 0 }
    $ini = Get-Date
    $p = Start-Process -FilePath $exe -ArgumentList 'serve', '--config', "`"$c`"" -WorkingDirectory $raiz -NoNewWindow -Wait -PassThru
    if ($p.ExitCode -eq 0) { exit 0 }
    Write-Output "[IA Local] o Basalt parou (codigo $($p.ExitCode))"
    if (Parar-Pedido) { exit 0 }
    if ($p.ExitCode -eq 78) { break }
    if (((Get-Date) - $ini).TotalMinutes -gt 3) { $t = 0 }   # esteve a trabalhar: nao e um problema da configuracao
    Start-Sleep -Seconds 8
  }
}
if ($reserva -and (Test-Path $reserva)) {
  Write-Output '[IA Local] o Basalt nao carregou: a usar o llama.cpp (reserva) ate o Qwen4 voltar a arrancar'
  Start-Process wscript.exe -ArgumentList '//B', "`"$oculto`"", "`"$reserva`""
}
exit 1
'@
  $txtB = $txtB.Replace('__EXE__', $bc.exe).Replace('__RAIZ__', $bc.raiz).Replace('__RESERVA__', $reservaB).Replace('__OCULTO__', $oculto).Replace('__CFG64__', $bc.config).Replace('__CFGS__', $bc.simples).Replace('__CFG32__', $bc.config32k)
  Escrever-Utf8 $psBasalt $txtB
  $script:LlamaLauncher = Novo-ServicoCmd 'qwen4-llamacpp' 'Qwen4 (Basalt)' $bc.raiz ('powershell -NoProfile -ExecutionPolicy Bypass -File "' + $psBasalt + '"')
  $script:LlamaLauncherSeguro = $null
  if (-not $script:LlamaCfg) { $script:LlamaCfg = @{ alias = 'qwen4-q4'; q4 = $true } }
  if ($linhasExtra -notmatch 'qwen4-llamacpp') { $linhasExtra += "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$($script:LlamaLauncher)`"`r`n" }
  Ok "Qwen4 passa a correr no motor Basalt$(if ($script:LlamaReserva) { ' (o llama.cpp fica de reserva)' })"
}
if ($okImagens) {
  # Placas mais apertadas (<=12 GB): reserva 1 GB para o SO/driver, para sobrar sempre alguma folga e nao se chegar a "placa cheia"
  $reservaVram = if ($vram -gt 0 -and $vram -le 12) { ' --reserve-vram 1' } else { '' }
  $launcherComfy = Novo-ServicoCmd 'comfyui' 'ComfyUI (imagens)' '%USERPROFILE%\ComfyUI' "`"%USERPROFILE%\ComfyUI\venv\Scripts\python.exe`" main.py --listen 0.0.0.0 --port 8188$reservaVram"
  $linhasExtra += "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherComfy`"`r`n"
}
if ($okConectores) {
  $launcherCon = Novo-ServicoCmd 'conectores' 'Conectores e voz' '%USERPROFILE%\conectores' '"%USERPROFILE%\conectores\venv\Scripts\python.exe" server.py'
  $linhasExtra += "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherCon`"`r`n"
}
$cmd = @"
@echo off
title IA Local
tasklist /FI "IMAGENAME eq ollama.exe" | find /I "ollama.exe" >nul || start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
if exist "%USERPROFILE%\open-webui\Bandeja-IA.ps1" start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%USERPROFILE%\open-webui\Bandeja-IA.ps1"
$linhasExtra
if /I not "%1"=="/semjanela" start "" /min cmd /c "timeout /t 25 >nul & start http://localhost:8080"
echo A iniciar a IA local (o chat demora 1-3 minutos a ficar pronto)...
wscript //B "%USERPROFILE%\open-webui\Oculto.vbs" "$launcherWeb"
"@
Escrever-Utf8 $launcher $cmd
Escrever-Utf8 $oculto 'CreateObject("WScript.Shell").Run """" & WScript.Arguments(0) & """", 0, False'
Ok "Lancador criado (registos em $regDir)"
# Arranque sem sessao: a tarefa "IA Local (ao ligar o PC)" corre isto ao ligar o Windows (antes de alguem entrar na conta,
# por exemplo depois de uma atualizacao que reiniciou o portatil) e a cada 2 minutos. Com a bandeja a correr nao faz nada.
$arrPs1 = Join-Path $webDir 'Arranque-IA.ps1'
$arrTxt = @'
$ErrorActionPreference = 'SilentlyContinue'
$web = Join-Path $HOME 'open-webui'
$reg = Join-Path $HOME 'IA-Local-registos'
New-Item -ItemType Directory -Force $reg | Out-Null
$log = Join-Path $reg 'arranque.log'
function L($t) { try { $f = Get-Item $log; if ($f.Length -gt 1000000) { Move-Item $log "$log.antigo" -Force } } catch { }; Add-Content $log ('[' + (Get-Date -Format s) + '] ' + $t) }
function Escuta($p) { $c = New-Object Net.Sockets.TcpClient; try { $i = $c.BeginConnect('127.0.0.1', $p, $null, $null); return ($i.AsyncWaitHandle.WaitOne(800) -and $c.Connected) } catch { return $false } finally { $c.Close() } }
$procs = @(Get-CimInstance Win32_Process)
# A bandeja (conta aberta) ja vigia e religa os servicos
if ($procs | Where-Object { $_.Name -eq 'powershell.exe' -and $_.CommandLine -like '*Bandeja-IA.ps1*' }) { return }
# Instalador a correr (ate ao fim, mesmo depois de tirar o bloqueio): e ele que arranca tudo, na tua sessao. Antes esta tarefa
# arrancava o chat ao mesmo tempo, numa sessao a parte, e depois o Painel nao o conseguia desligar
if ($procs | Where-Object { $_.Name -eq 'powershell.exe' -and $_.CommandLine -match 'Setup-IA\.ps1|Instalador-IA\.ps1|Atualizar-IA\.ps1' }) { return }
# Instalacao ou atualizacao em curso: nao mexe
$lock = Join-Path $HOME 'IA-Local-instalacao.lock'
if (Test-Path $lock) { try { if (Get-Process -Id ([int]((Get-Content $lock -Raw).Trim())) -ErrorAction Stop) { return } } catch { } }
$desl = @(); $fd = Join-Path $HOME 'IA-Local-desligado.txt'; if (Test-Path $fd) { $desl = @(Get-Content $fd) }
$lad = $env:LOCALAPPDATA; if (-not $lad) { $lad = Join-Path $HOME 'AppData\Local' }
# Variaveis da conta (pasta dos modelos, contexto...) tambem antes de alguem entrar na conta
foreach ($v in 'OLLAMA_MODELS', 'OLLAMA_CONTEXT_LENGTH', 'OLLAMA_FLASH_ATTENTION', 'OLLAMA_KV_CACHE_TYPE', 'OLLAMA_KEEP_ALIVE', 'OLLAMA_HOST', 'OLLAMA_NUM_PARALLEL', 'OLLAMA_MAX_LOADED_MODELS', 'LLAMA_ARG_MMPROJ_OFFLOAD') {
  $x = [Environment]::GetEnvironmentVariable($v, 'User'); if ($x) { Set-Item "env:$v" $x }
}
if (-not (Escuta 11434) -and ($desl -notcontains 'ollama')) {
  $o = Join-Path $lad 'Programs\Ollama\ollama.exe'
  if (Test-Path $o) { Start-Process $o -ArgumentList 'serve' -WindowStyle Hidden; L 'Ollama ligado (sem sessao aberta)' }
}
$lista = [ordered]@{ 'qwen4-llamacpp' = 8081; 'openwebui' = 8080; 'comfyui' = 8188; 'conectores' = 8765 }
foreach ($k in $lista.Keys) {
  if ($desl -contains $k) { continue }
  if ($k -eq 'qwen4-llamacpp') {
    $pf = Join-Path $HOME 'IA-Local-pausa-llama.txt'
    if (Test-Path $pf) { try { if ([long]((Get-Content $pf -Raw).Trim()) -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) { continue } } catch { } }
  }
  $cmd = Join-Path $web "Iniciar-$k.cmd"
  if (-not (Test-Path $cmd) -or (Escuta $lista[$k])) { continue }
  if ($procs | Where-Object { $_.Name -eq 'cmd.exe' -and $_.CommandLine -like "*Iniciar-$k.cmd*" }) { continue }
  Start-Process cmd.exe -ArgumentList '/c', ('"' + $cmd + '"') -WindowStyle Hidden
  L "$k ligado (sem sessao aberta)"
}
'@
Escrever-Utf8 $arrPs1 $arrTxt

# Diagnostico: junta registos e estado do sistema num zip para analisar problemas
$diag = Join-Path $webDir 'Diagnostico-IA.ps1'
$diagTxt = @'
$ErrorActionPreference = 'SilentlyContinue'
$agora = Get-Date -Format 'yyyy-MM-dd_HH-mm'
$pastaAtalhos = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local'
New-Item -ItemType Directory -Force $pastaAtalhos | Out-Null
$tmp = Join-Path $env:TEMP "ia-diag-$agora"
New-Item -ItemType Directory -Force $tmp | Out-Null
Write-Host "A recolher o diagnostico da IA local..." -ForegroundColor Cyan
function Guardar($nome, $bloco) { try { (& $bloco 2>&1 | Out-String -Width 250) | Set-Content -Encoding UTF8 (Join-Path $tmp $nome) } catch { "erro: $_" | Set-Content (Join-Path $tmp $nome) } }
$reg = Join-Path $HOME 'IA-Local-registos'
if (Test-Path $reg) { Copy-Item $reg (Join-Path $tmp 'registos') -Recurse }
Copy-Item (Join-Path $HOME 'setup-ia.log') $tmp
$ol = Join-Path $env:LOCALAPPDATA 'Ollama\server.log'
if (Test-Path $ol) { Get-Content $ol -Tail 400 | Set-Content -Encoding UTF8 (Join-Path $tmp 'ollama-server.log') }
$cfg = Join-Path $HOME 'conectores\config.json'
if (Test-Path $cfg) {
  (Get-Content $cfg -Raw) -replace '("(token|[a-z_]*token|[a-z_]*password|[a-z_]*secret|[a-z_]*psk|email_[a-z_]*|local)"\s*:\s*")[^"]*"', '$1***"' -replace '("local_coord"\s*:\s*)\[[^\]]*\]', '$1"***"' | Set-Content -Encoding UTF8 (Join-Path $tmp 'config-conectores.json')
}
Guardar 'instalacao.txt' {
  "Versao instalada: $((Get-Content (Join-Path $HOME 'IA-Local-versao.txt') -Raw))"
  "Ultima instalacao: $((Get-Item (Join-Path $HOME 'IA-Local-versao.txt')).LastWriteTime)"
  try { $d = Get-Content (Join-Path $HOME 'open-webui\dados-ia-local.json') -Raw | ConvertFrom-Json; "Guardados: palavra-passe=$([bool]$d.password_dpapi) chave API=$([bool]$d.api_key_dpapi)" } catch { 'sem dados' }
  "Qwen4 de reserva no disco: $(Test-Path (Join-Path $HOME 'IA-Local-llamacpp\modelos-q4'))"
  Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Select-Object ProcessId, SessionId, CreationDate, @{n='Script';e={ [regex]::Match([string]$_.CommandLine, '[\w-]+\.ps1').Value }} | Format-Table -AutoSize
}
Guardar 'servicos.txt' {
  foreach ($u in 'http://127.0.0.1:11434/api/version','http://127.0.0.1:8080/health','http://127.0.0.1:8188/system_stats','http://127.0.0.1:8765/estado','http://127.0.0.1:8081/health') {
    try { $r = Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 8; "OK   $u ($($r.StatusCode))" } catch { "FALHA $u : $($_.Exception.Message)" }
  }
  ''; 'Portas a escutar:'
  Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -in 8080,8188,8765,8081,11434 } | ForEach-Object { "$($_.LocalAddress):$($_.LocalPort) pid $($_.OwningProcess) $((Get-Process -Id $_.OwningProcess).ProcessName)" }
}
Guardar 'ligacao.txt' {
  'IPs deste portatil:'
  Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '169.254*' } | Format-Table InterfaceAlias, IPAddress, PrefixOrigin -AutoSize
  ''; 'Enderecos guardados na app/setup (sem segredos):'
  try { $d = Get-Content (Join-Path $HOME 'open-webui\dados-ia-local.json') -Raw | ConvertFrom-Json; "ip_casa=$($d.ip_casa)  ip_tailscale=$($d.ip_tailscale)" } catch { 'sem dados' }
  ''; 'Teste pelo IP da rede (como faz o telemovel):'
  foreach ($ip in (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.*' -or $_.IPAddress -like '10.*' }).IPAddress) {
    foreach ($p in 8080, 8765) {
      try { $r = Invoke-WebRequest "http://${ip}:$p/" -UseBasicParsing -TimeoutSec 6; "OK    http://${ip}:$p ($($r.StatusCode))" }
      catch { $c = $_.Exception.Response; if ($c) { "OK    http://${ip}:$p (resposta HTTP $([int]$c.StatusCode))" } else { "FALHA http://${ip}:$p : $($_.Exception.Message)" } }
    }
  }
  ''; 'Ultimo arranque do Windows:'; (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
}
Guardar 'rede.txt' { ipconfig /all; Get-NetConnectionProfile | Format-List Name,InterfaceAlias,NetworkCategory,IPv4Connectivity }
Guardar 'firewall.txt' { Get-NetFirewallRule -DisplayName 'IA Local*' | ForEach-Object { $_ | Format-List DisplayName,Enabled,Profile,Direction,Action; $_ | Get-NetFirewallPortFilter | Format-List LocalPort; $_ | Get-NetFirewallAddressFilter | Format-List RemoteAddress } }
Guardar 'gpu.txt' { nvidia-smi; & "$HOME\ComfyUI\venv\Scripts\python.exe" -c "import torch;print('torch',torch.__version__,'cuda',torch.version.cuda,'gpu',torch.cuda.is_available())" }
Guardar 'versoes.txt' { [Environment]::OSVersion; & ollama --version; & ollama list; & "$HOME\open-webui\Scripts\python.exe" -m pip show open-webui; & "$HOME\conectores\venv\Scripts\python.exe" -m pip show mcp; Get-PSDrive C }
Guardar 'tailscale.txt' { & "$env:ProgramFiles\Tailscale\tailscale.exe" status; & "$env:ProgramFiles\Tailscale\tailscale.exe" funnel status }
Guardar 'memoria.txt' {
  Get-CimInstance Win32_OperatingSystem | Format-List TotalVisibleMemorySize,FreePhysicalMemory,TotalVirtualMemorySize,FreeVirtualMemory
  'Ficheiro de paginacao:'; Get-CimInstance Win32_ComputerSystem | Format-List AutomaticManagedPagefile; Get-CimInstance Win32_PageFileUsage | Format-List Name,AllocatedBaseSize,CurrentUsage,PeakUsage
  'Programas com mais memoria (MB):'; Get-Process | Sort-Object PagedMemorySize64 -Descending | Select-Object -First 20 ProcessName,Id,@{n='RAM';e={[int]($_.WorkingSet64/1MB)}},@{n='Reservada';e={[int]($_.PagedMemorySize64/1MB)}} | Format-Table -AutoSize
}
Guardar 'energia.txt' { powercfg /a; powercfg /query SCHEME_CURRENT SUB_SLEEP; 'wake_armed:'; powercfg /devicequery wake_armed; 'wake_programmable:'; powercfg /devicequery wake_programmable; Get-NetAdapterPowerManagement | Format-List Name,WakeOnMagicPacket,WakeOnPattern }
$zip = Join-Path $pastaAtalhos "IA-Local-diagnostico-$agora.zip"
Compress-Archive -Path (Join-Path $tmp '*') -DestinationPath $zip -Force
Remove-Item $tmp -Recurse -Force
Write-Host ""
Write-Host "Diagnostico guardado em: $zip" -ForegroundColor Green
Write-Host "Envia este ficheiro ao Claude para analisar (as chaves e palavras-passe foram tapadas)." -ForegroundColor White
Start-Process explorer.exe "/select,`"$zip`""
'@
Escrever-Utf8 $diag $diagTxt
Ok "Diagnostico criado"

# Copia de seguranca semanal das conversas do Open WebUI (Documentos\IA-Local-copias, guarda as 4 ultimas)
$copia = Join-Path $webDir 'Copia-IA.ps1'
Escrever-Utf8 $copia @'
$ErrorActionPreference = 'SilentlyContinue'
$dados = Join-Path $HOME 'open-webui\data'
$dest = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'IA-Local-copias'
New-Item -ItemType Directory -Force $dest | Out-Null
$tmp = Join-Path $env:TEMP ('ia-copia-' + (Get-Date -Format 'yyyyMMddHHmm'))
New-Item -ItemType Directory -Force $tmp | Out-Null
Get-ChildItem $dados -File | ForEach-Object {
  # Copia mesmo com o Open WebUI a correr (base de dados aberta)
  $in = [IO.File]::Open($_.FullName, 'Open', 'Read', 'ReadWrite')
  $out = [IO.File]::Create((Join-Path $tmp $_.Name)); $in.CopyTo($out); $out.Close(); $in.Close()
}
if (Test-Path (Join-Path $dados 'uploads')) { Copy-Item (Join-Path $dados 'uploads') $tmp -Recurse }
$zip = Join-Path $dest ('openwebui-' + (Get-Date -Format 'yyyy-MM-dd') + '.zip')
Compress-Archive -Path (Join-Path $tmp '*') -DestinationPath $zip -Force
Remove-Item $tmp -Recurse -Force
Get-ChildItem $dest -Filter 'openwebui-*.zip' | Sort-Object Name -Descending | Select-Object -Skip 4 | Remove-Item -Force
'@
try {
  $acao = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$copia`""
  $quando = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At '13:00'
  $defs = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
  Register-ScheduledTask -TaskName 'IA Local - copia semanal' -Action $acao -Trigger $quando -Settings $defs -Force | Out-Null
  Ok "Copia de seguranca semanal das conversas (domingo, em Documentos\IA-Local-copias)"
} catch { Aviso "Nao consegui agendar a copia semanal." }

# Logotipo Chatbot IA (Orbe): icone dos atalhos, do Painel e da janela do instalador
$marcaDir = Join-Path $webDir 'marca'
New-Item -ItemType Directory -Force $marcaDir | Out-Null
# (inclui os icones do chat web: o Open WebUI copia-os ao arrancar, via marca\aplicar_marca.py no lancador)
New-Item -ItemType Directory -Force (Join-Path $marcaDir 'web'), (Join-Path $marcaDir 'fontes') | Out-Null
# Tipos de letra livres para escrever texto nas imagens (Natal, elegante, divertida)
$marcaFich = @('chatbot-ia.ico', 'chatbot-ia-orbe.png', 'aplicar_marca.py', 'fontes/natal.ttf', 'fontes/elegante.ttf', 'fontes/divertida.ttf', 'fontes/LICENCA-natal.txt', 'fontes/LICENCA-elegante.txt', 'fontes/LICENCA-divertida.txt') + @('apple-touch-icon.png', 'favicon-96x96.png', 'favicon.ico', 'favicon.png', 'favicon.svg', 'logo.png', 'site.webmanifest', 'splash-dark.png', 'splash.png', 'web-app-manifest-192x192.png', 'web-app-manifest-512x512.png', 'ia-local-acompanhamento.js' | ForEach-Object { "web/$_" })
foreach ($mf in $marcaFich) {
  $dst = Join-Path $marcaDir ($mf -replace '/', '\')
  if (-not (Descarregar "$repoRaw/marca/$mf" "$dst.novo")) {
    Remove-Item "$dst.novo" -ErrorAction SilentlyContinue
    $ml = Join-Path $aqui ("marca\" + ($mf -replace '/', '\')); if (Test-Path $ml) { Copy-Item $ml $dst -Force }
  } else { Move-Item "$dst.novo" $dst -Force }
}
# Aplica ja (o Open WebUI ainda esta parado nesta fase); depois o lancador volta a aplicar a cada arranque
$pyWeb = Join-Path $webDir 'Scripts\python.exe'
if ((Test-Path $pyWeb) -and (Test-Path (Join-Path $marcaDir 'aplicar_marca.py'))) {
  & $pyWeb (Join-Path $marcaDir 'aplicar_marca.py') 2>&1 | Out-Null
  Ok "Chat web com o logotipo Chatbot IA (icone do separador, ecra de arranque e app instalada)"
}
$icoIA = Join-Path $marcaDir 'chatbot-ia.ico'

# Painel (janela com o estado dos servicos, ligar/desligar e abrir o chat)
$painel = Join-Path $webDir 'Painel-IA.ps1'
$painelLocal = Join-Path $aqui 'Painel-IA.ps1'
if (Descarregar "$repoRaw/Painel-IA.ps1" "$painel.novo") { Move-Item "$painel.novo" $painel -Force }
elseif (Test-Path $painelLocal) { Remove-Item "$painel.novo" -ErrorAction SilentlyContinue; Copy-Item $painelLocal $painel -Force }
if (Test-Path $painel) {
  $pl = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $pastaAtalhos 'Painel IA Local.lnk'))
  $pl.TargetPath = 'powershell.exe'
  $pl.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File `"$painel`""
  $pl.WorkingDirectory = $webDir
  if (Test-Path $ollamaApp) { $pl.IconLocation = "$ollamaApp,0" }
  $pl.Description = 'Estado dos servicos da IA local, ligar/desligar e abrir o chat'
  $pl.Save()
  Ok "Atalho 'Painel IA Local' no ambiente de trabalho"
}

# Bandeja (icones junto ao relogio com o estado de cada servico)
$bandeja = Join-Path $webDir 'Bandeja-IA.ps1'
$bandejaLocal = Join-Path $aqui 'Bandeja-IA.ps1'
if (Descarregar "$repoRaw/Bandeja-IA.ps1" "$bandeja.novo") { Move-Item "$bandeja.novo" $bandeja -Force }
elseif (Test-Path $bandejaLocal) { Remove-Item "$bandeja.novo" -ErrorAction SilentlyContinue; Copy-Item $bandejaLocal $bandeja -Force }
if (Test-Path $bandeja) { Ok "Bandeja de servicos preparada (junto ao relogio)" }

# Mostrar dados (palavra-passe e chaves, guardadas cifradas)
$mostrar = Join-Path $webDir 'Mostrar-Dados.ps1'
$mostrarLocal = Join-Path $aqui 'Mostrar-Dados.ps1'
if (Descarregar "$repoRaw/Mostrar-Dados.ps1" "$mostrar.novo") { Move-Item "$mostrar.novo" $mostrar -Force }
elseif (Test-Path $mostrarLocal) { Remove-Item "$mostrar.novo" -ErrorAction SilentlyContinue; Copy-Item $mostrarLocal $mostrar -Force }

# Teste automatico da IA (atalho "Testar IA Local" e menu da bandeja): experimenta o chatbot e escreve um relatorio
$testar = Join-Path $webDir 'Testar-IA.ps1'
$testesDir = Join-Path $webDir 'testes'
New-Item -ItemType Directory -Force $testesDir | Out-Null
foreach ($par in @(@('Testar-IA.ps1', $testar), @('testes/testar_ia.py', (Join-Path $testesDir 'testar_ia.py')))) {
  if (Descarregar "$repoRaw/$($par[0])" "$($par[1]).novo") { Move-Item "$($par[1]).novo" $par[1] -Force }
  else { Remove-Item "$($par[1]).novo" -ErrorAction SilentlyContinue; $loc = Join-Path $aqui ($par[0] -replace '/', '\'); if (Test-Path $loc) { Copy-Item $loc $par[1] -Force } }
}

# Funcao do Open WebUI: modelos "Imagem" e "Video" no seletor do chat
$funcMedia = Join-Path $webDir 'ia_local_media.py'
$funcMediaLocal = Join-Path $aqui 'ia_local_media.py'
if (Descarregar "$repoRaw/ia_local_media.py" "$funcMedia.novo") { Move-Item "$funcMedia.novo" $funcMedia -Force }
elseif (Test-Path $funcMediaLocal) { Remove-Item "$funcMedia.novo" -ErrorAction SilentlyContinue; Copy-Item $funcMediaLocal $funcMedia -Force }

# Funcao do Open WebUI: modelo "Automatico" (escolhe entre o rapido e o grande conforme a pergunta)
$funcAuto = Join-Path $webDir 'ia_local_auto.py'
$funcAutoLocal = Join-Path $aqui 'ia_local_auto.py'
$funcFich = Join-Path $webDir 'ia_local_ficheiros.py'
$funcFichLocal = Join-Path $aqui 'ia_local_ficheiros.py'
if (Descarregar "$repoRaw/ia_local_ficheiros.py" "$funcFich.novo") { Move-Item "$funcFich.novo" $funcFich -Force }
elseif (Test-Path $funcFichLocal) { Remove-Item "$funcFich.novo" -ErrorAction SilentlyContinue; Copy-Item $funcFichLocal $funcFich -Force }
$funcPasta = Join-Path $webDir 'ia_local_pasta.py'
$funcPastaLocal = Join-Path $aqui 'ia_local_pasta.py'
if (Descarregar "$repoRaw/ia_local_pasta.py" "$funcPasta.novo") { Move-Item "$funcPasta.novo" $funcPasta -Force }
elseif (Test-Path $funcPastaLocal) { Remove-Item "$funcPasta.novo" -ErrorAction SilentlyContinue; Copy-Item $funcPastaLocal $funcPasta -Force }
if (Descarregar "$repoRaw/ia_local_auto.py" "$funcAuto.novo") { Move-Item "$funcAuto.novo" $funcAuto -Force }
elseif (Test-Path $funcAutoLocal) { Remove-Item "$funcAuto.novo" -ErrorAction SilentlyContinue; Copy-Item $funcAutoLocal $funcAuto -Force }
try { Escrever-Utf8 (Join-Path $webDir 'auto-modelos.json') ((@{ rapido = $escolha.rapido; grande = $modeloPrincipal }) | ConvertTo-Json) } catch { }

# Como reiniciar cada servico (painel de estado da app e ferramenta pc_reiniciar_servico)
if ($okConectores) {
  try {
    $sv = [ordered]@{
      ollama = @{ iniciar = 'start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"' }
      openwebui = @{ iniciar = "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherWeb`"" }
      conectores = @{ iniciar = "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherCon`"" }
    }
    if ($okImagens) { $sv.comfyui = @{ iniciar = "wscript //B `"%USERPROFILE%\open-webui\Oculto.vbs`" `"$launcherComfy`"" } }
    $cfgObj0 = Get-Content $cfgPath -Raw | ConvertFrom-Json
    $reg = [ordered]@{ openwebui = (Join-Path $regDir 'openwebui.log'); comfyui = (Join-Path $regDir 'comfyui.log'); conectores = (Join-Path $regDir 'conectores.log');
      ollama = (Join-Path $env:LOCALAPPDATA 'Ollama\server.log'); instalador = $log }
    if ($cfgObj0.PSObject.Properties['registos']) { $cfgObj0.registos = $reg } else { $cfgObj0 | Add-Member -NotePropertyName registos -NotePropertyValue $reg }
    Escrever-Utf8 $cfgPath ($cfgObj0 | ConvertTo-Json -Depth 5)
    $cfgObj = Get-Content $cfgPath -Raw | ConvertFrom-Json
    if ($cfgObj.PSObject.Properties['servicos']) { $cfgObj.servicos = $sv } else { $cfgObj | Add-Member -NotePropertyName servicos -NotePropertyValue $sv }
    Escrever-Utf8 $cfgPath ($cfgObj | ConvertTo-Json -Depth 5)
    Ok "Painel de estado: a app pode reiniciar os servicos"
  } catch { Aviso "Nao consegui gravar os servicos no config.json" }
}

# ---------------------------------------------------------------
Titulo "9/9  Atalhos"
$ws = New-Object -ComObject WScript.Shell
$desk = $pastaAtalhos
$lnk = $ws.CreateShortcut((Join-Path $desk 'IA Local.lnk'))
$lnk.TargetPath = 'wscript.exe'
$lnk.Arguments = "//B `"$oculto`" `"$launcher`""
$lnk.WorkingDirectory = $webDir
$lnk.WindowStyle = 7
if (Test-Path $ollamaApp) { $lnk.IconLocation = "$ollamaApp,0" }
$lnk.Description = 'IA local: chat, imagens e conectores'
$lnk.Save()
Ok "Atalho 'IA Local' no ambiente de trabalho"
if (Test-Path $mostrar) {
  $md = $ws.CreateShortcut((Join-Path $pastaAtalhos 'Mostrar dados.lnk'))
  $md.TargetPath = 'powershell.exe'
  $md.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -STA -File `"$mostrar`""
  $md.WorkingDirectory = $webDir
  $md.Description = 'Palavra-passe, chaves e enderecos da IA Local'
  $md.Save()
}
if (Test-Path $testar) {
  $tl = $ws.CreateShortcut((Join-Path $pastaAtalhos 'Testar IA Local.lnk'))
  $tl.TargetPath = 'powershell.exe'
  $tl.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$testar`""
  $tl.WorkingDirectory = $webDir
  $tl.Description = 'Testa o chatbot automaticamente e cria um relatorio para enviares ao Claude'
  $tl.Save()
  Ok "Atalho 'Testar IA Local' (teste automatico do chatbot, com relatorio)"
}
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
  # Ao ligar o Windows arranca a bandeja (um icone por servico, junto ao relogio), que liga os servicos sem duplicar
  $s = $ws.CreateShortcut($startupLnk)
  $s.TargetPath = 'powershell.exe'
  $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bandeja`""
  $s.WorkingDirectory = $webDir
  $s.WindowStyle = 7
  $s.Save()
  Ok "Arranca sozinho ao ligar o Windows (bandeja com o estado dos servicos)"
}

# ---------------------------------------------------------------
Titulo "Energia"
$energiaMarca = Join-Path $HOME 'IA-Local-energia.txt'
if ($acordado) {
  powercfg /change standby-timeout-ac 0 | Out-Null
  powercfg /change hibernate-timeout-ac 0 | Out-Null
  # A bandeja volta a aplicar isto a cada 5 minutos (o Legion Space / Lenovo Vantage trocam o plano de energia e voltavam a por suspensao)
  Escrever-Utf8 $energiaMarca $(if ($tampaFechada) { "acordado`r`ntampa" } else { 'acordado' })
  Ok "Ligado a corrente, o portatil nao adormece (a bandeja mantem isto mesmo que outro programa mude o plano de energia)"
} else { Remove-Item $energiaMarca -Force -ErrorAction SilentlyContinue }
# Espera moderna (S0): manter o Wi-Fi ligado enquanto o portatil dorme, para o "pacote magico" do telemovel o acordar.
# Por omissao o Windows desliga a rede ao adormecer (sobretudo na bateria) e ai nenhum sinal chega a placa.
try {
  $subNone = 'fea3413e-7e05-4911-9a71-700331f1c294'; $conStby = 'f15576e8-98b7-4186-b944-eafa664402d9'
  powercfg /setacvalueindex SCHEME_CURRENT $subNone $conStby 1 2>$null | Out-Null
  powercfg /setdcvalueindex SCHEME_CURRENT $subNone $conStby 1 2>$null | Out-Null
  powercfg /setactive SCHEME_CURRENT 2>$null | Out-Null
  if (Usa-EsperaModerna) { Ok "Rede ligada durante o sono (espera moderna): o telemovel consegue acordar o portatil na rede de casa" }
} catch { }
# A IA arranca ao ligar o Windows, mesmo sem ninguem entrar na conta (ex.: reinicio de uma atualizacao durante a noite).
# Antes so arrancava ao entrar na conta: o portatil ficava ligado mas o telemovel recebia "ligacao recusada".
$tarefaNome = 'IA Local (ao ligar o PC)'
$tarefaMarca = Join-Path $HOME 'IA-Local-tarefa.txt'
if ($SemArranqueAutomatico) {
  if (Get-ScheduledTask -TaskName $tarefaNome -ErrorAction SilentlyContinue) { Executar-Admin "Unregister-ScheduledTask -TaskName '$tarefaNome' -Confirm:`$false" | Out-Null }
  Remove-Item $tarefaMarca -Force -ErrorAction SilentlyContinue
} else {
  $utilizador = [Security.Principal.WindowsIdentity]::GetCurrent().Name -replace "'", "''"
  $arrEsc = $arrPs1 -replace "'", "''"
  $tsExe = (Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe') -replace "'", "''"
  # Comando fixo (nao le ficheiros teus, por isso nao pode ser usado para correr outra coisa como sistema): fecha os
  # servicos da IA que estejam na sessao 0, pelas portas e pelos nomes
  $libertarCmd = @'
$ErrorActionPreference = 'SilentlyContinue'
$ids = @(Get-NetTCPConnection -State Listen -LocalPort 8080, 8188, 8765, 8081, 11434 | Select-Object -ExpandProperty OwningProcess)
$ids += @(Get-CimInstance Win32_Process | Where-Object { $_.SessionId -eq 0 -and ($_.Name -in @('llama-server.exe', 'basalt.exe', 'ollama.exe', 'ollama app.exe') -or ($_.Name -eq 'cmd.exe' -and $_.CommandLine -match 'Iniciar-(openwebui|comfyui|conectores|qwen4)')) } | Select-Object -ExpandProperty ProcessId)
foreach ($i in @($ids | Select-Object -Unique)) { if ($i -gt 4 -and (Get-Process -Id $i).SessionId -eq 0) { & taskkill.exe /F /T /PID $i | Out-Null } }
'@
  $libB64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($libertarCmd))
  $tarefaScript = @"
`$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$arrEsc"'
`$t1 = New-ScheduledTaskTrigger -AtStartup
`$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 3650)
`$p = New-ScheduledTaskPrincipal -UserId '$utilizador' -LogonType S4U -RunLevel Limited
`$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
Register-ScheduledTask -TaskName '$tarefaNome' -Action `$a -Trigger `$t1,`$t2 -Principal `$p -Settings `$s -Force | Out-Null
# Tarefa so a pedido, como sistema: fecha os servicos da sessao 0 (o Painel e o instalador usam-na; a tua conta pode corre-la)
`$a2 = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -EncodedCommand $libB64'
`$p2 = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
`$s2 = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName 'IA Local (libertar servicos)' -Action `$a2 -Principal `$p2 -Settings `$s2 -Force | Out-Null
try {
  `$sid = (New-Object Security.Principal.NTAccount('$utilizador')).Translate([Security.Principal.SecurityIdentifier]).Value
  `$svc = New-Object -ComObject Schedule.Service; `$svc.Connect()
  `$tk = `$svc.GetFolder('\').GetTask('IA Local (libertar servicos)')
  `$sd = `$tk.GetSecurityDescriptor(4)
  if (`$sd -notmatch [regex]::Escape(`$sid)) { `$tk.SetSecurityDescriptor(`$sd + "(A;;GRGX;;;`$sid)", 0) }
} catch { }
if (Test-Path '$tsExe') { & '$tsExe' set --unattended=true 2>`$null | Out-Null }
# Acordar pela rede na espera moderna (S0ix): Wi-Fi e cabo, todas as opcoes de "acordar" ligadas e poupanca de energia do cabo desligada
Get-NetAdapter -Physical -ErrorAction SilentlyContinue | ForEach-Object {
  `$n = `$_.Name
  Get-NetAdapterAdvancedProperty -Name `$n -ErrorAction SilentlyContinue | ForEach-Object {
    `$d = `$_.DisplayName; `$v = `$null
    if (`$d -match 'Magic|Wake|WoL|WOL|Pattern|Acordar|Reativ|S0ix|ARP Offload|NS Offload|GTK') { `$v = `$_.ValidDisplayValues | Where-Object { `$_ -match '^(Enabl|Ativ|On|Lig)' } | Select-Object -First 1 }
    elseif (`$d -match 'Energy.Efficient|Green Ethernet|EEE|Power Saving Mode|Advanced EEE|Gigabit Lite|Ethernet verde') { `$v = `$_.ValidDisplayValues | Where-Object { `$_ -match '^(Disabl|Desativ|Off|Deslig)' } | Select-Object -First 1 }
    if (`$v -and `$_.DisplayValue -ne `$v) { Set-NetAdapterAdvancedProperty -Name `$n -DisplayName `$d -DisplayValue `$v -ErrorAction SilentlyContinue }
  }
  try { Set-NetAdapterPowerManagement -Name `$n -WakeOnMagicPacket Enabled -WakeOnPattern Enabled -ErrorAction SilentlyContinue } catch { }
  powercfg /deviceenablewake "`$(`$_.InterfaceDescription)" 2>`$null | Out-Null
}
if (-not (Get-ScheduledTask -TaskName '$tarefaNome' -ErrorAction SilentlyContinue)) { exit 1 }
"@
  $tarefaHash = [BitConverter]::ToString([Security.Cryptography.SHA1]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($tarefaScript))) -replace '-', ''
  $marcaT = if (Test-Path $tarefaMarca) { ([IO.File]::ReadAllText($tarefaMarca)).Trim() } else { '' }
  if ($marcaT -eq $tarefaHash) {
    Ok "A IA arranca ao ligar o portatil, mesmo antes de entrares na conta (ja configurado)"
  } elseif (Executar-Admin $tarefaScript) {
    Escrever-Utf8 $tarefaMarca $tarefaHash
    Ok "A IA passa a arrancar ao ligar o portatil, mesmo antes de entrares na conta (e volta a ligar-se se parar)"
  } else {
    Aviso "Nao foi possivel criar a tarefa de arranque (permissao recusada?). Depois de um reinicio tens de entrar na conta do Windows."
  }
}
# ---------------------------------------------------------------
# Modos de energia (Economico, Equilibrado, Desempenho) a partir do telemovel e do chat. A funcao da Lenovo que o Fn+Q usa so aceita
# administradores: ficam quatro tarefas so a pedido, cada uma com um comando fixo (nao recebem nada de fora), que a tua conta pode correr.
$energiaBase = @'
$ErrorActionPreference = 'Stop'
$d = Join-Path $env:ProgramData 'IA-Local-energia'
if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
& icacls.exe $d /inheritance:r /grant '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
$pedido = __MODO__
$r = [ordered]@{ pedido = $pedido; modo = 0; erro = ''; quando = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
try {
  $g = Get-CimInstance -Namespace root\WMI -ClassName LENOVO_GAMEZONE_DATA | Select-Object -First 1
  if (-not $g) { throw 'sem LENOVO_GAMEZONE_DATA' }
  if ($pedido -gt 0) { Invoke-CimMethod -InputObject $g -MethodName SetSmartFanMode -Arguments @{ Data = [uint32]$pedido } | Out-Null }
  for ($i = 0; $i -lt 12; $i++) {
    $r.modo = [int](Invoke-CimMethod -InputObject $g -MethodName GetSmartFanMode).Data
    if ($pedido -eq 0 -or $r.modo -eq $pedido) { break }
    Start-Sleep -Milliseconds 250
  }
} catch { $r.erro = [string]$_.Exception.Message }
$t = Join-Path $d 'estado.tmp'
[IO.File]::WriteAllText($t, ($r | ConvertTo-Json -Compress))
Move-Item $t (Join-Path $d 'estado.json') -Force
'@
$energiaMarcaT = Join-Path $HOME 'IA-Local-energia-tarefas.txt'
$utilE = [Security.Principal.WindowsIdentity]::GetCurrent().Name -replace "'", "''"
$linhasE = @("`$sid = (New-Object Security.Principal.NTAccount('$utilE')).Translate([Security.Principal.SecurityIdentifier]).Value", '$svc = New-Object -ComObject Schedule.Service; $svc.Connect()', '$falhas = 0')
foreach ($par in @(@('ler', 0), @('economico', 1), @('equilibrado', 2), @('desempenho', 3))) {
  $b64E = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($energiaBase.Replace('__MODO__', "$($par[1])")))
  $nT = "IA Local (energia $($par[0]))"
  $linhasE += @"
`$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -EncodedCommand $b64E'
`$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
`$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName '$nT' -Action `$a -Principal `$p -Settings `$s -Force | Out-Null
try {
  `$tk = `$svc.GetFolder('\').GetTask('$nT'); `$sd = `$tk.GetSecurityDescriptor(4)
  if (`$sd -notmatch [regex]::Escape(`$sid)) { `$tk.SetSecurityDescriptor(`$sd + "(A;;GRGX;;;`$sid)", 0) }
} catch { `$falhas++ }
if (-not (Get-ScheduledTask -TaskName '$nT' -ErrorAction SilentlyContinue)) { `$falhas++ }
"@
}
$linhasE += 'exit $falhas'
$energiaScript = $linhasE -join "`r`n"
$energiaHash = [BitConverter]::ToString([Security.Cryptography.SHA1]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($energiaScript))) -replace '-', ''
$marcaE = if (Test-Path $energiaMarcaT) { ([IO.File]::ReadAllText($energiaMarcaT)).Trim() } else { '' }
if ($marcaE -eq $energiaHash) { Ok "Modos de energia prontos (Economico, Equilibrado, Desempenho)" }
else {
  # O comando nao cabe na linha de comandos do pedido de administrador (limite do Windows): vai por um ficheiro, conferido pelo seu hash
  $fE = Join-Path $env:TEMP ('ia-energia-' + [Guid]::NewGuid().ToString('N') + '.ps1')
  Escrever-Utf8 $fE $energiaScript
  $hE = (Get-FileHash -LiteralPath $fE -Algorithm SHA256).Hash
  $cmdE = "`$c = [IO.File]::ReadAllBytes('$($fE -replace "'", "''")'); `$h = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash(`$c)) -replace '-', ''; if (`$h -ne '$hE') { exit 9 }; & ([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString(`$c).TrimStart([char]0xFEFF)))"
  if (Executar-Admin $cmdE) {
    Escrever-Utf8 $energiaMarcaT $energiaHash
    Ok "Modos de energia prontos (Economico, Equilibrado, Desempenho): muda-os na app ou pede no chat"
  } else { Aviso "Os modos de energia ficaram por ligar (permissao de administrador recusada ou sem ninguem no portatil). Corre o instalador no portatil e aceita o pedido." }
  Remove-Item -LiteralPath $fE -Force -ErrorAction SilentlyContinue
}

# Servicos que ficaram a correr na sessao 0 (o Windows nao deixou para-los no inicio): fecha-os agora, para arrancarem
# na tua sessao com o codigo novo (e para o "Desligar tudo" do Painel os conseguir fechar)
$sessao0 = @(foreach ($pt in 8080, 8188, 8765, 8081, 11434) { Get-NetTCPConnection -LocalPort $pt -State Listen -ErrorAction SilentlyContinue | Where-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).SessionId -eq 0 } })
if ($sessao0) {
  if (Libertar-Sessao0) { Ok "Servicos antigos da sessao de arranque fechados (voltam a arrancar ja na tua sessao)" }
  else { Aviso "Ha servicos a correr na sessao de arranque que o Windows nao deixa fechar; reinicia o PC se algo ficar com a versao antiga." }
}
if ($tampaFechada) {
  powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 | Out-Null
  powercfg /setactive SCHEME_CURRENT | Out-Null
  Ok "Com a tampa fechada (a corrente) continua a funcionar"
}

# ---------------------------------------------------------------
Titulo "Arrancar tudo e configurar o Open WebUI"
Remove-Item -LiteralPath $script:bloqueio -Force -ErrorAction SilentlyContinue   # fim do bloqueio: a bandeja volta a vigiar os servicos
$jaCorre = $false
try { Invoke-RestMethod 'http://127.0.0.1:8080/health' -TimeoutSec 3 | Out-Null; $jaCorre = $true } catch { }
if (-not $jaCorre) {
  Start-Process -FilePath $launcher -ArgumentList '/semjanela' -WindowStyle Hidden
  Write-Host "  A arrancar o Open WebUI (a primeira vez pode demorar varios minutos)..."
}
# A bandeja (icones junto ao relogio) arranca sempre no fim, mesmo que o Open WebUI ja estivesse ligado
# (antes so arrancava nesse caso e, numa atualizacao, os icones desapareciam ate reiniciar o Windows)
$bandejaPs1 = Join-Path $webDir 'Bandeja-IA.ps1'
$bandejaJa = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Bandeja-IA.ps1*' }
if ((Test-Path $bandejaPs1) -and -not $bandejaJa) {
  Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$bandejaPs1`"" -WindowStyle Hidden
  Ok "Bandeja de servicos iniciada (icones junto ao relogio)"
} elseif ($bandejaJa) { Ok "Bandeja de servicos a correr (icones junto ao relogio)" }
$owOk = $false
$logWeb = Join-Path $regDir 'openwebui.log'
$inicio = Get-Date
$ultimaLinha = ''
while (((Get-Date) - $inicio).TotalMinutes -lt 15) {
  try { Invoke-RestMethod 'http://127.0.0.1:8080/health' -TimeoutSec 3 | Out-Null; $owOk = $true; break } catch { }
  Start-Sleep -Seconds 5
  $seg = [int]((Get-Date) - $inicio).TotalSeconds
  $l = ''
  if (Test-Path $logWeb) { $l = (Get-Content $logWeb -Tail 6 -Encoding UTF8 -ErrorAction SilentlyContinue | Where-Object { $_.Trim() } | Select-Object -Last 1) }
  if ($l -and $l -ne $ultimaLinha) { $ultimaLinha = $l; Write-Host ("  [{0,4}s] {1}" -f $seg, ($l.Substring(0, [Math]::Min(150, $l.Length)))) -ForegroundColor DarkGray }
  elseif ($seg % 30 -lt 5) { Write-Host ("  [{0,4}s] ainda a arrancar..." -f $seg) -ForegroundColor DarkGray }
  if ($l -match 'parou \(codigo') { break }
}
$apiKey = ''
# As chaves testam-se em /users/user/settings: o /auths/ so aceita sessoes com palavra-passe ("A human session is required") e
# recusava chaves boas, deixando o chat inteiro por configurar (o filtro dos ficheiros ficava na versao antiga).
# Chaves API guardadas neste portatil (cifradas com DPAPI, so esta conta do Windows)
function Ler-ChavesGuardadas {
  $l = @()
  try {
    Add-Type -AssemblyName System.Security
    $dat = Join-Path $webDir 'chave-api.dat'
    if (Test-Path $dat) { $l += [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String((Get-Content $dat -Raw).Trim()), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)) }
  } catch { }
  try {
    $dj = Get-Content (Join-Path $webDir 'dados-ia-local.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
    if ($dj.api_key_dpapi) { $ss = ConvertTo-SecureString $dj.api_key_dpapi -ErrorAction Stop; $l += [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($ss)) }
  } catch { }
  # A da ligacao do telemovel (nao depende do DPAPI: serve quando a instalacao corre sem sessao aberta)
  try { $l += [string](Get-Content (Join-Path $conDir 'ligacao.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json).key } catch { }
  # Chave colada a mao (chave-api.txt): passa a ficar cifrada e o ficheiro de texto e apagado
  try {
    $txtK = Join-Path $webDir 'chave-api.txt'
    if (Test-Path $txtK) {
      $kt = (Get-Content $txtK -Raw).Trim()
      if ($kt -match '^sk-[A-Za-z0-9_-]{16,}$') {
        $l = @($kt) + $l
        $cifra = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($kt), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        [IO.File]::WriteAllText((Join-Path $webDir 'chave-api.dat'), [Convert]::ToBase64String($cifra))
        Remove-Item $txtK -Force
      }
    }
  } catch { }
  return @($l | Where-Object { $_ -and ([string]$_ -match '^sk-[A-Za-z0-9_-]{16,}$') })
}
if (-not $owOk) {
  Aviso "O Open WebUI nao arrancou. Ultimas linhas do registo ($logWeb):"
  if (Test-Path $logWeb) { Get-Content $logWeb -Tail 30 -Encoding UTF8 | ForEach-Object { Write-Host "    $_" -ForegroundColor Yellow } }
  Aviso "Corre 'Diagnostico IA Local' no ambiente de trabalho e envia o zip ao Claude."
} else {
  Ok "Open WebUI a correr"
  $tokenOw = $null
  # Sem palavra-passe legivel (instalacao pedida pelo telemovel sem sessao do Windows aberta: o DPAPI nao decifra nada) nem se tenta
  if ($owPass) {
    $corpo = @{ name = $owNome; email = $owEmail; password = $owPass } | ConvertTo-Json
    try {
      $r = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/signup' -Method Post -ContentType 'application/json' -Body $corpo
      $tokenOw = $r.token
      if ($tokenOw) { Ok "Conta de administrador criada ($owEmail)" }
    } catch {
      try {
        $r = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/signin' -Method Post -ContentType 'application/json' `
          -Body (@{ email = $owEmail; password = $owPass } | ConvertTo-Json)
        $tokenOw = $r.token
        if ($tokenOw) { Ok "Sessao iniciada ($owEmail)" }
      } catch { Write-Host "  A palavra-passe guardada nao serve; a usar a chave API do instalador" -ForegroundColor DarkGray }
    }
  }
  if (-not $tokenOw) {
    # Verificacao em dois passos, palavra-passe mudada ou perdida: usa a chave API guardada neste portatil. Antes isto so se
    # fazia com a verificacao em dois passos; se a entrada desse erro, o chat ficava por atualizar em todas as instalacoes
    foreach ($g in @(Ler-ChavesGuardadas)) {
      try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/users/user/settings' -Headers @{ Authorization = "Bearer $g" } -TimeoutSec 15 | Out-Null; $tokenOw = $g; break } catch { }
    }
    if (-not $tokenOw) {
      # Sem chave guardada: o instalador cria uma chave API nova diretamente na base de dados do chat (as chaves que
      # ja existem, como a da app do telemovel, continuam a valer). Fica guardada cifrada para as proximas vezes.
      try {
        $pyChave = Join-Path $webDir 'criar_chave_api.py'
        if (-not (Descarregar "$repoRaw/criar_chave_api.py" $pyChave)) { Copy-Item (Join-Path $aqui 'criar_chave_api.py') $pyChave -Force }
        # Erros visiveis (antes iam para o lado): ficam no registo do instalador para o diagnostico
        $saidaChave = & $pyWeb $pyChave (Join-Path $webDir 'data\webui.db') $owEmail 2>&1
        $kNova = ([string]($saidaChave | Where-Object { $_ -match '^sk-' } | Select-Object -Last 1)).Trim()
        if (-not $kNova) { Aviso ("Nao consegui criar a chave API diretamente no chat: " + (($saidaChave | Select-Object -Last 2) -join ' | ')) }
        if ($kNova -match '^sk-[A-Za-z0-9_-]{16,}$') {
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/users/user/settings' -Headers @{ Authorization = "Bearer $kNova" } -TimeoutSec 15 | Out-Null
          $tokenOw = $kNova
        }
      } catch { Aviso ("Chave API do instalador: " + $_.Exception.Message) }
    }
    if ($tokenOw) { Ok "Sessao iniciada com a chave API do instalador" }
    else { Aviso "Nao consegui entrar no chat e nao ha chave API guardada que funcione: a configuracao do chat fica como estava. Para resolver: no chat web, Definicoes > Conta > Chaves API > criar, e cola a chave no ficheiro 'chave-api.txt' na pasta open-webui; depois corre o instalador outra vez." }
  }
  if ($tokenOw) {
    $h = @{ Authorization = "Bearer $tokenOw" }
    # O Open WebUI 0.14 devolve a chave existente MASCARADA ("sk-" + reticencias + 4 letras): nao serve para nada e estragava a
    # chave da app (erro "Unexpected char 0xe2 in Authorization value"). So aceita chaves completas; senao reaproveita a ultima
    # chave boa guardada neste portatil (se ainda funcionar) ou cria uma nova.
    function Chave-Boa($k) { return ($k -and ([string]$k -match '^sk-[A-Za-z0-9_-]{16,}$')) }
    function Chave-Funciona($k) { try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/users/user/settings' -Headers @{ Authorization = "Bearer $k" } -TimeoutSec 15 | Out-Null; return $true } catch { return $false } }
    try { $apiKey = [string](Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/api_key' -Headers $h).api_key } catch { $apiKey = '' }
    if (-not (Chave-Boa $apiKey)) {
      $apiKey = ''
      # A chave com que o instalador entrou serve; criar outra pela API anulava a que a app do telemovel usa
      $guardadas = @($tokenOw) + @(Ler-ChavesGuardadas)
      foreach ($g in $guardadas) { if ((Chave-Boa $g) -and (Chave-Funciona $g)) { $apiKey = $g; break } }
      if (-not $apiKey) {
        try { $apiKey = [string](Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/api_key' -Method Post -Headers $h).api_key } catch { }
        if (Chave-Boa $apiKey) { Ok "Chave API nova criada (a anterior nao se podia ler): volta a ler o QR no telemovel" }
        else { $apiKey = '' }
      }
    }
    if ($apiKey -and ([string]$apiKey -match '^[\x21-\x7e]{16,}$')) {
      # Copia cifrada (DPAPI, so este utilizador) para o teste automatico 'Testar IA Local'
      try {
        Add-Type -AssemblyName System.Security
        $cifra = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes([string]$apiKey), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        [IO.File]::WriteAllText((Join-Path $webDir 'chave-api.dat'), [Convert]::ToBase64String($cifra))
      } catch { }
    }
    if ($apiKey) { Ok "Chave API criada" } else { Aviso "Nao consegui criar a chave API (cria-a em Definicoes > Conta > Chaves API)." }

    # Ligar os conectores ao Open WebUI do PC (para os usar tambem no browser)
    if ($okConectores -and $tokenConectores) {
      try {
        $atual = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/tool_servers' -Headers $h
        $lista = @()
        if ($atual.TOOL_SERVER_CONNECTIONS) { $lista = @($atual.TOOL_SERVER_CONNECTIONS | Where-Object { $_.info.id -ne 'conectores_rui' }) }
        $lista += [ordered]@{
          type = 'mcp'; url = 'http://localhost:8765/mcp?cliente=web'; path = ''
          auth_type = 'bearer'; key = $tokenConectores
          config = @{ enable = $true }
          info = @{ id = 'conectores_rui'; name = 'Conectores do Rui'; description = 'Tesla, casa, GitHub e ficheiros do PC' }
        }
        $body = @{ TOOL_SERVER_CONNECTIONS = $lista } | ConvertTo-Json -Depth 8
        Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/tool_servers' -Method Post -Headers $h -ContentType 'application/json' -Body $body | Out-Null
        Ok "Conectores ligados ao Open WebUI do PC"
      } catch {
        Aviso "Nao consegui ligar os conectores ao Open WebUI do PC automaticamente (a app do telemovel nao precisa disto)."
      }
    }

    # Registo de contas novas fechado: o chat esta aberto a internet pelo Tailscale Funnel e, com o registo aberto,
    # qualquer pessoa podia criar uma conta (ficava pendente, mas enchia a lista). A tua conta ja existe nesta fase.
    try {
      $ac = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/admin/config' -Headers $h
      if ($true) {
        $ac.ENABLE_SIGNUP = $false
        $ac.ENABLE_MEMORIES = $true
        # Campos obrigatorios que o Open WebUI pode nao devolver se nunca foram mudados: so se acrescentam os que faltam
        $padrao = [ordered]@{ SHOW_ADMIN_DETAILS = $true; WEBUI_URL = ''; ENABLE_API_KEYS = $true; ENABLE_API_KEYS_ENDPOINT_RESTRICTIONS = $false
          API_KEYS_ALLOWED_ENDPOINTS = ''; DEFAULT_USER_ROLE = 'pending'; DEFAULT_GROUP_ID = ''; JWT_EXPIRES_IN = '4w'; ENABLE_COMMUNITY_SHARING = $false
          ENABLE_MESSAGE_RATING = $true; ENABLE_FOLDERS = $true; ENABLE_AUTOMATIONS = $false; ENABLE_CHANNELS = $false; ENABLE_CALENDAR = $false
          ENABLE_MEMORIES = $true; ENABLE_MEMORY_SYSTEM_CONTEXT = $true; ENABLE_NOTES = $true; ENABLE_USER_WEBHOOKS = $false; ENABLE_USER_STATUS = $true }
        foreach ($pk in $padrao.Keys) { if ($ac.PSObject.Properties.Name -notcontains $pk) { $ac | Add-Member -NotePropertyName $pk -NotePropertyValue $padrao[$pk] } }
        if ($ac.PSObject.Properties.Name -contains 'DEFAULT_USER_ROLE') { $ac.DEFAULT_USER_ROLE = 'pending' }
        # A verificacao em dois passos so muda no fim (precisa da sessao com palavra-passe); aqui fica como esta.
        # Com a chave API o Open WebUI recusa gravar esta configuracao (inclui os campos da verificacao): fica como estava.
        if (-not ([string]$h.Authorization).StartsWith('Bearer sk-')) {
          foreach ($mk in 'ENABLE_MFA', 'MFA_ALLOW_OAUTH_BYPASS', 'MFA_ALLOW_TRUSTED_HEADER_BYPASS') { if ($ac.PSObject.Properties.Name -contains $mk) { $ac.PSObject.Properties.Remove($mk) } }
          $corpoA = $ac | ConvertTo-Json -Depth 8
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/admin/config' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoA)) | Out-Null
        }
      }
      Ok "Chat fechado a contas novas (so entra a tua conta; tambem pelo endereco publico)"
    } catch { Aviso "Nao consegui configurar as contas do chat: $($_.Exception.Message)" }

    # Voz do chat web: ditado com o Whisper do portatil e leitura com a voz Piper (antes usava o reconhecimento do browser)
    if ($okConectores) {
      try {
        $tokV = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token
        $au = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/audio/config' -Headers $h
        $stt = $au.stt; $tts = $au.tts
        $padS = [ordered]@{ OPENAI_API_BASE_URL = ''; OPENAI_API_KEY = ''; ENGINE = ''; MODEL = ''; WHISPER_MODEL = ''; DEEPGRAM_API_KEY = ''; AZURE_API_KEY = ''
                            AZURE_REGION = ''; AZURE_LOCALES = ''; AZURE_BASE_URL = ''; AZURE_MAX_SPEAKERS = ''; MISTRAL_API_KEY = ''; MISTRAL_API_BASE_URL = ''; MISTRAL_USE_CHAT_COMPLETIONS = $false }
        $padT = [ordered]@{ OPENAI_API_BASE_URL = ''; OPENAI_API_KEY = ''; API_KEY = ''; ENGINE = ''; MODEL = ''; VOICE = ''; SPLIT_ON = 'punctuation'; AZURE_SPEECH_REGION = ''
                            AZURE_SPEECH_BASE_URL = ''; AZURE_SPEECH_OUTPUT_FORMAT = ''; MISTRAL_API_KEY = ''; MISTRAL_API_BASE_URL = '' }
        if (-not $stt) { $stt = New-Object PSObject }; if (-not $tts) { $tts = New-Object PSObject }
        foreach ($pk in $padS.Keys) { if ($stt.PSObject.Properties.Name -notcontains $pk -or $null -eq $stt.$pk) { $stt | Add-Member -Force -NotePropertyName $pk -NotePropertyValue $padS[$pk] } }
        foreach ($pk in $padT.Keys) { if ($tts.PSObject.Properties.Name -notcontains $pk -or $null -eq $tts.$pk) { $tts | Add-Member -Force -NotePropertyName $pk -NotePropertyValue $padT[$pk] } }
        if ($querWhisper) { $stt.ENGINE = 'openai'; $stt.OPENAI_API_BASE_URL = 'http://127.0.0.1:8765/v1'; $stt.OPENAI_API_KEY = $tokV; $stt.MODEL = 'whisper-1' }
        $tts.ENGINE = 'openai'; $tts.OPENAI_API_BASE_URL = 'http://127.0.0.1:8765/v1'; $tts.OPENAI_API_KEY = $tokV; $tts.MODEL = 'tts-1'; $tts.VOICE = 'pt-PT'
        $corpoAu = @{ stt = $stt; tts = $tts } | ConvertTo-Json -Depth 6
        Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/audio/config/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoAu)) | Out-Null
        Ok ("Voz do chat web: " + $(if ($querWhisper) { "ditado pelo Whisper e " } else { "" }) + "leitura com a voz portuguesa do portatil")
      } catch { Aviso "Nao consegui ligar a voz do portatil ao chat web: $($_.Exception.Message)" }
    }

    # Memoria pessoal: o chat lembra-se de preferencias entre conversas (Definicoes > Personalizacao > Memoria)
    try {
      $mem = @(Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/memories/' -Headers $h)
      if (-not ($mem | Where-Object { $_.content -match 'portugu' })) {
        $cm = @{ content = 'Escrevo em portugues de Portugal (pt-PT): responde sempre em portugues de Portugal, nunca do Brasil.' } | ConvertTo-Json
        Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/memories/add' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($cm)) | Out-Null
      }
      Ok "Memoria pessoal do chat ligada (diz 'lembra-te que...' numa conversa para guardar algo)"
    } catch { Aviso "Nao consegui ligar a memoria pessoal do chat: $($_.Exception.Message)" }

    # Tarefas automaticas: etiquetas, autocompletar e pesquisas desligadas; as sugestoes de melhoria no fim de cada resposta ficam ligadas (pedido do Rui). O motor so atende um pedido
    # de cada vez: cada uma destas tarefas atrasava a mensagem seguinte e tirava a conversa da memoria do motor.
    $modTarefas = if ($script:LlamaCfg) { 'qwen4-q4' } else { $null }
    $feitoSM = $false
    try {
      $sm = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/system_model/config' -Headers $h
      foreach ($k in 'ENABLE_TAGS_GENERATION', 'ENABLE_AUTOCOMPLETE_GENERATION', 'ENABLE_SEARCH_QUERY_GENERATION', 'ENABLE_RETRIEVAL_QUERY_GENERATION') {
        if ($sm.PSObject.Properties.Name -contains $k) { $sm.$k = $false }
      }
      if ($sm.PSObject.Properties.Name -contains 'ENABLE_FOLLOW_UP_GENERATION') { $sm.ENABLE_FOLLOW_UP_GENERATION = $true }
      if ($sm.PSObject.Properties.Name -contains 'FOLLOW_UP_GENERATION_PROMPT_TEMPLATE') {
        $sm.FOLLOW_UP_GENERATION_PROMPT_TEMPLATE = @'
Sugere 3 melhorias concretas ao que o assistente acabou de fazer ou responder nesta conversa, da mais util para a menos util.
- Escreve em portugues de Portugal, como se fosse o utilizador a pedir, a comecar por um verbo: "Adiciona...", "Melhora...", "Corrige...", "Muda...".
- Se foi criado um jogo, uma pagina, um documento ou codigo, sugere funcionalidades, correcoes ou melhorias visuais que ainda nao existem. Se foi so uma pergunta, sugere como aprofundar a resposta.
- Cada sugestao tem no maximo 14 palavras. Nao repitas o que ja esta feito nem inventes factos sobre o utilizador.
Responde so com JSON, sem mais texto: { "follow_ups": ["sugestao 1", "sugestao 2", "sugestao 3"] }

<chat_history>
{{MESSAGES:END:4|middletruncate:1500}}
</chat_history>
'@
      }
      if ($modTarefas) {
        foreach ($k in 'SYSTEM_MODEL', 'SYSTEM_MODEL_EXTERNAL', 'FOLLOW_UP_GENERATION_MODEL') { if ($sm.PSObject.Properties.Name -contains $k) { $sm.$k = $modTarefas } }
        $pr = @{ reasoning_effort = 'none'; custom_params = @{ chat_template_kwargs = @{ enable_thinking = $false } } }
        if ($sm.PSObject.Properties.Name -contains 'SYSTEM_MODEL_PARAMS') { $sm.SYSTEM_MODEL_PARAMS = $pr } else { $sm | Add-Member -NotePropertyName SYSTEM_MODEL_PARAMS -NotePropertyValue $pr }
      }
      $corpoS = $sm | ConvertTo-Json -Depth 8
      Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/system_model/config/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoS)) | Out-Null
      $feitoSM = $true
      Ok "Sugestoes de melhoria no fim das respostas ligadas; etiquetas e autocompletar desligados"
    } catch { }
    if (-not $feitoSM) { try {
      $tc = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/tasks/config' -Headers $h
      foreach ($k in 'ENABLE_TAGS_GENERATION', 'ENABLE_AUTOCOMPLETE_GENERATION', 'ENABLE_SEARCH_QUERY_GENERATION', 'ENABLE_RETRIEVAL_QUERY_GENERATION') {
        if ($tc.PSObject.Properties.Name -contains $k) { $tc.$k = $false }
      }
      if ($tc.PSObject.Properties.Name -contains 'ENABLE_FOLLOW_UP_GENERATION') { $tc.ENABLE_FOLLOW_UP_GENERATION = $true }
      $corpoT = $tc | ConvertTo-Json -Depth 6
      $feitoT = $false
      foreach ($urlT in 'http://127.0.0.1:8080/api/v1/tasks/config/update', 'http://127.0.0.1:8080/api/v1/tasks/config') {
        foreach ($metT in 'Post', 'Put') {
          if ($feitoT) { break }
          try { Invoke-RestMethod $urlT -Method $metT -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoT)) | Out-Null; $feitoT = $true } catch { }
        }
      }
      if (-not $feitoT) { throw 'sem endpoint' }
      Ok "Tarefas automaticas do chat desligadas (etiquetas, autocompletar); sugestoes de melhoria ligadas"
    } catch { Aviso "Nao consegui configurar as tarefas automaticas pela API (ficam como estao no Open WebUI)." } }

    # Anexos (PDF, Word, fotos): o Open WebUI processa-os com um modelo de embeddings. O predefinido descarrega-se da internet e
    # pode ficar preso ("a carregar" sem fim); usa o nomic-embed-text que ja esta no Ollama.
    if ($okEmbed) {
      try {
        # Esta versao do Open WebUI pede os nomes em maiusculas (RAG_EMBEDDING_ENGINE...); as versoes antigas pedem os minusculos: tenta os dois
        $corpoE = @{ RAG_EMBEDDING_ENGINE = 'ollama'; RAG_EMBEDDING_MODEL = 'nomic-embed-text'; RAG_OLLAMA_BASE_URL = 'http://127.0.0.1:11434'; RAG_OLLAMA_API_KEY = ''
                     embedding_engine = 'ollama'; embedding_model = 'nomic-embed-text'; ollama_config = @{ key = ''; url = 'http://127.0.0.1:11434' } } | ConvertTo-Json -Depth 4
        try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/retrieval/embedding/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoE)) -TimeoutSec 60 | Out-Null }
        catch {
          $corpoE2 = @{ embedding_engine = 'ollama'; embedding_model = 'nomic-embed-text'; ollama_config = @{ key = ''; url = 'http://127.0.0.1:11434' } } | ConvertTo-Json -Depth 4
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/retrieval/embedding/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoE2)) -TimeoutSec 60 | Out-Null
        }
        Ok "Anexos: embeddings locais (nomic-embed-text) configurados"
      } catch { Aviso "Nao consegui configurar os embeddings dos anexos automaticamente." }
    }

    # Qwen4 comprimido (llama.cpp): arranca o servidor (da mesma forma que os outros servicos), espera que carregue o modelo
    if ($script:LlamaCfg -and $script:LlamaLauncher) {
      # Pronto = responde e (no Basalt) ja carregou o modelo ("loaded": true no /health)
      function Pronto-8081 {
        try {
          $rh = Invoke-WebRequest 'http://127.0.0.1:8081/health' -UseBasicParsing -TimeoutSec 4
          if ($rh.StatusCode -ne 200) { return $false }
          try { $jh = $rh.Content | ConvertFrom-Json; if ($jh.PSObject.Properties['loaded'] -and -not $jh.loaded) { return $false } } catch { }
          return $true
        } catch { return $false }
      }
      $motorNome = if ($script:BasaltCfg) { 'basalt' } else { 'llama-server' }
      # Basalt: se a porta 8081 estiver com o llama.cpp antigo, para-o (o Basalt usa a mesma porta)
      if ($script:BasaltCfg) {
        foreach ($c in @(Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue)) {
          $pr = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
          if ($pr -and $pr.ProcessName -match 'llama') { Stop-Process -Id $pr.Id -Force -ErrorAction SilentlyContinue }
        }
        Start-Sleep -Seconds 2
      }
      $prontoL = Pronto-8081
      if (-not $prontoL) {
        Write-Host "  A arrancar o Qwen4 ($(if ($script:BasaltCfg) { 'motor Basalt' } else { 'llama.cpp' }); pode demorar 1-6 minutos a carregar)..."
        Start-Process wscript -ArgumentList '//B', "`"$oculto`"", "`"$($script:LlamaLauncher)`"" -WindowStyle Hidden
        $limite = if ($script:BasaltCfg) { 90 } else { 50 }
        for ($i = 0; $i -lt $limite -and -not $prontoL; $i++) {
          Start-Sleep 5
          $prontoL = Pronto-8081
          $vivo = [bool](Get-Process -Name $motorNome -ErrorAction SilentlyContinue)
          # O lancador do Basalt repete sozinho e muda de configuracao se for preciso: enquanto estiver aberto nao se mexe
          if (-not $vivo -and $script:BasaltCfg) { $vivo = [bool](Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Iniciar-Basalt.ps1*' }) }
          if ($prontoL -or $vivo -or $i -lt 6) { continue }
          # O servidor fechou-se: Basalt 64k -> Basalt 32k -> llama.cpp; llama.cpp otimizado -> llama.cpp seguro
          if ($script:BasaltCfg -and $script:BasaltLauncher32k) {
            Aviso "O Basalt nao arrancou com 64k de contexto; a tentar com 32k (a configuracao recomendada para 8 GB)."
            Copy-Item -LiteralPath $script:BasaltLauncher32k -Destination $script:LlamaLauncher -Force
            $script:BasaltLauncher32k = $null; $i = 0
          } elseif ($script:BasaltCfg) {
            $logB = Join-Path $regDir 'qwen4-llamacpp.log'
            Aviso "O motor Basalt nao arrancou nesta maquina. Ultimas linhas do registo:"
            if (Test-Path $logB) { Get-Content $logB -Tail 6 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }; Copy-Item $logB (Join-Path $regDir 'basalt-falhou.log') -Force }
            if ($script:LlamaReserva -and (Test-Path $script:LlamaReserva)) {
              Aviso "A voltar ao llama.cpp (o Qwen4 continua disponivel, como antes)."
              Copy-Item -LiteralPath $script:LlamaReserva -Destination $script:LlamaLauncher -Force
              $script:BasaltCfg = $null; $motorNome = 'llama-server'; $i = 0
            } else { break }
          } elseif ($script:LlamaLauncherSeguro) {
            Aviso "O Qwen4 nao arrancou com as otimizacoes novas; a usar a configuracao anterior (segura)."
            Copy-Item -LiteralPath $script:LlamaLauncherSeguro -Destination $script:LlamaLauncher -Force
            $script:LlamaLauncherSeguro = $null
          } else { break }
          Start-Process wscript -ArgumentList '//B', "`"$oculto`"", "`"$($script:LlamaLauncher)`"" -WindowStyle Hidden
        }
      }
      if ($prontoL) {
        Ok "Qwen4 ($($script:LlamaCfg.alias)) a responder na porta 8081"
        # Pedido de aquecimento: a primeira resposta real nao paga o arranque dos kernels e da cache
        try {
          $aq = @{ model = $script:LlamaCfg.alias; messages = @(@{ role = 'user'; content = 'Diz apenas: ok' }); max_tokens = 4; stream = $false } | ConvertTo-Json -Depth 4
          $tq = [Diagnostics.Stopwatch]::StartNew()
          Invoke-RestMethod 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body $aq -TimeoutSec 180 | Out-Null
          Ok "Qwen4 ($(if ($script:BasaltCfg) { 'Basalt' } else { 'llama.cpp' })) aquecido"
          # Velocidade real (para comparar motores): uma resposta de ~300 tokens
          $vq = @{ model = $script:LlamaCfg.alias; messages = @(@{ role = 'user'; content = 'Escreve uma lista numerada de 25 cidades portuguesas, uma por linha, com uma frase curta sobre cada uma.' }); max_tokens = 400; stream = $false; reasoning_effort = 'none'; chat_template_kwargs = @{ enable_thinking = $false } } | ConvertTo-Json -Depth 4
          $tq.Restart()
          $rq = Invoke-RestMethod 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body $vq -TimeoutSec 300
          $sq = $tq.Elapsed.TotalSeconds
          $ntok = [int]$rq.usage.completion_tokens
          if ($ntok -gt 0 -and $sq -gt 0) {
            $vel = [Math]::Round($ntok / $sq, 1)
            Ok "Velocidade do Qwen4 ($(if ($script:BasaltCfg) { 'Basalt' } else { 'llama.cpp' })): $vel tokens/s ($ntok tokens em $([Math]::Round($sq, 1)) s, contando a leitura do pedido)"
            Add-Content (Join-Path $regDir 'velocidade-qwen4.log') ("{0} {1} {2} tok/s" -f (Get-Date -Format s), $(if ($script:BasaltCfg) { 'basalt' } else { 'llama.cpp' }), $vel)
          }
        } catch { }
        # O Basalt ja respondeu: os ficheiros do Qwen4 de reserva (instalacoes ate a 1.186) nao servem para mais nada
        $modRes = Join-Path $HOME 'IA-Local-llamacpp\modelos-q4'
        if ($script:SoBasalt -and $script:BasaltCfg -and (Resp 'removerModelos' $false) -and (Test-Path -LiteralPath $modRes)) {
          try {
            $tamR = (Get-ChildItem -LiteralPath $modRes -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
            Remove-Item -LiteralPath $modRes -Recurse -Force -ErrorAction Stop
            Ok ("Qwen4 de reserva apagado: {0:N1} GB libertados" -f ($tamR / 1GB))
          } catch { Aviso "Nao consegui apagar $modRes : $($_.Exception.Message)" }
        }
        if ($script:BasaltCfg -and $script:BasaltCfg.medirPrev) { try { Afinar-Previsao } catch { Aviso "Nao consegui comparar as previsoes do Basalt: $($_.Exception.Message)" } }
      }
      else {
        $logL = Join-Path $regDir 'qwen4-llamacpp.log'
        Aviso "O servidor do Qwen4 comprimido nao arrancou. Ultimas linhas do registo:"
        if (Test-Path $logL) { Get-Content $logL -Tail 6 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray } }
      }
    }
    # Qwen4 comprimido (llama.cpp): liga o servidor local ao Open WebUI. As variaveis de ambiente so valem na primeira
    # execucao do Open WebUI (depois fica a configuracao guardada), por isso cria-se a ligacao pela API.
    if ($script:LlamaCfg) {
      try {
        $cfgO = Invoke-RestMethod 'http://127.0.0.1:8080/openai/config' -Headers $h
        $urlsO = @($cfgO.OPENAI_API_BASE_URLS | Where-Object { $_ }); $chavesO = @(); $confsO = @{}
        $alvo = 'http://127.0.0.1:8081/v1'
        # reconstroi as listas sem entradas vazias e sem duplicar a nossa
        $i = 0
        foreach ($u in @($cfgO.OPENAI_API_BASE_URLS)) {
          if ($u -and $u -ne $alvo -and $u -ne 'http://localhost:8081/v1') {
            $chavesO += [string]@($cfgO.OPENAI_API_KEYS)[$i]
            $confsO["$($chavesO.Count - 1)"] = @{ enable = $true }
          } elseif (-not $u) { } 
          $i++
        }
        $urlsO = @(@($cfgO.OPENAI_API_BASE_URLS) | Where-Object { $_ -and $_ -ne $alvo -and $_ -ne 'http://localhost:8081/v1' })
        $urlsO += $alvo; $chavesO += 'sem-chave'
        $confsO["$($urlsO.Count - 1)"] = @{ enable = $true; connection_type = 'local'; prefix_id = ''; tags = @(); model_ids = @(); auth_type = 'bearer' }
        $corpoO = @{ ENABLE_OPENAI_API = $true; OPENAI_API_BASE_URLS = $urlsO; OPENAI_API_KEYS = $chavesO; OPENAI_API_CONFIGS = $confsO } | ConvertTo-Json -Depth 6
        Invoke-RestMethod 'http://127.0.0.1:8080/openai/config/update' -Method Post -Headers $h -ContentType 'application/json' -Body $corpoO | Out-Null
        $visto = $false
        for ($t = 0; $t -lt 4 -and -not $visto; $t++) {
          try { $visto = (@((Invoke-RestMethod 'http://127.0.0.1:8080/api/models?refresh=true' -Headers $h).data | Where-Object { $_.id -eq $script:LlamaCfg.alias }).Count -gt 0) } catch { }
          if (-not $visto) { Start-Sleep 5 }
        }
        if ($visto) {
          Ok "Qwen4 (llama.cpp) ligado ao Open WebUI (modelo '$($script:LlamaCfg.alias)' no seletor)"
          # O outro Qwen4 do llama.cpp, se existia, sai do seletor
          $outro = if ($script:LlamaCfg.alias -eq 'qwen4-q4') { 'qwen4-gsq' } else { 'qwen4-q4' }
          try { Invoke-RestMethod "http://127.0.0.1:8080/api/v1/models/model/delete?id=$outro" -Method Delete -Headers $h | Out-Null } catch { }
          # Sem as ferramentas internas do Open WebUI (skills, memorias, bases de conhecimento...): o modelo perdia tempo a usa-las
          # e cada uma soma tokens ao pedido. Ficam so as ferramentas dos conectores.
          try {
            $semInternas = @{ time = $false; memory = $false; chat = $false; notes = $false; knowledge = $false; channels = $false; web_search = $false; image_generation = $false; code_interpreter = $false; skills = $false; tasks = $false }
            $mq = @{ id = $script:LlamaCfg.alias; base_model_id = $null; name = $script:LlamaCfg.alias; params = @{}; is_active = $true
                     meta = @{ description = $(if ($script:LlamaCfg.q4) { 'Qwen4 4 bits (llama.cpp, rapido)' } else { 'Qwen4 comprimido (llama.cpp)' }); builtinTools = $semInternas; capabilities = @{ builtin_tools = $false } } } | ConvertTo-Json -Depth 6
            $corpoQ = [Text.Encoding]::UTF8.GetBytes($mq)
            try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/models/create' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body $corpoQ | Out-Null }
            catch { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/models/model/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body $corpoQ | Out-Null }
            Ok "Qwen4 (llama.cpp): ferramentas internas do Open WebUI desligadas (so os conectores)"
          } catch { Aviso "Nao consegui desligar as ferramentas internas do Open WebUI no $($script:LlamaCfg.alias): $($_.Exception.Message). Faz em Administracao > Modelos > $($script:LlamaCfg.alias) > Ferramentas internas." }
        }
        else { Aviso "Ligacao criada, mas o Open WebUI ainda nao lista o '$($script:LlamaCfg.alias)' (o servidor pode ainda estar a carregar). Carrega em Ctrl+F5 no chat daqui a 1-2 minutos." }
      } catch {
        Aviso "Nao consegui ligar o Qwen4 comprimido ao Open WebUI: $($_.Exception.Message). Liga-o em Definicoes > Ligacoes: http://127.0.0.1:8081/v1"
      }
    }

    # Sem Qwen4 comprimido instalado: tira a ligacao antiga a porta 8081 (o Open WebUI tentava ligar-se a cada atualizacao da lista de modelos)
    if (-not $script:LlamaCfg -and -not (Test-Path -LiteralPath (Join-Path $HOME 'IA-Local-llamacpp\modelos'))) {
      try {
        $cfgX = Invoke-RestMethod 'http://127.0.0.1:8080/openai/config' -Headers $h
        $paresX = @(); $i = 0
        foreach ($u in @($cfgX.OPENAI_API_BASE_URLS)) { if ($u -and $u -notmatch ':8081') { $paresX += , @($u, [string]@($cfgX.OPENAI_API_KEYS)[$i]) }; $i++ }
        if (@($cfgX.OPENAI_API_BASE_URLS | Where-Object { $_ -match ':8081' }).Count -gt 0) {
          $confsX = @{}; for ($k = 0; $k -lt $paresX.Count; $k++) { $confsX["$k"] = @{ enable = $true } }
          $corpoX = @{ ENABLE_OPENAI_API = ($paresX.Count -gt 0); OPENAI_API_BASE_URLS = @($paresX | ForEach-Object { $_[0] }); OPENAI_API_KEYS = @($paresX | ForEach-Object { $_[1] }); OPENAI_API_CONFIGS = $confsX } | ConvertTo-Json -Depth 6
          Invoke-RestMethod 'http://127.0.0.1:8080/openai/config/update' -Method Post -Headers $h -ContentType 'application/json' -Body $corpoX | Out-Null
          Ok "Ligacao antiga ao Qwen4 comprimido removida do Open WebUI"
        }
      } catch { }
    }

    # Todos os modelos: sem as ferramentas internas do Open WebUI (a "Habilidade lida", memorias, notas... gastavam tempo e tokens em cada pedido).
    # Respeita as configuracoes que ja existam num modelo (so muda as ferramentas internas).
    try {
      $siTodos = @{ time = $false; memory = $false; chat = $false; notes = $false; knowledge = $false; channels = $false; web_search = $false; image_generation = $false; code_interpreter = $false; skills = $false; tasks = $false }
      $todosM = @((Invoke-RestMethod 'http://127.0.0.1:8080/api/models' -Headers $h).data | Where-Object { $_.id -and ($_.id -eq 'ia_local_auto.auto' -or ($_.id -notmatch 'ia_local|IA Local' -and -not $_.pipe)) })
      # O PowerShell do Windows le as respostas do chat como se fossem Latin-1: o "✦" do Automatico voltava trocado por letras estranhas
      # e ficava gravado assim no nome do modelo. Desfaz a troca (mesmo repetida); um nome normal fica como esta
      function Sem-Trocas($t) {
        $t = [string]$t
        for ($v = 0; $v -lt 4; $v++) {
          $ok1 = $true; foreach ($c in $t.ToCharArray()) { if ([int]$c -gt 255) { $ok1 = $false; break } }
          if (-not $ok1) { break }
          try { $d = (New-Object Text.UTF8Encoding($false, $true)).GetString([Text.Encoding]::GetEncoding(28591).GetBytes($t)) } catch { break }
          if ($d -eq $t) { break }
          $t = $d
        }
        return $t
      }
      $nM = 0
      foreach ($mo in $todosM) {
        try {
          $ex = $null
          try { $ex = Invoke-RestMethod ('http://127.0.0.1:8080/api/v1/models/model?id=' + [uri]::EscapeDataString($mo.id)) -Headers $h } catch { }
          if ($ex) { try { $ex = (Sem-Trocas ($ex | ConvertTo-Json -Depth 20 -Compress)) | ConvertFrom-Json } catch { } }
          if ($ex) {
            $metaH = @{}; if ($ex.meta) { $ex.meta.PSObject.Properties | ForEach-Object { $metaH[$_.Name] = $_.Value } }
            $capsH = @{}; if ($metaH.capabilities) { $metaH.capabilities.PSObject.Properties | ForEach-Object { $capsH[$_.Name] = $_.Value } }
            $capsH.builtin_tools = $false; $metaH.capabilities = $capsH; $metaH.builtinTools = $siTodos
            $corpoM = @{ id = $ex.id; base_model_id = $ex.base_model_id; name = (Sem-Trocas $ex.name); params = $ex.params; meta = $metaH; is_active = $true } | ConvertTo-Json -Depth 8
            Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/models/model/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoM)) | Out-Null
          } else {
            $corpoM = @{ id = $mo.id; base_model_id = $null; name = (Sem-Trocas $mo.name); params = @{}; is_active = $true; meta = @{ builtinTools = $siTodos; capabilities = @{ builtin_tools = $false } } } | ConvertTo-Json -Depth 8
            Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/models/create' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoM)) | Out-Null
          }
          $nM++
        } catch { }
      }
      if ($nM -gt 0) { Ok "Ferramentas internas do Open WebUI desligadas em $nM modelos (so ficam os conectores)" }
    } catch { Aviso "Nao consegui desligar as ferramentas internas nos modelos: $($_.Exception.Message)" }

    # Modelos "Imagem (ComfyUI)" e "Video (Wan 2.2)" no seletor do chat
    if (Test-Path $funcMedia) {
      try {
        $codigo = [IO.File]::ReadAllText($funcMedia, [Text.Encoding]::UTF8)
        $fb = @{ id = 'ia_local_media'; name = 'IA Local: Imagens e Videos'; content = $codigo
                 meta = @{ description = 'Gerar imagens e videos com o ComfyUI local' } } | ConvertTo-Json -Depth 5
        $existe = $true
        try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_media' -Headers $h | Out-Null } catch { $existe = $false }
        if ($existe) {
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_media/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fb)) | Out-Null
        } else {
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/create' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fb)) | Out-Null
        }
        $f = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_media' -Headers $h
        if (-not $f.is_active) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_media/toggle' -Method Post -Headers $h | Out-Null }
        Ok "No chat do PC ja tens os modelos 'Imagem (ComfyUI)' e 'Video (Wan 2.2)' no seletor de modelos"
      } catch {
        Aviso "Nao consegui adicionar os modelos de imagem e video ao Open WebUI: $($_.Exception.Message)"
      }
    }

    # Filtro "Ficheiros": a IA grava ficheiros no portatil (aba Ficheiros) em vez de despejar o codigo no chat
    if (Test-Path $funcFich) {
      try {
        $codigoF = [IO.File]::ReadAllText($funcFich, [Text.Encoding]::UTF8)
        $fbF = @{ id = 'ia_local_ficheiros'; name = 'IA Local: Ficheiros'; content = $codigoF
                  meta = @{ description = 'Grava os ficheiros pedidos no portatil em vez de despejar o codigo no chat' } } | ConvertTo-Json -Depth 5
        $existeF = $true
        try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_ficheiros' -Headers $h | Out-Null } catch { $existeF = $false }
        $uF = if ($existeF) { 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_ficheiros/update' } else { 'http://127.0.0.1:8080/api/v1/functions/create' }
        Invoke-RestMethod $uF -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fbF)) | Out-Null
        $fF = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_ficheiros' -Headers $h
        if (-not $fF.is_active) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_ficheiros/toggle' -Method Post -Headers $h | Out-Null }
        if (-not $fF.is_global) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_ficheiros/toggle/global' -Method Post -Headers $h | Out-Null }
        # Confirma que o chat ficou mesmo com a versao nova (e nao com a antiga)
        $vNova = [regex]::Match($codigoF, '(?m)^version: (\S+)').Groups[1].Value
        $vChat = [regex]::Match([string]$fF.content, '(?m)^version: (\S+)').Groups[1].Value
        if ($vNova -and $vNova -eq $vChat) { $script:FiltroOk = $true; Ok "Filtro de ficheiros $vNova ativo: o codigo vai para ficheiros, nunca linha a linha no chat" }
        else { Aviso "O filtro de ficheiros do chat ficou na versao $vChat (devia ser $vNova): volta a correr o instalador." }
      } catch {
        Aviso "Nao consegui ativar o filtro de ficheiros no Open WebUI: $($_.Exception.Message)"
      }
      # Pesquisa na web: liga o botao no chat (DuckDuckGo, sem chave). A pesquisa em si e feita pelo filtro de ficheiros,
      # que funciona com todos os modelos (o Open WebUI 0.14 so pesquisa sozinho com ferramentas 'legacy').
      try {
        $web = @{ web = @{ ENABLE_WEB_SEARCH = $true; WEB_SEARCH_ENGINE = 'duckduckgo'; WEB_SEARCH_RESULT_COUNT = 5
                           BYPASS_WEB_SEARCH_EMBEDDING_AND_RETRIEVAL = $true; BYPASS_WEB_SEARCH_WEB_LOADER = $true } } | ConvertTo-Json -Depth 4
        Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/retrieval/config/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($web)) | Out-Null
        Ok "Pesquisa na web ligada no chat (DuckDuckGo)"
      } catch { Aviso "Nao consegui ligar a pesquisa na web no Open WebUI: $($_.Exception.Message)" }
    }

    # Botao "Ficheiros" em cada resposta do chat web (abre a pasta da conversa no Explorador) + faixa "Ficheiros" no topo
    if (Test-Path $funcPasta) {
      try {
        $codigoP = [IO.File]::ReadAllText($funcPasta, [Text.Encoding]::UTF8)
        $fbP = @{ id = 'ia_local_pasta'; name = 'Ficheiros'; content = $codigoP
                  meta = @{ description = 'Abre a pasta dos ficheiros gerados nesta conversa' } } | ConvertTo-Json -Depth 5
        $existeP = $true
        try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_pasta' -Headers $h | Out-Null } catch { $existeP = $false }
        $uP = if ($existeP) { 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_pasta/update' } else { 'http://127.0.0.1:8080/api/v1/functions/create' }
        Invoke-RestMethod $uP -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fbP)) | Out-Null
        $fP = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_pasta' -Headers $h
        if (-not $fP.is_active) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_pasta/toggle' -Method Post -Headers $h | Out-Null }
        if (-not $fP.is_global) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_pasta/toggle/global' -Method Post -Headers $h | Out-Null }
        Ok "Chat web: botao 'Ficheiros' em cada resposta (abre a pasta da conversa no Explorador)"
      } catch { Aviso "Nao consegui ativar o botao Ficheiros no Open WebUI: $($_.Exception.Message)" }
      try {
        $tokB = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token
        if ($tokB) {
          $faixa = @{ id = 'ia-local-ficheiros'; type = 'info'; title = ''; dismissible = $false; timestamp = [int][double]::Parse((Get-Date -UFormat %s))
                      content = "Ficheiros gerados pela IA: [abrir a seccao Ficheiros](http://localhost:8765/estado/aba-ficheiros?k=$tokB) (no portatil; tem o botao Abrir pasta)" }
          $outras = @()
          # (o PowerShell 5 devolve uma lista vazia como um objeto: desenrola-se e ficam so faixas verdadeiras)
          try { $outras = @(Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/banners' -Headers $h | ForEach-Object { $_ } | Where-Object { $_ -and $_.id -and $_.id -ne 'ia-local-ficheiros' }) } catch { }
          $faixas = New-Object System.Collections.ArrayList
          foreach ($o in $outras) { [void]$faixas.Add($o) }
          [void]$faixas.Add($faixa)
          $corpoB = ConvertTo-Json -Depth 5 -InputObject @{ banners = $faixas.ToArray() }
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/banners' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($corpoB)) | Out-Null
          Ok "Chat web: faixa 'Ficheiros gerados pela IA' no topo, com ligacao para a seccao Ficheiros"
        }
      } catch { Aviso "Nao consegui por a faixa Ficheiros no chat web: $($_.Exception.Message)" }
    }

    # Modelo "Automatico" no seletor do chat
    if (Test-Path $funcAuto) {
      try {
        $codigoA = [IO.File]::ReadAllText($funcAuto, [Text.Encoding]::UTF8)
        $fbA = @{ id = 'ia_local_auto'; name = 'IA Local: Automatico'; content = $codigoA
                  meta = @{ description = 'Escolhe sozinho entre o modelo rapido e o grande' } } | ConvertTo-Json -Depth 5
        $existeA = $true
        try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_auto' -Headers $h | Out-Null } catch { $existeA = $false }
        if ($existeA) {
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_auto/update' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fbA)) | Out-Null
        } else {
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/create' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($fbA)) | Out-Null
        }
        $fA = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_auto' -Headers $h
        if (-not $fA.is_active) { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/functions/id/ia_local_auto/toggle' -Method Post -Headers $h | Out-Null }
        Ok "No chat do PC tens o modelo 'Automatico' no seletor (escolhe sozinho entre $($escolha.rapido) e $modeloPrincipal)"
        # Fica selecionado por omissao em cada conversa nova (a definicao do Open WebUI e guardada na base de dados)
        try {
          $cfgM = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/models' -Headers $h
          # Por omissao, o Qwen4 (llama/Basalt) responde e gera os ficheiros completos; o Automatico continua no seletor
          $cfgM.DEFAULT_MODELS = 'qwen4-q4'
          Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/configs/models' -Method Post -Headers $h -ContentType 'application/json' -Body ($cfgM | ConvertTo-Json -Depth 6) | Out-Null
          Ok "Qwen4 (qwen4-q4) definido como predefinido nas conversas novas"
        } catch {
          Aviso "Nao consegui definir o Qwen4 como modelo predefinido: $($_.Exception.Message)"
        }
      } catch {
        Aviso "Nao consegui adicionar o modelo Automatico ao Open WebUI: $($_.Exception.Message)"
      }
    }
  }
}

# ---------------------------------------------------------------
# Verificacao em dois passos no chat web: liga-se no FIM (quando liga, o Open WebUI termina todas as sessoes com
# palavra-passe, incluindo a do instalador). So com uma chave API (sk-...) guardada e testada: e com ela que o instalador
# configura o chat das proximas vezes, e a app e o teste usam-na tambem.
if ($h -and $UsarMfa -and -not ([string]$h.Authorization).StartsWith('Bearer sk-')) {
  try {
    $kOk = @(Ler-ChavesGuardadas | Where-Object { $kx = $_; try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/users/user/settings' -Headers @{ Authorization = "Bearer $kx" } -TimeoutSec 15 | Out-Null; $true } catch { $false } })
    if ($kOk.Count -gt 0) {
      $ac2 = Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/admin/config' -Headers $h
      if ($ac2.ENABLE_MFA -ne $true) {
        if ($ac2.PSObject.Properties.Name -contains 'ENABLE_MFA') { $ac2.ENABLE_MFA = $true } else { $ac2 | Add-Member -NotePropertyName ENABLE_MFA -NotePropertyValue $true }
        Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/auths/admin/config' -Method Post -Headers $h -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes(($ac2 | ConvertTo-Json -Depth 8))) | Out-Null
      }
      Ok "Verificacao em dois passos ligada: no proximo inicio de sessao no chat web aparece um codigo QR para o Google Authenticator (a app do telemovel usa a chave e nao e afetada)"
    } else { Aviso "Verificacao em dois passos nao ligada: falta uma chave API guardada que funcione (volta a correr o instalador)." }
  } catch { Aviso "Nao consegui ligar a verificacao em dois passos: $($_.Exception.Message)" }
}
Titulo "Tailscale (entrar na conta)"
$tsIp = ''
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (-not $SemTailscale -and (Test-Path $ts)) {
  $tsIp = (& $ts ip -4 2>$null | Select-Object -First 1)
  if (-not ($tsIp -match '^100\.')) {
    Write-Host "  Vai abrir-se o browser para entrares na tua conta Tailscale (Google, Microsoft, etc.)..."
    $job = Start-Job -ScriptBlock { param($t) & $t up --timeout=120s 2>&1 } -ArgumentList $ts
    $aberto = $false
    for ($i = 0; $i -lt 60; $i++) {   # no maximo 2 minutos
      Start-Sleep -Seconds 2
      $out = (Receive-Job $job -Keep | Out-String)
      if (-not $aberto -and $out -match '(https://login\.tailscale\.com/\S+)') { Start-Process $Matches[1]; $aberto = $true }
      $tsIp = (& $ts ip -4 2>$null | Select-Object -First 1)
      if ($tsIp -match '^100\.') { break }
    }
    Stop-Job $job -ErrorAction SilentlyContinue | Out-Null
    Remove-Job $job -Force -ErrorAction SilentlyContinue | Out-Null
  }
  if ($tsIp -match '^100\.') { Ok "Tailscale ligado: $tsIp" } else { $tsIp = ''; Aviso "Tailscale sem sessao (podes entrar mais tarde pelo icone junto ao relogio)." }
}

# Corre o tailscale com limite de tempo (evita bloqueios a meio da instalacao)
function TsRapido([string[]]$argumentos, [int]$segundos = 25) {
  # A resposta vai para um ficheiro: quando falta ativar o Funnel, o Tailscale escreve o endereco para o ativar e fica a espera;
  # como a resposta so se lia no fim, esse endereco nunca aparecia
  $f1 = [IO.Path]::GetTempFileName(); $f2 = [IO.Path]::GetTempFileName(); $r = ''
  try {
    $p = Start-Process -FilePath $ts -ArgumentList $argumentos -RedirectStandardOutput $f1 -RedirectStandardError $f2 -WindowStyle Hidden -PassThru
    if (-not $p.WaitForExit($segundos * 1000)) { try { $p.Kill(); [void]$p.WaitForExit(3000) } catch { } }
    $r = ((Get-Content $f1 -Raw -Encoding UTF8 -ErrorAction SilentlyContinue), (Get-Content $f2 -Raw -Encoding UTF8 -ErrorAction SilentlyContinue) | Where-Object { $_ }) -join "`n"
  } catch { $r = "erro: $($_.Exception.Message)" }
  Remove-Item $f1, $f2 -Force -ErrorAction SilentlyContinue
  return [string]$r
}

# Tailscale ligado mesmo sem ninguem na conta do Windows (por omissao desliga-se ate alguem entrar): "Fora" responde depois de um reinicio
if ($tsIp) {
  TsRapido @('set', '--unattended=true') | Out-Null
  $prefs = TsRapido @('debug', 'prefs')
  if ($prefs -match '"ForceDaemon"\s*:\s*true') { Ok "Tailscale ligado mesmo sem entrares na conta do Windows" }
  else { Aviso "Nao consegui por o Tailscale a funcionar sem sessao aberta. No icone do Tailscale: Preferences > Run unattended." }
}

$publico = ''
if ($querFunnel -and $tsIp) {
  Titulo "Endereco publico seguro (Tailscale Funnel)"
  # Cada chamada ao tailscale tem limite de tempo, para a instalacao nunca ficar bloqueada
  $out = TsRapido @('funnel', '--bg', '8080') 15
  if ($out -match '(https://login\.tailscale\.com/\S+)') {
    Start-Process $Matches[1]
    Write-Host "  No browser que abriu, carrega em 'Enable' para ativar o Funnel. Espero no maximo 90 segundos..."
    for ($i = 0; $i -lt 18; $i++) {
      Start-Sleep -Seconds 5
      $out = TsRapido @('funnel', '--bg', '8080') 10
      if ($out -notmatch 'login\.tailscale\.com') { break }
    }
    if ($out -match 'login\.tailscale\.com') { $link = [regex]::Match($out, 'https://login\.tailscale\.com/\S+').Value; Aviso "O Funnel ainda nao foi ativado. Abre $link , carrega em 'Enable' e corre outra vez o instalador." }
  }
  if ($okConectores -and $out -notmatch 'login\.tailscale\.com') {
    # um de cada vez: ao mesmo tempo, cada um gravava a configuracao por cima da dos outros
    foreach ($c in 'mcp', 'tts', 'estado', 'stt') { TsRapido @('funnel', '--bg', "--set-path=/$c", "http://127.0.0.1:8765/$c") 15 | Out-Null }
  }
  # Confirma no proprio Tailscale: antes dizia-se "OK" mesmo sem nada publicado
  $fs = TsRapido @('funnel', 'status') 10
  if ($fs -notmatch '127\.0\.0\.1:8080|localhost:8080') {
    Start-Sleep -Seconds 3
    $out = TsRapido @('funnel', '--bg', '8080') 40
    $fs = TsRapido @('funnel', 'status') 10
  }
  $funnelOk = $fs -match '127\.0\.0\.1:8080|localhost:8080'
  try {
    $dns = ((TsRapido @('status', '--json') 10) | ConvertFrom-Json).Self.DNSName
    if ($dns -and $funnelOk) { $publico = "https://" + $dns.TrimEnd('.') }
  } catch { }
  if ($publico) {
    try { Invoke-WebRequest "$publico/health" -UseBasicParsing -TimeoutSec 8 | Out-Null; Ok "Endereco publico ativo: $publico" }
    catch { Ok "Endereco publico: $publico (pode demorar 1-2 minutos a ficar ativo)" }
  } else {
    Aviso "O endereco publico (Funnel) nao ficou ativo. Fora de casa a app usa o Tailscale do telemovel, que tem de estar ligado."
    $motivo = (([string]$out).Trim() -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 4) -join ' | '
    Write-Host "  Resposta do Tailscale: $(if ($motivo) { $motivo } else { 'nenhuma (demorou demasiado)' })"
  }
}

# ---------------------------------------------------------------
Titulo "Codigo QR para o telemovel"
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and $_.InterfaceAlias -notmatch 'Tailscale' } |
       Select-Object -First 1).IPv4Address.IPAddress
# A chave que vai no QR e no emparelhamento por codigo tem de ser a que o chat aceita agora. Se a configuracao do chat
# nao chegou a gerar uma chave nova (ex.: verificacao em dois passos), usa a guardada (chave-api.txt / chave-api.dat) que funcione.
if (-not $apiKey) {
  foreach ($g in @(Ler-ChavesGuardadas)) {
    try { Invoke-RestMethod 'http://127.0.0.1:8080/api/v1/users/user/settings' -Headers @{ Authorization = "Bearer $g" } -TimeoutSec 15 | Out-Null; $apiKey = $g; Ok "Chave API guardada confirmada para o QR e o telemovel"; break } catch { }
  }
}
$qr = [ordered]@{ t = 'chatlocal'; v = 1; url = "http://$($ip):8080"; key = $apiKey; model = $modeloPrincipal }
if ($publico) { $qr.remote = $publico } elseif ($tsIp) { $qr.remote = "http://$($tsIp):8080" }
if ($tsIp) { $qr.tsip = $tsIp }
# Para acordar o portatil pela rede de casa (Wake-on-LAN)
try {
  $cfgRede = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and $_.InterfaceAlias -notmatch 'Tailscale' } | Select-Object -First 1
  $qr.mac = ($cfgRede.NetAdapter.MacAddress -replace '-', ':')
  $pref = (Get-NetIPAddress -InterfaceIndex $cfgRede.InterfaceIndex -AddressFamily IPv4 | Select-Object -First 1).PrefixLength
  $o = ([System.Net.IPAddress]::Parse($ip)).GetAddressBytes(); $bits = [uint32]0
  foreach ($b in $o) { $bits = ($bits -shl 8) -bor $b }
  $mask = if ($pref -ge 32) { [uint32]::MaxValue } else { [uint32]([math]::Pow(2, 32) - [math]::Pow(2, 32 - $pref)) }
  $bc = $bits -bor (-bnot $mask -band [uint32]::MaxValue)
  $qr.bc = (3, 2, 1, 0 | ForEach-Object { ($bc -shr (8 * $_)) -band 255 }) -join '.'
  # Outras placas (por exemplo, cabo de rede e Wi-Fi): tambem as acorda
  $macs = Get-NetAdapter -Physical -ErrorAction SilentlyContinue | ForEach-Object { $_.MacAddress -replace '-', ':' } | Where-Object { $_ -and $_ -ne $qr.mac }
  if ($macs) { $qr.macs = @($macs) }
} catch { }
if ($okConectores -and $tokenConectores) { $qr.ck = $tokenConectores }
$qrTexto = ($qr | ConvertTo-Json -Compress)
# O mesmo conteudo serve para ligar o telemovel com o codigo de 6 digitos (Painel IA Local)
if ($okConectores -and ($apiKey -or -not (Test-Path (Join-Path $conDir 'ligacao.json')))) { try { Escrever-Utf8 (Join-Path $conDir 'ligacao.json') $qrTexto; Ok "Ligacao por codigo preparada (ve o codigo no Painel IA Local)" } catch { } }

$dadosObj = [ordered]@{ nome = $owNome; email = $owEmail; password_dpapi = (Proteger-Ou $owPass $dados.password_dpapi); api_key_dpapi = (Proteger-Ou $apiKey $dados.api_key_dpapi); chave_conectores_dpapi = (Proteger-Ou $tokenConectores $dados.chave_conectores_dpapi); ip_casa = $ip; ip_tailscale = $tsIp; publico = $publico }
Escrever-Utf8 $dadosPath ($dadosObj | ConvertTo-Json)
$desk = $pastaAtalhos
# Versoes antigas deixavam um ficheiro de texto com as palavras-passe: apaga-o
Remove-Item (Join-Path $desk 'IA Local - dados.txt') -Force -ErrorAction SilentlyContinue

$pyQr = if (Test-Path (Join-Path $conDir 'venv\Scripts\python.exe')) { Join-Path $conDir 'venv\Scripts\python.exe' } else { $pyWeb }
& $pyQr -m pip install --quiet "qrcode[pil]" | Out-Null
$qrPng = Join-Path $desk 'Ligar telemovel.png'
$qrPy = Join-Path $env:TEMP 'gerar_qr.py'
Escrever-Utf8 $qrPy "import qrcode, sys`nimg = qrcode.make(open(sys.argv[1], encoding='utf-8').read(), box_size=10, border=3)`nimg.save(sys.argv[2])`n"
$qrTmp = Join-Path $env:TEMP 'qr.txt'
Escrever-Utf8 $qrTmp $qrTexto
# Gera num ficheiro temporario e so depois substitui (o QR antigo pode estar aberto num visualizador)
$qrJaExistia = Test-Path $qrPng
$qrNovo = Join-Path $env:TEMP 'ia-local-qr.png'
Remove-Item $qrNovo -Force -ErrorAction SilentlyContinue
& $pyQr $qrPy $qrTmp $qrNovo 2>$null
if (Test-Path $qrNovo) {
  try { Copy-Item $qrNovo $qrPng -Force -ErrorAction Stop } catch { if (-not $qrJaExistia) { $qrPng = $qrNovo } else { Write-Host "  (o QR esta aberto num visualizador: fica o anterior, que serve na mesma)" } }
  Remove-Item $qrNovo -Force -ErrorAction SilentlyContinue
}
if (Test-Path $qrPng) {
  Ok "Codigo QR guardado na pasta 'IA Local' do ambiente de trabalho: 'Ligar telemovel.png'"
  # So abre o QR na primeira instalacao (nas seguintes nao aparece nenhuma janela)
  if (-not $qrJaExistia) { Start-Process $qrPng }
} else { Aviso "Nao consegui gerar o QR. Os teus dados estao no atalho 'Mostrar dados' da pasta 'IA Local' do ambiente de trabalho." }
Remove-Item $qrTmp -ErrorAction SilentlyContinue

# ---------------------------------------------------------------
Titulo "Verificacao final"
if (-not $script:FiltroOk) { Aviso "ATENCAO: o chat web NAO foi atualizado nesta instalacao (filtro de ficheiros, imagens e Automatico ficam na versao antiga). Envia o setup-ia.log ao Claude." }
# Copia o instalador para poder ser usado como "Reparar" mais tarde
try {
  $repDir = Join-Path $HOME 'IA-Local-instalador'
  New-Item -ItemType Directory -Force (Join-Path $repDir 'conectores') | Out-Null
  if ($PSCommandPath -and ((Split-Path $PSCommandPath) -ne $repDir)) {
    Copy-Item $PSCommandPath (Join-Path $repDir 'Setup-IA.ps1') -Force
    $srvOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\server.py'
    if (Test-Path $srvOrig) { Copy-Item $srvOrig (Join-Path $repDir 'conectores\server.py') -Force }
    $pesOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\pessoal.py'
    if (Test-Path $pesOrig) { Copy-Item $pesOrig (Join-Path $repDir 'conectores\pessoal.py') -Force }
    $navOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\navegador.py'
    if (Test-Path $navOrig) { Copy-Item $navOrig (Join-Path $repDir 'conectores\navegador.py') -Force }
    $revOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\revisao.py'
    if (Test-Path $revOrig) { Copy-Item $revOrig (Join-Path $repDir 'conectores\revisao.py') -Force }
    $cubOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\cubo3d.js'
    if (Test-Path $cubOrig) { Copy-Item $cubOrig (Join-Path $repDir 'conectores\cubo3d.js') -Force }
    $espOrig = Join-Path (Split-Path $PSCommandPath) 'conectores\espaco.py'
    if (Test-Path $espOrig) { Copy-Item $espOrig (Join-Path $repDir 'conectores\espaco.py') -Force }
  }
  $rep = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $pastaAtalhos 'Reparar IA Local.lnk'))
  $rep.TargetPath = 'powershell.exe'
  $rep.Arguments = "-NoExit -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $repDir 'Setup-IA.ps1')`" -SemPerguntas"
  $rep.WorkingDirectory = $repDir
  $rep.Description = 'Volta a verificar e corrigir a IA local (nao apaga nada)'
  $rep.Save()
  Ok "Atalho 'Reparar IA Local' no ambiente de trabalho (corre isto se algo deixar de funcionar)"
  $dg = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $pastaAtalhos 'Diagnostico IA Local.lnk'))
  $dg.TargetPath = 'powershell.exe'
  $dg.Arguments = "-NoExit -NoProfile -ExecutionPolicy Bypass -File `"$diag`""
  $dg.Description = 'Junta os registos num zip para analisar problemas'
  $dg.Save()
  Ok "Atalho 'Diagnostico IA Local' (cria um zip com os registos para enviares)"
} catch { }
# Todos os atalhos da IA Local com o logotipo Chatbot IA
if (Test-Path $icoIA) {
  try {
    $wsI = New-Object -ComObject WScript.Shell
    $sitios = @([Environment]::GetFolderPath('Desktop'), $pastaAtalhos, [Environment]::GetFolderPath('Startup')) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
    foreach ($d in $sitios) {
      foreach ($lf in @(Get-ChildItem $d -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'IA Local|Configurar conectores|Mostrar dados' })) {
        $l = $wsI.CreateShortcut($lf.FullName); $l.IconLocation = "$icoIA,0"; $l.Save()
      }
    }
    Ok "Atalhos com o logotipo Chatbot IA"
  } catch { }
}

# O Ollama pode ter sido fechado pelo caminho (servicos da sessao de arranque): confirma que ficou ligado antes de dizer que esta tudo bem
if (-not (Esperar-Ollama 15)) {
  Write-Host "  O Ollama estava parado; a liga-lo..."
  if (Test-Path $ollamaApp) { Start-Process $ollamaApp }
  if (-not (Esperar-Ollama 40)) {
    Parar-Ollama
    Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden
    [void](Esperar-Ollama 60)
  }
}
$problemas = 0
function Testar($nome, $url) {
  try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 8 | Out-Null; Ok "$nome responde"; return $true }
  catch {
    if ($_.Exception.Response) { Ok "$nome responde"; return $true }
    Aviso "$nome NAO responde ($url)"; $script:problemas++; return $false
  }
}
Testar "Modelos de texto (Ollama)" "http://127.0.0.1:11434/api/version" | Out-Null
Testar "Chat (Open WebUI)" "http://127.0.0.1:8080/health" | Out-Null
if ($ip) { Testar "Chat pela rede de casa" "http://$($ip):8080/health" | Out-Null }
if ($okImagens) { Testar "Imagens (ComfyUI)" "http://127.0.0.1:8188/system_stats" | Out-Null }
if ($okConectores) { Testar "Conectores" "http://127.0.0.1:8765/estado" | Out-Null }
$pub = Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object { $_.NetworkCategory -eq 'Public' -and $_.InterfaceAlias -notmatch 'Tailscale' }
if ($pub) { Aviso "A rede '$($pub[0].Name)' esta como Publica. Volta a correr e aceita o pedido de administrador."; $problemas++ }
if ($problemas -eq 0 -and -not $script:FiltroOk) { Aviso "Os servicos respondem, mas o chat ficou na versao anterior (ve o aviso acima)." }
elseif ($problemas -eq 0) { Ok "Tudo a funcionar" }
else { Aviso "Ha $problemas problema(s). Espera 1-2 minutos (o arranque e lento a primeira vez) e corre 'Reparar IA Local'." }

# ---------------------------------------------------------------
# Guarda ja as respostas e a versao (atualizacao remota a partir da app): esta tudo instalado, o que falta e so experimentar
try {
  $respGuardadas = Join-Path $HOME 'IA-Local-respostas.json'
  if ($Respostas -and (Test-Path -LiteralPath $Respostas) -and ((Resolve-Path -LiteralPath $Respostas).Path -ne $respGuardadas)) { Copy-Item -LiteralPath $Respostas $respGuardadas -Force }
  $verArq = Join-Path $aqui 'versao.txt'
  if (Test-Path -LiteralPath $verArq) { Copy-Item -LiteralPath $verArq (Join-Path $HOME 'IA-Local-versao.txt') -Force }
} catch { }
# Experimenta mesmo a IA (uma pergunta, um ficheiro, os conectores e uma imagem), para nao dizer que esta tudo bem sem ver
Titulo "Teste automatico"
$pyT = Join-Path $webDir 'Scripts\python.exe'; $scT = Join-Path $webDir 'testes\testar_ia.py'
if (-not (Test-Path $pyT) -or -not (Test-Path $scT)) { Aviso "Teste ignorado: falta o chat ou o script de testes." }
else {
  $eapT = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try {
    Write-Host "  A experimentar a IA (2 a 7 minutos; na primeira vez ate 15, para medir a revisao de codigo)..."; Emitir 'INFO' 'Ja esta instalado. A experimentar a IA (2 a 7 minutos)'
    if ($apiKey) { $env:IA_OW_KEY = [string]$apiKey }
    $env:IA_CON_KEY = [string]$tokenConectores; $env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUTF8 = '1'
    $descT = ''; $okT = 0; $malT = 0
    $null | & $pyT -u $scT --instalacao 2>&1 | ForEach-Object {
      $l = [string]$_
      if ($l -match '^>> (.+)$') { $descT = $Matches[1]; Emitir 'INFO' "A experimentar: $descT" }
      elseif ($l -match '^\s+OK \((.+?) s\)\s*(.*)$') { $okT++; Ok ("$descT ($($Matches[1]) s) $($Matches[2])").Trim() }
      elseif ($l -match '^\s+(?:FALHOU|ERRO) \(.+? s\)\s*(.*)$') { $malT++; Aviso "$descT - FALHOU: $($Matches[1])" }
      elseif ($l -match '^\s+saltado') { }
      elseif ($l -match 'chave API') { Aviso $l }
    }
    if ($malT -gt 0) { Aviso "$malT teste(s) falharam. Corre 'Diagnostico IA Local' e envia o zip ao Claude." }
    elseif ($okT -gt 0) { Ok "Teste automatico: tudo verde ($okT de $okT)" }
    else { Aviso "O teste automatico nao correu." }
  } catch { Aviso "O teste automatico nao correu: $($_.Exception.Message)" }
  Remove-Item Env:IA_OW_KEY, Env:IA_CON_KEY -ErrorAction SilentlyContinue
  $ErrorActionPreference = $eapT
}

# ---------------------------------------------------------------
Titulo "Concluido"
try { $sn = Get-Content $snapArq -Raw -Encoding UTF8 | ConvertFrom-Json; $sn.concluido = $true; Escrever-Utf8 $snapArq ($sn | ConvertTo-Json -Depth 6) } catch { }
& $ollama list | Out-Host
Write-Host ""
Write-Host "  1. No telemovel: instala a app Chat Local e o Tailscale (mesma conta)." -ForegroundColor White
Write-Host "  2. Na app: Definicoes > 'Ler codigo QR do portatil' e aponta para a imagem que abriu no ecra." -ForegroundColor White
Write-Host "  3. Pronto: chat, imagens e conectores configurados." -ForegroundColor White
Write-Host ""
Write-Host "  No PC: duplo clique em 'IA Local' -> http://localhost:8080 (palavra-passe e chaves: atalho 'Mostrar dados' na pasta 'IA Local')." -ForegroundColor White
if ($okConectores) { Write-Host "  Para mudar tokens dos conectores: 'Configurar conectores' no ambiente de trabalho." -ForegroundColor White }
Write-Host "  Registo completo em: $log" -ForegroundColor DarkGray
Stop-Transcript | Out-Null

exit 0
