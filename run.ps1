# Inicia o Love Your Song usando o .venv, o executavel gerado ou o Python do sistema.
# Uso (na pasta love-your-song):  powershell -ExecutionPolicy Bypass -File run.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$pythonw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (Test-Path $pythonw) {
    Start-Process -FilePath $pythonw -ArgumentList "-m", "loveyoursong" -WorkingDirectory $PSScriptRoot
    exit 0
}

$exe = Join-Path $PSScriptRoot "dist\Love Your Song.exe"
if (Test-Path $exe) {
    Start-Process -FilePath $exe -WorkingDirectory $PSScriptRoot
    exit 0
}

if (Get-Command py -ErrorAction SilentlyContinue) {
    Start-Process -FilePath "py" -ArgumentList "-3", "-m", "loveyoursong" -WorkingDirectory $PSScriptRoot
    exit 0
}

Write-Host "Python 3 nao encontrado. Para preparar o projeto, execute nesta pasta:"
Write-Host "  py -3 -m venv .venv"
Write-Host "  .venv\Scripts\python.exe -m pip install -r requirements.txt"
exit 1
