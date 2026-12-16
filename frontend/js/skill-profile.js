/* Shared skill profile (5.90): /ho-so/<token>. Reads only what the learner chose to share; every word on the page is in
   both languages here, because this page has no app translator. */
(() => {
    const TEXT = {
        vi: {
            title: "Hồ sơ năng lực", role: "Vị trí", verified: "{0}/{1} kỹ năng đã xác thực", since: "Chia sẻ từ {0}",
            level: "Mức {0}/3", none: "Chưa đánh giá", at: "Xác thực {0}",
            note: "Mức kỹ năng chỉ tính từ bài làm đã được chấm trên CareerAdapt AI theo đáp án và tiêu chí chấm. Mức người học tự khai không được tính. Đây không phải chứng chỉ nghề.",
            scale: "Thang mức", missing: "Hồ sơ này không tồn tại hoặc người học đã tắt chia sẻ.", error: "Không tải được hồ sơ. Hãy thử lại sau.",
            loading: "Đang tải hồ sơ…", about: "Đo năng lực của bạn",
        },
        en: {
            title: "Skill profile", role: "Role", verified: "{0}/{1} skills verified", since: "Shared since {0}",
            level: "Level {0}/3", none: "Not assessed", at: "Verified {0}",
            note: "Skill levels count only work graded on CareerAdapt AI against answer keys and rubrics. Self-reported levels are not counted. This is not a professional certificate.",
            scale: "Level scale", missing: "This profile does not exist or the learner has stopped sharing it.", error: "The profile could not be loaded. Please try again later.",
            loading: "Loading profile…", about: "Measure your skills",
        },
    };
    // The same short skill names as in the app, in both languages.
    const SKILLS = {
        vi: { SQL: "SQL", DATA_QUALITY: "Chất lượng dữ liệu", PYTHON: "Python", DATA_VIZ: "Trực quan hóa", WRITTEN_COMM: "Giao tiếp viết", STATISTICS: "Thống kê" },
        en: { SQL: "SQL", DATA_QUALITY: "Data quality", PYTHON: "Python", DATA_VIZ: "Data visualisation", WRITTEN_COMM: "Written communication", STATISTICS: "Statistics" },
    };
    const root = document.getElementById("sp-root");
    const token = window.location.pathname.split("/").filter(Boolean).pop() || "";
    let data = null;
    let failure = null;
    const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
    const lang = () => (window.i18n?.getLang?.() === "en" ? "en" : "vi");
    const t = (key, ...values) => TEXT[lang()][key].replace(/\{(\d)\}/g, (match, index) => values[Number(index)] ?? "");
    const date = iso => (iso ? new Date(iso).toLocaleDateString(lang() === "en" ? "en-GB" : "vi-VN") : "");

    function draw() {
        document.documentElement.lang = lang();
        document.title = `${t("title")} · CareerAdapt AI`;
        if (failure) {
            root.innerHTML = `<h1>${esc(t("title"))}</h1><p>${esc(t(failure))}</p>`;
            return;
        }
        if (!data) {
            root.innerHTML = `<p class="legal-meta">${esc(t("loading"))}</p>`;
            return;
        }
        const total = data.skills.length;
        const skillLabel = skill => SKILLS[lang()][skill.skill_code] || skill.skill_name;
        const rows = data.skills.map(skill => `<li class="sp-skill ${skill.level === null ? "is-none" : ""}"><div><strong>${esc(skillLabel(skill))}</strong>
            ${skill.assessed_at ? `<span class="sp-sub">${esc(t("at", date(skill.assessed_at)))}</span>` : ""}</div>
            <div class="sp-level">${skill.level === null ? `<span class="sp-sub">${esc(t("none"))}</span>` : `<span class="sp-dots" aria-hidden="true">${[1, 2, 3].map(step => `<i class="${step <= skill.level ? "on" : ""}"></i>`).join("")}</span><strong>${esc(t("level", skill.level))}</strong>`}</div></li>`).join("");
        root.innerHTML = `<p class="legal-meta">${esc(t("title"))} · CareerAdapt AI</p>
            <h1>${esc(data.name)}</h1>
            <p class="sp-facts"><span>${esc(t("role"))}: <strong>${esc(data.career)}</strong></span><span>${esc(t("verified", data.verified_count, total))}</span><span>${esc(t("since", date(data.shared_since)))}</span></p>
            <ul class="sp-skills">${rows}</ul>
            <p class="sp-note">${esc(t("note"))}</p>`;
    }

    if (!/^[A-Za-z0-9_-]{16,64}$/.test(token)) {
        failure = "missing";
        draw();
    } else {
        fetch(`/api/v1/public/profile/${encodeURIComponent(token)}`, { credentials: "omit", cache: "no-store" })
            .then(response => (response.ok ? response.json() : Promise.reject(response.status)))
            .then(body => { data = body; draw(); })
            .catch(code => { failure = code === 404 ? "missing" : "error"; draw(); });
        draw();
    }
    window.i18n?.onChange?.(draw);
})();
