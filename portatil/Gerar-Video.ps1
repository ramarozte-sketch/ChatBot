# Gera um video curto com o Wan 2.2 TI2V-5B no ComfyUI do portatil (porta 8188).
# Uso: powershell -File Gerar-Video.ps1 "um gato a correr numa praia ao por do sol"
param([Parameter(Mandatory = $true)][string]$Descricao)
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8188'
$wfCaminho = Join-Path $HOME 'ComfyUI\workflows-ia\wan22-ti2v-5b.json'
if (-not (Test-Path $wfCaminho)) { throw 'Video nao instalado: corre o Instalar-Video.ps1 primeiro.' }
try { Invoke-RestMethod "$base/system_stats" -TimeoutSec 5 | Out-Null } catch { throw 'O ComfyUI nao esta a correr. Liga-o pela bandeja (icone Imagens) ou pelo Painel.' }

$wf = Get-Content $wfCaminho -Raw | ConvertFrom-Json
$wf.'4'.inputs.text = $Descricao
$wf.'8'.inputs.seed = Get-Random -Minimum 1 -Maximum 2147483000
$corpo = @{ prompt = $wf; client_id = [guid]::NewGuid().ToString() } | ConvertTo-Json -Depth 20
$r = Invoke-RestMethod "$base/prompt" -Method Post -ContentType 'application/json' -Body $corpo
$id = $r.prompt_id
Write-Host "A gerar o video (id $id). Isto demora varios minutos numa placa de 8 GB..."

$inicio = Get-Date
while ($true) {
  Start-Sleep -Seconds 5
  $h = Invoke-RestMethod "$base/history/$id"
  if ($h.PSObject.Properties.Name -contains $id) {
    $item = $h.$id
    if ($item.status.status_str -eq 'error') { throw 'O ComfyUI devolveu um erro. Ve o registo em IA-Local-registos\comfyui.log' }
    if ($item.outputs) { break }
  }
  if (((Get-Date) - $inicio).TotalMinutes -gt 40) { throw 'Demorou mais de 40 minutos. Cancela e tenta uma duracao menor.' }
}

$saida = $item.outputs.'10'.images | Select-Object -First 1
$pasta = Join-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local') 'Videos'
New-Item -ItemType Directory -Force $pasta | Out-Null
$destino = Join-Path $pasta ("video-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.webp')
Invoke-WebRequest "$base/view?filename=$($saida.filename)&subfolder=$($saida.subfolder)&type=$($saida.type)" -OutFile $destino -UseBasicParsing
Write-Host "Video guardado em: $destino"
Start-Process $destino
