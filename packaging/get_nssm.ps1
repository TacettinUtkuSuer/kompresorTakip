<#
  NSSM (Non-Sucking Service Manager) indirir -> packaging\bin\nssm.exe
  Kullanılan sürüm: 2.24-101 (Windows 10 1703+ ile uyumlu düzeltmeleri içerir).
  İnternet yoksa nssm.exe'yi (64-bit, win64 klasöründeki) elle packaging\bin\ içine koyun.
#>
param([string]$Dest = (Join-Path $PSScriptRoot 'bin'))
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# Windows PowerShell 5.1 varsayılan olarak eski TLS kullanabilir
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$target = Join-Path $Dest 'nssm.exe'
if (Test-Path $target) { Write-Host "nssm.exe zaten var: $target"; return }

$urls = @(
  'https://nssm.cc/ci/nssm-2.24-101-g897c7ad.zip',
  'https://nssm.cc/release/nssm-2.24.zip'
)
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("nssm_" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
foreach ($u in $urls) {
  for ($i = 1; $i -le 3; $i++) {
    try {
      Write-Host "NSSM indiriliyor ($i/3): $u"
      $zip = Join-Path $tmp 'nssm.zip'
      Invoke-WebRequest -Uri $u -OutFile $zip -UseBasicParsing -TimeoutSec 90
      Expand-Archive -Path $zip -DestinationPath $tmp -Force
      $exe = Get-ChildItem $tmp -Recurse -Filter nssm.exe | Where-Object { $_.FullName -match 'win64' } | Select-Object -First 1
      if ($exe) { Copy-Item $exe.FullName $target -Force; Write-Host "OK: $target"; return }
    } catch { Write-Warning $_; Start-Sleep -Seconds 5 }
  }
}

# Yedek yol: Chocolatey paketi (GitHub Actions Windows imajlarında choco hazırdır)
if (Get-Command choco -ErrorAction SilentlyContinue) {
  Write-Host 'nssm.cc erişilemedi; Chocolatey ile deneniyor...'
  choco install nssm -y --no-progress | Out-Host
  $lib = Join-Path $env:ChocolateyInstall 'lib'
  $exe = Get-ChildItem $lib -Recurse -Filter nssm.exe -ErrorAction SilentlyContinue |
         Where-Object { $_.FullName -match 'nssm' -and $_.FullName -notmatch 'win32' } | Select-Object -First 1
  if ($exe) { Copy-Item $exe.FullName $target -Force; Write-Host "OK (choco): $target"; return }
}
throw 'nssm.exe indirilemedi. Elle packaging\bin\nssm.exe olarak koyun (https://nssm.cc/download).'
