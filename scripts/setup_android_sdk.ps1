# اسکریپت نصب خودکار شبیه‌ساز سبک اندروید برای ویندوز (PowerShell)
# بدون نیاز به نصب Android Studio - نصب مستقیم ADB + QEMU Emulator + AVD

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir
$SdkDir = if ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $ProjectDir ".android-sdk" }
$AvdName = if ($env:AVD_NAME) { $env:AVD_NAME } else { "MiniPixel_API34" }
$ApiLevel = "android-34"
$SysImg = "system-images;$ApiLevel;google_apis;x86_64"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "🤖 نصب خودکار شبیه‌ساز سبک اندروید روی ویندوز" -ForegroundColor Cyan
Write-Host "📂 مسیر نصب SDK: $SdkDir"
Write-Host "📱 نام دستگاه مجازی (AVD): $AvdName"
Write-Host "========================================================" -ForegroundColor Cyan

if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    Write-Host "⚠️ جاوا (JDK 17+) روی سیستم پیدا نشد!" -ForegroundColor Yellow
    Write-Host "می‌توانید با دستور زیر در PowerShell نصب کنید:"
    Write-Host "  winget install EclipseAdoptium.Temurin.17.JDK"
    exit 1
}

$CmdlineDir = Join-Path $SdkDir "cmdline-tools"
$LatestDir = Join-Path $CmdlineDir "latest"
$SdkManager = Join-Path $LatestDir "bin\sdkmanager.bat"

New-Item -ItemType Directory -Force -Path $CmdlineDir | Out-Null

if (-not (Test-Path $SdkManager)) {
    $ZipUrl = "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"
    $ZipPath = Join-Path $env:TEMP "commandlinetools-win.zip"
    Write-Host "⬇️ در حال دانلود Android Command-Line Tools..."
    Invoke-WebRequest -Uri $ZipUrl -OutFile $ZipPath
    if (Test-Path $LatestDir) { Remove-Item -Recurse -Force $LatestDir }
    Expand-Archive -Path $ZipPath -DestinationPath $CmdlineDir -Force
    Rename-Item -Path (Join-Path $CmdlineDir "cmdline-tools") -NewName "latest"
    Remove-Item -Force $ZipPath
}

$env:ANDROID_SDK_ROOT = $SdkDir
$env:ANDROID_HOME = $SdkDir
$env:PATH = "$LatestDir\bin;$SdkDir\platform-tools;$SdkDir\emulator;$env:PATH"

Write-Host "✅ تایید لایسنس‌های Android SDK..."
1..30 | ForEach-Object { "y" } | & $SdkManager --licenses | Out-Null

Write-Host "⬇️ در حال نصب ADB، موتور شبیه‌ساز (QEMU) و سیستم‌عامل اندروید..."
& $SdkManager --install "platform-tools" "emulator" "platforms;$ApiLevel" $SysImg

$AvdManager = Join-Path $LatestDir "bin\avdmanager.bat"
Write-Host "🛠 در حال ساخت شبیه‌ساز '$AvdName'..."
"no" | & $AvdManager create avd --force --name $AvdName --package $SysImg --device "pixel_5"

$AvdConfig = Join-Path $HOME ".android\avd\$AvdName.avd\config.ini"
if (Test-Path $AvdConfig) {
    Add-Content -Path $AvdConfig -Value "`nhw.keyboard=yes`nhw.gpu.enabled=yes`nhw.gpu.mode=auto`nhw.ramSize=2048"
}

Write-Host ""
Write-Host "🎉 نصب با موفقیت انجام شد! حالا برای اجرای شبیه‌ساز و نصب APK دستور زیر را بزنید:" -ForegroundColor Green
Write-Host "  python run.py" -ForegroundColor Yellow
