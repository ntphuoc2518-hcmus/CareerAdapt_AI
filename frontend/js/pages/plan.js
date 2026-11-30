/** Kế hoạch Career Adapt: what the finished process produced. Gap, roadmap and progress reuse their pages. */
import { alertBox, api, emptyView, esc, fmtDateTime, formatText, register, REQUIREMENT_TYPES, setSubnav, setView, skillName, SOURCE_TYPES, withBusy } from "../core.js";
import { openAssistantTask } from "../assistant.js";
import { icon, skillTile, tile, aiAvatar } from "../icons.js";
import { renderReview } from "./exam.js";
import { renderGap } from "./gap.js";
import { renderProgress } from "./progress.js";
import { basisCard, levelOf, openLevelGuide } from "./rank.js";
import { renderSalary } from "./salary.js";
import { openResetDialog } from "./process.js";
import { renderRoadmap } from "./roadmap.js";
import { mountJdAnalysis } from "../jd-ai.js";
import { SERIES } from "../charts.js";
import { syncPlanMenu } from "../layout.js";
import { disclose } from "../disclose.js";
import { mountPlanAdvisor } from "../plan-advisor.js";
import { expressionForScore, expressiveHead } from "../faces.js";

const CAREER_TABS = [["da", "Data Analyst", "chart"], ["backend", "Backend Developer", "code"], ["qa", "QA Tester", "flask"]];
const SECTIONS = [["overview", "Khai báo và JD", "file"], ["exam", "Kết quả bài làm", "check"], ["gap", "Khoảng cách kỹ năng", "pulse"], ["roadmap", "Lộ trình học tập", "route"], ["salary", "Tham khảo lương", "growth"], ["progress", "Nhắc nhở", "bell"]];
const METHODS = { PICK: "Chọn từ danh sách", IMPORT: "Nhập hoặc import tệp", FORM: "Biểu mẫu" };

/* 5.53: the plan's menu stands on the left like the Hồ sơ menu (a row above the page on narrower screens).
   Careers first, then the Data Analyst sections; each item is a link, so the page and history work as before. */
function subnav(career, section) {
    const item = (href, name, label, active, extra = "") => `<a class="pn-item ${active ? "is-active" : ""}" href="${href}" ${active ? 'aria-current="page"' : ""}>${icon(name)}<span>${label}</span>${extra}</a>`;
    const careers = CAREER_TABS.map(([id, label, name]) => item(`#/plan/${id}${id === "da" ? "/overview" : ""}`, name, label, id === career, id === "da" ? "" : '<span class="pn-soon">Sắp có</span>')).join("");
    const sections = career === "da" && section
        ? `<div class="pn-group pn-sections"><span class="pn-label">Data Analyst</span>${SECTIONS.map(([id, label, name]) => item(`#/plan/da/${id}`, name, label, id === section)).join("")}</div>` : "";
    // 5.58: the button folds the menu into a column of icons (wide screens only; see layout.js).
    const fold = `<button type="button" class="pn-fold" data-plan-menu-toggle aria-controls="subnav"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg><span data-toggle-text>Thu gọn menu</span></button>`;
    setSubnav(`<div class="pn">${fold}<div class="pn-group pn-careers"><span class="pn-label">Nghề</span>${careers}</div>${sections}</div>`, { side: true });
    syncPlanMenu();
    // As a row (narrow screens) the open item may sit past the edge; bring it into view. As a column this does nothing.
    document.querySelectorAll("#subnav .pn-group").forEach(group => {
        const active = group.querySelector(".pn-item.is-active");
        if (active && group.scrollWidth > group.clientWidth) group.scrollLeft = Math.max(0, active.offsetLeft - (group.clientWidth - active.offsetWidth) / 2);
    });
}

/* --- Khai báo và JD (5.49): one table compares what the learner reported with what the JD asks, a compact JD card
   and a quiet reset. The process is locked once finished, so everything here is shown, not edited. --- */
const METER_LABELS = { self: "Bạn khai", jd: "JD cần", verified: "Đã xác thực" };
function meter(level, kind) {
    const value = Number(level) || 0;
    return `<span class="ov-meter is-${kind}" role="img" aria-label="${METER_LABELS[kind]}: mức ${value}/3"><span class="ov-dots" aria-hidden="true">${[1, 2, 3].map(step => `<i class="${step <= value ? "is-on" : ""}"></i>`).join("")}</span><b>${value}</b></span>`;
}

/* 5.96: one row per skill compares the two declared numbers on the same three-step scale (what you reported, what the
   JD asks). Only their difference is derived here; nothing is verified on this page, so the page says so and links
   to Khoảng cách kỹ năng for the verified levels. */
const ladder = (level, kind) => `<span class="ov-ladder is-${kind}" aria-hidden="true">${[1, 2, 3].map(step => `<i class="${step <= (Number(level) || 0) ? "is-on" : ""}"></i>`).join("")}</span>`;

function compareChip(self, need) {
    if (!need) return '<span class="badge badge-muted">Không có trong JD</span>';
    if (!self) return '<span class="badge badge-muted">Chưa khai</span>';
    const diff = Number(self.level) - Number(need.target_level);
    if (diff === 0) return '<span class="badge badge-good">Bằng mức JD</span>';
    return diff < 0 ? `<span class="badge badge-warn">Thấp hơn JD ${-diff} mức</span>` : `<span class="badge badge-info">Cao hơn JD ${diff} mức</span>`;
}

function skillTable(run) {
    const declared = new Map(run.skills.map(item => [item.skill_code, item]));
    const required = new Map(((run.jd || {}).requirements || []).map(item => [item.skill_code, item]));
    const codes = [...required.keys(), ...[...declared.keys()].filter(code => !required.has(code))];
    if (!codes.length) return `<section class="card ov-skills">${emptyView("Không có", "Bạn chưa khai báo kỹ năng nào.")}</section>`;
    const rows = codes.map(code => {
        const self = declared.get(code);
        const need = required.get(code);
        const tags = [need?.is_core ? '<span class="badge">Cốt lõi</span>' : "", need && REQUIREMENT_TYPES[need.requirement_type] ? `<span class="ov-tag">${esc(REQUIREMENT_TYPES[need.requirement_type])}</span>` : "",
            need && need.weight !== null && need.weight !== undefined ? `<span class="ov-tag">Trọng số ${Math.round(Number(need.weight) * 100)}%</span>` : ""].join("");
        const note = self?.evidence_note ? `<span class="ov-note">${icon("pen")}<span>${esc(self.evidence_note)}</span></span>` : "";
        const line = (level, kind, label) => `<span class="ov-line"><span class="ov-line-label">${label}</span>${level === null ? '<span class="ov-none">—</span>' : `${ladder(level, kind)}<b>${level}</b>`}</span>`;
        const aria = `${skillName(code)}: bạn khai ${self ? `mức ${self.level}` : "chưa khai"}, JD cần ${need ? `mức ${need.target_level}` : "không yêu cầu"}`;
        return `<li class="ov-row ${need?.is_core ? "is-core" : ""}">${skillTile(code, "tile-sm")}
            <span class="ov-name"><strong>${esc(skillName(code))}</strong><span class="ov-tags">${tags}</span>${note}</span>
            <span class="ov-compare" role="img" aria-label="${esc(aria)}">${line(self ? self.level : null, "self", "Bạn khai")}${line(need ? need.target_level : null, "jd", "JD cần")}</span>
            <span class="ov-diff">${compareChip(self, need)}</span></li>`;
    }).join("");
    return `<section class="card ov-skills"><div class="ov-head"><div class="ov-head-title">${tile("user", "brand", "tile-sm")}<div><h2>Bạn khai so với JD</h2></div></div>
            <span class="ov-legend"><span class="ov-col is-self">Bạn khai</span><span class="ov-col is-jd">JD cần</span></span></div>
        <ul class="ov-rows">${rows}</ul></section>`;
}

/* 6.8.8: the note that declared levels are not verified sits at the foot of the JD card, which balances the two
   columns; the verified levels are one click away. */
function verifyNote(run) {
    return `<div class="ov-verify">${icon("shield")}<span><strong>Mức tự khai chưa được xác thực.</strong>${METHODS[run.skill_method] ? ` <span class="ov-method">Cách khai: ${esc(METHODS[run.skill_method])}</span>` : ""}</span>
            <a class="btn btn-secondary btn-sm" href="#/plan/da/gap"><span>Xem mức đã xác thực</span>${icon("arrow")}</a></div>`;
}

/** The JD's own weights as one stacked bar; widths are shares of their sum, labels are the server's weights. */
function weightBar(requirements) {
    const items = requirements.filter(item => Number(item.weight) > 0);
    const total = items.reduce((sum, item) => sum + Number(item.weight), 0);
    if (!items.length || !total) return "";
    const colour = code => SERIES[code] || "var(--chart-ink)";
    const parts = items.map(item => `<span style="width:${(Number(item.weight) / total) * 100}%;background:${colour(item.skill_code)}" title="${esc(`${skillName(item.skill_code)}: ${Math.round(Number(item.weight) * 100)}%`)}"></span>`).join("");
    const legend = items.map(item => `<li><i style="background:${colour(item.skill_code)}"></i><span>${esc(skillName(item.skill_code))}</span><b>${Math.round(Number(item.weight) * 100)}%</b></li>`).join("");
    const aria = items.map(item => `${skillName(item.skill_code)} ${Math.round(Number(item.weight) * 100)}%`).join(", ");
    return `<div class="ov-weights"><span class="ov-sub-title">Trọng số kỹ năng trong JD</span><div class="ov-weight-bar" role="img" aria-label="${esc(aria)}">${parts}</div><ul class="ov-weight-legend">${legend}</ul></div>`;
}

function jdCard(jd, foot = "") {
    const source = SOURCE_TYPES[jd.source_type];
    const extra = jd.additional_requirements || [];
    return `<section class="card ov-jd"><div class="ov-jd-head">${tile("file", "brand", "tile-sm")}<h2>JD mục tiêu</h2>${source ? `<span class="badge badge-muted">${esc(source)}</span>` : ""}</div>
        ${jd.summary ? `<div class="ov-summary-box"><div class="ov-summary" id="ov-summary">${formatText(jd.summary)}</div>
        <div class="ov-jd-meta"><span class="badge ${jd.summary_source === "AI" ? "badge-info" : "badge-muted"}">${jd.summary_source === "AI" ? "AI tóm tắt" : "Tóm tắt theo quy tắc"}</span><button class="btn btn-ghost btn-sm" type="button" data-act="jd-more" aria-expanded="false" aria-controls="ov-summary">Xem thêm</button></div></div>` : ""}
        ${weightBar(jd.requirements || [])}
        ${extra.length ? `<div class="ov-extra"><span class="ov-sub-title">Yêu cầu khác chưa có bài đo</span><ul>${extra.map(item => `<li>${esc(item)}</li>`).join("")}</ul></div>` : ""}
        <button class="btn btn-secondary ov-ai" type="button" data-act="jd-ai">${aiAvatar("xs")}<span>Phân tích JD của tôi</span></button>${foot}</section>`;
}

/* 6.8.8: a light block in the same family as the exam result: a ring of how many declared skills already reach the
   JD's level (self-declared, so it says so), the JD with its source facts, and three small counts. */
function declaredFit(run) {
    const declared = new Map(run.skills.map(item => [item.skill_code, item]));
    const required = new Map(((run.jd || {}).requirements || []).map(item => [item.skill_code, item]));
    const both = [...required.keys()].filter(code => declared.has(code));
    const atLeast = both.filter(code => Number(declared.get(code).level) >= Number(required.get(code).target_level)).length;
    return { both: both.length, atLeast, below: both.length - atLeast };
}

function overviewHero(run) {
    const jd = run.jd || {};
    const requirements = jd.requirements || [];
    const source = SOURCE_TYPES[jd.source_type];
    const fit = declaredFit(run);
    // 6.8.12: fewer words. The section name is in the menu and the employer is in the JD's name, so only the source
    // and the version stay, as one quiet line; the counts are small pills.
    const meta = [source ? esc(source) : null, jd.jd_version ? `Phiên bản ${esc(String(jd.jd_version))}` : null].filter(Boolean);
    const length = 2 * Math.PI * 30;
    const share = fit.both ? fit.atLeast / fit.both : 0;
    const ring = `<div class="ov-hero-ring" role="img" aria-label="Tự khai đạt JD ${fit.atLeast}/${fit.both}"><svg viewBox="0 0 72 72" aria-hidden="true"><circle cx="36" cy="36" r="30" class="ov-ring-track"/>${share > 0 ? `<circle cx="36" cy="36" r="30" class="ov-ring-fill" stroke-dasharray="${(length * share).toFixed(1)} ${length.toFixed(1)}"/>` : ""}</svg><b>${fit.atLeast}/${fit.both}</b></div>`;
    const pill = (value, label, tone = "") => `<li class="ov-pill ${tone}"><b>${value}</b><span>${label}</span></li>`;
    return `<section class="card ov-hero">${ring}
        <div class="ov-hero-main"><h2>${jd.name ? esc(jd.name) : "JD chưa có tên"}</h2>
            <p class="ov-hero-sub"><strong>Tự khai đạt JD</strong>${meta.map(text => `<span>${text}</span>`).join("")}</p></div>
        <ul class="ov-pills">${pill(run.skills.length, "tự khai")}${pill(requirements.length, "JD yêu cầu")}${pill(fit.below, "thấp hơn JD", fit.below ? "is-warn" : "is-good")}</ul></section>`;
}

async function overview(run) {
    // 6.6: a JD the learner typed or uploaded keeps its checked AI analysis here, after the process is locked.
    const ownJd = run.jd?.source_type === "JD_USER" && run.jd.jd_id;
    setView(`<div class="stack">${overviewHero(run)}<div class="ov-grid">${skillTable(run)}${jdCard(run.jd || {}, verifyNote(run))}</div>${ownJd ? `<section class="card jd-ai" id="jd-ai" aria-live="polite"></section>` : ""}
        <div class="ov-reset"><span>${icon("lock")}<span>Quy trình đã khóa từ ${fmtDateTime(run.completed_at)}</span></span><button class="btn btn-ghost btn-sm is-danger" type="button" data-act="reset">${icon("refresh")}<span>Làm lại từ đầu</span></button></div></div>`);
    if (ownJd) mountJdAnalysis(document.getElementById("jd-ai"), { jd_id: run.jd.jd_id, jd_version: run.jd.jd_version });
    register({
        actions: {
            reset: element => withBusy(element, openResetDialog),
            // The server's JD task: AI when available, otherwise its rule-based explanation, never an invented one.
            "jd-ai": element => openAssistantTask("jd_analysis", element.textContent.trim()),
            "jd-more": element => {
                const open = element.getAttribute("aria-expanded") !== "true";
                document.getElementById("ov-summary")?.classList.toggle("is-open", open);
                element.setAttribute("aria-expanded", String(open));
                element.textContent = open ? "Thu gọn" : "Xem thêm";
            },
        },
    });
    // The two-line preview needs "Xem thêm" only when the summary is longer than that.
    const summary = document.getElementById("ov-summary");
    if (summary && summary.scrollHeight <= summary.clientHeight + 2) document.querySelector('[data-act="jd-more"]')?.setAttribute("hidden", "");
}

/* Results tab. Every figure is read from /career-process/exam/review; only differences and counts are derived here. */
const round1 = value => Math.round(Number(value) * 10) / 10;

function scoreRing(data) {
    const percent = Math.max(0, Math.min(100, (Number(data.score) / Number(data.max_score || 100)) * 100));
    const length = 2 * Math.PI * 52;
    const mark = (Number(data.pass_threshold) / Number(data.max_score || 100)) * 360;
    return `<div class="ring result-ring ${data.passed ? "is-pass" : "is-fail"}" role="img" aria-label="${esc(String(data.score))}/${esc(String(data.max_score))}"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="52" class="ring-track"/><circle cx="60" cy="60" r="52" class="ring-bar" stroke-dasharray="${(length * percent) / 100} ${length}"/><line class="ring-mark" x1="104" y1="60" x2="118" y2="60" transform="rotate(${mark} 60 60)"/></svg><div><strong>${esc(String(data.score))}</strong><span>/ ${esc(String(data.max_score))} điểm</span></div></div>`;
}

/* --- Kết quả bài làm (5.50, filled out in 5.54, one result block in 6.8.6): the result block, a dense skill table
   whose rows open their reason and link to their task, and the AI comment beside the basis.
   Every figure comes from /career-process/exam/review and /career-process/insights; nothing is scored here. --- */
const percentOf = (part, whole) => Math.max(0, Math.min(100, Math.round((100 * Number(part)) / (Number(whole) || 1))));

/* 6.8.6: one result block at the top instead of a hero, a score card and a strip that repeated each other: the
   score ring, the verdict and how far from the threshold, the facts that matter (skills met, level, what to learn
   first), any flags, and the two next actions. The points of each task are in the skill table below. */
function resultHero(data, insights) {
    const skills = data.conclusion.skills;
    const met = skills.filter(item => item.verified_level >= item.target_level).length;
    const gap = round1(Number(data.score) - Number(data.pass_threshold));
    const unmet = skills.filter(item => item.verified_level < item.target_level);
    // Same rule as the server summary: the unmet skill furthest below its JD level.
    const weakest = unmet.length ? unmet.reduce((low, item) => (item.verified_level - item.target_level < low.verified_level - low.target_level ? item : low)) : null;
    const overall = levelOf(insights.levels, data.conclusion.overall_level);
    const pasted = data.integrity?.large_inserts || 0;
    const flags = [
        data.auto_submitted ? ["clock", "Tự động nộp"] : null,
        data.violations ? ["alert", `Rời màn hình ${data.violations} lần`] : null,
        pasted ? ["file", `Dán nhiều chữ ${pasted} lần`, "Máy chủ tự ghi nhận, chỉ để tham khảo, không ảnh hưởng điểm."] : null,
    ].filter(Boolean);
    const chip = (name, label, value, tone = "", hint = "") => `<li class="rs-chip ${tone}"${hint ? ` title="${esc(hint)}"` : ""}>${icon(name)}<span>${label}</span><b>${value}</b></li>`;
    return `<section class="card rs-hero ${data.passed ? "is-pass" : "is-fail"}">
        <div class="rs-hero-ring">${scoreRing(data)}</div>
        <div class="rs-hero-main">
            <span class="rs-hero-kicker">${icon("check")}<span>Kết quả bài làm</span><span class="rs-hero-date">${fmtDateTime(data.submitted_at)}</span></span>
            <h2 class="rs-hero-title"><span class="badge ${data.passed ? "badge-good" : "badge-bad"}">${icon(data.passed ? "check" : "alert")}<span>${data.passed ? "Đạt" : "Chưa đạt"}</span></span><span>${data.passed ? `Cao hơn ngưỡng ${gap} điểm` : `Còn thiếu ${Math.abs(gap)} điểm`}</span></h2>
            <ul class="rs-chips">
                ${chip("shield", "Ngưỡng", `${data.pass_threshold}/${data.max_score}`)}
                ${chip("target", "Kỹ năng đạt JD", `${met}/${skills.length}`, met === skills.length ? "is-good" : "is-warn")}
                ${chip("chart", "Trình độ", esc(data.conclusion.overall_label), "", `Mức ${data.conclusion.overall_level}/3 · ${overall.stage}`)}
                ${weakest ? chip("route", "Ưu tiên học", esc(skillName(weakest.skill_code)), "is-focus", `Mức ${weakest.verified_level} → ${weakest.target_level}`) : ""}
                ${flags.map(([name, label, hint]) => `<li class="rs-chip is-flag"${hint ? ` title="${esc(hint)}"` : ""}>${icon(name)}<span>${esc(label)}</span></li>`).join("")}
            </ul>
            ${data.critical_violations.length ? `<p class="rs-critical">${icon("alert")}<span><strong>Lỗi trọng yếu:</strong> ${esc(data.critical_violations.join("; "))}</span></p>` : ""}
        </div>
        <div class="rs-hero-side"><span class="rs-hero-bot" aria-hidden="true">${expressiveHead(expressionForScore(data), "rs-face")}</span>
            <a class="btn btn-primary btn-glow" href="#/plan/da/review"><span>Xem lại bài làm</span>${icon("arrow")}</a>
            <a class="btn btn-secondary" href="#/plan/da/roadmap"><span>Mở lộ trình</span>${icon("arrow")}</a></div>
    </section>`;
}

/* 6.8.7: why a skill got its level, as a small panel: the reason, how it compares with what was declared (a chip
   coloured by direction), and a button to review that task. The words are the server's. */
function whyNote(item, question, index) {
    const compare = String(item.compare || "");
    const tone = /^Thấp hơn/.test(compare) ? "is-warn" : /^(Cao hơn|Khớp)/.test(compare) ? "is-good" : "";
    return `<div class="rs-note"><span class="rs-note-icon" aria-hidden="true">${icon("info")}</span>
        <div class="rs-note-body"><span class="rs-note-label">Vì sao</span><p>${esc(item.reason)}</p>${compare ? `<span class="rs-note-compare ${tone}">${icon("user")}<span>${esc(compare)}</span></span>` : ""}</div>
        ${index >= 0 ? `<a class="btn btn-secondary btn-sm rs-note-link" href="#/plan/da/review?q=${index}">${icon("quiz")}<span>Xem lại ${esc(question.label)}</span>${icon("arrow")}</a>` : ""}</div>`;
}

function resultTable(data, insights) {
    const byskill = new Map(data.questions.map(question => [question.skill_code, question]));
    const rows = data.conclusion.skills.map(item => {
        const gap = item.target_level - item.verified_level;
        const level = levelOf(insights.levels, item.verified_level);
        const question = byskill.get(item.skill_code);
        const index = question ? data.questions.indexOf(question) : -1;
        const points = question ? `<span class="rs-points" title="Điểm bài ${esc(question.label)}"><span class="rs-mini"><b style="width:${percentOf(question.points_awarded, question.max_points)}%"></b></span><span><strong>${question.points_awarded}</strong>/${question.max_points}</span></span>` : '<span class="rs-points is-none">—</span>';
        return `<li><details class="rs-row"><summary class="rs-row-main">${skillTile(item.skill_code, "tile-sm")}
                <span class="rs-name"><strong>${esc(skillName(item.skill_code))}</strong><span>${esc(item.topic)} · ${esc(item.tier_label)}</span></span>
                ${points}<span title="${esc(level.name)}">${meter(item.verified_level, "verified")}</span>${meter(item.target_level, "jd")}
                <span class="badge ${gap <= 0 ? "badge-good" : "badge-warn"} rs-badge">${gap <= 0 ? "Đạt" : `Thiếu ${gap}`}</span><span class="rs-chev" aria-hidden="true">${icon("arrow")}</span></summary>
            ${whyNote(item, question, index)}</details></li>`;
    }).join("");
    return `<section class="card rs-skills"><div class="rs-head"><h2>Kỹ năng</h2><span class="ov-col is-points">Điểm bài</span><span class="ov-col is-verified">Đã xác thực</span><span class="ov-col is-jd">JD cần</span>
            <button class="btn btn-ghost btn-sm rs-guide" type="button" data-act="guide" title="Cách phân bậc">${icon("info")}<span>Cách phân bậc</span></button></div>
        <ul class="rs-rows">${rows}</ul>
        ${data.conclusion.scope_note ? `<p class="rs-scope">${icon("shield")}<span>${esc(data.conclusion.scope_note)}</span></p>` : ""}</section>`;
}

function aiCard(data) {
    if (!data.ai.overall) return "";
    return `<section class="card rs-ai-card"><div class="rs-ai-head">${aiAvatar("sm")}<h2>Nhận xét của AI</h2><span class="badge badge-muted">Không đổi điểm</span></div>
        <div class="rs-ai-text" id="rs-ai-text">${formatText(data.ai.overall)}</div>
        <button class="btn btn-ghost btn-sm rs-ai-more" type="button" data-act="ai-more" aria-expanded="false" aria-controls="rs-ai-text">Xem thêm</button></section>`;
}

async function examResult() {
    const [data, insights] = await Promise.all([api("/career-process/exam/review"), api("/career-process/insights")]);
    const ai = aiCard(data);
    setView(`<div class="stack">${resultHero(data, insights)}${resultTable(data, insights)}
        <div class="rs-bottom ${ai ? "" : "is-single"}">${ai}${basisCard(insights.basis)}</div></div>`);
    register({
        actions: {
            guide: () => openLevelGuide(insights.levels),
            "ai-more": element => {
                const open = element.getAttribute("aria-expanded") !== "true";
                document.getElementById("rs-ai-text")?.classList.toggle("is-open", open);
                element.setAttribute("aria-expanded", String(open));
                element.textContent = open ? "Thu gọn" : "Xem thêm";
            },
        },
    });
    // "Xem thêm" only when the comment is longer than its preview.
    const text = document.getElementById("rs-ai-text");
    if (text && text.scrollHeight <= text.clientHeight + 2) document.querySelector('[data-act="ai-more"]')?.setAttribute("hidden", "");
}

function simulated(title) {
    subnav(title === "Backend Developer" ? "backend" : "qa");
    const parts = [["Kỹ năng tự khai và JD", "file"], ["Kết quả bài làm", "check"], ["Khoảng cách kỹ năng", "pulse"], ["Lộ trình theo tuần", "route"], ["Nhắc nhở", "bell"]];
    setView(`<div class="stack">${alertBox("warn", `<strong>Giao diện mô phỏng.</strong> ${esc(title)} chưa có dữ liệu và bài kiểm tra nên không có kết quả thật. Khi nghề này được mở, trang sẽ gồm các phần dưới đây.`)}
        <div class="grid grid-2">${parts.map(([part, name]) => `<section class="card sim-card card-title">${tile(name, "brand", "tile-sm")}<div><h2>${esc(part)}</h2><p class="sub small">Chưa có dữ liệu.</p></div></section>`).join("")}</div></div>`);
}

export async function renderPlan(career, section, rest = "") {
    if (career === "backend") return simulated("Backend Developer");
    if (career === "qa") return simulated("QA Tester");
    const state = await api("/career-process/state");
    const run = state.run;
    if (!run || run.status !== "COMPLETED") {
        subnav("da");
        setView(`<div class="card">${run
            ? emptyView("Quy trình chưa hoàn tất", "Kết quả và lộ trình chỉ hiện khi bạn hoàn thành Quy trình Career Adapt.", '<a class="btn btn-primary" href="#/flow">Tiếp tục quy trình</a>')
            : emptyView("Bạn chưa thực hiện quy trình", "Hãy thực hiện Quy trình Career Adapt để xem kết quả và lộ trình cải thiện.", '<a class="btn btn-primary" href="#/process">Đi đến Quy trình Career Adapt</a>')}</div>`);
        return undefined;
    }
    if (section === "review") {
        subnav("da", "exam");
        const start = new URLSearchParams(window.location.hash.split("?")[1] || "").get("q");
        renderReview(await api("/career-process/exam/review"), { backHref: "#/plan/da/exam", backLabel: "Quay lại kết quả", start });
        return undefined;
    }
    if (section === "rank") section = "salary"; // 6.1: the old section name opens Tham khảo lương
    subnav("da", section);
    const key = SECTIONS.some(([id]) => id === section) ? section : "overview";
    if (key === "exam") await examResult();
    else if (key === "gap") await renderGap();
    else if (key === "salary") await renderSalary();
    else if (key === "roadmap") await renderRoadmap(rest);
    else if (key === "progress") await renderProgress();
    else await overview(run);
    // 5.44: a section's main page shows its hero and a row of buttons; each button opens one part.
    if (!(key === "roadmap" && rest)) keepDisclosed(key);
    return undefined;
}

/* --- Key information first, details on request (5.44 → 5.45). Each section shows its main block directly (no group
   below claims it); only the supporting blocks go behind the "Xem thêm" buttons. Matching is by each block's own class
   or action, not by its text, so it holds in English too. Unclaimed blocks (the main block, alerts, a running study
   session) stay visible above the buttons in their original order.
     overview: everything shown (5.49): skill table, JD card, reset
     exam:     everything shown (5.50): score card, next card, skill table, basis (closed)
     gap:      gap chart shown · detail, priority, other JDs behind buttons
     roadmap:  progress, next lesson and the weekly breakdown shown · final, older lessons behind buttons
     salary:   everything shown (6.1): market report, companies (each opens its postings)
     progress: due tasks shown · log behind a button --- */
const has = selector => element => Boolean(element.querySelector(selector));
const PANELS = {
    // 5.49: the whole section fits on one screen, so nothing hides behind a button.
    overview: [],
    // 5.85: score, next step and the skill table stay; the AI comment and the basis open from a button.
    exam: [
        { id: "notes", title: "Nhận xét và căn cứ", hint: "Nhận xét của AI và nguồn của kết quả", icon: "sparkles", match: el => el.matches(".rs-bottom") },
    ],
    gap: [
        { id: "detail", title: "Chi tiết và bằng chứng", hint: "Bảng mức, trọng số và bằng chứng từng kỹ năng", icon: "file", match: el => el.matches(".gap-card") && !el.matches(".gap-main") },
        { id: "priority", title: "Kỹ năng ưu tiên", hint: "Nên học gì trước và mức đáp ứng mục tiêu", icon: "target", match: el => el.matches(".gap-split") },
        { id: "trust", title: "Độ tin cậy đánh giá", hint: "Mức của bạn dựa trên bao nhiêu bài làm, loại kiểm tra nào", icon: "shield", match: el => el.id === "assessment-trust" },
        { id: "match", title: "So khớp với JD khác", hint: "Mức phù hợp của bạn với các JD đã duyệt", icon: "chart", match: el => el.id === "jd-matches" || el.matches("p.sub.small") },
    ],
    roadmap: [
        { id: "final", title: "Bài đánh giá tổng hợp", hint: "Bài đánh giá cuối lộ trình", icon: "trophy", match: el => el.matches(".jr-final") },
        { id: "other", title: "Bài chưa xếp và bài cũ", hint: "Hoạt động chưa xếp lịch, bài từ phiên bản trước", icon: "file", match: el => el.matches(".jr-unscheduled") },
    ],
    // 6.1: Tham khảo lương shows everything; the market report first, then the companies.
    salary: [],
    progress: [
        { id: "log", title: "Nhật ký và thay đổi kỹ năng", hint: "Hoạt động đã làm và các lần đổi mức", icon: "clock", match: el => el.matches(".rm-more, .rm-records") },
        { id: "settings", title: "Thiết lập nhắc", hint: "Bật tắt từng loại nhắc, chu kỳ ôn và múi giờ", icon: "filter", match: el => el.matches(".rm-settings") },
    ],
};
function keepDisclosed(key) {
    const apply = () => {
        const root = document.querySelector("#view > .stack");
        mountPlanAdvisor(root, key); // 5.47: the AI advisor strip stays in view, under the hero
        disclose(root, key, PANELS[key]);
    };
    apply();
    // A section that redraws itself (after an update) gets its buttons back; the watcher stops when the page changes.
    const view = document.getElementById("view");
    const here = window.location.hash.split("?")[0];
    const watcher = new MutationObserver(() => {
        if (window.location.hash.split("?")[0] !== here) { watcher.disconnect(); return; }
        const root = document.querySelector("#view > .stack");
        if (root && !root.dataset.disclosed && root.querySelector(":scope > .page-hero, :scope > .rs-hero, :scope > .ov-hero, :scope > .lt-hero")) apply();
    });
    watcher.observe(view, { childList: true });
}
