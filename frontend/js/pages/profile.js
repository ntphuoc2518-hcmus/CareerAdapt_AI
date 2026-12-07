/** Hồ sơ (5.52): a header with the picture and who the learner is, then one settings panel at a time chosen from a
 *  side menu. Every form, field and request is the same as before; only the layout changed. */
import { api, avatarMarkup, closeModal, confirmDialog, esc, fmtDate, fmtDateTime, formData, getLang, openModal, refreshAvatar, register, safeUrl, setView, toast, withBusy } from "../core.js";
import { icon, tile } from "../icons.js";
import { aiMomentsEnabled, clearMutedMoments, mutedMomentCount, setAiMoments } from "../companion.js";
import { translateText } from "../translate.js";

const KIND_LABELS = { MINI_TEST: "Mini-test đến hạn", ACTIVITY_DUE: "Hoạt động sắp đến hạn hoặc quá hạn", SCHEDULE: "Lịch không còn phù hợp" };
const TABS = [
    ["account", "Thông tin", "user"],
    ["goals", "Mục tiêu", "target"],
    ["preferences", "Nhắc nhở", "bell"],
    ["password", "Bảo mật", "lock"],
    ["data", "Dữ liệu", "shield"],
];
const TAB_KEY = "profile-tab";
const savedTab = () => { try { return sessionStorage.getItem(TAB_KEY); } catch { return null; } };
const rememberTab = id => { try { sessionStorage.setItem(TAB_KEY, id); } catch { /* storage may be blocked */ } };

const heading = (name, title, text) => `<div class="pf-panel-head">${tile(name, "brand", "tile-sm")}<div><h2>${esc(title)}</h2>${text ? `<p class="sub small">${esc(text)}</p>` : ""}</div></div>`;
const setTabDirty = (id, dirty) => document.getElementById(`pf-tab-${id}`)?.classList.toggle("is-dirty", Boolean(dirty));
const heroChipsMarkup = (user, profile) => [
    profile.major ? ["book", esc(profile.major)] : null,
    ["clock", `${profile.weekly_hours_budget} giờ/tuần · ${profile.target_timeline_weeks} tuần`],
    user.created_at ? ["calendar", `Tham gia <span data-no-i18n>${fmtDate(user.created_at)}</span>`] : null,
].filter(Boolean).map(([name, text]) => `<span>${icon(name)}<span>${text}</span></span>`).join("");

function profileHero(user, profile) {
    return `<section class="pf-hero"><div class="pf-id">
            <div class="pf-avatar-wrap"><span class="avatar pf-avatar ${user.avatar_version ? "has-photo" : ""}" data-user-avatar aria-hidden="true">${avatarMarkup(user)}</span>
                <label class="pf-camera avatar-pick" title="PNG, JPG hoặc WebP, tối đa 3 MB">${icon("upload")}<span class="sr-only">${user.avatar_version ? "Đổi ảnh đại diện" : "Tải ảnh đại diện lên"}</span><input type="file" id="avatar-file" accept="image/png,image/jpeg,image/webp" hidden></label></div>
            <div class="pf-who"><span class="pf-role">${user.role === "admin" ? "Quản trị viên" : "Học viên"}${user.contributor ? '<span class="pf-tag">Đóng góp câu hỏi</span>' : ""}</span>
                <h2 class="pf-name" data-no-i18n>${esc(user.full_name)}</h2><span class="pf-email" id="pf-hero-email" data-no-i18n>${user.username ? `@${esc(user.username)} · ` : ""}${esc(user.email)}</span>
                <div class="pf-chips" id="pf-hero-chips">${heroChipsMarkup(user, profile)}</div></div></div>
        <div class="pf-hero-actions"><label class="btn btn-sm pf-ghost" for="avatar-file">${icon("upload")}<span>Đổi ảnh</span></label>
            ${user.avatar_version ? '<button class="btn btn-sm pf-ghost" type="button" data-act="avatar-remove">Xóa ảnh</button>' : ""}
            ${user.role === "admin" ? `<a class="btn btn-sm pf-ghost" href="#/admin">${icon("shield")}<span>Trang quản trị</span></a>` : ""}</div></section>`;
}

function accountPanel(user) {
    const verified = user.email_verified
        ? `<span class="badge badge-good">${icon("check")}<span>Email đã xác thực</span></span>`
        : `<span class="badge badge-muted">${icon("info")}<span>Chưa xác thực email</span></span>`;
    return `<form class="pf-form pf-account-form" data-form="account">
        <div class="pf-panel-head pf-account-head">
            <div class="pf-head-main">${tile("user", "brand", "tile-sm")}<div><h2>Thông tin cá nhân</h2></div></div>
            <div class="pf-head-badges">${verified}</div>
        </div>
        <div class="form-grid">
            <label class="field">
                <span>Họ và tên</span>
                <span class="pf-field-box"><span class="pf-field-ic" aria-hidden="true">${icon("user")}</span><input class="input" name="full_name" required minlength="2" maxlength="100" placeholder="Nhập họ và tên của bạn" value="${esc(user.full_name)}"></span>
            </label>
            <label class="field">
                <span class="pf-label-row"><span>Tên đăng nhập</span><span class="pf-uname-badge is-good" id="pf-uname-status" ${user.username ? "" : "hidden"}>${icon("check")}<span>Đang dùng</span></span></span>
                <span class="pf-field-box has-prefix"><span class="pf-field-prefix" aria-hidden="true">@</span><input class="input" id="pf-username" name="username" required minlength="4" maxlength="24" autocapitalize="off" spellcheck="false" placeholder="vd: phuoc_nguyen" value="${esc(user.username || "")}"></span>
                <small class="pf-hint" id="pf-uname-hint">4–24 ký tự: a–z, 0–9, dấu chấm (.), gạch dưới (_)</small>
            </label>
            <label class="field">
                <span class="pf-label-row"><span>Email</span><span class="pf-tag-pill is-lock">${icon("lock")}<span>Cố định</span></span></span>
                <span class="pf-field-box is-readonly"><span class="pf-field-ic" aria-hidden="true">${icon("mail")}</span><input class="input" value="${esc(user.email)}" disabled></span>
            </label>
            <label class="field">
                <span>Số điện thoại</span>
                <span class="pf-field-box"><span class="pf-field-ic" aria-hidden="true">${icon("phone")}</span><input class="input" type="tel" name="phone" maxlength="20" inputmode="tel" placeholder="vd: 0912 345 678" value="${esc(user.phone || "")}"></span>
            </label>
        </div>
        <div class="pf-account-foot">
            <span class="pf-foot-note is-dirty" id="pf-account-state" hidden>${icon("info")}<span>Chưa lưu thay đổi</span></span>
            <div class="pf-foot-btns">
                <button class="btn btn-ghost" type="button" id="pf-account-reset" hidden>${icon("refresh")}<span>Đặt lại</span></button>
                <button class="btn btn-primary" type="submit">${icon("check")}<span>Lưu</span></button>
            </div>
        </div>
    </form>`;
}

function wireAccountForm(user) {
    const form = document.querySelector("form[data-form='account']");
    if (!form) return null;
    const unameInput = document.getElementById("pf-username");
    const unameStatus = document.getElementById("pf-uname-status");
    const unameHint = document.getElementById("pf-uname-hint");
    const stateNote = document.getElementById("pf-account-state");
    const resetBtn = document.getElementById("pf-account-reset");
    const defaultHint = "4–24 ký tự: a–z, 0–9, dấu chấm (.), gạch dưới (_)";
    let saved = { full_name: user.full_name || "", username: user.username || "", phone: user.phone || "" };
    let timer = null;
    let reqSeq = 0;

    const setStatus = (tone, iconName, text) => {
        if (!unameStatus) return;
        unameStatus.hidden = false;
        unameStatus.className = `pf-uname-badge ${tone ? `is-${tone}` : ""}`.trim();
        unameStatus.innerHTML = `${iconName ? icon(iconName) : ""}<span>${esc(translateText(text))}</span>`;
    };
    const setHint = (text, isBad = false) => {
        if (!unameHint) return;
        unameHint.classList.toggle("is-bad", isBad);
        unameHint.textContent = translateText(text);
    };
    const syncDirty = () => {
        const dirty = form.elements.full_name.value.trim() !== saved.full_name.trim()
            || (form.elements.username?.value.trim() || "") !== saved.username
            || (form.elements.phone?.value.trim() || "") !== saved.phone;
        setTabDirty("account", dirty);
        if (resetBtn) resetBtn.hidden = !dirty;
        if (stateNote) stateNote.hidden = !dirty;
    };
    const validateUsername = () => {
        clearTimeout(timer);
        const val = (unameInput?.value || "").trim();
        if (!val) {
            if (unameStatus) unameStatus.hidden = true;
            setHint(defaultHint, false);
            return;
        }
        if (saved.username && val.toLowerCase() === saved.username.toLowerCase()) {
            setStatus("good", "check", "Đang dùng");
            setHint(defaultHint, false);
            return;
        }
        if (!/^[a-z][a-z0-9._]{3,23}$/i.test(val) || /[._]{2}|[._]$/.test(val)) {
            setStatus("bad", "alert", "Chưa đúng quy tắc");
            setHint(defaultHint, true);
            return;
        }
        setStatus("", "clock", "Đang kiểm tra...");
        setHint(defaultHint, false);
        const seq = ++reqSeq;
        timer = setTimeout(async () => {
            try {
                await api("/auth/username/check", { method: "POST", body: { username: val } });
                if (seq !== reqSeq) return;
                setStatus("good", "check", "Khả dụng");
                setHint(defaultHint, false);
            } catch (err) {
                if (seq !== reqSeq) return;
                setStatus("bad", "alert", "Không khả dụng");
                setHint(err?.message || defaultHint, true);
            }
        }, 260);
    };

    form.addEventListener("input", syncDirty);
    unameInput?.addEventListener("input", validateUsername);
    resetBtn?.addEventListener("click", () => {
        clearTimeout(timer);
        reqSeq += 1;
        form.elements.full_name.value = saved.full_name;
        if (form.elements.username) form.elements.username.value = saved.username;
        if (form.elements.phone) form.elements.phone.value = saved.phone;
        if (saved.username) setStatus("good", "check", "Đang dùng");
        else if (unameStatus) unameStatus.hidden = true;
        setHint(defaultHint, false);
        syncDirty();
    });

    return {
        markSaved(updated) {
            saved = { full_name: updated.full_name || "", username: updated.username || "", phone: updated.phone || "" };
            if (form.elements.username && updated.username !== undefined) form.elements.username.value = updated.username;
            if (form.elements.phone && updated.phone !== undefined) form.elements.phone.value = updated.phone;
            if (saved.username) setStatus("good", "check", "Đang dùng");
            else if (unameStatus) unameStatus.hidden = true;
            setHint(defaultHint, false);
            syncDirty();
        },
    };
}

function goalsPanel(profile) {
    const hours = Number(profile.weekly_hours_budget) || 6;
    const weeks = Number(profile.target_timeline_weeks) || 8;
    const total = Math.round(hours * weeks * 10) / 10;
    const minsPerDay = Math.round((hours * 60) / 7);
    const pace = hours < 4 ? "Nhẹ nhàng" : hours <= 10 ? "Cân bằng" : "Tăng tốc";
    return `<form class="pf-form" data-form="goals">${heading("target", "Mục tiêu học tập", "")}
        <label class="field">
            <span>Ngành học</span>
            <span class="pf-field-box"><span class="pf-field-ic" aria-hidden="true">${icon("book")}</span><input class="input" name="major" maxlength="120" placeholder="vd: Khoa học dữ liệu, Kinh tế, CNTT..." value="${esc(profile.major || "")}"></span>
        </label>
        <div class="form-grid">
            <label class="field">
                <span>Giờ học mỗi tuần</span>
                <span class="pf-field-box"><span class="pf-field-ic" aria-hidden="true">${icon("clock")}</span><input class="input" type="number" name="weekly_hours_budget" min="0.5" max="40" step="0.5" required value="${hours}"></span>
                <div class="pf-presets" role="group" aria-label="Chọn nhanh giờ học mỗi tuần">${[4, 6, 10, 15].map(v => `<button type="button" class="pf-preset ${hours === v ? "is-active" : ""}" data-hours="${v}">${v}h</button>`).join("")}</div>
            </label>
            <label class="field">
                <span>Thời hạn (tuần)</span>
                <span class="pf-field-box"><span class="pf-field-ic" aria-hidden="true">${icon("calendar")}</span><input class="input" type="number" name="target_timeline_weeks" min="1" max="52" required value="${weeks}"></span>
                <div class="pf-presets" role="group" aria-label="Chọn nhanh thời hạn">${[4, 8, 12].map(v => `<button type="button" class="pf-preset ${weeks === v ? "is-active" : ""}" data-weeks="${v}">${v} tuần</button>`).join("")}</div>
            </label>
        </div>
        <div class="pf-goal-strip" id="pf-goal-preview">${icon("sparkles")}<span>Tổng quỹ học: <strong id="pf-gp-total">${total} giờ</strong> · <strong id="pf-gp-daily">~${minsPerDay} phút/ngày</strong> · Nhịp <strong id="pf-gp-pace">${pace}</strong></span></div>
        <div class="pf-account-foot">
            <span class="pf-foot-note" id="pf-goals-state">${icon("info")}<span>Áp dụng cho lộ trình mới</span></span>
            <div class="pf-foot-btns">
                <button class="btn btn-ghost" type="button" id="pf-goals-reset" hidden>${icon("refresh")}<span>Đặt lại</span></button>
                <button class="btn btn-primary" type="submit">${icon("check")}<span>Lưu</span></button>
            </div>
        </div>
    </form>`;
}

function wireGoalsForm(profile) {
    const form = document.querySelector("form[data-form='goals']");
    if (!form) return null;
    const hoursInput = form.elements.weekly_hours_budget;
    const weeksInput = form.elements.target_timeline_weeks;
    const majorInput = form.elements.major;
    const totalEl = document.getElementById("pf-gp-total");
    const dailyEl = document.getElementById("pf-gp-daily");
    const paceEl = document.getElementById("pf-gp-pace");
    const stateNote = document.getElementById("pf-goals-state");
    const resetBtn = document.getElementById("pf-goals-reset");
    let saved = {
        major: profile.major || "",
        weekly_hours_budget: Number(profile.weekly_hours_budget) || 6,
        target_timeline_weeks: Number(profile.target_timeline_weeks) || 8,
    };

    const refreshPreview = () => {
        const h = Math.max(0, Number(hoursInput?.value) || 0);
        const w = Math.max(0, Number(weeksInput?.value) || 0);
        const total = Math.round(h * w * 10) / 10;
        const mins = Math.round((h * 60) / 7);
        const pace = h < 4 ? "Nhẹ nhàng" : h <= 10 ? "Cân bằng" : "Tăng tốc";
        if (totalEl) totalEl.textContent = translateText(`${total} giờ`);
        if (dailyEl) dailyEl.textContent = translateText(`~${mins} phút/ngày`);
        if (paceEl) paceEl.textContent = translateText(pace);
        form.querySelectorAll("[data-hours]").forEach(btn => btn.classList.toggle("is-active", Number(btn.dataset.hours) === h));
        form.querySelectorAll("[data-weeks]").forEach(btn => btn.classList.toggle("is-active", Number(btn.dataset.weeks) === w));
    };

    const syncDirty = () => {
        const dirty = (majorInput?.value.trim() || "") !== saved.major.trim()
            || Number(hoursInput?.value) !== saved.weekly_hours_budget
            || Number(weeksInput?.value) !== saved.target_timeline_weeks;
        setTabDirty("goals", dirty);
        if (resetBtn) resetBtn.hidden = !dirty;
        if (stateNote) {
            stateNote.classList.toggle("is-dirty", dirty);
            stateNote.innerHTML = dirty
                ? `${icon("info")}<span>${esc(translateText("Chưa lưu thay đổi"))}</span>`
                : `${icon("info")}<span>${esc(translateText("Áp dụng cho lộ trình mới"))}</span>`;
        }
    };

    form.addEventListener("input", () => { refreshPreview(); syncDirty(); });
    form.addEventListener("click", event => {
        const hBtn = event.target.closest("[data-hours]");
        const wBtn = event.target.closest("[data-weeks]");
        if (hBtn && hoursInput) { hoursInput.value = hBtn.dataset.hours; refreshPreview(); syncDirty(); }
        if (wBtn && weeksInput) { weeksInput.value = wBtn.dataset.weeks; refreshPreview(); syncDirty(); }
    });
    resetBtn?.addEventListener("click", () => {
        if (majorInput) majorInput.value = saved.major;
        if (hoursInput) hoursInput.value = saved.weekly_hours_budget;
        if (weeksInput) weeksInput.value = saved.target_timeline_weeks;
        refreshPreview();
        syncDirty();
    });

    refreshPreview();
    return {
        markSaved(updated) {
            saved = {
                major: updated.major || "",
                weekly_hours_budget: Number(updated.weekly_hours_budget),
                target_timeline_weeks: Number(updated.target_timeline_weeks),
            };
            refreshPreview();
            syncDirty();
        },
    };
}

function preferencesPanel(preferences) {
    const cycles = [...new Set([...preferences.preset_cycles, preferences.default_cycle_days])];
    const zones = [...new Set(["Asia/Ho_Chi_Minh", "Asia/Bangkok", "Asia/Singapore", "Asia/Tokyo", "Europe/London", "America/New_York", preferences.timezone])];
    const enabledCount = preferences.kinds.filter(kind => preferences.enabled_kinds[kind]).length;
    return `<form class="pf-form" data-form="preferences">
        <div class="pf-panel-head pf-account-head">
            <div class="pf-head-main">${tile("bell", "brand", "tile-sm")}<div><h2>Nhắc nhở</h2></div></div>
            <div class="pf-head-badges"><span class="badge badge-muted" id="pf-pref-count">Đang bật ${enabledCount}/${preferences.kinds.length}</span></div>
        </div>
        <div class="form-grid">
            <label class="field">
                <span>Chu kỳ ôn tập</span>
                <select class="select" name="default_cycle_days">${cycles.map(days => `<option value="${days}" ${days === preferences.default_cycle_days ? "selected" : ""}>${days} ngày</option>`).join("")}</select>
            </label>
            <div class="field">
                <label for="pf-tz-select">Múi giờ</label>
                <div class="pf-tz-row">
                    <select class="select" id="pf-tz-select" name="timezone">${zones.map(zone => `<option ${zone === preferences.timezone ? "selected" : ""}>${esc(zone)}</option>`).join("")}</select>
                    <button type="button" class="btn btn-secondary btn-sm" id="pf-detect-tz">${icon("clock")}<span>Theo thiết bị</span></button>
                </div>
            </div>
        </div>
        <div class="pf-toggles">${preferences.kinds.map(kind => `<label class="pf-toggle"><input type="checkbox" name="kind_${kind}" ${preferences.enabled_kinds[kind] ? "checked" : ""}><span class="pf-switch" aria-hidden="true"></span><span>${esc(KIND_LABELS[kind] || kind)}</span></label>`).join("")}</div>
        <div class="pf-account-foot">
            <span class="pf-foot-note" id="pf-pref-state">${icon("info")}<span>Chỉ nhắc trong ứng dụng</span></span>
            <div class="pf-foot-btns">
                <button class="btn btn-ghost" type="button" id="pf-pref-reset" hidden>${icon("refresh")}<span>Đặt lại</span></button>
                <button class="btn btn-primary" type="submit">${icon("check")}<span>Lưu</span></button>
            </div>
        </div>
    </form>
    <div class="pf-sub-block pf-ai-moments">
        <div class="pf-sec-title">${icon("sparkles")}<span>Trợ lý AI</span></div>
        <div class="pf-toggles"><label class="pf-toggle"><input type="checkbox" id="pf-ai-moments" ${aiMomentsEnabled() ? "checked" : ""}><span class="pf-switch" aria-hidden="true"></span><span>Hiện gợi ý của Trợ lý AI trên các trang</span></label></div>
        ${mutedMomentCount() ? `<button type="button" class="btn btn-ghost btn-sm pf-ai-unmute" id="pf-ai-unmute">${icon("refresh")}<span>Hiện lại các gợi ý đã ẩn</span><span class="badge">${mutedMomentCount()}</span></button>` : ""}
    </div>`;
}

function wirePreferencesForm(preferences) {
    const form = document.querySelector("form[data-form='preferences']");
    if (!form) return null;
    const countEl = document.getElementById("pf-pref-count");
    const stateNote = document.getElementById("pf-pref-state");
    const resetBtn = document.getElementById("pf-pref-reset");
    const tzSelect = document.getElementById("pf-tz-select");
    const detectBtn = document.getElementById("pf-detect-tz");
    let saved = {
        default_cycle_days: Number(preferences.default_cycle_days),
        timezone: preferences.timezone,
        enabled_kinds: { ...preferences.enabled_kinds },
    };

    const sync = () => {
        const enabled = preferences.kinds.filter(kind => form.elements[`kind_${kind}`]?.checked).length;
        if (countEl) countEl.textContent = translateText(`Đang bật ${enabled}/${preferences.kinds.length}`);
        const dirty = Number(form.elements.default_cycle_days?.value) !== saved.default_cycle_days
            || (form.elements.timezone?.value || "") !== saved.timezone
            || preferences.kinds.some(kind => Boolean(form.elements[`kind_${kind}`]?.checked) !== Boolean(saved.enabled_kinds[kind]));
        setTabDirty("preferences", dirty);
        if (resetBtn) resetBtn.hidden = !dirty;
        if (stateNote) {
            stateNote.classList.toggle("is-dirty", dirty);
            stateNote.innerHTML = dirty
                ? `${icon("info")}<span>${esc(translateText("Chưa lưu thay đổi"))}</span>`
                : `${icon("info")}<span>${esc(translateText("Chỉ nhắc trong ứng dụng"))}</span>`;
        }
    };

    form.addEventListener("change", sync);
    detectBtn?.addEventListener("click", () => {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        if (!zone || !tzSelect) return;
        if (![...tzSelect.options].some(opt => opt.value === zone || opt.textContent === zone)) {
            const opt = document.createElement("option");
            opt.value = zone;
            opt.textContent = zone;
            tzSelect.appendChild(opt);
        }
        tzSelect.value = zone;
        sync();
        toast("Đã chọn múi giờ theo thiết bị.", "good");
    });
    resetBtn?.addEventListener("click", () => {
        if (form.elements.default_cycle_days) form.elements.default_cycle_days.value = String(saved.default_cycle_days);
        if (tzSelect) tzSelect.value = saved.timezone;
        preferences.kinds.forEach(kind => {
            if (form.elements[`kind_${kind}`]) form.elements[`kind_${kind}`].checked = Boolean(saved.enabled_kinds[kind]);
        });
        sync();
    });

    return {
        markSaved(updated) {
            saved = {
                default_cycle_days: Number(updated.default_cycle_days),
                timezone: updated.timezone,
                enabled_kinds: { ...updated.enabled_kinds },
            };
            sync();
        },
    };
}

function passwordPanel(user) {
    const sessions = Number(user.active_sessions) || 1;
    return `<div class="pf-form">
        <div class="pf-panel-head pf-account-head">
            <div class="pf-head-main">${tile("lock", "brand", "tile-sm")}<div><h2>Bảo mật</h2></div></div>
            <div class="pf-sec-inline">
                <span>Đổi mật khẩu: <strong id="pf-pw-changed">${user.password_changed_at ? fmtDate(user.password_changed_at) : "Chưa đổi"}</strong></span>
                <span>Đăng nhập: <strong>${user.last_login_at ? fmtDateTime(user.last_login_at) : "—"}</strong></span>
            </div>
        </div>
        <form class="pf-form" data-form="password" autocomplete="off">
            <label class="field">
                <span>Mật khẩu hiện tại</span>
                <span class="pf-field-box has-eye"><span class="pf-field-ic" aria-hidden="true">${icon("lock")}</span><input class="input" type="password" name="current_password" autocomplete="current-password" placeholder="Nhập mật khẩu hiện tại" required><button type="button" class="pf-eye-btn" data-toggle-pw aria-label="Hiện mật khẩu">${icon("eye")}</button></span>
            </label>
            <div class="form-grid">
                <label class="field">
                    <span>Mật khẩu mới</span>
                    <span class="pf-field-box has-eye"><span class="pf-field-ic" aria-hidden="true">${icon("lock")}</span><input class="input" type="password" id="new-password" name="new_password" autocomplete="new-password" placeholder="Tạo mật khẩu mới" required><button type="button" class="pf-eye-btn" data-toggle-pw aria-label="Hiện mật khẩu">${icon("eye")}</button></span>
                </label>
                <label class="field">
                    <span>Nhập lại mật khẩu mới</span>
                    <span class="pf-field-box has-eye"><span class="pf-field-ic" aria-hidden="true">${icon("lock")}</span><input class="input" type="password" id="confirm-password" name="confirm_password" autocomplete="new-password" placeholder="Nhập lại mật khẩu mới" required><button type="button" class="pf-eye-btn" data-toggle-pw aria-label="Hiện mật khẩu">${icon("eye")}</button></span>
                </label>
            </div>
            <ul id="password-checklist"></ul>
            <div class="pf-actions"><button class="btn btn-primary" type="submit">${icon("lock")}<span>Đổi mật khẩu</span></button></div>
        </form>
        <div class="pf-sub-block">
            <div class="pf-session-row">
                <div><strong id="pf-session-count">${sessions} phiên đang đăng nhập</strong><span class="sub small" id="pf-session-desc">${sessions > 1 ? "Có thiết bị khác đang truy cập tài khoản này." : "Chỉ có thiết bị hiện tại."}</span></div>
                <button class="btn btn-secondary btn-sm" type="button" id="pf-revoke-btn" data-act="revoke-sessions" ${sessions <= 1 ? "disabled" : ""}>${icon("logout")}<span>Đăng xuất thiết bị khác</span></button>
            </div>
        </div>
    </div>`;
}

function wirePasswordForm(user) {
    const form = document.querySelector("form[data-form='password']");
    if (!form) return;
    form.querySelectorAll("[data-toggle-pw]").forEach(btn => {
        btn.addEventListener("click", () => {
            const input = btn.closest(".pf-field-box")?.querySelector("input");
            if (!input) return;
            const show = input.type === "password";
            input.type = show ? "text" : "password";
            btn.innerHTML = icon(show ? "eye-off" : "eye");
            btn.setAttribute("aria-label", translateText(show ? "Ẩn mật khẩu" : "Hiện mật khẩu"));
        });
    });
    const syncDirty = () => {
        const dirty = Boolean(form.elements.current_password?.value || form.elements.new_password?.value || form.elements.confirm_password?.value);
        setTabDirty("password", dirty);
    };
    form.addEventListener("input", syncDirty);
    return {
        syncSessionUI(count) {
            const total = Number(count) || 1;
            const countEl = document.getElementById("pf-session-count");
            const descEl = document.getElementById("pf-session-desc");
            const btn = document.getElementById("pf-revoke-btn");
            if (countEl) countEl.textContent = translateText(`${total} phiên đang đăng nhập`);
            if (descEl) descEl.textContent = translateText(total > 1 ? "Có thiết bị khác đang truy cập tài khoản này." : "Chỉ có thiết bị hiện tại.");
            if (btn) btn.disabled = total <= 1;
        },
        resetVisibility() {
            form.querySelectorAll("[data-toggle-pw]").forEach(btn => {
                const input = btn.closest(".pf-field-box")?.querySelector("input");
                if (input) input.type = "password";
                btn.innerHTML = icon("eye");
                btn.setAttribute("aria-label", translateText("Hiện mật khẩu"));
            });
            setTabDirty("password", false);
        },
    };
}

/** 5.90: the learner's choice to share verified skill levels by link. Off by default. */
function shareBlock(share, link = "") {
    const status = share.active
        ? `<span class="badge badge-good">${icon("check")}<span>Đang chia sẻ</span></span><span class="sub small"><span>${fmtDate(share.created_at)}</span> · <span>${share.show_full_name ? "hiện họ tên đầy đủ" : "chỉ hiện tên gọi"}</span></span>`
        : `<span class="badge badge-muted">Đang tắt</span>`;
    const fresh = link ? `<div class="pf-share-link"><input class="input" readonly value="${esc(link)}" aria-label="Link chia sẻ" data-no-i18n><button class="btn btn-secondary btn-sm" type="button" data-act="share-copy">${icon("link")}<span>Sao chép</span></button><a class="btn btn-ghost btn-sm" href="${esc(safeUrl(link))}" target="_blank" rel="noopener noreferrer">${icon("route")}<span>Xem</span></a></div>
        <p class="sub small">Link chỉ hiện một lần; lưu lại trước khi rời trang.</p>` : "";
    return `<div class="pf-share" id="pf-share">
        <div class="pf-sec-head-row">
            <div class="pf-share-head">${tile("link", "brand", "tile-sm")}<div><strong>Hồ sơ năng lực công khai</strong><span class="sub small">Chia sẻ kỹ năng đã xác thực qua link (ẩn email và điểm).</span></div></div>
            <div class="pf-share-state">${status}</div>
        </div>
        ${fresh}
        <div class="pf-share-controls">
            <label class="check"><input type="checkbox" data-share-full ${share.show_full_name ? "checked" : ""}><span>Hiện họ tên đầy đủ</span></label>
            <div class="row"><button class="btn btn-primary btn-sm" type="button" data-act="share-on">${icon("link")}<span>${share.active ? "Tạo link mới" : "Bật chia sẻ"}</span></button>
                ${share.active ? `<button class="btn btn-ghost btn-sm" type="button" data-act="share-off">Tắt</button>` : ""}</div>
        </div>
    </div>`;
}

function dataPanel(share, user) {
    const isAdmin = user?.role !== "student";
    return `<div class="pf-form">${heading("shield", "Dữ liệu cá nhân", "")}
        ${shareBlock(share)}
        <div class="pf-data-row"><div>${tile("file", "brand", "tile-sm")}<div><strong>Tải dữ liệu</strong><span class="sub small">Tải dữ liệu cá nhân (JSON)</span></div></div><button class="btn btn-secondary" type="button" data-act="export">${icon("file")}<span>Tải về</span></button></div>
        <div class="pf-data-row is-danger"><div>${tile("alert", "bad", "tile-sm")}<div><strong>Xóa dữ liệu học tập</strong><span class="sub small">Xóa tiến độ, bài làm, lộ trình (giữ tài khoản)</span></div></div><button class="btn btn-danger" type="button" data-act="erase">Xóa dữ liệu</button></div>
        <div class="pf-data-row is-danger"><div>${tile("alert", "bad", "tile-sm")}<div><strong>Xóa tài khoản</strong><span class="sub small">${isAdmin ? "Tài khoản quản trị không tự xóa tại đây" : "Xóa vĩnh viễn tài khoản và toàn bộ dữ liệu"}</span></div></div><button class="btn btn-danger" type="button" data-act="delete-account" ${isAdmin ? "disabled" : ""}>Xóa tài khoản</button></div>
    </div>`;
}

function openDeleteAccountModal(user) {
    openModal(`<form class="pf-del-modal" id="pf-del-form">
        <div class="jr-modal-head">${tile("alert", "bad")}<div><h2>Xóa tài khoản?</h2><p class="sub small">Hành động này xóa toàn bộ dữ liệu và không thể khôi phục.</p></div>
            <button class="icon-btn jr-modal-close" type="button" data-close-modal aria-label="Đóng"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
        <div class="jr-modal-body pf-del-body">
            <div class="pf-del-email-box"><span>Email:</span><strong data-no-i18n>${esc(user.email)}</strong></div>
            <label class="field"><span>Nhập lại email để xác nhận</span>
                <input class="input" id="pf-del-confirm-input" autocomplete="off" spellcheck="false" placeholder="${esc(user.email)}" required>
            </label>
            <div class="pf-del-actions">
                <button class="btn btn-ghost" type="button" data-close-modal>Hủy</button>
                <button class="btn btn-danger" type="submit" id="pf-del-submit" disabled>${icon("alert")}<span>Xóa tài khoản</span></button>
            </div>
        </div>
    </form>`);
    const form = document.getElementById("pf-del-form");
    const input = document.getElementById("pf-del-confirm-input");
    const submitBtn = document.getElementById("pf-del-submit");
    const targetEmail = (user.email || "").trim().toLowerCase();
    input?.addEventListener("input", () => {
        if (submitBtn) submitBtn.disabled = input.value.trim().toLowerCase() !== targetEmail;
    });
    form?.addEventListener("submit", async event => {
        event.preventDefault();
        if ((input?.value.trim().toLowerCase() || "") !== targetEmail) return;
        await withBusy(submitBtn, async () => {
            await api("/auth/me", { method: "DELETE", body: { confirm_email: input.value.trim() } });
            closeModal();
            window.location.replace("/login");
        });
    });
}

function openTab(id) {
    document.querySelectorAll(".pf-tab").forEach(button => {
        const open = button.dataset.tab === id;
        button.classList.toggle("is-active", open);
        button.setAttribute("aria-selected", String(open));
        button.tabIndex = open ? 0 : -1;
    });
    document.querySelectorAll(".pf-panel").forEach(panel => { panel.hidden = panel.dataset.tab !== id; });
    rememberTab(id);
}

export async function renderProfile() {
    const [me, profile, preferences, share] = await Promise.all([api("/auth/me"), api("/me/profile"), api("/me/reminder-preferences"), api("/me/public-profile").catch(() => ({ active: false }))]);
    const user = me.user;
    const panels = { account: accountPanel(user), goals: goalsPanel(profile), preferences: preferencesPanel(preferences), password: passwordPanel(user), data: dataPanel(share, user) };
    const first = TABS.some(([id]) => id === savedTab()) ? savedTab() : "account";
    setView(`<div class="stack pf">${profileHero(user, profile)}
        <div class="pf-layout"><nav class="card pf-nav" role="tablist" aria-label="Cài đặt hồ sơ">${TABS.map(([id, label, name]) => `<button type="button" class="pf-tab" role="tab" id="pf-tab-${id}" data-tab="${id}" aria-controls="pf-panel-${id}" aria-selected="false">${icon(name)}<span>${label}</span><span class="pf-tab-dot" aria-hidden="true"></span></button>`).join("")}</nav>
            <div class="pf-panels">${TABS.map(([id]) => `<section class="card pf-panel" role="tabpanel" id="pf-panel-${id}" data-tab="${id}" aria-labelledby="pf-tab-${id}" hidden>${panels[id]}</section>`).join("")}</div></div></div>`);
    openTab(first);
    const nav = document.querySelector(".pf-nav");
    nav.addEventListener("click", event => { const tab = event.target.closest(".pf-tab"); if (tab) openTab(tab.dataset.tab); });
    nav.addEventListener("keydown", event => {
        if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
        const tabs = [...nav.querySelectorAll(".pf-tab")];
        const index = tabs.indexOf(document.activeElement);
        if (index < 0) return;
        event.preventDefault();
        const next = tabs[(index + (event.key === "ArrowDown" || event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
        openTab(next.dataset.tab);
        next.focus();
    });
    // 5.62: a choice kept in this browser, so it has its own listener (not data-act).
    document.getElementById("pf-ai-moments")?.addEventListener("change", event => {
        setAiMoments(event.target.checked);
        toast(event.target.checked ? "Đã bật gợi ý của Trợ lý AI." : "Đã tắt gợi ý của Trợ lý AI.", "good");
    });
    // 5.65: suggestions hidden one by one come back together.
    document.getElementById("pf-ai-unmute")?.addEventListener("click", event => {
        clearMutedMoments();
        event.currentTarget.remove();
        toast("Đã hiện lại các gợi ý đã ẩn.", "good");
    });
    document.getElementById("avatar-file").addEventListener("change", async event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (!file) return;
        if (file.size > 3 * 1024 * 1024) { toast("Ảnh lớn hơn 3 MB. Hãy chọn ảnh nhỏ hơn.", "bad"); return; }
        const picker = event.target.closest(".avatar-pick");
        await withBusy(picker, async () => {
            const form = new FormData();
            form.append("file", file);
            const result = await api("/auth/me/avatar", { method: "PUT", form });
            refreshAvatar(result.user);
            toast("Đã cập nhật ảnh đại diện.", "good");
            renderProfile();
        });
    });
    const accountCtrl = wireAccountForm(user);
    const goalsCtrl = wireGoalsForm(profile);
    const prefCtrl = wirePreferencesForm(preferences);
    const pwCtrl = wirePasswordForm(user);
    const checklist = window.attachPasswordChecklist?.(document.getElementById("password-checklist"), document.getElementById("new-password"), document.getElementById("confirm-password"), null,
        { keepVisible: true, context: () => ({ email: user.email, fullName: user.full_name }) });
    const redrawShare = (state, link = "") => { document.getElementById("pf-share").outerHTML = shareBlock(state, link); };
    register({
        actions: {
            "share-on": async element => {
                const full = document.querySelector("[data-share-full]")?.checked || false;
                const current = await api("/me/public-profile");
                if (current.active && !(await confirmDialog("Tạo link mới?", "Link đang dùng sẽ ngừng hoạt động. Người đã có link cũ sẽ không xem được nữa.", { confirmLabel: "Tạo link mới" }))) return;
                await withBusy(element, async () => {
                    const result = await api("/me/public-profile", { method: "POST", body: { show_full_name: full } });
                    redrawShare(result, `${window.location.origin}${result.path}`);
                    toast("Đã tạo link chia sẻ.", "good");
                });
            },
            "share-off": async element => {
                if (!(await confirmDialog("Tắt chia sẻ hồ sơ?", "Link hiện tại sẽ ngừng hoạt động ngay.", { confirmLabel: "Tắt chia sẻ", danger: true }))) return;
                await withBusy(element, async () => { redrawShare(await api("/me/public-profile", { method: "DELETE" })); toast("Đã tắt chia sẻ.", "good"); });
            },
            "share-copy": async () => {
                const value = document.querySelector(".pf-share-link input")?.value || "";
                try { await navigator.clipboard.writeText(value); toast("Đã sao chép link.", "good"); } catch { document.querySelector(".pf-share-link input")?.select(); }
            },
            export: element => withBusy(element, async () => {
                const data = await api("/me/export");
                const link = document.createElement("a");
                link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
                link.download = "careeradapt-du-lieu-ca-nhan.json";
                link.click();
                URL.revokeObjectURL(link.href);
            }),
            "avatar-remove": async element => {
                if (!(await confirmDialog("Xóa ảnh đại diện?", "Tài khoản sẽ hiển thị chữ cái đầu của tên thay cho ảnh.", { confirmLabel: "Xóa ảnh", danger: true }))) return;
                await withBusy(element, async () => {
                    const result = await api("/auth/me/avatar", { method: "DELETE" });
                    refreshAvatar(result.user);
                    toast("Đã xóa ảnh đại diện.", "good");
                    renderProfile();
                });
            },
            "revoke-sessions": async element => {
                if (!(await confirmDialog("Đăng xuất các thiết bị khác?", "Mọi phiên đăng nhập trên trình duyệt hoặc thiết bị khác sẽ bị kết thúc ngay. Phiên hiện tại vẫn giữ nguyên.", { confirmLabel: "Đăng xuất các thiết bị khác" }))) return;
                await withBusy(element, async () => {
                    const res = await api("/auth/sessions/revoke-others", { method: "POST" });
                    user.active_sessions = res.active_sessions;
                    pwCtrl?.syncSessionUI(res.active_sessions);
                    toast(res.revoked > 0 ? "Đã đăng xuất khỏi các thiết bị khác." : "Không còn phiên đăng nhập nào khác.", "good");
                });
            },
            "delete-account": () => openDeleteAccountModal(user),
            erase: async element => {
                if (await confirmDialog("Xóa toàn bộ dữ liệu học tập?", "Hồ sơ, quy trình Career Adapt kể cả bản lưu trữ, bài nộp, kết quả, lộ trình và lịch nhắc sẽ bị xóa vĩnh viễn. Tài khoản đăng nhập vẫn còn.", { confirmLabel: "Xóa vĩnh viễn", danger: true })) {
                    await withBusy(element, async () => { const result = await api("/me/data", { method: "DELETE" }); toast(result.message); renderProfile(); });
                }
            },
        },
        forms: {
            account: async form => {
                const values = formData(form);
                const result = await api("/auth/me", { method: "PATCH", body: { full_name: values.full_name, phone: values.phone, username: values.username || "", preferred_language: getLang() } });
                Object.assign(user, result.user);
                document.getElementById("user-name").textContent = result.user.full_name;
                document.querySelector(".pf-name").textContent = result.user.full_name;
                const heroEmail = document.getElementById("pf-hero-email");
                if (heroEmail) heroEmail.textContent = `${result.user.username ? `@${result.user.username} · ` : ""}${result.user.email}`;
                refreshAvatar(result.user);
                accountCtrl?.markSaved(result.user);
                toast("Đã lưu thông tin.", "good");
            },
            goals: async form => {
                const values = formData(form);
                const updated = {
                    major: values.major,
                    weekly_hours_budget: Number(values.weekly_hours_budget),
                    target_timeline_weeks: Number(values.target_timeline_weeks),
                };
                await api("/me/profile", { method: "PUT", body: { ...profile, ...updated, target_career_version: "v4.0" } });
                Object.assign(profile, updated);
                const chipsEl = document.getElementById("pf-hero-chips");
                if (chipsEl) chipsEl.innerHTML = heroChipsMarkup(user, profile);
                goalsCtrl?.markSaved(updated);
                toast("Đã lưu mục tiêu học tập.", "good");
            },
            preferences: async form => {
                const values = formData(form);
                const updated = {
                    timezone: values.timezone,
                    default_cycle_days: Number(values.default_cycle_days),
                    enabled_kinds: Object.fromEntries(preferences.kinds.map(kind => [kind, Boolean(values[`kind_${kind}`])])),
                };
                await api("/me/reminder-preferences", { method: "PUT", body: updated });
                Object.assign(preferences, updated);
                prefCtrl?.markSaved(updated);
                toast("Đã lưu thiết lập nhắc nhở.", "good");
            },
            password: async form => {
                if (checklist && !checklist.isValid()) { toast("Mật khẩu mới chưa đáp ứng yêu cầu.", "bad"); return; }
                await api("/auth/password/change", { method: "POST", body: formData(form) });
                toast("Đã đổi mật khẩu.", "good");
                form.reset();
                pwCtrl?.resetVisibility();
                checklist?.render();
                const changedEl = document.getElementById("pf-pw-changed");
                if (changedEl) changedEl.textContent = fmtDate(new Date().toISOString());
                user.active_sessions = 1;
                pwCtrl?.syncSessionUI(1);
            },
        },
    });
}
