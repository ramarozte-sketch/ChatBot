# Bandeja da IA Local: um icone por servico, junto ao relogio.
# Verde = a correr, vermelho = parado. Clique direito: ligar, desligar, abrir.
# Só corre uma instancia (mutex). Arranca sozinha ao ligar o Windows.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$ErrorActionPreference = 'Continue'
# Erros nao mostram janelas (a bandeja corre escondida): ficam em IA-Local-registos\bandeja.log
$webDir = Join-Path $HOME 'open-webui'
$regDir = Join-Path $HOME 'IA-Local-registos'
$logBandeja = Join-Path $regDir 'bandeja.log'
trap { try { New-Item -ItemType Directory -Force (Split-Path $logBandeja) | Out-Null; Add-Content $logBandeja ("[" + (Get-Date) + "] " + $_.Exception.Message + " | " + $_.InvocationInfo.ScriptLineNumber) } catch { }; continue }
$ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'

# Instancia unica
$criado = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\IA-Local-Bandeja', [ref]$criado)
if (-not $criado) { return }

$servicos = [ordered]@{
  ollama     = @{ nome = 'Modelos de texto (Ollama)'; letra = 'O'; porta = 11434; cmd = $null }
  openwebui  = @{ nome = 'Chat (Open WebUI)';         letra = 'C'; porta = 8080;  cmd = (Join-Path $webDir 'Iniciar-openwebui.cmd') }
  comfyui    = @{ nome = 'Imagens (ComfyUI)';         letra = 'I'; porta = 8188;  cmd = (Join-Path $webDir 'Iniciar-comfyui.cmd') }
  conectores = @{ nome = 'Conectores e voz';          letra = 'V'; porta = 8765;  cmd = (Join-Path $webDir 'Iniciar-conectores.cmd') }
}

function Escuta($porta) {
  $c = New-Object Net.Sockets.TcpClient
  try {
    $iar = $c.BeginConnect('127.0.0.1', $porta, $null, $null)
    return ($iar.AsyncWaitHandle.WaitOne(300) -and $c.Connected)
  } catch { return $false } finally { $c.Close() }
}

function Icone($letra, $cor) {
  $bmp = New-Object System.Drawing.Bitmap 32, 32
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = 'AntiAlias'
  $g.TextRenderingHint = 'AntiAliasGridFit'
  $g.Clear([System.Drawing.Color]::Transparent)
  $brush = New-Object System.Drawing.SolidBrush $cor
  $g.FillEllipse($brush, 1, 1, 30, 30)
  $fonte = New-Object System.Drawing.Font 'Segoe UI', 14, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
  $fmt = New-Object System.Drawing.StringFormat
  $fmt.Alignment = 'Center'; $fmt.LineAlignment = 'Center'
  $g.DrawString($letra, $fonte, [System.Drawing.Brushes]::White, (New-Object System.Drawing.RectangleF 0, 0, 32, 32), $fmt)
  $ico = [System.Drawing.Icon]::FromHandle($bmp.GetHicon())
  $g.Dispose(); $brush.Dispose(); $fonte.Dispose(); $bmp.Dispose()
  return $ico
}

function Ligar($k) {
  if ($k -eq 'ollama') {
    if ((Test-Path $ollamaApp) -and -not (Escuta 11434)) { Start-Process $ollamaApp }
    return
  }
  $s = $servicos[$k]
  if ((Escuta $s.porta)) { return }          # ja esta a correr: nao duplica
  $nomeCmd = Split-Path $s.cmd -Leaf
  $jaCorre = Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*$nomeCmd*" }
  if ($jaCorre) { return }                   # o servico esta a arrancar: nao duplica
  if (Test-Path $s.cmd) { Start-Process 'cmd.exe' -ArgumentList '/c', "`"$($s.cmd)`"" -WindowStyle Minimized }
}

function Desligar($k) {
  if ($k -eq 'ollama') { Stop-Process -Name 'ollama app' -Force; Stop-Process -Name 'ollama' -Force; return }
  Get-NetTCPConnection -LocalPort $servicos[$k].porta -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
}

# Um icone por servico
$icones = @{}
$menus = @{}
foreach ($k in $servicos.Keys) {
  $s = $servicos[$k]
  $menu = New-Object System.Windows.Forms.ContextMenuStrip
  $estado = New-Object System.Windows.Forms.ToolStripMenuItem 'A verificar…'
  $estado.Enabled = $false
  [void]$menu.Items.Add($estado)
  [void]$menu.Items.Add('-')
  $mLigar = New-Object System.Windows.Forms.ToolStripMenuItem 'Ligar'
  $mLigar.Tag = $k
  $mLigar.Add_Click({ Ligar $this.Tag })
  $mDesligar = New-Object System.Windows.Forms.ToolStripMenuItem 'Desligar'
  $mDesligar.Tag = $k
  $mDesligar.Add_Click({ Desligar $this.Tag })
  [void]$menu.Items.Add($mLigar)
  [void]$menu.Items.Add($mDesligar)
  if ($k -eq 'openwebui') {
    $mAbrir = New-Object System.Windows.Forms.ToolStripMenuItem 'Abrir o chat'
    $mAbrir.Add_Click({ Start-Process 'http://localhost:8080' })
    [void]$menu.Items.Add($mAbrir)
  }
  $mRegistos = New-Object System.Windows.Forms.ToolStripMenuItem 'Registos'
  $mRegistos.Add_Click({ New-Item -ItemType Directory -Force $regDir | Out-Null; Start-Process explorer.exe $regDir })
  [void]$menu.Items.Add($mRegistos)

  $ni = New-Object System.Windows.Forms.NotifyIcon
  $ni.Icon = Icone $s.letra ([System.Drawing.Color]::Gray)
  $ni.Text = "$($s.nome): a verificar"
  $ni.ContextMenuStrip = $menu
  $ni.Visible = $true
  if ($k -eq 'openwebui') { $ni.Add_DoubleClick({ Start-Process 'http://localhost:8080' }) }
  $icones[$k] = @{ ni = $ni; estado = $estado; cor = $null }
}

function Actualizar {
  foreach ($k in $servicos.Keys) {
    $s = $servicos[$k]; $i = $icones[$k]
    $ligado = Escuta $s.porta
    $cor = if ($ligado) { [System.Drawing.Color]::FromArgb(46, 160, 67) } else { [System.Drawing.Color]::FromArgb(200, 60, 50) }
    $texto = if ($ligado) { 'a correr' } else { 'parado' }
    if ($i.cor -ne $cor) {
      $old = $i.ni.Icon
      $i.ni.Icon = Icone $s.letra $cor
      if ($old) { $old.Dispose() }
      $i.cor = $cor
    }
    $i.ni.Text = "$($s.nome): $texto"
    $i.estado.Text = "Estado: $texto"
  }
}

# Mostra os icones na barra de tarefas (fora da seta "^") pondo IsPromoted=1 no registo do Windows
function Promover-Icones {
  try {
    $base = 'HKCU:\Control Panel\NotifyIconSettings'
    foreach ($k in $servicos.Keys) {
      $nome = $servicos[$k].nome
      Get-ChildItem $base -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
        if ($p -and $p.InitialTooltip -like "$nome*" -and $p.IsPromoted -ne 1) {
          Set-ItemProperty -Path $_.PSPath -Name IsPromoted -Value 1 -Type DWord -ErrorAction SilentlyContinue
        }
      }
    }
  } catch { }
}

# Arranque: liga o que estiver parado (sem duplicar)
foreach ($k in $servicos.Keys) { Ligar $k }

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 4000
$timer.Add_Tick({ Actualizar; Promover-Icones })
$timer.Start()
Actualizar
Start-Sleep -Milliseconds 800
Promover-Icones

[System.Windows.Forms.Application]::Run()

# Limpeza ao sair
$timer.Stop()
foreach ($k in $icones.Keys) { $icones[$k].ni.Visible = $false; $icones[$k].ni.Dispose() }
$mutex.ReleaseMutex()
