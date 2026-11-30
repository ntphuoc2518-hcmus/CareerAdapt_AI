/** 6.8: how much AI is left today. The provider (Gemini) never says how many requests are left; the server counts our
 * own calls since the provider's day began and takes the limit from the provider's last refusal, so the remaining
 * number is shown as an estimate. The token budget is the system's own limit and is exact. */
import { esc, fmtDateTime } from "./core.js";
import { icon } from "./icons.js";

const STATES = {
    OK: ["good", "Còn hạn mức"], LOW: ["warn", "Sắp hết hạn mức"], EXHAUSTED: ["bad", "Đã hết hạn mức hôm nay"], BUSY: ["warn", "Đang bị giới hạn tần suất"],
    UNKNOWN: ["muted", "Chưa biết hạn mức"], NOT_CONFIGURED: ["muted", "Chưa cấu hình AI"],
};
const number = value => Number(value || 0).toLocaleString("vi-VN");
const meter = (used, limit) => {
    const percent = limit ? Math.min(100, Math.round((100 * used) / limit)) : 0;
    return `<span class="meter aiq-meter ${percent >= 100 ? "is-bad" : percent >= 80 ? "is-warn" : ""}" role="img" aria-label="${percent}%"><span style="width:${percent}%"></span></span>`;
};

function providerBlock(quota, model) {
    const [tone, label] = STATES[quota.state] || STATES.UNKNOWN;
    // When the provider refused for the day, its own count is full even if we recorded fewer calls (the key may be used
    // elsewhere, or retries counted); the bar follows the provider and the text says what we recorded.
    const exhausted = quota.state === "EXHAUSTED";
    const recorded = exhausted && quota.used_today < quota.limit
        ? `nhà cung cấp đã tính đủ ${quota.limit} lượt; hệ thống ghi nhận ${quota.used_today} lượt từ ${fmtDateTime(quota.day_started_at)} (phần còn lại có thể từ nơi khác dùng cùng khóa)`
        : `yêu cầu còn lại (ước tính) · đã dùng ${quota.used_today} từ ${fmtDateTime(quota.day_started_at)}`;
    const figure = quota.limit
        ? `<strong>${quota.remaining ?? "—"}<small>/${quota.limit}</small></strong><span class="sub small">${recorded}</span>${meter(exhausted ? quota.limit : quota.used_today, quota.limit)}`
        : `<strong>—</strong><span class="sub small">${quota.state === "NOT_CONFIGURED" ? "Dịch vụ AI chưa được cấu hình." : `Nhà cung cấp chưa cho biết hạn mức. Đã gửi ${quota.used_today ?? 0} yêu cầu hôm nay.`}</span>`;
    const reset = quota.resets_at ? `<p class="aiq-reset">${icon("clock")}<span>Mở lại khoảng <strong>${fmtDateTime(quota.resets_at)}</strong>. Trong lúc chờ, các tính năng dùng kết quả theo quy tắc.</span></p>` : "";
    const tier = quota.free_tier ? `<p class="sub small">Khóa API đang dùng gói miễn phí của nhà cung cấp${quota.limit ? ` (${quota.limit} yêu cầu mỗi ngày cho mỗi mô hình)` : ""}. Muốn nhiều hơn cần nâng gói trả phí cho khóa.</p>` : "";
    return `<div class="aiq-part"><div class="aiq-head">${icon("sparkles")}<span>Nhà cung cấp AI${model ? ` · <span data-no-i18n>${esc(model)}</span>` : ""}</span><span class="badge badge-${tone}">${label}</span></div>${figure}${reset}${tier}</div>`;
}

function budgetBlock(title, part) {
    return `<div class="aiq-part"><div class="aiq-head">${icon("chart")}<span>${title}</span></div><strong>${number(part.remaining)}<small>/${number(part.limit)}</small></strong><span class="sub small">token còn lại hôm nay · đã dùng ${number(part.used)}</span>${meter(part.used, part.limit)}</div>`;
}

/** Administrator: provider quota, the system's and their own token budget, and what used it today. */
export function quotaCard(data) {
    const quota = data.provider_quota;
    const tasks = data.tasks?.length ? `<table class="aiq-tasks"><thead><tr><th>Tính năng</th><th class="num">Lượt gọi</th><th class="num">Bị từ chối</th><th class="num">Token</th></tr></thead><tbody>${data.tasks.map(task => `<tr><td>${esc(task.label)}</td><td class="num">${task.calls}</td><td class="num">${task.refused || 0}</td><td class="num">${number(task.tokens)}</td></tr>`).join("")}</tbody></table>` : `<p class="sub small">Hôm nay chưa có lượt gọi AI nào.</p>`;
    return `<section class="adm-block aiq-card"><h3 class="h-ic">${icon("sparkles")}<span>Hạn mức AI hôm nay</span></h3>
        <div class="aiq-grid">${providerBlock(quota, quota.provider_model || data.model)}${budgetBlock("Ngân sách token của hệ thống", data.budget.total)}</div>
        <details class="aiq-more"><summary>Lượt gọi AI theo tính năng từ ${fmtDateTime(quota.day_started_at || data.checked_at)}</summary>${tasks}</details>
        <p class="sub small">Nhà cung cấp không công bố số yêu cầu còn lại; con số còn lại được tính từ lượt gọi của hệ thống và có thể lệch nếu khóa API dùng ở nơi khác. Cập nhật lúc ${fmtDateTime(data.checked_at)}.</p></section>`;
}

/** 6.8.1: the learner's own AI tokens, as one button in the Assistant header (what is left, coloured by state). */
export function quotaChip(data) {
    const own = data?.budget?.user;
    if (!own) return null;
    const left = Math.max(0, Math.round((100 * own.remaining) / (own.limit || 1)));
    const providerOut = data.provider_quota?.state === "EXHAUSTED";
    // Red only when the learner's own tokens are gone; when the shared service is paused for the day it is grey.
    const tone = left === 0 ? "is-bad" : providerOut ? "is-paused" : left <= 20 ? "is-warn" : "is-ok";
    const label = providerOut && left > 0 ? `AI tạm hết lượt, token của bạn còn ${left}%` : `Token AI của bạn còn ${left}%`;
    return { text: `${left}%`, percent: left, tone, label };
}

/** What the button opens (6.8.2 layout): a ring with what is left, three small facts, the shared service's state as a
 * quiet note, what used the tokens today as bars, and the tips folded away. */
export function quotaDetail(data) {
    const own = data.budget.user;
    const usage = data.usage || { tasks: [] };
    const quota = data.provider_quota || {};
    const left = Math.max(0, Math.round((100 * own.remaining) / (own.limit || 1)));
    const tone = left === 0 ? "bad" : left <= 20 ? "warn" : "good";
    const circumference = 2 * Math.PI * 30;
    const ring = `<svg class="aiq-ring is-${tone}" viewBox="0 0 72 72" role="img" aria-label="Còn ${left}%"><circle cx="36" cy="36" r="30" class="aiq-ring-track"/><circle cx="36" cy="36" r="30" class="aiq-ring-fill" stroke-dasharray="${((circumference * left) / 100).toFixed(1)} ${circumference.toFixed(1)}"/></svg><span class="aiq-ring-label"><b>${left}%</b><small>còn lại</small></span>`;
    const facts = [
        ["chart", "Đã dùng", number(own.used)],
        ["pulse", "Mỗi lượt", usage.average_per_call ? `≈ ${number(usage.average_per_call)}` : "—"],
        ["refresh", "Đặt lại", fmtDateTime(usage.resets_at || data.budget.day_started_at)],
    ];
    const service = quota.state === "EXHAUSTED"
        ? `<div class="aiq-service is-paused">${icon("pause")}<div><strong>AI chung tạm hết lượt${quota.resets_at ? ` · mở lại ${fmtDateTime(quota.resets_at)}` : ""}</strong><span>Trong lúc chờ, Trợ lý vẫn trả lời từ dữ liệu của bạn và không trừ token.</span></div></div>`
        : quota.limit ? `<div class="aiq-service">${icon("sparkles")}<div><strong>AI chung còn khoảng ${quota.remaining}/${quota.limit} lượt hôm nay</strong><span>Dùng chung cho cả hệ thống, con số là ước tính.</span></div></div>` : "";
    const top = Math.max(1, ...usage.tasks.map(task => task.tokens));
    const used = usage.tasks.length
        ? `<ul class="aiq-uses">${usage.tasks.map(task => `<li><div class="aiq-use-head"><span>${esc(task.label)}</span><b>${number(task.tokens)}</b></div><span class="aiq-use-bar" aria-hidden="true"><i style="width:${Math.max(2, Math.round((100 * task.tokens) / top))}%"></i></span><small>${task.calls} lượt</small></li>`).join("")}</ul>`
        : `<p class="sub small">Hôm nay bạn chưa dùng token AI nào.</p>`;
    return `<div class="aiq-detail">
        <button type="button" class="aiq-back" data-assistant="back">${icon("arrow")}<span>Quay lại trò chuyện</span></button>
        <section class="aiq-hero"><div class="aiq-ring-box">${ring}</div>
            <div class="aiq-hero-main"><span class="aiq-eyebrow">Token AI của bạn hôm nay</span><strong class="aiq-big">${number(own.remaining)}<small> / ${number(own.limit)}</small></strong>
                <ul class="aiq-facts">${facts.map(([name, label, value]) => `<li>${icon(name)}<span>${label}</span><b>${value}</b></li>`).join("")}</ul></div></section>
        ${service}
        <section class="aiq-section"><div class="aiq-section-head"><h3>Bạn đã dùng cho</h3>${usage.calls ? `<span class="sub small">${usage.calls} lượt · ${number(own.used)} token</span>` : ""}</div>${used}</section>
        <details class="aiq-tips"><summary>${icon("sparkles")}<span>Mẹo dùng AI tiết kiệm</span></summary><ul>
            <li>Hỏi gọn một ý mỗi lần; câu dài và ảnh đính kèm tốn nhiều token hơn.</li>
            <li>Bấm nút + (hội thoại mới) khi đổi chủ đề: hội thoại dài gửi lại cả phần trước nên tốn hơn.</li>
            <li>Phân tích JD, gợi ý học liệu và nhận xét lộ trình được lưu lại; mở lại trong ngày không tốn thêm.</li>
            <li>Khi hết token, Trợ lý vẫn trả lời từ dữ liệu của bạn, chỉ không dùng AI.</li></ul></details></div>`;
}
