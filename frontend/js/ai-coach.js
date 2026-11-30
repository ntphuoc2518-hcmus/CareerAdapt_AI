/** 6.6: the AI on the roadmap, built on facts the server computed and checked (6.8.5: the roadmap check card was removed):
 *  - aiPlanStrip: the AI's note when it arranged this roadmap (nothing when the rule plan is used);
 *  - mountResourcePicks: approved resources the AI picked for this lesson and this learner. */
import { api, esc, safeUrl } from "./core.js";
import { aiAvatar, icon } from "./icons.js";

export function aiPlanStrip(data) {
    const plan = data.ai_plan;
    if (data.planned_by === "AI" && plan) {
        return `<section class="card ai-plan-strip">${aiAvatar("sm")}<div><span class="eyebrow-label">${icon("sparkles")}<span>AI cá nhân hóa lộ trình</span></span>
            ${plan.summary ? `<p data-no-i18n>${esc(plan.summary)}</p>` : ""}<span class="sub small">${esc(plan.note || "")}</span></div></section>`;
    }
    return "";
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
