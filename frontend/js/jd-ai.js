/** 6.6: the AI's analysis of a JD the learner typed or uploaded. Every requirement it lists quotes the JD (the server
 * drops any quote that is not in the JD), and the skills, levels and weights used by the test still come from the
 * approved mapping, so this card explains the JD and never changes the target by itself. */
import { api, esc, skillName } from "./core.js";
import { aiAvatar, icon } from "./icons.js";


const list = (items, render) => (items?.length ? `<ul class="jd-ai-list">${items.map(render).join("")}</ul>` : "");
const quote = text => `<q class="jd-ai-quote" data-no-i18n>${esc(text)}</q>`;
const requirement = item => `<li><span>${esc(item.text)}</span>${item.skill_code ? `<span class="badge badge-info">${esc(skillName(item.skill_code))}</span>` : ""}${quote(item.quote)}</li>`;

function view(analysis) {
    const chips = [analysis.role, analysis.seniority].filter(Boolean).map(text => `<span class="badge badge-muted" data-no-i18n>${esc(text)}</span>`).join("");
    const block = (title, name, body) => (body ? `<div class="jd-ai-block"><h3 class="h-ic">${icon(name)}<span>${title}</span></h3>${body}</div>` : "");
    const missed = analysis.missed_by_rules?.length
        ? `<div class="jd-ai-missed">${icon("info")}<div><strong>AI thấy JD còn nhắc tới kỹ năng chưa có trong bảng yêu cầu</strong>${list(analysis.missed_by_rules, item => `<li><b>${esc(skillName(item.skill_code))}</b>${quote(item.quote)}</li>`)}<span class="sub small">Nếu đúng, hãy thêm bằng nút Thêm yêu cầu thủ công bên dưới. Hệ thống không tự thêm.</span></div></div>` : "";
    return `<div class="jd-ai-head">${aiAvatar("sm")}<div><h2>AI phân tích JD</h2><p class="sub small">Mọi yêu cầu đều trích nguyên văn từ JD. Mức và trọng số dùng cho bài kiểm tra vẫn lấy từ cấu hình đã duyệt.</p></div><span class="badge badge-good">${icon("check")}<span>Đã đối chiếu JD</span></span></div>
        ${chips ? `<div class="row jd-ai-chips">${chips}</div>` : ""}
        <p class="jd-ai-summary" data-no-i18n>${esc(analysis.summary)}</p>
        <div class="jd-ai-grid">
            ${block("Công việc chính", "clipboard", list(analysis.responsibilities, text => `<li data-no-i18n>${esc(text)}</li>`))}
            ${block("Yêu cầu bắt buộc", "target", list(analysis.must_have, requirement))}
            ${block("Ưu tiên, điểm cộng", "sparkles", list(analysis.nice_to_have, requirement))}
            ${block("Công cụ được nhắc tới", "code", analysis.tools?.length ? `<div class="row">${analysis.tools.map(tool => `<span class="badge" data-no-i18n>${esc(tool)}</span>`).join("")}</div>` : "")}
            ${block("Điều kiện làm việc", "calendar", list(analysis.conditions, text => `<li data-no-i18n>${esc(text)}</li>`))}
            ${block("Điểm cần lưu ý", "alert", list(analysis.watch_outs, text => `<li data-no-i18n>${esc(text)}</li>`))}
        </div>${missed}
        ${analysis.dropped ? `<p class="sub small">${analysis.dropped} ý AI đưa ra không tìm thấy trong JD nên đã bị loại.</p>` : ""}`;
}

/** Shows the stored analysis, or asks the AI for one when it is configured. */
export async function mountJdAnalysis(box, jd) {
    if (!box) return;
    const show = analysis => { box.innerHTML = view(analysis); };
    try {
        const current = await api(`/jds/${encodeURIComponent(jd.jd_id)}/versions/${jd.jd_version}/ai-analysis`);
        if (current.status === "READY") { show(current.analysis); return; }
        if (!current.ai_available) { box.innerHTML = `<div class="jd-ai-head">${aiAvatar("sm")}<div><h2>AI phân tích JD</h2><p class="sub small">Dịch vụ AI chưa được cấu hình. Bảng yêu cầu bên dưới vẫn được tách bằng quy tắc như bình thường.</p></div></div>`; return; }
        box.innerHTML = `<div class="jd-ai-head">${aiAvatar("sm")}<div><h2>AI đang đọc JD của bạn…</h2><p class="sub small">Thường mất 10-30 giây. Bạn vẫn có thể kiểm tra bảng yêu cầu bên dưới.</p></div></div><div class="skeleton" aria-hidden="true"></div>`;
        const made = await api(`/jds/${encodeURIComponent(jd.jd_id)}/versions/${jd.jd_version}/ai-analysis`, { method: "POST" });
        show(made.analysis);
    } catch (error) {
        box.innerHTML = `<div class="jd-ai-head">${aiAvatar("sm")}<div><h2>AI phân tích JD</h2><p class="sub small">${esc(error.message)}</p></div><button type="button" class="btn btn-secondary btn-sm" data-jd-ai-retry>${icon("refresh")}<span>Thử lại</span></button></div>`;
        box.querySelector("[data-jd-ai-retry]")?.addEventListener("click", () => mountJdAnalysis(box, jd), { once: true });
    }
}
