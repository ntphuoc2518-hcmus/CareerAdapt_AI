/** "Góp ý" (5.89): a header button opens a short form; the page the learner is on goes with it. Below the form the
 *  learner sees what they sent before and the team's answer. */
import { api, esc, fmtDateTime, openModal, closeModal, toast, withBusy } from "./core.js";
import { icon } from "./icons.js";

export const FEEDBACK_KINDS = { BUG: "Báo lỗi", IDEA: "Đề xuất tính năng", CONTENT: "Nội dung chưa đúng", OTHER: "Khác" };
export const FEEDBACK_STATUS = { NEW: ["Đã nhận", "muted"], IN_PROGRESS: ["Đang xử lý", "warn"], DONE: ["Đã xử lý", "good"], DECLINED: ["Không thực hiện", "muted"] };

function history(items) {
    if (!items.length) return "";
    const rows = items.slice(0, 10).map(item => {
        const [label, tone] = FEEDBACK_STATUS[item.status] || [item.status, "muted"];
        return `<li class="fb-item"><div class="fb-item-head"><strong>${esc(FEEDBACK_KINDS[item.kind] || item.kind)}</strong><span class="badge badge-${tone}">${label}</span><span class="sub small">${fmtDateTime(item.created_at)}</span></div>
            <p class="fb-text" data-no-i18n>${esc(item.message)}</p>${item.admin_note ? `<p class="fb-answer">${icon("chat")}<span><strong>Phản hồi:</strong> <span data-no-i18n>${esc(item.admin_note)}</span></span></p>` : ""}</li>`;
    }).join("");
    return `<details class="fb-history"><summary>${icon("clock")}<span>Góp ý đã gửi</span> <span class="badge badge-muted">${items.length}</span></summary><ul class="fb-list">${rows}</ul></details>`;
}

export async function openFeedback(opener) {
    const page = window.location.hash.slice(1) || "/";
    const mine = await api("/me/feedback").then(data => data.items, () => []);
    openModal(`<form class="stack fb-form" data-fb-form><div class="row-between"><h2 class="h-ic">${icon("chat")}<span>Góp ý cho CareerAdapt AI</span></h2><button class="btn btn-ghost btn-sm" type="button" data-close-modal>Đóng</button></div>
        <p class="sub small">Nhóm phát triển đọc mọi góp ý. Đừng ghi mật khẩu hay thông tin cá nhân nhạy cảm.</p>
        <fieldset class="fb-kinds"><legend class="sr-only">Loại góp ý</legend>${Object.entries(FEEDBACK_KINDS).map(([id, label], index) => `<label class="fb-kind"><input type="radio" name="kind" value="${id}" ${index === 0 ? "checked" : ""}><span>${label}</span></label>`).join("")}</fieldset>
        <label class="field"><span>Nội dung</span><textarea class="input" name="message" rows="5" minlength="5" maxlength="2000" required placeholder="Bạn gặp gì, ở bước nào, mong muốn điều gì?"></textarea></label>
        <p class="sub small fb-page">${icon("link")}<span>Gửi kèm trang đang mở:</span> <code data-no-i18n>${esc(page)}</code></p>
        <div class="modal-actions"><button class="btn btn-primary" type="submit">${icon("arrow")}<span>Gửi góp ý</span></button></div>
        ${history(mine)}</form>`);
    const form = document.querySelector("[data-fb-form]");
    form.querySelector("textarea").focus();
    form.addEventListener("submit", event => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const values = new FormData(form);
        withBusy(form.querySelector("button[type=submit]"), async () => {
            await api("/feedback", { method: "POST", body: { kind: values.get("kind"), message: String(values.get("message")).trim(), page } });
            closeModal();
            toast("Đã gửi góp ý. Cảm ơn bạn!", "good");
            opener?.focus?.();
        });
    });
}

/** The header button, placed before the guide button. */
export function initFeedback() {
    const bell = document.querySelector(".topbar .bell-wrap");
    if (!bell || document.getElementById("feedback-btn")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-btn feedback-btn";
    button.id = "feedback-btn";
    button.setAttribute("aria-label", "Góp ý");
    button.title = "Góp ý";
    button.innerHTML = icon("chat");
    button.addEventListener("click", () => openFeedback(button));
    (document.getElementById("tour-btn") || bell).before(button);
}
