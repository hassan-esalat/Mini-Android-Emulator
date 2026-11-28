"""
وب‌سرور سبک و بدون وابستگی (Pure Python Standard Library) برای کنترل شبیه‌ساز اندروید واقعی و مدیریت فایل‌های APK.
امکانات:
- آپلود، ذخیره و تحلیل باینری فایل‌های .apk واقعی (استخراج پکیج، مجوزها، معماری CPU، آیکون و اکتیویتی)
- روشن/خاموش کردن ماشین مجازی اندروید (AVD / QEMU) یا اتصال به ADB شبکه‌ای (Waydroid / WSA / شبیه‌ساز خارجی)
- نصب واقعی فایل APK با `adb install -r -g`، اجرای خودکار اپ روی شبیه‌ساز، حذف اپ
- استریم تصویر زنده صفحه اندروید، ارسال کلیک (Tap)، کشیدن (Swipe)، دکمه‌های ناوبری (Back/Home/Recents) و تایپ متن
- سرو کردن رابط گرافیکی فارسی شبیه‌ساز + فونت وزیرمتن + اپلیکیشن TodoList پروژه
"""

from __future__ import annotations

import argparse
import cgi
import json
import mimetypes
import re
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR if (BASE_DIR / "assets").is_dir() else BASE_DIR.parent
WEB_DIR = BASE_DIR / "web"
APKS_DIR = BASE_DIR / "apks"

sys.path.insert(0, str(BASE_DIR))

from backend.adb_controller import AndroidEmulatorController  # noqa: E402
from backend.apk_parser import inspect_apk  # noqa: E402
from backend.apk_preview import build_apk_virtual_preview  # noqa: E402

APKS_DIR.mkdir(parents=True, exist_ok=True)
CONTROLLER = AndroidEmulatorController()


def _safe_filename(filename: str) -> str:
    name = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u0600-\u06FF]", "_", name)
    if not cleaned.lower().endswith(".apk"):
        cleaned += ".apk"
    return cleaned


def _list_saved_apks() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in sorted(APKS_DIR.glob("*.apk"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            meta = inspect_apk(p)
            items.append(meta)
        except Exception as exc:
            items.append(
                {
                    "file_name": p.name,
                    "file_path": str(p.resolve()),
                    "size_bytes": p.stat().st_size,
                    "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                    "package": "",
                    "application_label": p.stem,
                    "error": str(exc),
                }
            )
    return items


class EmulatorHTTPHandler(BaseHTTPRequestHandler):
    server_version = "MiniAndroidStudio/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # جلوگیری از شلوغی لاگ هنگام درخواست‌های پیوسته اسکرین‌شات
        if "/api/screen" in self.path:
            return
        super().log_message(fmt, *args)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, target: Path, root_guard: Path) -> None:
        try:
            resolved = target.resolve()
            resolved.relative_to(root_guard.resolve())
        except Exception:
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        if not resolved.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        ctype, _ = mimetypes.guess_type(str(resolved))
        if resolved.suffix == ".woff2":
            ctype = "font/woff2"
        elif resolved.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif resolved.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif resolved.suffix == ".html":
            ctype = "text/html; charset=utf-8"

        data = resolved.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        query = parse_qs(parsed.query)
        serial = query.get("serial", [None])[0]

        try:
            if route == "/api/status":
                status = CONTROLLER.environment_status()
                status["apks"] = _list_saved_apks()
                self._send_json({"ok": True, **status})
                return

            if route == "/api/apks":
                self._send_json({"ok": True, "apks": _list_saved_apks()})
                return

            if route == "/api/download-bundle":
                import io, zipfile

                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for item in BASE_DIR.rglob("*"):
                        if not item.is_file():
                            continue
                        rel_parts = item.relative_to(BASE_DIR).parts
                        if any(
                            p in (".git", ".android-sdk", "__pycache__", "logs", "apks")
                            for p in rel_parts
                        ):
                            continue
                        zf.write(item, str(item.relative_to(BASE_DIR)))

                payload_zip = buf.getvalue()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/zip")
                self.send_header(
                    "Content-Disposition",
                    'attachment; filename="Mini-Android-Emulator-Windows.zip"',
                )
                self.send_header("Content-Length", str(len(payload_zip)))
                self.end_headers()
                self.wfile.write(payload_zip)
                return

            if route == "/api/apk/preview":
                fname = Path(query.get("file", [""])[0]).name
                layout_name = query.get("layout", [None])[0]
                apk_file = APKS_DIR / fname
                if not apk_file.is_file():
                    raise FileNotFoundError(f"فایل APK پیدا نشد: {fname}")
                preview = build_apk_virtual_preview(apk_file, requested_layout=layout_name)
                self._send_json({"ok": True, **preview})
                return

            if route == "/api/packages":
                third_party = query.get("all", ["0"])[0] != "1"
                pkgs = CONTROLLER.list_installed_packages(
                    serial=serial, third_party_only=third_party
                )
                self._send_json({"ok": True, "packages": pkgs})
                return

            if route == "/api/logcat":
                lines = int(query.get("lines", ["80"])[0])
                logs = CONTROLLER.read_logcat(serial=serial, lines=lines)
                self._send_json({"ok": True, "logs": logs})
                return

            if route == "/api/screen":
                png_bytes = CONTROLLER.capture_screenshot_png(serial=serial)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png_bytes)))
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.end_headers()
                self.wfile.write(png_bytes)
                return

            # سرو کردن فونت‌ها و آیکون‌های مشترک ریپو
            if route.startswith("/repo-assets/"):
                rel = route[len("/repo-assets/") :]
                self._serve_file(REPO_ROOT / "assets" / rel, REPO_ROOT / "assets")
                return

            # سرو کردن اپ TodoList پروژه به عنوان اپ پیش‌فرض تست در حالت دمو
            if route.startswith("/todo-app/"):
                rel = route[len("/todo-app/") :] or "index.html"
                todo_dir = (BASE_DIR / "todo-sample") if (BASE_DIR / "todo-sample").is_dir() else (REPO_ROOT / "src")
                self._serve_file(todo_dir / rel, todo_dir)
                return
            if route.startswith("/assets/"):
                rel = route[len("/assets/") :]
                self._serve_file(REPO_ROOT / "assets" / rel, REPO_ROOT / "assets")
                return

            # فایل‌های فرانت‌اند شبیه‌ساز
            rel_path = "index.html" if route in ("/", "") else route.lstrip("/")
            self._serve_file(WEB_DIR / rel_path, WEB_DIR)

        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path

        try:
            if route == "/api/apks/upload":
                ctype = self.headers.get("Content-Type", "")
                if "multipart/form-data" not in ctype:
                    self._send_json(
                        {"ok": False, "error": "فرمت ارسال باید multipart/form-data باشد."},
                        status=400,
                    )
                    return

                form = cgi.FieldStorage(
                    fp=self.rfile,
                    headers=self.headers,
                    environ={
                        "REQUEST_METHOD": "POST",
                        "CONTENT_TYPE": ctype,
                    },
                )
                if "apk" not in form:
                    self._send_json({"ok": False, "error": "فایل APK ارسال نشده است."}, status=400)
                    return

                field = form["apk"]
                if isinstance(field, list):
                    field = field[0]

                orig_name = getattr(field, "filename", None) or "app.apk"
                safe_name = _safe_filename(orig_name)
                dest = APKS_DIR / safe_name
                with open(dest, "wb") as out_f:
                    while True:
                        chunk = field.file.read(1024 * 256)
                        if not chunk:
                            break
                        out_f.write(chunk)

                meta = inspect_apk(dest)
                auto_install = form.getvalue("install") == "1"
                serial = form.getvalue("serial") or None
                install_result = None
                if auto_install:
                    install_result = CONTROLLER.install_apk(dest, serial=serial)

                self._send_json(
                    {
                        "ok": True,
                        "apk": meta,
                        "install_result": install_result,
                    }
                )
                return

            body = self._read_json_body()
            serial = body.get("serial") or None

            if route == "/api/apks/delete":
                fname = Path(str(body.get("file_name", ""))).name
                target = APKS_DIR / fname
                if target.is_file():
                    target.unlink()
                self._send_json({"ok": True, "deleted": fname})
                return

            if route == "/api/emulator/start":
                avd = str(body.get("avd", "")).strip()
                headless = bool(body.get("headless", False))
                gpu = str(body.get("gpu", "auto")).strip() or "auto"
                wipe = bool(body.get("wipe_data", False))
                res = CONTROLLER.start_avd(
                    avd_name=avd, headless=headless, gpu_mode=gpu, wipe_data=wipe
                )
                self._send_json({"ok": True, **res})
                return

            if route == "/api/emulator/stop":
                res = CONTROLLER.stop_emulator(serial=serial)
                self._send_json({"ok": True, **res})
                return

            if route == "/api/adb/connect":
                host_port = str(body.get("address", "")).strip()
                if not host_port:
                    raise ValueError("آدرس IP:Port را وارد کنید (مثلاً 127.0.0.1:5555).")
                res = CONTROLLER.connect_remote_adb(host_port)
                self._send_json({"ok": res["connected"], **res})
                return

            if route == "/api/app/install":
                fname = Path(str(body.get("file_name", ""))).name
                apk_file = APKS_DIR / fname
                if not apk_file.is_file():
                    raise FileNotFoundError(f"فایل {fname} در پوشه apks یافت نشد.")
                res = CONTROLLER.install_apk(apk_file, serial=serial)
                meta = inspect_apk(apk_file)
                launched = None
                if body.get("launch_after", True) and meta.get("package"):
                    try:
                        launched = CONTROLLER.launch_app(
                            meta["package"],
                            meta.get("launcher_activity", ""),
                            serial=serial,
                        )
                    except Exception as launch_exc:
                        launched = {"launched": False, "error": str(launch_exc)}
                self._send_json({"ok": True, **res, "apk": meta, "launch": launched})
                return

            if route == "/api/app/launch":
                pkg = str(body.get("package", "")).strip()
                act = str(body.get("activity", "")).strip()
                if not pkg:
                    raise ValueError("نام پکیج الزامی است.")
                res = CONTROLLER.launch_app(pkg, act, serial=serial)
                self._send_json({"ok": True, **res})
                return

            if route == "/api/app/uninstall":
                pkg = str(body.get("package", "")).strip()
                if not pkg:
                    raise ValueError("نام پکیج الزامی است.")
                res = CONTROLLER.uninstall_app(pkg, serial=serial)
                self._send_json({"ok": True, **res})
                return

            if route == "/api/input/tap":
                nx = float(body.get("x", 0.5))
                ny = float(body.get("y", 0.5))
                res = CONTROLLER.send_tap(nx, ny, serial=serial)
                self._send_json({"ok": True, **res})
                return

            if route == "/api/input/swipe":
                res = CONTROLLER.send_swipe(
                    float(body.get("x1", 0.5)),
                    float(body.get("y1", 0.7)),
                    float(body.get("x2", 0.5)),
                    float(body.get("y2", 0.3)),
                    int(body.get("duration", 280)),
                    serial=serial,
                )
                self._send_json({"ok": True, **res})
                return

            if route == "/api/input/key":
                keycode = body.get("keycode", 3)
                res = CONTROLLER.send_keyevent(keycode, serial=serial)
                self._send_json({"ok": True, **res})
                return

            if route == "/api/input/text":
                text = str(body.get("text", ""))
                if text:
                    CONTROLLER.send_text(text, serial=serial)
                self._send_json({"ok": True})
                return

            self._send_json({"ok": False, "error": f"مسیر ناشناخته: {route}"}, status=404)

        except Exception as exc:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=400)


def main() -> None:
    parser = argparse.ArgumentParser(description="سرور مدیریت شبیه‌ساز اندروید و نصب APK")
    parser.add_argument("--host", default="0.0.0.0", help="آدرس هاست (پیش‌فرض: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="پورت سرور (پیش‌فرض: 8080)")
    args = parser.parse_args()

    httpd = ThreadingHTTPServer((args.host, args.port), EmulatorHTTPHandler)
    print(f"🤖 پنل شبیه‌ساز اندروید و اجرای APK فعال شد: http://localhost:{args.port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nخروج از سرور...")
        httpd.server_close()


if __name__ == "__main__":
    main()
