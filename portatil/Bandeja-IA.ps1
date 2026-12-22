# Bandeja da IA Local: um icone por servico, junto ao relogio.
# Verde = a correr, vermelho = parado. Clique direito: ligar, desligar, abrir.
# Só corre uma instancia (mutex). Arranca sozinha ao ligar o Windows.
# Se um servico cair sozinho, volta a ligá-lo (até 3 vezes em 10 minutos). Menu: 'Atualizar tudo'.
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
# Qwen4 comprimido (llama.cpp): antes so arrancava com o atalho "IA Local"; depois de reiniciar o Windows ficava parado
$cmdLlama = Join-Path $webDir 'Iniciar-qwen4-llamacpp.cmd'
if (Test-Path $cmdLlama) { $servicos['qwen4-llamacpp'] = @{ nome = 'Qwen4 rápido (llama.cpp)'; letra = 'Q'; porta = 8081; cmd = $cmdLlama } }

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

$ficheiroDesligado = Join-Path $HOME 'IA-Local-desligado.txt'
function Lista-Desligados { if (Test-Path $ficheiroDesligado) { @(Get-Content $ficheiroDesligado -ErrorAction SilentlyContinue | Where-Object { $_ }) } else { @() } }
function Marcar-Desligado($k) { $l = @(Lista-Desligados) + $k | Select-Object -Unique; Set-Content -Path $ficheiroDesligado -Value $l -Encoding ASCII }
function Limpar-Desligado($k) { $l = @(Lista-Desligados | Where-Object { $_ -ne $k }); if ($l.Count) { Set-Content -Path $ficheiroDesligado -Value $l -Encoding ASCII } else { Remove-Item $ficheiroDesligado -Force -ErrorAction SilentlyContinue } }
# Pausa do llama.cpp (Qwen4 rapido): a app pede-a antes de uma edicao de imagem pesada, para a placa ficar livre.
# O ficheiro tem a hora (segundos Unix) em que a pausa acaba; sem retoma da app, acaba sozinha.
$pausaLlama = Join-Path $HOME 'IA-Local-pausa-llama.txt'
function LlamaPausado {
  if (-not (Test-Path $pausaLlama)) { return $false }
  try { return ([long]((Get-Content $pausaLlama -Raw).Trim()) -gt [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()) } catch { return $false }
}

function Ligar($k) {
  if ($k -eq 'qwen4-llamacpp' -and (LlamaPausado)) { return }
  Limpar-Desligado $k
  if ($k -eq 'ollama') {
    if ((Test-Path $ollamaApp) -and -not (Escuta 11434)) { Start-Process $ollamaApp }
    return
  }
  $s = $servicos[$k]
  if ((Escuta $s.porta)) { return }          # ja esta a correr: nao duplica
  $nomeCmd = Split-Path $s.cmd -Leaf
  $jaCorre = Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*$nomeCmd*" }
  if ($jaCorre) { return }                   # o servico esta a arrancar: nao duplica
  if (Test-Path $s.cmd) { Start-Process 'cmd.exe' -ArgumentList '/c', "`"$($s.cmd)`"" -WindowStyle Hidden }
}

function Desligar($k) {
  if ($k -eq 'ollama') {
    Stop-Process -Name 'ollama app', 'ollama' -Force -ErrorAction SilentlyContinue
    & taskkill /F /T /IM "ollama app.exe" 2>$null | Out-Null
    & taskkill /F /T /IM ollama.exe 2>$null | Out-Null
  }
  # Tambem os que arrancaram antes de entrares na conta (tarefa de arranque) e a janela do servico
  foreach ($p in @(Get-NetTCPConnection -LocalPort $servicos[$k].porta -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)) {
    Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
    & taskkill /F /T /PID $p 2>$null | Out-Null
  }
  Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*Iniciar-$k.cmd*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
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
  $mLigar.Add_Click({ $icones[$this.Tag].manual = $false; Ligar $this.Tag })
  $mDesligar = New-Object System.Windows.Forms.ToolStripMenuItem 'Desligar'
  $mDesligar.Tag = $k
  $mDesligar.Add_Click({ $icones[$this.Tag].manual = $true; Marcar-Desligado $this.Tag; Desligar $this.Tag })
  [void]$menu.Items.Add($mLigar)
  [void]$menu.Items.Add($mDesligar)
  if ($k -eq 'openwebui') {
    $mAbrir = New-Object System.Windows.Forms.ToolStripMenuItem 'Abrir o chat'
    $mAbrir.Add_Click({ Start-Process 'http://localhost:8080' })
    [void]$menu.Items.Add($mAbrir)
  }
  $mAtualizar = New-Object System.Windows.Forms.ToolStripMenuItem 'Atualizar tudo (Open WebUI, ComfyUI, modelos)'
  $mAtualizar.Add_Click({ Atualizar-Tudo })
  [void]$menu.Items.Add($mAtualizar)
  $mTestar = New-Object System.Windows.Forms.ToolStripMenuItem 'Testar a IA (rápido, com relatório)'
  $mTestar.Add_Click({ $t = Join-Path $webDir 'Testar-IA.ps1'; if (Test-Path $t) { Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$t`"", '-Rapido' } })
  [void]$menu.Items.Add($mTestar)
  $mRegistos = New-Object System.Windows.Forms.ToolStripMenuItem 'Registos'
  $mRegistos.Add_Click({ New-Item -ItemType Directory -Force $regDir | Out-Null; Start-Process explorer.exe $regDir })
  [void]$menu.Items.Add($mRegistos)

  $ni = New-Object System.Windows.Forms.NotifyIcon
  $ni.Icon = Icone $s.letra ([System.Drawing.Color]::Gray)
  $ni.Text = "$($s.nome): a verificar"
  $ni.ContextMenuStrip = $menu
  $ni.Visible = $true
  if ($k -eq 'openwebui') { $ni.Add_DoubleClick({ Start-Process 'http://localhost:8080' }) }
  $icones[$k] = @{ ni = $ni; estado = $estado; cor = $null; visto = $false; falhas = 0; manual = $false; reinicios = @() }
}

# Instalacao/atualizacao em curso (ficheiro criado pelo Setup, com o PID dele): nao religa nada ate acabar
function Instalacao-EmCurso {
  $f = Join-Path $HOME 'IA-Local-instalacao.lock'
  if (-not (Test-Path $f)) { return $false }
  try {
    $id = [int]((Get-Content $f -Raw).Trim())
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { return $true }
  } catch { }
  Remove-Item $f -Force -ErrorAction SilentlyContinue
  return $false
}

function Actualizar {
  $emInstalacao = Instalacao-EmCurso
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

    # Reinicio automatico: so se ja esteve a correr, nao foi desligado por mim e nao ha uma atualizacao em curso
    if ($ligado) { $i.visto = $true; $i.falhas = 0 }
    elseif ($emInstalacao) { $i.falhas = 0 }
    elseif ($k -eq 'qwen4-llamacpp' -and (LlamaPausado)) { $i.falhas = 0; $i.visto = $true }   # em pausa para uma imagem: volta a ligar-se quando a pausa acabar
    elseif ((Lista-Desligados) -contains $k) { $i.falhas = 0; $i.visto = $false }   # desligado no Painel: nao voltar a ligar
    elseif ($i.visto -and -not $i.manual -and -not $script:atualizando) {
      $i.falhas++
      if ($i.falhas -ge 3) {
        $i.falhas = 0; $i.visto = $false
        $agora = Get-Date
        $i.reinicios = @($i.reinicios | Where-Object { ($agora - $_).TotalMinutes -lt 10 })
        if ($i.reinicios.Count -lt 3) {
          $i.reinicios += $agora
          Ligar $k
          Aviso-Bandeja "$($s.nome) parou e foi ligado outra vez."
        } else {
          Aviso-Bandeja "$($s.nome) continua a falhar. Abre 'Registos' no menu do icone."
        }
      }
    }
  }
}

function Aviso-Bandeja($texto) {
  try { $icones['ollama'].ni.ShowBalloonTip(6000, 'IA Local', $texto, [System.Windows.Forms.ToolTipIcon]::Info) } catch { }
}

# Atualizar tudo: para os servicos, atualiza Open WebUI, ComfyUI e modelos, e volta a liga-los
$script:atualizando = $false
$script:procAtualizar = $null
function Atualizar-Tudo {
  if ($script:atualizando) { Aviso-Bandeja 'Ja esta a atualizar. Aguarda.'; return }
  $script:atualizando = $true
  foreach ($k in $servicos.Keys) { if ($k -ne 'ollama') { try { Desligar $k } catch { } } }
  New-Item -ItemType Directory -Force $regDir | Out-Null
  $log = Join-Path $regDir 'atualizar.log'
  $ps1 = Join-Path $env:TEMP 'atualizar-ia-local.ps1'
  $corpo = @'
param($Web, $Comfy, $Log)
$ErrorActionPreference = 'Continue'
function L($t) { Add-Content $Log ("[" + (Get-Date) + "] " + $t) }
L '===== atualizacao ====='
$py = Join-Path $Web 'Scripts\python.exe'
if (Test-Path $py) { L 'Open WebUI...'; & $py -m pip install -U open-webui *>> $Log }
if (Test-Path (Join-Path $Comfy '.git')) {
  L 'ComfyUI...'
  git -C $Comfy pull --ff-only *>> $Log
  $cpy = Join-Path $Comfy 'venv\Scripts\python.exe'
  if (Test-Path $cpy) { & $cpy -m pip install -r (Join-Path $Comfy 'requirements.txt') *>> $Log }
}
$ol = Get-Command ollama -ErrorAction SilentlyContinue
if ($ol) {
  L 'Modelos de texto...'
  $nomes = & ollama list | Select-Object -Skip 1 | ForEach-Object { ($_ -split '\s+')[0] } | Where-Object { $_ -and $_ -notmatch '^qwen4-rapido' }
  foreach ($n in $nomes) { L "ollama pull $n"; & ollama pull $n *>> $Log }
}
L '===== fim ====='
'@
  Set-Content -Path $ps1 -Value $corpo -Encoding UTF8
  $script:procAtualizar = Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$ps1`"", '-Web', "`"$webDir`"", '-Comfy', "`"$(Join-Path $HOME 'ComfyUI')`"", '-Log', "`"$log`"" -WindowStyle Hidden -PassThru
  Aviso-Bandeja 'A atualizar... pode demorar varios minutos. Volto a ligar tudo no fim.'
}

function Verificar-Atualizacao {
  if ($script:atualizando -and $script:procAtualizar -and $script:procAtualizar.HasExited) {
    $script:atualizando = $false
    $script:procAtualizar = $null
    foreach ($k in $servicos.Keys) { $icones[$k].manual = $false; $icones[$k].visto = $false; Ligar $k }
    Aviso-Bandeja 'Atualizacao concluida. A ligar os servicos outra vez.'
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

# Servicos ligados antes de entrares na conta (tarefa "IA Local (ao ligar o PC)") correm fora do ambiente de trabalho.
# Os conectores abrem pastas e programas no ecra: passam para esta sessao. Os outros ficam como estao.
try {
  $minhaSessao = (Get-Process -Id $PID).SessionId
  $con = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($con) {
    $pc = Get-Process -Id $con.OwningProcess -ErrorAction SilentlyContinue
    if ($pc -and $pc.SessionId -ne $minhaSessao) {
      Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Iniciar-conectores.cmd*' -and $_.SessionId -ne $minhaSessao } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
      Stop-Process -Id $pc.Id -Force -ErrorAction SilentlyContinue
      for ($i = 0; $i -lt 10 -and (Escuta 8765); $i++) { Start-Sleep -Milliseconds 500 }
    }
  }
} catch { }

# Arranque: liga o que estiver parado (sem duplicar), menos o que foi desligado no Painel ("Desligar tudo" fica desligado
# ate carregares em Ligar, mesmo depois de reiniciar o PC)
foreach ($k in $servicos.Keys) { if ((Lista-Desligados) -notcontains $k) { Ligar $k } }

# Ligado a corrente nao adormece (escolha do instalador): o Legion Space / Vantage mudam o plano de energia e voltavam a pôr a suspensao.
# A cada 5 minutos repoe-se no plano ativo; tambem a rede ligada durante o sono, para o telemovel conseguir acordar o portatil.
$energiaMarca = Join-Path $HOME 'IA-Local-energia.txt'
$script:ticksEnergia = 74
# Os conectores podem ficar "vivos mas presos" (a porta aceita ligacoes mas nao responde): a verificacao normal
# (porta aberta) nao o via e ficavam assim ate reiniciar o portatil. A cada ~40 s pergunta-lhes algo simples;
# sem resposta 2 vezes seguidas, reinicia-os.
$script:ticksCon = 0
$script:conMudo = 0
function Vigiar-Conectores {
  $script:ticksCon++
  if ($script:ticksCon -lt 10) { return }
  $script:ticksCon = 0
  if (-not $servicos.Contains('conectores')) { return }
  # Presos = a porta continua registada como "a escutar" mas nao responde (nem a ligacao TCP, as vezes)
  if (-not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)) { $script:conMudo = 0; return }
  $ok = $false
  try {
    $rq = [System.Net.WebRequest]::Create('http://127.0.0.1:8765/ligar/info')
    $rq.Timeout = 3000; $rq.ReadWriteTimeout = 3000
    $rs = $rq.GetResponse(); $ok = ([int]$rs.StatusCode -eq 200); $rs.Close()
  } catch { $ok = $false }
  if ($ok) { $script:conMudo = 0; return }
  $script:conMudo++
  if ($script:conMudo -lt 2) { return }
  $script:conMudo = 0
  try {
    $con = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($con) { Stop-Process -Id $con.OwningProcess -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Iniciar-conectores.cmd*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 800
    Ligar 'conectores'
    $icones['conectores'].ni.ShowBalloonTip(4000, 'IA Local', 'Os conectores estavam presos e foram reiniciados.', [System.Windows.Forms.ToolTipIcon]::Info)
  } catch { }
}

function Manter-Energia {
  $script:ticksEnergia++
  if ($script:ticksEnergia -lt 75) { return }
  $script:ticksEnergia = 0
  if (-not (Test-Path $energiaMarca)) { return }
  try {
    $m = Get-Content $energiaMarca -ErrorAction SilentlyContinue
    & powercfg /change standby-timeout-ac 0 2>$null | Out-Null
    & powercfg /change hibernate-timeout-ac 0 2>$null | Out-Null
    & powercfg /setacvalueindex SCHEME_CURRENT fea3413e-7e05-4911-9a71-700331f1c294 f15576e8-98b7-4186-b944-eafa664402d9 1 2>$null | Out-Null
    & powercfg /setdcvalueindex SCHEME_CURRENT fea3413e-7e05-4911-9a71-700331f1c294 f15576e8-98b7-4186-b944-eafa664402d9 1 2>$null | Out-Null
    if ($m -contains 'tampa') { & powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0 2>$null | Out-Null }
    & powercfg /setactive SCHEME_CURRENT 2>$null | Out-Null
  } catch { }
}

# Novidades: uma vez por semana ve (em segundo plano) se ha versao nova do Basalt ou do pacote do Qwen4, e avisa
$script:novJob = $null
function Verificar-Novidades {
  $marca = Join-Path $regDir 'novidades-verificadas.txt'
  if ($script:novJob) {
    if ($script:novJob.State -in 'Completed', 'Failed', 'Stopped') {
      $msgs = @(Receive-Job $script:novJob -ErrorAction SilentlyContinue)
      Remove-Job $script:novJob -Force -ErrorAction SilentlyContinue
      $script:novJob = $null
      try { Set-Content $marca (Get-Date -Format o) } catch { }
      if ($msgs) { Aviso-Bandeja (($msgs -join ' ') + " Para instalar: corre o instalador (IA-Local-Setup.exe) ou 'Atualizar tudo'.") }
    }
    return
  }
  try { if ((Test-Path $marca) -and ((Get-Date) - [datetime](Get-Content $marca -Raw).Trim()).TotalDays -lt 7) { return } } catch { }
  $bas = Join-Path $HOME 'IA-Local-basalt'
  if (-not (Test-Path $bas)) { try { Set-Content $marca (Get-Date -Format o) } catch { }; return }
  $script:novJob = Start-Job -ArgumentList $bas -ScriptBlock {
    param($bas)
    $out = @()
    try {
      $tags = @(Get-ChildItem $bas -Directory -Filter 'motor-*' | ForEach-Object { $_.Name -replace '^motor-', '' })
      $rel = Invoke-RestMethod 'https://api.github.com/repos/jesdga95/basalt/releases/latest' -Headers @{ 'User-Agent' = 'IA-Local' } -TimeoutSec 20
      if ($rel.tag_name -and ($tags -notcontains $rel.tag_name)) { $out += "Ha uma versao nova do motor Basalt ($($rel.tag_name))." }
    } catch { }
    try {
      $pack = Get-ChildItem (Join-Path $bas 'modelos') -Filter 'Qwen4-35B-A3B-*.basalt' -ErrorAction SilentlyContinue | Select-Object -First 1
      $info = Invoke-RestMethod 'https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt' -TimeoutSec 20
      if ($pack -and $info.lastModified -and ([datetime]$info.lastModified) -gt $pack.LastWriteTime.AddDays(1)) { $out += "O pacote do Qwen4 para o Basalt foi atualizado." }
    } catch { }
    $out
  }
}

# Arquivo de registos: uma vez por dia, os ficheiros grandes (comfyui.log, qwen4-llamacpp.log, etc.) vao para
# 'arquivo' (copia o conteudo e esvazia o original no sitio: o servico que esta a escrever continua sem precisar
# de reiniciar) para nao crescerem sem fim ao fim de meses de uso diario. Arquivos com mais de 60 dias sao apagados.
$script:arqMarca = Join-Path $regDir 'arquivo-feito.txt'
function Arquivar-Registos {
  try { if ((Test-Path $script:arqMarca) -and ((Get-Date) - [datetime](Get-Content $script:arqMarca -Raw).Trim()).TotalDays -lt 1) { return } } catch { }
  try { Set-Content $script:arqMarca (Get-Date -Format o) } catch { return }
  $arqDir = Join-Path $regDir 'arquivo'
  try { New-Item -ItemType Directory -Force $arqDir | Out-Null } catch { return }
  $limite = 15MB
  Get-ChildItem $regDir -File -Include *.log, *.jsonl -ErrorAction SilentlyContinue | Where-Object { $_.Length -gt $limite } | ForEach-Object {
    $destino = Join-Path $arqDir ("{0}-{1}{2}" -f $_.BaseName, (Get-Date -Format 'yyyyMMdd-HHmmss'), $_.Extension)
    try {
      Copy-Item $_.FullName $destino -Force
      Clear-Content $_.FullName -ErrorAction Stop   # esvazia no sitio: quem escreve (modo 'acrescentar') continua do fim, agora vazio
    } catch { }
  }
  Get-ChildItem $arqDir -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-60) } | Remove-Item -Force -ErrorAction SilentlyContinue
}

# Voltar ao Basalt: se o Qwen4 ficou no llama.cpp de reserva (a placa estava cheia quando o Basalt tentou arrancar),
# a cada 5 minutos ve se esta tudo parado (sem resposta a ser escrita, sem imagem na fila) e volta a por o Basalt.
# Se o Basalt voltar a cair para a reserva, espera cada vez mais tempo (ate 2 horas) antes de tentar outra vez.
$script:basaltProx = (Get-Date).AddMinutes(5)
$script:basaltEspera = 5
function Voltar-Basalt {
  if ((Get-Date) -lt $script:basaltProx) { return }
  $script:basaltProx = (Get-Date).AddMinutes($script:basaltEspera)
  $psB = Join-Path $webDir 'Iniciar-Basalt.ps1'
  if (-not (Test-Path $psB)) { return }
  if ($script:atualizando -or (Instalacao-EmCurso) -or (LlamaPausado) -or ((Lista-Desligados) -contains 'qwen4-llamacpp')) { return }
  $c = Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $c) { return }
  $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
  if (-not $p) { return }
  if ($p.ProcessName -ne 'llama-server') { $script:basaltEspera = 5; return }   # ja e o Basalt
  try { $sl = Invoke-RestMethod 'http://127.0.0.1:8081/slots' -TimeoutSec 3; if (@($sl | Where-Object { $_.is_processing }).Count) { return } } catch { }
  $lg = Join-Path $regDir 'qwen4-llamacpp.log'
  if ((Test-Path $lg) -and ((Get-Date) - (Get-Item $lg).LastWriteTime).TotalMinutes -lt 3) { return }   # usado ha pouco
  try { $q = Invoke-RestMethod 'http://127.0.0.1:8188/queue' -TimeoutSec 3; if (@($q.queue_running).Count -or @($q.queue_pending).Count) { return } } catch { }
  Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match 'Iniciar-qwen4-llamacpp-llama\.cmd' } |
    ForEach-Object { & taskkill /F /T /PID $_.ProcessId 2>$null | Out-Null }
  Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
  for ($i = 0; $i -lt 20 -and (Escuta 8081); $i++) { Start-Sleep -Milliseconds 500 }
  $icones['qwen4-llamacpp'].visto = $false
  Ligar 'qwen4-llamacpp'
  $script:basaltEspera = [Math]::Min($script:basaltEspera * 2, 120)
  Aviso-Bandeja 'Qwen4: a voltar ao motor Basalt (2-3x mais rapido). Demora cerca de 1 minuto.'
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 4000
$timer.Add_Tick({ Verificar-Atualizacao; Actualizar; Promover-Icones; Manter-Energia; Vigiar-Conectores; if ($icones.Contains('qwen4-llamacpp')) { try { Voltar-Basalt } catch { } }; try { Verificar-Novidades } catch { }; try { Arquivar-Registos } catch { } })
$timer.Start()
Actualizar
Start-Sleep -Milliseconds 800
Promover-Icones

[System.Windows.Forms.Application]::Run()

# Limpeza ao sair
$timer.Stop()
foreach ($k in $icones.Keys) { $icones[$k].ni.Visible = $false; $icones[$k].ni.Dispose() }
$mutex.ReleaseMutex()
