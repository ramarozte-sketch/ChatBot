# Desinstalador da IA Local: para os servicos, remove atalhos, arranque, tarefa, regras de firewall
# e (se o disser) os dados. O Ollama e o Tailscale nao sao removidos (sao programas proprios).
$ErrorActionPreference = 'Continue'
Add-Type -AssemblyName System.Windows.Forms

# 1. Parar os servicos
foreach ($porta in 8080, 8188, 8765) {
  Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
Stop-Process -Name 'ollama app', 'ollama' -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -like '*Bandeja-IA*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 2. Funnel publico desligado (o endereco deixa de funcionar)
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (Test-Path $ts) { & $ts funnel reset 2>&1 | Out-Null }

# 3. Atalhos, arranque e tarefa agendada
$desk = [Environment]::GetFolderPath('Desktop')
$arr = [Environment]::GetFolderPath('Startup')
foreach ($n in 'IA Local.lnk', 'Painel IA Local.lnk', 'Configurar conectores.lnk', 'Diagnostico IA Local.lnk', 'Reparar IA Local.lnk', 'IA Local - dados.txt') {
  Remove-Item (Join-Path $desk $n) -Force -ErrorAction SilentlyContinue
}
Remove-Item (Join-Path $desk 'IA Local') -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $arr 'IA Local (arranque).lnk') -Force -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'IA Local - copia semanal' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'IA Local (ao ligar o PC)' -Confirm:$false -ErrorAction SilentlyContinue
Remove-Item (Join-Path $HOME 'IA-Local-tarefa.txt') -Force -ErrorAction SilentlyContinue

# 4. Regras de firewall (precisa de administrador; se nao tiver, fica para a proxima vez)
Get-NetFirewallRule -DisplayName 'IA Local*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue

# 5. Dados: as ligacoes (junções) saem sempre; os dados so se o utilizador disser que sim
$pcFicheiro = Join-Path $HOME 'IA-Local-pasta.txt'
$pc = ''
if (Test-Path $pcFicheiro) { $pc = (Get-Content $pcFicheiro -Raw).Trim() }
$resp = [System.Windows.Forms.MessageBox]::Show(
  "Apagar tambem os dados da IA Local (Open WebUI com conversas e contas, ComfyUI com imagens e modelos de imagem, registos e conectores)?`n`nNao apaga os modelos de texto do Ollama nem as copias de seguranca em Documentos.",
  'IA Local - desinstalar', 'YesNo', 'Question')
foreach ($n in 'open-webui', 'ComfyUI', 'conectores', 'IA-Local-registos') {
  $lig = Join-Path $HOME $n
  if (-not (Test-Path $lig)) { continue }
  $it = Get-Item $lig -Force
  if ($it.Attributes -band [IO.FileAttributes]::ReparsePoint) {
    cmd /c "rmdir `"$lig`"" | Out-Null          # so o link: nunca apaga o conteudo da pasta central
    if ($resp -eq 'Yes' -and $pc) { Remove-Item (Join-Path $pc $n) -Recurse -Force -ErrorAction SilentlyContinue }
  } elseif ($resp -eq 'Yes') {
    Remove-Item $lig -Recurse -Force -ErrorAction SilentlyContinue
  }
}
if ($pc) { [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $null, 'User') }
Remove-Item $pcFicheiro -Force -ErrorAction SilentlyContinue
