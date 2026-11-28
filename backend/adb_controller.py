"""
مدیریت کامل ADB، شبیه‌ساز رسمی Android SDK (AVD / QEMU) و کنترلی روی دستگاه اندرویدی (نصب APK، اجرای اپ، لمس، تایپ، اسکرین‌شات زنده).
بدون هیچ کتابخانه جانبی (فقط کتابخانه استاندارد پایتون).
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


def _candidate_sdk_roots() -> list[Path]:
    home = Path.home()
    roots: list[Path] = []

    for env_key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_key)
        if val:
            roots.append(Path(val))

    # پوشه محلی که اسکریپت setup ما می‌سازد
    local_sdk = Path(__file__).resolve().parent.parent / ".android-sdk"
    roots.append(local_sdk)

    sys_name = platform.system().lower()
    if sys_name == "windows":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            roots.append(Path(local_app) / "Android" / "Sdk")
        roots.append(home / "AppData" / "Local" / "Android" / "Sdk")
    elif sys_name == "darwin":
        roots.append(home / "Library" / "Android" / "Sdk")
    else:
        roots.append(home / "Android" / "Sdk")
        roots.append(Path("/opt/android-sdk"))
        roots.append(Path("/usr/lib/android-sdk"))

    return roots


def find_binary(name: str) -> str | None:
    """پیدا کردن مسیر باینری‌های adb، emulator، avdmanager و sdkmanager در PATH یا پوشه‌های استاندارد SDK."""
    is_win = platform.system().lower() == "windows"
    exts = [".exe", ".bat", ""] if is_win else [""]

    found = shutil.which(name)
    if found:
        return found

    subpaths = {
        "adb": ["platform-tools"],
        "emulator": ["emulator", "tools"],
        "avdmanager": [
            "cmdline-tools/latest/bin",
            "cmdline-tools/bin",
            "tools/bin",
        ],
        "sdkmanager": [
            "cmdline-tools/latest/bin",
            "cmdline-tools/bin",
            "tools/bin",
        ],
    }.get(name, [])

    for root in _candidate_sdk_roots():
        if not root.exists():
            continue
        for sub in subpaths:
            for ext in exts:
                candidate = root / sub / f"{name}{ext}"
                if candidate.is_file():
                    return str(candidate)
    return None


class AndroidEmulatorController:
    def __init__(self) -> None:
        self._emulator_proc: subprocess.Popen[bytes] | None = None
        self._last_screen_size: tuple[int, int] = (1080, 2400)
        self._size_checked_at: float = 0.0

    @property
    def adb_path(self) -> str | None:
        return find_binary("adb")

    @property
    def emulator_path(self) -> str | None:
        return find_binary("emulator")

    @property
    def avdmanager_path(self) -> str | None:
        return find_binary("avdmanager")

    @property
    def sdkmanager_path(self) -> str | None:
        return find_binary("sdkmanager")

    def _run_cmd(
        self,
        args: list[str],
        timeout: float = 30.0,
        text: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        env = os.environ.copy()
        local_sdk = Path(__file__).resolve().parent.parent / ".android-sdk"
        if local_sdk.exists() and "ANDROID_SDK_ROOT" not in env:
            env["ANDROID_SDK_ROOT"] = str(local_sdk)
            env["ANDROID_HOME"] = str(local_sdk)

        return subprocess.run(
            args,
            capture_output=True,
            text=text,
            timeout=timeout,
            env=env,
        )

    def _adb_cmd(
        self,
        adb_args: list[str],
        serial: str | None = None,
        timeout: float = 30.0,
        text: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        adb = self.adb_path
        if not adb:
            raise RuntimeError(
                "ابزار adb روی سیستم پیدا نشد. اسکریپت setup را اجرا کنید یا Android SDK Platform-Tools را نصب نمایید."
            )
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(adb_args)
        return self._run_cmd(cmd, timeout=timeout, text=text)

    def environment_status(self) -> dict[str, Any]:
        """وضعیت کامل ابزارهای نصب‌شده، شبیه‌سازها (AVD)، Waydroid و دستگاه‌های متصل."""
        adb = self.adb_path
        emulator = self.emulator_path
        waydroid = shutil.which("waydroid")
        qemu = shutil.which("qemu-system-x86_64") or shutil.which("qemu-system-aarch64")

        devices = self.list_devices() if adb else []
        avds = self.list_avds() if emulator else []

        return {
            "platform": platform.system(),
            "arch": platform.machine(),
            "adb_installed": bool(adb),
            "adb_path": adb,
            "emulator_installed": bool(emulator),
            "emulator_path": emulator,
            "avdmanager_installed": bool(self.avdmanager_path),
            "sdkmanager_installed": bool(self.sdkmanager_path),
            "waydroid_installed": bool(waydroid),
            "qemu_installed": bool(qemu),
            "avds": avds,
            "devices": devices,
            "ready_to_install_apk": any(d["state"] == "device" for d in devices),
        }

    def list_avds(self) -> list[str]:
        emu = self.emulator_path
        if not emu:
            return []
        try:
            proc = self._run_cmd([emu, "-list-avds"], timeout=10.0)
            if proc.returncode != 0:
                return []
            return [
                line.strip()
                for line in proc.stdout.splitlines()
                if line.strip() and not line.startswith("INFO") and not line.startswith("WARNING")
            ]
        except Exception:
            return []

    def list_devices(self) -> list[dict[str, Any]]:
        if not self.adb_path:
            return []
        try:
            proc = self._adb_cmd(["devices", "-l"], timeout=10.0)
        except Exception:
            return []

        devices: list[dict[str, Any]] = []
        for line in proc.stdout.splitlines()[1:]:
            line = line.strip()
            if not line or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial = parts[0]
            state = parts[1]
            meta: dict[str, str] = {}
            for token in parts[2:]:
                if ":" in token:
                    k, v = token.split(":", 1)
                    meta[k] = v

            android_ver = ""
            if state == "device":
                try:
                    ver_proc = self._adb_cmd(
                        ["shell", "getprop", "ro.build.version.release"],
                        serial=serial,
                        timeout=4.0,
                    )
                    android_ver = ver_proc.stdout.strip()
                except Exception:
                    pass

            devices.append(
                {
                    "serial": serial,
                    "state": state,
                    "model": meta.get("model", serial).replace("_", " "),
                    "product": meta.get("product", ""),
                    "android_version": android_ver,
                    "is_emulator": serial.startswith("emulator-") or "vbox" in line.lower(),
                }
            )
        return devices

    def pick_active_serial(self, requested_serial: str | None = None) -> str:
        devices = [d for d in self.list_devices() if d["state"] == "device"]
        if not devices:
            raise RuntimeError(
                "هیچ شبیه‌ساز یا دستگاه اندرویدی فعالی متصل نیست. ابتدا شبیه‌ساز (AVD) را روشن کنید یا با ADB متصل شوید."
            )
        if requested_serial:
            for d in devices:
                if d["serial"] == requested_serial:
                    return requested_serial
            raise RuntimeError(f"دستگاه {requested_serial} آماده نیست یا قطع شده است.")
        # اولویت با شبیه‌ساز در حال اجرا
        for d in devices:
            if d["is_emulator"]:
                return d["serial"]
        return devices[0]["serial"]

    def start_avd(
        self,
        avd_name: str,
        headless: bool = False,
        gpu_mode: str = "auto",
        wipe_data: bool = False,
    ) -> dict[str, Any]:
        """اجرای ماشین مجازی اندروید (QEMU-based Android Emulator)."""
        emu = self.emulator_path
        if not emu:
            raise RuntimeError(
                "فایل اجرایی emulator پیدا نشد. ابتدا اسکریپت نصب خودکار SDK/AVD را اجرا کنید."
            )

        avds = self.list_avds()
        if avd_name not in avds:
            raise RuntimeError(f"شبیه‌ساز '{avd_name}' یافت نشد. لیست موجود: {avds}")

        cmd = [
            emu,
            "-avd",
            avd_name,
            "-gpu",
            gpu_mode,
            "-no-boot-anim",
            "-netdelay",
            "none",
            "-netspeed",
            "full",
        ]
        if headless:
            cmd.extend(["-no-window", "-no-audio"])
        if wipe_data:
            cmd.append("-wipe-data")

        env = os.environ.copy()
        local_sdk = Path(__file__).resolve().parent.parent / ".android-sdk"
        if local_sdk.exists() and "ANDROID_SDK_ROOT" not in env:
            env["ANDROID_SDK_ROOT"] = str(local_sdk)
            env["ANDROID_HOME"] = str(local_sdk)

        log_dir = Path(__file__).resolve().parent.parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(log_dir / f"emulator-{avd_name}.log", "ab")

        self._emulator_proc = subprocess.Popen(
            cmd,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=env,
        )
        return {
            "started": True,
            "avd": avd_name,
            "pid": self._emulator_proc.pid,
            "headless": headless,
            "log_path": str(log_dir / f"emulator-{avd_name}.log"),
        }

    def stop_emulator(self, serial: str | None = None) -> dict[str, Any]:
        target = self.pick_active_serial(serial)
        self._adb_cmd(["emu", "kill"], serial=target, timeout=10.0)
        return {"stopped": True, "serial": target}

    def connect_remote_adb(self, host_port: str) -> dict[str, Any]:
        """اتصال به شبیه‌سازهای خارجی یا Waydroid / WSA / گوشی روی شبکه با adb connect."""
        proc = self._adb_cmd(["connect", host_port.strip()], timeout=12.0)
        output = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0 and (
            "connected to" in output.lower() or "already connected" in output.lower()
        )
        return {"connected": ok, "output": output.strip()}

    def install_apk(
        self,
        apk_path: str | Path,
        serial: str | None = None,
        grant_permissions: bool = True,
    ) -> dict[str, Any]:
        """نصب واقعی فایل APK روی شبیه‌ساز اندروید."""
        target = self.pick_active_serial(serial)
        cmd = ["install", "-r", "-t"]
        if grant_permissions:
            cmd.append("-g")
        cmd.append(str(Path(apk_path).resolve()))

        proc = self._adb_cmd(cmd, serial=target, timeout=180.0)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        success = proc.returncode == 0 and "success" in out.lower()
        if not success:
            raise RuntimeError(f"خطا در نصب APK:\n{out}")
        return {"installed": True, "serial": target, "output": out}

    def launch_app(
        self,
        package: str,
        launcher_activity: str = "",
        serial: str | None = None,
    ) -> dict[str, Any]:
        """اجرای اپلیکیشن نصب‌شده روی صفحه شبیه‌ساز."""
        target = self.pick_active_serial(serial)
        if launcher_activity:
            component = (
                launcher_activity
                if "/" in launcher_activity
                else f"{package}/{launcher_activity}"
            )
            proc = self._adb_cmd(
                [
                    "shell",
                    "am",
                    "start",
                    "-n",
                    component,
                    "-a",
                    "android.intent.action.MAIN",
                    "-c",
                    "android.intent.category.LAUNCHER",
                ],
                serial=target,
                timeout=15.0,
            )
            if proc.returncode == 0 and "error" not in (proc.stderr or "").lower():
                return {
                    "launched": True,
                    "serial": target,
                    "package": package,
                    "output": proc.stdout.strip(),
                }

        # روش دوم: اجرای خودکار لانچر با monkey اگر نام اکتیویتی مشخص نبود
        proc = self._adb_cmd(
            [
                "shell",
                "monkey",
                "-p",
                package,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            ],
            serial=target,
            timeout=15.0,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0 or "no activities found" in out.lower():
            raise RuntimeError(f"امکان اجرای پکیج {package} وجود نداشت:\n{out}")
        return {"launched": True, "serial": target, "package": package, "output": out}

    def uninstall_app(self, package: str, serial: str | None = None) -> dict[str, Any]:
        target = self.pick_active_serial(serial)
        proc = self._adb_cmd(["uninstall", package], serial=target, timeout=30.0)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0 or "success" not in out.lower():
            raise RuntimeError(f"خطا در حذف {package}: {out}")
        return {"uninstalled": True, "package": package, "serial": target}

    def list_installed_packages(
        self, serial: str | None = None, third_party_only: bool = True
    ) -> list[str]:
        target = self.pick_active_serial(serial)
        args = ["shell", "pm", "list", "packages"]
        if third_party_only:
            args.append("-3")
        proc = self._adb_cmd(args, serial=target, timeout=15.0)
        pkgs = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                pkgs.append(line.split("package:", 1)[1].strip())
        return sorted(pkgs)

    def get_screen_size(self, serial: str | None = None) -> tuple[int, int]:
        now = time.time()
        if now - self._size_checked_at < 15.0:
            return self._last_screen_size

        target = self.pick_active_serial(serial)
        proc = self._adb_cmd(["shell", "wm", "size"], serial=target, timeout=6.0)
        # نمونه خروجی: Physical size: 1080x2400
        for line in reversed(proc.stdout.splitlines()):
            if ":" in line and "x" in line:
                dims = line.split(":", 1)[1].strip()
                parts = dims.split("x")
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    self._last_screen_size = (int(parts[0]), int(parts[1]))
                    self._size_checked_at = now
                    return self._last_screen_size
        return self._last_screen_size

    def capture_screenshot_png(self, serial: str | None = None) -> bytes:
        """گرفتن تصویر لحظه‌ای از صفحه اندروید به‌صورت بایت‌های PNG."""
        target = self.pick_active_serial(serial)
        proc = self._adb_cmd(
            ["exec-out", "screencap", "-p"],
            serial=target,
            timeout=10.0,
            text=False,
        )
        data: bytes = proc.stdout
        if proc.returncode != 0 or not data.startswith(b"\x89PNG"):
            raise RuntimeError("دریافت تصویر صفحه از شبیه‌ساز ناموفق بود (ممکن است هنوز در حال بوت باشد).")
        return data

    def send_tap(
        self, norm_x: float, norm_y: float, serial: str | None = None
    ) -> dict[str, Any]:
        """ارسال لمس روی صفحه با مختصات نسبی (بین 0 تا 1)."""
        target = self.pick_active_serial(serial)
        width, height = self.get_screen_size(target)
        px = max(0, min(width - 1, int(norm_x * width)))
        py = max(0, min(height - 1, int(norm_y * height)))
        self._adb_cmd(["shell", "input", "tap", str(px), str(py)], serial=target, timeout=6.0)
        return {"ok": True, "x": px, "y": py}

    def send_swipe(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        duration_ms: int = 280,
        serial: str | None = None,
    ) -> dict[str, Any]:
        """ارسال سوایپ/کشیدن انگشت روی صفحه با مختصات نسبی (0 تا 1)."""
        target = self.pick_active_serial(serial)
        width, height = self.get_screen_size(target)
        px1 = max(0, min(width - 1, int(x1 * width)))
        py1 = max(0, min(height - 1, int(y1 * height)))
        px2 = max(0, min(width - 1, int(x2 * width)))
        py2 = max(0, min(height - 1, int(y2 * height)))
        dur = max(60, min(3000, int(duration_ms)))
        self._adb_cmd(
            [
                "shell",
                "input",
                "swipe",
                str(px1),
                str(py1),
                str(px2),
                str(py2),
                str(dur),
            ],
            serial=target,
            timeout=8.0,
        )
        return {"ok": True, "from": [px1, py1], "to": [px2, py2]}

    def send_keyevent(self, keycode: int | str, serial: str | None = None) -> dict[str, Any]:
        """ارسال کلیدهای اندروید (مثلاً 3=HOME، 4=BACK، 187=APP_SWITCH، 26=POWER)."""
        target = self.pick_active_serial(serial)
        self._adb_cmd(
            ["shell", "input", "keyevent", str(keycode)],
            serial=target,
            timeout=6.0,
        )
        return {"ok": True, "keycode": keycode}

    def send_text(self, text: str, serial: str | None = None) -> dict[str, Any]:
        """تایپ متن داخل فیلد متنی فعال اندروید."""
        target = self.pick_active_serial(serial)
        # در adb shell input text فاصله باید با %s جایگزین شود و کاراکترهای شل اسکیپ شوند
        escaped = (
            text.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("'", "\\'")
            .replace("(", "\\(")
            .replace(")", "\\)")
            .replace("&", "\\&")
            .replace("|", "\\|")
            .replace(";", "\\;")
            .replace("<", "\\<")
            .replace(">", "\\>")
            .replace(" ", "%s")
        )
        self._adb_cmd(["shell", "input", "text", escaped], serial=target, timeout=8.0)
        return {"ok": True}

    def read_logcat(self, serial: str | None = None, lines: int = 80) -> str:
        target = self.pick_active_serial(serial)
        n = max(10, min(500, int(lines)))
        proc = self._adb_cmd(["logcat", "-d", "-t", str(n)], serial=target, timeout=10.0)
        return proc.stdout
