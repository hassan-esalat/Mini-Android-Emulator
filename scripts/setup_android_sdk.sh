#!/usr/bin/env bash
# اسکریپت نصب خودکار شبیه‌ساز اندروید سبک (Android SDK Command-Line Tools + QEMU Emulator + AVD)
# مناسب برای لینوکس و مک (بدون نیاز به نصب سنگین Android Studio)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SDK_DIR="${ANDROID_SDK_ROOT:-$PROJECT_DIR/.android-sdk}"
AVD_NAME="${AVD_NAME:-MiniPixel_API34}"
API_LEVEL="${API_LEVEL:-android-34}"

echo "========================================================"
echo "🤖 نصب خودکار شبیه‌ساز سبک اندروید (بدون Android Studio)"
echo "📂 مسیر نصب SDK: $SDK_DIR"
echo "📱 نام دستگاه مجازی (AVD): $AVD_NAME"
echo "========================================================"

# ۱. بررسی جاوا (پیش‌نیاز sdkmanager و avdmanager)
if ! command -v java >/dev/null 2>&1; then
    echo "⚠️ جاوا (JDK 17+) پیدا نشد!"
    echo "در اوبونتو/دبیان با دستور زیر نصب کنید:"
    echo "  sudo apt update && sudo apt install -y openjdk-17-jdk unzip curl qemu-kvm"
    echo "در مک با Homebrew:"
    echo "  brew install openjdk@17"
    exit 1
fi

OS_NAME="$(uname -s | tr '[:upper:]' '[:lower:]')"
ARCH_NAME="$(uname -m)"

case "$OS_NAME" in
    linux*)
        CMDLINE_OS="linux"
        ;;
    darwin*)
        CMDLINE_OS="mac"
        ;;
    *)
        echo "❌ این اسکریپت مخصوص لینوکس و مک است. برای ویندوز فایل setup_android_sdk.ps1 را اجرا کنید."
        exit 1
        ;;
esac

if [[ "$ARCH_NAME" == "arm64" || "$ARCH_NAME" == "aarch64" ]]; then
    ABI="arm64-v8a"
else
    ABI="x86_64"
fi

SYS_IMG="system-images;${API_LEVEL};google_apis;${ABI}"

mkdir -p "$SDK_DIR/cmdline-tools"

# ۲. دانلود Android Command-Line Tools در صورت عدم وجود
SDKMANAGER="$SDK_DIR/cmdline-tools/latest/bin/sdkmanager"
if [[ ! -x "$SDKMANAGER" ]]; then
    CMDLINE_ZIP="/tmp/commandlinetools-${CMDLINE_OS}.zip"
    CMDLINE_URL="https://dl.google.com/android/repository/commandlinetools-${CMDLINE_OS}-11076708_latest.zip"
    echo "⬇️ در حال دانلود Android Command-Line Tools..."
    curl -fL "$CMDLINE_URL" -o "$CMDLINE_ZIP"
    rm -rf "$SDK_DIR/cmdline-tools/latest" "$SDK_DIR/cmdline-tools/cmdline-tools"
    unzip -q "$CMDLINE_ZIP" -d "$SDK_DIR/cmdline-tools"
    mv "$SDK_DIR/cmdline-tools/cmdline-tools" "$SDK_DIR/cmdline-tools/latest"
    rm -f "$CMDLINE_ZIP"
fi

export ANDROID_SDK_ROOT="$SDK_DIR"
export ANDROID_HOME="$SDK_DIR"
export PATH="$SDK_DIR/cmdline-tools/latest/bin:$SDK_DIR/platform-tools:$SDK_DIR/emulator:$PATH"

echo "✅ تایید لایسنس‌های Android SDK..."
yes | sdkmanager --licenses >/dev/null || true

echo "⬇️ در حال نصب platform-tools (adb)، emulator (QEMU) و ایمیج اندروید ($SYS_IMG)..."
sdkmanager --install \
    "platform-tools" \
    "emulator" \
    "platforms;${API_LEVEL}" \
    "$SYS_IMG"

# ۳. ساخت ماشین مجازی سبک (AVD) با رم بهینه و شتاب‌دهی سخت‌افزاری
echo "🛠 در حال ساخت شبیه‌ساز '$AVD_NAME'..."
echo "no" | avdmanager create avd \
    --force \
    --name "$AVD_NAME" \
    --package "$SYS_IMG" \
    --device "pixel_5"

AVD_CONFIG="$HOME/.android/avd/${AVD_NAME}.avd/config.ini"
if [[ -f "$AVD_CONFIG" ]]; then
    {
        echo "hw.keyboard=yes"
        echo "hw.gpu.enabled=yes"
        echo "hw.gpu.mode=auto"
        echo "hw.ramSize=2048"
        echo "vm.heapSize=256"
    } >> "$AVD_CONFIG"
fi

echo ""
echo "🎉 نصب و ساخت شبیه‌ساز با موفقیت تمام شد!"
echo "حالا با اجرای دستور زیر پنل شبیه‌ساز رو باز کن و فایل‌های APK رو نصب و اجرا کن:"
echo "  python3 run.py"
