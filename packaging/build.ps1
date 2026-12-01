<#
  Windows kurulum dosyasını (Output\kur.exe) baştan üretir. GitHub Actions da bu betiği çalıştırır.

  Kullanım (repo kökünde, PowerShell):
      powershell -ExecutionPolicy Bypass -File packaging\build.ps1
      powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipTests

  Gerekenler (yalnız derleyen PC'de; hedef PC'de hiçbir şey gerekmez):
      Python 3.11 (64-bit)  ·  Inno Setup 6  ·  internet (pip)

  Çıktılar:
      Output\kur.exe                          kurulum (yönetici gerekmez)
      Output\KompresorIzleme-tasinabilir.zip  kurulumsuz sürüm: aç, KompresorIzleme.exe'yi çalıştır
#>
param(
  [switch]$SkipTests,
  [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
Push-Location $Root
try {

function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what başarısız (çıkış kodu $LASTEXITCODE)" } }

Step 'Sanal ortam (.venv-build)'
if (-not (Test-Path '.venv-build\Scripts\python.exe')) { & $Python -m venv .venv-build; Check 'venv' }
$Py = Join-Path $Root '.venv-build\Scripts\python.exe'
& $Py -m pip install --upgrade pip | Out-Host; Check 'pip upgrade'
& $Py -m pip install -r requirements.txt -r requirements-dev.txt | Out-Host; Check 'pip install'

if (-not $SkipTests) {
  Step 'Testler'
  & $Py -m pytest -q tests; Check 'testler'
}

$Version = (& $Py -c "import app_info; print(app_info.APP_VERSION)").Trim(); Check 'sürüm okuma'
Write-Host "Sürüm: $Version"

Step 'PyInstaller (dist\KompresorIzleme)'
& $Py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\kompresor_izleme.spec; Check 'PyInstaller'
if (-not (Test-Path 'dist\KompresorIzleme\KompresorIzleme.exe')) { throw 'exe üretilmedi' }

Step 'Taşınabilir zip (Output\KompresorIzleme-tasinabilir.zip)'
New-Item -ItemType Directory -Force 'Output' | Out-Null
$zip = Join-Path $Root 'Output\KompresorIzleme-tasinabilir.zip'
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path 'dist\KompresorIzleme' -DestinationPath $zip -CompressionLevel Optimal
Write-Host "zip: $([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB"

Step 'Inno Setup (Output\kur.exe)'
function Find-Iscc {
  # Önce Inno Setup 6 (betik 6.x ile yazıldı), yoksa kurulu herhangi bir sürüm
  $c = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
         "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $c) {
    $c = Get-ChildItem "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe", "$env:ProgramFiles\Inno Setup *\ISCC.exe" `
           -ErrorAction SilentlyContinue | Select-Object -Last 1 -ExpandProperty FullName
  }
  return $c
}
$iscc = Find-Iscc
if (-not $iscc -and (Get-Command choco -ErrorAction SilentlyContinue)) {
  choco install innosetup --version 6.5.4 -y --no-progress | Out-Host
  $iscc = Find-Iscc
}
if (-not $iscc -or -not (Test-Path $iscc)) { throw 'Inno Setup 6 bulunamadı: https://jrsoftware.org/isdl.php' }
& $iscc "/DAppVersion=$Version" packaging\kur.iss | Out-Host; Check 'ISCC'

$out = Join-Path $Root 'Output\kur.exe'
Write-Host "`nHAZIR: $out  ($([math]::Round((Get-Item $out).Length / 1MB, 1)) MB)" -ForegroundColor Green
} finally { Pop-Location }
