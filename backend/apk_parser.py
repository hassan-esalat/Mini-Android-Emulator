"""
سبک‌ترین پارسر فایل‌های APK و Android Binary XML (AXML) با پایتون خالص (بدون وابستگی خارجی).
استخراج نام پکیج، نسخه، SDK، مجوزها (Permissions)، اکتیویتی اصلی (Launcher Activity) و آیکون از فایل .apk
"""

from __future__ import annotations

import base64
import struct
import zipfile
from pathlib import Path
from typing import Any

# ثابت‌های ساختار باینری AndroidManifest.xml (AXML)
RES_XML_TYPE = 0x0003
RES_STRING_POOL_TYPE = 0x0001
RES_XML_RESOURCE_MAP_TYPE = 0x0180
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_CDATA_TYPE = 0x0104

TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12


def _read_utf8_length(data: bytes, offset: int) -> tuple[int, int]:
    first = data[offset]
    if first & 0x80:
        second = data[offset + 1]
        return ((first & 0x7F) << 8) | second, offset + 2
    return first, offset + 1


def _read_utf16_length(data: bytes, offset: int) -> tuple[int, int]:
    first = struct.unpack_from("<H", data, offset)[0]
    if first & 0x8000:
        second = struct.unpack_from("<H", data, offset + 2)[0]
        return ((first & 0x7FFF) << 16) | second, offset + 4
    return first, offset + 2


def _parse_string_pool(data: bytes, chunk_offset: int, chunk_size: int) -> list[str]:
    (
        _type,
        header_size,
        _size,
        string_count,
        _style_count,
        flags,
        strings_start,
        _styles_start,
    ) = struct.unpack_from("<HHIIIIII", data, chunk_offset)

    is_utf8 = bool(flags & (1 << 8))
    offsets_pos = chunk_offset + header_size
    string_offsets = [
        struct.unpack_from("<I", data, offsets_pos + i * 4)[0]
        for i in range(string_count)
    ]

    pool_base = chunk_offset + strings_start
    strings: list[str] = []

    for rel_off in string_offsets:
        pos = pool_base + rel_off
        if pos >= chunk_offset + chunk_size or pos >= len(data):
            strings.append("")
            continue
        try:
            if is_utf8:
                _u16len, pos = _read_utf8_length(data, pos)
                u8len, pos = _read_utf8_length(data, pos)
                raw = data[pos : pos + u8len]
                strings.append(raw.decode("utf-8", errors="replace"))
            else:
                u16len, pos = _read_utf16_length(data, pos)
                raw = data[pos : pos + u16len * 2]
                strings.append(raw.decode("utf-16le", errors="replace"))
        except Exception:
            strings.append("")

    return strings


def parse_axml_manifest(data: bytes) -> dict[str, Any]:
    """پارس کردن باینری AndroidManifest.xml و برگرداندن اطلاعات کلیدی اپ."""
    result: dict[str, Any] = {
        "package": "",
        "version_code": None,
        "version_name": "",
        "min_sdk": None,
        "target_sdk": None,
        "application_label": "",
        "permissions": [],
        "activities": [],
        "launcher_activity": "",
    }

    # اگر XML متنی معمولی بود (مثلاً APK تستی/ساختگی)
    stripped = data.lstrip()
    if stripped.startswith(b"<?xml") or stripped.startswith(b"<manifest"):
        import xml.etree.ElementTree as ET

        root = ET.fromstring(data.decode("utf-8", errors="replace"))
        ns = "{http://schemas.android.com/apk/res/android}"
        result["package"] = root.attrib.get("package", "")
        vc = root.attrib.get(f"{ns}versionCode") or root.attrib.get("versionCode")
        if vc and str(vc).isdigit():
            result["version_code"] = int(vc)
        result["version_name"] = (
            root.attrib.get(f"{ns}versionName") or root.attrib.get("versionName") or ""
        )

        uses_sdk = root.find("uses-sdk")
        if uses_sdk is not None:
            ms = uses_sdk.attrib.get(f"{ns}minSdkVersion") or uses_sdk.attrib.get("minSdkVersion")
            ts = uses_sdk.attrib.get(f"{ns}targetSdkVersion") or uses_sdk.attrib.get("targetSdkVersion")
            if ms and str(ms).isdigit():
                result["min_sdk"] = int(ms)
            if ts and str(ts).isdigit():
                result["target_sdk"] = int(ts)

        for perm in root.findall("uses-permission"):
            pname = perm.attrib.get(f"{ns}name") or perm.attrib.get("name")
            if pname and pname not in result["permissions"]:
                result["permissions"].append(pname)

        app_el = root.find("application")
        if app_el is not None:
            lbl = app_el.attrib.get(f"{ns}label") or app_el.attrib.get("label") or ""
            if lbl and not lbl.startswith("@"):
                result["application_label"] = lbl
            for act in app_el.findall("activity") + app_el.findall("activity-alias"):
                aname = act.attrib.get(f"{ns}name") or act.attrib.get("name") or ""
                if aname.startswith(".") and result["package"]:
                    aname = result["package"] + aname
                elif aname and "." not in aname and result["package"]:
                    aname = f"{result['package']}.{aname}"
                if aname:
                    result["activities"].append(aname)
                for ifilter in act.findall("intent-filter"):
                    actions = [
                        a.attrib.get(f"{ns}name") or a.attrib.get("name")
                        for a in ifilter.findall("action")
                    ]
                    cats = [
                        c.attrib.get(f"{ns}name") or c.attrib.get("name")
                        for c in ifilter.findall("category")
                    ]
                    if (
                        "android.intent.action.MAIN" in actions
                        and "android.intent.category.LAUNCHER" in cats
                        and aname
                        and not result["launcher_activity"]
                    ):
                        result["launcher_activity"] = aname

        if not result["launcher_activity"] and result["activities"]:
            result["launcher_activity"] = result["activities"][0]
        return result

    if len(data) < 8:
        return result

    file_type, header_size, file_size = struct.unpack_from("<HHI", data, 0)
    if file_type != RES_XML_TYPE:
        return result

    strings: list[str] = []
    pos = header_size
    end = min(len(data), file_size)

    def get_str(idx: int) -> str:
        if 0 <= idx < len(strings):
            return strings[idx]
        return ""

    current_activity: str | None = None
    in_intent_filter = False
    intent_actions: set[str] = set()
    intent_categories: set[str] = set()

    while pos + 8 <= end:
        chunk_type, chunk_header_size, chunk_size = struct.unpack_from("<HHI", data, pos)
        if chunk_size < 8 or pos + chunk_size > len(data):
            break

        if chunk_type == RES_STRING_POOL_TYPE:
            strings = _parse_string_pool(data, pos, chunk_size)

        elif chunk_type == RES_XML_START_ELEMENT_TYPE and pos + 36 <= len(data):
            _line, _comment = struct.unpack_from("<II", data, pos + 8)
            _ns_idx, name_idx = struct.unpack_from("<ii", data, pos + 16)
            attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + 24)

            tag = get_str(name_idx)
            attrs: dict[str, Any] = {}
            attr_base = pos + 16 + attr_start

            for i in range(attr_count):
                a_off = attr_base + i * attr_size
                if a_off + 20 > pos + chunk_size:
                    break
                _a_ns, a_name_idx, a_raw_val, _a_size, _a_res0, a_type, a_data = (
                    struct.unpack_from("<iiiHBBI", data, a_off)
                )
                a_name = get_str(a_name_idx)
                if a_type == TYPE_STRING:
                    str_idx = a_data if a_data != 0xFFFFFFFF else a_raw_val
                    val: Any = get_str(str_idx)
                elif a_raw_val >= 0:
                    val = get_str(a_raw_val)
                elif a_type in (TYPE_INT_DEC, TYPE_INT_HEX):
                    val = a_data
                elif a_type == TYPE_INT_BOOLEAN:
                    val = bool(a_data)
                else:
                    val = f"@0x{a_data:08x}"
                attrs[a_name] = val

            if tag == "manifest":
                result["package"] = str(attrs.get("package", ""))
                if "versionCode" in attrs:
                    result["version_code"] = attrs["versionCode"]
                if "versionName" in attrs:
                    result["version_name"] = str(attrs["versionName"])

            elif tag == "uses-sdk":
                if "minSdkVersion" in attrs:
                    result["min_sdk"] = attrs["minSdkVersion"]
                if "targetSdkVersion" in attrs:
                    result["target_sdk"] = attrs["targetSdkVersion"]

            elif tag == "uses-permission":
                pname = str(attrs.get("name", ""))
                if pname and pname not in result["permissions"]:
                    result["permissions"].append(pname)

            elif tag == "application":
                lbl = str(attrs.get("label", ""))
                if lbl and not lbl.startswith("@0x"):
                    result["application_label"] = lbl

            elif tag in ("activity", "activity-alias"):
                act_name = str(attrs.get("name", ""))
                pkg = result["package"]
                if act_name.startswith(".") and pkg:
                    act_name = pkg + act_name
                elif act_name and "." not in act_name and pkg:
                    act_name = f"{pkg}.{act_name}"
                current_activity = act_name
                if act_name and act_name not in result["activities"]:
                    result["activities"].append(act_name)

            elif tag == "intent-filter" and current_activity:
                in_intent_filter = True
                intent_actions = set()
                intent_categories = set()

            elif tag == "action" and in_intent_filter:
                aname = str(attrs.get("name", ""))
                if aname:
                    intent_actions.add(aname)

            elif tag == "category" and in_intent_filter:
                cname = str(attrs.get("name", ""))
                if cname:
                    intent_categories.add(cname)

        elif chunk_type == RES_XML_END_ELEMENT_TYPE and pos + 24 <= len(data):
            _ns_idx, name_idx = struct.unpack_from("<ii", data, pos + 16)
            tag = get_str(name_idx)
            if tag == "intent-filter":
                if (
                    current_activity
                    and "android.intent.action.MAIN" in intent_actions
                    and "android.intent.category.LAUNCHER" in intent_categories
                    and not result["launcher_activity"]
                ):
                    result["launcher_activity"] = current_activity
                in_intent_filter = False
            elif tag in ("activity", "activity-alias"):
                current_activity = None

        pos += chunk_size

    if not result["launcher_activity"] and result["activities"]:
        result["launcher_activity"] = result["activities"][0]

    return result


def inspect_apk(apk_path: str | Path) -> dict[str, Any]:
    """بررسی کامل فایل APK: حجم، معماری‌های Native (ABI)، DEX، آیکون و اطلاعات Manifest."""
    path = Path(apk_path)
    if not path.is_file():
        raise FileNotFoundError(f"فایل APK پیدا نشد: {path}")

    info: dict[str, Any] = {
        "file_name": path.name,
        "file_path": str(path.resolve()),
        "size_bytes": path.stat().st_size,
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "package": "",
        "application_label": "",
        "version_name": "",
        "version_code": None,
        "min_sdk": None,
        "target_sdk": None,
        "launcher_activity": "",
        "activities_count": 0,
        "permissions": [],
        "abis": [],
        "dex_files": 0,
        "icon_data_url": None,
    }

    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        abis = set()
        dex_count = 0
        icon_candidates: list[str] = []

        for name in names:
            if name.startswith("lib/"):
                parts = name.split("/")
                if len(parts) >= 3 and parts[1]:
                    abis.add(parts[1])
            if name.endswith(".dex") and "/" not in name:
                dex_count += 1
            lower = name.lower()
            if lower.endswith(".png") or lower.endswith(".webp"):
                if "ic_launcher" in lower and "foreground" not in lower and "background" not in lower:
                    icon_candidates.append(name)

        info["abis"] = sorted(abis)
        info["dex_files"] = dex_count

        if "AndroidManifest.xml" in names:
            manifest_raw = zf.read("AndroidManifest.xml")
            parsed = parse_axml_manifest(manifest_raw)
            info["package"] = parsed["package"]
            info["application_label"] = parsed["application_label"]
            info["version_name"] = parsed["version_name"]
            info["version_code"] = parsed["version_code"]
            info["min_sdk"] = parsed["min_sdk"]
            info["target_sdk"] = parsed["target_sdk"]
            info["launcher_activity"] = parsed["launcher_activity"]
            info["activities_count"] = len(parsed["activities"])
            info["permissions"] = parsed["permissions"]

        if icon_candidates:
            # ترجیح آیکون با کیفیت‌تر (xxhdpi / xxxhdpi)
            icon_candidates.sort(
                key=lambda n: (
                    "xxxhdpi" in n,
                    "xxhdpi" in n,
                    "xhdpi" in n,
                    "hdpi" in n,
                    "mdpi" in n,
                ),
                reverse=True,
            )
            chosen = icon_candidates[0]
            raw_icon = zf.read(chosen)
            if len(raw_icon) <= 512 * 1024:
                mime = "image/webp" if chosen.lower().endswith(".webp") else "image/png"
                b64 = base64.b64encode(raw_icon).decode("ascii")
                info["icon_data_url"] = f"data:{mime};base64,{b64}"

    if not info["application_label"]:
        if info["package"]:
            info["application_label"] = info["package"].split(".")[-1].capitalize()
        else:
            info["application_label"] = path.stem

    return info
