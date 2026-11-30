/** 6.1: the learning-progress leaderboard on the Lộ trình học tập page. Every figure comes from
 *  GET /me/journey/leaderboard (counted from each learner's own study sessions and checks); this file only draws it.
 *  Other learners stay anonymous unless they chose to show their name. */
import { api, esc, fmtDate, toast } from "./core.js";
import { icon } from "./icons.js";

const PERIODS = [["7", "7 ngày"], ["30", "30 ngày"], ["all", "Toàn bộ"]];
const SORTS = [["hours", "Giờ học", "clock"], ["checks", "Bài kiểm tra", "quiz"], ["lessons", "Bài đã đạt", "check"], ["days", "Ngày học", "calendar"]];
const STATUS_TONES = { COMPLETED: "badge-good", ACTIVE: "badge-info", PAUSED: "badge-warn", NOT_STARTED: "badge-muted" };
let state = { period: "30", sort: "hours" };

const hours = value => `${Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} giờ`;

function person(row) {
    const face = row.avatar ? `<img class="pb-avatar" src="${row.avatar}" alt="">` : `<span class="pb-avatar is-empty" aria-hidden="true">${icon("user")}</span>`;
    return `<span class="pb-person">${face}<span><strong ${row.is_me ? "" : "data-no-i18n"}>${esc(row.name)}</strong>${row.last_active ? `<small>Học gần nhất ${fmtDate(row.last_active)}</small>` : ""}</span></span>`;
}

function rowView(row, sort) {
    const cell = (key, html) => `<td class="num ${sort === key ? "is-sorted" : ""}">${html}</td>`;
    return `<tr class="${row.is_me ? "is-me" : ""}"><td class="pb-rank"><span class="pb-rank-no ${row.rank <= 3 ? `is-top${row.rank}` : ""}">${row.rank}</span></td>
        <td>${person(row)}</td><td><span class="badge ${STATUS_TONES[row.status] || ""}">${esc(row.status_label)}</span></td>
        ${cell("hours", hours(row.study_hours))}${cell("days", row.study_days)}
        ${cell("checks", `<span title="${row.lesson_checks} kiểm tra hoàn thành · ${row.reviews} mini-test ôn tập">${row.checks}</span>`)}
        ${cell("lessons", `<span class="pb-lessons"><span>${row.lessons_passed}/${row.lessons_total || "—"}</span><span class="meter pb-meter" role="img" aria-label="${row.percent}%"><span style="width:${row.percent}%"></span></span></span>`)}</tr>`;
}

function mineView(data) {
    const me = data.me;
    if (!me) return `<p class="pb-note">${icon("info")}<span>Bạn chưa có trong bảng xếp hạng. Bảng chỉ gồm người đã hoàn tất Quy trình Career Adapt và có lộ trình học.</span></p>`;
    const tile = (name, label, value, sub = "") => `<div class="pb-tile">${icon(name)}<span>${label}</span><strong>${value}</strong>${sub ? `<small>${sub}</small>` : ""}</div>`;
    return `<div class="pb-mine">
        <div class="pb-place"><span>Vị trí của bạn</span><strong>${data.top_percent ? `Top ${data.top_percent}%` : `Hạng ${me.rank}`}</strong><small>Hạng ${me.rank}/${data.total} · <span class="badge ${STATUS_TONES[me.status] || ""}">${esc(me.status_label)}</span></small></div>
        ${tile("clock", "Giờ học", hours(me.study_hours), data.group ? `Trung bình nhóm ${hours(data.group.average_hours)}` : "")}
        ${tile("calendar", "Ngày có học", me.study_days)}
        ${tile("quiz", "Bài kiểm tra đã làm", me.checks, `${me.lesson_checks} hoàn thành · ${me.reviews} ôn tập`)}
        ${tile("check", "Bài học đã đạt", `${me.lessons_passed}/${me.lessons_total || "—"}`, `${me.percent}% lộ trình`)}
    </div>`;
}

function draw(slot, data) {
    const chips = (items, current, attr) => items.map(([value, label, name]) => `<button type="button" class="pb-chip" data-pb-${attr}="${value}" aria-pressed="${value === current}">${name ? icon(name) : ""}<span>${label}</span></button>`).join("");
    const head = (key, label) => `<th class="num ${data.sort === key ? "is-sorted" : ""}">${label}</th>`;
    const statuses = data.group ? Object.entries(data.group.status_counts).filter(([, count]) => count).map(([key, count]) => `<span class="badge ${STATUS_TONES[key]}">${esc({ COMPLETED: "Hoàn thành lộ trình", ACTIVE: "Đang học", PAUSED: "Tạm nghỉ", NOT_STARTED: "Chưa bắt đầu" }[key])}: ${count}</span>`).join("") : "";
    slot.innerHTML = `<section class="card pb-card" id="pb-board">
        <div class="pb-head"><div><h2 class="h-ic">${icon("trophy")}<span>Bảng xếp hạng học tập</span></h2><p class="sub small">So sánh quá trình học: giờ học, ngày học, bài kiểm tra đã làm và bài học đã đạt. Không so sánh mức kỹ năng.</p></div>
            <button type="button" class="rm-switch pb-visible" role="switch" aria-checked="${data.visible}" data-pb-visible><span class="rm-switch-track" aria-hidden="true"></span><span class="rm-switch-label">Hiện tên tôi</span></button></div>
        ${mineView(data)}
        <div class="pb-controls"><div class="pb-chips" role="group" aria-label="Khoảng thời gian">${chips(PERIODS, data.period, "period")}</div><div class="pb-chips" role="group" aria-label="Xếp theo">${chips(SORTS, data.sort, "sort")}</div></div>
        <div class="table-wrap pb-table"><table><thead><tr><th>Hạng</th><th>Người học</th><th>Trạng thái</th>${head("hours", "Giờ học")}${head("days", "Ngày học")}${head("checks", "Bài kiểm tra")}${head("lessons", "Bài đã đạt")}</tr></thead>
            <tbody>${data.board.map(row => rowView(row, data.sort)).join("")}</tbody></table></div>
        ${data.group ? `<div class="pb-group"><span class="sub small">${data.total} người học · trung bình ${hours(data.group.average_hours)} và ${data.group.average_checks} bài kiểm tra mỗi người.</span><span class="pb-statuses">${statuses}</span></div>`
            : `<p class="pb-note">${icon("info")}<span>Số liệu nhóm hiện khi có từ ${data.min_cohort} người học trở lên (hiện có ${data.total}).</span></p>`}
        <p class="pb-rule">${icon("info")}<span>${esc(data.rule)} Người khác hiện là "Học viên ẩn danh" nếu họ không bật Hiện tên.</span></p>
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
