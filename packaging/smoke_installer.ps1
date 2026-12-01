<#
  kur.exe'nin uçtan uca testi — YÖNETİCİ olarak çalışmalı (CI runner'ı yöneticidir).
  Gerçek sisteme kurar, denetler ve kaldırır. Kendi PC'nizde çalıştırırsanız mevcut kurulumu etkiler!
  Denetlenen isterler: K-3, K-5, K-6, K-8, S-1, S-2, S-3, S-4, S-7, V-1 ve kaldırma.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Setup = Join-Path $Root 'Output\kur.exe'
$Svc = 'KompresorIzleme'
$App = Join-Path $env:ProgramFiles 'KompresorIzleme'
$Data = Join-Path $env:ProgramData 'KompresorIzleme'
$Url = Join-Path $env:PUBLIC 'Desktop\Kompresör Harita İzleme.url'

function Wait-Health($port, $sec = 90) {
  for ($i = 0; $i -lt $sec; $i++) {
    try { $r = Invoke-RestMethod "http://127.0.0.1:$port/healthz" -TimeoutSec 2; if ($r.ok) { return $r } } catch {}
    Start-Sleep -Seconds 1
  }
  throw "Port $port üzerinde /healthz yanıt vermedi"
}
function Run-Setup([string[]]$argv) {
  $p = Start-Process $Setup -ArgumentList $argv -Wait -PassThru
  return $p.ExitCode
}
function Assert($cond, $msg) { if (-not $cond) { throw "BAŞARISIZ: $msg" } else { Write-Host "   OK: $msg" } }

Write-Host '1) Geçersiz port ile sessiz kurulum reddedilmeli (K-6)'
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/PORT=abc')
Assert ($code -ne 0) "geçersiz /PORT çıkış kodu $code"
Assert (-not (Get-Service $Svc -ErrorAction SilentlyContinue)) 'geçersiz portta servis kurulmadı'

Write-Host '2) Sessiz kurulum /PORT=9000 (K-6)'
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/PORT=9000', "/LOG=$env:TEMP\kur_log1.txt")
Assert ($code -eq 0) "kurulum çıkış kodu $code"
Assert (Test-Path "$App\KompresorIzleme.exe") 'Program Files altına kuruldu (K-3)'
$s = Get-Service $Svc
Assert ($s.Status -eq 'Running') 'servis çalışıyor (S-1)'
Assert ($s.StartType -eq 'Automatic') 'başlangıç türü Otomatik (S-2)'
$acct = (Get-CimInstance Win32_Service -Filter "Name='$Svc'").StartName
Assert ($acct -eq 'LocalSystem') "LocalSystem hesabı ($acct) (S-2)"
Wait-Health 9000 | Out-Null; Write-Host '   OK: panel 9000 portunda (S-7)'
Assert (Test-Path "$Data\config\active.json") 'veri ProgramData altında (V-1)'
Assert ((Test-Path $Url) -and ((Get-Content $Url -Raw) -match 'localhost:9000')) 'masaüstü kısayolu 9000 portuna gidiyor (K-8)'
$fail = (& sc.exe qfailure $Svc) -join ' '
Assert ($fail -match 'RESTART') 'sc failure yeniden başlatma eylemleri (S-4)'

Write-Host '3) Süreç öldürülünce kendiliğinden geri gelmeli (S-3)'
$pid1 = (Get-Process -Name KompresorIzleme).Id
Stop-Process -Id $pid1 -Force
Wait-Process -Id $pid1 -Timeout 15 -ErrorAction SilentlyContinue
Wait-Health 9000 60 | Out-Null
$pid2 = (Get-Process -Name KompresorIzleme).Id
Assert ($pid2 -and ($pid2 -ne $pid1)) "yeni süreçle yeniden başladı ($pid1 -> $pid2)"

Write-Host '4) Güncelleme: /PORT verilmeden tekrar kurulum önceki portu korumalı (K-5)'
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$env:TEMP\kur_log2.txt")
Assert ($code -eq 0) "güncelleme çıkış kodu $code"
Wait-Health 9000 | Out-Null; Write-Host '   OK: port 9000 korundu'

Write-Host '5) Kaldırma'
$code = (Start-Process "$App\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru).ExitCode
Assert ($code -eq 0) "kaldırma çıkış kodu $code"
# Kaldırıcı ve SCM işi biraz geç bitirebilir: servis kaybolana kadar bekle (en çok 30 sn)
for ($i = 0; $i -lt 30 -and (Get-Service $Svc -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Seconds 1 }
for ($i = 0; $i -lt 30 -and (Test-Path $Url); $i++) { Start-Sleep -Seconds 1 }
Assert (-not (Get-Service $Svc -ErrorAction SilentlyContinue)) 'servis kaldırıldı'
Assert (Test-Path "$Data\config\active.json") 'veri klasörü korundu'
Assert (-not (Test-Path $Url)) 'masaüstü kısayolu silindi'

Write-Host 'KURULUM DUMAN TESTİ GEÇTİ' -ForegroundColor Green
