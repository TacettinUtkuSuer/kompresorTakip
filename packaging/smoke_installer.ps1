<#
  kur.exe'nin uçtan uca testi. Kurulum KULLANICI BAŞINA olduğu için yönetici gerekmez (v8).
  Çalıştıran kullanıcının profiline gerçekten kurar, denetler ve kaldırır:
  kendi PC'nizde çalıştırırsanız mevcut kurulumunuzu etkiler!
  Denetlenen isterler: Y-1, Y-2, Y-4, K-3, K-5, K-6, K-8, S-7 ve kaldırma.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Setup = Join-Path $Root 'Output\kur.exe'
$ExeName = 'KompresorIzleme'
$App = Join-Path $env:LOCALAPPDATA 'Programs\KompresorIzleme'
$Data = Join-Path $env:LOCALAPPDATA 'KompresorIzleme'
$Shell = New-Object -ComObject WScript.Shell
$Desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Kompresör Harita İzleme.lnk'
$Startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Kompresör Harita İzleme.lnk'

function Wait-Health($port, $sec = 90) {
  for ($i = 0; $i -lt $sec; $i++) {
    try { $r = Invoke-RestMethod "http://127.0.0.1:$port/healthz" -TimeoutSec 2; if ($r.ok) { return $r } } catch {}
    Start-Sleep -Seconds 1
  }
  throw "Port $port üzerinde /healthz yanıt vermedi"
}
# Start-Process -Wait alt süreçleri de bekler; kurulum uygulamayı başlattığı için asla bitmez.
# Bu yüzden yalnız kur.exe sürecinin kendisi beklenir.
function Wait-Exit($p, $what, $sec = 600) {
  $null = $p.Handle   # ExitCode'un okunabilmesi için
  if (-not $p.WaitForExit($sec * 1000)) { throw "$what $sec sn içinde bitmedi" }
  return $p.ExitCode
}
function Run-Setup([string[]]$argv) {
  return Wait-Exit (Start-Process $Setup -ArgumentList $argv -PassThru) 'kur.exe'
}
function Assert($cond, $msg) { if (-not $cond) { throw "BAŞARISIZ: $msg" } else { Write-Host "   OK: $msg" } }
# Kısayol argümanlarını okur. pwsh 7'de WScript.Shell kısayol özellikleri boş dönebildiği için
# önce Shell.Application, sonra WScript.Shell, son çare Windows PowerShell 5.1 denenir; hepsi yazdırılır.
function Get-LnkArgs([string]$lnk) {
  $vals = @()
  try {
    $sh = New-Object -ComObject Shell.Application
    $item = $sh.Namespace((Split-Path $lnk)).ParseName((Split-Path $lnk -Leaf))
    $vals += [string]$item.GetLink.Arguments
  } catch { $vals += "" ; Write-Host "   (Shell.Application okunamadı: $_)" }
  try { $vals += [string]$Shell.CreateShortcut($lnk).Arguments } catch { $vals += "" }
  try {
    $esc = $lnk.Replace("'", "''")
    $vals += [string](powershell.exe -NoProfile -Command "(New-Object -ComObject WScript.Shell).CreateShortcut('$esc').Arguments")
  } catch { $vals += "" }
  Write-Host ("   kısayol argümanları [" + (Split-Path $lnk -Leaf) + "]: " + (($vals | ForEach-Object { "'$_'" }) -join ' | '))
  $ok = $vals | Where-Object { $_ -and $_.Trim() } | Select-Object -First 1
  if ($ok) { return $ok.Trim() } else { return '' }
}
function App-Running { [bool](Get-Process -Name $ExeName -ErrorAction SilentlyContinue) }

Write-Host '1) Geçersiz port ile sessiz kurulum reddedilmeli (K-6)'
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/PORT=abc')
Assert ($code -ne 0) "geçersiz /PORT çıkış kodu $code"
Assert (-not (Test-Path "$App\KompresorIzleme.exe")) 'geçersiz portta kurulmadı'

Write-Host '2) Sessiz kurulum /PORT=9000 (K-6)'
$log1 = "$env:TEMP\kur_log1.txt"
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/PORT=9000', "/LOG=$log1")
Assert ($code -eq 0) "kurulum çıkış kodu $code"
$setupLog = Get-Content $log1 -Raw
($setupLog -split "`n") | Select-String 'install mode|root key|Panel|UYARI|başlatılıyor' | ForEach-Object { Write-Host "   log: $_" }
# Y-1: Inno Setup yönetici kipine geçmedi (runner yönetici olsa bile kurulum kullanıcı başına)
Assert ($setupLog -match 'Administrative install mode:\s*No') 'yönetici kipi kullanılmadı (Y-1)'
Assert ($setupLog -match 'Install mode root key:\s*HKEY_CURRENT_USER') 'kayıt defteri yalnız HKCU (Y-1)'
Assert (Test-Path "$App\KompresorIzleme.exe") 'LOCALAPPDATA\Programs altına kuruldu (Y-2, K-3)'
Wait-Health 9000 | Out-Null; Write-Host '   OK: kurulum sonrası panel 9000 portunda çalışıyor (S-7)'
Assert (Test-Path "$Data\config\active.json") 'veri LOCALAPPDATA altında (Y-2)'
Assert (-not (Get-Service $ExeName -ErrorAction SilentlyContinue)) 'Windows servisi yok'
Assert (Test-Path $Desktop) 'masaüstü kısayolu var (K-8)'
$dargs = Get-LnkArgs $Desktop
Assert ($dargs -match '--port 9000') "masaüstü kısayolu: $dargs (K-8)"
Assert (Test-Path $Startup) 'Başlangıç klasöründe kısayol var (Y-4)'
$sargs = Get-LnkArgs $Startup
Assert (($sargs -match '--port 9000') -and ($sargs -match '--background')) "Başlangıç kısayolu: $sargs (Y-4)"

Write-Host '3) Başlangıç kısayolu uygulamayı başlatabilmeli (oturum açılışının benzetimi, Y-4)'
Get-Process -Name $ExeName -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Assert (-not (App-Running)) 'uygulama kapatıldı'
Start-Process $Startup
Wait-Health 9000 | Out-Null; Write-Host '   OK: Başlangıç kısayoluyla panel açıldı'

Write-Host '4) Güncelleme: /PORT verilmeden tekrar kurulum önceki portu korumalı (K-5)'
$code = Run-Setup @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$env:TEMP\kur_log2.txt")
Assert ($code -eq 0) "güncelleme çıkış kodu $code"
Wait-Health 9000 | Out-Null; Write-Host '   OK: port 9000 korundu, uygulama yeniden başladı'

Write-Host '5) Kaldırma'
$code = Wait-Exit (Start-Process "$App\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru) 'kaldırıcı'
Assert ($code -eq 0) "kaldırma çıkış kodu $code"
for ($i = 0; $i -lt 30 -and ((Test-Path $Desktop) -or (App-Running)); $i++) { Start-Sleep -Seconds 1 }
Assert (-not (App-Running)) 'uygulama kapatıldı'
Assert (-not (Test-Path $Desktop)) 'masaüstü kısayolu silindi'
Assert (-not (Test-Path $Startup)) 'Başlangıç kısayolu silindi'
Assert (Test-Path "$Data\config\active.json") 'veri klasörü korundu'

Write-Host 'KURULUM DUMAN TESTİ GEÇTİ' -ForegroundColor Green
