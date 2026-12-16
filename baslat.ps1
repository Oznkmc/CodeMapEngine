<#
.SYNOPSIS
    CodeMap'i tek komutla başlatır: backend (8000) ve frontend (5173) ayrı
    pencerelerde açılır, hazır olunca tarayıcı açılır.

.DESCRIPTION
    - .venv ya da frontend/node_modules yoksa önce kurulumu yapar.
    - Port zaten kullanılıyorsa o sunucuyu yeniden başlatmaz.
    - Sunucuları durdurmak için açılan pencereleri kapatmanız yeterli.

.EXAMPLE
    .\baslat.ps1
    .\baslat.ps1 -TarayiciAcma
#>
param(
    [switch]$TarayiciAcma
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$frontendUrl = 'http://localhost:5173'

function Write-Adim($mesaj) { Write-Host "-> $mesaj" -ForegroundColor Cyan }

function Test-PortDinleniyor([int]$port) {
    $null -ne (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Start-SunucuPenceresi([string]$baslik, [string]$komut) {
    $script = "`$Host.UI.RawUI.WindowTitle = '$baslik'; Set-Location -LiteralPath '$root'; $komut"
    Start-Process powershell -WorkingDirectory $root -ArgumentList '-NoExit', '-NoProfile', '-Command', $script | Out-Null
}

# --- Ön koşullar -----------------------------------------------------------
foreach ($arac in 'git', 'npm') {
    if (-not (Get-Command $arac -ErrorAction SilentlyContinue)) {
        Write-Host "'$arac' bulunamadı. Lütfen kurup yeniden deneyin." -ForegroundColor Red
        exit 1
    }
}

# --- İlk kurulum (yalnızca eksikse) --------------------------------------------
if (-not (Test-Path $python)) {
    Write-Adim 'Python sanal ortamı oluşturuluyor (.venv)'
    python -m venv (Join-Path $root '.venv')
    Write-Adim 'Python bağımlılıkları kuruluyor'
    & $python -m pip install -r (Join-Path $root 'requirements-dev.txt')
}
if (-not (Test-Path (Join-Path $root 'frontend\node_modules'))) {
    Write-Adim 'Frontend bağımlılıkları kuruluyor (npm install)'
    npm --prefix (Join-Path $root 'frontend') install
}

# --- Sunucular -------------------------------------------------------------
if (Test-PortDinleniyor 8000) {
    Write-Adim 'Backend zaten çalışıyor (port 8000)'
} else {
    Write-Adim 'Backend başlatılıyor (port 8000)'
    Start-SunucuPenceresi 'CodeMap backend' "& '.venv\Scripts\python.exe' -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000"
}

if (Test-PortDinleniyor 5173) {
    Write-Adim 'Frontend zaten çalışıyor (port 5173)'
} else {
    Write-Adim 'Frontend başlatılıyor (port 5173)'
    Start-SunucuPenceresi 'CodeMap frontend' 'npm --prefix frontend run dev -- --port 5173 --strictPort'
}

# --- Hazır olmasını bekle ----------------------------------------------------
Write-Adim 'Sunucuların hazır olması bekleniyor'
$hazir = $false
for ($i = 0; $i -lt 60 -and -not $hazir; $i++) {
    $hazir = (Test-PortDinleniyor 8000) -and (Test-PortDinleniyor 5173)
    if (-not $hazir) { Start-Sleep -Milliseconds 500 }
}

if (-not $hazir) {
    Write-Host 'Sunucular 30 saniyede açılmadı. Açılan pencerelerdeki hata mesajlarına bakın.' -ForegroundColor Yellow
    exit 1
}

Write-Host ''
Write-Host "CodeMap hazır: $frontendUrl" -ForegroundColor Green
Write-Host 'Durdurmak için "CodeMap backend" ve "CodeMap frontend" pencerelerini kapatın.'

if (-not $TarayiciAcma) { Start-Process $frontendUrl }
