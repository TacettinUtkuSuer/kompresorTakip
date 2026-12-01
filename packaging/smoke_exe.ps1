<#
  Derlenmiş exe'nin duman testi (kurulumsuz). CI'da build.ps1'den sonra çalışır.
  Denetler: exe açılıyor mu, port/veri ortam değişkenleri (S-7, V-2), geçersiz portta varsayılana
  düşme, statik dosyalar ve plotly.min.js (exe içinden), veri klasörüne yazma,
  --port argümanı ve tek kopya kuralı (Y-5). Yönetici yetkisi gerekmez.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Exe = Join-Path $Root 'dist\KompresorIzleme\KompresorIzleme.exe'
$DefaultPort = 8990

function Wait-Health($port, $sec = 90) {
  for ($i = 0; $i -lt $sec; $i++) {
    try { $r = Invoke-RestMethod "http://127.0.0.1:$port/healthz" -TimeoutSec 2; if ($r.ok) { return $r } } catch {}
    Start-Sleep -Seconds 1
  }
  throw "Port $port üzerinde /healthz yanıt vermedi"
}
function Start-App($port, $data, [string[]]$extra = @()) {
  $env:KOMPRESOR_IZLEME_PORT = $port
  $env:KOMPRESOR_IZLEME_DATA = $data
  $log = Join-Path $data 'stdout.txt'; New-Item -ItemType Directory -Force $data | Out-Null
  # --background: CI'da tarayıcı açılmasın
  return Start-Process -FilePath $Exe -ArgumentList (@('--background') + $extra) -PassThru -NoNewWindow `
    -RedirectStandardOutput $log -RedirectStandardError "$log.err"
}

function Stop-App($proc) {
  Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  Wait-Process -Id $proc.Id -Timeout 15 -ErrorAction SilentlyContinue
}

$data = Join-Path ([IO.Path]::GetTempPath()) ('kiz_smoke_' + [guid]::NewGuid())

Write-Host '1) Geçerli port (8991) + özel veri klasörü'
$p = Start-App '8991' $data
try {
  $h = Wait-Health 8991
  Write-Host "   healthz OK, sürüm $($h.version)"
  $index = Invoke-WebRequest 'http://127.0.0.1:8991/' -UseBasicParsing
  if ($index.StatusCode -ne 200 -or $index.Content -notmatch 'Kompres') { throw 'index.html servis edilmedi' }
  $js = Invoke-WebRequest 'http://127.0.0.1:8991/vendor/plotly.min.js' -UseBasicParsing
  if ($js.StatusCode -ne 200 -or $js.RawContentLength -lt 1000000) { throw 'plotly.min.js exe içinden servis edilmedi' }
  $state = Invoke-RestMethod 'http://127.0.0.1:8991/api/state'
  if ($state.app.data_dir -ne $data) { throw "veri klasörü yanlış: $($state.app.data_dir)" }
  if (-not (Test-Path (Join-Path $data 'config\active.json'))) { throw 'active.json veri klasörüne yazılmadı' }
  if (-not (Test-Path (Join-Path $data 'maps\ornek_stage_tablo.txt'))) { throw 'örnek haritalar kopyalanmadı' }
  if (-not (Test-Path (Join-Path $data 'logs\system.log'))) { throw 'system.log yazılmadı' }
  Start-Sleep -Seconds 3
  $live = Invoke-RestMethod 'http://127.0.0.1:8991/api/live'
  if (-not $live.plc.connected) { throw 'simülasyon verisi akmıyor' }
  Write-Host '   statik dosyalar, plotly.min.js, veri klasörü, simülasyon: OK'
  try {
    Invoke-WebRequest 'http://127.0.0.1:8991/api/export/plot1.png' -UseBasicParsing -TimeoutSec 120 -OutFile (Join-Path $data 'plot1.png') | Out-Null
    Write-Host '   PNG export (Kaleido): OK'
  } catch { Write-Warning "   PNG export çalışmadı (kritik değil): $_" }

  Write-Host '   Tek kopya: aynı portta ikinci exe hemen çıkmalı (Y-5)'
  $second = Start-App '8991' "$data-tek"
  if (-not $second.WaitForExit(30000)) { Stop-App $second; throw 'ikinci kopya çıkmadı (tek kopya kuralı)' }
  Invoke-RestMethod 'http://127.0.0.1:8991/healthz' -TimeoutSec 10 | Out-Null
  Write-Host '   OK'
} finally { Stop-App $p }

Write-Host "2) Geçersiz port ('abc') -> varsayılan $DefaultPort"
$data2 = "$data-2"
$p = Start-App 'abc' $data2
try { Wait-Health $DefaultPort | Out-Null; Write-Host '   OK' }
finally { Stop-App $p }

Write-Host '3) --port argümanı ortam değişkenini ezer (8993)'
$data3 = "$data-3"
$p = Start-App '8992' $data3 @('--port', '8993')
try { Wait-Health 8993 | Out-Null; Write-Host '   OK' }
finally { Stop-App $p }

Remove-Item $data, $data2, $data3, "$data-tek" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item Env:KOMPRESOR_IZLEME_PORT, Env:KOMPRESOR_IZLEME_DATA -ErrorAction SilentlyContinue
Write-Host 'EXE DUMAN TESTİ GEÇTİ' -ForegroundColor Green
