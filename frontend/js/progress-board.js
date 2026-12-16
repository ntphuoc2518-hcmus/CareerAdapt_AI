/** 6.1: the learning-progress leaderboard on the Lộ trình học tập page. Every figure comes from
 *  GET /me/journey/leaderboard (counted from each learner's own study sessions and checks); this file only draws it.
 *  Other learners stay anonymous unless they chose to show their name. */
import { api, esc, fmtDate, toast } from "./core.js";
import { icon } from "./icons.js";

const PERIODS = [["7", "7 ngày"], ["30", "30 ngày"], ["all", "Toàn bộ"]];
const SORTS = [["hours", "Giờ học", "clock"], ["days", "Ngày học", "calendar"], ["checks", "Kiểm tra", "quiz"], ["lessons", "Bài đã đạt", "check"]];
const STATUS_TONES = { COMPLETED: "is-done", ACTIVE: "is-active", PAUSED: "is-paused", NOT_STARTED: "is-idle" };
const SHORT_STATUS = { COMPLETED: "Hoàn thành", ACTIVE: "Đang học", PAUSED: "Tạm nghỉ", NOT_STARTED: "Chưa bắt đầu" };
const AVATAR_TONES = ["av-blue", "av-indigo", "av-teal", "av-amber", "av-rose", "av-violet"];
let state = { period: "30", sort: "hours" };

const hours = value => `${Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} giờ`;

function avatarTone(name) {
    let hash = 0;
    for (const ch of String(name || "")) hash = (hash * 31 + ch.charCodeAt(0)) & 0xffff;
    return AVATAR_TONES[hash % AVATAR_TONES.length];
}

function initialsOf(name) {
    const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return "?";
    return parts[parts.length - 1].slice(0, 1).toUpperCase();
}

function person(row) {
    const isAnon = !row.is_me && row.name === "Học viên ẩn danh";
    const face = row.avatar
        ? `<img class="pb-avatar" src="${row.avatar}" alt="">`
        : isAnon
            ? `<span class="pb-avatar is-empty" aria-hidden="true">${icon("user")}</span>`
            : `<span class="pb-avatar is-initial ${row.is_me ? "is-me" : avatarTone(row.name)}" aria-hidden="true">${esc(initialsOf(row.name))}</span>`;
    const tip = row.last_active ? `Học gần nhất ${fmtDate(row.last_active)}` : "";
    return `<span class="pb-person"${tip ? ` title="${esc(tip)}"` : ""}>${face}<strong class="pb-name" ${row.is_me || isAnon ? "" : "data-no-i18n"}>${esc(row.name)}</strong></span>`;
}

function statusPill(row) {
    const tone = STATUS_TONES[row.status] || "is-idle";
    const label = SHORT_STATUS[row.status] || row.status_label;
    return `<span class="pb-status ${tone}" title="${esc(row.status_label)}"><i aria-hidden="true"></i><span>${esc(label)}</span></span>`;
}

function rowView(row, sort) {
    const cell = (key, html) => `<td class="num ${sort === key ? "is-sorted" : ""}">${html}</td>`;
    const done = row.lessons_total > 0 && row.percent >= 100;
    return `<tr class="${row.is_me ? "is-me" : ""}"><td class="pb-rank"><span class="pb-rank-no ${row.rank <= 3 ? `is-top${row.rank}` : ""}">${row.rank}</span></td>
        <td class="pb-col-person">${person(row)}</td><td class="pb-col-status">${statusPill(row)}</td>
        ${cell("hours", hours(row.study_hours))}${cell("days", row.study_days)}
        ${cell("checks", `<span title="${row.lesson_checks} hoàn thành · ${row.reviews} ôn tập">${row.checks}</span>`)}
        ${cell("lessons", `<span class="pb-lessons"><span class="pb-ratio">${row.lessons_passed}/${row.lessons_total || "—"}</span><span class="meter pb-meter ${done ? "is-done" : ""}" role="img" aria-label="${row.percent}%"><span style="width:${row.percent}%"></span></span></span>`)}</tr>`;
}

function mineView(data) {
    const me = data.me;
    if (!me) return `<p class="pb-note">${icon("info")}<span>Hoàn tất Quy trình Career Adapt để xuất hiện trên bảng xếp hạng.</span></p>`;
    const stat = (name, label, value, tip = "") => `<div class="pb-tile"${tip ? ` title="${esc(tip)}"` : ""}>${icon(name)}<div><strong>${value}</strong><span>${label}</span></div></div>`;
    return `<div class="pb-mine">
        <div class="pb-place"><div class="pb-place-row"><strong>#${me.rank}</strong><span class="pb-place-of">/ ${data.total}</span>${data.top_percent ? `<span class="pb-top-pill">Top ${data.top_percent}%</span>` : ""}</div><span class="pb-place-label">Vị trí của bạn</span></div>
        ${stat("clock", "Giờ học", hours(me.study_hours), data.group ? `Trung bình nhóm: ${hours(data.group.average_hours)}` : "")}
        ${stat("calendar", "Ngày học", me.study_days)}
        ${stat("quiz", "Kiểm tra", me.checks, `${me.lesson_checks} hoàn thành · ${me.reviews} ôn tập`)}
        ${stat("check", "Tiến độ", `${me.lessons_passed}/${me.lessons_total || "—"}`, `${me.percent}% lộ trình`)}
    </div>`;
}

function draw(slot, data) {
    const chips = (items, current, attr) => items.map(([value, label, name]) => `<button type="button" class="pb-chip" data-pb-${attr}="${value}" aria-pressed="${value === current}">${name ? icon(name) : ""}<span>${label}</span></button>`).join("");
    const head = (key, label) => `<th class="num ${data.sort === key ? "is-sorted" : ""}">${label}</th>`;
    const avgSummary = data.group
        ? `<span class="pb-summary"><strong>${data.total}</strong> <span>học viên</span> · <span>TB</span> <strong>${hours(data.group.average_hours)}</strong></span>`
        : `<span class="pb-summary"><strong>${data.total}</strong> <span>học viên</span></span>`;
    slot.innerHTML = `<section class="card pb-card" id="pb-board">
        ${mineView(data)}
        <div class="pb-controls">
            <div class="pb-controls-left">
                <div class="pb-seg" role="group" aria-label="Khoảng thời gian">${chips(PERIODS, data.period, "period")}</div>
                <div class="pb-chips" role="group" aria-label="Xếp theo">${chips(SORTS, data.sort, "sort")}</div>
            </div>
            <button type="button" class="rm-switch pb-visible" role="switch" aria-checked="${data.visible}" data-pb-visible><span class="rm-switch-track" aria-hidden="true"></span><span class="rm-switch-label">Hiện tên tôi</span></button>
        </div>
        <div class="table-wrap pb-table"><table><thead><tr><th class="pb-th-rank">Hạng</th><th>Học viên</th><th>Trạng thái</th>${head("hours", "Giờ học")}${head("days", "Ngày học")}${head("checks", "Kiểm tra")}${head("lessons", "Tiến độ")}</tr></thead>
            <tbody>${data.board.map(row => rowView(row, data.sort)).join("")}</tbody></table></div>
        <div class="pb-foot">${avgSummary}
            <details class="pb-rule-details"><summary>${icon("info")}<span>Cách xếp hạng</span></summary><p>${esc(data.rule)} Người khác hiện là "Học viên ẩn danh" nếu họ không bật Hiện tên.</p></details></div>
    </section>`;
}

async function load(slot) {
    const data = await api(`/me/journey/leaderboard?period=${state.period}&sort=${state.sort}`);
    draw(slot, data);
}

export async function mountProgressBoard(slot) {
    if (!slot) return;
    slot.addEventListener("click", async event => {
        const period = event.target.closest("[data-pb-period]");
        const sort = event.target.closest("[data-pb-sort]");
        const visible = event.target.closest("[data-pb-visible]");
        if (period || sort) {
            state = { period: period?.dataset.pbPeriod || state.period, sort: sort?.dataset.pbSort || state.sort };
            try { await load(slot); } catch (error) { toast(error.message, "bad"); }
        }
        if (visible) {
            const turnOn = visible.getAttribute("aria-checked") !== "true";
            try {
                await api("/career-process/leaderboard-visibility", { method: "PUT", body: { visible: turnOn } });
                toast(turnOn ? "Tên của bạn sẽ hiện trên bảng xếp hạng." : "Bạn đã ẩn danh trên bảng xếp hạng.", "good");
                await load(slot);
            } catch (error) { toast(error.message, "bad"); }
        }
    });
    try {
        await load(slot);
    } catch (error) {
        slot.innerHTML = `<section class="card pb-card"><p class="pb-note">${icon("alert")}<span>Chưa tải được bảng xếp hạng: ${esc(error.message)}</span></p></section>`;
    }
}
