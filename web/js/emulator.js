(() => {
    "use strict";

    // وضعیت کلی برنامه
    const state = {
        mode: "live", // "live" | "sim"
        readyDevice: false,
        selectedSerial: "",
        apks: [],
        streamingBusy: false,
        streamTimer: null,
        pointerStart: null,
        simHistory: [],
    };

    // المنت‌ها
    const adbBadge = document.getElementById("adbBadge");
    const deviceBadge = document.getElementById("deviceBadge");
    const refreshStatusBtn = document.getElementById("refreshStatusBtn");
    const toggleSetupGuideBtn = document.getElementById("toggleSetupGuideBtn");
    const setupGuideBox = document.getElementById("setupGuideBox");

    const deviceSelect = document.getElementById("deviceSelect");
    const avdSelect = document.getElementById("avdSelect");
    const startAvdBtn = document.getElementById("startAvdBtn");
    const stopAvdBtn = document.getElementById("stopAvdBtn");
    const headlessCheck = document.getElementById("headlessCheck");
    const adbConnectInput = document.getElementById("adbConnectInput");
    const adbConnectBtn = document.getElementById("adbConnectBtn");

    const apkDropzone = document.getElementById("apkDropzone");
    const apkFileInput = document.getElementById("apkFileInput");
    const autoInstallCheck = document.getElementById("autoInstallCheck");
    const apkCount = document.getElementById("apkCount");
    const apkList = document.getElementById("apkList");

    const refreshPackagesBtn = document.getElementById("refreshPackagesBtn");
    const installedPackages = document.getElementById("installedPackages");
    const fetchLogcatBtn = document.getElementById("fetchLogcatBtn");
    const clearConsoleBtn = document.getElementById("clearConsoleBtn");
    const consoleOutput = document.getElementById("consoleOutput");

    const modeLiveBtn = document.getElementById("modeLiveBtn");
    const modeSimBtn = document.getElementById("modeSimBtn");
    const streamControls = document.getElementById("streamControls");
    const autoStreamCheck = document.getElementById("autoStreamCheck");
    const screenshotOnceBtn = document.getElementById("screenshotOnceBtn");

    const liveScreenContainer = document.getElementById("liveScreenContainer");
    const liveCanvas = document.getElementById("liveCanvas");
    const liveCtx = liveCanvas.getContext("2d");
    const liveOverlayMsg = document.getElementById("liveOverlayMsg");
    const switchToPreviewBtn = document.getElementById("switchToPreviewBtn");

    const simScreenContainer = document.getElementById("simScreenContainer");
    const simHomeScreen = document.getElementById("simHomeScreen");
    const simAppGrid = document.getElementById("simAppGrid");
    const simActiveAppView = document.getElementById("simActiveAppView");
    const simActiveAppBody = document.getElementById("simActiveAppBody");

    const navBackBtn = document.getElementById("navBackBtn");
    const navHomeBtn = document.getElementById("navHomeBtn");
    const navRecentsBtn = document.getElementById("navRecentsBtn");

    const sendTextForm = document.getElementById("sendTextForm");
    const androidTextInput = document.getElementById("androidTextInput");

    const apkDetailModal = document.getElementById("apkDetailModal");
    const modalApkTitle = document.getElementById("modalApkTitle");
    const modalApkContent = document.getElementById("modalApkContent");
    const closeModalBtn = document.getElementById("closeModalBtn");
    const closeModalBackdrop = document.getElementById("closeModalBackdrop");

    function escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function logLine(msg) {
        const now = new Date().toLocaleTimeString("fa-IR", { hour12: false });
        consoleOutput.textContent = `[${now}] ${msg}\n` + consoleOutput.textContent;
    }

    async function apiPost(url, payload = {}) {
        const body = { ...payload };
        if (state.selectedSerial && !body.serial) {
            body.serial = state.selectedSerial;
        }
        const res = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const data = await res.json();
        if (!res.ok || data.ok === false) {
            throw new Error(data.error || "خطای نامشخص در ارتباط با سرور");
        }
        return data;
    }

    // ساعت نوار وضعیت گوشی
    function updateClock() {
        const now = new Date();
        const hm = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
        document.getElementById("statusClock").textContent = hm;
        document.getElementById("simBigClock").textContent = hm;
        try {
            const persianDate = new Intl.DateTimeFormat("fa-IR", {
                weekday: "long",
                day: "numeric",
                month: "long",
            }).format(now);
            document.getElementById("simDateText").textContent = persianDate;
        } catch (_) {
            // نادیده گرفتن در مرورگرهای قدیمی
        }
    }
    setInterval(updateClock, 10000);
    updateClock();

    // جابجایی بین صفحه واقعی ADB و پیش‌نمایش محیط اندروید
    function setPhoneMode(mode) {
        state.mode = mode;
        if (mode === "live") {
            modeLiveBtn.classList.add("active");
            modeSimBtn.classList.remove("active");
            liveScreenContainer.classList.remove("hidden");
            simScreenContainer.classList.add("hidden");
            streamControls.classList.remove("hidden");
            pullScreenshotOnce();
        } else {
            modeSimBtn.classList.add("active");
            modeLiveBtn.classList.remove("active");
            simScreenContainer.classList.remove("hidden");
            liveScreenContainer.classList.add("hidden");
            streamControls.classList.add("hidden");
            renderSimLauncher();
        }
    }

    modeLiveBtn.addEventListener("click", () => setPhoneMode("live"));
    modeSimBtn.addEventListener("click", () => setPhoneMode("sim"));
    switchToPreviewBtn.addEventListener("click", () => setPhoneMode("sim"));

    toggleSetupGuideBtn.addEventListener("click", () => {
        setupGuideBox.classList.toggle("hidden");
    });

    // دریافت وضعیت سیستم، شبیه‌سازها و لیست فایل‌های APK
    async function refreshStatus() {
        try {
            const res = await fetch("/api/status");
            const data = await res.json();
            if (!data.ok) return;

            if (data.adb_installed) {
                adbBadge.textContent = "✅ ADB آماده";
                adbBadge.className = "badge badge--ok";
            } else {
                adbBadge.textContent = "⚠️ ADB نصب نیست (راهنمای نصب را ببینید)";
                adbBadge.className = "badge badge--warn";
                setupGuideBox.classList.remove("hidden");
            }

            // لیست دستگاه‌های متصل
            const devices = data.devices || [];
            const onlineDevices = devices.filter((d) => d.state === "device");
            state.readyDevice = onlineDevices.length > 0;

            if (state.readyDevice) {
                const first = onlineDevices[0];
                deviceBadge.textContent = `📱 متصل: ${first.model} (Android ${first.android_version || "?"})`;
                deviceBadge.className = "badge badge--ok";
                liveOverlayMsg.classList.add("hidden");
            } else {
                deviceBadge.textContent = "بدون شبیه‌ساز روشن";
                deviceBadge.className = "badge badge--muted";
                liveOverlayMsg.classList.remove("hidden");
            }

            // پر کردن لیست دستگاه‌ها
            const prevSerial = deviceSelect.value;
            deviceSelect.innerHTML = "";
            if (devices.length === 0) {
                deviceSelect.innerHTML = `<option value="">— هیچ دستگاه فعالی متصل نیست —</option>`;
                state.selectedSerial = "";
            } else {
                devices.forEach((d) => {
                    const opt = document.createElement("option");
                    opt.value = d.serial;
                    opt.textContent = `${d.model} [${d.serial}] — ${d.state}`;
                    deviceSelect.appendChild(opt);
                });
                if (prevSerial && devices.some((d) => d.serial === prevSerial)) {
                    deviceSelect.value = prevSerial;
                }
                state.selectedSerial = deviceSelect.value;
            }

            // پر کردن لیست AVDها
            const avds = data.avds || [];
            const prevAvd = avdSelect.value;
            avdSelect.innerHTML = "";
            if (avds.length === 0) {
                avdSelect.innerHTML = `<option value="">— بدون AVD (با اسکریپت بسازید) —</option>`;
            } else {
                avds.forEach((name) => {
                    const opt = document.createElement("option");
                    opt.value = name;
                    opt.textContent = name;
                    avdSelect.appendChild(opt);
                });
                if (prevAvd && avds.includes(prevAvd)) {
                    avdSelect.value = prevAvd;
                }
            }

            state.apks = data.apks || [];
            renderApkList();
            renderSimLauncher();
        } catch (err) {
            logLine(`خطا در بررسی وضعیت: ${err.message}`);
        }
    }

    deviceSelect.addEventListener("change", () => {
        state.selectedSerial = deviceSelect.value;
        pullScreenshotOnce();
    });

    refreshStatusBtn.addEventListener("click", refreshStatus);

    // روشن / خاموش کردن شبیه‌ساز (AVD) و اتصال ADB
    startAvdBtn.addEventListener("click", async () => {
        const avd = avdSelect.value;
        if (!avd) {
            alert("ابتدا یک ماشین مجازی (AVD) بسازید؛ دکمه «راهنمای نصب ۱ کلیکی SDK» را ببینید.");
            return;
        }
        startAvdBtn.disabled = true;
        try {
            logLine(`در حال استارت ماشین مجازی '${avd}'...`);
            const res = await apiPost("/api/emulator/start", {
                avd,
                headless: headlessCheck.checked,
            });
            logLine(`شبیه‌ساز '${res.avd}' با PID ${res.pid} اجرا شد. منتظر بالا آمدن اندروید بمانید...`);
            setPhoneMode("live");
            setTimeout(refreshStatus, 3000);
            setTimeout(refreshStatus, 8000);
        } catch (err) {
            logLine(`❌ ${err.message}`);
            alert(err.message);
        } finally {
            startAvdBtn.disabled = false;
        }
    });

    stopAvdBtn.addEventListener("click", async () => {
        try {
            await apiPost("/api/emulator/stop");
            logLine("فرمان خاموش کردن شبیه‌ساز ارسال شد.");
            setTimeout(refreshStatus, 1500);
        } catch (err) {
            logLine(`❌ ${err.message}`);
        }
    });

    adbConnectBtn.addEventListener("click", async () => {
        const address = adbConnectInput.value.trim();
        if (!address) return;
        adbConnectBtn.disabled = true;
        try {
            const res = await apiPost("/api/adb/connect", { address });
            logLine(`ADB Connect: ${res.output}`);
            await refreshStatus();
        } catch (err) {
            logLine(`❌ خطا در اتصال ADB: ${err.message}`);
            alert(err.message);
        } finally {
            adbConnectBtn.disabled = false;
        }
    });

    // آپلود فایل APK (کلیک و Drag & Drop)
    apkDropzone.addEventListener("click", () => apkFileInput.click());
    apkDropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        apkDropzone.classList.add("dragover");
    });
    apkDropzone.addEventListener("dragleave", () => apkDropzone.classList.remove("dragover"));
    apkDropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        apkDropzone.classList.remove("dragover");
        if (e.dataTransfer.files && e.dataTransfer.files[0]) {
            uploadApkFile(e.dataTransfer.files[0]);
        }
    });
    apkFileInput.addEventListener("change", () => {
        if (apkFileInput.files && apkFileInput.files[0]) {
            uploadApkFile(apkFileInput.files[0]);
            apkFileInput.value = "";
        }
    });

    async function uploadApkFile(file) {
        const wantInstall = autoInstallCheck.checked && state.readyDevice;
        logLine(`در حال آپلود و بررسی فایل '${file.name}'...`);

        const fd = new FormData();
        fd.append("apk", file);
        fd.append("install", wantInstall ? "1" : "0");
        if (state.selectedSerial) {
            fd.append("serial", state.selectedSerial);
        }

        try {
            const res = await fetch("/api/apks/upload", { method: "POST", body: fd });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || "خطا در آپلود فایل APK");
            }
            const apk = data.apk;
            logLine(
                `✅ فایل تحلیل شد: ${apk.application_label} (${apk.package || "بدون پکیج"}) — نسخه ${apk.version_name || "?"}`
            );
            if (data.install_result) {
                logLine(`🎉 پکیج ${apk.package} روی شبیه‌ساز نصب شد!`);
                if (apk.package) {
                    await apiPost("/api/app/launch", {
                        package: apk.package,
                        activity: apk.launcher_activity || "",
                    });
                    logLine(`▶️ اپلیکیشن ${apk.application_label} روی شبیه‌ساز باز شد.`);
                }
            } else if (!state.readyDevice) {
                logLine(
                    `ℹ️ موتور ADB/QEMU روی این سرور ابری فعال نیست؛ اپ «${apk.application_label}» در حالت رندرگر مجازی APK باز شد.`
                );
                await refreshStatus();
                await launchVirtualApkInPhone(apk);
                return;
            }
            await refreshStatus();
        } catch (err) {
            logLine(`❌ ${err.message}`);
            alert(err.message);
        }
    }

    // رندر لیست فایل‌های APK آپلود شده
    function renderApkList() {
        apkCount.textContent = String(state.apks.length);
        if (state.apks.length === 0) {
            apkList.innerHTML = `<p class="empty-note">هنوز فایل APK اضافه نشده است.</p>`;
            return;
        }

        apkList.innerHTML = "";
        state.apks.forEach((apk) => {
            const row = document.createElement("div");
            row.className = "apk-item";

            const iconHtml = apk.icon_data_url
                ? `<img src="${apk.icon_data_url}" alt="icon">`
                : "📦";

            row.innerHTML = `
                <div class="apk-item__meta">
                    <div class="apk-item__icon">${iconHtml}</div>
                    <div>
                        <div class="apk-item__title">${escapeHtml(apk.application_label || apk.file_name)}</div>
                        <div class="apk-item__sub ltr">${escapeHtml(apk.package || apk.file_name)} • ${apk.size_mb} MB</div>
                    </div>
                </div>
                <div class="apk-item__actions">
                    <button class="btn btn--primary btn--xs act-install">📲 نصب و اجرا</button>
                    <button class="btn btn--ghost btn--xs act-info">🔍 جزئیات</button>
                    <button class="btn btn--danger btn--xs act-del" title="حذف فایل">🗑</button>
                </div>
            `;

            row.querySelector(".act-install").addEventListener("click", async () => {
                if (!state.readyDevice) {
                    logLine(`▶️ شبیه‌ساز ADB فعال نیست؛ باز کردن «${apk.application_label || apk.file_name}» در شبیه‌ساز رابط کاربری APK...`);
                    await launchVirtualApkInPhone(apk);
                    return;
                }
                try {
                    logLine(`⏳ در حال نصب ${apk.file_name} روی اندروید...`);
                    const res = await apiPost("/api/app/install", {
                        file_name: apk.file_name,
                        launch_after: true,
                    });
                    logLine(`✅ نصب شد! ${res.launch?.launched ? "اپلیکیشن اجرا شد." : ""}`);
                    setPhoneMode("live");
                    setTimeout(pullScreenshotOnce, 900);
                } catch (err) {
                    logLine(`❌ ${err.message}`);
                    alert(err.message);
                }
            });

            row.querySelector(".act-info").addEventListener("click", () => showApkDetails(apk));

            row.querySelector(".act-del").addEventListener("click", async () => {
                await apiPost("/api/apks/delete", { file_name: apk.file_name });
                logLine(`فایل ${apk.file_name} حذف شد.`);
                refreshStatus();
            });

            apkList.appendChild(row);
        });
    }

    function showApkDetails(apk) {
        modalApkTitle.textContent = `مشخصات ${apk.application_label || apk.file_name}`;
        const perms = (apk.permissions || []).length
            ? `<div class="perm-list ltr">${apk.permissions.map(escapeHtml).join("<br>")}</div>`
            : `<span class="empty-note">بدون مجوز خاص</span>`;

        modalApkContent.innerHTML = `
            <div class="kv-row"><span>نام فایل:</span><code class="ltr">${escapeHtml(apk.file_name)}</code></div>
            <div class="kv-row"><span>نام پکیج (Package ID):</span><code class="ltr">${escapeHtml(apk.package || "نامشخص")}</code></div>
            <div class="kv-row"><span>نسخه (Version):</span><span class="ltr">${escapeHtml(apk.version_name || "-")} (${apk.version_code ?? "-"})</span></div>
            <div class="kv-row"><span>حداقل / هدف SDK:</span><span class="ltr">minSdk ${apk.min_sdk ?? "?"} / targetSdk ${apk.target_sdk ?? "?"}</span></div>
            <div class="kv-row"><span>اکتیویتی اصلی (Launcher):</span><code class="ltr">${escapeHtml(apk.launcher_activity || "-")}</code></div>
            <div class="kv-row"><span>معماری‌های Native (ABI):</span><span class="ltr">${escapeHtml((apk.abis || []).join(", ") || "Universal Java/Kotlin (DEX)")}</span></div>
            <div class="kv-row"><span>تعداد فایل‌های DEX:</span><span>${apk.dex_files ?? 0}</span></div>
            <div><strong>مجوزهای درخواستی (${(apk.permissions || []).length}):</strong>${perms}</div>
        `;
        apkDetailModal.classList.remove("hidden");
    }

    closeModalBtn.addEventListener("click", () => apkDetailModal.classList.add("hidden"));
    closeModalBackdrop.addEventListener("click", () => apkDetailModal.classList.add("hidden"));

    // لیست پکیج‌های نصب شده روی دستگاه اندروید
    refreshPackagesBtn.addEventListener("click", async () => {
        if (!state.readyDevice) {
            alert("ابتدا شبیه‌ساز اندروید را روشن یا متصل کنید.");
            return;
        }
        try {
            const q = state.selectedSerial ? `?serial=${encodeURIComponent(state.selectedSerial)}` : "";
            const res = await fetch(`/api/packages${q}`);
            const data = await res.json();
            if (!data.ok) throw new Error(data.error);

            const pkgs = data.packages || [];
            if (pkgs.length === 0) {
                installedPackages.innerHTML = `<span class="empty-note">هیچ اپ ثالثی (Third-Party) هنوز نصب نشده است.</span>`;
                return;
            }
            installedPackages.innerHTML = "";
            pkgs.forEach((pkg) => {
                const chip = document.createElement("span");
                chip.className = "pkg-chip ltr";
                chip.innerHTML = `
                    <span>${escapeHtml(pkg)}</span>
                    <button class="run-pkg" title="اجرای اپ">▶️</button>
                    <button class="del-pkg" title="حذف از اندروید">✖</button>
                `;
                chip.querySelector(".run-pkg").addEventListener("click", async () => {
                    await apiPost("/api/app/launch", { package: pkg });
                    logLine(`▶️ اجرای پکیج ${pkg}`);
                    setTimeout(pullScreenshotOnce, 800);
                });
                chip.querySelector(".del-pkg").addEventListener("click", async () => {
                    if (!confirm(`آیا پکیج ${pkg} از روی اندروید حذف شود؟`)) return;
                    await apiPost("/api/app/uninstall", { package: pkg });
                    logLine(`🗑 پکیج ${pkg} حذف شد.`);
                    refreshPackagesBtn.click();
                });
                installedPackages.appendChild(chip);
            });
        } catch (err) {
            logLine(`❌ ${err.message}`);
        }
    });

    fetchLogcatBtn.addEventListener("click", async () => {
        if (!state.readyDevice) {
            logLine("⚠️ دستگاه فعالی برای دریافت Logcat متصل نیست.");
            return;
        }
        try {
            const q = state.selectedSerial ? `?serial=${encodeURIComponent(state.selectedSerial)}` : "";
            const res = await fetch(`/api/logcat${q}`);
            const data = await res.json();
            if (data.ok) {
                consoleOutput.textContent = data.logs || "(بدون خروجی)";
            }
        } catch (err) {
            logLine(`❌ ${err.message}`);
        }
    });

    clearConsoleBtn.addEventListener("click", () => {
        consoleOutput.textContent = "";
    });

    // استریم تصویر زنده صفحه شبیه‌ساز اندروید روی Canvas
    async function pullScreenshotOnce() {
        if (state.mode !== "live" || !state.readyDevice || state.streamingBusy) return;
        state.streamingBusy = true;
        try {
            const q = state.selectedSerial
                ? `?serial=${encodeURIComponent(state.selectedSerial)}&t=${Date.now()}`
                : `?t=${Date.now()}`;
            const res = await fetch(`/api/screen${q}`);
            if (!res.ok) throw new Error("Screen unavailable");
            const blob = await res.blob();
            const bmp = await createImageBitmap(blob);
            if (liveCanvas.width !== bmp.width || liveCanvas.height !== bmp.height) {
                liveCanvas.width = bmp.width;
                liveCanvas.height = bmp.height;
            }
            liveCtx.drawImage(bmp, 0, 0);
            bmp.close();
            liveOverlayMsg.classList.add("hidden");
        } catch (_) {
            // هنگام بوت اولیه ممکن است چند ثانیه تصویر آماده نباشد
        } finally {
            state.streamingBusy = false;
        }
    }

    screenshotOnceBtn.addEventListener("click", pullScreenshotOnce);

    setInterval(() => {
        if (state.mode === "live" && state.readyDevice && autoStreamCheck.checked) {
            pullScreenshotOnce();
        }
    }, 950);

    // ارسال لمس (Tap) و کشیدن انگشت (Swipe) روی صفحه واقعی شبیه‌ساز
    function getNormalizedCoords(evt) {
        const rect = liveCanvas.getBoundingClientRect();
        const x = Math.max(0, Math.min(1, (evt.clientX - rect.left) / rect.width));
        const y = Math.max(0, Math.min(1, (evt.clientY - rect.top) / rect.height));
        return { x, y };
    }

    liveCanvas.addEventListener("pointerdown", (e) => {
        if (!state.readyDevice) return;
        state.pointerStart = { ...getNormalizedCoords(e), time: Date.now() };
    });

    liveCanvas.addEventListener("pointerup", async (e) => {
        if (!state.readyDevice || !state.pointerStart) return;
        const end = getNormalizedCoords(e);
        const start = state.pointerStart;
        state.pointerStart = null;

        const dist = Math.hypot(end.x - start.x, end.y - start.y);
        try {
            if (dist < 0.03) {
                await apiPost("/api/input/tap", { x: end.x, y: end.y });
            } else {
                const dur = Math.min(1200, Math.max(150, Date.now() - start.time));
                await apiPost("/api/input/swipe", {
                    x1: start.x,
                    y1: start.y,
                    x2: end.x,
                    y2: end.y,
                    duration: dur,
                });
            }
            setTimeout(pullScreenshotOnce, 220);
        } catch (err) {
            logLine(`خطای لمس: ${err.message}`);
        }
    });

    // دکمه‌های ناوبری پایین گوشی (مشترک برای حالت واقعی ADB و حالت پیش‌نمایش)
    navBackBtn.addEventListener("click", async () => {
        if (state.mode === "live" && state.readyDevice) {
            await apiPost("/api/input/key", { keycode: 4 });
            setTimeout(pullScreenshotOnce, 250);
        } else {
            closeSimApp();
        }
    });

    navHomeBtn.addEventListener("click", async () => {
        if (state.mode === "live" && state.readyDevice) {
            await apiPost("/api/input/key", { keycode: 3 });
            setTimeout(pullScreenshotOnce, 250);
        } else {
            closeSimApp();
        }
    });

    navRecentsBtn.addEventListener("click", async () => {
        if (state.mode === "live" && state.readyDevice) {
            await apiPost("/api/input/key", { keycode: 187 });
            setTimeout(pullScreenshotOnce, 250);
        } else {
            closeSimApp();
        }
    });

    sendTextForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const txt = androidTextInput.value;
        if (!txt) return;
        if (!state.readyDevice) {
            alert("برای ارسال کلید به کیبورد اندروید، ابتدا شبیه‌ساز واقعی باید روشن باشد.");
            return;
        }
        try {
            await apiPost("/api/input/text", { text: txt });
            androidTextInput.value = "";
            setTimeout(pullScreenshotOnce, 300);
        } catch (err) {
            logLine(`❌ ${err.message}`);
        }
    });

    // ==================== لانچر پیش‌نمایش تعاملی (برای تست آنی در مرورگر) ====================
    function renderSimLauncher() {
        const builtInApps = [
            {
                id: "todo",
                title: "لیست کارها",
                icon: "📝",
                action: () => openSimIframe("/todo-app/index.html"),
            },
            {
                id: "apk-installer",
                title: "نصب APK",
                icon: "📦",
                action: () => apkFileInput.click(),
            },
            {
                id: "settings",
                title: "تنظیمات سیستم",
                icon: "⚙️",
                action: () => openSimSettings(),
            },
            {
                id: "calc",
                title: "ماشین‌حساب",
                icon: "🧮",
                action: () => openSimCalculator(),
            },
        ];

        simAppGrid.innerHTML = "";
        builtInApps.forEach((app) => {
            const el = document.createElement("div");
            el.className = "sim-app-icon";
            el.innerHTML = `
                <div class="sim-app-icon__box">${app.icon}</div>
                <span class="sim-app-icon__label">${escapeHtml(app.title)}</span>
            `;
            el.addEventListener("click", app.action);
            simAppGrid.appendChild(el);
        });

        // نمایش آیکون فایل‌های APK آپلود شده روی صفحه هوم پیش‌نمایش
        state.apks.forEach((apk) => {
            const el = document.createElement("div");
            el.className = "sim-app-icon";
            const iconBox = apk.icon_data_url
                ? `<img src="${apk.icon_data_url}" alt="icon">`
                : "🤖";
            el.innerHTML = `
                <div class="sim-app-icon__box">${iconBox}</div>
                <span class="sim-app-icon__label">${escapeHtml(apk.application_label || apk.file_name)}</span>
            `;
            el.addEventListener("click", () => {
                if (state.readyDevice) {
                    setPhoneMode("live");
                    apiPost("/api/app/install", { file_name: apk.file_name, launch_after: true })
                        .then(() => logLine(`▶️ اجرای واقعی ${apk.application_label} روی شبیه‌ساز`))
                        .catch((err) => logLine(`❌ ${err.message}`));
                } else {
                    launchVirtualApkInPhone(apk);
                }
            });
            simAppGrid.appendChild(el);
        });
    }

    // مفسر و رندرگر درخت ویجت‌های اندروید (استخراج‌شده از فایل باینری APK) داخل قاب گوشی مرورگر
    function renderAndroidNodeToDom(node, onNavigateScreen) {
        if (!node || !node.tag) return null;
        const attrs = node.attrs || {};
        if (attrs.visibility === 2) {
            // View.GONE در اندروید
            return null;
        }

        const shortTag = node.tag.split(".").pop();
        let el;

        const textVal =
            typeof attrs.text === "string" && !attrs.text.startsWith("@0x")
                ? attrs.text
                : "";
        const hintVal =
            typeof attrs.hint === "string" && !attrs.hint.startsWith("@0x")
                ? attrs.hint
                : "";
        const imgSrc =
            (typeof attrs.srcCompat === "string" && attrs.srcCompat.startsWith("data:image"))
                ? attrs.srcCompat
                : (typeof attrs.src === "string" && attrs.src.startsWith("data:image"))
                ? attrs.src
                : "";

        if (shortTag.includes("EditText") || shortTag === "TextInputEditText") {
            el = document.createElement("input");
            el.type = (attrs.inputType && (attrs.inputType & 0x80)) ? "password" : "text";
            el.value = textVal;
            el.placeholder = hintVal || attrs.id_name || "وارد کنید...";
            el.style.cssText =
                "width:100%;padding:10px 12px;border-radius:8px;border:1px solid rgba(148,163,184,0.35);background:rgba(15,23,42,0.75);color:#f8fafc;font-family:inherit;font-size:0.85rem;margin:4px 0;";
        } else if (shortTag.includes("Button") && !shortTag.includes("ImageButton")) {
            el = document.createElement("button");
            el.type = "button";
            el.textContent = textVal || attrs.id_name || "دکمه";
            el.style.cssText =
                "padding:10px 16px;border-radius:10px;border:none;background:#3ddc84;color:#052e16;font-family:inherit;font-weight:700;font-size:0.86rem;cursor:pointer;margin:6px 0;width:100%;";
            el.addEventListener("click", () => {
                if (onNavigateScreen) onNavigateScreen();
            });
        } else if (shortTag.includes("ImageView") || shortTag.includes("ImageButton") || shortTag === "CircleImageView") {
            if (imgSrc) {
                el = document.createElement("img");
                el.src = imgSrc;
                el.alt = attrs.id_name || "image";
                el.style.cssText = "max-width:100%;max-height:150px;object-fit:contain;display:block;margin:6px auto;border-radius:8px;";
                if (shortTag.includes("ImageButton") && onNavigateScreen) {
                    el.style.cursor = "pointer";
                    el.addEventListener("click", onNavigateScreen);
                }
            } else {
                el = document.createElement("div");
                el.style.cssText = "min-height:8px;";
            }
        } else if (shortTag.includes("ProgressBar")) {
            el = document.createElement("div");
            el.textContent = "⏳ در حال بارگذاری...";
            el.style.cssText = "font-size:0.76rem;color:#38bdf8;text-align:center;padding:6px;";
        } else if (shortTag === "WebView") {
            el = document.createElement("div");
            el.innerHTML = `<div style="padding:14px;border:1px dashed #38bdf8;border-radius:10px;text-align:center;font-size:0.78rem;color:#cbd5e1">🌐 کامپوننت Android WebView (${escapeHtml(attrs.id_name || "web")})</div>`;
        } else if (shortTag.includes("RecyclerView") || shortTag.includes("ListView") || shortTag.includes("ViewPager")) {
            el = document.createElement("div");
            el.style.cssText =
                "padding:12px;margin:6px 0;border-radius:10px;background:rgba(30,41,59,0.6);border:1px dashed rgba(148,163,184,0.25);font-size:0.76rem;color:#94a3b8;text-align:center;";
            el.textContent = `📋 لیست پویا (${shortTag}${attrs.id_name ? " • #" + attrs.id_name : ""}) — داده‌ها در زمان اجرای واقعی از سرور اپ بارگذاری می‌شوند`;
        } else if (shortTag.includes("TextView") || shortTag === "SwitchCompat" || shortTag === "CheckBox") {
            el = document.createElement("div");
            el.textContent = textVal || hintVal || "";
            el.style.cssText = "font-size:0.86rem;padding:3px 4px;word-break:break-word;";
            if (!el.textContent) return null;
        } else {
            el = document.createElement("div");
            const isHorizontal = shortTag === "LinearLayout" && attrs.orientation === 0;
            el.style.display = "flex";
            el.style.flexDirection = isHorizontal ? "row" : "column";
            el.style.gap = "6px";
            if (isHorizontal) {
                el.style.alignItems = "center";
                el.style.flexWrap = "wrap";
            }
        }

        // اعمال رنگ پس‌زمینه، رنگ متن و ابعاد در صورت وجود
        if (typeof attrs.background === "string") {
            if (attrs.background.startsWith("#") || attrs.background.startsWith("rgba")) {
                el.style.background = attrs.background;
            } else if (attrs.background.startsWith("data:image")) {
                el.style.backgroundImage = `url(${attrs.background})`;
                el.style.backgroundSize = "cover";
                el.style.backgroundPosition = "center";
            }
        }
        if (typeof attrs.textColor === "string" && (attrs.textColor.startsWith("#") || attrs.textColor.startsWith("rgba"))) {
            el.style.color = attrs.textColor;
        }
        if (typeof attrs.padding === "string" && attrs.padding.endsWith("px")) {
            el.style.padding = attrs.padding;
        }
        if (attrs.layout_width === "match_parent") {
            el.style.width = "100%";
        }

        (node.children || []).forEach((ch) => {
            const childDom = renderAndroidNodeToDom(ch, onNavigateScreen);
            if (childDom) el.appendChild(childDom);
        });

        return el;
    }

    async function launchVirtualApkInPhone(apk, requestedLayout = "") {
        setPhoneMode("sim");
        simHomeScreen.classList.add("hidden");
        simActiveAppView.classList.remove("hidden");
        simActiveAppBody.innerHTML = `
            <div style="padding:24px;text-align:center;background:#0f172a;color:#f8fafc;flex:1;display:flex;flex-direction:column;justify-content:center;gap:10px">
                <div style="font-size:2.2rem">⚙️</div>
                <div>در حال دی‌کامپایل منابع و رندر صفحات <strong>${escapeHtml(apk.application_label || apk.file_name)}</strong>...</div>
            </div>
        `;

        try {
            const q = new URLSearchParams({ file: apk.file_name });
            if (requestedLayout) q.set("layout", requestedLayout);
            const res = await fetch(`/api/apk/preview?${q.toString()}`);
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || "خطا در رندر پیش‌نمایش APK");

            simActiveAppBody.innerHTML = "";
            const wrapper = document.createElement("div");
            wrapper.style.cssText =
                "display:flex;flex-direction:column;height:100%;background:#0b1120;color:#f8fafc;overflow:hidden;";

            // نوار بالای شبیه‌ساز مجازی صفحات APK (انتخاب اکتیویتی‌ها و توضیح شفاف حالت ابری)
            const headerBar = document.createElement("div");
            headerBar.style.cssText =
                "padding:8px 10px;background:#172554;border-bottom:1px solid rgba(148,163,184,0.2);display:flex;flex-direction:column;gap:6px;font-size:0.74rem;";

            const topRow = document.createElement("div");
            topRow.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;";
            topRow.innerHTML = `
                <span style="font-weight:700;color:#3ddc84">📱 ${escapeHtml(apk.application_label || apk.file_name)} <small style="color:#93c5fd">(پیش‌نمایش صفحات APK)</small></span>
                <button type="button" class="btn btn--ghost btn--xs" id="virtualInfoBtn">مشخصات فنی</button>
            `;
            headerBar.appendChild(topRow);

            const screens = data.screens || [];
            if (screens.length > 0) {
                const sel = document.createElement("select");
                sel.className = "input ltr";
                sel.style.cssText = "padding:4px 8px;font-size:0.73rem;";
                screens.forEach((sc) => {
                    const opt = document.createElement("option");
                    opt.value = sc.path;
                    opt.textContent = `${sc.is_activity ? "★ " : ""}${sc.path.replace("res/layout/", "")}`;
                    if (sc.path === data.current_layout) opt.selected = true;
                    sel.appendChild(opt);
                });
                sel.addEventListener("change", () => {
                    launchVirtualApkInPhone(apk, sel.value);
                });
                headerBar.appendChild(sel);
            }

            const notice = document.createElement("div");
            notice.style.cssText = "color:#cbd5e1;font-size:0.69rem;line-height:1.45;background:rgba(15,23,42,0.65);padding:5px 7px;border-radius:6px;";
            notice.innerHTML =
                "💡 <b>چرا اجرای کامل شبکه‌ای/کد جاوا نیاز به سیستم خودت دارد؟</b> این پیش‌نمایش آنلاین در مرورگر، لایوت‌ها و تصاویر واقعی داخل فایل APK شما را بازخوانی کرده است. برای اجرای کامل کدهای <code>DEX / Native</code> اپ، پروژه را روی کامپیوتر خودت با <code>setup_android_sdk</code> اجرا کن.";
            headerBar.appendChild(notice);

            wrapper.appendChild(headerBar);

            // بدنه اصلی صفحه رندر شده اندروید
            const screenViewport = document.createElement("div");
            screenViewport.style.cssText =
                "flex:1;overflow-y:auto;padding:12px;background:#111827;display:flex;flex-direction:column;gap:8px;";

            const activityScreens = screens.filter((s) => s.is_activity);
            const nextActivity = () => {
                if (activityScreens.length < 2) return;
                const idx = activityScreens.findIndex((s) => s.path === data.current_layout);
                const next = activityScreens[(idx + 1) % activityScreens.length];
                launchVirtualApkInPhone(apk, next.path);
            };

            const renderedTree = renderAndroidNodeToDom(data.layout_tree, nextActivity);
            if (renderedTree) {
                screenViewport.appendChild(renderedTree);
            } else {
                screenViewport.innerHTML = `<p class="empty-note">لایوت گرافیکی استاندارد برای این صفحه یافت نشد.</p>`;
            }

            wrapper.appendChild(screenViewport);
            simActiveAppBody.appendChild(wrapper);

            const infoBtn = document.getElementById("virtualInfoBtn");
            if (infoBtn) infoBtn.addEventListener("click", () => showApkDetails(apk));
        } catch (err) {
            simActiveAppBody.innerHTML = `
                <div style="padding:20px;color:#fda4af;background:#0f172a;flex:1">
                    خطا در بازخوانی صفحات APK: ${escapeHtml(err.message)}
                </div>
            `;
        }
    }

    function openSimIframe(src) {
        simHomeScreen.classList.add("hidden");
        simActiveAppView.classList.remove("hidden");
        simActiveAppBody.innerHTML = `<iframe src="${src}" title="Android App"></iframe>`;
    }

    function openSimSettings() {
        simHomeScreen.classList.add("hidden");
        simActiveAppView.classList.remove("hidden");
        simActiveAppBody.innerHTML = `
            <div style="padding:18px;font-family:inherit;background:#0f172a;color:#f8fafc;flex:1">
                <h3 style="margin-bottom:12px">⚙️ درباره گوشی مجازی</h3>
                <div class="kv-row"><span>مدل دستگاه:</span><span>MiniPixel Android 14</span></div>
                <div class="kv-row"><span>وضعیت ADB:</span><span>${state.readyDevice ? "متصل به موتور QEMU" : "حالت پیش‌نمایش مرورگر"}</span></div>
                <div class="kv-row"><span>فایل‌های APK آماده:</span><span>${state.apks.length} برنامه</span></div>
                <p style="margin-top:16px;font-size:0.8rem;color:#94a3b8">
                    برای اجرای باینری‌های کامپایل‌شده ARM/x86 داخل فایل‌های <code>.apk</code>، روی سیستم خودتان اسکریپت <code>setup_android_sdk</code> را اجرا کنید و از تب «صفحه واقعی شبیه‌ساز» استفاده نمایید.
                </p>
            </div>
        `;
    }

    function openSimCalculator() {
        simHomeScreen.classList.add("hidden");
        simActiveAppView.classList.remove("hidden");
        simActiveAppBody.innerHTML = `
            <div style="padding:18px;background:#111827;color:#fff;flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:12px;direction:ltr">
                <input id="calcDisp" readonly value="0" style="width:100%;background:transparent;border:none;color:#3ddc84;font-size:2.2rem;text-align:right;padding:8px;outline:none">
                <div id="calcKeys" style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px"></div>
            </div>
        `;
        const disp = document.getElementById("calcDisp");
        const keysBox = document.getElementById("calcKeys");
        let expr = "";
        ["C", "(", ")", "/", "7", "8", "9", "*", "4", "5", "6", "-", "1", "2", "3", "+", "0", ".", "=", "⌫"].forEach((k) => {
            const b = document.createElement("button");
            b.textContent = k;
            b.style.cssText = "padding:14px;border-radius:12px;border:none;font-size:1.05rem;font-weight:700;cursor:pointer;background:#1f2937;color:#f8fafc";
            if (k === "=") b.style.background = "#3ddc84", b.style.color = "#052e16";
            b.addEventListener("click", () => {
                if (k === "C") {
                    expr = "";
                    disp.value = "0";
                } else if (k === "⌫") {
                    expr = expr.slice(0, -1);
                    disp.value = expr || "0";
                } else if (k === "=") {
                    try {
                        if (/^[0-9+\-*/().\s]+$/.test(expr)) {
                            expr = String(Function(`"use strict"; return (${expr})`)());
                            disp.value = expr;
                        }
                    } catch (_) {
                        disp.value = "خطا";
                        expr = "";
                    }
                } else {
                    expr += k;
                    disp.value = expr;
                }
            });
            keysBox.appendChild(b);
        });
    }

    function closeSimApp() {
        simActiveAppBody.innerHTML = "";
        simActiveAppView.classList.add("hidden");
        simHomeScreen.classList.remove("hidden");
    }

    // شروع اولیه
    refreshStatus();
    setInterval(refreshStatus, 8000);
})();
