/** 6.0: the administrator's dialog for AI-written lesson content: ask the AI for a draft, read it as a learner would,
 *  edit any field, drop a course, check the links again, then approve (publish) or reject. Nothing here decides
 *  anything: the server validates every save and refuses to approve a draft that still keeps a broken link. */
import { api, confirmDialog, esc, fmtDateTime, openModal, register, toast, withBusy } from "./core.js";
import { icon } from "./icons.js";
import { COURSE_COSTS, COURSE_LANGUAGES, COURSE_LEVELS, lessonContentView } from "./lesson-content.js";

const LINK_TONES = { OK: ["badge-good", "Liên kết hoạt động"], UNKNOWN: ["badge-warn", "Trang chặn kiểm tra tự động, hãy mở thử"], BROKEN: ["badge-bad", "Liên kết hỏng"] };
const options = (map, value) => Object.entries(map).map(([key, label]) => `<option value="${esc(key)}" ${key === value ? "selected" : ""}>${esc(label)}</option>`).join("");
let current = { activity: null, data: null, onChange: null };

function sectionFields(part, index) {
    return `<fieldset class="lc-edit-section"><legend>Phần ${index + 1}</legend>
        <label class="field"><span>Tiêu đề</span><input class="input" name="s-${index}-heading" maxlength="120" value="${esc(part.heading)}"></label>
        <label class="field"><span>Nội dung (mỗi ý danh sách bắt đầu bằng "- ")</span><textarea class="textarea" name="s-${index}-body" rows="6" maxlength="2500">${esc(part.body)}</textarea></label>
        <div class="form-grid"><label class="field"><span>Loại ví dụ</span><select class="select" name="s-${index}-example_language"><option value="">Không có ví dụ</option>${options({ sql: "SQL", python: "Python", text: "Văn bản" }, part.example_language || "")}</select></label></div>
        <label class="field"><span>Mã ví dụ</span><textarea class="textarea mono" name="s-${index}-example_code" rows="4" maxlength="1500">${esc(part.example_code || "")}</textarea></label>
        <label class="field"><span>Giải thích ví dụ</span><input class="input" name="s-${index}-example_note" maxlength="600" value="${esc(part.example_note || "")}"></label>
        <label class="lc-drop"><input type="checkbox" name="s-${index}-drop"> Bỏ phần này</label></fieldset>`;
}

function courseFields(item, index) {
    const [tone, label] = LINK_TONES[item.link_status] || ["badge-muted", "Chưa kiểm tra"];
    return `<fieldset class="lc-edit-course"><legend>Khóa học ${index + 1} <span class="badge ${tone}">${esc(label)}${item.http_status ? ` · HTTP ${item.http_status}` : ""}</span></legend>
        <div class="form-grid"><label class="field"><span>Tên khóa học</span><input class="input" name="c-${index}-title" maxlength="160" value="${esc(item.title)}"></label>
            <label class="field"><span>Nhà cung cấp</span><input class="input" name="c-${index}-provider" maxlength="80" value="${esc(item.provider)}"></label></div>
        <label class="field"><span>Liên kết (https://)</span><input class="input" name="c-${index}-url" maxlength="400" value="${esc(item.url)}"></label>
        <p class="sub small"><a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer nofollow">${icon("link")} Mở thử liên kết</a></p>
        <label class="field"><span>Vì sao nên học</span><input class="input" name="c-${index}-why" maxlength="300" value="${esc(item.why)}"></label>
        <div class="form-grid"><label class="field"><span>Mức</span><select class="select" name="c-${index}-level">${options(COURSE_LEVELS, item.level)}</select></label>
            <label class="field"><span>Ngôn ngữ</span><select class="select" name="c-${index}-language">${options(COURSE_LANGUAGES, item.language)}</select></label>
            <label class="field"><span>Chi phí</span><select class="select" name="c-${index}-cost">${options(COURSE_COSTS, item.cost)}</select></label></div>
        <label class="lc-drop"><input type="checkbox" name="c-${index}-drop" ${item.link_status === "BROKEN" ? "checked" : ""}> Bỏ khóa học này</label></fieldset>`;
}

/** The edited draft, read back from the form in the same shape the server validates. */
function readForm(form, draft) {
    const value = name => form.elements[name]?.value ?? "";
    const checked = name => Boolean(form.elements[name]?.checked);
    const lines = name => value(name).split("\n").map(text => text.replace(/^\s*[-•]\s*/, "").trim()).filter(Boolean);
    const sections = draft.sections.map((_, index) => index).filter(index => !checked(`s-${index}-drop`)).map(index => {
        const part = { heading: value(`s-${index}-heading`), body: value(`s-${index}-body`) };
        const language = value(`s-${index}-example_language`);
        const code = value(`s-${index}-example_code`);
        if (language && code.trim()) Object.assign(part, { example_language: language, example_code: code, example_note: value(`s-${index}-example_note`) });
        return part;
    });
    const courses = draft.courses.map((_, index) => index).filter(index => !checked(`c-${index}-drop`)).map(index => ({
        title: value(`c-${index}-title`), provider: value(`c-${index}-provider`), url: value(`c-${index}-url`).trim(), why: value(`c-${index}-why`),
        level: value(`c-${index}-level`), language: value(`c-${index}-language`), cost: value(`c-${index}-cost`),
    }));
    return { summary: value("summary"), sections, key_points: lines("key_points"), common_mistakes: lines("common_mistakes"), courses };
}

function draftView(row) {
    const draft = row.content;
    const broken = draft.courses.filter(item => item.link_status === "BROKEN").length;
    return `<div class="lc-admin-draft"><div class="lc-admin-meta"><span class="badge badge-warn">Bản nháp</span><span class="sub small">${esc(row.source === "AI" ? `AI soạn (${row.model || "?"})` : "Quản trị viên soạn")} · ${fmtDateTime(row.created_at)}</span></div>
        ${broken ? `<p class="lc-admin-warn">${icon("alert")}<span>${broken} liên kết hỏng. Hệ thống đã đánh dấu bỏ; bản nháp chỉ duyệt được khi không còn giữ liên kết hỏng.</span></p>` : ""}
        <details class="lc-admin-preview" open><summary>${icon("book")}<span>Xem trước như người học</span></summary>${lessonContentView(draft, { preview: true })}</details>
        <details class="lc-admin-edit"><summary>${icon("pen")}<span>Sửa nội dung</span></summary>
        <form data-form="lc-save" class="stack">
            <label class="field"><span>Tóm tắt</span><textarea class="textarea" name="summary" rows="3" maxlength="800">${esc(draft.summary)}</textarea></label>
            ${draft.sections.map(sectionFields).join("")}
            <label class="field"><span>Cần nhớ (mỗi dòng một ý)</span><textarea class="textarea" name="key_points" rows="5">${esc(draft.key_points.join("\n"))}</textarea></label>
            <label class="field"><span>Lỗi hay gặp (mỗi dòng một ý)</span><textarea class="textarea" name="common_mistakes" rows="4">${esc(draft.common_mistakes.join("\n"))}</textarea></label>
            ${draft.courses.map(courseFields).join("")}
            <div class="row"><button class="btn btn-secondary" type="submit">${icon("check")}<span>Lưu bản nháp</span></button></div>
        </form></details>
        <div class="modal-actions lc-admin-actions">
            <button class="btn btn-ghost" type="button" data-act="lc-recheck" data-id="${esc(row.content_id)}">${icon("refresh")}<span>Kiểm tra lại liên kết</span></button>
            <button class="btn btn-ghost is-danger" type="button" data-act="lc-reject" data-id="${esc(row.content_id)}">Từ chối</button>
            <button class="btn btn-primary" type="button" data-act="lc-approve" data-id="${esc(row.content_id)}">${icon("check")}<span>Duyệt và hiển thị cho người học</span></button>
        </div></div>`;
}

function draw() {
    const { activity, data } = current;
    const draft = data.drafts[0];
    const approved = data.approved;
    const generate = `<button class="btn ${draft ? "btn-secondary" : "btn-primary"}" type="button" data-act="lc-generate" ${data.ai_available ? "" : "disabled"}>${icon("sparkles")}<span>${draft ? "Soạn bản nháp khác" : "Soạn nội dung bằng AI"}</span></button>`;
    openModal(`<h2 class="h-ic">${icon("book")}<span>Nội dung bài học</span></h2><p class="sub">${esc(activity.activity_id)} · ${esc(activity.title)}</p>
        <div class="lc-admin-state">${approved ? `<span class="badge badge-good">Đang hiển thị: duyệt ${fmtDateTime(approved.reviewed_at)}</span><button class="btn btn-ghost btn-sm is-danger" type="button" data-act="lc-retire" data-id="${esc(approved.content_id)}">Gỡ khỏi bài học</button>` : '<span class="badge badge-muted">Người học chưa thấy nội dung nào</span>'}
            ${generate}</div>
        ${data.ai_available ? "" : '<p class="sub small">Dịch vụ AI chưa được cấu hình (LLM_PROVIDER, LLM_API_KEY) nên chưa soạn được.</p>'}
        <p class="sub small">AI chỉ nhận thông tin của học phần (tên, kỹ năng, mức, mục tiêu, học liệu đã có), không nhận dữ liệu người học. Mỗi liên kết khóa học được kiểm tra tự động; người học chỉ thấy nội dung sau khi bạn duyệt.</p>
        ${draft ? draftView(draft) : approved ? `<details class="lc-admin-preview"><summary>${icon("book")}<span>Xem nội dung đang hiển thị</span></summary>${lessonContentView({ ...approved.content, approved_at: approved.reviewed_at })}</details>` : ""}
        <div class="modal-actions"><button class="btn btn-secondary" type="button" data-close-modal>Đóng</button></div>`, { wide: true });
}

async function reload(message) {
    current.data = await api(`/admin/activities/${encodeURIComponent(current.activity.activity_id)}/lesson-content`);
    draw();
    if (message) toast(message, "good");
    current.onChange?.();
}

export async function openLessonContent(activity, onChange) {
    current = { activity, data: await api(`/admin/activities/${encodeURIComponent(activity.activity_id)}/lesson-content`), onChange };
    wire(); // the page's actions are reset on every route change, so the dialog adds its own each time it opens
    draw();
}

const wire = () => register({
    actions: {
        "lc-generate": element => withBusy(element, async () => {
            toast("AI đang soạn nội dung và kiểm tra liên kết, có thể mất một phút…");
            await api(`/admin/activities/${encodeURIComponent(current.activity.activity_id)}/lesson-content/generate`, { method: "POST" });
            await reload("Đã có bản nháp. Hãy đọc kỹ trước khi duyệt.");
        }),
        "lc-recheck": element => withBusy(element, async () => {
            await api(`/admin/lesson-content/${element.dataset.id}/recheck-links`, { method: "POST" });
            await reload("Đã kiểm tra lại các liên kết.");
        }),
        "lc-approve": async element => {
            if (!(await confirmDialog("Duyệt nội dung này?", "Người học sẽ thấy nội dung và các khóa học gợi ý trong bài học. Bản đang hiển thị trước đó (nếu có) sẽ được thay thế.", { confirmLabel: "Duyệt" }))) return;
            await withBusy(element, async () => {
                await api(`/admin/lesson-content/${element.dataset.id}/decision`, { method: "POST", body: { decision: "APPROVE", note: "" } });
                await reload("Đã duyệt. Nội dung đã hiện trong bài học.");
            });
        },
        "lc-reject": async element => {
            if (!(await confirmDialog("Từ chối bản nháp?", "Bản nháp sẽ không hiển thị cho người học. Bạn có thể soạn bản khác.", { confirmLabel: "Từ chối", danger: true }))) return;
            await withBusy(element, async () => {
                await api(`/admin/lesson-content/${element.dataset.id}/decision`, { method: "POST", body: { decision: "REJECT", note: "" } });
                await reload("Đã từ chối bản nháp.");
            });
        },
        "lc-retire": async element => {
            if (!(await confirmDialog("Gỡ nội dung khỏi bài học?", "Người học sẽ không thấy nội dung này nữa. Bản ghi vẫn được giữ trong lịch sử.", { confirmLabel: "Gỡ", danger: true }))) return;
            await withBusy(element, async () => {
                await api(`/admin/lesson-content/${element.dataset.id}/retire`, { method: "POST" });
                await reload("Đã gỡ nội dung khỏi bài học.");
            });
        },
    },
    forms: {
        "lc-save": async form => {
            const draft = current.data.drafts[0];
            await withBusy(form.querySelector('button[type="submit"]'), async () => {
                await api(`/admin/lesson-content/${draft.content_id}`, { method: "PUT", body: { content: readForm(form, draft.content) } });
                await reload("Đã lưu bản nháp.");
            });
        },
    },
});
