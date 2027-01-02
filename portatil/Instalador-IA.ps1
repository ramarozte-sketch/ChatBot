# Instalador grafico da IA Local: escolhe a maquina, as funcionalidades e os modelos, e mostra o progresso de cada etapa.
# Usa o Setup-IA.ps1 (na mesma pasta) para fazer a instalacao.
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms
$ErrorActionPreference = 'SilentlyContinue'
# Se algo correr mal, mostra o erro (a janela da consola esta escondida) e guarda-o num ficheiro
trap {
  $txt = "$($_.Exception.Message)`n`n$($_.InvocationInfo.PositionMessage)`n`n$($_.ScriptStackTrace)"
  try { [IO.File]::WriteAllText((Join-Path $env:TEMP 'ia-local-instalador-erro.txt'), $txt) } catch { }
  [Windows.MessageBox]::Show("O instalador encontrou um erro:`n`n$($_.Exception.Message)`n`nDetalhes em %TEMP%\ia-local-instalador-erro.txt. Podes usar o Instalar.bat /consola enquanto isto e corrigido.", 'IA Local', 'OK', 'Error') | Out-Null
  exit 1
}
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$setup = Join-Path $aqui 'Setup-IA.ps1'
$reverter = Join-Path $aqui 'Reverter-IA.ps1'

# ---------------------------------------------------------------- Maquina
$ramDet = 16; $vramDet = 0; $gpuNome = 'Sem placa NVIDIA'
try { $ramDet = [int][math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB) } catch { }
try {
  $g0 = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
  if ($g0) { $gpuNome = $g0.Split(',')[0].Trim(); $vramDet = [int][math]::Round([double]$g0.Split(',')[1].Trim() / 1024) }
} catch { }
$disco = 0
try { $disco = [int][math]::Round((Get-PSDrive -Name ($env:USERPROFILE.Substring(0, 1))).Free / 1GB) } catch { }
$cpuNome = ''
try { $cpuNome = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name.Trim() } catch { }

# Catalogo de modelos de texto (tamanho aproximado do download em GB)
$catalogo = [ordered]@{
  'qwen3.6:35b-a3b' = @{ gb = 24; desc = 'Qwen 3.6 35B (MoE) — o melhor equilíbrio: forte em código e rápido' }
  'qwen3.6:27b'     = @{ gb = 18; desc = 'Qwen 3.6 27B (denso) — o mais forte em código; ideal com placa de 24 GB' }
  'qwen3.8:27b'     = @{ gb = 18; desc = 'Qwen 3.8 27B (denso) — o mais inteligente em ferramentas e código; mais lento que o 35B MoE numa placa de 8 GB' }
  'qwen4:35b-a3b' = @{ gb = 36; desc = 'Qwen 4 35B (MoE, 4 bits) — EXPERIMENTAL, lançado a 4/12/2026; precisa do Ollama 0.40.21 ou mais recente; muito grande para 8 GB de placa + 32 GB de RAM, será lento' }
  'llamacpp:qwen4-q4' = @{ gb = 32; desc = 'Qwen 4 35B em 4 bits — o mais assertivo; motor próprio (porta 8081): Basalt nas placas RTX 50 (~39 GB), llama.cpp nas outras (~32 GB)' }
  'llamacpp:qwen4-gsq' = @{ gb = 38; desc = 'Qwen 4 35B comprimido (IQ3_XXS) com llama.cpp — EXPERIMENTAL; 15,5 GB + tabela n-gram (22 a 41 GB); motor próprio (porta 8081) em vez do Ollama; os especialistas ficam na RAM' }
  'inkling-2-mini' = @{ gb = 19; desc = 'Inkling 2 Mini (Thinking Machines) — EXTRA experimental, lançado a 20/11/2026; 26,4B (MoE), forte em código e uso de ferramentas; corre pelo Ollama, fica ao lado do modelo principal' }
  'qwen3.6:27b-coding-mxfp8'     = @{ gb = 31; desc = 'Qwen 3.6 27B coding MXFP8 — experimental, acima da RAM+VRAM; pode ser lento ou não arrancar' }
  'qwen3.6:35b-a3b-coding-mxfp8' = @{ gb = 38; desc = 'Qwen 3.6 35B MoE coding MXFP8 — experimental, muito perto do limite da máquina; para testar' }
  'qwen3.5:9b'      = @{ gb = 6.6; desc = 'Qwen 3.5 9B — rápido, vê imagens; ótimo como modelo rápido' }
  'qwen3.5:4b'      = @{ gb = 3.4; desc = 'Qwen 3.5 4B — leve, para máquinas modestas' }
  'qwen3.5:2b'      = @{ gb = 2; desc = 'Qwen 3.5 2B — muito leve' }
  'qwen3.5:0.8b'    = @{ gb = 1; desc = 'Qwen 3.5 0.8B — mínimo, só tarefas simples' }
}

function Recomendar($ram, $vram) {
  $t = $ram + $vram
  if ($vram -ge 24) { $ex = @(); if ($t -ge 56) { $ex = @('qwen3.6:35b-a3b') }; return @{ grande = 'qwen3.6:27b'; rapido = 'qwen3.5:9b'; extras = $ex; contexto = 65536; nivel = 'Topo' } }
  if ($vram -ge 16 -and $t -ge 32) { return @{ grande = 'qwen3.6:35b-a3b'; rapido = 'qwen3.5:9b'; extras = @('qwen3.6:27b'); contexto = $(if ($ram -ge 32) { 65536 } else { 32768 }); nivel = 'Muito alto' } }
  if ($vram -ge 6 -and $t -ge 36) { return @{ grande = 'qwen3.6:35b-a3b'; rapido = 'qwen3.5:9b'; extras = @(); contexto = 32768; nivel = 'Alto' } }
  if ($t -ge 20) { return @{ grande = 'qwen3.5:9b'; rapido = 'qwen3.5:4b'; extras = @(); contexto = 32768; nivel = 'Médio' } }
  if ($t -ge 12) { return @{ grande = 'qwen3.5:4b'; rapido = 'qwen3.5:2b'; extras = @(); contexto = 16384; nivel = 'Leve' } }
  return @{ grande = 'qwen3.5:2b'; rapido = 'qwen3.5:0.8b'; extras = @(); contexto = 8192; nivel = 'Muito leve' }
}

function Adequacao($gb, $ram, $vram) {
  if ($gb -le $vram * 0.9) { return 'Rápido · cabe na placa' }
  if ($gb -le $vram + $ram * 0.6) { return 'Funciona · parte na RAM' }
  return 'Demasiado grande para esta máquina'
}

# Valores ja configurados (para nao voltar a pedir)
$conCfg = $null
try { $conCfg = Get-Content (Join-Path $HOME 'conectores\config.json') -Raw | ConvertFrom-Json } catch { }
$dados = $null
try { $dados = Get-Content (Join-Path $HOME 'open-webui\dados-ia-local.json') -Raw | ConvertFrom-Json } catch { }

# ---------------------------------------------------------------- Interface
[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Instalar a IA Local" Width="1040" Height="700" MinWidth="880" MinHeight="580"
        WindowStartupLocation="CenterScreen" Background="#161514" Foreground="#F3F1EA" FontFamily="Segoe UI Variable Display, Segoe UI">
  <Window.Resources>
    <SolidColorBrush x:Key="Fg" Color="#F3F1EA"/>
    <SolidColorBrush x:Key="Acc" Color="#D97757"/>
    <Style x:Key="Card" TargetType="Border">
      <Setter Property="Background" Value="#22211F"/><Setter Property="BorderBrush" Value="#2F2D2A"/>
      <Setter Property="BorderThickness" Value="1"/><Setter Property="CornerRadius" Value="14"/>
      <Setter Property="Padding" Value="18,14"/><Setter Property="Margin" Value="0,0,0,10"/>
    </Style>
    <Style x:Key="Mut" TargetType="TextBlock"><Setter Property="Foreground" Value="#A19E95"/><Setter Property="FontSize" Value="12"/><Setter Property="TextWrapping" Value="Wrap"/></Style>
    <Style x:Key="Lbl" TargetType="TextBlock"><Setter Property="Foreground" Value="#A19E95"/><Setter Property="FontSize" Value="11"/><Setter Property="Margin" Value="2,0,0,6"/></Style>
    <Style TargetType="CheckBox">
      <Setter Property="Foreground" Value="#F3F1EA"/><Setter Property="FontSize" Value="14"/><Setter Property="Margin" Value="0,0,0,2"/>
    </Style>
    <Style TargetType="TextBox">
      <Setter Property="Background" Value="#2A2927"/><Setter Property="Foreground" Value="#F3F1EA"/><Setter Property="BorderBrush" Value="#3A3834"/>
      <Setter Property="Padding" Value="8,6"/><Setter Property="FontSize" Value="13"/><Setter Property="CaretBrush" Value="#F3F1EA"/>
    </Style>
    <Style TargetType="PasswordBox">
      <Setter Property="Background" Value="#2A2927"/><Setter Property="Foreground" Value="#F3F1EA"/><Setter Property="BorderBrush" Value="#3A3834"/>
      <Setter Property="Padding" Value="8,6"/><Setter Property="FontSize" Value="13"/><Setter Property="CaretBrush" Value="#F3F1EA"/>
    </Style>
    <Style TargetType="ComboBox"><Setter Property="FontSize" Value="13"/><Setter Property="Padding" Value="8,6"/></Style>
    <Style x:Key="Base" TargetType="Button">
      <Setter Property="Foreground" Value="#F3F1EA"/><Setter Property="FontSize" Value="14"/><Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Cursor" Value="Hand"/><Setter Property="Padding" Value="20,10"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="b" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="{TemplateBinding BorderThickness}" CornerRadius="10" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="b" Property="Opacity" Value="0.85"/></Trigger>
              <Trigger Property="IsEnabled" Value="False"><Setter TargetName="b" Property="Opacity" Value="0.35"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Primary" TargetType="Button" BasedOn="{StaticResource Base}"><Setter Property="Background" Value="#D97757"/><Setter Property="BorderThickness" Value="0"/></Style>
    <Style x:Key="Second" TargetType="Button" BasedOn="{StaticResource Base}"><Setter Property="Background" Value="#2E2C29"/><Setter Property="BorderBrush" Value="#3A3834"/><Setter Property="BorderThickness" Value="1"/></Style>
    <Style TargetType="ProgressBar">
      <Setter Property="Height" Value="6"/><Setter Property="Background" Value="#33302C"/><Setter Property="Foreground" Value="#D97757"/><Setter Property="BorderThickness" Value="0"/>
    </Style>
  </Window.Resources>

  <Grid>
    <Grid.ColumnDefinitions><ColumnDefinition Width="250"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>

    <!-- Barra lateral com os passos -->
    <Border Background="#1C1B19" BorderBrush="#2A2927" BorderThickness="0,0,1,0">
      <StackPanel Margin="26,30,20,20">
        <StackPanel Orientation="Horizontal">
          <Image x:Name="logoOrbe" Width="36" Height="36" Margin="0,0,10,0" VerticalAlignment="Center"/>
          <TextBlock FontSize="28" FontWeight="SemiBold" VerticalAlignment="Center"><Run Text="Chatbot "/><Run Text="IA" Foreground="#A78BFA"/></TextBlock>
        </StackPanel>
        <TextBlock Text="Instalação" Style="{StaticResource Mut}" Margin="0,2,0,28"/>
        <StackPanel x:Name="passos"/>
      </StackPanel>
    </Border>

    <Grid Grid.Column="1" Margin="34,28,34,24">
      <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
      <StackPanel>
        <TextBlock x:Name="titulo" Text="" FontSize="24" FontWeight="SemiBold"/>
        <TextBlock x:Name="subtitulo" Text="" Style="{StaticResource Mut}" FontSize="13" Margin="0,4,0,18"/>
      </StackPanel>

      <!-- 0: Maquina -->
      <ScrollViewer x:Name="p0" Grid.Row="1" VerticalScrollBarVisibility="Auto">
        <StackPanel>
          <Border Style="{StaticResource Card}">
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
              <StackPanel><TextBlock Text="PLACA GRÁFICA" Style="{StaticResource Lbl}"/><TextBlock x:Name="detGpu" FontSize="15" TextWrapping="Wrap"/></StackPanel>
              <StackPanel Grid.Column="1"><TextBlock Text="PROCESSADOR" Style="{StaticResource Lbl}"/><TextBlock x:Name="detCpu" FontSize="13" TextWrapping="Wrap" Margin="0,0,12,0"/></StackPanel>
              <StackPanel Grid.Column="2"><TextBlock Text="ESPAÇO LIVRE" Style="{StaticResource Lbl}"/><TextBlock x:Name="detDisco" FontSize="15"/></StackPanel>
            </Grid>
          </Border>
          <TextBlock Text="CONFIRMA OU CORRIGE" Style="{StaticResource Lbl}" Margin="2,10,0,8"/>
          <Border Style="{StaticResource Card}">
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="24"/><ColumnDefinition/></Grid.ColumnDefinitions>
              <StackPanel>
                <TextBlock Text="Memória RAM" FontSize="14" Margin="0,0,0,6"/>
                <ComboBox x:Name="cbRam"/>
              </StackPanel>
              <StackPanel Grid.Column="2">
                <TextBlock Text="Memória da placa gráfica (VRAM)" FontSize="14" Margin="0,0,0,6"/>
                <ComboBox x:Name="cbVram"/>
              </StackPanel>
            </Grid>
          </Border>
          <Border Style="{StaticResource Card}" Background="#2A2420" BorderBrush="#4A3428">
            <StackPanel>
              <TextBlock Text="RECOMENDADO PARA ESTA MÁQUINA" Style="{StaticResource Lbl}"/>
              <TextBlock x:Name="recNivel" FontSize="18" FontWeight="SemiBold"/>
              <TextBlock x:Name="recTexto" Style="{StaticResource Mut}" FontSize="13" Margin="0,4,0,0"/>
            </StackPanel>
          </Border>
        </StackPanel>
      </ScrollViewer>

      <!-- 1: Funcionalidades -->
      <ScrollViewer x:Name="p1" Grid.Row="1" VerticalScrollBarVisibility="Auto" Visibility="Collapsed">
        <StackPanel x:Name="listaFunc"/>
      </ScrollViewer>

      <!-- 2: Modelos -->
      <ScrollViewer x:Name="p2" Grid.Row="1" VerticalScrollBarVisibility="Auto" Visibility="Collapsed">
        <StackPanel>
          <Border Style="{StaticResource Card}">
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="24"/><ColumnDefinition/></Grid.ColumnDefinitions>
              <StackPanel>
                <TextBlock Text="Modelo principal" FontSize="14"/>
                <TextBlock Text="Conversas longas, código e análise" Style="{StaticResource Mut}" Margin="0,2,0,8"/>
                <ComboBox x:Name="cbGrande"/>
                <TextBlock x:Name="adGrande" Style="{StaticResource Mut}" Margin="0,6,0,0"/>
              </StackPanel>
              <StackPanel Grid.Column="2">
                <TextBlock Text="Modelo rápido" FontSize="14"/>
                <TextBlock Text="Títulos, rotinas, perguntas simples, imagens" Style="{StaticResource Mut}" Margin="0,2,0,8"/>
                <ComboBox x:Name="cbRapido"/>
                <TextBlock x:Name="adRapido" Style="{StaticResource Mut}" Margin="0,6,0,0"/>
              </StackPanel>
            </Grid>
          </Border>
          <TextBlock Text="MODELOS EXTRA (ESCOLHES NA APP QUANDO QUISERES)" Style="{StaticResource Lbl}" Margin="2,10,0,8"/>
          <Border Style="{StaticResource Card}"><StackPanel x:Name="listaExtras"/></Border>
          <Border Style="{StaticResource Card}">
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="220"/></Grid.ColumnDefinitions>
              <StackPanel>
                <TextBlock Text="Memória da conversa (contexto)" FontSize="14"/>
                <TextBlock Text="Um token é um pedaço de texto (cerca de ¾ de uma palavra); 16k tokens ≈ 12 mil palavras ≈ 25 páginas. Mais contexto = conversas e ficheiros maiores, mas usa mais memória e fica mais lento." Style="{StaticResource Mut}" TextWrapping="Wrap"/>
              </StackPanel>
              <StackPanel Grid.Column="1" VerticalAlignment="Center"><ComboBox x:Name="cbCtx"/><Button x:Name="bCtxRec" Content="Repor o recomendado" Margin="0,6,0,0" Padding="8,4"/></StackPanel>
            </Grid>
          </Border>
          <TextBlock x:Name="totalDl" Style="{StaticResource Mut}" FontSize="13" Margin="4,4,0,0"/>
        </StackPanel>
      </ScrollViewer>

      <!-- 3: Conta e conectores -->
      <ScrollViewer x:Name="p3" Grid.Row="1" VerticalScrollBarVisibility="Auto" Visibility="Collapsed">
        <StackPanel x:Name="listaConta"/>
      </ScrollViewer>

      <!-- 4: Instalacao -->
      <Grid x:Name="p4" Grid.Row="1" Visibility="Collapsed">
        <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
        <Border Style="{StaticResource Card}">
          <StackPanel>
            <Grid>
              <TextBlock x:Name="etapaAtual" Text="A preparar…" FontSize="16" FontWeight="SemiBold"/>
              <TextBlock x:Name="tempo" Text="" Style="{StaticResource Mut}" HorizontalAlignment="Right"/>
            </Grid>
            <TextBlock x:Name="etapaTexto" Text="" Style="{StaticResource Mut}" Margin="0,4,0,10"/>
            <ProgressBar x:Name="pbEtapa" Maximum="100" IsIndeterminate="True"/>
            <Grid Margin="0,14,0,6">
              <TextBlock Text="TOTAL" Style="{StaticResource Lbl}"/>
              <TextBlock x:Name="pctTotal" Text="0 %" Style="{StaticResource Lbl}" HorizontalAlignment="Right"/>
            </Grid>
            <ProgressBar x:Name="pbTotal" Maximum="100" Height="8"/>
          </StackPanel>
        </Border>
        <Border Grid.Row="1" Style="{StaticResource Card}" Padding="12,10">
          <ScrollViewer x:Name="svLog" VerticalScrollBarVisibility="Auto">
            <TextBlock x:Name="log" FontFamily="Consolas" FontSize="12" Foreground="#A19E95" TextWrapping="Wrap"/>
          </ScrollViewer>
        </Border>
        <TextBlock Grid.Row="2" x:Name="avisos" Style="{StaticResource Mut}" Foreground="#E0A84F"/>
      </Grid>

      <!-- 5: Fim -->
      <Grid x:Name="p5" Grid.Row="1" Visibility="Collapsed">
        <Grid.ColumnDefinitions><ColumnDefinition Width="300"/><ColumnDefinition Width="24"/><ColumnDefinition/></Grid.ColumnDefinitions>
        <Border Style="{StaticResource Card}" Background="#F3F1EA" VerticalAlignment="Top">
          <Image x:Name="qr" Width="260" Height="260"/>
        </Border>
        <StackPanel Grid.Column="2">
          <TextBlock Text="LIGAR O TELEMÓVEL" Style="{StaticResource Lbl}"/>
          <Border Style="{StaticResource Card}">
            <StackPanel>
              <TextBlock Text="1. Instala a app Chat Local no telemóvel." FontSize="14" Margin="0,0,0,6"/>
              <TextBlock Text="2. Definições › Ler código QR do portátil (imagem ao lado)," FontSize="14"/>
              <TextBlock Text="    ou Definições › Ligar ao portátil com código:" FontSize="14" Margin="0,0,0,8"/>
              <TextBlock x:Name="codigo" Text="— — —" FontSize="34" FontFamily="Consolas"/>
            </StackPanel>
          </Border>
          <TextBlock x:Name="resumoFim" Style="{StaticResource Mut}" FontSize="13" Margin="2,6,0,12"/>
          <WrapPanel>
            <Button x:Name="bChat" Content="Abrir o chat  ↗" Style="{StaticResource Primary}" Margin="0,0,10,10"/>
            <Button x:Name="bPainel" Content="Abrir o Painel" Style="{StaticResource Second}" Margin="0,0,10,10"/>
            <Button x:Name="bLog" Content="Ver registo" Style="{StaticResource Second}" Margin="0,0,10,10"/>
          </WrapPanel>
        </StackPanel>
      </Grid>

      <Grid Grid.Row="2" Margin="0,16,0,0">
        <Button x:Name="bVoltar" Content="Voltar" Style="{StaticResource Second}" HorizontalAlignment="Left"/>
        <Button x:Name="bCancelar" Content="Cancelar e reverter" Style="{StaticResource Second}" HorizontalAlignment="Left" Visibility="Hidden"/>
        <Button x:Name="bSeguinte" Content="Seguinte" Style="{StaticResource Primary}" HorizontalAlignment="Right" MinWidth="150"/>
      </Grid>
    </Grid>
  </Grid>
</Window>
"@

$ErrorActionPreference = 'Stop'
$win = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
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
$wa = [Windows.SystemParameters]::WorkArea
$win.Width = [Math]::Min($win.Width, $wa.Width * 0.94); $win.Height = [Math]::Min($win.Height, $wa.Height * 0.94)
$win.MinWidth = [Math]::Min($win.MinWidth, $win.Width); $win.MinHeight = [Math]::Min($win.MinHeight, $win.Height)
$ErrorActionPreference = 'SilentlyContinue'
$bc = [Windows.Media.BrushConverter]::new()
function Cor($h) { $bc.ConvertFrom($h) }

# ---------------------------------------------------------------- Passos (barra lateral)
$nomesPassos = @('A tua máquina', 'Funcionalidades', 'Modelos de IA', 'Conta e ligações', 'Instalação', 'Pronto')
$passoUI = @()
foreach ($n in $nomesPassos) {
  $sp = New-Object Windows.Controls.StackPanel; $sp.Orientation = 'Horizontal'; $sp.Margin = [Windows.Thickness]::new(0,0,0,16)
  $el = New-Object Windows.Shapes.Ellipse; $el.Width = 10; $el.Height = 10; $el.Margin = [Windows.Thickness]::new(0,0,12,0); $el.VerticalAlignment = 'Center'
  $tb = New-Object Windows.Controls.TextBlock; $tb.Text = $n; $tb.FontSize = 14
  [void]$sp.Children.Add($el); [void]$sp.Children.Add($tb)
  [void](E 'passos').Children.Add($sp)
  $passoUI += , @($el, $tb)
}
$titulos = @(
  @('A tua máquina', 'Detetei estes componentes. Corrige se for preciso: os modelos são escolhidos a partir daqui.'),
  @('Funcionalidades', 'Escolhe o que instalar. Podes voltar a correr o instalador mais tarde para juntar ou tirar.'),
  @('Modelos de IA', 'Já está escolhida a melhor combinação para esta máquina; podes mudar.'),
  @('Conta e ligações', 'Tudo opcional. O que deixares em branco podes preencher depois em «Configurar conectores».'),
  @('A instalar', 'Pode demorar 30 a 90 minutos (downloads grandes). Podes continuar a usar o portátil.'),
  @('Pronto!', 'A IA local está instalada e a correr.')
)
$script:pagina = 0
function Ir($i) {
  $script:pagina = $i
  for ($k = 0; $k -le 5; $k++) { (E "p$k").Visibility = if ($k -eq $i) { 'Visible' } else { 'Collapsed' } }
  for ($k = 0; $k -lt $passoUI.Count; $k++) {
    $c = if ($k -lt $i) { '#4CAF7A' } elseif ($k -eq $i) { '#D97757' } else { '#4A4743' }
    $passoUI[$k][0].Fill = Cor $c
    $passoUI[$k][1].Foreground = Cor $(if ($k -eq $i) { '#F3F1EA' } else { '#A19E95' })
    $passoUI[$k][1].FontWeight = if ($k -eq $i) { [Windows.FontWeights]::SemiBold } else { [Windows.FontWeights]::Normal }
  }
  (E 'titulo').Text = $titulos[$i][0]; (E 'subtitulo').Text = $titulos[$i][1]
  (E 'bVoltar').Visibility = if ($i -ge 1 -and $i -le 3) { 'Visible' } else { 'Hidden' }
  (E 'bCancelar').Visibility = if ($i -eq 4) { 'Visible' } else { 'Hidden' }
  (E 'bSeguinte').Content = switch ($i) { 3 { 'Instalar' } 4 { 'A instalar…' } 5 { 'Fechar' } default { 'Seguinte' } }
  (E 'bSeguinte').IsEnabled = ($i -ne 4)
  if ($i -eq 2) { Atualizar-Modelos }
}

# ---------------------------------------------------------------- Pagina 0: maquina
(E 'detGpu').Text = "$gpuNome`n$vramDet GB"
(E 'detCpu').Text = $cpuNome
(E 'detDisco').Text = "$disco GB"
foreach ($v in 8, 12, 16, 24, 32, 48, 64, 96, 128) { [void](E 'cbRam').Items.Add("$v GB") }
foreach ($v in 0, 4, 6, 8, 10, 12, 16, 20, 24, 32, 48) { [void](E 'cbVram').Items.Add($(if ($v -eq 0) { 'Sem placa NVIDIA' } else { "$v GB" })) }
function Mais-Proximo($lista, $v) { $m = $lista[0]; foreach ($x in $lista) { if ([math]::Abs($x - $v) -lt [math]::Abs($m - $v)) { $m = $x } }; return $m }
(E 'cbRam').SelectedItem = "$(Mais-Proximo @(8,12,16,24,32,48,64,96,128) $ramDet) GB"
$vv = Mais-Proximo @(0,4,6,8,10,12,16,20,24,32,48) $vramDet
(E 'cbVram').SelectedItem = $(if ($vv -eq 0) { 'Sem placa NVIDIA' } else { "$vv GB" })
function RamSel { [int](((E 'cbRam').SelectedItem) -replace '\D', '') }
function VramSel { $t = [string](E 'cbVram').SelectedItem; if ($t -match '\d+') { [int]($t -replace '\D', '') } else { 0 } }
function Atualizar-Rec {
  $r = Recomendar (RamSel) (VramSel)
  (E 'recNivel').Text = "Nível $($r.nivel): $($r.grande) + $($r.rapido)"
  $txt = "Principal: $($catalogo[$r.grande].desc). Rápido: $($catalogo[$r.rapido].desc)."
  if ($r.extras.Count) { $txt += " Extra: $($r.extras -join ', ')." }
  if ((VramSel) -lt 6) { $txt += ' As imagens no portátil ficam desligadas (placa com menos de 6 GB); a app usa imagens na nuvem.' }
  (E 'recTexto').Text = $txt
  $script:rec = $r
  $script:modelosDefinidos = $false
}
(E 'cbRam').Add_SelectionChanged({ Atualizar-Rec; if (Get-Command Atualizar-Func -ErrorAction SilentlyContinue) { Atualizar-Func } })
(E 'cbVram').Add_SelectionChanged({ Atualizar-Rec; Atualizar-Func })
Atualizar-Rec

# ---------------------------------------------------------------- Pagina 1: funcionalidades
$func = [ordered]@{
  imagens  = @{ t = 'Imagens no portátil'; d = 'ComfyUI com o modelo DreamShaper XL (~10 GB). Gratuito, privado, sem limites.'; v = $true }
  realvis  = @{ t = 'Modelo de imagens fotorrealista'; d = 'RealVisXL V5 Lightning (~7 GB), para fotografias realistas.'; v = $true }
  flux3    = @{ t = 'FLUX 3 Image Klein: criar e editar imagens (recomendado)'; d = 'O melhor modelo de imagens para uma placa de 8 GB (~11 GB). Cria e edita fotos. Pede uma conta gratuita no Hugging Face: aceitas a licença uma vez e colas um token na página seguinte.'; v = $true }
  flux     = @{ t = 'Imagens de alta qualidade (Flux.1 schnell)'; d = 'Percebe muito melhor o pedido e desenha melhor animais, mãos e texto (~12 GB). Mais lento (cerca de 1 minuto por imagem).'; v = $false }
  qwenedit = @{ t = 'Editor de imagens estilo Nano Banana (Qwen-Image-Edit 2511)'; d = 'O melhor modelo aberto para editar fotos e criar imagens a partir de instruções (muda o fundo, a roupa, o estilo, junta fotos; escreve texto). ~24 GB. Demora 1-3 minutos por imagem numa placa de 8 GB.'; v = $false }
  video    = @{ t = 'Gerador de vídeos (Wan 2.2 5B)'; d = 'Vídeos curtos a partir de texto ou de uma imagem (desenhos, animais, paisagens), no ComfyUI (~18 GB). Lento numa placa de 8 GB.'; v = $false }
  videoSom = @{ t = 'Gerador de vídeos com som (LTX-2.3)'; d = 'Vídeos com falas, ambiente e efeitos sonoros, no ComfyUI (~27 GB). Experimental numa placa de 8 GB; precisa de 32 GB de RAM.'; v = $false }
  basalt   = @{ t = 'Motor Basalt para o Qwen4 (recomendado)'; d = 'Motor feito para placas RTX 50: a mesma resposta 2-3x mais depressa que o llama.cpp (60-140 tok/s). Mais ~39 GB de download. Usa o mesmo nome (qwen4-q4) e não instala cópia de reserva: se não arrancar, responde o modelo rápido.'; v = $true }
  contexto128 = @{ t = 'Contexto maior no Qwen4 (128 mil tokens)'; d = 'Cabem documentos e código muito longos sem cortes. A memória da placa só é ocupada à medida que a conversa cresce. Sem isto são 64 mil tokens.'; v = $true }
  flashnext = @{ t = 'Modelo maior Qwen3.8-Flash-Next (176B, precisa de 96 GB de RAM)'; d = 'Mais forte que o Qwen4-35B em várias tarefas, mas é enorme: 66 GB de download na versão mais pequena (acima de 120 GB de RAM: a versão NVFP4, quase igual ao original). Só fica disponível com RAM suficiente. Aparece no seletor como qwen3.8-flash-next.'; v = $false }
  conect   = @{ t = 'Conectores e voz natural'; d = 'Tesla, solar, TV, soundbar, GitHub e ficheiros do portátil; voz portuguesa (Piper).'; v = $true }
  whisper  = @{ t = 'Ditado pelo portátil (Whisper)'; d = 'Transcrição de voz mais precisa em português de Portugal (~0,5 GB).'; v = $true }
  repos    = @{ t = 'Copiar os teus projetos do GitHub'; d = 'A IA passa a conhecer o código das tuas apps (precisa do token do GitHub).'; v = $true }
  limpar   = @{ t = 'Apagar os modelos do Ollama que não escolhi'; d = 'Depois de instalar, remove do Ollama os modelos que não selecionaste (liberta disco e RAM) e, com o motor Basalt, os ficheiros antigos do Qwen4 de reserva (~32 GB). Mantém sempre o modelo de anexos (nomic-embed-text). Recomendado.'; v = $true }
  executar = @{ t = 'Deixar a IA executar comandos no portátil'; d = 'Compilar, correr scripts, git… Pede sempre a tua confirmação no telemóvel.'; v = $true }
  acoesauto = @{ t = 'Aceitar ações automaticamente no chat do PC'; d = 'Desligado (manual): no chat web a IA pede a tua autorização antes de trancar o carro, ligar a TV ou escrever ficheiros. Ligado (automático): faz sem perguntar. Na app do telemóvel escolhes nas Definições.'; v = $false }
  tailscale= @{ t = 'Acesso fora de casa (Tailscale)'; d = 'Liga o telemóvel ao portátil em qualquer lado, de forma segura.'; v = $true }
  funnel   = @{ t = 'Endereço público (Funnel)'; d = 'Para o Cockpit no Tesla e a app sem Tailscale no telemóvel.'; v = $true }
  mfa      = @{ t = 'Verificação em dois passos no chat web'; d = 'Ao entrar no chat pelo browser pede também um código do telemóvel (Google Authenticator, Microsoft Authenticator...). Recomendado com o endereço público ligado. A app do telemóvel não é afetada.'; v = $true }
  arranque = @{ t = 'Arrancar com o Windows'; d = 'A IA fica pronta sempre que ligas o portátil.'; v = $true }
  acordado = @{ t = 'Não adormecer ligado à corrente'; d = 'Para o telemóvel encontrar sempre o portátil.'; v = $true }
  tampa    = @{ t = 'Funcionar com a tampa fechada'; d = 'Só quando está ligado à corrente.'; v = $false }
}
$cbFunc = @{}
$grupo = @{ imagens = 'IMAGENS'; basalt = 'MOTOR DO QWEN4'; conect = 'LIGAÇÕES E FERRAMENTAS'; tailscale = 'ACESSO E ENERGIA' }
foreach ($k in $func.Keys) {
  if ($grupo.ContainsKey($k)) { $l = New-Object Windows.Controls.TextBlock; $l.Text = $grupo[$k]; $l.Style = $win.FindResource('Lbl'); $l.Margin = [Windows.Thickness]::new(2,10,0,8); [void](E 'listaFunc').Children.Add($l) }
  $b = New-Object Windows.Controls.Border; $b.Style = $win.FindResource('Card'); $b.Padding = [Windows.Thickness]::new(16,10,16,10); $b.Margin = [Windows.Thickness]::new(0,0,0,6)
  $sp = New-Object Windows.Controls.StackPanel
  $cb = New-Object Windows.Controls.CheckBox; $cb.Content = $func[$k].t; $cb.IsChecked = $func[$k].v
  $d = New-Object Windows.Controls.TextBlock; $d.Text = $func[$k].d; $d.Style = $win.FindResource('Mut'); $d.Margin = [Windows.Thickness]::new(22,2,0,0)
  [void]$sp.Children.Add($cb); [void]$sp.Children.Add($d); $b.Child = $sp
  [void](E 'listaFunc').Children.Add($b)
  $cbFunc[$k] = $cb
}
# Pasta central (opcional): Open WebUI, ComfyUI, conectores e registos ficam todos nesta pasta
$script:pastaCentral = ''
# Reinstalacao/atualizacao: propoe a pasta central que ja esta em uso (IA-Local-pasta.txt, ou para onde aponta a ligacao open-webui)
try {
  $pf = Join-Path $HOME 'IA-Local-pasta.txt'
  if (Test-Path -LiteralPath $pf) { $script:pastaCentral = ([IO.File]::ReadAllText($pf)).Trim() }
  if (-not $script:pastaCentral) {
    $it = Get-Item -LiteralPath (Join-Path $HOME 'open-webui') -Force -ErrorAction SilentlyContinue
    if ($it -and ($it.Attributes -band [IO.FileAttributes]::ReparsePoint) -and $it.Target) { $script:pastaCentral = Split-Path -Parent ([string]($it.Target | Select-Object -First 1)) }
  }
} catch { }
$bPasta = New-Object System.Windows.Controls.Border
$bPasta.Style = $win.FindResource('Card')
$spPasta = New-Object System.Windows.Controls.StackPanel
$tbPasta = New-Object System.Windows.Controls.TextBlock
$tbPasta.Text = 'Pasta central da instalação (opcional)'
$tbPasta.FontSize = 14
$tbPastaInfo = New-Object System.Windows.Controls.TextBlock
$tbPastaInfo.Text = 'Por defeito tudo fica na tua pasta de utilizador. Escolhe uma pasta (por exemplo, um disco com espaço) para juntar lá o Open WebUI, o ComfyUI, os conectores e os registos. Só se aplica a instalações novas.'
$tbPastaInfo.Style = $win.FindResource('Mut')
$tbPastaInfo.TextWrapping = 'Wrap'
$tbPastaAtual = New-Object System.Windows.Controls.TextBlock
$tbPastaAtual.Text = if ($script:pastaCentral) { $script:pastaCentral } else { 'Por defeito (pasta do utilizador)' }
$tbPastaAtual.Margin = '0,6,0,6'
$spBotoes = New-Object System.Windows.Controls.StackPanel
$spBotoes.Orientation = 'Horizontal'
$btPastaEscolher = New-Object System.Windows.Controls.Button
$btPastaEscolher.Content = 'Escolher pasta…'
$btPastaEscolher.Padding = '12,4,12,4'
$btPastaDefeito = New-Object System.Windows.Controls.Button
$btPastaDefeito.Content = 'Por defeito'
$btPastaDefeito.Margin = '8,0,0,0'
$btPastaDefeito.Padding = '12,4,12,4'
[void]$spBotoes.Children.Add($btPastaEscolher); [void]$spBotoes.Children.Add($btPastaDefeito)
foreach ($x in $tbPasta, $tbPastaInfo, $tbPastaAtual, $spBotoes) { [void]$spPasta.Children.Add($x) }
$bPasta.Child = $spPasta
[void](E 'listaFunc').Children.Add($bPasta)
$btPastaEscolher.Add_Click({
  $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
  $dlg.Description = 'Escolhe a pasta central para a IA Local (cria lá a subpasta IA-Local)'
  if ($dlg.ShowDialog() -eq 'OK') {
    $script:pastaCentral = Join-Path $dlg.SelectedPath 'IA-Local'
    $tbPastaAtual.Text = $script:pastaCentral
  }
})
$btPastaDefeito.Add_Click({ $script:pastaCentral = ''; $tbPastaAtual.Text = 'Por defeito (pasta do utilizador)' })

function Atualizar-Func {
  $semGpu = (VramSel) -lt 6
  $cbFunc.imagens.IsEnabled = -not $semGpu; $cbFunc.realvis.IsEnabled = (-not $semGpu) -and [bool]$cbFunc.imagens.IsChecked; $cbFunc.flux.IsEnabled = (-not $semGpu) -and [bool]$cbFunc.imagens.IsChecked; $cbFunc.qwenedit.IsEnabled = (-not $semGpu) -and [bool]$cbFunc.imagens.IsChecked; $cbFunc.flux3.IsEnabled = (-not $semGpu) -and [bool]$cbFunc.imagens.IsChecked
  # Video: independente, mas precisa do ComfyUI (que fica ativo automaticamente)
  $cbFunc.video.IsEnabled = -not $semGpu; $cbFunc.videoSom.IsEnabled = -not $semGpu
  # Basalt: so placas NVIDIA Blackwell (RTX 50)
  $blackwell = $gpuNome -match 'RTX\s*50\d\d|RTX PRO \d+ Blackwell|Blackwell'
  $cbFunc.basalt.IsEnabled = $blackwell -and -not $semGpu
  if (-not $cbFunc.basalt.IsEnabled) { $cbFunc.basalt.IsChecked = $false }
  $comBasalt = [bool]$cbFunc.basalt.IsChecked -and [bool]$cbFunc.basalt.IsEnabled
  $cbFunc.contexto128.IsEnabled = $comBasalt
  if (-not $comBasalt) { $cbFunc.contexto128.IsChecked = $false }
  $cbFunc.flashnext.IsEnabled = $comBasalt -and ((RamSel) -ge 88)
  if (-not $cbFunc.flashnext.IsEnabled) { $cbFunc.flashnext.IsChecked = $false }
  if (([bool]$cbFunc.video.IsChecked -or [bool]$cbFunc.videoSom.IsChecked) -and -not $semGpu) { $cbFunc.imagens.IsChecked = $true; $cbFunc.imagens.IsEnabled = $false }
  elseif (-not $semGpu) { $cbFunc.imagens.IsEnabled = $true }
  if ($semGpu) { $cbFunc.imagens.IsChecked = $false; $cbFunc.realvis.IsChecked = $false; $cbFunc.flux.IsChecked = $false; $cbFunc.flux3.IsChecked = $false; $cbFunc.qwenedit.IsChecked = $false; $cbFunc.video.IsChecked = $false; $cbFunc.videoSom.IsChecked = $false }
  $con = [bool]$cbFunc.conect.IsChecked
  foreach ($k in 'whisper', 'repos', 'executar', 'acoesauto') { $cbFunc[$k].IsEnabled = $con }
  $cbFunc.funnel.IsEnabled = [bool]$cbFunc.tailscale.IsChecked
}
foreach ($k in 'imagens', 'conect', 'tailscale', 'video', 'videoSom', 'basalt') { $cbFunc[$k].Add_Click({ Atualizar-Func }) }
if ($conCfg -and $conCfg.PSObject.Properties['permitir_executar']) { $cbFunc.executar.IsChecked = [bool]$conCfg.permitir_executar }
if ($conCfg -and $conCfg.PSObject.Properties['aceitar_acoes_web']) { $cbFunc.acoesauto.IsChecked = ([string]$conCfg.aceitar_acoes_web -eq 'auto') }
Atualizar-Func

# ---------------------------------------------------------------- Pagina 2: modelos
$script:modelosDefinidos = $false
$cbExtras = @{}
foreach ($m in $catalogo.Keys) {
  $cb = New-Object Windows.Controls.CheckBox; $cb.Tag = $m; $cb.Margin = [Windows.Thickness]::new(0,4,0,4)
  [void](E 'listaExtras').Children.Add($cb); $cbExtras[$m] = $cb
  $cb.Add_Click({ Atualizar-Total })
}
foreach ($c in 8192, 16384, 32768, 65536, 131072) { [void](E 'cbCtx').Items.Add("$([int]($c / 1024))k tokens") }
function Nome-Modelo($m) { "$m  ·  $($catalogo[$m].gb) GB" }
(E 'bCtxRec').Add_Click({ (E 'cbCtx').SelectedItem = "$([int]($script:rec.contexto / 1024))k tokens" })
function Atualizar-Modelos {
  $ram = RamSel; $vram = VramSel
  if (-not $script:modelosDefinidos) {
    (E 'cbGrande').Items.Clear(); (E 'cbRapido').Items.Clear()
    foreach ($m in $catalogo.Keys) { [void](E 'cbGrande').Items.Add((Nome-Modelo $m)); if ($m -notmatch '^llamacpp:' -and $catalogo[$m].gb -le 12) { [void](E 'cbRapido').Items.Add((Nome-Modelo $m)) } }
    (E 'cbGrande').SelectedItem = Nome-Modelo $script:rec.grande
    (E 'cbRapido').SelectedItem = Nome-Modelo $script:rec.rapido
    foreach ($m in $catalogo.Keys) { $cbExtras[$m].IsChecked = ($script:rec.extras -contains $m) }
    (E 'cbCtx').SelectedItem = "$([int]($script:rec.contexto / 1024))k tokens"
    # Reinstalacao: propoe o contexto que escolheste da ultima vez (o botao "Repor o recomendado" volta ao calculado para este PC)
    try {
      $respAnt = Join-Path $HOME 'IA-Local-respostas.json'
      if (Test-Path -LiteralPath $respAnt) {
        $ctxAnt = [int]((Get-Content -LiteralPath $respAnt -Raw -Encoding UTF8 | ConvertFrom-Json).contexto)
        if ($ctxAnt -gt 0 -and (E 'cbCtx').Items.Contains("$([int]($ctxAnt / 1024))k tokens")) { (E 'cbCtx').SelectedItem = "$([int]($ctxAnt / 1024))k tokens" }
      }
    } catch { }
    $script:modelosDefinidos = $true
  }
  foreach ($m in $catalogo.Keys) { $cbExtras[$m].Content = "$m  ·  $($catalogo[$m].gb) GB  ·  $(Adequacao $catalogo[$m].gb $ram $vram)" }
  Atualizar-Total
}
function Modelo-De($item) { ([string]$item).Split(' ')[0] }
function Atualizar-Total {
  $ram = RamSel; $vram = VramSel
  $g = Modelo-De (E 'cbGrande').SelectedItem; $r = Modelo-De (E 'cbRapido').SelectedItem
  if ($g) { (E 'adGrande').Text = "$($catalogo[$g].desc). $(Adequacao $catalogo[$g].gb $ram $vram)." }
  if ($r) { (E 'adRapido').Text = "$($catalogo[$r].desc). $(Adequacao $catalogo[$r].gb $ram $vram)." }
  $sel = @($g, $r) + @($catalogo.Keys | Where-Object { $cbExtras[$_].IsChecked }) | Where-Object { $_ } | Select-Object -Unique
  $gb = 0.3; foreach ($m in $sel) { $gb += $(if ($m -eq 'llamacpp:qwen4-q4' -and $cbFunc.basalt.IsChecked) { 39 } else { $catalogo[$m].gb }) }   # com o Basalt descarrega-se so o modelo dele
  if ($cbFunc.imagens.IsChecked) { $gb += 10 }; if ($cbFunc.realvis.IsChecked) { $gb += 7 }; if ($cbFunc.flux.IsChecked) { $gb += 12 }; if ($cbFunc.flux3.IsChecked) { $gb += 11 }; if ($cbFunc.qwenedit.IsChecked) { $gb += 24 }; if ($cbFunc.video.IsChecked) { $gb += 18 }; if ($cbFunc.videoSom.IsChecked) { $gb += 27 }; if ($cbFunc.whisper.IsChecked) { $gb += 0.5 }
  $gb += 6  # Python, Open WebUI, PyTorch
  (E 'totalDl').Text = "Espaço necessário (aproximado): $([math]::Round($gb)) GB · livre: $disco GB" + $(if ($gb -gt $disco) { '  —  ESPAÇO INSUFICIENTE' } else { '' })
}
(E 'cbGrande').Add_SelectionChanged({ Atualizar-Total })
(E 'cbRapido').Add_SelectionChanged({ Atualizar-Total })

# ---------------------------------------------------------------- Pagina 3: conta e conectores
$campos = [ordered]@{}
function Campo($chave, $rotulo, $ajuda, $atual, $segredo = $false, $grupoNome = '') {
  if ($grupoNome) { $l = New-Object Windows.Controls.TextBlock; $l.Text = $grupoNome; $l.Style = $win.FindResource('Lbl'); $l.Margin = [Windows.Thickness]::new(2,12,0,8); [void](E 'listaConta').Children.Add($l) }
  $g = New-Object Windows.Controls.Grid; $g.Margin = [Windows.Thickness]::new(0,0,0,8)
  $c1 = New-Object Windows.Controls.ColumnDefinition; $c1.Width = [Windows.GridLength]::new(230)
  $c2 = New-Object Windows.Controls.ColumnDefinition
  [void]$g.ColumnDefinitions.Add($c1); [void]$g.ColumnDefinitions.Add($c2)
  $sp = New-Object Windows.Controls.StackPanel; $sp.VerticalAlignment = 'Center'
  $t = New-Object Windows.Controls.TextBlock; $t.Text = $rotulo; $t.FontSize = 13
  $a = New-Object Windows.Controls.TextBlock; $a.Text = $ajuda; $a.Style = $win.FindResource('Mut'); $a.FontSize = 11
  [void]$sp.Children.Add($t); [void]$sp.Children.Add($a); [void]$g.Children.Add($sp)
  if ($segredo) { $ctl = New-Object Windows.Controls.PasswordBox } else { $ctl = New-Object Windows.Controls.TextBox; $ctl.Text = $atual }
  if ($segredo -and $atual) { $ctl.ToolTip = 'Já configurado: deixa em branco para manter' ; $a.Text = "$ajuda  ·  já configurado" }
  [Windows.Controls.Grid]::SetColumn($ctl, 1); $ctl.VerticalAlignment = 'Center'
  [void]$g.Children.Add($ctl)
  [void](E 'listaConta').Children.Add($g)
  $campos[$chave] = $ctl
}
function Ja($c) { if ($conCfg -and $conCfg.$c) { [string]$conCfg.$c } else { '' } }
if ($dados -and $dados.email) {
  $l = New-Object Windows.Controls.TextBlock; $l.Text = "Conta do chat já criada ($($dados.email))."; $l.Style = $win.FindResource('Mut'); $l.FontSize = 13
  [void](E 'listaConta').Children.Add($l)
} else {
  Campo 'nome' 'O teu nome' 'Aparece no chat' 'Rui' $false 'CONTA DO CHAT (FICA SÓ NO PORTÁTIL)'
  Campo 'email' 'Email' 'Pode ser inventado' 'rui@ia.local'
  Campo 'password' 'Palavra-passe' 'Em branco = gerar uma segura' '' $true
}
Campo 'tessie_token' 'Tesla (Tessie)' 'dash.tessie.com › Settings › API' (Ja 'tessie_token') $true 'CONECTORES (OPCIONAIS)'
Campo 'growatt_user' 'Solar: utilizador Growatt' 'O mesmo da app ShinePhone' (Ja 'growatt_user')
Campo 'growatt_password' 'Solar: palavra-passe' '' (Ja 'growatt_password') $true
Campo 'bravia_ip' 'TV Sony: IP' 'ex.: 192.168.1.40' (Ja 'bravia_ip')
Campo 'bravia_psk' 'TV Sony: chave' 'Controlo IP › chave pré-partilhada' (Ja 'bravia_psk') $true
Campo 'smartthings_token' 'Soundbar (SmartThings)' 'account.smartthings.com/tokens' (Ja 'smartthings_token') $true
Campo 'github_token' 'GitHub' 'github.com › Settings › Tokens (Contents, Actions, Workflows: Read and write)' (Ja 'github_token') $true
Campo 'hf_token' 'Hugging Face (FLUX 3)' 'huggingface.co › Settings › Access Tokens (Read)' (Ja 'hf_token') $true

# ---------------------------------------------------------------- Pagina 4: instalacao
$etapas = @(
  @{ k = '1/9'; n = 'Verificar o portátil'; w = 1 },
  @{ k = 'Perguntas'; n = 'Aplicar as escolhas'; w = 1 },
  @{ k = 'preparar'; n = 'Preparar'; w = 1 },
  @{ k = '2/9'; n = 'Instalar o Ollama'; w = 4 },
  @{ k = '3/9'; n = 'Descarregar os modelos de IA'; w = 30 },
  @{ k = '4/9'; n = 'Instalar o chat (Open WebUI)'; w = 12 },
  @{ k = '5/9'; n = 'Instalar as imagens (ComfyUI)'; w = 22 },
  @{ k = '6/9'; n = 'Conectores, voz e ditado'; w = 10 },
  @{ k = '7/9'; n = 'Tailscale'; w = 2 },
  @{ k = '8/9'; n = 'Firewall e arranque'; w = 2 },
  @{ k = '9/9'; n = 'Atalhos'; w = 1 },
  @{ k = 'Energia'; n = 'Energia'; w = 1 },
  @{ k = 'Arrancar tudo'; n = 'Arrancar e configurar o chat'; w = 6 },
  @{ k = 'entrar na conta'; n = 'Entrar no Tailscale'; w = 2 },
  @{ k = 'Codigo QR'; n = 'Ligação ao telemóvel'; w = 1 },
  @{ k = 'Verificacao final'; n = 'Verificação final'; w = 2 },
  @{ k = 'Teste automatico'; n = 'Experimentar a IA'; w = 5 },
  @{ k = 'Concluido'; n = 'Concluído'; w = 1 }
)
$pesoTotal = 0; foreach ($et in $etapas) { $pesoTotal += [int]$et.w }
if ($pesoTotal -le 0) { $pesoTotal = 1 }
$script:etapaIdx = -1; $script:etapaPct = 0; $script:feito = 0; $script:avisos = @()
$script:proc = $null; $script:prog = ''; $script:lidos = 0; $script:inicio = Get-Date
$linhasLog = New-Object System.Collections.Generic.List[string]

function Log($t) {
  $linhasLog.Add($t); while ($linhasLog.Count -gt 400) { $linhasLog.RemoveAt(0) }
  (E 'log').Text = ($linhasLog -join "`n"); (E 'svLog').ScrollToEnd()
}
function Total {
  $p = $script:feito + $(if ($script:etapaIdx -ge 0) { $etapas[$script:etapaIdx].w * $script:etapaPct / 100 } else { 0 })
  $v = [math]::Min(100, 100 * $p / $pesoTotal)
  (E 'pbTotal').Value = $v; (E 'pctTotal').Text = "$([int]$v) %"
}
function Nova-Etapa($titulo) {
  $i = -1
  for ($k = 0; $k -lt $etapas.Count; $k++) { if ($titulo -like "*$($etapas[$k].k)*") { $i = $k; break } }
  if ($i -lt 0) { Log "— $titulo"; return }
  # Etapas anteriores (incluindo as que foram saltadas) contam como feitas
  for ($k = [math]::Max(0, $script:etapaIdx); $k -lt $i; $k++) { $script:feito += $etapas[$k].w }
  $script:etapaIdx = $i; $script:etapaPct = 0
  (E 'etapaAtual').Text = "$($i + 1) de $($etapas.Count) · $($etapas[$i].n)"
  (E 'etapaTexto').Text = ''
  (E 'pbEtapa').IsIndeterminate = $true
  Log ""; Log "▶ $($etapas[$i].n)"
  Total
}
function Ler-Progresso {
  if (-not (Test-Path $script:prog)) { return }
  try {
    $fs = [IO.File]::Open($script:prog, 'Open', 'Read', 'ReadWrite')
    $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8)
    $tudo = $sr.ReadToEnd(); $sr.Close()
  } catch { return }
  $linhas = $tudo -split "`n"
  for ($i = $script:lidos; $i -lt $linhas.Count - 1; $i++) {
    $l = $linhas[$i]; $p = $l.IndexOf('|'); if ($p -lt 0) { continue }
    $tipo = $l.Substring(0, $p); $txt = $l.Substring($p + 1)
    switch ($tipo) {
      'ETAPA' { Nova-Etapa $txt }
      'OK'    { Log "  ✓ $txt"; (E 'etapaTexto').Text = $txt }
      'AVISO' { Log "  ! $txt"; $script:avisos += $txt; (E 'avisos').Text = "$($script:avisos.Count) aviso(s) — vê o registo em baixo." }
      'FALHA' { Log "  ✗ $txt"; $script:avisos += "ERRO: $txt" }
      'INFO'  { (E 'etapaTexto').Text = $txt }
      'PROG'  {
        $q = $txt.IndexOf('|'); $pct = [int]$txt.Substring(0, $q)
        (E 'pbEtapa').IsIndeterminate = $false; (E 'pbEtapa').Value = $pct
        (E 'etapaTexto').Text = "$($txt.Substring($q + 1))  ·  $pct %"
        $script:etapaPct = $pct; Total
      }
    }
  }
  $script:lidos = $linhas.Count - 1
}

$timer = New-Object Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(500)
$timer.Add_Tick({
  try { Passo-Timer } catch { try { Log "  (erro na janela: $($_.Exception.Message))" } catch { } }
})
function Passo-Timer {
  Ler-Progresso
  $el = (Get-Date) - $script:inicio
  (E 'tempo').Text = "{0:00}:{1:00}:{2:00}" -f [int]$el.TotalHours, $el.Minutes, $el.Seconds
  if ($script:revertendo -and $script:proc -and $script:proc.HasExited) {
    $timer.Stop(); Ler-Progresso
    (E 'etapaAtual').Text = 'Instalação revertida'
    (E 'pbEtapa').IsIndeterminate = $false; (E 'pbEtapa').Value = 100
    (E 'bCancelar').Visibility = 'Hidden'
    (E 'bSeguinte').Content = 'Fechar'; (E 'bSeguinte').IsEnabled = $true; $script:pagina = 5
    Log ''; Log 'Pronto: o que a instalação criou foi removido. Podes fechar e voltar a instalar quando quiseres.'
    return
  }
  if ($script:proc -and $script:proc.HasExited) {
    $timer.Stop(); Ler-Progresso
    if ($script:proc.ExitCode -eq 0) { Fim } else {
      (E 'etapaAtual').Text = 'A instalação parou com um erro'
      (E 'pbEtapa').IsIndeterminate = $false
      (E 'bSeguinte').Content = 'Fechar'; (E 'bSeguinte').IsEnabled = $true; $script:pagina = 5
      (E 'bCancelar').Content = 'Reverter o que foi feito'
      Log ''; Log "Corre «Diagnostico IA Local» no ambiente de trabalho e envia o zip ao Claude."
    }
  }
}

function Comecar {
  $ja = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*Setup-IA.ps1*-Progresso*' } | Select-Object -First 1
  if ($ja) {
    $m = [regex]::Match($ja.CommandLine, '-Progresso\s+"([^"]+)"')
    if ($m.Success -and (Test-Path $m.Groups[1].Value)) {
      $script:prog = $m.Groups[1].Value
      $script:proc = [Diagnostics.Process]::GetProcessById([int]$ja.ProcessId)
      $script:inicio = $ja.CreationDate
      Log "Já havia uma instalação a correr: a acompanhar o progresso dela."
      $timer.Start()
      return
    }
  }
  # FLUX 3: precisa de um token do Hugging Face (e da licenca aceite nessa conta). Sem ele, pergunta antes de comecar
  if ([bool]$cbFunc.flux3.IsChecked -and [bool]$cbFunc.imagens.IsChecked -and -not (Ja 'hf_token') -and -not $campos['hf_token'].Password.Trim() -and -not (Test-Path (Join-Path $HOME 'ComfyUI\workflows-ia\flux3-klein.json'))) {
    $rHf = [Windows.MessageBox]::Show("O FLUX 3 precisa de uma conta gratuita no Hugging Face.`n`nSim: abro as duas páginas. Na primeira aceitas a licença; na segunda crias um token do tipo Read e cola-lo no campo 'Hugging Face (FLUX 3)', na página da conta e dos conectores.`nNão: instalo tudo o resto e o FLUX 3 fica para depois.", 'IA Local', 'YesNo', 'Question')
    if ($rHf -eq 'Yes') {
      Start-Process 'https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy'
      Start-Process 'https://huggingface.co/settings/tokens/new?tokenType=read'
      return
    }
    $cbFunc.flux3.IsChecked = $false
  }
  $g = Modelo-De (E 'cbGrande').SelectedItem; $r = Modelo-De (E 'cbRapido').SelectedItem
  $ex = @($catalogo.Keys | Where-Object { $cbExtras[$_].IsChecked -and $_ -ne $g -and $_ -ne $r })
  $resp = [ordered]@{
    ram = RamSel; vram = VramSel; pasta = $script:pastaCentral
    semImagens = -not [bool]$cbFunc.imagens.IsChecked; realvis = [bool]$cbFunc.realvis.IsChecked; flux = [bool]$cbFunc.flux.IsChecked; flux3 = [bool]$cbFunc.flux3.IsChecked -and [bool]$cbFunc.imagens.IsChecked; qwenedit = [bool]$cbFunc.qwenedit.IsChecked; video = [bool]$cbFunc.video.IsChecked; videoSom = [bool]$cbFunc.videoSom.IsChecked
    semConectores = -not [bool]$cbFunc.conect.IsChecked; whisper = [bool]$cbFunc.whisper.IsChecked; repos = [bool]$cbFunc.repos.IsChecked
    permitirExecutar = [bool]$cbFunc.executar.IsChecked
    removerModelos = [bool]$cbFunc.limpar.IsChecked
    acoesWebAuto = [bool]$cbFunc.acoesauto.IsChecked
    semTailscale = -not [bool]$cbFunc.tailscale.IsChecked; funnel = [bool]$cbFunc.funnel.IsChecked -and [bool]$cbFunc.tailscale.IsChecked
    semArranque = -not [bool]$cbFunc.arranque.IsChecked; acordado = [bool]$cbFunc.acordado.IsChecked; tampa = [bool]$cbFunc.tampa.IsChecked
    basalt = [bool]$cbFunc.basalt.IsChecked -and [bool]$cbFunc.basalt.IsEnabled
    contexto128 = [bool]$cbFunc.contexto128.IsChecked -and [bool]$cbFunc.contexto128.IsEnabled
    flashnext = [bool]$cbFunc.flashnext.IsChecked -and [bool]$cbFunc.flashnext.IsEnabled
    mfa = [bool]$cbFunc.mfa.IsChecked
    modeloGrande = $g; modeloRapido = $r; modelosExtra = $ex
    contexto = [int](((E 'cbCtx').SelectedItem -replace '\D', '')) * 1024
    contextoManual = ([int](((E 'cbCtx').SelectedItem -replace '\D', '')) * 1024) -ne [int]$script:rec.contexto
  }
  foreach ($k in $campos.Keys) {
    $c = $campos[$k]
    $v = if ($c -is [Windows.Controls.PasswordBox]) { $c.Password } else { $c.Text }
    if ($v -and $v.Trim()) { $resp[$k] = $v.Trim() }
  }
  $arq = Join-Path $env:TEMP 'ia-local-respostas.json'
  [IO.File]::WriteAllText($arq, ($resp | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))
  $script:prog = Join-Path $env:TEMP ('ia-local-progresso-' + (Get-Date -Format 'yyyyMMddHHmmss') + '.txt')
  [IO.File]::WriteAllText($script:prog, '')
  $script:inicio = Get-Date
  $psi = New-Object Diagnostics.ProcessStartInfo
  $ps64 = Join-Path $env:windir 'sysnative\WindowsPowerShell\v1.0\powershell.exe'
  $psi.FileName = if (Test-Path $ps64) { $ps64 } else { Join-Path $env:windir 'System32\WindowsPowerShell\v1.0\powershell.exe' }
  $psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$setup`" -Respostas `"$arq`" -Progresso `"$($script:prog)`""
  $psi.UseShellExecute = $true
  $psi.WindowStyle = 'Hidden'
  $psi.WorkingDirectory = $aqui
  $script:proc = [Diagnostics.Process]::Start($psi)
  Log "A instalação começou. O registo completo fica em $HOME\setup-ia.log"
  $timer.Start()
}

# ---------------------------------------------------------------- Pagina 5: fim
function Fim {
  Ir 5
  $desk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'IA Local'
  $png = Join-Path $desk 'Ligar telemovel.png'
  if (Test-Path $png) {
    $bmp = New-Object Windows.Media.Imaging.BitmapImage
    $bmp.BeginInit(); $bmp.CacheOption = 'OnLoad'; $bmp.UriSource = New-Object Uri($png); $bmp.EndInit()
    (E 'qr').Source = $bmp
  }
  $cf = Join-Path $HOME 'conectores\codigo-ligacao.txt'
  if (Test-Path $cf) { $c6 = (Get-Content $cf -Raw).Trim(); if ($c6.Length -eq 6) { (E 'codigo').Text = $c6.Substring(0, 3) + ' ' + $c6.Substring(3) } }
  $el = (Get-Date) - $script:inicio
  (E 'resumoFim').Text = "Instalado em $([int]$el.TotalMinutes) minutos." + $(if ($script:avisos.Count) { " Houve $($script:avisos.Count) aviso(s): vê o registo." } else { ' Sem avisos.' }) +
    " No ambiente de trabalho tens «Painel IA Local», «Reparar IA Local» e «Diagnostico IA Local»."
}
(E 'bChat').Add_Click({ Start-Process 'http://localhost:8080' })
(E 'bPainel').Add_Click({ $p = Join-Path $HOME 'open-webui\Painel-IA.ps1'; if (Test-Path $p) { Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-STA', '-File', "`"$p`"" } })
# (se uma instalacao antiga ficou presa com o registo aberto, a nova escreve num ficheiro proprio: abre o mais recente)
(E 'bLog').Add_Click({
  $l = @(Get-Item (Join-Path $HOME 'setup-ia.log') -ErrorAction SilentlyContinue) + @(Get-ChildItem (Join-Path $HOME 'IA-Local-registos') -Filter 'setup-ia-*.log' -ErrorAction SilentlyContinue)
  $l = $l | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if ($l) { Start-Process notepad.exe "`"$($l.FullName)`"" }
})

# ---------------------------------------------------------------- Cancelar e reverter
function Cancelar-Reverter {
  $timer.Stop()
  if ($script:proc -and -not $script:proc.HasExited) { try { & taskkill.exe /T /F /PID $script:proc.Id 2>&1 | Out-Null } catch { } }
  if (-not (Test-Path $reverter)) { Log 'Falta o ficheiro Reverter-IA.ps1.'; return }
  (E 'bCancelar').IsEnabled = $false; (E 'bSeguinte').IsEnabled = $false
  (E 'etapaAtual').Text = 'A reverter o que foi instalado…'
  (E 'etapaTexto').Text = ''
  (E 'pbEtapa').IsIndeterminate = $true
  Log ''; Log '▶ A reverter o que foi instalado (pode pedir permissão de administrador)'
  $script:prog = Join-Path $env:TEMP ('ia-local-reverter-' + (Get-Date -Format 'yyyyMMddHHmmss') + '.txt')
  [IO.File]::WriteAllText($script:prog, '')
  $script:lidos = 0; $script:revertendo = $true; $script:inicio = Get-Date
  $psi = New-Object Diagnostics.ProcessStartInfo
  $ps64 = Join-Path $env:windir 'sysnative\WindowsPowerShell\v1.0\powershell.exe'
  $psi.FileName = if (Test-Path $ps64) { $ps64 } else { Join-Path $env:windir 'System32\WindowsPowerShell\v1.0\powershell.exe' }
  $psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$reverter`" -Progresso `"$($script:prog)`""
  $psi.UseShellExecute = $true
  $psi.WindowStyle = 'Hidden'
  $psi.WorkingDirectory = $aqui
  $script:proc = [Diagnostics.Process]::Start($psi)
  $timer.Start()
}
(E 'bCancelar').Add_Click({
  $r = [Windows.MessageBox]::Show("Cancelar a instalação e reverter o que foi feito?`n`nVai parar a instalação e remover o que ela instalou (programas, modelos, pastas, atalhos e regras). O que já tinhas antes de instalar fica como estava.`n`nNão pode ser desfeito.", 'IA Local', 'YesNo', 'Warning')
  if ($r -eq 'Yes') { Cancelar-Reverter }
})

# ---------------------------------------------------------------- Navegacao
(E 'bVoltar').Add_Click({ if ($script:pagina -gt 0) { Ir ($script:pagina - 1) } })
(E 'bSeguinte').Add_Click({
  switch ($script:pagina) {
    0 { Ir 1 }
    1 { Ir 2 }
    2 { Ir 3 }
    3 { Ir 4; Comecar }
    default { $win.Close() }
  }
})
$win.Add_Closing({
  param($s, $e)
  if ($script:proc -and -not $script:proc.HasExited) {
    $r = [Windows.MessageBox]::Show('A instalação ainda está a correr. Fechar a janela não a para (continua em segundo plano). Fechar mesmo assim?', 'IA Local', 'YesNo', 'Question')
    if ($r -ne 'Yes') { $e.Cancel = $true }
  }
})
Ir 0
[void]$win.ShowDialog()
