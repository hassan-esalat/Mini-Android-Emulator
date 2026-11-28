"""
موتور شبیه‌سازی رابط کاربری و رندرر صفحات فایل‌های APK در مرورگر (بدون نیاز به ADB/QEMU).
این ماژول جدول منابع باینری (`resources.arsc`)، تصاویر (`res/drawable*`, `res/mipmap*`) و درخت لایوت‌های باینری (`res/layout/*.xml`)
را مستقیم از داخل فایل `.apk` استخراج و دی‌کامپایل می‌کند تا کاربر بتواند در محیط ابری/مرورگر اپ را «نصب» و صفحات واقعی آن را اجرا و مرور کند.
"""

from __future__ import annotations

import base64
import math
import struct
import zipfile
from pathlib import Path
from typing import Any

from backend.apk_parser import _parse_string_pool, inspect_apk

RES_XML_TYPE = 0x0003
RES_STRING_POOL_TYPE = 0x0001
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_TABLE_PACKAGE_TYPE = 0x0200
RES_TABLE_TYPE_TYPE = 0x0201

TYPE_REFERENCE = 0x01
TYPE_ATTRIBUTE = 0x02
TYPE_STRING = 0x03
TYPE_DIMENSION = 0x05
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12
TYPE_FIRST_COLOR_INT = 0x1C
TYPE_LAST_COLOR_INT = 0x1F


def _decode_dimension(raw: int) -> str:
    """تبدیل عدد پیچیده Dimension اندروید (dp/sp/px) به رشته CSS."""
    unit_code = raw & 0x0F
    radix = (raw >> 4) & 0x03
    mantissa = raw >> 8
    if mantissa >= 0x800000:
        mantissa -= 0x1000000
    mult = {0: 1.0, 1: 1.0 / 128.0, 2: 1.0 / 32768.0, 3: 1.0 / 8388608.0}[radix]
    val = mantissa * mult
    if not math.isfinite(val):
        return "0px"
    px = max(0, min(600, round(val)))
    if unit_code in (0, 1, 2):  # px, dp, sp
        return f"{px}px"
    return f"{px}px"


def _decode_color(atype: int, adata: int) -> str:
    if atype == 0x1C:  # ARGB8
        a = ((adata >> 24) & 0xFF) / 255.0
        r = (adata >> 16) & 0xFF
        g = (adata >> 8) & 0xFF
        b = adata & 0xFF
        if a >= 0.99:
            return f"#{r:02x}{g:02x}{b:02x}"
        return f"rgba({r},{g},{b},{a:.2f})"
    if atype == 0x1D:  # RGB8
        return f"#{adata & 0xFFFFFF:06x}"
    if atype == 0x1E:  # ARGB4
        r = ((adata >> 8) & 0xF) * 17
        g = ((adata >> 4) & 0xF) * 17
        b = (adata & 0xF) * 17
        return f"#{r:02x}{g:02x}{b:02x}"
    if atype == 0x1F:  # RGB4
        r = ((adata >> 8) & 0xF) * 17
        g = ((adata >> 4) & 0xF) * 17
        b = (adata & 0xF) * 17
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"#{adata & 0xFFFFFF:06x}"


def parse_resources_arsc(arsc: bytes) -> dict[int, dict[str, str]]:
    """پارس کردن جدول منابع باینری resources.arsc و نگاشت شناسه‌های 0x7fTTEEEE به مقادیر."""
    res_map: dict[int, dict[str, str]] = {}
    if len(arsc) < 12:
        return res_map

    t, hs, _sz, _pkg_count = struct.unpack_from("<HHII", arsc, 0)
    if t != 0x0002:
        return res_map

    pos = hs
    global_strings: list[str] = []

    while pos + 8 <= len(arsc):
        ct, chs, csz = struct.unpack_from("<HHI", arsc, pos)
        if csz < 8 or pos + csz > len(arsc):
            break

        if ct == RES_STRING_POOL_TYPE:
            global_strings = _parse_string_pool(arsc, pos, csz)

        elif ct == RES_TABLE_PACKAGE_TYPE and pos + 284 <= len(arsc):
            pkg_id = struct.unpack_from("<I", arsc, pos + 8)[0]
            type_strings_off, _lpt, key_strings_off, _lpk = struct.unpack_from(
                "<IIII", arsc, pos + 268
            )
            type_strings: list[str] = []
            key_strings: list[str] = []
            if type_strings_off and pos + type_strings_off + 8 <= len(arsc):
                tsz = struct.unpack_from("<I", arsc, pos + type_strings_off + 4)[0]
                type_strings = _parse_string_pool(arsc, pos + type_strings_off, tsz)
            if key_strings_off and pos + key_strings_off + 8 <= len(arsc):
                ksz = struct.unpack_from("<I", arsc, pos + key_strings_off + 4)[0]
                key_strings = _parse_string_pool(arsc, pos + key_strings_off, ksz)

            sub = pos + chs
            pkg_end = pos + csz
            while sub + 8 <= pkg_end:
                sct, schs, scsz = struct.unpack_from("<HHI", arsc, sub)
                if scsz < 8 or sub + scsz > pkg_end:
                    break

                if sct == RES_TABLE_TYPE_TYPE and sub + 20 <= pkg_end:
                    type_id = arsc[sub + 8]
                    flags = arsc[sub + 9]
                    entry_count, entries_start = struct.unpack_from("<II", arsc, sub + 12)
                    tname = (
                        type_strings[type_id - 1]
                        if 0 < type_id <= len(type_strings)
                        else f"type{type_id}"
                    )

                    if not (flags & 0x01):  # جدول استاندارد غیر Sparse
                        offs_base = sub + schs
                        entries_base = sub + entries_start
                        for idx_e in range(entry_count):
                            if offs_base + idx_e * 4 + 4 > entries_base:
                                break
                            e_off = struct.unpack_from("<I", arsc, offs_base + idx_e * 4)[0]
                            if e_off == 0xFFFFFFFF:
                                continue
                            epos = entries_base + e_off
                            if epos + 16 > sub + scsz:
                                continue
                            _e_size, e_flags, key_idx = struct.unpack_from("<HHI", arsc, epos)
                            if e_flags & 0x0001:
                                continue
                            _v_size, _v_res0, v_type, v_data = struct.unpack_from(
                                "<HBBI", arsc, epos + 8
                            )

                            res_id = (pkg_id << 24) | (type_id << 16) | idx_e
                            kname = (
                                key_strings[key_idx]
                                if 0 <= key_idx < len(key_strings)
                                else f"res_{idx_e}"
                            )

                            val: str | None = None
                            if v_type == TYPE_STRING and 0 <= v_data < len(global_strings):
                                val = global_strings[v_data]
                            elif TYPE_FIRST_COLOR_INT <= v_type <= TYPE_LAST_COLOR_INT:
                                val = _decode_color(v_type, v_data)
                            elif v_type == TYPE_DIMENSION:
                                val = _decode_dimension(v_data)
                            elif v_type == TYPE_REFERENCE:
                                val = f"@0x{v_data:08x}"

                            if val is not None:
                                prev = res_map.get(res_id)
                                # ترجیح رشته‌های فارسی یا تصاویر با کیفیت‌تر در صورت وجود چند کانفیگ
                                if prev is None:
                                    res_map[res_id] = {"type": tname, "name": kname, "value": val}
                                elif tname == "string" and any(
                                    "\u0600" <= ch <= "\u06ff" for ch in val
                                ):
                                    res_map[res_id] = {"type": tname, "name": kname, "value": val}
                                elif tname in ("drawable", "mipmap") and val.lower().endswith(
                                    (".png", ".jpg", ".jpeg", ".webp")
                                ):
                                    res_map[res_id] = {"type": tname, "name": kname, "value": val}

                sub += scsz
        pos += csz

    return res_map


def parse_axml_layout_tree(data: bytes) -> dict[str, Any] | None:
    """تبدیل یک فایل لایوت باینری اندروید (`res/layout/*.xml`) به درخت JSON."""
    if len(data) < 8:
        return None
    file_type, header_size, file_size = struct.unpack_from("<HHI", data, 0)
    if file_type != RES_XML_TYPE:
        return None

    strings: list[str] = []
    pos = header_size
    end = min(len(data), file_size)
    stack: list[dict[str, Any]] = [{"tag": "root", "attrs": {}, "children": []}]

    while pos + 8 <= end:
        ct, _chs, csz = struct.unpack_from("<HHI", data, pos)
        if csz < 8 or pos + csz > len(data):
            break

        if ct == RES_STRING_POOL_TYPE:
            strings = _parse_string_pool(data, pos, csz)

        elif ct == RES_XML_START_ELEMENT_TYPE and pos + 36 <= len(data):
            _ns, name_idx = struct.unpack_from("<ii", data, pos + 16)
            attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + 24)
            tag = strings[name_idx] if 0 <= name_idx < len(strings) else "View"
            attrs: dict[str, Any] = {}
            attr_base = pos + 16 + attr_start

            for i in range(attr_count):
                a_off = attr_base + i * attr_size
                if a_off + 20 > pos + csz:
                    break
                _ans, aname_i, araw, _asz, _ares0, atype, adata = struct.unpack_from(
                    "<iiiHBBI", data, a_off
                )
                aname = strings[aname_i] if 0 <= aname_i < len(strings) else f"attr_{aname_i}"
                if atype == TYPE_STRING:
                    si = adata if adata != 0xFFFFFFFF else araw
                    val: Any = strings[si] if 0 <= si < len(strings) else ""
                elif atype == TYPE_REFERENCE:
                    val = f"@0x{adata:08x}"
                elif TYPE_FIRST_COLOR_INT <= atype <= TYPE_LAST_COLOR_INT:
                    val = _decode_color(atype, adata)
                elif atype == TYPE_DIMENSION:
                    val = _decode_dimension(adata)
                elif atype == TYPE_INT_BOOLEAN:
                    val = bool(adata)
                elif atype in (TYPE_INT_DEC, TYPE_INT_HEX):
                    # در اندروید MATCH_PARENT=-1 (0xFFFFFFFF) و WRAP_CONTENT=-2 (0xFFFFFFFE)
                    if adata == 0xFFFFFFFF:
                        val = "match_parent"
                    elif adata == 0xFFFFFFFE:
                        val = "wrap_content"
                    else:
                        val = adata
                elif 0 <= araw < len(strings):
                    val = strings[araw]
                else:
                    val = f"0x{adata:x}"
                attrs[aname] = val

            node = {"tag": tag, "attrs": attrs, "children": []}
            stack[-1]["children"].append(node)
            stack.append(node)

        elif ct == RES_XML_END_ELEMENT_TYPE:
            if len(stack) > 1:
                stack.pop()

        pos += csz

    return stack[0]["children"][0] if stack[0]["children"] else None


def _is_system_layout(filename: str) -> bool:
    stem = Path(filename).stem
    prefixes = (
        "abc_",
        "mtrl_",
        "design_",
        "notification_",
        "support_simple_",
        "select_dialog_",
        "custom_dialog",
        "browser_actions_",
        "cast_",
        "exo_",
        "ime_",
        "test_",
    )
    return stem.startswith(prefixes)


def build_apk_virtual_preview(
    apk_path: str | Path, requested_layout: str | None = None
) -> dict[str, Any]:
    """
    ساخت پیش‌نمایش تعاملی کامل از داخل فایل APK:
    - استخراج لیست صفحات (Activities / Layouts) خود اپ
    - ترجمه درخت ویجت‌های اندروید (LinearLayout, RelativeLayout, TextView, Button, EditText, ImageView, include...)
      همراه با رشته‌های فارسی/انگلیسی، رنگ‌ها و تصاویر واقعی داخل APK به ساختار آماده رندر در مرورگر.
    """
    path = Path(apk_path)
    meta = inspect_apk(path)

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        res_map = (
            parse_resources_arsc(zf.read("resources.arsc"))
            if "resources.arsc" in names
            else {}
        )

        # جمع‌آوری لایوت‌های اختصاصی اپ
        all_layouts = sorted(
            n for n in names if n.startswith("res/layout/") and n.endswith(".xml")
        )
        app_layouts = [n for n in all_layouts if not _is_system_layout(n)]
        if not app_layouts:
            app_layouts = all_layouts[:30]

        # انتخاب صفحه شروع بر اساس نام Launcher Activity یا Splash / Main / Login
        launcher_short = meta.get("launcher_activity", "").split(".")[-1].lower()
        chosen_layout = requested_layout if requested_layout in names else None

        if not chosen_layout:
            priorities = [
                f"res/layout/{launcher_short}.xml",
                "res/layout/activity_main.xml",
                "res/layout/activity_spl_ashscreen.xml",
                "res/layout/activity_splash.xml",
                "res/layout/activity_login.xml",
            ]
            for cand in priorities:
                if cand in names:
                    chosen_layout = cand
                    break
            if not chosen_layout and app_layouts:
                activity_lays = [n for n in app_layouts if Path(n).stem.startswith("activity_")]
                chosen_layout = activity_lays[0] if activity_lays else app_layouts[0]

        image_cache: dict[str, str | None] = {}

        def load_apk_image(zip_entry: str) -> str | None:
            if zip_entry in image_cache:
                return image_cache[zip_entry]
            if zip_entry not in names:
                image_cache[zip_entry] = None
                return None
            lower = zip_entry.lower()
            if not lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
                image_cache[zip_entry] = None
                return None
            raw = zf.read(zip_entry)
            if len(raw) > 600 * 1024:
                image_cache[zip_entry] = None
                return None
            mime = "image/png"
            if lower.endswith((".jpg", ".jpeg")):
                mime = "image/jpeg"
            elif lower.endswith(".webp"):
                mime = "image/webp"
            data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
            image_cache[zip_entry] = data_url
            return data_url

        def resolve_ref(val: Any, depth: int = 0) -> Any:
            if depth > 4 or not isinstance(val, str) or not val.startswith("@0x"):
                return val
            try:
                rid = int(val[1:], 16)
            except ValueError:
                return val
            entry = res_map.get(rid)
            if not entry:
                return val
            inner = entry["value"]
            if inner.startswith("@0x"):
                return resolve_ref(inner, depth + 1)
            if entry["type"] in ("drawable", "mipmap"):
                img_url = load_apk_image(inner)
                if img_url:
                    return img_url
                # جستجوی نام فایل مشابه در سایر پوشه‌های drawable/mipmap
                stem = Path(inner).stem
                for cand in names:
                    if (
                        (cand.startswith("res/drawable") or cand.startswith("res/mipmap"))
                        and Path(cand).stem == stem
                        and cand.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
                    ):
                        alt = load_apk_image(cand)
                        if alt:
                            return alt
            return inner

        def enrich_tree(node: dict[str, Any] | None, include_depth: int = 0) -> dict[str, Any] | None:
            if not node:
                return None

            raw_attrs = node.get("attrs", {})
            resolved_attrs: dict[str, Any] = {}
            for k, v in raw_attrs.items():
                if k == "id" and isinstance(v, str) and v.startswith("@0x"):
                    try:
                        rid = int(v[1:], 16)
                        resolved_attrs["id_name"] = res_map.get(rid, {}).get("name", v)
                    except ValueError:
                        pass
                resolved_attrs[k] = resolve_ref(v)

            # باز کردن تگ <include layout="@layout/..." /> تا ۳ سطح
            if node["tag"] == "include" and include_depth < 3:
                inc_target = resolved_attrs.get("layout", "")
                if isinstance(inc_target, str) and inc_target in names:
                    sub_tree = parse_axml_layout_tree(zf.read(inc_target))
                    if sub_tree:
                        return enrich_tree(sub_tree, include_depth + 1)

            children = []
            for ch in node.get("children", []):
                enriched = enrich_tree(ch, include_depth)
                if enriched:
                    children.append(enriched)

            return {
                "tag": node["tag"],
                "attrs": resolved_attrs,
                "children": children,
            }

        tree = None
        if chosen_layout and chosen_layout in names:
            raw_tree = parse_axml_layout_tree(zf.read(chosen_layout))
            tree = enrich_tree(raw_tree)

        # استخراج تعدادی از رشته‌های مهم اپ برای نمایش قابلیت‌های واقعی داخل باینری
        app_strings: list[str] = []
        for entry in res_map.values():
            if entry["type"] == "string":
                s = entry["value"].strip()
                if (
                    2 <= len(s) <= 90
                    and not s.startswith(("abc_", "androidx.", "com.google", "http://schemas"))
                    and not entry["name"].startswith(("abc_", "common_google_", "exo_", "mtrl_"))
                ):
                    if s not in app_strings:
                        app_strings.append(s)
                if len(app_strings) >= 40:
                    break

        screens = [
            {
                "path": lp,
                "label": Path(lp).stem.replace("activity_", "صفحه: ").replace("_", " "),
                "is_activity": Path(lp).stem.startswith("activity_"),
            }
            for lp in app_layouts[:60]
        ]
        # مرتب‌سازی تا صفحات اصلی (activity_*) بالاتر قرار بگیرند
        screens.sort(key=lambda x: (not x["is_activity"], x["path"]))

        return {
            "apk": meta,
            "current_layout": chosen_layout,
            "screens": screens,
            "layout_tree": tree,
            "sample_strings": app_strings[:25],
        }
