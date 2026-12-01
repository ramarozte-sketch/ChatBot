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
Remove-Item (Join-Path $arr 'IA Local (arranque).lnk') -Force -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'IA Local - copia semanal' -Confirm:$false -ErrorAction SilentlyContinue

# 4. Regras de firewall (precisa de administrador; se nao tiver, fica para a proxima vez)
Get-NetFirewallRule -DisplayName 'IA Local*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue

# 5. Dados: so se o utilizador disser que sim (por defeito nao apaga conversas nem modelos)
$resp = [System.Windows.Forms.MessageBox]::Show(
  "Apagar tambem o Open WebUI (conversas, contas e chaves), o ComfyUI (imagens e modelos de imagem), os registos e o codigo de ligacao?`n`nNao apaga os modelos de texto do Ollama nem as copias de seguranca em Documentos.",
  'IA Local - desinstalar', 'YesNo', 'Question')
if ($resp -eq 'Yes') {
  Remove-Item (Join-Path $HOME 'open-webui') -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item (Join-Path $HOME 'ComfyUI') -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item (Join-Path $HOME 'IA-Local-registos') -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item (Join-Path $HOME 'conectores') -Recurse -Force -ErrorAction SilentlyContinue
}
