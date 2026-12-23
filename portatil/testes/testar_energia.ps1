# Corre no GitHub (Windows): cria as tarefas dos modos de energia com o codigo do instalador e usa-as a partir dos conectores.
$ErrorActionPreference = 'Stop'
$t = [IO.File]::ReadAllText((Join-Path $PSScriptRoot '..\Setup-IA.ps1')) -replace "`r`n", "`n"
$i = $t.IndexOf('$energiaBase = @'''); $j = $t.IndexOf('# Servicos que ficaram a correr na sessao 0', $i)
if ($i -lt 0 -or $j -lt 0) { throw 'nao encontrei o bloco dos modos de energia' }
$script:oks = @(); $script:avisos = @()
function Ok($x) { $script:oks += $x; Write-Host "OK  $x" }
function Aviso($x) { $script:avisos += $x; Write-Host "AVISO $x" }
function Escrever-Utf8($p, $x) { [IO.File]::WriteAllText($p, $x, (New-Object Text.UTF8Encoding $false)) }
function Executar-Admin($c) {
  $b = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($c))
  $p = Start-Process powershell -Wait -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $b
  return ($p.ExitCode -eq 0)
}
$bloco = [ScriptBlock]::Create($t.Substring($i, $j - $i))
. $bloco
if ($script:avisos) { throw 'as tarefas nao ficaram criadas' }
$n = @(Get-ScheduledTask | Where-Object { $_.TaskName -like 'IA Local (energia *' }).Count
if ($n -ne 4) { throw "esperava 4 tarefas, ha $n" }
. $bloco   # segunda vez: nao pede administrador outra vez
if ($script:oks.Count -ne 2) { throw 'a segunda instalacao devia aproveitar as tarefas' }
Start-ScheduledTask -TaskName 'IA Local (energia desempenho)'
$f = Join-Path $env:ProgramData 'IA-Local-energia\estado.json'
for ($k = 0; $k -lt 60 -and -not (Test-Path $f); $k++) { Start-Sleep -Milliseconds 500 }
$d = Get-Content $f -Raw | ConvertFrom-Json
Write-Host "estado: $($d | ConvertTo-Json -Compress)"
if ($d.pedido -ne 3) { throw 'pedido errado' }
if (-not $d.erro) { throw 'esta maquina nao e um Legion: devia haver erro' }
Write-Host 'OK  tarefas de energia'
