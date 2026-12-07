(() => {
    const messageBox = document.getElementById("login-message");
    const forms = {
        login: document.getElementById("login-form"),
        register: document.getElementById("register-form"),
        gmail: document.getElementById("gmail-form"),
        forgot: document.getElementById("forgot-form"),
        reset: document.getElementById("reset-form")
    };
    const loginTab = document.getElementById("tab-login");
    const registerTab = document.getElementById("tab-register");
    const HEADINGS = {
        login: ["login.titleLogin", "login.subtitleLogin"],
        register: ["login.titleRegister", "login.subtitleRegister"],
        gmail: ["login.titleGmail", ""],
        forgot: ["login.titleForgot", "login.subtitleForgot"],
        reset: ["login.titleReset", "login.subtitleReset"]
    };
    let csrfToken = "";
    let mode = "login";
    let resetToken = "";
    let unverifiedEmail = "";
    const resendRow = document.getElementById("resend-row");
    const showResend = email => { unverifiedEmail = email || ""; resendRow.hidden = !unverifiedEmail; };
    // Keep the last message as a translation key so it follows a language switch.
    let lastMessage = null;

    const showMessage = (key, vars, isError = false, raw = null) => {
        lastMessage = key || raw ? { key, vars, isError, raw } : null;
        const text = raw || (key ? i18n.t(key, vars) : "");
        messageBox.textContent = text;
        messageBox.hidden = !text;
        messageBox.classList.toggle("is-error", isError);
        messageBox.classList.toggle("is-success", !isError && Boolean(text));
        if (text) {
            messageBox.classList.remove("is-flash");
            void messageBox.offsetWidth;
            messageBox.classList.add("is-flash");
        }
    };

    async function refreshCsrfToken() {
        const response = await fetch("/api/v1/auth/csrf", { credentials: "same-origin", cache: "no-store" });
        if (!response.ok) throw new Error(i18n.t("login.csrfInit"));
        csrfToken = (await response.json()).csrf_token;
    }

    function renderHeading() {
        const [title, subtitle] = HEADINGS[mode];
        document.getElementById("form-title").textContent = i18n.t(title);
        const sub = document.getElementById("form-subtitle");
        sub.textContent = subtitle ? i18n.t(subtitle) : "";
        sub.hidden = !subtitle;
        document.title = i18n.t("login.pageTitle");
    }

    document.body.dataset.authMode = mode;

    function switchMode(next, { keepMessage = false } = {}) {
        mode = next;
        document.body.dataset.authMode = next;
        Object.entries(forms).forEach(([name, form]) => { form.hidden = name !== next; });
        const tabbed = next === "login" || next === "register";
        document.getElementById("login-tabs").hidden = !tabbed;
        loginTab.classList.toggle("is-active", next === "login");
        registerTab.classList.toggle("is-active", next === "register");
        loginTab.setAttribute("aria-selected", String(next === "login"));
        registerTab.setAttribute("aria-selected", String(next === "register"));
        renderHeading();
        if (!keepMessage) showMessage(null);
        forms[next].querySelector("input")?.focus();
    }

    async function post(endpoint, payload) {
        if (!csrfToken) await refreshCsrfToken();
        const response = await fetch(`/api/v1/auth/${endpoint}`, {
            method: "POST",
            credentials: "same-origin",
            cache: "no-store",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
            body: JSON.stringify({ ...payload, ...(["register", "password/forgot", "password/forgot/send-code", "email/resend", "gmail/send-code", "gmail/verify-code"].includes(endpoint) ? { preferred_language: i18n.getLang() } : {}) })
        });
        const data = await response.json().catch(() => ({}));
        if (response.status === 403) csrfToken = "";
        return { ok: response.ok, data };
    }

    async function withBusy(form, action, explicitButton = null) {
        const button = explicitButton || form.querySelector("button[type=submit]");
        const label = button.querySelector("span:first-child");
        button.disabled = true;
        button.classList.add("is-loading");
        label.textContent = i18n.t("login.processing");
        showMessage(null);
        try {
            await action();
        } catch (error) {
            showMessage("login.network", null, true);
        } finally {
            button.classList.remove("is-loading");
            label.textContent = i18n.t(label.dataset.i18n);
            button.disabled = form.dataset.requiresValid === "true" && !form._checklist?.isValid();
        }
    }

    function showServerError(data) {
        const code = data?.error?.code;
        if (code) showMessage(`error.${code}`, null, true);
        else showMessage(null, null, true, i18n.errorMessage(data));
    }

    // --- Mode switching ---------------------------------------------------
    loginTab.addEventListener("click", () => switchMode("login"));
    registerTab.addEventListener("click", () => switchMode("register"));
    document.getElementById("forgot-link").addEventListener("click", () => {
        const typed = document.getElementById("login-email").value.trim();
        openForgotMode(typed.includes("@") ? typed : "");
    });
    document.querySelectorAll("[data-back-to-login]").forEach(button => button.addEventListener("click", () => switchMode("login")));

    // --- Gmail OTP sign-in ------------------------------------------------
    const gmailStepEmail = document.getElementById("gmail-step-email");
    const gmailStepCode = document.getElementById("gmail-step-code");
    const gmailEmailInput = document.getElementById("gmail-email");
    const gmailCodeInput = document.getElementById("gmail-code");
    const gmailOtpBoxes = Array.from(document.querySelectorAll("#gmail-otp-grid .otp-box"));
    const gmailPillEmail = document.querySelector('[data-gmail-pill="email"]');
    const gmailPillCode = document.querySelector('[data-gmail-pill="code"]');
    const gmailNameInput = document.getElementById("gmail-name");
    const gmailTermsInput = document.getElementById("gmail-terms");
    const gmailNewFields = document.getElementById("gmail-new-fields");
    const gmailTargetLabel = document.getElementById("gmail-target-email");
    const gmailSendBtn = document.getElementById("gmail-send-btn");
    const gmailVerifyBtn = document.getElementById("gmail-verify-btn");
    const gmailResendBtn = document.getElementById("gmail-resend");
    const gmailCountdownEl = document.getElementById("gmail-countdown");
    let gmailStep = "email";
    let gmailTarget = "";
    let gmailIsNew = false;
    let gmailTimer = 0;
    let gmailWaitLeft = 0;

    function stopGmailCountdown() {
        if (gmailTimer) { clearInterval(gmailTimer); gmailTimer = 0; }
        gmailWaitLeft = 0;
        if (gmailResendBtn) gmailResendBtn.disabled = false;
        if (gmailCountdownEl) gmailCountdownEl.textContent = "";
    }

    function startGmailCountdown(seconds) {
        stopGmailCountdown();
        gmailWaitLeft = Math.max(0, Number(seconds) || 0);
        if (!gmailWaitLeft) return;
        const render = () => {
            if (gmailWaitLeft <= 0) return stopGmailCountdown();
            gmailResendBtn.disabled = true;
            gmailCountdownEl.textContent = `(${gmailWaitLeft}s)`;
        };
        render();
        gmailTimer = setInterval(() => {
            gmailWaitLeft -= 1;
            render();
        }, 1000);
    }

    function syncOtpValue(allowAutoSubmit = false) {
        const code = gmailOtpBoxes.map(b => b.value).join("");
        gmailCodeInput.value = code;
        gmailOtpBoxes.forEach(b => b.classList.toggle("is-filled", Boolean(b.value)));
        if (allowAutoSubmit && code.length === 6 && gmailStep === "code" && !gmailIsNew && !gmailVerifyBtn.disabled) {
            forms.gmail.requestSubmit();
        }
        return code;
    }

    let bouncePollTimers = [];
    function cancelBouncePolls() {
        bouncePollTimers.forEach(t => clearTimeout(t));
        bouncePollTimers = [];
    }

    function watchDeliveryStatus(email, onBounce) {
        cancelBouncePolls();
        [2200, 4600].forEach(delay => {
            bouncePollTimers.push(setTimeout(async () => {
                try {
                    const res = await fetch(`/api/v1/auth/gmail/delivery-status?email=${encodeURIComponent(email)}`, {
                        credentials: "same-origin",
                        cache: "no-store"
                    });
                    if (!res.ok) {
                        const data = await res.json().catch(() => ({}));
                        if (data?.error?.code === "GMAIL_NOT_FOUND") {
                            cancelBouncePolls();
                            onBounce(data);
                        }
                    }
                } catch { /* ignore transient poll errors */ }
            }, delay));
        });
    }

    function clearOtpBoxes() {
        gmailOtpBoxes.forEach(b => { b.value = ""; b.classList.remove("is-filled"); });
        gmailCodeInput.value = "";
    }

    function setGmailStep(step) {
        gmailStep = step;
        gmailStepEmail.hidden = step !== "email";
        gmailStepCode.hidden = step !== "code";
        gmailPillEmail?.classList.toggle("is-active", step === "email");
        gmailPillEmail?.classList.toggle("is-done", step === "code");
        gmailPillCode?.classList.toggle("is-active", step === "code");
        if (step === "email") {
            cancelBouncePolls();
            stopGmailCountdown();
            clearOtpBoxes();
            gmailEmailInput.focus();
        } else {
            gmailTargetLabel.textContent = gmailTarget;
            gmailNewFields.hidden = !gmailIsNew;
            (gmailOtpBoxes[0] || gmailCodeInput).focus();
        }
    }

    function openGmailMode(prefillEmail = "", prefillName = "") {
        gmailTarget = "";
        gmailIsNew = false;
        if (prefillEmail) gmailEmailInput.value = prefillEmail.trim();
        if (prefillName && gmailNameInput) gmailNameInput.value = prefillName.trim();
        if (gmailTermsInput) gmailTermsInput.checked = false;
        setGmailStep("email");
        switchMode("gmail");
    }

    document.getElementById("open-gmail-login")?.addEventListener("click", () => {
        const typed = document.getElementById("login-email").value.trim();
        openGmailMode(typed.includes("@") ? typed : "");
    });
    document.getElementById("open-gmail-register")?.addEventListener("click", () => {
        openGmailMode(document.getElementById("register-email").value, document.getElementById("register-name").value);
    });
    document.getElementById("gmail-change-email")?.addEventListener("click", () => {
        showMessage(null);
        setGmailStep("email");
    });
    gmailOtpBoxes.forEach((box, idx) => {
        box.addEventListener("input", () => {
            const digits = box.value.replace(/\D/g, "");
            if (digits.length > 1) {
                digits.slice(0, gmailOtpBoxes.length - idx).split("").forEach((ch, off) => {
                    gmailOtpBoxes[idx + off].value = ch;
                });
                const next = Math.min(gmailOtpBoxes.length - 1, idx + digits.length);
                gmailOtpBoxes[next].focus();
            } else {
                box.value = digits.slice(0, 1);
                if (box.value && idx < gmailOtpBoxes.length - 1) gmailOtpBoxes[idx + 1].focus();
            }
            syncOtpValue(true);
        });
        box.addEventListener("keydown", event => {
            if (event.key === "Backspace" && !box.value && idx > 0) {
                gmailOtpBoxes[idx - 1].value = "";
                gmailOtpBoxes[idx - 1].focus();
                syncOtpValue(false);
            } else if (event.key === "ArrowLeft" && idx > 0) {
                event.preventDefault();
                gmailOtpBoxes[idx - 1].focus();
            } else if (event.key === "ArrowRight" && idx < gmailOtpBoxes.length - 1) {
                event.preventDefault();
                gmailOtpBoxes[idx + 1].focus();
            }
        });
        box.addEventListener("paste", event => {
            const pasted = (event.clipboardData || window.clipboardData)?.getData("text")?.replace(/\D/g, "") || "";
            if (!pasted) return;
            event.preventDefault();
            pasted.slice(0, gmailOtpBoxes.length).split("").forEach((ch, i) => { gmailOtpBoxes[i].value = ch; });
            gmailOtpBoxes[Math.min(gmailOtpBoxes.length - 1, pasted.length)].focus();
            syncOtpValue(true);
        });
    });
    function flashResendState(button, state) {
        if (!button) return;
        button.classList.toggle("is-sending", state === "sending");
        button.classList.toggle("is-resent", state === "resent");
        if (state === "sending") button.textContent = i18n.t("login.gmailResending");
        else if (state === "resent") {
            button.textContent = i18n.t("login.gmailResentBadge");
            setTimeout(() => {
                button.classList.remove("is-resent");
                if (!button.classList.contains("is-sending")) button.textContent = i18n.t(button.dataset.i18n || "login.gmailResend");
            }, 1800);
        } else {
            button.textContent = i18n.t(button.dataset.i18n || "login.gmailResend");
        }
    }

    gmailResendBtn?.addEventListener("click", () => {
        if (!gmailTarget || gmailResendBtn.disabled) return;
        gmailResendBtn.disabled = true;
        flashResendState(gmailResendBtn, "sending");
        clearOtpBoxes();
        post("gmail/send-code", { email: gmailTarget })
            .then(result => {
                if (!result.ok) {
                    flashResendState(gmailResendBtn, "idle");
                    showServerError(result.data);
                    const wait = result.data?.error?.details?.wait_seconds;
                    if (wait) startGmailCountdown(wait);
                    else gmailResendBtn.disabled = false;
                    return;
                }
                flashResendState(gmailResendBtn, "resent");
                showMessage("login.gmailCodeResent", { email: gmailTarget });
                startGmailCountdown(result.data.resend_cooldown_seconds || 15);
                watchDeliveryStatus(gmailTarget, data => {
                    setGmailStep("email");
                    showServerError(data);
                });
                (gmailOtpBoxes[0] || gmailCodeInput)?.focus();
            })
            .catch(() => {
                flashResendState(gmailResendBtn, "idle");
                showMessage("login.network", null, true);
                gmailResendBtn.disabled = false;
            });
    });

    forms.gmail?.addEventListener("submit", event => {
        event.preventDefault();
        if (gmailStep === "email") {
            const email = gmailEmailInput.value.trim().toLowerCase();
            if (!/^[^\s@]+@(gmail|googlemail)\.com$/.test(email)) {
                return showMessage("error.INVALID_GMAIL", null, true);
            }
            withBusy(forms.gmail, async () => {
                const result = await post("gmail/send-code", { email });
                if (!result.ok) {
                    const wait = result.data?.error?.details?.wait_seconds;
                    if (result.data?.error?.code === "GMAIL_OTP_COOLDOWN" && wait) {
                        gmailTarget = email;
                        setGmailStep("code");
                        startGmailCountdown(wait);
                        showMessage("login.gmailCodeSent", { email });
                        return;
                    }
                    showServerError(result.data);
                    if (wait) startGmailCountdown(wait);
                    return;
                }
                gmailTarget = result.data.email || email;
                gmailIsNew = Boolean(result.data.is_new_account);
                setGmailStep("code");
                startGmailCountdown(result.data.resend_cooldown_seconds || 15);
                showMessage("login.gmailCodeSent", { email: gmailTarget });
                watchDeliveryStatus(gmailTarget, data => {
                    setGmailStep("email");
                    showServerError(data);
                });
            }, gmailSendBtn);
            return;
        }
        const code = gmailCodeInput.value.replace(/\D/g, "");
        if (!/^\d{6}$/.test(code)) {
            return showMessage("error.GMAIL_OTP_INVALID", null, true);
        }
        if (gmailIsNew && !gmailTermsInput.checked) {
            return showMessage("login.termsRequired", null, true);
        }
        withBusy(forms.gmail, async () => {
            const result = await post("gmail/verify-code", {
                email: gmailTarget,
                code,
                full_name: gmailIsNew ? gmailNameInput.value.trim() : undefined,
                accept_terms: gmailIsNew ? gmailTermsInput.checked : false
            });
            if (!result.ok) return showServerError(result.data);
            const saved = result.data?.user?.preferred_language;
            if (saved && !i18n.hasStoredChoice()) i18n.setLang(saved, { silent: true });
            window.location.replace("/app" + returnHash());
        }, gmailVerifyBtn);
    });

    // --- Checklists -------------------------------------------------------
    [["register", "register-password", "register-confirm", "register-checklist"],
     ["reset", "reset-password", "reset-confirm", "reset-checklist"]].forEach(([name, pw, confirm, list]) => {
        const form = forms[name];
        const submit = form.querySelector("button[type=submit]");
        form.dataset.requiresValid = "true";
        // Registration knows the email and name being typed; a reset does not, so the server checks those.
        const email = name === "register" ? document.getElementById("register-email") : null;
        const fullName = name === "register" ? document.getElementById("register-name") : null;
        form._checklist = attachPasswordChecklist(
            document.getElementById(list), document.getElementById(pw), document.getElementById(confirm),
            valid => { if (!submit.classList.contains("is-loading")) submit.disabled = !valid; },
            email ? { context: () => ({ email: email.value, fullName: fullName.value }), watch: [email, fullName] } : {}
        );
    });

    // --- Where to go after signing in ------------------------------------------
    // The page a learner was on when the session ended (saved by the app), or the page of a link opened while
    // signed out (/app#/... is redirected here with its fragment). Only in-app routes are accepted (audit 2026-11-18).
    const RETURN_HASH = /^#\/[A-Za-z0-9_\-/]{0,200}$/;
    const linkedHash = RETURN_HASH.test(window.location.hash) ? window.location.hash : "";
    function returnHash() {
        let saved = "";
        try { saved = sessionStorage.getItem("ca-return-to") || ""; sessionStorage.removeItem("ca-return-to"); } catch { /* storage may be blocked */ }
        const target = linkedHash || saved;
        return RETURN_HASH.test(target) ? target : "";
    }

    // --- Submissions --------------------------------------------------------
    forms.login.addEventListener("submit", event => {
        event.preventDefault();
        const data = new FormData(forms.login);
        const username = String(data.get("username") || "").trim();
        if (username.includes("@")) {
            return showMessage("error.USERNAME_ONLY_LOGIN", null, true);
        }
        if (!forms.login.reportValidity()) return;
        withBusy(forms.login, async () => {
            const result = await post("login", { username, password: String(data.get("password")) });
            if (!result.ok) {
                showServerError(result.data);
                // 5.87: the password was right but the address is not confirmed yet; offer to send the link again.
                const targetMail = result.data?.error?.details?.email || "";
                return showResend(result.data?.error?.code === "EMAIL_NOT_VERIFIED" ? targetMail : "");
            }
            // Apply the account's saved language only if this browser has not chosen one.
            const saved = result.data?.user?.preferred_language;
            if (saved && !i18n.hasStoredChoice()) i18n.setLang(saved, { silent: true });
            window.location.replace("/app" + returnHash());
        });
    });

    // --- Username rules & instant availability check -----------------------
    const RESERVED_USERNAMES = new Set([
        "admin", "administrator", "quantri", "quan_tri", "root", "system", "sysadmin",
        "support", "hotro", "ho_tro", "help", "moderator", "mod", "staff", "official",
        "careeradapt", "career_adapt", "careeradapt.ai", "security", "api", "auth",
        "login", "register", "logout", "profile", "null", "undefined", "me", "bot"
    ]);
    const registerNameInput = document.getElementById("register-name");
    const registerUsernameInput = document.getElementById("register-username");
    const registerUsernameWrap = registerUsernameInput?.closest(".login-input-wrap");
    const registerUsernameStatus = document.getElementById("register-username-status");
    const registerUsernameList = document.getElementById("register-username-checklist");
    const registerPwInput = document.getElementById("register-password");
    const registerConfirmInput = document.getElementById("register-confirm");
    const registerChecklistEl = document.getElementById("register-checklist");
    const CHECK_ICON = '<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4 6.5 11.6 12.8 4.8"/></svg>';
    let usernameCheckSeq = 0;
    let usernameManuallyEdited = false;

    function slugifySuggestedUsername(name) {
        const ascii = (name || "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .replace(/[đĐ]/g, "d")
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "_")
            .replace(/^_+|_+$/g, "")
            .replace(/_+/g, "_");
        if (!ascii || !/^[a-z]/.test(ascii)) return "";
        const clipped = ascii.slice(0, 24).replace(/_+$/g, "");
        return clipped.length >= 4 && !RESERVED_USERNAMES.has(clipped) ? clipped : "";
    }

    registerNameInput?.addEventListener("input", () => {
        if (usernameManuallyEdited || !registerUsernameInput) return;
        const suggested = slugifySuggestedUsername(registerNameInput.value);
        registerUsernameInput.value = suggested;
        setRegisterUsernameState("idle", "");
    });

    function syncRegisterChecklistVisibility() {
        if (!registerChecklistEl) return;
        const active = document.activeElement === registerPwInput || document.activeElement === registerConfirmInput;
        const hasText = Boolean(registerPwInput?.value || registerConfirmInput?.value);
        registerChecklistEl.classList.toggle("is-idle", !active && !hasText);
    }
    [registerPwInput, registerConfirmInput].forEach(el => {
        el?.addEventListener("focus", syncRegisterChecklistVisibility);
        el?.addEventListener("input", syncRegisterChecklistVisibility);
        el?.addEventListener("blur", syncRegisterChecklistVisibility);
    });

    function evaluateUsernameRules(raw) {
        const val = (raw || "").trim();
        const hasVal = val.length > 0;
        return [
            ["un.length", val.length >= 4 && val.length <= 24],
            ["un.startEnd", hasVal && /^[A-Za-z]/.test(val) && /[A-Za-z0-9]$/.test(val)],
            ["un.chars", hasVal && /^[A-Za-z0-9._]+$/.test(val)],
            ["un.clean", hasVal && !/[._]{2}/.test(val) && !RESERVED_USERNAMES.has(val.toLowerCase())]
        ];
    }

    function isUsernamePolicyValid(raw) {
        return evaluateUsernameRules(raw).every(([, met]) => met);
    }

    function setRegisterUsernameState(kind, text = "") {
        if (!registerUsernameStatus) return;
        registerUsernameStatus.hidden = !text;
        registerUsernameStatus.textContent = text;
        registerUsernameStatus.classList.toggle("is-checking", kind === "checking");
        registerUsernameStatus.classList.toggle("is-error", kind === "error");
        registerUsernameStatus.classList.toggle("is-valid", kind === "valid");
        registerUsernameWrap?.classList.toggle("is-invalid", kind === "error");
        registerUsernameWrap?.classList.toggle("is-valid", kind === "valid");
    }

    function renderUsernameChecklist(showWhenEmpty = false) {
        if (!registerUsernameList || !registerUsernameInput) return;
        const val = registerUsernameInput.value.trim();
        if (!val && !showWhenEmpty) {
            registerUsernameList.hidden = true;
            return;
        }
        const results = evaluateUsernameRules(val);
        const allMet = results.every(([, met]) => met);
        registerUsernameList.innerHTML =
            `<li class="pw-checklist-title">${i18n.t("un.title")}</li>` +
            results.map(([key, met]) =>
                `<li data-rule="${key}" class="${met ? "is-met" : ""}"><span class="pw-icon" aria-hidden="true">${met ? CHECK_ICON : ""}</span><span>${i18n.t(key)}</span></li>`
            ).join("");
        registerUsernameList.hidden = allMet && document.activeElement !== registerUsernameInput;
    }

    registerUsernameInput?.addEventListener("focus", () => { renderUsernameChecklist(true); });
    registerUsernameInput?.addEventListener("input", () => {
        usernameManuallyEdited = Boolean(registerUsernameInput.value.trim());
        usernameCheckSeq += 1;
        setRegisterUsernameState("idle", "");
        renderUsernameChecklist(true);
    });
    registerUsernameInput?.addEventListener("blur", async () => {
        const val = registerUsernameInput.value.trim();
        if (!val) {
            registerUsernameList.hidden = true;
            setRegisterUsernameState("idle", "");
            return;
        }
        if (!isUsernamePolicyValid(val)) {
            renderUsernameChecklist(true);
            registerUsernameList.hidden = false;
            const reserved = RESERVED_USERNAMES.has(val.toLowerCase());
            setRegisterUsernameState("error", i18n.t(reserved ? "error.USERNAME_RESERVED" : "error.INVALID_USERNAME"));
            return;
        }
        registerUsernameList.hidden = true;
        const seq = ++usernameCheckSeq;
        setRegisterUsernameState("checking", i18n.t("login.usernameChecking"));
        try {
            const res = await post("username/check", { username: val });
            if (seq !== usernameCheckSeq || registerUsernameInput.value.trim() !== val) return;
            if (!res.ok) {
                const code = res.data?.error?.code;
                setRegisterUsernameState("error", code ? i18n.t(`error.${code}`) : i18n.errorMessage(res.data));
                return;
            }
            setRegisterUsernameState("valid", i18n.t("login.usernameAvailable"));
        } catch {
            if (seq === usernameCheckSeq) setRegisterUsernameState("idle", "");
        }
    });

    // --- Register Gmail OTP integration ------------------------------------
    const registerEmailInput = document.getElementById("register-email");
    const registerEmailWrap = registerEmailInput?.closest(".login-input-wrap");
    const registerEmailStatus = document.getElementById("register-email-status");
    const registerSendCodeBtn = document.getElementById("register-send-code");
    const registerOtpRow = document.getElementById("register-otp-row");
    const registerCodeInput = document.getElementById("register-gmail-code");
    const registerOtpBoxes = Array.from(document.querySelectorAll("#register-otp-grid .otp-box"));
    const registerResendBtn = document.getElementById("register-resend-code");
    const registerCountdownEl = document.getElementById("register-otp-countdown");
    const isGmailAddress = value => /^[^\s@]+@(gmail|googlemail)\.com$/i.test((value || "").trim());
    const checkedRegisterEmails = new Map();
    let registerCheckSeq = 0;
    let registerOtpEmail = "";
    let registerOtpTimer = 0;
    let registerOtpWait = 0;

    function setRegisterEmailState(kind, text = "") {
        if (!registerEmailStatus) return;
        registerEmailStatus.hidden = !text;
        registerEmailStatus.textContent = text;
        registerEmailStatus.classList.toggle("is-checking", kind === "checking");
        registerEmailStatus.classList.toggle("is-error", kind === "error");
        registerEmailStatus.classList.toggle("is-valid", kind === "valid");
        registerEmailWrap?.classList.toggle("is-invalid", kind === "error");
        registerEmailWrap?.classList.toggle("is-valid", kind === "valid");
    }

    function wireOtpGrid(boxes, hiddenInput) {
        const sync = () => {
            const code = boxes.map(b => b.value).join("");
            hiddenInput.value = code;
            boxes.forEach(b => b.classList.toggle("is-filled", Boolean(b.value)));
            return code;
        };
        const clear = () => {
            boxes.forEach(b => { b.value = ""; b.classList.remove("is-filled"); });
            hiddenInput.value = "";
        };
        boxes.forEach((box, idx) => {
            box.addEventListener("input", () => {
                const digits = box.value.replace(/\D/g, "");
                if (digits.length > 1) {
                    digits.slice(0, boxes.length - idx).split("").forEach((ch, off) => { boxes[idx + off].value = ch; });
                    boxes[Math.min(boxes.length - 1, idx + digits.length)].focus();
                } else {
                    box.value = digits.slice(0, 1);
                    if (box.value && idx < boxes.length - 1) boxes[idx + 1].focus();
                }
                sync();
            });
            box.addEventListener("keydown", event => {
                if (event.key === "Backspace" && !box.value && idx > 0) {
                    boxes[idx - 1].value = "";
                    boxes[idx - 1].focus();
                    sync();
                } else if (event.key === "ArrowLeft" && idx > 0) {
                    event.preventDefault();
                    boxes[idx - 1].focus();
                } else if (event.key === "ArrowRight" && idx < boxes.length - 1) {
                    event.preventDefault();
                    boxes[idx + 1].focus();
                }
            });
            box.addEventListener("paste", event => {
                const pasted = (event.clipboardData || window.clipboardData)?.getData("text")?.replace(/\D/g, "") || "";
                if (!pasted) return;
                event.preventDefault();
                pasted.slice(0, boxes.length).split("").forEach((ch, i) => { boxes[i].value = ch; });
                boxes[Math.min(boxes.length - 1, pasted.length)].focus();
                sync();
            });
        });
        return { sync, clear };
    }

    const registerOtpGrid = wireOtpGrid(registerOtpBoxes, registerCodeInput);

    function stopRegisterCountdown() {
        if (registerOtpTimer) { clearInterval(registerOtpTimer); registerOtpTimer = 0; }
        registerOtpWait = 0;
        if (registerResendBtn) registerResendBtn.disabled = false;
        if (registerSendCodeBtn) registerSendCodeBtn.disabled = false;
        if (registerCountdownEl) registerCountdownEl.textContent = "";
    }

    function startRegisterCountdown(seconds) {
        stopRegisterCountdown();
        registerOtpWait = Math.max(0, Number(seconds) || 0);
        if (!registerOtpWait) return;
        const render = () => {
            if (registerOtpWait <= 0) return stopRegisterCountdown();
            if (registerResendBtn) registerResendBtn.disabled = true;
            if (registerSendCodeBtn) registerSendCodeBtn.disabled = true;
            if (registerCountdownEl) registerCountdownEl.textContent = `(${registerOtpWait}s)`;
        };
        render();
        registerOtpTimer = setInterval(() => { registerOtpWait -= 1; render(); }, 1000);
    }

    function resetRegisterOtp() {
        registerOtpEmail = "";
        stopRegisterCountdown();
        registerOtpGrid.clear();
        if (registerOtpRow) registerOtpRow.hidden = true;
    }

    registerEmailInput?.addEventListener("input", () => {
        const val = registerEmailInput.value.trim().toLowerCase();
        registerCheckSeq += 1;
        setRegisterEmailState("idle", "");
        if (registerSendCodeBtn) registerSendCodeBtn.hidden = !isGmailAddress(val);
        if (registerOtpEmail && val !== registerOtpEmail) resetRegisterOtp();
    });

    async function sendRegisterGmailCode(email, isResend = false, { autoFocusOtp = true } = {}) {
        const cleaned = email.trim().toLowerCase();
        if (!isGmailAddress(cleaned)) return showMessage("error.INVALID_GMAIL", null, true);
        if (registerSendCodeBtn) registerSendCodeBtn.disabled = true;
        if (registerResendBtn) registerResendBtn.disabled = true;
        if (isResend) flashResendState(registerResendBtn, "sending");
        else setRegisterEmailState("checking", i18n.t("login.emailCheckingMailbox"));
        showMessage(null);
        try {
            const result = await post("gmail/send-code", { email: cleaned, purpose: "register" });
            if (!result.ok) {
                if (isResend) flashResendState(registerResendBtn, "idle");
                const code = result.data?.error?.code;
                const errText = code ? i18n.t(`error.${code}`) : i18n.errorMessage(result.data);
                setRegisterEmailState("error", errText);
                if (code === "GMAIL_NOT_FOUND" || code === "EMAIL_ALREADY_REGISTERED" || code === "INVALID_GMAIL") {
                    checkedRegisterEmails.set(cleaned, { ok: false, error: errText });
                }
                if (autoFocusOtp) showServerError(result.data);
                const wait = result.data?.error?.details?.wait_seconds;
                if (wait) startRegisterCountdown(wait);
                else {
                    if (registerSendCodeBtn) registerSendCodeBtn.disabled = false;
                    if (registerResendBtn) registerResendBtn.disabled = false;
                }
                return false;
            }
            registerOtpEmail = result.data.email || cleaned;
            checkedRegisterEmails.set(cleaned, { ok: true });
            registerOtpRow.hidden = false;
            registerOtpGrid.clear();
            if (isResend) flashResendState(registerResendBtn, "resent");
            setRegisterEmailState("valid", i18n.t("login.emailMailboxVerifiedSent"));
            startRegisterCountdown(result.data.resend_cooldown_seconds || 15);
            if (autoFocusOtp || isResend) {
                showMessage(isResend ? "login.gmailCodeResent" : "login.gmailCodeSent", { email: registerOtpEmail });
            }
            watchDeliveryStatus(registerOtpEmail, data => {
                resetRegisterOtp();
                const errText = i18n.t("error.GMAIL_NOT_FOUND");
                checkedRegisterEmails.set(cleaned, { ok: false, error: errText });
                setRegisterEmailState("error", errText);
                showServerError(data);
            });
            if (autoFocusOtp) registerOtpBoxes[0]?.focus();
            return true;
        } catch {
            if (isResend) flashResendState(registerResendBtn, "idle");
            setRegisterEmailState("idle", "");
            showMessage("login.network", null, true);
            if (registerSendCodeBtn) registerSendCodeBtn.disabled = false;
            if (registerResendBtn) registerResendBtn.disabled = false;
            return false;
        }
    }

    registerEmailInput?.addEventListener("blur", async () => {
        const val = registerEmailInput.value.trim().toLowerCase();
        if (!val || val === registerOtpEmail) return;
        const cached = checkedRegisterEmails.get(val);
        if (cached && !cached.ok) {
            setRegisterEmailState("error", cached.error);
            return;
        }
        const seq = ++registerCheckSeq;
        setRegisterEmailState("checking", i18n.t("login.emailChecking"));
        try {
            const check = await post("email/check", { email: val, purpose: "register" });
            if (seq !== registerCheckSeq || registerEmailInput.value.trim().toLowerCase() !== val) return;
            if (!check.ok) {
                const code = check.data?.error?.code;
                const errText = code ? i18n.t(`error.${code}`) : i18n.errorMessage(check.data);
                checkedRegisterEmails.set(val, { ok: false, error: errText });
                setRegisterEmailState("error", errText);
                return;
            }
            if (check.data.is_gmail) {
                // Proactively verify the Gmail mailbox & dispatch the 6-digit OTP while the user types their password.
                if (!cached) await sendRegisterGmailCode(val, false, { autoFocusOtp: false });
            } else {
                checkedRegisterEmails.set(val, { ok: true });
                setRegisterEmailState("valid", i18n.t("login.emailDomainValid"));
            }
        } catch {
            if (seq === registerCheckSeq) setRegisterEmailState("idle", "");
        }
    });

    registerSendCodeBtn?.addEventListener("click", () => { sendRegisterGmailCode(registerEmailInput.value, false, { autoFocusOtp: true }); });
    registerResendBtn?.addEventListener("click", () => { if (registerOtpEmail && !registerResendBtn.disabled) sendRegisterGmailCode(registerOtpEmail, true, { autoFocusOtp: true }); });

    forms.register.addEventListener("submit", event => {
        event.preventDefault();
        if (!document.getElementById("register-terms").checked) return showMessage("login.termsRequired", null, true);
        if (!forms.register.reportValidity() || !forms.register._checklist.isValid()) return showMessage("login.fixFields", null, true);
        const data = new FormData(forms.register);
        const email = String(data.get("email")).trim();
        const isGmail = isGmailAddress(email);
        const otpCode = registerCodeInput ? registerCodeInput.value.replace(/\D/g, "") : "";
        if (isGmail && registerOtpEmail !== email.toLowerCase()) {
            return withBusy(forms.register, async () => { await sendRegisterGmailCode(email); });
        }
        if (isGmail && !/^\d{6}$/.test(otpCode)) {
            showMessage("error.GMAIL_OTP_INVALID", null, true);
            (registerOtpBoxes.find(b => !b.value) || registerOtpBoxes[0])?.focus();
            return;
        }
        const username = String(data.get("username") || "").trim();
        if (!isUsernamePolicyValid(username)) {
            renderUsernameChecklist(true);
            if (registerUsernameList) registerUsernameList.hidden = false;
            const reserved = RESERVED_USERNAMES.has(username.toLowerCase());
            const msgKey = reserved ? "error.USERNAME_RESERVED" : "error.INVALID_USERNAME";
            setRegisterUsernameState("error", i18n.t(msgKey));
            registerUsernameInput?.focus();
            return showMessage(msgKey, null, true);
        }
        withBusy(forms.register, async () => {
            const result = await post("register", {
                full_name: String(data.get("full_name")).trim(),
                username,
                email,
                password: String(data.get("password")),
                confirm_password: String(data.get("confirm_password")),
                accept_terms: document.getElementById("register-terms").checked,
                ...(isGmail ? { gmail_code: otpCode } : {})
            });
            if (!result.ok) return showServerError(result.data);
            // No automatic sign-in: the learner confirms the new credentials on the sign-in form.
            const registeredUsername = result.data?.user?.username || username;
            forms.register.reset();
            forms.register._checklist.render();
            usernameManuallyEdited = false;
            syncRegisterChecklistVisibility();
            resetRegisterOtp();
            setRegisterEmailState("idle", "");
            setRegisterUsernameState("idle", "");
            if (registerUsernameList) registerUsernameList.hidden = true;
            if (registerSendCodeBtn) registerSendCodeBtn.hidden = true;
            switchMode("login", { keepMessage: true });
            document.getElementById("login-email").value = registeredUsername;
            document.getElementById("login-password").value = "";
            document.getElementById("login-password").focus();
            const verify = result.data?.next === "verify_email";
            const msgKey = result.data?.email_verified ? "login.registeredGmailVerified" : (verify ? "login.registeredVerify" : "login.registered");
            showMessage(msgKey, { email });
            showResend(verify ? email : "");
        });
    });

    // --- Forgot password in-page OTP flow ---------------------------------
    const forgotStepEmail = document.getElementById("forgot-step-email");
    const forgotStepCode = document.getElementById("forgot-step-code");
    const forgotEmailInput = document.getElementById("forgot-email");
    const forgotCodeInput = document.getElementById("forgot-code");
    const forgotOtpBoxes = Array.from(document.querySelectorAll("#forgot-otp-grid .otp-box"));
    const forgotTargetLabel = document.getElementById("forgot-target-email");
    const forgotSendBtn = document.getElementById("forgot-send-btn");
    const forgotVerifyBtn = document.getElementById("forgot-verify-btn");
    const forgotResendBtn = document.getElementById("forgot-resend");
    const forgotCountdownEl = document.getElementById("forgot-countdown");
    let forgotStep = "email";
    let forgotTarget = "";
    let forgotTimer = 0;
    let forgotWait = 0;
    let resetAccountEmail = "";
    let resetAccountUsername = "";

    function stopForgotCountdown() {
        if (forgotTimer) { clearInterval(forgotTimer); forgotTimer = 0; }
        forgotWait = 0;
        if (forgotResendBtn) forgotResendBtn.disabled = false;
        if (forgotCountdownEl) forgotCountdownEl.textContent = "";
    }

    function startForgotCountdown(seconds) {
        stopForgotCountdown();
        forgotWait = Math.max(0, Number(seconds) || 0);
        if (!forgotWait) return;
        const render = () => {
            if (forgotWait <= 0) return stopForgotCountdown();
            if (forgotResendBtn) forgotResendBtn.disabled = true;
            if (forgotCountdownEl) forgotCountdownEl.textContent = `(${forgotWait}s)`;
        };
        render();
        forgotTimer = setInterval(() => { forgotWait -= 1; render(); }, 1000);
    }

    const forgotOtpGrid = wireOtpGrid(forgotOtpBoxes, forgotCodeInput);
    forgotOtpBoxes.forEach(box => {
        box.addEventListener("input", () => {
            if (forgotCodeInput.value.length === 6 && forgotStep === "code" && !forgotVerifyBtn.disabled) {
                forms.forgot.requestSubmit();
            }
        });
        box.addEventListener("paste", () => {
            setTimeout(() => {
                if (forgotCodeInput.value.length === 6 && forgotStep === "code" && !forgotVerifyBtn.disabled) {
                    forms.forgot.requestSubmit();
                }
            }, 0);
        });
    });

    function setForgotStep(step) {
        forgotStep = step;
        if (forgotStepEmail) forgotStepEmail.hidden = step !== "email";
        if (forgotStepCode) forgotStepCode.hidden = step !== "code";
        if (step === "email") {
            stopForgotCountdown();
            forgotOtpGrid.clear();
            forgotEmailInput?.focus();
        } else {
            if (forgotTargetLabel) forgotTargetLabel.textContent = forgotTarget;
            forgotOtpBoxes[0]?.focus();
        }
    }

    function openForgotMode(prefillEmail = "") {
        forgotTarget = "";
        if (prefillEmail && forgotEmailInput) forgotEmailInput.value = prefillEmail.trim();
        setForgotStep("email");
        switchMode("forgot");
    }

    document.getElementById("forgot-change-email")?.addEventListener("click", () => {
        showMessage(null);
        setForgotStep("email");
    });

    forgotResendBtn?.addEventListener("click", () => {
        if (!forgotTarget || forgotResendBtn.disabled) return;
        forgotResendBtn.disabled = true;
        flashResendState(forgotResendBtn, "sending");
        forgotOtpGrid.clear();
        post("password/forgot/send-code", { email: forgotTarget })
            .then(result => {
                if (!result.ok) {
                    flashResendState(forgotResendBtn, "idle");
                    showServerError(result.data);
                    const wait = result.data?.error?.details?.wait_seconds;
                    if (wait) startForgotCountdown(wait);
                    else forgotResendBtn.disabled = false;
                    return;
                }
                flashResendState(forgotResendBtn, "resent");
                showMessage("login.forgotCodeResent", { email: forgotTarget });
                startForgotCountdown(result.data.resend_cooldown_seconds || 15);
                forgotOtpBoxes[0]?.focus();
            })
            .catch(() => {
                flashResendState(forgotResendBtn, "idle");
                showMessage("login.network", null, true);
                forgotResendBtn.disabled = false;
            });
    });

    forms.forgot.addEventListener("submit", event => {
        event.preventDefault();
        if (forgotStep === "email") {
            if (!forms.forgot.reportValidity()) return;
            const email = forgotEmailInput.value.trim().toLowerCase();
            withBusy(forms.forgot, async () => {
                const result = await post("password/forgot/send-code", { email });
                if (!result.ok) {
                    const wait = result.data?.error?.details?.wait_seconds;
                    if (result.data?.error?.code === "GMAIL_OTP_COOLDOWN" && wait) {
                        forgotTarget = email;
                        setForgotStep("code");
                        startForgotCountdown(wait);
                        showMessage("login.forgotCodeSent", { email });
                        return;
                    }
                    showServerError(result.data);
                    if (wait) startForgotCountdown(wait);
                    return;
                }
                forgotTarget = result.data.email || email;
                setForgotStep("code");
                startForgotCountdown(result.data.resend_cooldown_seconds || 15);
                showMessage("login.forgotCodeSent", { email: forgotTarget });
            }, forgotSendBtn);
            return;
        }
        const code = forgotCodeInput.value.replace(/\D/g, "");
        if (!/^\d{6}$/.test(code)) {
            showMessage("error.GMAIL_OTP_INVALID", null, true);
            (forgotOtpBoxes.find(b => !b.value) || forgotOtpBoxes[0])?.focus();
            return;
        }
        withBusy(forms.forgot, async () => {
            const result = await post("password/forgot/verify-code", { email: forgotTarget, code });
            if (!result.ok) return showServerError(result.data);
            resetToken = result.data.reset_token;
            resetAccountEmail = result.data.email || forgotTarget;
            resetAccountUsername = result.data.username || "";
            stopForgotCountdown();
            forgotOtpGrid.clear();
            forms.reset.reset();
            forms.reset._checklist.render();
            switchMode("reset", { keepMessage: true });
            showMessage("login.forgotOtpVerified", { email: resetAccountEmail });
            document.getElementById("reset-password")?.focus();
        }, forgotVerifyBtn);
    });

    forms.reset.addEventListener("submit", event => {
        event.preventDefault();
        if (!forms.reset._checklist.isValid()) return showMessage("login.fixFields", null, true);
        const data = new FormData(forms.reset);
        withBusy(forms.reset, async () => {
            const result = await post("password/reset", {
                token: resetToken,
                new_password: String(data.get("password")),
                confirm_password: String(data.get("confirm_password"))
            });
            if (!result.ok) return showServerError(result.data);
            const savedUsername = resetAccountUsername;
            resetToken = "";
            resetAccountEmail = "";
            resetAccountUsername = "";
            forms.reset.reset();
            switchMode("login", { keepMessage: true });
            if (savedUsername) {
                document.getElementById("login-email").value = savedUsername;
                document.getElementById("login-password").value = "";
                document.getElementById("login-password").focus();
            }
            showMessage("login.resetDone");
        });
    });

    // --- Password visibility -------------------------------------------------
    function renderToggle(button) {
        const revealed = document.getElementById(button.dataset.togglePassword).type === "text";
        // The eye icons swap by CSS; the hidden label keeps the old Hiện/Ẩn text for screen readers and tests.
        button.dataset.revealed = String(revealed);
        const label = button.querySelector(".pw-toggle-label");
        if (label) label.textContent = i18n.t(revealed ? "login.hide" : "login.show");
        else button.textContent = i18n.t(revealed ? "login.hide" : "login.show");
        button.setAttribute("aria-label", i18n.t(revealed ? "login.hidePassword" : "login.showPassword"));
        button.title = i18n.t(revealed ? "login.hidePassword" : "login.showPassword");
    }
    // --- Caps Lock warning on password fields ---------------------------------------
    document.querySelectorAll("[data-caps-for]").forEach(hint => {
        const input = document.getElementById(hint.dataset.capsFor);
        if (!input) return;
        const update = event => { hint.hidden = !(event.getModifierState && event.getModifierState("CapsLock")); };
        input.addEventListener("keydown", update);
        input.addEventListener("keyup", update);
        input.addEventListener("blur", () => { hint.hidden = true; });
    });
    document.querySelectorAll("[data-toggle-password]").forEach(button => {
        renderToggle(button);
        button.addEventListener("click", () => {
            const input = document.getElementById(button.dataset.togglePassword);
            input.type = input.type === "password" ? "text" : "password";
            renderToggle(button);
        });
    });

    i18n.onChange(() => {
        renderHeading();
        if (registerUsernameList && !registerUsernameList.hidden) renderUsernameChecklist(true);
        document.querySelectorAll("[data-toggle-password]").forEach(renderToggle);
        if (lastMessage) showMessage(lastMessage.key, lastMessage.vars, lastMessage.isError, lastMessage.raw);
    });

    // --- Reset link: /login#reset=<token> (fragment never reaches the server) ---
    function openResetFromHash() {
        const match = window.location.hash.match(/^#reset=([A-Za-z0-9_-]{20,200})$/);
        if (!match) return false;
        resetToken = match[1];
        history.replaceState(null, "", window.location.pathname);
        switchMode("reset");
        return true;
    }
    document.getElementById("resend-verify").addEventListener("click", event => {
        const button = event.currentTarget;
        if (!unverifiedEmail || button.disabled) return;
        button.disabled = true;
        post("email/resend", { email: unverifiedEmail })
            .then(result => (result.ok ? showMessage("login.verifySent", { email: unverifiedEmail }) : showServerError(result.data)))
            .catch(() => showMessage("login.network", null, true))
            // A short pause stops repeated clicks from sending a pile of emails.
            .finally(() => setTimeout(() => { button.disabled = false; }, 30000));
    });

    // --- Sign in with Google (5.92): buttons only when the server has it configured. ---
    fetch("/api/v1/auth/providers", { credentials: "same-origin", cache: "no-store" })
        .then(response => (response.ok ? response.json() : {}))
        .then(providers => { if (providers.google) document.querySelectorAll("[data-google]").forEach(element => { element.hidden = false; }); })
        .catch(() => {});
    // Making an account with Google needs the same agreement as the form.
    document.querySelector("[data-google-register]")?.addEventListener("click", event => {
        if (!document.getElementById("register-terms").checked) {
            event.preventDefault();
            showMessage("login.termsRequired", null, true);
        }
    });
    const GOOGLE_MESSAGES = { no_account: "login.googleNoAccount", admin: "login.googleAdmin", terms: "login.termsRequired", cancelled: "login.googleCancelled", expired: "login.googleExpired", failed: "login.googleFailed", unavailable: "login.googleUnavailable" };
    function openGoogleResultFromHash() {
        const match = window.location.hash.match(/^#google=([a-z_]{1,20})$/);
        if (!match) return false;
        history.replaceState(null, "", window.location.pathname);
        switchMode(match[1] === "no_account" ? "register" : "login", { keepMessage: true });
        showMessage(GOOGLE_MESSAGES[match[1]] || "login.googleFailed", null, true);
        return true;
    }

    // --- Confirmation link: /login#verify=<token> (5.87) ---
    const csrfReady = refreshCsrfToken();
    function openVerifyFromHash() {
        const match = window.location.hash.match(/^#verify=([A-Za-z0-9_-]{20,200})$/);
        if (!match) return false;
        history.replaceState(null, "", window.location.pathname);
        switchMode("login");
        csrfReady.then(() => post("email/verify", { token: match[1] })).then(result => {
            if (result.ok) {
                showResend("");
                showMessage("login.verified");
            } else {
                showServerError(result.data);
            }
        }).catch(() => showMessage("login.network", null, true));
        return true;
    }

    window.addEventListener("hashchange", () => { openResetFromHash() || openVerifyFromHash(); });
    if (!openResetFromHash() && !openVerifyFromHash() && !openGoogleResultFromHash()) renderHeading();

    csrfReady.catch(error => showMessage(null, null, true, error.message));
})();
