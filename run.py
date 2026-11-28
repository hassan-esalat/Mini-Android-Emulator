#!/usr/bin/env python3
"""
اجرای سریع شبیه‌ساز اندروید کوچک (هم به صورت رابط تحت وب و هم خط فرمان مستقیم).

نمونه دستورات:
  python3 run.py                          # اجرای پنل گرافیکی مدیریت شبیه‌ساز و نصب APK
  python3 run.py --inspect my_app.apk     # نمایش اطلاعات داخل فایل APK
  python3 run.py --install my_app.apk     # نصب و اجرای مستقیم فایل APK روی شبیه‌ساز فعال
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from backend.adb_controller import AndroidEmulatorController  # noqa: E402
from backend.apk_parser import inspect_apk  # noqa: E402
from backend.server import EmulatorHTTPHandler  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="مینی شبیه‌ساز اندروید و نصب/اجرای فایل‌های APK"
    )
    parser.add_argument("--host", default="0.0.0.0", help="هاست وب‌سرور (پیش‌فرض: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="پورت وب‌سرور (پیش‌فرض: 8080)")
    parser.add_argument("--no-browser", action="store_true", help="عدم باز کردن خودکار مرورگر")
    parser.add_argument("--inspect", metavar="APK", help="تحلیل و نمایش مشخصات یک فایل APK در ترمینال")
    parser.add_argument("--install", metavar="APK", help="نصب و اجرای فوری یک فایل APK روی شبیه‌ساز روشن")
    parser.add_argument("--start-avd", metavar="NAME", help="روشن کردن ماشین مجازی اندروید (AVD)")
    args = parser.parse_args()

    ctrl = AndroidEmulatorController()

    if args.inspect:
        meta = inspect_apk(args.inspect)
        meta.pop("icon_data_url", None)
        print(json.dumps(meta, indent=2, ensure_ascii=False))
        return

    if args.start_avd:
        res = ctrl.start_avd(args.start_avd)
        print(f"🚀 شبیه‌ساز '{args.start_avd}' استارت خورد (PID: {res['pid']}).")
        return

    if args.install:
        meta = inspect_apk(args.install)
        print(f"📦 نصب پکیج {meta['package'] or meta['file_name']} ({meta['size_mb']} MB)...")
        ctrl.install_apk(args.install)
        print("✅ نصب با موفقیت انجام شد!")
        if meta.get("package"):
            print(f"▶️ در حال اجرای {meta['package']}...")
            ctrl.launch_app(meta["package"], meta.get("launcher_activity", ""))
            print("🎉 اپلیکیشن روی صفحه شبیه‌ساز باز شد!")
        return

    httpd = ThreadingHTTPServer((args.host, args.port), EmulatorHTTPHandler)
    url = f"http://localhost:{args.port}"
    print("============================================================")
    print("🤖 مینی شبیه‌ساز اندروید (Mini Android APK Runner) آماده است!")
    print(f"🌐 آدرس پنل کنترل و صفحه گوشی: {url}")
    print("============================================================")

    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.7)
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Thread(target=_open, daemon=True).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 خروج از برنامه.")
        httpd.server_close()


if __name__ == "__main__":
    main()
