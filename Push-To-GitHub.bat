@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 🚀 در حال ارسال کدها به ریپازیتوری گیت‌هاب hassan-esalat/Mini-Android-Emulator ...
git init -b main
git add .
git commit -m "Initial commit: Mini Android Emulator & APK Runner"
git remote remove origin 2>nul
git remote add origin https://github.com/hassan-esalat/Mini-Android-Emulator.git
git push -u origin main
echo.
echo ✅ تمام شد! صفحه گیت‌هاب را رفرش کنید.
pause
