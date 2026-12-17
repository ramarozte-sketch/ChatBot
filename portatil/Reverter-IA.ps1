# Reverte uma instalacao da IA Local: remove so o que a instalacao criou
# (compara com o retrato do estado anterior guardado em IA-Local-antes.json).
# O que ja existia antes nunca e apagado.
param([string]$Progresso = '')
$ErrorActionPreference = 'Continue'

function Emitir($tipo, $texto) {
  if (-not $Progresso) { return }
  try {
    $fs = [IO.File]::Open($Progresso, 'Append', 'Write', 'ReadWrite')
    $b = [Text.Encoding]::UTF8.GetBytes("$tipo|$texto`n"); $fs.Write($b, 0, $b.Length); $fs.Close()
  } catch { }
}
function Passo($t)  { Write-Host ""; Write-Host "=== $t ===" -ForegroundColor Cyan; Emitir 'INFO' $t }
function Ok($t)     { Write-Host "  [OK] $t" -ForegroundColor Green; Emitir 'OK' $t }
function Aviso($t)  { Write-Host "  [!]  $t" -ForegroundColor Yellow; Emitir 'AVISO' $t }

$log = Join-Path $HOME 'reverter-ia.log'
Start-Transcript -Path $log -Append | Out-Null

$snapArq = Join-Path $HOME 'IA-Local-antes.json'
if (-not (Test-Path $snapArq)) {
  Aviso "Nao encontrei o registo do estado anterior (IA-Local-antes.json). Por seguranca nao apago nada."
  Stop-Transcript | Out-Null
  exit 0
}
$s = Get-Content $snapArq -Raw -Encoding UTF8 | ConvertFrom-Json

# Apaga uma ligacao (juncao) sem tocar no conteudo; se nao conseguir, tenta com administrador
function Remover-Ligacao($caminho) {
  if (-not (Test-Path -LiteralPath $caminho)) { return }
  & cmd.exe /c rmdir "`"$caminho`"" 2>$null | Out-Null
  if (Test-Path -LiteralPath $caminho) {
    $c = $caminho -replace "'", "''"
    try { Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', "try { [IO.Directory]::Delete('$c') } catch { }" } catch { }
  }
}
function Apagar-Pasta($caminho) {
  if (-not $caminho -or -not (Test-Path -LiteralPath $caminho)) { return }
  Remove-Item -LiteralPath $caminho -Recurse -Force -ErrorAction SilentlyContinue
}

# 1. Parar tudo o que a instalacao pos a correr
Passo "A parar os servicos"
foreach ($porta in 8080, 8188, 8765) {
  Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and ($_.Name -match '^(powershell|pwsh|python|pythonw|cmd|wscript)\.exe$') -and ($_.CommandLine -match 'Bandeja-IA|Setup-IA|open-webui|conectores|ComfyUI|pip install') } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Ok "Servicos parados"

# 2. Modelos do Ollama que a instalacao descarregou (antes de mexer nas pastas)
Passo "Modelos de IA descarregados"
$ollamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
if (Test-Path $ollamaExe) {
  if ($s.modelosConhecidos) {
    Stop-Process -Name 'ollama app', 'ollama' -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    # o servidor tem de usar a mesma pasta de modelos que a instalacao usou
    foreach ($v in 'OLLAMA_MODELS', 'OLLAMA_CONTEXT_LENGTH') { $val = [Environment]::GetEnvironmentVariable($v, 'User'); if ($val) { Set-Item -Path "env:$v" -Value $val } else { Remove-Item -Path "env:$v" -ErrorAction SilentlyContinue } }
    Start-Process $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden
    $api = $false
    for ($i = 0; $i -lt 30 -and -not $api; $i++) { Start-Sleep -Seconds 1; try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $api = $true } catch { } }
    if ($api) {
      $agora = @(); try { $agora = @((Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 10).models | ForEach-Object { $_.name }) } catch { }
      $antes = @($s.modelos)
      foreach ($m in $agora) {
        if ($antes -notcontains $m) { & $ollamaExe rm $m 2>&1 | Out-Null; Ok "Modelo removido: $m" }
      }
    } else { Aviso "O Ollama nao respondeu; os modelos novos ficam. Apaga-os com 'ollama rm <nome>'." }
  } else {
    Aviso "Nao sei que modelos ja tinhas antes, por isso nao apaguei nenhum. Ve-os com 'ollama list'."
  }
} else { Ok "Sem Ollama: nada a remover" }
Stop-Process -Name 'ollama app', 'ollama' -Force -ErrorAction SilentlyContinue

# 3. Atalhos, arranque, tarefa, firewall
Passo "Atalhos, arranque e regras"
$desk = [Environment]::GetFolderPath('Desktop')
if (-not $s.pastaAtalhosExistia) { Apagar-Pasta (Join-Path $desk 'IA Local') }
foreach ($n in 'IA Local.lnk', 'Painel IA Local.lnk', 'Configurar conectores.lnk', 'Diagnostico IA Local.lnk', 'Reparar IA Local.lnk', 'IA Local - dados.txt', 'Ligar telemovel.png') {
  Remove-Item -LiteralPath (Join-Path $desk $n) -Force -ErrorAction SilentlyContinue
}
if (-not $s.arranqueExistia) { Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Startup')) 'IA Local (arranque).lnk') -Force -ErrorAction SilentlyContinue }
if (-not $s.tarefaExistia) { Unregister-ScheduledTask -TaskName 'IA Local - copia semanal' -Confirm:$false -ErrorAction SilentlyContinue }
if (-not $s.arranqueExistia) { Unregister-ScheduledTask -TaskName 'IA Local (ao ligar o PC)' -Confirm:$false -ErrorAction SilentlyContinue; Remove-Item (Join-Path $HOME 'IA-Local-tarefa.txt') -Force -ErrorAction SilentlyContinue }
if (-not $s.copiasExistia) { Apagar-Pasta (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'IA-Local-copias') }
Ok "Atalhos e tarefas removidos"
if (-not $s.firewallExistia -and (Get-NetFirewallRule -DisplayName 'IA Local*' -ErrorAction SilentlyContinue)) {
  try {
    Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', "Get-NetFirewallRule -DisplayName 'IA Local*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue"
    Ok "Regras de firewall removidas"
  } catch { Aviso "Nao consegui remover as regras de firewall 'IA Local' (precisam de administrador)." }
}
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (-not $s.tailscalePresente -and (Test-Path $ts)) { & $ts funnel reset 2>&1 | Out-Null }

# 4. Pastas de dados (so as que nao existiam antes)
Passo "Pastas de dados"
foreach ($n in 'open-webui', 'ComfyUI', 'conectores', 'IA-Local-registos') {
  $lig = Join-Path $HOME $n
  $existia = [bool]$s.dirs.$n
  if ($existia) { Aviso "A pasta $n ja existia antes: fica como esta (o que a instalacao lhe acrescentou nao e revertido)."; continue }
  if (-not (Test-Path -LiteralPath $lig)) { }
  else {
    $it = Get-Item -LiteralPath $lig -Force -ErrorAction SilentlyContinue
    if ($it -and ($it.Attributes -band [IO.FileAttributes]::ReparsePoint)) { Remover-Ligacao $lig } else { Apagar-Pasta $lig }
  }
  if ($s.pastaCentral) {
    $centralN = Join-Path $s.pastaCentral $n
    if (-not [bool]$s.central.$n) { Apagar-Pasta $centralN }
  }
  Ok "Pasta $n removida"
}
if ($s.pastaCentral) {
  if (-not $s.pastaCentralExistia) {
    Apagar-Pasta $s.pastaCentral
    if (-not $s.pastaPaiExistia) {
      $pai = Split-Path $s.pastaCentral -Parent
      if ($pai -and (Test-Path -LiteralPath $pai) -and -not (Get-ChildItem -LiteralPath $pai -Force -ErrorAction SilentlyContinue)) { Remove-Item -LiteralPath $pai -Force -ErrorAction SilentlyContinue }
    }
    Ok "Pasta central removida: $($s.pastaCentral)"
  } else {
    $om = Join-Path $s.pastaCentral 'ollama-modelos'
    if ((Test-Path -LiteralPath $om) -and -not (Get-ChildItem -LiteralPath $om -Force -ErrorAction SilentlyContinue)) { Remove-Item -LiteralPath $om -Force -ErrorAction SilentlyContinue }
    Ok "A pasta central ja existia antes: so removi o que a instalacao criou"
  }
}
if (-not $s.ficheiroPastaExistia) { Remove-Item -LiteralPath (Join-Path $HOME 'IA-Local-pasta.txt') -Force -ErrorAction SilentlyContinue }

# 5. Variaveis de ambiente do Ollama como estavam
Passo "Definicoes do Ollama"
foreach ($v in 'OLLAMA_MODELS', 'OLLAMA_CONTEXT_LENGTH', 'OLLAMA_FLASH_ATTENTION', 'OLLAMA_KV_CACHE_TYPE', 'OLLAMA_KEEP_ALIVE') {
  $antes = $s.env.$v
  if ($antes) { [Environment]::SetEnvironmentVariable($v, [string]$antes, 'User') } else { [Environment]::SetEnvironmentVariable($v, $null, 'User') }
}
Ok "Definicoes repostas"

# 6. Programas que a instalacao instalou (so os que nao estavam antes)
Passo "Programas instalados pela IA Local"
$winget = Get-Command winget -ErrorAction SilentlyContinue
if ($winget) {
  if (-not $s.ollamaPresente) { & winget uninstall --id Ollama.Ollama --silent --accept-source-agreements 2>&1 | Out-Null; Ok "Ollama desinstalado" }
  if (-not $s.pythonPresente) { & winget uninstall --id Python.Python.3.11 --silent --accept-source-agreements 2>&1 | Out-Null; Ok "Python 3.11 desinstalado" }
  if (-not $s.tailscalePresente -and (Test-Path $ts)) { & winget uninstall --id Tailscale.Tailscale --silent --accept-source-agreements 2>&1 | Out-Null; Ok "Tailscale desinstalado" }
} else { Aviso "Sem winget: nao desinstalei programas." }

# 7. Limpeza
Remove-Item -LiteralPath (Join-Path $env:TEMP 'ia-local-respostas.json') -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath $env:TEMP -Filter 'ia-local-progresso-*.txt' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $snapArq -Force -ErrorAction SilentlyContinue
Ok "Reversao concluida. O registo fica em $log"
Stop-Transcript | Out-Null
exit 0
