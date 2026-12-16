/** Learning Roadmap 2.0: overview, week, lesson (study timer, content, practice, checks) and the final assessment.
 * Every state shown here comes from the server: study time, the lesson's two states, scores and the verdict.
 * The browser only keeps a running clock between server replies and reports a heartbeat. */
import { alertBox, api, closeModal, confirmDialog, emptyView, esc, fmtDate, fmtDateTime, fmtHours, formData, openModal, register, safeUrl, setBar, setView, skillName, statusBadge, toast, withBusy } from "../core.js";
import { icon, skillIcon, skillTile, tile } from "../icons.js";
import { mountWorkspace } from "../workspaces.js";
import { renderExamRoom, renderGradingWait, renderReview } from "./exam.js";
import { startTour, wasSeen } from "../tour.js";
import { lessonContentView } from "../lesson-content.js";
import { mountProgressBoard } from "../progress-board.js";
import { askAssistant } from "../assistant.js";
import { aiPlanStrip, mountResourcePicks } from "../ai-coach.js";
import { expressiveHead } from "../faces.js";
import { translateText } from "../translate.js";

const BASE = "#/plan/da/roadmap";
// 6.8.4: the toolbar's "Tùy chọn" menu closes on a click elsewhere or on Escape, like any menu.
document.addEventListener("click", event => document.querySelectorAll("details.jr-more[open]").forEach(menu => { if (!menu.contains(event.target)) menu.removeAttribute("open"); }));
document.addEventListener("keydown", event => { if (event.key === "Escape") document.querySelectorAll("details.jr-more[open]").forEach(menu => menu.removeAttribute("open")); });
const REASONS = {
    NO_APPROVED_RESOURCE: "Thiếu học liệu", MISSING_PREREQUISITE: "Thiếu tiên quyết", INSUFFICIENT_HOURS: "Không đủ giờ", EXCEEDS_WEEKLY_BUDGET: "Vượt giờ mỗi tuần",
    MISSING_EVIDENCE: "Thiếu bằng chứng", OUTSIDE_CATALOG: "Ngoài danh mục", NO_ACTIVITY: "Chưa có học phần", INCOMPLETE_ACTIVITY: "Thiếu thông tin", ZERO_WEEKLY_HOURS: "Không có giờ học",
};
// [label, tone, icon] for the learning state; the review state is shown beside it, never merged into it.
const LEARNING = {
    NOT_STARTED: ["Chưa bắt đầu", "muted", "clock"], STUDYING: ["Đang học", "", "route"], PAUSED: ["Đã tạm dừng", "muted", "pause"],
    PENDING_CHECK: ["Chờ kiểm tra hoàn thành", "warn", "quiz"], NEEDS_REVIEW: ["Chưa đạt, cần học lại", "bad", "refresh"], COMPLETED: ["Đã hoàn thành", "good", "check"],
};
const REVIEW = { SCHEDULED: ["Đã lên lịch ôn tập", ""], DUE: ["Đến hạn ôn tập", "warn"], PASSED: ["Ôn tập đạt", "good"], RELEARN: ["Cần ôn tập lại", "bad"] };
const WEEK = { DONE: ["Hoàn thành", "good"], NEEDS_REVIEW: ["Cần học lại", "bad"], PENDING_CHECK: ["Chờ kiểm tra", "warn"], IN_PROGRESS: ["Đang học", ""], NOT_STARTED: ["Chưa bắt đầu", "muted"], ASSESSMENT: ["Đánh giá", ""] };
const RESOURCE_TYPES = { COURSE: "Khóa học", LECTURE: "Bài giảng", EXERCISE: "Bài tập", OFFICIAL_DOC: "Tài liệu chính thức", ARTICLE: "Bài viết", INTERNAL_GUIDE: "Hướng dẫn nội bộ", VIDEO: "Video" };
const PAUSE_REASONS = { INTERRUPTED: "Phiên tự tạm dừng vì trang bị đóng hoặc mất kết nối. Thời gian sau lần ghi nhận cuối không được tính.", LIMIT: "Phiên tự tạm dừng sau 4 giờ liên tục." };
const RULES = { SCORE: "Điểm tổng", CORE: "Kỹ năng cốt lõi", COVERAGE: "Mức đáp ứng JD", COMPLETE: "Làm đủ bài", CRITICAL: "Không lỗi trọng yếu" };

const badge = ([label, tone]) => `<span class="badge ${tone ? `badge-${tone}` : ""}">${esc(label)}</span>`;
// A check passed under the old one-step rule is not a failure: the level only needs confirming.
const learningBadge = (state, levelShort = false) => badge(levelShort ? ["Cần xác nhận mức", "warn"] : LEARNING[state] || LEARNING.NOT_STARTED);
const reviewBadge = (state, due) => (REVIEW[state] ? badge(state === "SCHEDULED" && due ? [`Ôn tập ${fmtDate(due)}`, ""] : REVIEW[state]) : "");
const pad = value => String(value).padStart(2, "0");
const clockText = seconds => `${pad(Math.floor(seconds / 3600))}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(Math.floor(seconds % 60))}`;
const duration = seconds => {
    if (seconds > 0 && seconds < 60) return "dưới 1 phút";
    const minutes = Math.round((seconds || 0) / 60);
    if (minutes < 60) return `${minutes} phút`;
    return `${Math.floor(minutes / 60)} giờ ${pad(minutes % 60)} phút`;
};
// 6.6: a week the AI arranged is named by its theme; otherwise by its skills.
const weekTitle = week => week.theme || week.topics.map(topic => skillName(topic.skill_code)).join(" · ") || "Bài đánh giá";
const sectionHead = (name, title, note, extra = "") => `<div class="rd-head">${tile(name, "brand", "tile-sm")}<div><h2>${title}</h2>${note ? `<p class="sub small">${note}</p>` : ""}</div>${extra}</div>`;
const crumbs = items => `<nav class="jr-crumbs" aria-label="Vị trí">${items.map(([label, href]) => (href ? `<a href="${href}">${esc(label)}</a>` : `<span aria-current="page">${esc(label)}</span>`)).join(`<span aria-hidden="true">/</span>`)}</nav>`;

/* ------------------------------------------------------------------ overview */

function weekTile(week) {
    const [label, tone] = week.overdue_days ? [`Trễ ${week.overdue_days} ngày`, "bad"] : WEEK[week.state] || WEEK.NOT_STARTED;
    return `<a class="card jr-week ${week.state === "DONE" ? "is-done" : ""} ${week.overdue_days ? "is-late" : ""}" href="${BASE}/week/${week.week_number}">
        <div class="row-between"><span class="eyebrow-label">Tuần ${week.week_number}</span>${badge([label, tone])}</div>
        <h3 ${week.theme ? "data-no-i18n" : ""}>${esc(weekTitle(week))}</h3>${week.goal ? `<span class="jr-ai-goal">${icon("sparkles")}<span>${esc(week.goal)}</span></span>` : ""}<span class="sub small">${fmtDate(week.start_date)} – ${fmtDate(week.end_date)}</span>
        <div class="jr-week-progress"><span class="meter"><span style="width:${week.percent}%"></span></span><span class="small"><strong>${week.lessons_done}/${week.lessons_total}</strong> bài · ${week.percent}%</span></div>
        <span class="jr-week-next">${week.next_lesson ? `${icon("route")}<span>Tiếp theo: ${esc(week.next_lesson.title)}</span>` : `${icon("check")}<span>Đã hoàn thành mọi bài của tuần</span>`}</span></a>`;
}

/** 5.71: today's study against the weekly budget. The minutes come from the server's split of the hours left this week. */
function todayLine(today) {
    if (!today) return "";
    const studied = today.studied_seconds ? `Hôm nay đã học ${duration(today.studied_seconds)}.` : "Hôm nay bạn chưa học.";
    let advice = "";
    if (today.suggested_minutes === null || today.suggested_minutes === undefined) advice = "";
    else if (today.week_left_minutes === 0) advice = "Bạn đã học đủ số giờ của tuần này.";
    else advice = `Nên học khoảng ${today.suggested_minutes} phút mỗi ngày còn lại để giữ đúng số giờ của tuần.`;
    return `<p class="jr-today">${icon("clock")}<span><strong>${studied}</strong> ${advice}</span></p>`;
}

/** 5.71/5.83/5.84: the study rhythm, from real study sessions, in a compact card: one line of figures, a small
 *  Monday-to-Sunday heatmap of the last four weeks, four small weekly bars, and the streak tip. */
function rhythmCard(rhythm) {
    if (!rhythm) return "";
    const tone = seconds => (!seconds ? 0 : seconds < 1800 ? 1 : seconds < 3600 ? 2 : 3);
    const calendar = rhythm.calendar || rhythm.days.map(day => ({ ...day, future: false, today: false }));
    const cell = day => {
        const label = `${fmtDate(day.date)}: ${day.future ? "chưa tới" : day.seconds ? duration(day.seconds) : "không học"}`;
        return `<span class="jr-rhythm-cell is-${day.future ? "future" : tone(day.seconds)} ${day.today ? "is-today" : ""}" title="${label}"><span class="sr-only">${label}</span></span>`;
    };
    const streak = rhythm.streak_days || 0;
    const tip = rhythm.studied_today
        ? ["good", "check", "Hôm nay bạn đã học, chuỗi được giữ."]
        : streak ? ["warn", "alert", `Học hôm nay để giữ chuỗi ${streak} ngày.`] : ["", "play", "Học hôm nay để bắt đầu chuỗi mới."];
    const budget = Number(rhythm.weekly_budget_hours) || 0;
    const weeks = rhythm.weeks || [];
    const top = Math.max(budget * 3600, ...weeks.map(week => week.seconds), 1);
    const bars = weeks.map(week => {
        const label = `${week.current ? "Tuần này" : `Tuần ${fmtDate(week.start)}`}: ${week.seconds ? duration(week.seconds) : "0 phút"}`;
        return `<span class="jr-rh-bar ${week.current ? "is-current" : ""}" title="${label}"><span style="height:${Math.max(week.seconds ? 8 : 0, Math.round((100 * week.seconds) / top))}%"></span><span class="sr-only">${label}</span></span>`;
    }).join("");
    const best = rhythm.best_day;
    return `<section class="card jr-rhythm">
        <div class="jr-rh-top"><span class="jr-rh-title">${icon("pulse")}<strong>Nhịp học 4 tuần qua</strong></span>
            <span class="jr-rh-figures"><span><b>${rhythm.active_days}</b> ngày có học</span><span class="${streak ? "is-hot" : ""}">${icon("trophy")}Chuỗi <b>${streak}</b></span><span>Dài nhất <b>${rhythm.longest_streak ?? streak}</b></span></span></div>
        <div class="jr-rh-body">
            <div class="jr-rhythm-cal"><div class="jr-rhythm-wd" aria-hidden="true">${["T2", "T3", "T4", "T5", "T6", "T7", "CN"].map(name => `<span>${name}</span>`).join("")}</div>
                <div class="jr-rhythm-grid" role="img" aria-label="${rhythm.active_days}/28">${calendar.map(cell).join("")}</div></div>
            ${bars ? `<div class="jr-rh-weeks"><span class="jr-rh-label">Từng tuần</span><span class="jr-rh-bars">${bars}</span>${budget ? `<span class="jr-rh-note">${fmtHours(budget)}/tuần</span>` : ""}</div>` : ""}
            <div class="jr-rh-side"><p class="jr-streak-tip ${tip[0] ? `is-${tip[0]}` : ""}">${icon(tip[1])}<span>${tip[2]}</span></p>
                <span>Tổng 28 ngày: <b>${duration(rhythm.total_seconds || 0)}</b></span>
                <span>Trung bình mỗi ngày có học: <b>${duration(rhythm.average_active_seconds || 0)}</b></span>
                ${best ? `<span>Ngày học nhiều nhất: <b>${fmtDate(best.date)}</b></span>` : ""}
                <span class="jr-rhythm-legend"><span>Ít</span>${[0, 1, 2, 3].map(level => `<span class="jr-rhythm-cell is-${level}"></span>`).join("")}<span>Nhiều</span></span></div>
        </div></section>`;
}

/** 5.70: the week that holds today. Hours come from the study sessions started this week, against the weekly budget. */
function thisWeekCard(week) {
    if (!week) return "";
    const hours = week.study_seconds / 3600;
    const budget = Number(week.budget_hours) || 0;
    const timePct = budget ? Math.min(100, Math.round((100 * hours) / budget)) : 0;
    const lessonPct = week.lessons_total ? Math.min(100, Math.round((100 * week.lessons_done) / week.lessons_total)) : 100;
    const left = week.lessons.filter(lesson => lesson.learning_state !== "COMPLETED");
    const allDone = left.length === 0;
    const when = week.is_past ? "Tuần cuối của lộ trình đã qua" : `Còn ${week.days_left} ngày`;
    const pillTone = week.is_past || week.days_left <= 1 ? "is-warn" : allDone ? "is-good" : "is-brand";
    return `<div class="jr-this-week">
        <div class="jr-wk-hero">
            <div class="jr-wk-meta">
                <div class="jr-wk-heading"><strong>Tuần ${week.week_number}</strong><span class="jr-sum-status ${pillTone}">${icon(allDone ? "check" : "clock")}<span>${when}</span></span></div>
                <span class="sub small">${fmtDate(week.start_date)} – ${fmtDate(week.end_date)}</span>
            </div>
            <a class="btn btn-secondary btn-sm" href="${BASE}/week/${week.week_number}"><span>Xem tuần</span>${icon("arrow")}</a>
        </div>
        <div class="jr-wk-tiles">
            <div class="jr-sum-tile">
                <span class="jr-sum-label">${icon("clock")}<span>Đã học tuần này</span></span>
                <strong>${duration(week.study_seconds)}${budget ? ` <small class="jr-wk-cap">/ ${fmtHours(budget)}</small>` : ""}</strong>
                <span class="meter jr-wk-meter" role="img" aria-label="${timePct}%"><span style="width:${timePct}%"></span></span>
            </div>
            <div class="jr-sum-tile ${allDone ? "is-good" : ""}">
                <span class="jr-sum-label">${icon("check")}<span>Bài đã đạt</span></span>
                <strong>${week.lessons_done}/${week.lessons_total}</strong>
                <span class="meter jr-wk-meter" role="img" aria-label="${lessonPct}%"><span style="width:${lessonPct}%"></span></span>
            </div>
        </div>
        ${left.length ? `<div class="jr-wk-list">${left.map(lesson => `<a class="jr-wk-item" href="${BASE}/lesson/${esc(lesson.activity_id)}"><span class="jr-wk-icon" aria-hidden="true">${skillIcon(lesson.target_skill)}</span><span class="jr-wk-title">${esc(lesson.title)}</span>${learningBadge(lesson.learning_state, lesson.level_short)}<span class="jr-wk-go" aria-hidden="true">${icon("arrow")}</span></a>`).join("")}</div>` : `<div class="jr-wk-done">${icon("check")}<span>Mọi bài của tuần này đã đạt bài kiểm tra.</span></div>`}
    </div>`;
}

/** 6.2: the final assessment as one panel: its state, the rules, the attempts so far and the one next action.
 *  Every value is the server's (status_for); nothing is decided here. */
function finalCard(final) {
    if (!final) return "";
    const rules = final.pass_rules || {};
    const graded = (final.attempts || []).filter(item => item.status === "GRADED");
    const last = graded[0];
    const waiting = !final.passed_attempt_id && !final.current && final.retake_at && new Date(final.retake_at) > new Date();
    let state;
    if (final.passed_attempt_id) state = ["good", "check", "Đã đạt", "Bạn đã đạt bài đánh giá tổng hợp theo JD đã chọn.", `<a class="btn btn-primary" href="${BASE}/final/result/${esc(final.passed_attempt_id)}">${icon("trophy")}<span>Xem kết quả hoàn thành</span></a>`];
    else if (final.current && final.current.status !== "IN_PROGRESS") state = ["info", "clock", "Đang chấm", "Bài đã nộp và đang được chấm. Kết quả sẽ có sau ít phút.", `<a class="btn btn-secondary" href="${BASE}/final/result/${esc(final.current.attempt_id)}">${icon("clock")}<span>Xem tiến trình chấm</span></a>`];
    else if (final.current) state = ["info", "play", "Đang làm", "Bạn đang làm bài đánh giá tổng hợp. Thời gian vẫn chạy khi bạn rời trang.", `<a class="btn btn-primary" href="#/final-exam">${icon("quiz")}<span>Tiếp tục làm bài</span></a>`];
    else if (waiting) state = ["warn", "clock", "Chờ làm lại", `Lần trước chưa đạt. Bạn có thể làm lại từ <strong>${fmtDateTime(final.retake_at)}</strong>; trong lúc chờ, hãy ôn phần còn thiếu.`, `<a class="btn btn-secondary" href="${BASE}/final">${icon("trophy")}<span>Xem bài đánh giá</span></a>`];
    else if (final.eligible) state = ["brand", "trophy", "Đã mở", "Bạn đã hoàn thành mọi bài học bắt buộc. Bài đánh giá tổng hợp đã mở.", `<a class="btn btn-primary" href="${BASE}/final">${icon("trophy")}<span>Làm bài đánh giá tổng hợp</span></a>`];
    else state = ["muted", "lock", "Chưa mở", `${esc(final.reason || "")} Bài mở khi mọi bài học đạt bài kiểm tra hoàn thành.`, ""];
    const [tone, name, label, sentence, action] = state;
    const fact = (factIcon, title, value, note = "") => `<div class="jr-fn-fact">${icon(factIcon)}<span>${title}</span><strong>${value}</strong>${note ? `<small>${note}</small>` : ""}</div>`;
    const attempts = graded.slice(0, 3).map(item => `<li><span>${fmtDateTime(item.submitted_at)}</span><b>${item.score ?? "—"}/100</b><span class="badge ${item.passed ? "badge-good" : "badge-warn"}">${item.passed ? "Đạt" : "Chưa đạt"}</span><a href="${BASE}/final/result/${esc(item.attempt_id)}">Xem</a></li>`).join("");
    return `<div class="jr-fn is-${tone}">
        <div class="jr-fn-state"><span class="jr-fn-badge">${icon(name)}<span>${label}</span></span><p>${sentence}</p></div>
        <div class="jr-fn-facts">
            ${fact("target", "Ngưỡng đạt", `${rules.score ?? "—"}/100`, rules.coverage ? `và đáp ứng ${rules.coverage}% JD` : "")}
            ${fact("quiz", "Số lần đã làm", graded.length, final.lessons_remaining ? `Còn ${final.lessons_remaining} bài học chưa đạt` : "")}
            ${fact("chart", "Điểm gần nhất", last ? `${last.score ?? "—"}/100` : "—", last ? fmtDate(last.submitted_at) : "Chưa làm lần nào")}
            ${fact("clock", "Chờ giữa hai lần", rules.retake_hours ? `${rules.retake_hours} giờ` : "—", "nếu lần trước chưa đạt")}
        </div>
        ${attempts ? `<div class="jr-fn-attempts"><span class="jr-fn-sub">Các lần làm gần đây</span><ul>${attempts}</ul></div>` : ""}
        <p class="jr-fn-note">${icon("info")}<span>Bài thực hành mô phỏng công việc theo JD đã chọn, chấm hoàn toàn bằng test case.</span></p>
        ${action ? `<div class="jr-fn-actions">${action}</div>` : ""}
    </div>`;
}

/** 6.2: the progress summary: a ring for the lessons passed, then four even tiles. The server's figures only. */
function summaryPanel(data) {
    const percent = Math.max(0, Math.min(100, Number(data.percent) || 0));
    const length = 2 * Math.PI * 42;
    const late = data.behind ? data.behind.days : 0;
    const finished = data.lessons_total && data.lessons_done === data.lessons_total;
    const planned = (Number(data.total_weeks) || 0) * (Number(data.weekly_hours_budget) || 0);
    const studiedPercent = planned ? Math.round((100 * (data.study_seconds || 0)) / (planned * 3600)) : null;
    const waiting = [data.due_reviews ? `${data.due_reviews} bài đến hạn ôn tập` : "", data.pending_completion_checks ? `${data.pending_completion_checks} bài chờ kiểm tra hoàn thành` : ""].filter(Boolean).join(" · ") || "Không có bài nào đang chờ";
    const tile = (tileIcon, label, value, note, tone = "") => `<div class="jr-sum-tile ${tone ? `is-${tone}` : ""}"><span class="jr-sum-label">${icon(tileIcon)}<span>${label}</span></span><strong>${value}</strong>${note ? `<small>${note}</small>` : ""}</div>`;
    const status = finished ? ["good", "check", "Đã hoàn thành mọi bài học"] : late ? ["warn", "alert", `Chậm lịch ${late} ngày`] : ["good", "check", "Đang đúng lịch"];
    return `<div class="jr-sum">
        <div class="jr-sum-hero">
            <div class="jr-sum-ring" role="img" aria-label="${percent}%"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="42" class="jr-sum-track"/><circle cx="50" cy="50" r="42" class="jr-sum-bar" stroke-dasharray="${(length * percent) / 100} ${length}"/></svg><div><strong>${percent}%</strong><span>tiến độ</span></div></div>
            <div class="jr-sum-text"><strong>${data.lessons_done}/${data.lessons_total} bài đã đạt bài kiểm tra hoàn thành</strong>
                <span class="sub small">Mục tiêu: <span${data.target?.source_type === "JD_USER" ? " data-no-i18n" : ""}>${esc(data.target?.name || "")}</span></span>
                <span class="jr-sum-status is-${status[0]}">${icon(status[1])}<span>${status[2]}</span></span></div>
        </div>
        <div class="jr-sum-tiles">
            ${tile("calendar", "Dự kiến hoàn thành", data.expected_end_date ? fmtDate(data.expected_end_date) : "—", `${data.total_weeks} tuần · ${data.weekly_hours_budget} giờ/tuần`)}
            ${tile("clock", "Đã học", duration(data.study_seconds), studiedPercent === null ? "" : `${studiedPercent}% so với ${planned} giờ dự kiến`)}
            ${tile("quiz", "Chờ kiểm tra lại", String(data.waiting_checks), esc(waiting), data.waiting_checks ? "warn" : "")}
            ${tile("alert", "Chậm lịch", late ? `${late} ngày` : "Không", late ? `${data.behind.lessons} bài chưa đạt ở tuần đã qua` : "Các tuần đã qua đều xong", late ? "warn" : "good")}
        </div>
        <p class="jr-sum-note">${icon("info")}<span>Thời gian học chỉ là tiến độ; mức năng lực chỉ thay đổi khi bạn đạt bài kiểm tra.</span></p>
    </div>`;
}

/** What the last re-plan changed, and the lessons it kept or no longer needs. Their history stays. */
function replanBlock(data) {
    const carried = data.carried_lessons || [];
    const retired = data.retired_lessons || [];
    const note = data.replanned_at ? alertBox("info", `<strong>Lộ trình đã được cập nhật ngày ${fmtDate(data.replanned_at)}.</strong> ${esc(data.change_reason || "")}`) : "";
    const carriedList = carried.length ? `<details class="card jr-unscheduled"><summary>${icon("check")}<span><strong>Đã hoàn thành ở phiên bản trước (${carried.length})</strong><span class="sub small">Các bài này vẫn tính vào tiến độ, lịch ôn tập và lịch sử được giữ nguyên.</span></span>${icon("arrow")}</summary>
        <ul class="task-list">${carried.map(item => `<li class="jr-lesson is-completed"><span class="lesson-dot" aria-hidden="true">${icon("check")}</span><div class="lesson-body"><a class="lesson-title" href="${BASE}/lesson/${esc(item.activity_id)}">${esc(item.title)}</a><span class="lesson-meta"><span>${esc(skillName(item.target_skill))}</span>${item.review_due_at ? `<span>Kiểm tra lại ${fmtDate(item.review_due_at)}</span>` : ""}</span></div><div class="jr-lesson-badges">${learningBadge(item.learning_state)}${reviewBadge(item.review_state, item.review_due_at)}</div></li>`).join("")}</ul></details>` : "";
    const retiredList = retired.length ? `<details class="card jr-unscheduled"><summary>${icon("info")}<span><strong>Không còn trong lộ trình (${retired.length})</strong><span class="sub small">Bài được bỏ khi cập nhật lộ trình. Thời gian đã học và kết quả cũ vẫn được lưu.</span></span>${icon("arrow")}</summary>
        <ul class="rules">${retired.map(item => `<li><strong>${esc(item.title)}</strong>: ${esc(item.reason)}</li>`).join("")}</ul></details>` : "";
    return note + carriedList + retiredList;
}

function unscheduledBlock(items) {
    if (!items?.length) return "";
    return `<details class="card jr-unscheduled"><summary>${icon("alert")}<span><strong>Chưa xếp được (${items.length})</strong><span class="sub small">Không có hoạt động nào bị bỏ âm thầm; lý do được ghi cho từng hoạt động.</span></span>${icon("arrow")}</summary>
        <div class="table-wrap plan-table"><table><thead><tr><th>Hoạt động</th><th>Lý do</th><th>Chi tiết</th></tr></thead><tbody>${items.map(item => `<tr><td>${esc(item.title)}</td><td class="nowrap"><span class="badge badge-warn">${esc(REASONS[item.reason_code] || item.reason_code)}</span></td><td class="small">${esc(item.reason)}${item.self_study?.length ? `<span class="self-study"><strong>Học liệu tự học gợi ý</strong>${item.self_study.map(link => `<a href="${esc(safeUrl(link.url))}" target="_blank" rel="noopener noreferrer"><span data-no-i18n>${esc(link.title)}</span> · ${esc(link.provider)}</a>`).join("")}<span class="sub">Tự học, không xếp lịch và không tính là bằng chứng năng lực.</span></span>` : ""}</td></tr>`).join("")}</tbody></table></div></details>`;
}

/** 5.74: the parts of the overview that open from the toolbar, each in a dialog. Same content and data as before. */
function overviewPanels(data) {
    const next = data.next_lesson;
    const panels = {};
    panels.next = ["target", "Bài học tiếp theo", next
        ? `<div class="jr-metric jr-next-detail"><strong class="jr-next-title">${esc(next.title)}</strong><span class="sub small">Tuần ${next.week_number} · ${esc(skillName(next.target_skill))}</span>${whereToLearn(next)}${todayLine(data.today)}
            <div class="row jr-next-actions"><a class="btn btn-primary btn-sm" href="${BASE}/lesson/${esc(next.activity_id)}?start=1">${icon("play")}<span>Bắt đầu học ngay</span></a><a class="btn btn-secondary btn-sm" href="${BASE}/lesson/${esc(next.activity_id)}">Mở bài học</a></div></div>
            ${data.meets_deadline === false ? `<p class="meta">${icon("alert")}<span>Một số hoạt động chưa xếp kịp thời hạn; xem nút Chưa xếp được.</span></p>` : ""}`
        : `<div class="jr-fn is-good"><div class="jr-fn-state"><span class="jr-fn-badge">${icon("check")}<span>Đã xong mọi bài</span></span><p>Mọi bài học trong lộ trình đã đạt bài kiểm tra hoàn thành. Bước tiếp theo là bài đánh giá tổng hợp.</p></div>
            ${data.final ? `<div class="jr-fn-actions"><button class="btn btn-primary" type="button" data-act="jr-panel" data-panel="final">${icon("trophy")}<span>Xem bài đánh giá tổng hợp</span></button></div>` : ""}</div>`, "Bài đầu tiên chưa đạt theo thứ tự lộ trình"];
    panels.summary = ["chart", "Tổng quan tiến độ", summaryPanel(data), "Bài đã đạt, thời gian học và lịch của lộ trình"];
    if (data.this_week) panels.week = ["calendar", "Tuần này", thisWeekCard(data.this_week), "Giờ học và bài của tuần đang diễn ra"];
    if (data.behind) panels.behind = ["alert", "Chậm lịch", `${alertBox("warn", `<strong>Bạn đang chậm so với lịch:</strong> ${data.behind.weeks} tuần đã qua ngày kết thúc mà còn ${data.behind.lessons} bài chưa đạt (trễ nhất ${data.behind.days} ngày). Ngày dự kiến hoàn thành không còn đúng nếu giữ lịch cũ.`)}<div class="row"><button class="btn btn-primary btn-sm" type="button" data-act="replan">${icon("calendar")}<span>Dời lịch từ hôm nay</span></button></div>`, "Các tuần đã qua mà còn bài chưa đạt"];
    if (data.final) panels.final = ["trophy", "Bài đánh giá tổng hợp", finalCard(data.final), "Bài cuối lộ trình, mô phỏng công việc theo JD"];
    // In a dialog the lists are what was asked for, so they open already expanded.
    const expanded = html => html.replace(/<details /g, "<details open ");
    if (data.unscheduled?.length) panels.unscheduled = ["alert", "Chưa xếp được", expanded(unscheduledBlock(data.unscheduled)), "Hoạt động không xếp kịp vào lịch, kèm lý do"];
    const history = expanded(replanBlock(data));
    if (history) panels.history = ["refresh", "Lịch sử cập nhật lộ trình", history, "Những gì thay đổi khi lộ trình được lập lại"];
    return panels;
}

/** Mandatory final-assessment AI banner or course-completion celebration on the Roadmap overview. */
function finalStageBanner(data) {
    const final = data.final;
    if (!final || !final.eligible) return "";
    if (final.passed_attempt_id) {
        return `<section class="card jr-congrats"><span class="jr-congrats-bot" aria-hidden="true">${expressiveHead("celebrate", "jr-congrats-head")}</span><div><span class="eyebrow-label">${icon("sparkles")}<span>Trợ lý AI · Hoàn thành khóa học</span></span><h2>Chúc mừng! Bạn đã đạt Bài đánh giá tổng hợp và hoàn thành lộ trình học tập.</h2><p>Toàn bộ các bài học tuần và bài kiểm tra tổng quát cuối khóa theo JD đã được hoàn tất.</p>
            <div class="row"><a class="btn btn-primary btn-sm" href="${BASE}/final/result/${esc(final.passed_attempt_id)}">${icon("trophy")}<span>Xem tổng kết khóa học</span></a><a class="btn btn-secondary btn-sm" href="#/report">${icon("file")}<span>Báo cáo năng lực</span></a><button type="button" class="btn btn-ghost btn-sm" data-act="final-journey-ai">${icon("sparkles")}<span>Nhờ Trợ lý AI tổng kết hành trình</span></button></div></div></section>`;
    }
    if (final.current) {
        const inProgress = final.current.status === "IN_PROGRESS";
        return `<section class="card jr-final-gate"><span class="jr-congrats-bot is-brand" aria-hidden="true">${expressiveHead("encouraging", "jr-congrats-head")}</span><div class="jr-final-gate-body"><span class="eyebrow-label">${icon("sparkles")}<span>Trợ lý AI · Bước bắt buộc cuối khóa</span></span>
            <h2>${inProgress ? "Bạn đang thực hiện Bài đánh giá tổng hợp cuối khóa" : "Bài đánh giá tổng hợp đang được chấm"}</h2>
            <p>${inProgress ? "Hãy hoàn thành và nộp bài để kết thúc khóa học. Thời gian làm bài vẫn đang chạy." : "Hệ thống đang chấm bài làm của bạn. Kết quả hoàn thành lộ trình sẽ mở ngay sau khi chấm xong."}</p>
            <div class="row"><a class="btn btn-primary btn-sm" href="${inProgress ? "#/final-exam" : `${BASE}/final/result/${esc(final.current.attempt_id)}`}">${icon(inProgress ? "play" : "clock")}<span>${inProgress ? "Tiếp tục làm bài" : "Xem tiến trình chấm"}</span></a></div></div></section>`;
    }
    const graded = (final.attempts || []).filter(item => item.status === "GRADED");
    const lastFailed = graded[0];
    if (lastFailed) {
        const waiting = final.retake_at && new Date(final.retake_at) > new Date();
        return `<section class="card jr-final-gate is-retry"><span class="jr-congrats-bot is-warn" aria-hidden="true">${expressiveHead("encouraging", "jr-congrats-head")}</span><div class="jr-final-gate-body"><span class="eyebrow-label">${icon("sparkles")}<span>Trợ lý AI · Tiếp tục lộ trình</span></span>
            <h2>Chưa đạt Bài đánh giá tổng hợp (${lastFailed.score ?? "—"}/100) — Tiếp tục ôn tập trên lộ trình</h2>
            <p>Bài đánh giá tổng hợp là điều kiện bắt buộc để hoàn thành lộ trình học tập. Hãy xem lại các kỹ năng chưa đạt, ôn tập thêm ở các tuần học bên dưới rồi làm lại${waiting ? ` từ <strong>${fmtDateTime(final.retake_at)}</strong>` : ""}.</p>
            <div class="row"><a class="btn btn-secondary btn-sm" href="${BASE}/final/result/${esc(lastFailed.attempt_id)}">${icon("file")}<span>Xem chi tiết chỗ chưa đạt</span></a>${final.can_start ? `<a class="btn btn-primary btn-sm" href="${BASE}/final">${icon("trophy")}<span>Làm lại bài đánh giá</span></a>` : ""}<button type="button" class="btn btn-ghost btn-sm" data-act="final-prep-ai">${icon("sparkles")}<span>Nhờ AI gợi ý phần cần ôn</span></button></div></div></section>`;
    }
    const rules = final.pass_rules || {};
    return `<section class="card jr-final-gate"><span class="jr-congrats-bot is-brand" aria-hidden="true">${expressiveHead("proud", "jr-congrats-head")}</span><div class="jr-final-gate-body"><span class="eyebrow-label">${icon("sparkles")}<span>Trợ lý AI · Bước bắt buộc cuối khóa</span></span>
        <h2>Bạn đã hoàn thành tất cả các bài học! Hãy làm Bài đánh giá tổng hợp để kết thúc khóa học.</h2>
        <p>Bài đánh giá tổng hợp là bước bắt buộc cuối cùng (đạt từ ${rules.score ?? 70}/100 và đáp ứng ${rules.coverage ?? 80}% trọng số JD). Nếu đạt, lộ trình học tập chính thức hoàn thành; nếu chưa đạt, bạn tiếp tục ôn tập trên lộ trình.</p>
        <div class="row"><a class="btn btn-primary btn-sm" href="${BASE}/final">${icon("trophy")}<span>Làm bài đánh giá tổng hợp</span></a><button type="button" class="btn btn-secondary btn-sm" data-act="jr-panel" data-panel="final">${icon("info")}<span>Xem điều kiện đạt</span></button><button type="button" class="btn btn-ghost btn-sm" data-act="final-prep-ai">${icon("sparkles")}<span>Nhờ AI ôn trọng tâm trước khi thi</span></button></div></div></section>`;
}

async function overviewPage() {
    const data = await api("/me/journey");
    if (!data) {
        setView(`<div class="card">${emptyView("Chưa có lộ trình", "Lộ trình được tạo ở bước cuối của Quy trình Career Adapt.")}</div>`);
        return;
    }
    const next = data.next_lesson;
    const panels = overviewPanels(data);
    const button = (key, tone = "btn-secondary", label = null, extra = "") => panels[key]
        ? `<button class="btn ${tone} btn-sm" type="button" data-act="jr-panel" data-panel="${key}" ${extra}>${icon(panels[key][0])}<span>${label || panels[key][1]}</span></button>` : "";
    // 6.8.4: what is not used every day sits in one "Tùy chọn" menu, so the toolbar keeps the next lesson and this week.
    const menuItem = (key, label = null) => panels[key]
        ? `<button class="jr-more-item" type="button" data-act="jr-panel" data-panel="${key}">${icon(panels[key][0])}<span>${label || panels[key][1]}</span></button>` : "";
    const session = data.current_session;
    const sessionChip = session ? `<a class="btn btn-sm jr-session-chip ${session.status === "RUNNING" ? "is-running" : ""}" href="${BASE}/lesson/${esc(session.activity_id)}">${icon(session.status === "RUNNING" ? "clock" : "pause")}<span>${session.status === "RUNNING" ? "Đang bấm giờ" : "Phiên đang tạm dừng"}</span><span class="jr-session-time" data-session-clock data-elapsed="${session.elapsed_seconds}" data-running="${session.status === "RUNNING" ? 1 : 0}">${clockText(session.elapsed_seconds)}</span></a>` : "";
    const allLessonsDone = Boolean(data.lessons_total && data.lessons_done === data.lessons_total);
    const courseDone = Boolean(data.roadmap_completed || data.final?.passed_attempt_id);
    const toolbarHeadline = courseDone
        ? "Đã hoàn thành lộ trình học tập · 100%"
        : allLessonsDone
            ? `Đã xong ${data.lessons_done}/${data.lessons_total} bài học · Chờ Bài đánh giá tổng hợp (bắt buộc)`
            : `${data.lessons_done}/${data.lessons_total} bài đã đạt · ${data.percent}%`;
    const primaryAction = courseDone
        ? `<a class="btn btn-primary btn-sm" href="${BASE}/final/result/${esc(data.final.passed_attempt_id)}">${icon("trophy")}<span>Tổng kết khóa học</span></a>`
        : allLessonsDone
            ? `<a class="btn btn-primary btn-sm" href="${data.final?.current?.status === "IN_PROGRESS" ? "#/final-exam" : `${BASE}/final`}">${icon("trophy")}<span>Làm bài đánh giá tổng hợp</span></a>`
            : button("next", "btn-primary");
    setView(`<div class="stack">
        <section class="card jr-toolbar">
            <div class="jr-toolbar-head"><div><span class="eyebrow-label">Lộ trình học tập</span><strong>${toolbarHeadline}</strong>
                <span class="sub small"><span>${data.total_weeks} tuần · ${data.weekly_hours_budget} giờ/tuần</span>${data.expected_end_date ? ` · <span>Dự kiến xong ${fmtDate(data.expected_end_date)}</span>` : ""}</span></div>
                <span class="meter jr-toolbar-meter ${courseDone ? "is-good" : ""}" role="img" aria-label="${data.percent}%"><span style="width:${data.percent}%"></span></span></div>
            <div class="jr-toolbar-btns">
                ${next ? `<button class="btn btn-primary btn-sm jr-next" type="button" data-act="jr-panel" data-panel="next">${icon("play")}<span>Học tiếp:</span><span class="jr-next-title">${esc(next.title)}</span></button>` : primaryAction}
                ${sessionChip}${button("week")}
                <button class="btn btn-secondary btn-sm" type="button" data-act="pb-open">${icon("trophy")}<span>Bảng xếp hạng</span></button>
                ${data.behind ? button("behind", "btn-secondary jr-btn-warn", `Chậm lịch ${data.behind.days} ngày`) : ""}
                <details class="jr-more"><summary class="btn btn-secondary btn-sm">${icon("grid")}<span>Tùy chọn</span>${data.unscheduled?.length ? `<span class="jr-more-dot" aria-label="Có hoạt động chưa xếp được"></span>` : ""}</summary>
                    <div class="jr-more-menu">${menuItem("summary")}${menuItem("final")}${data.unscheduled?.length ? menuItem("unscheduled", `Chưa xếp được (${data.unscheduled.length})`) : ""}${menuItem("history")}
                        <button class="jr-more-item" type="button" data-act="replan">${icon("refresh")}<span>Cập nhật lộ trình</span></button></div></details>
            </div>
        </section>
        ${finalStageBanner(data)}
        ${aiPlanStrip(data)}
        <section class="stack-sm">${sectionHead("calendar", "Các tuần học", "", `<span class="badge badge-muted">${data.total_weeks} tuần · ${data.lessons_total} bài</span>`)}
            ${data.weeks.length ? `<div class="jr-weeks">${data.weeks.map(weekTile).join("")}</div>` : `<div class="card">${emptyView("Không có bài học cần xếp", "Bạn đã đạt mục tiêu trên các kỹ năng đã đo, hoặc xem nút Chưa xếp được.")}</div>`}</section>
        ${rhythmCard(data.rhythm)}</div>`);
    startSessionClocks();
    const moreDetails = document.querySelector(".jr-more");
    moreDetails?.addEventListener("toggle", () => {
        if (!moreDetails.open) return;
        const menu = moreDetails.querySelector(".jr-more-menu");
        const card = moreDetails.closest(".jr-toolbar");
        if (!menu || !card) return;
        moreDetails.classList.remove("is-right");
        const btnRect = moreDetails.getBoundingClientRect();
        const cardRect = card.getBoundingClientRect();
        const menuWidth = menu.getBoundingClientRect().width || 240;
        const rightLimit = Math.min(cardRect.right, window.innerWidth - 12);
        const fitsRight = btnRect.left + menuWidth <= rightLimit;
        const fitsLeft = btnRect.right - menuWidth >= Math.max(cardRect.left, 12);
        moreDetails.classList.toggle("is-right", !fitsRight && fitsLeft);
    });
    register({
        actions: {
            "jr-panel": element => {
                element.closest("details")?.removeAttribute("open");
                const panel = panels[element.dataset.panel];
                if (!panel) return;
                const [name, title, body, subtitle] = panel;
                // 6.2: one header for every dialog (icon, title, what it shows, close), no separate footer.
                openModal(`<div class="jr-modal is-${esc(element.dataset.panel)}"><div class="jr-modal-head">${tile(name, "brand")}<div><h2>${title}</h2>${subtitle ? `<p class="sub small">${subtitle}</p>` : ""}</div>
                    <button class="icon-btn jr-modal-close" type="button" data-close-modal aria-label="Đóng"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
                    <div class="jr-modal-body">${body}</div></div>`, { wide: true });
            },
            "pb-open": element => {
                element.closest("details")?.removeAttribute("open");
                openModal(`<div class="jr-modal is-board"><div class="jr-modal-head">${tile("trophy", "brand")}<div><h2>Bảng xếp hạng học tập</h2></div>
                    <button class="icon-btn jr-modal-close" type="button" data-close-modal aria-label="Đóng"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
                    <div class="jr-modal-body"><div id="pb-slot"></div></div></div>`, { wide: true });
                mountProgressBoard(document.getElementById("pb-slot")); // 6.1: compared on how people study, not on skill levels
            },
            "final-journey-ai": () => { const label = translateText("Tổng hợp hành trình của tôi"); askAssistant(label, "journey_report", label); },
            "final-prep-ai": () => {
                const prompt = translateText("Tôi đã hoàn thành tất cả các bài học trong lộ trình và chuẩn bị làm Bài đánh giá tổng hợp bắt buộc cuối khóa. Hãy tóm tắt các kỹ năng trọng tâm theo JD của tôi và những điểm cần lưu ý trước khi thi.");
                askAssistant(prompt, null, translateText("Ôn trọng tâm trước bài cuối khóa"));
            },
            replan: async element => {
                element.closest("details")?.removeAttribute("open");
                if (!(await confirmDialog("Cập nhật lộ trình?", "Các bài còn lại được xếp lại từ hôm nay theo mức đã xác thực hiện tại. Bài đã hoàn thành, thời gian học, lịch ôn tập và lịch sử được giữ nguyên; phiên bản cũ vẫn lưu trong lịch sử lộ trình.", { confirmLabel: "Cập nhật" }))) return;
                await withBusy(element, async () => {
                    const result = await api("/me/journey/replan", { method: "POST" });
                    toast(result.message, "good");
                    overviewPage();
                });
            },
        },
    });
}

/** Where to learn (5.66): the lesson's first approved resources as links, and how many more are on the lesson page. */
function whereToLearn(lesson) {
    const list = lesson.resources || [];
    if (!list.length) return `<span class="jr-where is-none">${icon("info")}<span>Chưa có học liệu đã duyệt cho bài này</span></span>`;
    const more = (lesson.resources_total || list.length) - list.length;
    return `<span class="jr-where">${icon("book")}<span class="jr-where-label">Học ở đâu:</span>${list.map(item => `<a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer" title="${esc(RESOURCE_TYPES[item.resource_type] || "")}${item.estimated_minutes ? ` · ≈ ${item.estimated_minutes} phút` : ""}"><span data-no-i18n>${esc(item.title)}</span><small>${esc(item.provider || "")}</small></a>`).join("")}${more > 0 ? `<a class="jr-where-more" href="${BASE}/lesson/${esc(lesson.activity_id)}?tab=resources">+${more} học liệu</a>` : ""}</span>`;
}

/* ------------------------------------------------------------------ week */

function lessonRow(lesson) {
    const [, , name] = LEARNING[lesson.learning_state] || LEARNING.NOT_STARTED;
    const stateSlug = (lesson.learning_state || "NOT_STARTED").toLowerCase().replace("_", "-");
    const split = lesson.total_segments > 1 ? `<span class="jr-lchip">Phần ${lesson.segment}/${lesson.total_segments}</span>` : "";
    const cta = lesson.learning_state === "COMPLETED"
        ? `<a class="btn btn-secondary btn-sm jr-lesson-cta" href="${BASE}/lesson/${esc(lesson.activity_id)}">${icon("check")}<span>Xem lại bài</span></a>`
        : (lesson.learning_state === "STUDYING" || lesson.learning_state === "PAUSED" || lesson.study_seconds > 0)
            ? `<a class="btn btn-primary btn-sm jr-lesson-cta" href="${BASE}/lesson/${esc(lesson.activity_id)}">${icon("play")}<span>Tiếp tục học</span></a>`
            : `<a class="btn btn-primary btn-sm jr-lesson-cta" href="${BASE}/lesson/${esc(lesson.activity_id)}"><span>Mở bài</span>${icon("arrow")}</a>`;
    return `<li class="jr-lesson jr-week-lesson is-${stateSlug}"><span class="lesson-dot" aria-hidden="true">${icon(name)}</span>
        <div class="lesson-body"><a class="lesson-title" href="${BASE}/lesson/${esc(lesson.activity_id)}">${esc(lesson.title)}</a>
            <div class="jr-lesson-chips">
                <span class="jr-lchip is-level">${icon("target")}<span>Mức ${lesson.target_level}</span></span>
                <span class="jr-lchip">${icon("clock")}<span>Dự kiến ${fmtHours(lesson.estimated_hours)}</span></span>
                ${split}
                <span class="jr-lchip ${lesson.study_seconds ? "is-active" : ""}"><span>Đã học ${duration(lesson.study_seconds)}</span></span>
                ${lesson.review_due_at ? `<span class="jr-lchip is-warn">${icon("calendar")}<span>Kiểm tra lại ${fmtDate(lesson.review_due_at)}</span></span>` : ""}
            </div>
            ${lesson.ai_reason ? `<div class="jr-ai-reason">${icon("sparkles")}<span data-no-i18n>${esc(lesson.ai_reason)}</span></div>` : ""}
            ${whereToLearn(lesson)}
        </div>
        <div class="jr-lesson-side">
            <div class="jr-lesson-badges">${learningBadge(lesson.learning_state, lesson.level_short)}${reviewBadge(lesson.review_state, lesson.review_due_at)}</div>
            <div class="lesson-bar" title="Thời gian đã học so với dự kiến">
                <div class="jr-lbar-top"><span>Tiến độ giờ học</span><strong>${lesson.time_percent || 0}%</strong></div>
                <span class="meter"><span style="width:${lesson.time_percent || 0}%"></span></span>
            </div>
            ${cta}
        </div></li>`;
}

async function weekPage(number) {
    const week = await api(`/me/journey/weeks/${number}`);
    const firstOpen = week.topics.findIndex(topic => topic.lessons.some(lesson => lesson.learning_state !== "COMPLETED"));
    const allLessons = week.topics.flatMap(topic => topic.lessons);
    const studiedSeconds = allLessons.reduce((sum, item) => sum + (Number(item.study_seconds) || 0), 0);
    const pct = Math.max(0, Math.min(100, Number(week.percent) || 0));
    const ringLen = 2 * Math.PI * 26;
    const [stateLabel, stateTone] = week.overdue_days ? [`Trễ ${week.overdue_days} ngày`, "bad"] : (WEEK[week.state] || WEEK.NOT_STARTED);
    const heroTone = week.state === "DONE" ? "is-done" : week.overdue_days ? "is-late" : "";
    const skillNames = week.topics.map(t => skillName(t.skill_code)).filter(Boolean);
    const topicSummary = week.topics.length > 1 ? `${week.topics.length} chủ đề · ${skillNames.join(", ")}` : (skillNames[0] || `${week.topics.length} chủ đề`);
    const goalLine = week.goal
        ? [icon("sparkles"), esc(week.goal), true]
        : (week.objectives.length ? [icon("target"), esc(week.objectives.join(" · ")), false] : null);
    const switcher = (week.all_weeks || []).length
        ? `<nav class="jr-week-pills" aria-label="Chuyển nhanh giữa các tuần">${week.previous_week ? `<a class="jr-wpill is-nav" href="${BASE}/week/${week.previous_week}" aria-label="Tuần ${week.previous_week}">←</a>` : ""}${(week.all_weeks || []).map(item => `<a class="jr-wpill ${item.week_number === week.week_number ? "is-current" : ""} ${item.state === "DONE" ? "is-done" : ""} ${item.overdue_days ? "is-late" : ""}" href="${BASE}/week/${item.week_number}" ${item.week_number === week.week_number ? 'aria-current="page"' : ""} title="Tuần ${item.week_number}">${window.i18n?.getLang() === "en" ? "W" : "T"}${item.week_number}</a>`).join("")}${week.next_week ? `<a class="jr-wpill is-nav" href="${BASE}/week/${week.next_week}" aria-label="Tuần ${week.next_week}">→</a>` : ""}</nav>`
        : "";
    setView(`<div class="stack jr-week-page">
        <div class="jr-week-topbar">${crumbs([["Lộ trình học tập", BASE], [`Tuần ${week.week_number}`]])}${switcher}</div>
        <section class="card jr-week-head ${heroTone}">
            <div class="jr-wh-top">
                <div class="jr-wh-main">
                    <span class="jr-wh-icon" aria-hidden="true">${icon(week.state === "DONE" ? "check" : "calendar")}</span>
                    <div class="jr-wh-title-wrap">
                        <div class="jr-wh-eyebrow">
                            <span class="jr-wh-kicker">Tuần ${week.week_number}/${week.weeks_total}</span>
                            <span class="jr-wh-dates">${icon("calendar")}<span>${fmtDate(week.start_date)} – ${fmtDate(week.end_date)}</span></span>
                            <span class="jr-wh-status is-${stateTone || "info"}">${esc(stateLabel)}</span>
                        </div>
                        <h2 ${week.theme ? "data-no-i18n" : ""}>${esc(weekTitle(week))}</h2>
                        <div class="jr-wh-chips">
                            <span class="jr-wh-chip ${pct === 100 ? "is-good" : ""}">${icon("check")}<span><strong>${week.lessons_done}/${week.lessons_total}</strong> bài đạt</span></span>
                            <span class="jr-wh-chip">${icon("clock")}<span><strong>${duration(studiedSeconds)}</strong> / ${fmtHours(week.allocated_hours)}</span></span>
                            <span class="jr-wh-chip">${icon("grid")}<span>${esc(topicSummary)}</span></span>
                        </div>
                    </div>
                </div>
                <div class="jr-wh-side">
                    <div class="jr-wh-ring ${week.state === "DONE" ? "is-done" : ""}" role="img" aria-label="${pct}%"><svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="26" class="jr-wh-ring-track"/><circle cx="32" cy="32" r="26" class="jr-wh-ring-bar" stroke-dasharray="${(ringLen * pct) / 100} ${ringLen}"/></svg><strong>${pct}%</strong></div>
                    ${week.next_lesson ? `<a class="btn btn-light btn-sm jr-wh-cta" href="${BASE}/lesson/${esc(week.next_lesson.activity_id)}">${icon("play")}<span>${studiedSeconds > 0 ? "Tiếp tục học" : "Bắt đầu học"}</span></a>` : ""}
                </div>
            </div>
            ${goalLine ? `<div class="jr-wh-goal-strip">${goalLine[0]}<strong>Mục tiêu:</strong><span>${goalLine[1]}</span></div>` : ""}
        </section>
        ${week.topics.map((topic, index) => {
        const done = topic.lessons.filter(lesson => lesson.learning_state === "COMPLETED").length;
        const topicHours = topic.lessons.reduce((sum, item) => sum + (Number(item.estimated_hours) || 0), 0);
        const topicPct = topic.lessons.length ? Math.round((100 * done) / topic.lessons.length) : 0;
        const topicDone = Boolean(topic.lessons.length && done === topic.lessons.length);
        return `<details class="card jr-topic ${topicDone ? "is-done" : ""}" ${index === Math.max(firstOpen, 0) ? "open" : ""}><summary>${skillTile(topic.skill_code, "jr-topic-tile")}<span><strong>Chủ đề ${index + 1}: ${esc(skillName(topic.skill_code))}</strong><span class="sub small">${done}/${topic.lessons.length} bài đã hoàn thành${topicHours ? ` · Dự kiến ${fmtHours(topicHours)}` : ""}</span></span><span class="badge ${topicDone ? "badge-good" : "badge-muted"} jr-topic-badge">${topicDone ? "Hoàn thành" : `${done}/${topic.lessons.length} bài · ${topicPct}%`}</span><span class="jr-topic-chevron" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></span></summary>
                <ul class="task-list jr-topic-lessons">${topic.lessons.map(lessonRow).join("")}</ul></details>`;
    }).join("")}
        ${week.assessments.length ? alertBox("info", `Tuần này có bài đánh giá để tạo bằng chứng cho: ${esc(week.assessments.flatMap(item => item.skills || []).map(skillName).join(", "))}.`) : ""}
        <div class="row-between jr-pager jr-week-pager">${week.previous_week ? `<a class="btn btn-secondary btn-sm" href="${BASE}/week/${week.previous_week}">← Tuần ${week.previous_week}</a>` : `<a class="btn btn-ghost btn-sm" href="${BASE}">← Về tổng quan lộ trình</a>`}<span class="jr-week-pos">Tuần ${week.week_number} / ${week.weeks_total}</span>${week.next_week ? `<a class="btn btn-secondary btn-sm" href="${BASE}/week/${week.next_week}">Tuần ${week.next_week} →</a>` : `<a class="btn btn-ghost btn-sm" href="${BASE}">Xem tổng quan lộ trình →</a>`}</div></div>`);
}

/* ------------------------------------------------------------------ lesson */

let clockTimer = null;

/** Every element marked as a session clock counts on from the server's last value. */
function startSessionClocks() {
    clearInterval(clockTimer);
    const started = Date.now();
    const draw = () => document.querySelectorAll("[data-session-clock]").forEach(element => {
        const base = Number(element.dataset.elapsed || 0);
        element.textContent = clockText(element.dataset.running === "1" ? base + Math.floor((Date.now() - started) / 1000) : base);
    });
    draw();
    clockTimer = setInterval(draw, 1000);
    register({ cleanup: () => clearInterval(clockTimer) });
}

function historyList(items, empty, row) {
    return items.length ? `<ul class="feed">${items.map(row).join("")}</ul>` : `<p class="sub small">${esc(empty)}</p>`;
}

/** 5.78: the study clock, the top part of the lesson's side panel. */
function timerCard(detail) {
    const { state } = detail;
    const own = state.session;
    const other = detail.current_session && detail.current_session.activity_id !== detail.activity.activity_id && detail.current_session.status === "RUNNING" ? detail.current_session : null;
    const running = own?.status === "RUNNING";
    const total = state.study_seconds;
    let actions;
    if (running) actions = `<button class="btn btn-secondary" data-act="study" data-action="pause">${icon("pause")}<span>Tạm dừng</span></button><button class="btn btn-ghost" data-act="study-end">${icon("stop")}<span>Kết thúc</span></button>`;
    else if (own) actions = `<button class="btn btn-primary" data-act="study" data-action="resume">${icon("play")}<span>Tiếp tục học</span></button><button class="btn btn-ghost" data-act="study-end">${icon("stop")}<span>Kết thúc</span></button>`;
    else actions = `<button class="btn btn-primary" data-act="study-start">${icon("play")}<span>${total ? "Học tiếp" : "Bắt đầu học"}</span></button>`;
    return `<section class="jr-panel-part jr-timer ${running ? "is-running" : ""}" id="jr-timer">
        <div class="jr-panel-head"><span class="jr-panel-title">${icon("clock")}<span>Đồng hồ học</span></span>${own ? statusBadge(own.status) : badge(["Chưa chạy", "muted"])}</div>
        <div class="jr-clock" data-session-clock data-elapsed="${own ? own.elapsed_seconds : 0}" data-running="${running ? 1 : 0}" role="timer" aria-live="off" aria-label="Phiên hiện tại">${clockText(own ? own.elapsed_seconds : 0)}</div>
        ${own?.pause_reason && PAUSE_REASONS[own.pause_reason] ? alertBox("warn", esc(PAUSE_REASONS[own.pause_reason])) : ""}
        ${other ? alertBox("info", `Đang bấm giờ bài <a href="${BASE}/lesson/${esc(other.activity_id)}">${esc(other.activity_title)}</a>; bắt đầu bài này sẽ tạm dừng bài kia.`) : ""}
        <div class="jr-timer-actions">${actions}</div>
        <div class="jr-timer-total"><div class="jr-timer-line"><span>Đã học</span><strong><span>${duration(total)}</span> / <span>${fmtHours(state.estimated_hours)}</span></strong></div><span class="meter"><span style="width:${state.time_percent}%"></span></span></div>
        <span class="jr-cycle" title="${state.cycle_locked ? "Tính từ khi đạt bài kiểm tra hoàn thành; đã chốt" : "Bạn chọn khi bấm Bắt đầu học"}">${icon("calendar")}<span>${state.cycle_locked ? `Ôn lại sau ${state.review_cycle_days} ngày khi đạt` : "Chọn lịch ôn khi bắt đầu"}</span></span></section>`;
}

/** 5.78: the completion check, the bottom part of the side panel: one short line for its state and one button. */
function completionCard(detail) {
    const { state } = detail;
    const latest = state.latest_check;
    let body;
    const practicalNote = state.target_level > (state.confirm_level ?? state.target_level)
        ? `<p class="jr-check-note">${icon("info")}<span>Mức ${state.target_level} được xác nhận ở bài đánh giá cuối lộ trình.</span></p>` : "";
    if (state.learning_state === "COMPLETED") {
        body = `<p class="jr-check-line is-good">${icon("check")}<span>Đã đạt ${latest?.score ?? "—"}/100</span></p><a class="btn btn-secondary btn-sm" href="#/mini/${esc(latest.micro_id)}">Xem kết quả</a>${practicalNote}`;
    } else if (state.open_check_id && state.learning_state === "PENDING_CHECK") {
        body = `<p class="jr-check-line">${icon("quiz")}<span>Bài kiểm tra đang mở</span></p><a class="btn btn-primary btn-sm" href="#/mini/${esc(state.open_check_id)}">${icon("quiz")}<span>Tiếp tục làm bài</span></a>`;
    } else if (state.learning_state === "NEEDS_REVIEW" && state.level_short && !state.open_check_id) {
        body = `<p class="jr-check-line is-warn">${icon("alert")}<span>Cần xác nhận mức ${state.confirm_level ?? state.target_level} (mức hiện tại ${state.skill_level ?? 0})</span></p>
            <button class="btn btn-primary btn-sm" data-act="check">${icon("quiz")}<span>Làm bài xác nhận</span></button>`;
    } else if (state.learning_state === "NEEDS_REVIEW") {
        body = `<p class="jr-check-line is-warn">${icon("alert")}<span>Lần trước ${latest?.score ?? "—"}/100, chưa đạt</span></p>
            <div class="jr-check-actions">${state.retry_at && !state.open_check_id
                ? `<span class="jr-check-note">${icon("clock")}<span>Mở lại lúc ${fmtDateTime(state.retry_at)}</span></span>`
                : `<button class="btn btn-primary btn-sm" data-act="check">${icon("refresh")}<span>${state.open_check_id ? "Tiếp tục làm lại" : "Làm lại"}</span></button>`}${latest ? `<a class="btn btn-ghost btn-sm" href="#/mini/${esc(latest.micro_id)}">Xem phần sai</a>` : ""}</div>`;
    } else {
        body = `<p class="jr-check-line ${state.time_reached ? "is-good" : ""}">${icon(state.time_reached ? "check" : "info")}<span>${state.time_reached ? "Đã đủ giờ, làm bài ngay" : "Làm sớm được nếu đã tự tin"}</span></p>
            <button class="btn ${state.time_reached ? "btn-primary" : "btn-secondary"} btn-sm" data-act="check">${icon("quiz")}<span>Làm bài kiểm tra</span></button>`;
    }
    return `<section class="jr-panel-part jr-side"><div class="jr-panel-head"><span class="jr-panel-title">${icon("quiz")}<span>Kiểm tra hoàn thành</span></span><span class="badge badge-info">Đạt từ 80/100</span></div>${body}</section>`;
}

function reviewCard(detail) {
    const { state } = detail;
    const latest = detail.reviews.find(item => ["PASSED", "FAILED"].includes(item.status));
    let body;
    if (state.review_state === "DUE") {
        body = `${alertBox("warn", "<strong>Đến hạn ôn tập.</strong> Bài ôn tập ngắn dùng câu hỏi tương đương, không lặp nguyên câu cũ.")}${state.review_micro_id ? `<a class="btn btn-primary btn-sm" href="#/mini/${esc(state.review_micro_id)}">${icon("quiz")}<span>Làm bài ôn tập</span></a>` : '<p class="sub small">Bài ôn tập đang được tạo, hãy tải lại sau ít phút.</p>'}`;
    } else if (state.review_state === "SCHEDULED") {
        body = `<p>Ôn tập vào <strong>${fmtDateTime(state.review_due_at)}</strong>. Đến hạn, hệ thống nhắc và mở bài ôn tập.</p>`;
    } else if (state.review_state === "RELEARN") {
        body = `${alertBox("bad", `<strong>Lần ôn tập gần nhất chưa đạt</strong> (${latest?.score ?? "—"}/100). ${latest?.weak_topics?.length ? `Cần củng cố: ${esc(latest.weak_topics.join(", "))}.` : ""} Kết quả này không hạ mức năng lực đã xác thực.`)}
            <button class="btn btn-primary btn-sm" data-act="reschedule">${icon("calendar")}<span>Đã ôn lại, đặt lịch kiểm tra</span></button>`;
    } else if (state.review_state === "PASSED") {
        body = alertBox("good", `<strong>Ôn tập đạt</strong> (${latest?.score ?? "—"}/100).`);
    } else {
        body = `<p class="sub small">Lịch ôn tập bắt đầu đếm khi bạn đạt bài kiểm tra hoàn thành.</p>`;
    }
    return `<section class="card jr-side">${sectionHead("refresh", "Ôn tập định kỳ", "Theo dõi khả năng ghi nhớ, không tự hạ mức năng lực.")}${body}</section>`;
}

function practicePane(detail) {
    if (!detail.practice.length) return `<div class="card">${emptyView("Chưa có bài thực hành", "Bài học này chưa có bài thực hành riêng.")}</div>`;
    return detail.practice.map(item => `<section class="card stack-sm jr-practice" data-exercise="${esc(item.exercise_id)}">
        <div class="jr-practice-head"><h3>${icon("code")}<span>${esc(item.title)}</span></h3><span class="jr-practice-tags">${item.latest ? `<span class="badge ${item.latest.score === 100 ? "badge-good" : "badge-warn"}">Lần gần nhất ${item.latest.score}/100</span>` : ""}<span class="badge badge-muted">≈ ${item.minutes} phút</span><span class="badge badge-info">Tự luyện, không tính điểm</span></span></div>
        <p class="exam-prompt">${esc(item.prompt)}</p>
        <div class="jr-practice-tools"><button type="button" class="btn btn-ghost btn-sm" data-act="practice-data" data-id="${esc(item.exercise_id)}">${icon("database")}<span>Dữ liệu mẫu</span></button><button type="button" class="btn btn-ghost btn-sm" data-act="practice-criteria" data-id="${esc(item.exercise_id)}">${icon("check")}<span>Tiêu chí chấm</span><span class="badge badge-muted" data-no-i18n>${item.checks.length}</span></button></div>
        <div data-practice-workspace></div>
        <div class="jr-practice-foot"><div data-practice-result>${item.latest ? practiceResult(item.latest) : ""}</div><button class="btn btn-primary btn-sm" data-act="practice-check" data-id="${esc(item.exercise_id)}">${icon("check")}<span>Kiểm tra bài làm</span></button></div></section>`).join("");
}

/** 5.80: what used to sit open under each exercise, now shown on request. */
function practiceDialog(item, kind) {
    const body = kind === "data"
        ? `<p class="sub small">Bảng <code>orders_raw</code>, tệp <code>orders.csv</code>.</p><div class="dataset"><table><thead><tr>${item.dataset.columns.map(column => `<th>${esc(column)}</th>`).join("")}</tr></thead><tbody>${item.dataset.rows.map(row => `<tr>${row.map(cell => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
        : `<ul class="jr-criteria">${item.checks.map(text => `<li>${icon("check")}<span>${esc(text)}</span></li>`).join("")}</ul><p class="sub small">Bài thực hành chỉ để tự kiểm tra, không phải bằng chứng năng lực.</p>`;
    openModal(`<div class="jr-modal"><h2 class="h-ic">${icon(kind === "data" ? "database" : "check")}<span>${kind === "data" ? "Dữ liệu mẫu" : "Tiêu chí chấm"}</span></h2><p class="sub">${esc(item.title)}</p><div class="jr-modal-body">${body}</div><div class="modal-actions"><button class="btn btn-secondary" type="button" data-close-modal>Đóng</button></div></div>`, { wide: kind === "data" });
}

function practiceResult(result) {
    return `<div class="jr-practice-result"><strong>${result.score}/100</strong><ul class="stack-sm">${result.cases.map(item => `<li class="case ${item.passed ? "is-pass" : "is-fail"}"><span class="case-mark" aria-hidden="true">${item.passed ? "✓" : "✕"}</span><div><span>${esc(item.description)}</span><span class="sub small nowrap">${item.passed ? item.points : 0}/${item.points} điểm</span></div></li>`).join("")}</ul></div>`;
}

// 5.75: three tabs. "Bài cần học" holds the content and the resources that used to be two tabs; old links with
// ?tab=content or ?tab=resources open it.
const TABS = [["overview", "Bài cần học", "book"], ["practice", "Thực hành", "code"], ["progress", "Tiến độ", "clock"]];

function lessonPane(detail, tab) {
    const { state } = detail;
    if (tab === "practice") return practicePane(detail);
    if (tab === "progress") return progressPane(detail);
    return studyList(detail);
}

/** 5.79: the four histories of a lesson, shown in a dialog from the Progress tab. [icon, title, list html, count]. */
function progressLists(detail) {
    const { state } = detail;
    const sessions = historyList(detail.sessions, "Chưa có phiên học nào.", item => `<li><div><strong class="small">${fmtDateTime(item.started_at)}</strong><span class="sub small">${duration(item.elapsed_seconds)} · ${esc(item.status === "ENDED" ? "Đã kết thúc" : item.status === "RUNNING" ? "Đang chạy" : "Tạm dừng")}${item.pause_reason === "INTERRUPTED" ? " · tự dừng do gián đoạn" : ""}</span></div></li>`);
    const checks = historyList(detail.checks, "Chưa làm bài kiểm tra.", item => `<li><div><a class="small" href="#/mini/${esc(item.micro_id)}"><strong>Lần ${item.attempt_no ?? "—"}</strong></a><span class="sub small">${item.score === null || item.score === undefined ? "Chưa nộp" : `${item.score}/100`} · ${fmtDateTime(item.submitted_at || item.created_at)}</span></div>${statusBadge(item.status)}</li>`);
    const reviews = historyList(detail.reviews, "Chưa có lần ôn tập nào.", item => `<li><div><a class="small" href="#/mini/${esc(item.micro_id)}"><strong>${fmtDate(item.due_at)}</strong></a><span class="sub small">${item.score === null || item.score === undefined ? "Chưa làm" : `${item.score}/100`}${item.weak_topics?.length ? ` · cần củng cố: ${esc(item.weak_topics.join(", "))}` : ""}</span></div>${statusBadge(item.status)}</li>`);
    const lists = {
        sessions: ["clock", "Các phiên học", sessions, detail.sessions.length],
        checks: ["quiz", "Lịch sử kiểm tra", checks, state.graded_attempts ?? detail.checks.length],
        reviews: ["refresh", "Lịch sử ôn tập", reviews, detail.reviews.length],
    };
    if (detail.mistakes?.length) lists.mistakes = ["alert", "Lỗi đã mắc", mistakesCard(detail.mistakes), detail.mistakes.length];
    return lists;
}

/** 5.79: the Progress tab. Three figures always shown; the review box only when there is something to do now. */
function progressPane(detail) {
    const { state } = detail;
    const graded = detail.checks.filter(item => item.score !== null && item.score !== undefined);
    const best = graded.length ? Math.max(...graded.map(item => item.score)) : null;
    const review = { DUE: ["Đến hạn ôn tập", "warn"], RELEARN: ["Cần ôn lại", "bad"], PASSED: ["Ôn tập đạt", "good"], SCHEDULED: [state.review_due_at ? `Ôn ngày ${fmtDate(state.review_due_at)}` : "Đã lên lịch", ""] }[state.review_state] || ["Chưa bắt đầu", "muted"];
    const tile = (name, label, value, note, tone = "") => `<div class="jr-pg-tile ${tone ? `is-${tone}` : ""}"><span class="jr-pg-label">${icon(name)}<span>${label}</span></span><strong>${value}</strong>${note ? `<span class="sub small">${note}</span>` : ""}</div>`;
    const lists = progressLists(detail);
    const buttons = Object.entries(lists).map(([key, [name, title, , count]]) => `<button type="button" class="btn btn-secondary btn-sm" data-act="progress-list" data-list="${key}">${icon(name)}<span>${title}</span><span class="badge badge-muted" data-no-i18n>${count}</span></button>`).join("");
    const needsReview = ["DUE", "RELEARN"].includes(state.review_state);
    return `<section class="card jr-pg">
        <div class="jr-pg-tiles">
            ${tile("clock", "Thời gian học", `<span>${duration(state.study_seconds)}</span>`, `<span>${state.time_percent || 0}% dự kiến</span>`)}
            ${tile("quiz", "Kiểm tra", best === null ? "Chưa làm" : `${best}/100`, graded.length ? `<span>Cao nhất · ${graded.length} lần</span>` : "", best === null ? "" : best >= 80 ? "good" : "warn")}
            ${tile("refresh", "Ôn tập", esc(review[0]), "", review[1])}
        </div>
        <div class="jr-pg-more"><span class="sub small">Xem chi tiết</span><div class="jr-pg-buttons">${buttons}</div></div></section>
        ${needsReview ? reviewCard(detail) : ""}`;
}

/** 5.75: the lesson as a list of what to study, in order. Each item is one approved resource with a link that opens it
 *  in a new tab and a mark for "studied". What the lesson must cover is one short line above the list. */
function studyList(detail) {
    const { activity } = detail;
    const usable = detail.resources.filter(item => item.available);
    const seen = usable.filter(item => marks(detail).has(item.resource_id)).length;
    const goals = activity.learning_objectives || [];
    const before = detail.prerequisites.filter(item => item.learning_state !== "COMPLETED");
    const item = (resource, index) => {
        const done = marks(detail).has(resource.resource_id);
        return `<li class="jr-study ${done ? "is-done" : ""}"><span class="jr-study-no" aria-hidden="true">${done ? icon("check") : index + 1}</span>
            <div class="jr-study-body"><a class="jr-study-title" href="${safeUrl(resource.url)}" target="_blank" rel="noopener noreferrer" data-no-i18n>${esc(resource.title)}</a>
                <span class="jr-study-meta"><span class="jr-chip" data-no-i18n>${icon("link")}${esc(resource.provider)}</span><span class="jr-chip">${icon("book")}${esc(RESOURCE_TYPES[resource.resource_type] || resource.resource_type)}</span><span class="jr-chip">${icon("clock")}≈ ${duration((resource.estimated_minutes || 0) * 60)}</span><span class="jr-chip">${resource.language === "vi" ? "Tiếng Việt" : "Tiếng Anh"}</span></span>
                ${resource.learning_outcome ? `<span class="jr-study-outcome">${icon("target")}<span>${esc(resource.learning_outcome)}</span></span>` : ""}</div>
            <div class="jr-study-actions"><a class="btn ${done ? "btn-secondary" : "btn-primary"} btn-sm" href="${safeUrl(resource.url)}" target="_blank" rel="noopener noreferrer">${icon("book")}<span>Học</span></a>
                <button type="button" class="jr-mark ${done ? "is-on" : ""}" data-act="mark-resource" data-id="${esc(resource.resource_id)}" aria-pressed="${done}">${icon("check")}<span>${done ? "Đã xem" : "Đánh dấu đã xem"}</span></button></div></li>`;
    };
    const percent = usable.length ? Math.round((100 * seen) / usable.length) : 0;
    // 6.0: the lesson text written by the AI and approved by an administrator comes first, when there is one.
    return `${lessonContentView(detail.lesson_content)}<section class="card ai-res" id="ai-res" hidden aria-live="polite"></section><section class="card jr-study-list">${sectionHead("book", "Các bài cần học", usable.length ? `Đã xem ${seen}/${usable.length} học liệu đã duyệt` : "")}
        ${usable.length ? `<span class="meter jr-study-meter" role="img" aria-label="${percent}%"><span style="width:${percent}%"></span></span>` : ""}
        ${goals.length ? `<div class="jr-goals"><strong>Cần nắm</strong><span class="jr-goal-tags">${goals.map(text => `<span class="jr-goal">${icon("check")}<span>${esc(text)}</span></span>`).join("")}</span></div>` : ""}
        ${before.length ? `<p class="meta">${icon("alert")}<span>Nên học trước: ${before.map(entry => `<a href="${BASE}/lesson/${esc(entry.activity_id)}">${esc(entry.title)}</a>`).join(", ")}</span></p>` : ""}
        ${usable.length ? `<ol class="jr-study-items">${usable.map(item).join("")}</ol>` : emptyView("Chưa có học liệu đã duyệt", "Bài này chưa có học liệu đạt kiểm duyệt. Bạn có thể tìm trong mục Học liệu hoặc hỏi Trợ lý.")}
        <p class="meta">${icon("quiz")}<span>Học xong các bài trên, bấm Làm bài kiểm tra hoàn thành ở bên phải. Đạt từ 80/100 là hoàn thành bài.</span></p></section>
        <details class="card jr-note-fold" ${detail.note ? "open" : ""}><summary><span class="jr-note-icon">${icon("pen")}</span><span class="jr-note-title">Ghi chú của tôi</span><span class="badge ${detail.note ? "badge-good" : "badge-muted"}">${detail.note ? "Đã có ghi chú" : "Chưa có ghi chú"}</span><span class="jr-note-chevron">${icon("arrow")}</span></summary>${noteCard(detail)}</details>`;
}

const marks = detail => new Set(detail.resource_marks || []);

/** 5.71: the learner's own notes on this lesson, saved on the server a moment after they stop typing. */
function noteCard(detail) {
    const note = detail.note;
    const length = (note?.body || "").length;
    return `<div class="jr-note"><p class="jr-note-hint">${icon("lock")}<span>Chỉ bạn xem được. Ghi lại ý chính, câu lệnh hay lỗi hay gặp để ôn lại.</span></p>
        <textarea class="textarea" id="jr-note" rows="4" maxlength="${detail.note_max_chars}" placeholder="Ví dụ: HAVING lọc sau GROUP BY, WHERE lọc trước.">${esc(note?.body || "")}</textarea>
        <div class="jr-note-foot"><span class="jr-note-state" id="jr-note-state">${note?.updated_at ? `Đã lưu lúc ${fmtDateTime(note.updated_at)}` : "Ghi chú được lưu tự động."}</span><span class="jr-note-count" id="jr-note-count" data-no-i18n>${length}/${detail.note_max_chars}</span></div></div>`;
}

/** 5.72: the lesson guide. Each step lights up a part of this page; it opens once by itself and from the Hướng dẫn button. */
function lessonGuideSteps() {
    return [
        {
            title: "Cách học một bài", center: true,
            html: `<p>Mỗi bài học là một danh sách học liệu cần học, xếp theo thứ tự. Học lần lượt rồi làm bài kiểm tra.</p><div class="tour-flow"><span>${icon("play")}<em>Bắt đầu và bấm giờ</em></span><span>${icon("book")}<em>Học theo học liệu</em></span><span>${icon("quiz")}<em>Kiểm tra 80/100</em></span><span>${icon("refresh")}<em>Ôn tập định kỳ</em></span></div>`
        },
        { title: "Các bài cần học", targets: [".jr-study-list"], html: "<p>Bấm Học để mở học liệu ở tab mới. Học xong một mục, bấm Đánh dấu đã xem để theo dõi mình đã đi tới đâu.</p>" },
        { title: "Đồng hồ học", targets: ["#jr-timer"], html: "<p>Bấm giờ khi học để biết mình đã học bao lâu. Bấm Tạm dừng khi nghỉ. Đóng trang hay mất mạng thì phiên tự dừng ở lần ghi nhận cuối.</p><p class=\"tour-note\">Thời gian học chỉ là tiến độ, không làm thay đổi mức năng lực.</p>" },
        { title: "Kiểm tra hoàn thành", targets: [".jr-aside .jr-side"], html: "<p>Khi đã học xong, làm bài kiểm tra của bài học. Đạt từ 80/100 thì bài được tính là hoàn thành. Chưa đạt thì ôn lại rồi làm lại, lịch sử vẫn được giữ.</p>" },
        { title: "Thực hành và Tiến độ", targets: [".jr-tabs"], html: "<p>Thực hành: viết và chạy SQL, Python ngay trên trang để tự kiểm tra. Tiến độ: các phiên học, lần kiểm tra, lịch ôn tập và lỗi đã mắc.</p>" },
        { title: "Bạn đã sẵn sàng!", center: true, final: { label: "Bắt đầu học" }, html: "<p>Muốn xem lại hướng dẫn này, bấm nút Hướng dẫn ở đầu trang bài học.</p>" },
    ];
}

/** The checks this learner failed in their newest graded practical answer of this skill (server list, read only). */
function mistakesCard(mistakes) {
    if (!mistakes?.length) return "";
    const row = item => `<li><div><strong>${esc(item.check)}</strong>${item.related ? ' <span class="badge">Gần với bài này</span>' : ""}
        <span class="sub small">${esc(item.source)} · ${esc(item.topic || "")} · ${esc(fmtDate(item.submitted_at))}</span>
        ${item.blank ? '<span class="sub small">Bạn đã bỏ trống câu này.</span>' : item.answer_gave ? `<span class="sub small">Bài làm khi đó: ${esc(item.answer_gave)}</span>` : ""}</div></li>`;
    return `<section class="card stack-sm jr-mistakes">${sectionHead("alert", "Lỗi bạn đã mắc ở kỹ năng này", "Từ bài làm có chạy test case gần nhất. Học bài này để sửa đúng những chỗ đó.")}
        <ul class="jr-mistake-list">${mistakes.map(row).join("")}</ul></section>`;
}

function cycleModal(detail, onChosen) {
    const presets = detail.review_presets;
    openModal(`<h2 class="h-ic">${icon("calendar")}<span>Chọn thời gian kiểm tra lại</span></h2><p class="sub">${esc(detail.activity.title)}</p>
        <form data-form="cycle" class="stack" style="margin-top:12px"><div class="seg" role="radiogroup" aria-label="Thời gian kiểm tra lại">${presets.map((days, index) => `<label class="seg-option"><input type="radio" name="preset" value="${days}" ${index === 2 ? "checked" : ""}>${icon("calendar")}<span>${days} ngày</span></label>`).join("")}<label class="seg-option"><input type="radio" name="preset" value="custom">${icon("pen")}<span>Tùy chỉnh</span></label></div>
        <label class="field" data-custom hidden><span>Số ngày (${detail.review_limits.min}-${detail.review_limits.max})</span><input class="input" type="number" name="custom" min="${detail.review_limits.min}" max="${detail.review_limits.max}" value="10"></label>
        <div class="hint-box">${icon("info")}<span>Ngày kiểm tra lại được tính từ lúc bạn đạt bài kiểm tra hoàn thành. Sau khi bắt đầu học, lựa chọn này được chốt và không đổi được.</span></div>
        <div class="modal-actions"><button class="btn btn-secondary" type="button" data-close-modal>Hủy</button><button class="btn btn-primary" type="submit">${icon("play")}<span>Chốt và bắt đầu học</span></button></div></form>`);
    const form = document.querySelector('form[data-form="cycle"]');
    form.addEventListener("change", () => { form.querySelector("[data-custom]").hidden = formData(form).preset !== "custom"; });
    register({
        forms: {
            cycle: async element => {
                const values = formData(element);
                const days = Number(values.preset === "custom" ? values.custom : values.preset);
                if (!Number.isInteger(days) || days < detail.review_limits.min || days > detail.review_limits.max) { toast(`Hãy nhập từ ${detail.review_limits.min} đến ${detail.review_limits.max} ngày.`, "bad"); return; }
                closeModal();
                await onChosen(days);
            },
        },
    });
}

// Timers and listeners of the lesson on screen; a re-render or leaving the page stops them first.
let stopLesson = () => { };

async function lessonPage(activityId, tab = "overview", startNow = false) {
    stopLesson();
    const detail = await api(`/me/journey/lessons/${encodeURIComponent(activityId)}`);
    const { activity, state } = detail;
    const week = detail.weeks[0];
    const workspaceState = {};
    const answers = {};
    setView(`<div class="stack">${crumbs([["Lộ trình học tập", BASE], ...(week ? [[`Tuần ${week}`, `${BASE}/week/${week}`]] : []), [activity.title]])}
        <section class="card jr-lesson-head"><div class="jr-lesson-title">${tile("book", "brand")}<div><span class="eyebrow-label">${esc(skillName(activity.target_skill))} · Mức ${activity.target_level}</span><h2>${esc(activity.title)}</h2>
            <div class="row">${learningBadge(state.learning_state, state.level_short)}${reviewBadge(state.review_state, state.review_due_at)}<span class="meta">${icon("clock")}<span>Dự kiến ${fmtHours(activity.estimated_hours)}</span></span></div></div>
            <button class="btn btn-ghost btn-sm jr-guide-btn" type="button" data-act="lesson-guide">${icon("info")}<span>Hướng dẫn</span></button></div></section>
        <div class="jr-lesson-grid"><div class="stack">
            <div class="tabs jr-tabs" role="tablist">${TABS.map(([id, label, name]) => `<button type="button" role="tab" class="tab ${id === tab ? "is-active" : ""}" aria-selected="${id === tab}" data-act="tab" data-tab="${id}">${icon(name)}<span>${label}</span></button>`).join("")}</div>
            <div id="jr-pane" class="stack">${lessonPane(detail, tab)}</div>
            <div class="row-between jr-pager">${detail.previous_lesson ? `<a class="btn btn-secondary btn-sm" href="${BASE}/lesson/${esc(detail.previous_lesson)}">← Bài trước</a>` : "<span></span>"}${detail.next_lesson ? `<a class="btn btn-secondary btn-sm" href="${BASE}/lesson/${esc(detail.next_lesson)}">Bài tiếp theo →</a>` : ""}</div>
        </div><aside class="stack jr-aside"><div class="card jr-panel">${timerCard(detail)}${completionCard(detail)}</div></aside></div></div>`);
    startSessionClocks();
    if (tab === "practice") mountPractice(detail, workspaceState, answers);
    mountResourcePicks(document.getElementById("ai-res"), activityId); // 6.6: only on the study tab, where the box exists

    // Heartbeat while the page is open; the server decides what counts.
    const session = state.session;
    if (session?.status === "RUNNING") {
        const send = async () => {
            try {
                const result = await api(`/me/study/${session.session_id}`, { method: "POST", body: { action: "heartbeat" } });
                if (result.session.status !== "RUNNING") { toast("Phiên học đã tạm dừng.", "bad"); lessonPage(activityId, tab); }
            } catch { /* Offline: the server pauses the session at the last heartbeat it received. */ }
        };
        const beat = setInterval(send, (session.heartbeat_seconds || 60) * 1000);
        const onVisible = () => { if (!document.hidden) send(); };
        document.addEventListener("visibilitychange", onVisible);
        window.addEventListener("online", send);
        stopLesson = () => { clearInterval(beat); clearInterval(clockTimer); document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("online", send); stopLesson = () => { }; };
    } else {
        stopLesson = () => { clearInterval(clockTimer); stopLesson = () => { }; };
    }
    const reload = () => lessonPage(activityId, tab);
    // 5.71: the note saves itself a moment after typing stops. The pane can be redrawn (marking a resource), so the
    // box is wired again after each redraw, and text not yet saved is sent first.
    let flushNote = async () => { };
    const wireNote = () => {
        const noteBox = document.getElementById("jr-note");
        if (!noteBox) { flushNote = async () => { }; return; }
        let timer = null;
        let saved = noteBox.value;
        const save = async () => {
            clearTimeout(timer);
            if (noteBox.value === saved) return;
            const text = noteBox.value;
            const label = document.getElementById("jr-note-state");
            try {
                const result = await api(`/me/journey/lessons/${encodeURIComponent(activityId)}/note`, { method: "PUT", body: { body: text } });
                saved = text;
                detail.note = result.updated_at ? result : null;
                if (label) label.textContent = result.updated_at ? `Đã lưu lúc ${fmtDateTime(result.updated_at)}` : "Đã xóa ghi chú.";
                const badge = document.querySelector(".jr-note-fold .badge");
                if (badge) {
                    badge.textContent = result.updated_at ? "Đã có ghi chú" : "Chưa có ghi chú";
                    badge.className = `badge ${result.updated_at ? "badge-good" : "badge-muted"}`;
                }
            } catch (error) {
                if (label) label.textContent = `Chưa lưu được: ${error.message}`;
            }
        };
        noteBox.addEventListener("input", () => {
            clearTimeout(timer);
            document.getElementById("jr-note-state").textContent = "Đang lưu...";
            const count = document.getElementById("jr-note-count");
            if (count) count.textContent = `${noteBox.value.length}/${noteBox.maxLength}`;
            timer = setTimeout(save, 900);
        });
        noteBox.addEventListener("blur", save);
        flushNote = save;
    };
    wireNote();
    const stopTimers = stopLesson;
    stopLesson = () => { flushNote(); stopTimers(); };
    const startStudy = async (days, switching = false) => {
        try {
            await api("/me/study/start", { method: "POST", body: { activity_id: activityId, review_cycle_days: days ?? null, switch: switching } });
            toast("Đã bắt đầu phiên học.", "good");
            reload();
        } catch (error) {
            if (error.status === 409 && !switching && /đang bấm giờ/.test(error.message)) {
                if (await confirmDialog("Chuyển sang bài này?", `${error.message} Bài kia sẽ được tạm dừng và giữ nguyên thời gian đã học.`, { confirmLabel: "Tạm dừng bài kia và bắt đầu" })) await startStudy(days, true);
                return;
            }
            toast(error.message, "bad");
        }
    };
    register({
        cleanup: () => stopLesson(),
        actions: {
            tab: element => lessonPage(activityId, element.dataset.tab),
            "practice-data": element => { const item = detail.practice.find(entry => entry.exercise_id === element.dataset.id); if (item) practiceDialog(item, "data"); },
            "practice-criteria": element => { const item = detail.practice.find(entry => entry.exercise_id === element.dataset.id); if (item) practiceDialog(item, "criteria"); },
            "progress-list": element => {
                const entry = progressLists(detail)[element.dataset.list];
                if (!entry) return;
                const [name, title, body] = entry;
                openModal(`<div class="jr-modal"><h2 class="h-ic">${icon(name)}<span>${title}</span></h2><div class="jr-modal-body">${body}</div><div class="modal-actions"><button class="btn btn-secondary" type="button" data-close-modal>Đóng</button></div></div>`, { wide: true });
            },
            "lesson-guide": async element => {
                if (tab !== "overview") { await lessonPage(activityId, "overview"); }
                startTour(element, { steps: lessonGuideSteps(), name: "lesson" });
            },
            "mark-resource": element => withBusy(element, async () => {
                const on = element.getAttribute("aria-pressed") !== "true";
                const result = await api(`/me/journey/lessons/${encodeURIComponent(activityId)}/resources/${encodeURIComponent(element.dataset.id)}`, { method: "POST", body: { done: on } });
                await flushNote();
                detail.resource_marks = result.resource_marks;
                document.getElementById("jr-pane").innerHTML = lessonPane(detail, tab);
                mountResourcePicks(document.getElementById("ai-res"), activityId);
                wireNote();
                toast(on ? "Đã đánh dấu học liệu là đã xem." : "Đã bỏ đánh dấu.", "good");
            }),
            "study-start": element => {
                if (state.cycle_locked) { withBusy(element, () => startStudy(null)); return; }
                cycleModal(detail, days => startStudy(days));
            },
            study: element => withBusy(element, async () => {
                await api(`/me/study/${session.session_id}`, { method: "POST", body: { action: element.dataset.action } });
                toast(element.dataset.action === "pause" ? "Đã tạm dừng. Thời gian đã học được giữ lại." : "Đã tiếp tục phiên học.", "good");
                reload();
            }),
            "study-end": async element => {
                if (!(await confirmDialog("Kết thúc phiên học?", "Thời gian của phiên này được lưu vào tổng thời gian học. Bạn có thể bắt đầu phiên mới bất cứ lúc nào.", { confirmLabel: "Kết thúc phiên" }))) return;
                await withBusy(element, async () => {
                    const result = await api(`/me/study/${session.session_id}`, { method: "POST", body: { action: "end" } });
                    toast(`Đã lưu phiên học ${duration(result.session.elapsed_seconds)}.`, "good");
                    reload();
                });
            },
            check: async element => {
                if (state.open_check_id) { window.location.hash = `#/mini/${state.open_check_id}`; return; }
                const text = state.time_reached ? "Bài kiểm tra theo mục tiêu của bài học. Phiên học đang mở sẽ được kết thúc trước." : `Bạn đã học ${duration(state.study_seconds)} trên ${fmtHours(state.estimated_hours)} dự kiến. Bạn vẫn có thể kiểm tra sớm nếu tự tin; nếu chưa đạt, bạn học tiếp và làm lại.`;
                if (!(await confirmDialog("Làm bài kiểm tra hoàn thành?", text, { confirmLabel: "Làm bài kiểm tra" }))) return;
                await withBusy(element, async () => {
                    const result = await api(`/activities/${encodeURIComponent(activityId)}/knowledge-check`, { method: "POST", body: { confirm: true } });
                    if (result.lesson_check.status === "UNAVAILABLE") { toast(result.message, "bad"); reload(); return; }
                    window.location.hash = `#/mini/${result.lesson_check.micro_id}`;
                });
            },
            reschedule: element => withBusy(element, async () => {
                const result = await api(`/activities/${encodeURIComponent(activityId)}/review/reschedule`, { method: "POST" });
                toast(`Đã đặt lịch ôn tập vào ${fmtDate(result.review_due_at)}.`, "good");
                reload();
            }),
            "practice-check": element => withBusy(element, async () => {
                const id = element.dataset.id;
                if (!(answers[id] || "").trim()) { toast("Hãy viết bài làm trước khi bấm Kiểm tra bài làm.", "bad"); return; }
                const result = await api(`/me/practice/${id}/check`, { method: "POST", body: { answer: answers[id] || "" } });
                document.querySelector(`[data-exercise="${id}"] [data-practice-result]`).innerHTML = practiceResult(result);
                toast(result.score === 100 ? "Bài thực hành đúng hoàn toàn." : `Bài thực hành đạt ${result.score}/100.`, result.score === 100 ? "good" : "");
            }),
        },
    });
    if (!startNow && tab === "overview" && !wasSeen("lesson") && !document.body.classList.contains("tour-open")) {
        setTimeout(() => { if (document.querySelector(".jr-study-list") && !document.querySelector("#modal-root .modal")) startTour(null, { steps: lessonGuideSteps(), name: "lesson" }); }, 700);
    }
    if (startNow) {
        // Opened from "Bắt đầu học ngay": drop ?start=1 so a reload does not start again, then start like the button would.
        history.replaceState(null, "", `${BASE}/lesson/${encodeURIComponent(activityId)}${tab === "overview" ? "" : `?tab=${tab}`}`);
        if (!state.session || state.session.status !== "RUNNING") document.querySelector(state.session ? '[data-act="study"][data-action="resume"]' : '[data-act="study-start"]')?.click();
    }
}

function mountPractice(detail, workspaceState, answers) {
    detail.practice.forEach(item => {
        answers[item.exercise_id] = item.latest?.answer || "";
        const root = document.querySelector(`[data-exercise="${item.exercise_id}"] [data-practice-workspace]`);
        mountWorkspace(root, { ...item, question_id: item.exercise_id, dataset: item.dataset }, {
            value: answers[item.exercise_id], state: (workspaceState[item.exercise_id] ||= {}),
            onChange: value => { answers[item.exercise_id] = value.slice(0, item.max_chars); },
            run: code => api(`/me/practice/${item.exercise_id}/run`, { method: "POST", body: { code } }),
        });
    });
}

/* ------------------------------------------------------------------ final assessment */

function rulesList(rules) {
    return `<ul class="jr-rules">${rules.map(rule => `<li class="${rule.passed ? "is-pass" : "is-fail"}"><span class="case-mark" aria-hidden="true">${rule.passed ? "✓" : "✕"}</span><div><strong>${esc(RULES[rule.rule] || rule.rule)}</strong><span class="sub small">${esc(rule.detail)}</span></div></li>`).join("")}</ul>`;
}

async function finalPage() {
    const data = await api("/me/final-assessment");
    if (data.attempt) {
        // An attempt in progress always opens on the exam screen.
        window.location.replace("#/final-exam");
        return;
    }
    setBar();
    const last = data.attempts.find(item => item.status === "GRADED");
    const intro = `<section class="card stack">${sectionHead("trophy", "Bài đánh giá tổng hợp cuối lộ trình", "Mô phỏng công việc thực tế theo JD đã chọn.")}
        <ul class="rules"><li>Mỗi kỹ năng JD yêu cầu có một bài thực hành ở đúng độ khó của mức JD: viết SQL, code Python, xử lý dữ liệu, trực quan hóa hoặc viết báo cáo.</li>
            <li>Chấm hoàn toàn bằng test case và rubric; AI không chấm điểm.</li>
            <li>Đạt khi: điểm tổng từ ${data.pass_rules.score}, mọi kỹ năng cốt lõi đạt mức JD, đáp ứng từ ${data.pass_rules.coverage}% trọng số JD, làm đủ mọi bài và không mắc lỗi trọng yếu.</li>
            <li>Có giới hạn thời gian. Rời màn hình 3 lần bài tự nộp; không dùng sao chép, dán; trợ lý AI tạm dừng trong lúc làm.</li>
            <li>Chưa đạt thì học tiếp phần còn thiếu và làm lại sau ${data.pass_rules.retake_hours} giờ. Lịch sử học tập được giữ nguyên.</li></ul>
        ${data.can_start ? `<button class="btn btn-primary" data-act="final-start">${icon("play")}<span>Bắt đầu bài đánh giá</span></button>` : alertBox(data.passed_attempt_id ? "good" : "info", esc(data.reason || ""))}
        ${data.retake_at && !data.can_start && !data.passed_attempt_id ? `<p class="sub small">Có thể làm lại từ ${fmtDateTime(data.retake_at)}.</p>` : ""}</section>`;
    const history = data.attempts.length ? `<section class="card">${sectionHead("clock", "Lịch sử bài đánh giá", "")}<ul class="feed">${data.attempts.map(item => `<li><div><a class="small" href="${BASE}/final/result/${esc(item.attempt_id)}"><strong>${fmtDateTime(item.started_at)}</strong></a><span class="sub small">${item.score ?? "—"}/100${item.auto_submitted ? " · tự động nộp" : ""}</span></div>${item.passed === true ? statusBadge("PASSED") : item.passed === false ? statusBadge("FAILED") : statusBadge(item.status)}</li>`).join("")}</ul></section>` : "";
    setView(`<div class="stack">${crumbs([["Lộ trình học tập", BASE], ["Bài đánh giá tổng hợp"]])}${intro}${last ? `<a class="btn btn-secondary btn-sm" href="${BASE}/final/result/${esc(last.attempt_id)}">Xem kết quả gần nhất</a>` : ""}${history}</div>`);
    register({
        actions: {
            "final-start": async element => {
                if (!(await confirmDialog("Bắt đầu bài đánh giá tổng hợp?", "Đồng hồ chạy ngay khi bắt đầu và không dừng lại. Hãy chuẩn bị đủ thời gian.", { confirmLabel: "Bắt đầu" }))) return;
                await withBusy(element, async () => { await api("/me/final-assessment/start", { method: "POST" }); window.location.hash = "#/final-exam"; });
            },
        },
    });
}

/* 6.5: the whole Career Adapt plan at the end of the course. Every figure comes from the server's stored records. */
function journeyCard(journey, summary) {
    if (!journey) return "";
    const fact = (name, label, value, note) => `<div class="jr-journey-fact">${tile(name, "brand", "tile-sm")}<div><span class="jr-metric-label">${label}</span><strong>${value}</strong>${note ? `<span class="sub small">${note}</span>` : ""}</div></div>`;
    const entry = journey.entry_score ?? "—";
    const period = journey.started_at && journey.finished_at ? `${fmtDate(journey.started_at)} – ${fmtDate(journey.finished_at)}` : "";
    return `<section class="card jr-journey">${sectionHead("route", "Tổng kết kế hoạch Career Adapt AI", "Toàn bộ hành trình của bạn, đọc từ dữ liệu đã lưu.")}
        <div class="jr-journey-grid">
            ${fact("target", "Mục tiêu nghề nghiệp", esc(journey.jd_name || "—"), journey.employer ? esc(journey.employer) : "")}
            ${fact("calendar", "Thời gian hoàn thành", journey.days ? `${journey.days} ngày` : "—", period)}
            ${fact("quiz", "Điểm đầu vào → cuối khóa", `${entry} → ${journey.final_score}`, "Bài kiểm tra Career Adapt và bài đánh giá tổng hợp, thang 100")}
            ${fact("clock", "Thời gian học", duration(summary.study_seconds), `${summary.lessons_done}/${summary.lessons_total} bài học hoàn thành`)}
            ${fact("check", "Kiểm tra bài học", `${journey.lesson_checks_passed}/${journey.lesson_checks_done} lần đạt`, `${journey.practice_attempts} lần luyện tập`)}
            ${fact("trophy", "Lộ trình", journey.weeks_planned ? `${journey.weeks_planned} tuần` : "—", `Lập lịch ${journey.roadmap_plans} lần · đạt ở lần làm bài thứ ${journey.final_attempt_number}`)}
        </div></section>`;
}

async function finalResultPage(attemptId) {
    const status = await api("/me/final-assessment").catch(() => null);
    const own = (status?.attempts || []).find(item => item.attempt_id === attemptId);
    if (own && ["SUBMITTED", "GRADING"].includes(own.status)) { waitForFinal(attemptId); return; }
    const data = await api(`/me/final-assessment/${encodeURIComponent(attemptId)}/review`);
    const summary = data.summary;
    const rows = data.skills.map(item => `<tr><td><span class="skill-name">${skillIcon(item.skill_code)}<strong>${esc(skillName(item.skill_code))}</strong></span>${item.is_core ? ' <span class="badge">Cốt lõi</span>' : ""}</td>
        <td class="center">${summary.levels_at_roadmap_start[item.skill_code] ?? "—"}</td><td class="center">${item.level_before ?? "—"}</td><td class="center"><span class="level-pill level-verified" data-level="${item.verified_level}">${item.verified_level}</span></td><td class="center">${item.level_after}</td><td class="center">${item.target_level}</td>
        <td>${item.met ? statusBadge("PASSED") : `<span class="badge badge-warn">Thiếu ${item.target_level - item.verified_level} mức</span>`}<span class="sub small">${item.percent}/100</span></td></tr>`).join("");
    const head = data.passed
        ? `<section class="card jr-congrats"><span class="jr-congrats-bot" aria-hidden="true">${expressiveHead("celebrate", "jr-congrats-head")}</span><div><span class="eyebrow-label">${icon("sparkles")}<span>Trợ lý AI · Hoàn thành khóa học</span></span><h2>Chúc mừng! Bạn đã hoàn thành khóa học và hành trình học tập CareerAdapt.</h2><p>Bạn đã đạt bài đánh giá tổng hợp theo JD đã chọn. Bên dưới là tổng kết toàn bộ kế hoạch Career Adapt của bạn.</p>
            <div class="row"><button type="button" class="btn btn-secondary btn-sm" data-act="final-journey-ai">${icon("sparkles")}<span>Nhờ Trợ lý AI tổng kết hành trình</span></button></div></div></section>${journeyCard(data.journey, summary)}`
        : `<section class="card jr-retry">${tile("target", "warn")}<div><span class="eyebrow-label">Chưa đạt · Tiếp tục lộ trình</span><h2>Chưa đạt bài đánh giá tổng hợp</h2><p>Lộ trình học tập chưa kết thúc: hãy tiếp tục ôn luyện các kỹ năng còn thiếu bên dưới. Bài học đã hoàn thành và thời gian học vẫn được giữ.${data.retake_at ? ` Có thể làm lại từ ${fmtDateTime(data.retake_at)}.` : ""}</p><div class="row" style="margin-top:10px"><a class="btn btn-primary btn-sm" href="${BASE}">${icon("route")}<span>Tiếp tục lộ trình học tập</span></a></div></div></section>`;
    setView(`<div class="stack">${crumbs([["Lộ trình học tập", BASE], ["Bài đánh giá tổng hợp", `${BASE}/final`], ["Kết quả"]])}${head}
        <section class="card"><div class="jr-metrics">
            <div class="jr-metric"><span class="jr-metric-label">${icon("quiz")}<span>Điểm bài đánh giá</span></span><strong>${data.score}/100</strong><span class="sub small">Ngưỡng ${data.pass_threshold} · đáp ứng ${data.coverage}% JD</span></div>
            <div class="jr-metric"><span class="jr-metric-label">${icon("clock")}<span>Tổng thời gian học</span></span><strong>${duration(summary.study_seconds)}</strong></div>
            <div class="jr-metric"><span class="jr-metric-label">${icon("check")}<span>Bài học đã hoàn thành</span></span><strong>${summary.lessons_done}/${summary.lessons_total}</strong></div>
            <div class="jr-metric"><span class="jr-metric-label">${icon("shield")}<span>Kỹ năng đạt mức JD</span></span><strong>${data.skills.filter(item => item.met).length}/${data.skills.length}</strong></div></div>
            <h3 style="margin-top:14px">Các điều kiện đạt</h3>${rulesList(data.rules)}</section>
        <section class="card">${sectionHead("chart", "Cấp độ kỹ năng trước và sau", "Bài đánh giá có thể nâng mức đã xác thực, không bao giờ hạ.")}
            <div class="table-wrap result-table"><table><thead><tr><th>Kỹ năng</th><th class="center">Khi bắt đầu lộ trình</th><th class="center">Trước bài này</th><th class="center">Bài này</th><th class="center">Sau</th><th class="center">JD yêu cầu</th><th>Kết quả</th></tr></thead><tbody>${rows}</tbody></table></div></section>
        ${summary.remaining_gaps.length ? `<section class="card">${sectionHead("pulse", "Khoảng cách kỹ năng còn lại", "")}<ul class="rules">${summary.remaining_gaps.map(item => `<li>${esc(skillName(item.skill_code))}: mức ${item.current_level ?? "—"}, JD cần ${item.target_level}</li>`).join("")}</ul>
            ${summary.weak_lessons.length ? `<p class="small" style="margin-top:8px"><strong>Học lại:</strong> ${summary.weak_lessons.map(item => `<a href="${BASE}/lesson/${esc(item.activity_id)}">${esc(item.title)}</a>`).join(", ")}</p>` : ""}</section>` : ""}
        <div class="row"><a class="btn btn-secondary" href="${BASE}/final/review/${esc(data.attempt_id)}">${icon("quiz")}<span>Xem lại từng bài</span></a><a class="btn btn-primary" href="#/report">${icon("file")}<span>Báo cáo năng lực</span></a></div>
        <p class="sub small">${esc(data.scope_note)}</p></div>`);
    register({ actions: { "final-journey-ai": () => { const label = translateText("Tổng hợp hành trình của tôi"); askAssistant(label, "journey_report", label); } } });
}

async function finalReviewPage(attemptId) {
    const data = await api(`/me/final-assessment/${encodeURIComponent(attemptId)}/review`);
    renderReview(data, { backHref: `${BASE}/final/result/${attemptId}`, backLabel: "Quay lại kết quả" });
}

/** The exam screen of the final assessment: the same room, bar and rules as the Career Adapt exam, nothing else. */
/** Wait for a submitted final attempt to be graded, then open its result. */
function waitForFinal(attemptId) {
    renderGradingWait(async () => {
        const data = await api("/me/final-assessment");
        return (data.attempts || []).some(item => item.attempt_id === attemptId && item.status === "GRADED");
    }, () => { window.location.hash = `${BASE}/final/result/${attemptId}`; }, { title: "Đang chấm bài đánh giá tổng hợp" });
}

export async function renderFinalExam() {
    const data = await api("/me/final-assessment");
    if (!data.attempt) { window.location.replace(`${BASE}/final`); return; }
    if (data.attempt.status !== "IN_PROGRESS") { waitForFinal(data.attempt.attempt_id); return; }
    const attemptId = data.attempt.attempt_id;
    await renderExamRoom(data.attempt, () => waitForFinal(attemptId), { base: "/me/final-assessment" });
}

/* ------------------------------------------------------------------ router */

export async function renderRoadmap(rest = "") {
    stopLesson();
    setBar();
    const [kind, id, extra] = rest.split("/");
    if (kind === "week" && id) return weekPage(Number(id));
    if (kind === "lesson" && id) {
        // ?tab=resources opens the lesson on its resources (the links that count the extra resources in the roadmap lists).
        const query = new URLSearchParams(window.location.hash.split("?")[1] || "");
        const tab = query.get("tab");
        // ?start=1 (5.71): "Bắt đầu học ngay" from the overview opens the lesson and starts its study clock.
        return lessonPage(decodeURIComponent(id), TABS.some(([key]) => key === tab) ? tab : "overview", query.get("start") === "1");
    }
    if (kind === "final" && id === "result" && extra) return finalResultPage(extra);
    if (kind === "final" && id === "review" && extra) return finalReviewPage(extra);
    if (kind === "final") return finalPage();
    return overviewPage();
}
