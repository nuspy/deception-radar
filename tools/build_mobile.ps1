# Costruisce l'app del telefono: pagina mobile (Vite) copiata negli asset di Flutter, poi l'APK.
#   powershell -File tools\build_mobile.ps1            APK di release (firmata con la chiave di debug)
#   powershell -File tools\build_mobile.ps1 -Debug     APK di debug
param([switch]$Debug)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location "$root\ui"
npx vite build --config vite.mobile.config.ts
Pop-Location
$web = "$root\mobile\assets\web"
if (Test-Path $web) { Remove-Item -Recurse -Force $web }
New-Item -ItemType Directory -Force $web | Out-Null
Copy-Item -Recurse "$root\ui\dist-mobile\*" $web
Push-Location "$root\mobile"
$flutter = if (Get-Command flutter -ErrorAction SilentlyContinue) { "flutter" } else { "E:\Dev\flutter\bin\flutter.bat" }
if ($Debug) { & $flutter build apk --debug } else { & $flutter build apk --release }
Pop-Location
Get-ChildItem "$root\mobile\build\app\outputs\flutter-apk\*.apk" | Select-Object Name, Length
