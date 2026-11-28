@echo off
chcp 65001 >nul
title Mini Android Emulator - Windows Launcher
cd /d "%~dp0"

echo ========================================================
echo 🤖 مینی شبیه‌ساز اندروید و اجرای فایل‌های APK
echo ========================================================

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [!] پایتون روی ویندوز شما پیدا نشد!
    echo لطفاً Python 3 را از سایت python.org یا با دستور زیر در PowerShell نصب کنید:
    echo   winget install Python.Python.3.12
    pause
    exit /b 1
)

if not exist ".android-sdk\platform-tools\adb.exe" (
    echo [i] موتور شبیه‌ساز اندروید ^(ADB / QEMU^) هنوز در پوشه پروژه نصب نشده است.
    set /p INSTALL_SDK="آیا می‌خواهید همین الان به طور خودکار دانلود و نصب شود؟ (Y/N): "
    if /i "%INSTALL_SDK%"=="Y" (
        powershell -ExecutionPolicy Bypass -File "scripts\setup_android_sdk.ps1"
    )
)

echo.
echo 🚀 در حال اجرای پنل گرافیکی شبیه‌ساز روی http://localhost:8080 ...
python "run.py"
pause
