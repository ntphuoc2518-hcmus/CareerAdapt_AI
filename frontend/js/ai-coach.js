/** 6.6: the AI on the roadmap. Three parts, each built on facts the server computed and checked:
 *  - aiPlanStrip: whether the AI arranged this roadmap (and its note), or why the rule plan is used;
 *  - mountRoadmapCoach: how the roadmap is going (status from stored records) and the AI's next steps;
 *  - mountResourcePicks: approved resources the AI picked for this lesson and this learner. */
import { api, esc, safeUrl } from "./core.js";
import { aiAvatar, icon } from "./icons.js";

const BASE = "#/plan/da/roadmap";
const TONES = { DONE: "good", AHEAD: "good", ON_TRACK: "info", BEHIND: "warn", NOT_STARTED: "muted" };
const LABELS = { DONE: "Đã xong mọi bài", AHEAD: "Đi trước lịch", ON_TRACK: "Theo kịp lịch", BEHIND: "Chậm lịch", NOT_STARTED: "Chưa bắt đầu" };

export function aiPlanStrip(data) {
    const plan = data.ai_plan;
    if (data.planned_by === "AI" && plan) {
        return `<section class="card ai-plan-strip">${aiAvatar("sm")}<div><span class="eyebrow-label">${icon("sparkles")}<span>AI cá nhân hóa lộ trình</span></span>
            ${plan.summary ? `<p data-no-i18n>${esc(plan.summary)}</p>` : ""}<span class="sub small">${esc(plan.note || "")}</span></div></section>`;
    }
    if (plan?.note && plan.status !== "NOT_CONFIGURED") return `<p class="meta ai-plan-note">${icon("info")}<span>${esc(plan.note)}</span></p>`;
    return "";
}

function coachView(data) {
    const facts = data.facts;
    const ai = data.ai;
    const figures = [
        ["check", "Bài đã đạt", `${facts.lessons_done}/${facts.lessons_total}`],
        ["calendar", "Cần xong tới hết tuần này", facts.lessons_due_by_end_of_this_week ?? "—"],
        ["clock", "Giờ học tuần này", facts.current_week_study_hours != null ? `${facts.current_week_study_hours}/${facts.weekly_hours_budget} giờ` : "—"],
        ["pulse", "Chuỗi ngày học", facts.streak_days != null ? `${facts.streak_days} ngày` : "—"],
    ];
    const actions = ai?.actions?.length
        ? `<ol class="ai-coach-actions">${ai.actions.map(item => `<li><span data-no-i18n>${esc(item.text)}</span>${item.activity_id ? `<a class="btn btn-secondary btn-sm" href="${BASE}/lesson/${esc(item.activity_id)}">${icon("play")}<span>Mở bài</span></a>` : ""}</li>`).join("")}</ol>` : "";
    const body = ai
        ? `<p class="ai-coach-headline" data-no-i18n>${esc(ai.headline || "")}</p><p data-no-i18n>${esc(ai.assessment)}</p>${actions}`
        : `<p>${esc(data.rule_text)}</p>${data.ai_available ? `<p class="sub small" id="ai-coach-wait">${data.ai_error ? "AI chưa đọc được tình hình lúc này; số liệu bên trên vẫn đúng." : "AI đang đọc tình hình lộ trình…"}</p>` : `<p class="sub small">Dịch vụ AI chưa được cấu hình; nhận xét trên tính theo quy tắc.</p>`}`;
    return `<div class="ai-coach-head">${aiAvatar("sm")}<div><h2>Trợ lý AI theo dõi lộ trình</h2><p class="sub small">Trạng thái và số liệu tính từ dữ liệu học đã lưu; AI chỉ đọc và gợi ý việc nên làm.</p></div><span class="badge badge-${TONES[data.status]}">${LABELS[data.status]}</span></div>
        <ul class="ai-coach-facts">${figures.map(([name, label, value]) => `<li>${icon(name)}<span>${label}</span><strong>${esc(String(value))}</strong></li>`).join("")}</ul>
        <div class="ai-coach-body">${body}</div>`;
}

export async function mountRoadmapCoach(box) {
    if (!box) return;
    try {
        let data = await api("/me/journey/ai-check");
        box.innerHTML = coachView(data);
        if (!data.ai && data.ai_available && data.status !== "DONE") {
            data = await api("/me/journey/ai-check", { method: "POST" });
            if (box.isConnected) box.innerHTML = coachView(data);
        }
    } catch (error) {
        box.innerHTML = `<p class="sub small">${esc(error.message)}</p>`;
    }
}

function picksView(data) {
    const ai = data.ai;
    return `<div class="ai-coach-head">${aiAvatar("sm")}<div><h2>AI gợi ý học liệu cho bạn</h2><p class="sub small">Chỉ chọn trong học liệu đã duyệt, theo bài học này và chỗ bạn còn yếu.</p></div></div>
        ${ai.note ? `<p data-no-i18n>${esc(ai.note)}</p>` : ""}
        <ol class="ai-picks">${ai.picks.map(item => `<li class="${item.seen ? "is-seen" : ""}"><div><a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer" data-no-i18n>${esc(item.title)}</a>
            <span class="sub small" data-no-i18n>${esc(item.provider || "")}${item.estimated_minutes ? ` · ≈ ${item.estimated_minutes} phút` : ""}</span>${item.in_lesson ? "" : `<span class="badge badge-muted">Ngoài danh sách của bài</span>`}${item.seen ? `<span class="badge badge-good">Đã xem</span>` : ""}
            <p data-no-i18n>${esc(item.why)}</p>${item.focus ? `<p class="sub small"><strong>Tập trung:</strong> <span data-no-i18n>${esc(item.focus)}</span></p>` : ""}</div></li>`).join("")}</ol>`;
}

export async function mountResourcePicks(box, activityId) {
    if (!box) return;
    const path = `/me/journey/lessons/${encodeURIComponent(activityId)}/ai-resources`;
    try {
        let data = await api(path);
        if (!data.ai && data.ai_available && data.candidates) {
            box.hidden = false;
            box.innerHTML = `<div class="ai-coach-head">${aiAvatar("sm")}<div><h2>AI đang chọn học liệu cho bạn…</h2><p class="sub small">Chỉ trong các học liệu đã duyệt.</p></div></div>`;
            data = await api(path, { method: "POST" });
        }
        if (!box.isConnected) return;
        if (data.ai?.picks?.length) { box.hidden = false; box.innerHTML = picksView(data); } else box.hidden = true;
    } catch {
        box.hidden = true;
    }
}
