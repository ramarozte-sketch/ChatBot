# Atualizacao sem janelas (pedida pela app do telemovel): corre o Setup com as respostas da ultima instalacao.
$r = Join-Path $HOME 'IA-Local-respostas.json'
$p = Join-Path $env:TEMP 'ia-local-atualizacao.txt'
$a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'Setup-IA.ps1'), '-Progresso', $p)
if (Test-Path -LiteralPath $r) { $a += @('-Respostas', $r) } else { $a += '-SemPerguntas' }
Start-Process powershell -ArgumentList $a -WindowStyle Hidden -WorkingDirectory $PSScriptRoot
