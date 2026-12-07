/** Question inputs shared by mini-tests and the Test Center. */
import { esc } from "../core.js";
import { icon } from "../icons.js";

const GRIP_SVG = `<svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden="true"><circle cx="5.5" cy="3.5" r="1.3"/><circle cx="10.5" cy="3.5" r="1.3"/><circle cx="5.5" cy="8" r="1.3"/><circle cx="10.5" cy="8" r="1.3"/><circle cx="5.5" cy="12.5" r="1.3"/><circle cx="10.5" cy="12.5" r="1.3"/></svg>`;
const UP_SVG = `<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3.5 10 4.5-4.5L12.5 10"/></svg>`;
const DOWN_SVG = `<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3.5 6 4.5 4.5L12.5 6"/></svg>`;

export function questionInput(item, saved = null) {
    const name = `item_${esc(item.item_id)}`;
    if (item.type === "single" || item.type === "multiple") {
        const kind = item.type === "single" ? "radio" : "checkbox";
        const chosen = Array.isArray(saved) ? saved : [saved];
        return item.options.map(option => `<label class="option"><input type="${kind}" name="${name}" value="${esc(option.id)}" ${chosen.includes(option.id) ? "checked" : ""}><span>${esc(option.text)}</span></label>`).join("");
    }
    if (item.type === "numeric") {
        return `<label class="field"><span>Đáp án${item.unit ? ` (${esc(item.unit)})` : ""}</span><input class="input" name="${name}" inputmode="decimal" autocomplete="off" value="${esc(saved ?? "")}" style="max-width:240px"></label>`;
    }
    const answered = Array.isArray(saved) && saved.length > 0;
    const order = answered ? saved.map(id => item.options.find(option => option.id === id)).filter(Boolean) : item.options;
    const total = order.length;
    return `<div class="ord-wrap ${answered ? "is-answered" : ""}">
        <ol class="ord-list" data-ordering="${esc(item.item_id)}">${order.map((option, idx) => `
            <li class="ord-item" data-option="${esc(option.id)}" tabindex="0">
                <span class="ord-grip" title="Kéo để đổi vị trí">${GRIP_SVG}</span>
                <span class="ord-num" aria-hidden="true">${idx + 1}</span>
                <span class="ord-text">${esc(option.text)}</span>
                <div class="ord-btns">
                    <button type="button" class="ord-btn" data-move="-1" aria-label="Chuyển lên" title="Chuyển lên" ${idx === 0 ? "disabled" : ""}>${UP_SVG}</button>
                    <button type="button" class="ord-btn" data-move="1" aria-label="Chuyển xuống" title="Chuyển xuống" ${idx === total - 1 ? "disabled" : ""}>${DOWN_SVG}</button>
                </div>
            </li>`).join("")}</ol>
        <div class="ord-foot">
            <span class="ord-hint">${answered ? `${icon("check")}<span>Đã ghi nhận thứ tự bạn chọn.</span>` : `<span>Kéo thả dòng hoặc bấm mũi tên để sắp xếp theo thứ tự đúng.</span>`}</span>
            ${answered ? "" : `<button type="button" class="btn btn-secondary btn-sm" data-ord-confirm>${icon("check")}<span>Giữ thứ tự hiện tại</span></button>`}
        </div>
    </div>`;
}

export function readAnswer(root, item) {
    const name = `item_${item.item_id}`;
    if (item.type === "single") return root.querySelector(`[name="${name}"]:checked`)?.value ?? null;
    if (item.type === "multiple") return [...root.querySelectorAll(`[name="${name}"]:checked`)].map(input => input.value);
    if (item.type === "numeric") return root.querySelector(`[name="${name}"]`)?.value.trim() ?? "";
    return [...root.querySelectorAll(`[data-ordering="${item.item_id}"] [data-option]`)].map(row => row.dataset.option);
}

function syncOrderingList(list, movedRow = null) {
    if (!list) return;
    const rows = [...list.querySelectorAll("[data-option]")];
    rows.forEach((row, idx) => {
        const num = row.querySelector(".ord-num");
        if (num) num.textContent = String(idx + 1);
        const up = row.querySelector('[data-move="-1"]');
        const down = row.querySelector('[data-move="1"]');
        if (up) up.disabled = idx === 0;
        if (down) down.disabled = idx === rows.length - 1;
    });
    const wrap = list.closest(".ord-wrap");
    if (wrap && !wrap.classList.contains("is-answered")) {
        wrap.classList.add("is-answered");
        const foot = wrap.querySelector(".ord-foot");
        if (foot) foot.innerHTML = `<span class="ord-hint">${icon("check")}<span>Đã ghi nhận thứ tự bạn chọn.</span></span>`;
    }
    if (movedRow) {
        movedRow.classList.remove("is-moved");
        void movedRow.offsetWidth;
        movedRow.classList.add("is-moved");
    }
    (movedRow || rows[0])?.dispatchEvent(new Event("input", { bubbles: true }));
}

/** Up/Down buttons and "Giữ thứ tự hiện tại" confirmation button. */
document.addEventListener("click", event => {
    const confirmBtn = event.target.closest("[data-ord-confirm]");
    if (confirmBtn) {
        const list = confirmBtn.closest(".ord-wrap")?.querySelector("[data-ordering]");
        syncOrderingList(list);
        return;
    }
    const button = event.target.closest("[data-move]");
    if (!button || button.disabled) return;
    const row = button.closest("[data-option]");
    const list = row?.closest("[data-ordering]");
    const sibling = button.dataset.move === "-1" ? row?.previousElementSibling : row?.nextElementSibling;
    if (!row || !list || !sibling) return;
    if (button.dataset.move === "-1") sibling.before(row); else sibling.after(row);
    syncOrderingList(list, row);
});

/** Keyboard reordering (ArrowUp / ArrowDown when focused on an ordering item). */
document.addEventListener("keydown", event => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    const row = event.target.closest?.(".ord-item[data-option]");
    if (!row || event.target.closest("button")) return;
    const list = row.closest("[data-ordering]");
    const up = event.key === "ArrowUp";
    const sibling = up ? row.previousElementSibling : row.nextElementSibling;
    if (!list || !sibling) return;
    event.preventDefault();
    if (up) sibling.before(row); else sibling.after(row);
    row.focus();
    syncOrderingList(list, row);
});

/** Pointer drag-and-drop (works seamlessly with mouse, trackpad, and touch screens). */
let dragState = null;
document.addEventListener("pointerdown", event => {
    if (event.button !== 0 && event.pointerType === "mouse") return;
    if (event.target.closest("button, a, input")) return;
    const row = event.target.closest(".ord-item[data-option]");
    const list = row?.closest("[data-ordering]");
    if (!row || !list) return;
    dragState = { row, list, pointerId: event.pointerId, startY: event.clientY, active: false, moved: false };
});

document.addEventListener("pointermove", event => {
    if (!dragState || event.pointerId !== dragState.pointerId) return;
    const dy = event.clientY - dragState.startY;
    if (!dragState.active) {
        if (Math.abs(dy) < 5) return;
        dragState.active = true;
        dragState.row.classList.add("is-dragging");
        dragState.list.classList.add("is-dragging-list");
        try { dragState.row.setPointerCapture(event.pointerId); } catch { /* ignore */ }
    }
    event.preventDefault();
    const siblings = [...dragState.list.querySelectorAll("[data-option]")].filter(item => item !== dragState.row);
    for (const sibling of siblings) {
        const box = sibling.getBoundingClientRect();
        const mid = box.top + box.height / 2;
        if (event.clientY < mid && sibling.compareDocumentPosition(dragState.row) & Node.DOCUMENT_POSITION_FOLLOWING) {
            sibling.before(dragState.row);
            dragState.moved = true;
            syncOrderingList(dragState.list);
            break;
        }
        if (event.clientY > mid && sibling.compareDocumentPosition(dragState.row) & Node.DOCUMENT_POSITION_PRECEDING) {
            sibling.after(dragState.row);
            dragState.moved = true;
            syncOrderingList(dragState.list);
            break;
        }
    }
}, { passive: false });

function endDrag(event) {
    if (!dragState || (event && event.pointerId !== dragState.pointerId)) return;
    const { row, list, active } = dragState;
    dragState = null;
    if (!active) return;
    row.classList.remove("is-dragging");
    list.classList.remove("is-dragging-list");
    syncOrderingList(list, row);
}
document.addEventListener("pointerup", endDrag);
document.addEventListener("pointercancel", endDrag);
