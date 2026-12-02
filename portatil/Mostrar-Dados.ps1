# Mostra os dados de acesso da IA Local. As palavras-passe e chaves ficam guardadas cifradas
# (Windows DPAPI: so este utilizador, neste portatil, as consegue ler).
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = Join-Path $HOME 'open-webui\dados-ia-local.json'
if (-not (Test-Path $f)) { [System.Windows.Forms.MessageBox]::Show('Ainda nao ha dados. Corre primeiro o instalador da IA Local.', 'IA Local') | Out-Null; return }
$d = Get-Content $f -Raw | ConvertFrom-Json
function Ler($cifrado, $claro) {
  if ($cifrado) {
    try {
      $s = ConvertTo-SecureString $cifrado
      return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
    } catch { return '(nao foi possivel ler: foi guardada por outro utilizador)' }
  }
  if ($claro) { return [string]$claro }
  return ''
}
$pass = Ler $d.password_dpapi $d.password
$api = Ler $d.api_key_dpapi $d.api_key
$ck = Ler $d.chave_conectores_dpapi $d.chave_conectores

$txt = @"
Open WebUI (http://localhost:8080)
  Email:          $($d.email)
  Palavra-passe:  $pass
  Chave API:      $api

App Chat Local
  Endereco casa:  http://$($d.ip_casa):8080
  Endereco fora:  $(if ($d.ip_tailscale) { "http://$($d.ip_tailscale):8080" } else { '(sem Tailscale)' })
  Chave conectores: $ck
  Painel de estado: http://localhost:8765/estado?k=$ck

Cockpit no Tesla
  Endereco:       $(if ($d.publico) { $d.publico } else { '(sem endereco publico)' })

Para configurar a app: Definicoes > Ler codigo QR do portatil (imagem 'Ligar telemovel.png').
"@

$form = New-Object System.Windows.Forms.Form
$form.Text = 'IA Local - os teus dados'
$form.Size = New-Object System.Drawing.Size(620, 470)
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object System.Drawing.Font('Segoe UI', 10)
$caixa = New-Object System.Windows.Forms.TextBox
$caixa.Multiline = $true; $caixa.ReadOnly = $true; $caixa.Text = $txt
$caixa.Font = New-Object System.Drawing.Font('Consolas', 10)
$caixa.Location = New-Object System.Drawing.Point(12, 12); $caixa.Size = New-Object System.Drawing.Size(580, 340)
$caixa.ScrollBars = 'Vertical'
$form.Controls.Add($caixa)
function Botao($texto, $x, $acao) {
  $b = New-Object System.Windows.Forms.Button
  $b.Text = $texto; $b.Location = New-Object System.Drawing.Point($x, 365); $b.Size = New-Object System.Drawing.Size(185, 34)
  $b.Add_Click($acao); $form.Controls.Add($b)
}
Botao 'Copiar palavra-passe' 12 { Set-Clipboard -Value $pass }
Botao 'Copiar chave API' 205 { Set-Clipboard -Value $api }
Botao 'Fechar' 398 { $form.Close() }
$form.Add_FormClosed({ try { Set-Clipboard -Value ' ' } catch { } })
[void]$form.ShowDialog()
