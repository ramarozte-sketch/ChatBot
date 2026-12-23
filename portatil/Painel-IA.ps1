# Painel da IA Local: estado dos servicos, ligar/desligar e acesso ao chat.
# Abre com o atalho "Painel IA Local" no ambiente de trabalho.
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms

$ErrorActionPreference = 'SilentlyContinue'
$webDir = Join-Path $HOME 'open-webui'
$regDir = Join-Path $HOME 'IA-Local-registos'
$ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'

$servicos = [ordered]@{
  ollama     = @{ nome = 'Modelos de texto'; sub = 'Ollama · chat, código e visão'; porta = 11434; log = (Join-Path $env:LOCALAPPDATA 'Ollama\server.log') }
  openwebui  = @{ nome = 'Chat'; sub = 'Open WebUI · porta 8080'; porta = 8080; cmd = (Join-Path $webDir 'Iniciar-openwebui.cmd'); log = (Join-Path $regDir 'openwebui.log') }
  comfyui    = @{ nome = 'Imagens'; sub = 'ComfyUI · porta 8188'; porta = 8188; cmd = (Join-Path $webDir 'Iniciar-comfyui.cmd'); log = (Join-Path $regDir 'comfyui.log') }
  conectores = @{ nome = 'Conectores e voz'; sub = 'Tesla, casa, GitHub, ficheiros · porta 8765'; porta = 8765; cmd = (Join-Path $webDir 'Iniciar-conectores.cmd'); log = (Join-Path $regDir 'conectores.log') }
  funnel     = @{ nome = 'Acesso de fora'; sub = 'Tailscale Funnel · Cockpit e telemóvel fora de casa'; porta = 0 }
}
$ficheiroDesligado = Join-Path $HOME 'IA-Local-desligado.txt'
function Lista-Desligados { if (Test-Path $ficheiroDesligado) { @(Get-Content $ficheiroDesligado -ErrorAction SilentlyContinue | Where-Object { $_ }) } else { @() } }
function Marcar-Desligado($k) { $l = @(Lista-Desligados) + $k | Select-Object -Unique; Set-Content -Path $ficheiroDesligado -Value $l -Encoding ASCII }
function Limpar-Desligado($k) { $l = @(Lista-Desligados | Where-Object { $_ -ne $k }); if ($l.Count) { Set-Content -Path $ficheiroDesligado -Value $l -Encoding ASCII } else { Remove-Item $ficheiroDesligado -Force -ErrorAction SilentlyContinue } }
$arranque = @{}   # servico -> hora a que foi ligado (para mostrar "a arrancar")

# ---------------------------------------------------------------- Interface
$cards = ''
foreach ($k in $servicos.Keys) {
  $s = $servicos[$k]
  $cards += @"
  <Border Style="{StaticResource Card}">
    <Grid>
      <Grid.ColumnDefinitions><ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
      <Grid Width="14" Height="14" Margin="2,0,16,0" VerticalAlignment="Center">
        <Ellipse x:Name="halo_$k" Width="14" Height="14" Fill="#33888888"/>
        <Ellipse x:Name="dot_$k" Width="8" Height="8" Fill="#888888"/>
      </Grid>
      <StackPanel Grid.Column="1" VerticalAlignment="Center">
        <TextBlock Text="$($s.nome)" FontSize="15" FontWeight="SemiBold" Foreground="{StaticResource Fg}"/>
        <TextBlock Text="$($s.sub)" FontSize="12" Foreground="{StaticResource Mut}" Margin="0,2,0,0"/>
        <TextBlock x:Name="st_$k" Text="A verificar…" FontSize="12" Foreground="{StaticResource Mut}" Margin="0,4,0,0"/>
      </StackPanel>
      <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center">
        <Button x:Name="log_$k" Content="Registo" Style="{StaticResource Ghost}" Margin="0,0,6,0"/>
        <Button x:Name="tg_$k" Content="Ligar" Style="{StaticResource Toggle}" Width="92"/>
      </StackPanel>
    </Grid>
  </Border>
"@
}

[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="IA Local" Width="1140" Height="700" MinWidth="900" MinHeight="560"
        WindowStartupLocation="CenterScreen" Background="#161514" FontFamily="Segoe UI Variable Display, Segoe UI">
  <Window.Resources>
    <SolidColorBrush x:Key="Fg" Color="#F3F1EA"/>
    <SolidColorBrush x:Key="Mut" Color="#A19E95"/>
    <SolidColorBrush x:Key="Acc" Color="#D97757"/>
    <Style x:Key="Card" TargetType="Border">
      <Setter Property="Background" Value="#22211F"/>
      <Setter Property="BorderBrush" Value="#2F2D2A"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="CornerRadius" Value="14"/>
      <Setter Property="Padding" Value="18,11"/>
      <Setter Property="Margin" Value="0,0,0,9"/>
    </Style>
    <Style x:Key="Base" TargetType="Button">
      <Setter Property="Foreground" Value="#F3F1EA"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Padding" Value="14,8"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="b" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="{TemplateBinding BorderThickness}" CornerRadius="10" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="b" Property="Opacity" Value="0.85"/></Trigger>
              <Trigger Property="IsPressed" Value="True"><Setter TargetName="b" Property="Opacity" Value="0.7"/></Trigger>
              <Trigger Property="IsEnabled" Value="False"><Setter TargetName="b" Property="Opacity" Value="0.4"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Primary" TargetType="Button" BasedOn="{StaticResource Base}">
      <Setter Property="Background" Value="#D97757"/><Setter Property="BorderThickness" Value="0"/>
    </Style>
    <Style x:Key="Toggle" TargetType="Button" BasedOn="{StaticResource Base}">
      <Setter Property="Background" Value="#2E2C29"/><Setter Property="BorderBrush" Value="#3A3834"/><Setter Property="BorderThickness" Value="1"/>
    </Style>
    <Style x:Key="Ghost" TargetType="Button" BasedOn="{StaticResource Base}">
      <Setter Property="Background" Value="Transparent"/><Setter Property="BorderThickness" Value="0"/>
      <Setter Property="Foreground" Value="#A19E95"/><Setter Property="FontWeight" Value="Normal"/><Setter Property="Padding" Value="10,8"/>
    </Style>
    <Style x:Key="Lbl" TargetType="TextBlock">
      <Setter Property="FontSize" Value="10"/><Setter Property="Foreground" Value="#A19E95"/>
    </Style>
  </Window.Resources>
  <Grid Margin="28,22,28,20">
    <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>

    <Grid Margin="0,0,0,16">
      <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
      <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
        <StackPanel Orientation="Horizontal">
          <Image x:Name="logoOrbe" Width="40" Height="40" Margin="0,0,10,0" VerticalAlignment="Center"/>
          <TextBlock FontSize="30" FontWeight="SemiBold" VerticalAlignment="Center" Foreground="{StaticResource Fg}"><Run Text="Chatbot "/><Run Text="IA" Foreground="#A78BFA"/></TextBlock>
        </StackPanel>
        <TextBlock x:Name="resumo" Text="A verificar os serviços…" FontSize="14" Foreground="{StaticResource Mut}" Margin="18,0,0,4" VerticalAlignment="Bottom"/>
      </StackPanel>
      <Button x:Name="abrir" Grid.Column="1" Content="Abrir o chat  ↗" Style="{StaticResource Primary}" Padding="20,11" VerticalAlignment="Center"/>
    </Grid>

    <Grid Grid.Row="1">
      <Grid.ColumnDefinitions><ColumnDefinition Width="330"/><ColumnDefinition Width="24"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>

      <ScrollViewer VerticalScrollBarVisibility="Auto">
        <StackPanel>
          <TextBlock Text="MÁQUINA" FontSize="11" Foreground="{StaticResource Mut}" Margin="4,0,0,8"/>
          <Border Style="{StaticResource Card}" Padding="18,14">
            <StackPanel>
              <TextBlock Text="PLACA GRÁFICA" Style="{StaticResource Lbl}"/>
              <StackPanel Orientation="Horizontal" Margin="0,2,0,0">
                <TextBlock x:Name="gpu" Text="—" FontSize="22" Foreground="{StaticResource Fg}"/>
                <TextBlock x:Name="gpu2" Text="" FontSize="12" Foreground="{StaticResource Mut}" Margin="12,0,0,4" VerticalAlignment="Bottom"/>
              </StackPanel>
              <Border Height="4" CornerRadius="2" Background="#33302C" Margin="0,8,0,14">
                <Border x:Name="vram" Height="4" CornerRadius="2" Background="#D97757" HorizontalAlignment="Left" Width="0"/>
              </Border>
              <Grid>
                <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
                <StackPanel>
                  <TextBlock Text="MEMÓRIA" Style="{StaticResource Lbl}"/>
                  <TextBlock x:Name="ram" Text="—" FontSize="16" Foreground="{StaticResource Fg}" Margin="0,2,0,0"/>
                  <TextBlock x:Name="cpu" Text="" FontSize="11" Foreground="{StaticResource Mut}"/>
                </StackPanel>
                <StackPanel Grid.Column="1">
                  <TextBlock Text="ENERGIA" Style="{StaticResource Lbl}"/>
                  <TextBlock x:Name="energia" Text="—" FontSize="13" Foreground="{StaticResource Fg}" Margin="0,4,0,0" TextWrapping="Wrap"/>
                </StackPanel>
              </Grid>
              <TextBlock Text="MODELO CARREGADO" Style="{StaticResource Lbl}" Margin="0,14,0,0"/>
              <TextBlock x:Name="modelo" Text="nenhum" FontSize="13" Foreground="{StaticResource Fg}" Margin="0,3,0,0" TextWrapping="Wrap"/>
            </StackPanel>
          </Border>

          <TextBlock Text="LIGAR O TELEMÓVEL" FontSize="11" Foreground="{StaticResource Mut}" Margin="4,10,0,8"/>
          <Border Style="{StaticResource Card}" Padding="18,12">
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition Width="Auto"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
              <Border x:Name="qrCaixa" Width="132" Height="132" Background="White" CornerRadius="8" Padding="4" Margin="0,0,16,0" Cursor="Hand" ToolTip="Clica para ampliar">
                <Image x:Name="qrImg" Stretch="Uniform" RenderOptions.BitmapScalingMode="NearestNeighbor"/>
              </Border>
              <StackPanel Grid.Column="1" VerticalAlignment="Center">
                <TextBlock Text="1. Abre a app Chat Local" FontSize="12" Foreground="{StaticResource Fg}"/>
                <TextBlock Text="2. Definições › Ler código QR do portátil, ou escreve o código:" FontSize="12" Foreground="{StaticResource Mut}" TextWrapping="Wrap" Margin="0,2,0,6"/>
                <TextBlock x:Name="codigo" Text="— — —" FontSize="30" FontFamily="Consolas" Foreground="{StaticResource Fg}"/>
                <TextBlock Text="Na rede de casa. Cada código só serve uma vez; aparece outro depois de usado." FontSize="11" Foreground="{StaticResource Mut}" TextWrapping="Wrap" Margin="0,4,0,0"/>
              </StackPanel>
            </Grid>
          </Border>

          <TextBlock Text="AÇÕES" FontSize="11" Foreground="{StaticResource Mut}" Margin="4,10,0,8"/>
          <UniformGrid Columns="2">
            <Button x:Name="ligarTudo" Content="Ligar tudo" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="desligarTudo" Content="Desligar tudo" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
            <Button x:Name="libertar" Content="Libertar a placa" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="qr" Content="Código QR" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
            <Button x:Name="registos" Content="Pasta de registos" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="diag" Content="Diagnóstico" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
            <Button x:Name="monitor" Content="Monitor IA Local" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="ficheirosGerados" Content="Ficheiros gerados pela IA" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
            <Button x:Name="conectoresEscolher" Content="Escolher conectores" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="atividade" Content="Ver e parar pedidos" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
            <Button x:Name="alteracoes" Content="Anular alterações" Style="{StaticResource Toggle}" Margin="0,0,6,8"/>
            <Button x:Name="notas" Content="Notas e listas" Style="{StaticResource Toggle}" Margin="0,0,0,8"/>
          </UniformGrid>
          <TextBlock x:Name="msg" Text="" FontSize="12" Foreground="{StaticResource Acc}" Margin="4,6,0,0" TextWrapping="Wrap"/>
        </StackPanel>
      </ScrollViewer>

      <DockPanel Grid.Column="2">
        <TextBlock DockPanel.Dock="Top" Text="SERVIÇOS" FontSize="11" Foreground="{StaticResource Mut}" Margin="4,0,0,8"/>
        <ScrollViewer VerticalScrollBarVisibility="Auto">
          <StackPanel>
            $cards
          </StackPanel>
        </ScrollViewer>
      </DockPanel>
    </Grid>

    <TextBlock x:Name="enderecos" Grid.Row="2" Text="" FontSize="11" Foreground="{StaticResource Mut}" Margin="4,12,0,0" TextWrapping="Wrap"/>
  </Grid>
</Window>
"@

$win = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
# Cabe sempre no ecra (formato horizontal, ate 92% da area util)
$wa = [Windows.SystemParameters]::WorkArea
$win.Width = [Math]::Min($win.Width, $wa.Width * 0.92)
$win.Height = [Math]::Min($win.Height, $wa.Height * 0.92)
$win.MinWidth = [Math]::Min($win.MinWidth, $win.Width)
$win.MinHeight = [Math]::Min($win.MinHeight, $win.Height)
function E($n) { $win.FindName($n) }
# Logotipo Chatbot IA (Orbe) no cabecalho e no icone da janela
try {
  $orbeF = Join-Path $PSScriptRoot 'marca\chatbot-ia-orbe.png'
  if (Test-Path $orbeF) {
    $bi = New-Object System.Windows.Media.Imaging.BitmapImage
    $bi.BeginInit(); $bi.UriSource = New-Object Uri($orbeF); $bi.CacheOption = 'OnLoad'; $bi.EndInit()
    (E 'logoOrbe').Source = $bi
    $win.Icon = $bi
  }
} catch { }

# QR de ligacao do telemovel: mostra a imagem guardada pelo instalador dentro do painel
$script:qrPng = Join-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local') 'Ligar telemovel.png'
function Carregar-QR {
  try {
    if (Test-Path $script:qrPng) {
      $bi = New-Object System.Windows.Media.Imaging.BitmapImage
      $bi.BeginInit(); $bi.CacheOption = 'OnLoad'; $bi.UriSource = New-Object Uri($script:qrPng); $bi.EndInit(); $bi.Freeze()
      (E 'qrImg').Source = $bi
    }
  } catch { }
}

# ---------------------------------------------------------------- Acoes
function Mensagem($t) { (E 'msg').Text = $t }

function A-Escutar($porta) {
  $c = New-Object Net.Sockets.TcpClient
  try { $iar = $c.BeginConnect('127.0.0.1', $porta, $null, $null); $ok = $iar.AsyncWaitHandle.WaitOne(150) -and $c.Connected; return $ok }
  catch { return $false } finally { $c.Close() }
}

function Parar-Porta($porta) {
  # Para o processo que usa a porta e a arvore dele; tambem os que arrancaram antes de entrares na conta (tarefa de arranque),
  # que o Stop-Process as vezes nao consegue parar. Espera ate a porta ficar livre (max. 6 s).
  for ($t = 0; $t -lt 3; $t++) {
    $pids = @(Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
    if (-not $pids) { return $true }
    foreach ($p in $pids) {
      Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
      & taskkill /F /T /PID $p 2>$null | Out-Null
    }
    for ($i = 0; $i -lt 10 -and (Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 200 }
  }
  return -not (Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue)
}

function Parar-Janela($id) {
  # A janela "IA Local - ..." do servico (cmd) tambem fecha
  Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*Iniciar-$id.cmd*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Funnel-Ativo {
  if (-not (Test-Path $ts)) { return $false }
  return ((& $ts funnel status 2>$null | Out-String) -match 'https://')
}

function Ligar($k) {
  Limpar-Desligado $k
  $arranque[$k] = Get-Date
  switch ($k) {
    'ollama' { if (Test-Path $ollamaApp) { Start-Process $ollamaApp } }
    'funnel' {
      if (-not (Test-Path $ts)) { Mensagem 'O Tailscale não está instalado.'; return }
      Start-Process $ts -ArgumentList 'funnel', '--bg', '8080' -WindowStyle Hidden -Wait
      Start-Process $ts -ArgumentList 'funnel', '--bg', '--set-path', '/mcp', 'http://127.0.0.1:8765/mcp' -WindowStyle Hidden -Wait
      Start-Process $ts -ArgumentList 'funnel', '--bg', '--set-path', '/tts', 'http://127.0.0.1:8765/tts' -WindowStyle Hidden -Wait
      Start-Process $ts -ArgumentList 'funnel', '--bg', '--set-path', '/estado', 'http://127.0.0.1:8765/estado' -WindowStyle Hidden -Wait
      Start-Process $ts -ArgumentList 'funnel', '--bg', '--set-path', '/stt', 'http://127.0.0.1:8765/stt' -WindowStyle Hidden -Wait
    }
    default {
      $c = $servicos[$k].cmd
      if (Test-Path $c) { Start-Process 'cmd.exe' -ArgumentList '/c', "`"$c`"" -WindowStyle Minimized }
      else { Mensagem "Falta $c — corre 'Reparar IA Local'."; return }
    }
  }
  Mensagem "$($servicos[$k].nome): a ligar…"
}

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
function Desligar($k) {
  Marcar-Desligado $k   # a bandeja nao o volta a ligar sozinha
  $arranque.Remove($k)
  switch ($k) {
    'ollama' {
      Stop-Process -Name 'ollama app', 'ollama' -Force -ErrorAction SilentlyContinue
      & taskkill /F /T /IM "ollama app.exe" 2>$null | Out-Null
      & taskkill /F /T /IM ollama.exe 2>$null | Out-Null
      Parar-Porta 11434 | Out-Null
    }
    'funnel' { if (Test-Path $ts) { Start-Process $ts -ArgumentList 'funnel', 'reset' -WindowStyle Hidden -Wait } }
    default { Parar-Porta $servicos[$k].porta | Out-Null; Parar-Janela $k }
  }
  # Arrancado antes de entrares na conta (sessao 0): o Windows nao deixa fecha-lo daqui; a tarefa do sistema fecha-o
  # (fecha tambem os outros da sessao 0, que a bandeja volta a ligar ja na tua sessao)
  if ($k -ne 'funnel' -and (A-Escutar $servicos[$k].porta)) { [void](Libertar-Sessao0); Parar-Porta $servicos[$k].porta | Out-Null }
  if ($k -ne 'funnel' -and (A-Escutar $servicos[$k].porta)) { Mensagem "$($servicos[$k].nome): nao consegui desligar (ve IA-Local-registos\desligar.log)."; return }
  Mensagem "$($servicos[$k].nome): desligado."
}

function Ativo($k) {
  if ($k -eq 'funnel') { return $script:funnelAtivo }
  return (A-Escutar $servicos[$k].porta)
}

# ---------------------------------------------------------------- Atualizacao
$verde = [Windows.Media.BrushConverter]::new().ConvertFrom('#4CAF7A')
$ambar = [Windows.Media.BrushConverter]::new().ConvertFrom('#E0A84F')
$cinza = [Windows.Media.BrushConverter]::new().ConvertFrom('#77736B')
$script:funnelAtivo = $false
$script:ciclo = 0

function Atualizar {
  $script:ciclo++
  if ($script:ciclo % 5 -eq 1) { $script:funnelAtivo = Funnel-Ativo }
  $ligados = 0
  foreach ($k in $servicos.Keys) {
    $on = Ativo $k
    $aArrancar = (-not $on) -and $arranque.ContainsKey($k) -and (((Get-Date) - $arranque[$k]).TotalMinutes -lt 5)
    $cor = if ($on) { $verde } elseif ($aArrancar) { $ambar } else { $cinza }
    (E "dot_$k").Fill = $cor
    $h = $cor.Clone(); $h.Opacity = 0.25; (E "halo_$k").Fill = $h
    (E "st_$k").Text = if ($on) { 'A funcionar' } elseif ($aArrancar) { 'A arrancar…' } else { 'Desligado' }
    (E "tg_$k").Content = if ($on -or $aArrancar) { 'Desligar' } else { 'Ligar' }
    if ($on) { $ligados++; $arranque.Remove($k) }
  }
  (E 'resumo').Text = if ($ligados -eq $servicos.Count) { 'Tudo a funcionar' } else { "$ligados de $($servicos.Count) serviços ligados" }
  (E 'abrir').IsEnabled = (A-Escutar 8080)
  $cf = Join-Path $HOME 'conectores\codigo-ligacao.txt'
  $c6 = if ((Test-Path $cf) -and (A-Escutar 8765)) { (Get-Content $cf -Raw).Trim() } else { '' }
  (E 'codigo').Text = if ($c6.Length -eq 6) { $c6.Substring(0,3) + ' ' + $c6.Substring(3) } else { 'liga os conectores' }

  if ($script:ciclo % 2 -eq 1) {
    $g = & nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1
    if ($g) {
      $p = $g.Split(',') | ForEach-Object { $_.Trim() }
      (E 'gpu').Text = "$($p[1]) %"
      (E 'gpu2').Text = "$([math]::Round([double]$p[2]/1024,1)) / $([math]::Round([double]$p[3]/1024,1)) GB · $([math]::Round([double]$p[4])) °C"
      $largura = ((E 'vram').Parent.ActualWidth)
      if ($largura -gt 0) { (E 'vram').Width = $largura * [double]$p[2] / [double]$p[3] }
    }
    $os = Get-CimInstance Win32_OperatingSystem
    if ($os) {
      $usada = ($os.TotalVisibleMemorySize - $os.FreePhysicalMemory) / 1MB
      (E 'ram').Text = "$([math]::Round($usada,1)) / $([math]::Round($os.TotalVisibleMemorySize/1MB,0)) GB"
    }
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    (E 'cpu').Text = "CPU $([math]::Round($cpu)) %"
    try {
      $ps = Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 1
      $nomes = @($ps.models | ForEach-Object { $_.name })
      (E 'modelo').Text = if ($nomes.Count) { $nomes -join "`n" } else { 'nenhum' }
    } catch { (E 'modelo').Text = '—' }
    $bat = Get-CimInstance Win32_Battery | Select-Object -First 1
    if ($bat) { (E 'energia').Text = "Bateria $($bat.EstimatedChargeRemaining) %" + $(if ($bat.BatteryStatus -eq 2) { "`nà corrente" } else { "`nsem corrente" }) }
  }
}

# ---------------------------------------------------------------- Ligacoes dos botoes
foreach ($k in $servicos.Keys) {
  (E "tg_$k").Add_Click({ param($s, $e) $id = $s.Name.Substring(3); if ((E "tg_$id").Content -eq 'Ligar') { Ligar $id } else { Desligar $id }; Atualizar })
  (E "log_$k").Add_Click({ param($s, $e) $id = $s.Name.Substring(4)
    if ($id -eq 'funnel') { Start-Process 'powershell' -ArgumentList '-NoExit', '-Command', "& '$ts' funnel status" }
    elseif (Test-Path $servicos[$id].log) { Start-Process 'notepad.exe' $servicos[$id].log }
    else { Mensagem 'Ainda não há registo deste serviço.' } })
}
(E 'abrir').Add_Click({ Start-Process 'http://localhost:8080' })
(E 'ligarTudo').Add_Click({
  foreach ($k in $servicos.Keys) { if (-not (Ativo $k)) { Ligar $k } }
  # Qwen4 rapido (llama.cpp)
  Limpar-Desligado 'qwen4-llamacpp'
  $cl = Join-Path $webDir 'Iniciar-qwen4-llamacpp.cmd'
  if ((Test-Path $cl) -and -not (A-Escutar 8081)) { Start-Process 'cmd.exe' -ArgumentList '/c', "`"$cl`"" -WindowStyle Minimized }
  Mensagem 'A ligar tudo… o chat demora 1-2 minutos.'; Atualizar
})
# Desligar tudo: mata as arvores de processos a partir das janelas dos servicos (cmd) e pelos nomes dos programas, depois o
# que ainda estiver a escutar nas portas; se o Windows recusar (processos de administrador), repete como administrador.
# Escreve tudo em IA-Local-registos\desligar.log.
$script:portasIA = [ordered]@{ 'Chat' = 8080; 'Imagens' = 8188; 'Conectores' = 8765; 'Modelos de texto' = 11434; 'Qwen4 rapido' = 8081 }
function LogD($t) { try { New-Item -ItemType Directory -Force $regDir | Out-Null; Add-Content (Join-Path $regDir 'desligar.log') ('[' + (Get-Date -Format s) + '] ' + $t) } catch { } }
function Matar($id, $porque) {
  $o = (& taskkill /F /T /PID $id 2>&1 | Out-String).Trim()
  if ($LASTEXITCODE -ne 0) { try { Stop-Process -Id $id -Force -ErrorAction Stop; $o += ' | Stop-Process ok' } catch { $o += " | Stop-Process: $($_.Exception.Message)" } }
  LogD "  $porque PID $id -> $o"
}
function Processos-IA {
  # Janelas dos servicos (Iniciar-*.cmd, incluindo as de reserva do Qwen4) e os programas que eles arrancam
  $todos = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
  $janelas = $todos | Where-Object { $_.Name -eq 'cmd.exe' -and $_.CommandLine -match 'Iniciar-(openwebui|comfyui|conectores|qwen4)[^\\]*\.cmd' }
  $progs = $todos | Where-Object {
    $_.Name -in @('llama-server.exe', 'basalt.exe', 'ollama.exe', 'ollama app.exe') -or
    ($_.Name -match '^(python|pythonw|uv|open-webui)\.exe$' -and $_.CommandLine -match 'open[-_]webui|ComfyUI|conectores\\server\.py|serve\.server|basalt|llama') }
  return @($janelas) + @($progs)
}
function Portas-Ocupadas { @($script:portasIA.Keys | Where-Object { A-Escutar $script:portasIA[$_] }) }
function Desligar-Tudo {
  LogD '===== Desligar tudo ====='
  foreach ($k in @('openwebui', 'comfyui', 'conectores', 'ollama', 'qwen4-llamacpp')) { Marcar-Desligado $k }
  if (Test-Path $ts) { try { $p = Start-Process $ts -ArgumentList 'funnel', 'reset' -WindowStyle Hidden -PassThru; [void]$p.WaitForExit(8000) } catch { } }
  # 1) primeiro a Ollama app (senao volta a arrancar o ollama serve), depois as janelas (arvore inteira) e os programas
  Get-Process -Name 'ollama app' -ErrorAction SilentlyContinue | ForEach-Object { Matar $_.Id 'ollama app' }
  foreach ($p in (Processos-IA)) { if (Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue) { Matar $p.ProcessId $p.Name } }
  # 2) o que ainda escuta nas portas (por exemplo arrancado de outra forma)
  for ($volta = 0; $volta -lt 2; $volta++) {
    foreach ($n in (Portas-Ocupadas)) {
      foreach ($id in @(Get-NetTCPConnection -LocalPort $script:portasIA[$n] -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)) {
        if ($id -gt 4) { Matar $id "porta $($script:portasIA[$n]) ($n)" }
      }
    }
    for ($i = 0; $i -lt 15 -and (Portas-Ocupadas); $i++) { Start-Sleep -Milliseconds 200 }
  }
  $ainda = @(Portas-Ocupadas)
  # 3) o Windows recusou ("Acesso negado"): sao servicos arrancados antes de entrares na conta (sessao 0) -> tarefa do sistema
  if ($ainda) {
    LogD ("Ainda a correr: " + ($ainda -join ', ') + ' -> tarefa IA Local (libertar servicos)')
    if (Libertar-Sessao0) { for ($i = 0; $i -lt 25 -and (Portas-Ocupadas); $i++) { Start-Sleep -Milliseconds 200 } } else { LogD 'Tarefa de libertar nao existe ou foi recusada' }
    $ainda = @(Portas-Ocupadas)
  }
  # 4) ultimo recurso: repete como administrador, com um so pedido
  if ($ainda) {
    LogD ("Ainda a correr: " + ($ainda -join ', ') + ' -> a repetir como administrador')
    $ids = @()
    foreach ($n in $ainda) { $ids += @(Get-NetTCPConnection -LocalPort $script:portasIA[$n] -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique) }
    $ids += @(Processos-IA | Select-Object -ExpandProperty ProcessId)
    $ids = @($ids | Where-Object { $_ -gt 4 } | Select-Object -Unique)
    if ($ids) {
      $cmdAdm = ($ids | ForEach-Object { "taskkill /F /T /PID $_ 2>`$null | Out-Null" }) -join '; '
      $cmdAdm += "; taskkill /F /T /IM llama-server.exe 2>`$null | Out-Null; taskkill /F /T /IM basalt.exe 2>`$null | Out-Null; taskkill /F /T /IM ollama.exe 2>`$null | Out-Null"
      try {
        $pa = Start-Process powershell -Verb RunAs -WindowStyle Hidden -PassThru -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $cmdAdm
        [void]$pa.WaitForExit(20000)
      } catch { LogD "Administrador recusado: $($_.Exception.Message)" }
      for ($i = 0; $i -lt 25 -and (Portas-Ocupadas); $i++) { Start-Sleep -Milliseconds 200 }
      $ainda = @(Portas-Ocupadas)
    }
  }
  foreach ($n in $ainda) {
    $id = Get-NetTCPConnection -LocalPort $script:portasIA[$n] -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess
    $pr = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
    LogD "FALHOU $n (porta $($script:portasIA[$n])): PID $id $($pr.Name) $($pr.CommandLine)"
  }
  if (-not $ainda) { LogD 'Tudo desligado.' }
  $arranque.Clear()
  return $ainda
}

(E 'desligarTudo').Add_Click({
  $r = [Windows.MessageBox]::Show('Desligar o chat, as imagens, os conectores, os modelos e o acesso de fora?', 'IA Local', 'YesNo', 'Question')
  if ($r -eq 'Yes') {
    Mensagem 'A desligar tudo…'
    [System.Windows.Forms.Application]::DoEvents()
    $ainda = @(Desligar-Tudo)
    if ($ainda) { Mensagem ("Nao consegui desligar: " + ($ainda -join ', ') + ". Os detalhes estao em IA-Local-registos\desligar.log (envia-o ao Claude).") }
    else { Mensagem 'Tudo desligado. Nada volta a ligar sozinho ate carregares em Ligar.' }
    Atualizar
  }
})
(E 'ficheirosGerados').Add_Click({
  try { $tk = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token; Start-Process "http://localhost:8765/estado/aba-ficheiros?k=$tk" }
  catch { Mensagem 'Nao consegui abrir os ficheiros: corre Reparar IA Local.' }
})
function Abrir-Pagina($pag) {
  try { $tk = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token; Start-Process "http://localhost:8765/estado/$($pag)?k=$tk" }
  catch { Mensagem 'Nao consegui abrir a pagina: corre Reparar IA Local.' }
}
(E 'conectoresEscolher').Add_Click({ Abrir-Pagina 'definicoes' })
(E 'atividade').Add_Click({ Abrir-Pagina 'atividade' })
(E 'alteracoes').Add_Click({ Abrir-Pagina 'alteracoes' })
(E 'notas').Add_Click({ Abrir-Pagina 'notas' })
(E 'monitor').Add_Click({
  try { $tk = [string](Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json).token; Start-Process "http://localhost:8765/estado/monitor?k=$tk" }
  catch { Mensagem 'Nao consegui abrir o monitor: corre Reparar IA Local.' }
})
(E 'libertar').Add_Click({
  try { (Invoke-RestMethod 'http://127.0.0.1:11434/api/ps' -TimeoutSec 2).models | ForEach-Object {
      Invoke-RestMethod 'http://127.0.0.1:11434/api/generate' -Method Post -ContentType 'application/json' -Body (@{ model = $_.name; keep_alive = 0 } | ConvertTo-Json) -TimeoutSec 20 | Out-Null } } catch { }
  try { Invoke-RestMethod 'http://127.0.0.1:8188/free' -Method Post -ContentType 'application/json' -Body '{"unload_models":true,"free_memory":true}' -TimeoutSec 5 | Out-Null } catch { }
  Mensagem 'Memória da placa gráfica libertada.'; Atualizar
})
(E 'qrCaixa').Add_MouseLeftButtonUp({ if (Test-Path $script:qrPng) { Start-Process $script:qrPng } })
(E 'qr').Add_Click({ $q = Join-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local') 'Ligar telemovel.png'; if (Test-Path $q) { Start-Process $q } else { Mensagem 'Ainda não há código QR: corre o instalador.' } })
(E 'registos').Add_Click({ New-Item -ItemType Directory -Force $regDir | Out-Null; Start-Process explorer.exe $regDir })
(E 'diag').Add_Click({ $d = Join-Path $webDir 'Diagnostico-IA.ps1'; if (Test-Path $d) { Start-Process powershell -ArgumentList '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$d`"" } })

# Enderecos (casa, Tailscale, publico)
try {
  $ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and $_.InterfaceAlias -notmatch 'Tailscale' } | Select-Object -First 1).IPv4Address.IPAddress
  $linhas = @("Casa: http://$($ip):8080")
  if (Test-Path $ts) {
    $st = (& $ts status --json 2>$null | Out-String) | ConvertFrom-Json
    if ($st.Self.TailscaleIPs) { $linhas += "Tailscale: http://$($st.Self.TailscaleIPs[0]):8080" }
    if ($st.Self.DNSName) { $linhas += "Público (Funnel): https://$($st.Self.DNSName.TrimEnd('.'))" }
  }
  (E 'enderecos').Text = $linhas -join '   ·   '
} catch { }

$timer = New-Object Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromSeconds(3)
$timer.Add_Tick({ Atualizar })
$win.Add_ContentRendered({ Atualizar; Carregar-QR; $timer.Start() })
$win.Add_Closed({ $timer.Stop() })
[void]$win.ShowDialog()
