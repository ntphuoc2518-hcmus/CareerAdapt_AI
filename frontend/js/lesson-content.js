/** 6.0: lesson content written by the AI and approved by an administrator.
 *  lessonContentView draws it for the lesson page (and the administrator's preview); every text is escaped and
 *  links only open in a new tab without access to this page. */
import { esc, fmtDate, formatText, safeUrl } from "./core.js";
import { icon } from "./icons.js";

export const COURSE_LEVELS = { BEGINNER: "Cơ bản", INTERMEDIATE: "Trung cấp", ADVANCED: "Nâng cao" };
export const COURSE_COSTS = { FREE: "Miễn phí", FREE_AUDIT: "Học thử miễn phí", PAID: "Có phí", UNKNOWN: "Chưa rõ chi phí" };
export const COURSE_LANGUAGES = { vi: "Tiếng Việt", en: "Tiếng Anh" };
const CODE_NAMES = { sql: "SQL", python: "Python", text: "Ví dụ" };

function section(part, index) {
    const example = part.example_code
        ? `<figure class="lc-example"><figcaption>${icon("code")}<span>${CODE_NAMES[part.example_language] || "Ví dụ"}</span></figcaption><pre class="lc-code" data-no-i18n><code>${esc(part.example_code)}</code></pre>${part.example_note ? `<p class="lc-example-note" data-no-i18n>${esc(part.example_note)}</p>` : ""}</figure>`
        : "";
    return `<details class="lc-section" ${index === 0 ? "open" : ""}><summary><span class="lc-section-no">${index + 1}</span><span class="lc-section-title" data-no-i18n>${esc(part.heading)}</span><span class="lc-chevron">${icon("arrow")}</span></summary>
        <div class="lc-section-body"><div class="lc-prose" data-no-i18n>${formatText(part.body)}</div>${example}</div></details>`;
}

function course(item) {
    return `<li class="lc-course"><div class="lc-course-main"><a class="lc-course-title" href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer nofollow" data-no-i18n>${esc(item.title)}</a>
        <span class="lc-course-meta"><span class="jr-chip" data-no-i18n>${icon("link")}${esc(item.provider)}</span><span class="jr-chip">${esc(COURSE_LEVELS[item.level] || item.level)}</span><span class="jr-chip">${esc(COURSE_LANGUAGES[item.language] || item.language)}</span><span class="jr-chip">${esc(COURSE_COSTS[item.cost] || item.cost)}</span></span>
        ${item.why ? `<span class="lc-course-why" data-no-i18n>${esc(item.why)}</span>` : ""}</div>
        <a class="btn btn-secondary btn-sm" href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer nofollow">${icon("link")}<span>Mở khóa học</span></a></li>`;
}

/** content: { summary, sections, key_points, common_mistakes, courses, approved_at? } */
export function lessonContentView(content, { preview = false } = {}) {
    if (!content) return "";
    const list = (items, kind) => `<ul class="lc-list is-${kind}">${items.map(text => `<li>${icon(kind === "mistake" ? "alert" : "check")}<span data-no-i18n>${esc(text)}</span></li>`).join("")}</ul>`;
    const origin = preview
        ? `<span class="badge badge-warn">${icon("pen")}<span>Bản xem trước, người học chưa thấy</span></span>`
        : `<span class="badge badge-info">${icon("sparkles")}<span>AI soạn · quản trị viên đã duyệt${content.approved_at ? ` ${fmtDate(content.approved_at)}` : ""}</span></span>`;
    return `<section class="card lc-card">
        <div class="lc-head"><h2 class="h-ic">${icon("book")}<span>Nội dung bài học</span></h2>${origin}</div>
        <div class="lc-summary" data-no-i18n>${formatText(content.summary)}</div>
        <div class="lc-sections">${(content.sections || []).map(section).join("")}</div>
        <div class="lc-columns">
            ${content.key_points?.length ? `<div class="lc-box is-keys"><h3 class="h-ic">${icon("target")}<span>Cần nhớ</span></h3>${list(content.key_points, "key")}</div>` : ""}
            ${content.common_mistakes?.length ? `<div class="lc-box is-mistakes"><h3 class="h-ic">${icon("alert")}<span>Lỗi hay gặp</span></h3>${list(content.common_mistakes, "mistake")}</div>` : ""}
        </div>
        ${content.courses?.length ? `<div class="lc-courses"><h3 class="h-ic">${icon("route")}<span>Khóa học gợi ý để học thêm</span></h3><ul>${content.courses.map(course).join("")}</ul>
            <p class="sub small">Liên kết tới trang bên ngoài, đã được kiểm tra còn hoạt động khi duyệt. Nội dung và chi phí khóa học do nhà cung cấp quyết định.</p></div>` : ""}
        <p class="lc-note">${icon("info")}<span>Nội dung do AI soạn và quản trị viên đã đọc trước khi đăng. Nếu thấy chỗ chưa đúng, hãy gửi Góp ý.</span></p>
    </section>`;
}
