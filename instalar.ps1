# Instala malambitoefectivoflow desde el código. Necesita Python 3.10 o más nuevo
# (winget install Python.Python.3.12). Si solo quieres usarlo, baja el instalador de Releases.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$check = "import sys; sys.exit(sys.version_info < (3, 10))"
$py = $null
foreach ($cand in @("py", "python")) {
    if (Get-Command $cand -ErrorAction SilentlyContinue) {
        & $cand -c $check
        if ($LASTEXITCODE -eq 0) { $py = $cand; break }
    }
}
if (-not $py) {
    Write-Host "No encuentro Python 3.10 o más nuevo. Instálalo con:  winget install Python.Python.3.12" -ForegroundColor Yellow
    exit 1
}

if (Test-Path ".venv") { Remove-Item ".venv" -Recurse -Force }
& $py -m venv --without-pip .venv
if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el entorno" }
& $py -m pip --python "$PSScriptRoot\.venv\Scripts\python.exe" install --no-compile -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias" }
& .\.venv\Scripts\python.exe -m malambito.shortcuts
Write-Host "`nListo. Abre malambitoefectivoflow desde el escritorio o el menú Inicio." -ForegroundColor Green
