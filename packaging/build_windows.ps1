# Transkript.exe'yi derler, self-test yapar ve Inno Setup kurulumunu üretir.
# CI'da (windows-latest) çalışır. Ortam değişkenleri:
#   SELF_TEST_MODEL  model klasörü verilirse paketle transkript self-test'i yapılır
#   SELF_TEST_AUDIO  self-test ses dosyası
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Version = (python -c "from src import __version__; print(__version__)").Trim()

Write-Host "==> Simge"
New-Item -ItemType Directory -Force build | Out-Null
python -c "from PIL import Image; Image.open('packaging/icon.png').save('build/Transkript.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

Write-Host "==> PyInstaller ($Version)"
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller packaging/transkript_win.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller başarısız" }

if ($env:SELF_TEST_MODEL) {
  Write-Host "==> Self-test (paketlenmiş exe)"
  $Out = Join-Path $Root "build\selftest.txt"
  $p = Start-Process -FilePath "dist\Transkript\Transkript.exe" -ArgumentList "--self-test", "`"$env:SELF_TEST_MODEL`"", "`"$env:SELF_TEST_AUDIO`"", "`"$Out`"" -PassThru
  $finished = $p.WaitForExit(600000)
  if (Test-Path "$Out.log") { Write-Host "Self-test adımları:"; Get-Content "$Out.log" | Out-Host }
  if (-not $finished) { $p.Kill(); throw "Self-test 10 dakikada bitmedi" }
  if ($p.ExitCode -ne 0) { throw "Self-test çıkış kodu $($p.ExitCode)" }
  $Text = Get-Content $Out -Raw -Encoding utf8
  Write-Host "Self-test transkripti: $Text"
  if ($Text -notmatch "(?i)test") { throw "Self-test transkripti beklenen kelimeyi içermiyor" }
}

Write-Host "==> Inno Setup"
$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) { $Iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $Iscc)) {
  choco install innosetup -y --no-progress | Out-Host
  $Iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
}
& $Iscc "/DAppVersion=$Version" packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup başarısız" }
Write-Host "==> Hazır: dist\Transkript-Windows-Kurulum.exe"
