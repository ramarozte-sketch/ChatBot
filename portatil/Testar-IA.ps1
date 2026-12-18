# Teste automatico da IA Local: experimenta o chatbot como um utilizador (perguntas, jogos em HTML, alteracoes,
# Excel/Word/PowerPoint/PDF/CSV, conversa longa, pesquisa web, conectores, imagens, RSS) e abre um relatorio.
# Envia o relatorio ao Claude para ele corrigir o que falhar.
#   Testar-IA.ps1            -> teste completo (20-40 minutos)
#   Testar-IA.ps1 -Rapido    -> so os testes rapidos (5-10 minutos)
param([switch]$Rapido)
$ErrorActionPreference = 'Continue'
$Host.UI.RawUI.WindowTitle = 'Teste automatico da IA Local'

function Desproteger($t) {
  if (-not $t) { return '' }
  try { $s = ConvertTo-SecureString $t; return [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)) } catch { return '' }
}

$webDir = Join-Path $HOME 'open-webui'
$py = Join-Path $webDir 'Scripts\python.exe'
$script = Join-Path $webDir 'testes\testar_ia.py'
$dadosF = Join-Path $webDir 'dados-ia-local.json'
$regDir = Join-Path $HOME 'IA-Local-registos'
New-Item -ItemType Directory -Force $regDir | Out-Null

if (-not (Test-Path $py) -or -not (Test-Path $script)) {
  Write-Host 'Falta o Open WebUI ou o script de testes. Corre primeiro o instalador da IA Local.' -ForegroundColor Red
  Read-Host 'Enter para fechar'; exit 1
}
$owKey = ''
if (Test-Path $dadosF) {
  try { $d = Get-Content $dadosF -Raw -Encoding UTF8 | ConvertFrom-Json; $owKey = $(if ($d.api_key_dpapi) { Desproteger $d.api_key_dpapi } else { $d.api_key }) } catch { }
}
$conKey = ''
try { $conKey = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw -Encoding UTF8 | ConvertFrom-Json).token } catch { }
if (-not $owKey) {
  Write-Host 'Nao encontrei a chave API do Open WebUI. Corre o instalador (Reparar IA Local) e tenta de novo.' -ForegroundColor Red
  Read-Host 'Enter para fechar'; exit 1
}

Write-Host ''
Write-Host '  Teste automatico da IA Local' -ForegroundColor Cyan
Write-Host ('  ' + $(if ($Rapido) { 'Modo rapido (5-10 minutos)' } else { 'Modo completo (20-40 minutos): podes continuar a usar o portatil' }))
Write-Host '  As conversas de teste sao apagadas no fim; os ficheiros criados ficam em IA-Local-ficheiros.'
Write-Host ''

$env:IA_OW_KEY = $owKey
$env:IA_CON_KEY = $conKey
$env:PYTHONIOENCODING = 'utf-8'
$args2 = @('-u', $script, '--saida', $regDir)
if ($Rapido) { $args2 += '--rapido' }
$relatorio = ''
& $py @args2 2>&1 | ForEach-Object {
  $l = [string]$_
  if ($l -like 'RELATORIO=*') { $relatorio = $l.Substring(10) }
  elseif ($l -match '^\s+OK') { Write-Host $l -ForegroundColor Green }
  elseif ($l -match '^\s+(FALHOU|ERRO)') { Write-Host $l -ForegroundColor Red }
  else { Write-Host $l }
}
Remove-Item Env:IA_OW_KEY, Env:IA_CON_KEY -ErrorAction SilentlyContinue

if ($relatorio -and (Test-Path $relatorio)) {
  $pasta = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local'
  New-Item -ItemType Directory -Force $pasta | Out-Null
  $copia = Join-Path $pasta ('Teste IA Local ' + (Get-Date -Format 'yyyy-MM-dd HH-mm') + '.html')
  Copy-Item $relatorio $copia -Force
  Write-Host ''
  Write-Host "  Relatorio guardado em: $copia" -ForegroundColor Cyan
  Write-Host '  Envia-o ao Claude (ou o ficheiro .json com o mesmo nome em IA-Local-registos).'
  Start-Process $copia
}
Write-Host ''
Read-Host 'Enter para fechar'
