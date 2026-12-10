# Atualiza as dependências do PWM sem arriscar a app.
#
#   powershell -ExecutionPolicy Bypass -File scripts\atualizar_dependencias.ps1
#
# 1. Cria um venv de teste à parte (%LOCALAPPDATA%\pwm\venv-teste), nunca o da app.
# 2. Instala aí as versões mais recentes das dependências diretas (requirements-diretas.txt).
# 3. Corre o pytest com esse venv. Se algum teste falhar, para e não muda nada.
# 4. Se passar tudo, reescreve requirements.txt com as versões exatas e mostra o que mudou.
# O venv da app só muda depois, com `pip install -r requirements.txt`, quando o dono decidir (e depois do commit).

$ErrorActionPreference = "Stop"
$projeto = Split-Path -Parent $PSScriptRoot
$pwm = Join-Path $env:LOCALAPPDATA "pwm"
$app = Join-Path $pwm "venv\Scripts\python.exe"
$teste = Join-Path $pwm "venv-teste"
$py = Join-Path $teste "Scripts\python.exe"

if (-not (Test-Path $app)) { Write-Host "Não encontrei o venv da app em $app." -ForegroundColor Red; exit 1 }

Write-Host "1/4 A criar o venv de teste em $teste ..."
if (Test-Path $teste) { Remove-Item -Recurse -Force $teste }
& $app -m venv $teste
if ($LASTEXITCODE -ne 0) { Write-Host "Falhou a criação do venv de teste." -ForegroundColor Red; exit 1 }

Write-Host "2/4 A instalar as versões mais recentes ..."
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -r (Join-Path $projeto "requirements-diretas.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "Falhou a instalação. requirements.txt não mudou." -ForegroundColor Red; exit 1 }

Write-Host "3/4 A correr os testes com as versões novas ..."
Push-Location $projeto
try { & $py -m pytest -q } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) {
    Write-Host "Há testes a falhar com as versões novas. requirements.txt NÃO mudou; a app continua como estava." -ForegroundColor Red
    exit 1
}

Write-Host "4/4 Testes a passar: a escrever requirements.txt ..."
$destino = Join-Path $projeto "requirements.txt"
$antes = @()
if (Test-Path $destino) { $antes = Get-Content $destino | ForEach-Object { $_.Trim([char]0xFEFF) } }
$novo = & $py -m pip freeze --exclude-editable | Sort-Object
[System.IO.File]::WriteAllLines($destino, [string[]]$novo, (New-Object System.Text.UTF8Encoding($false)))

$mudou = Compare-Object $antes $novo
if (-not $mudou) {
    Write-Host "Já estava tudo na versão mais recente: requirements.txt ficou igual." -ForegroundColor Green
} else {
    Write-Host "O que mudou (<= sai, => entra):" -ForegroundColor Green
    $mudou | Sort-Object { $_.InputObject } | ForEach-Object { Write-Host ("  {0} {1}" -f $_.SideIndicator, $_.InputObject) }
    Write-Host ""
    Write-Host "Para atualizar a app (com ela fechada):"
    Write-Host "  & `"$app`" -m pip install -r requirements.txt"
}
Remove-Item -Recurse -Force $teste
