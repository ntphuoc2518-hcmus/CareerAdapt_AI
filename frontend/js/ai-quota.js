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
    const unlock = exhausted ? `<div class="aiq-unlock"><button type="button" class="btn btn-secondary btn-sm" data-act="aiq-clear-refusal">${icon("refresh")}<span>Mở khóa thử lại</span></button><span class="sub small">Dùng sau khi đã đổi khóa API hoặc nâng gói trả phí</span></div>` : "";
    return `<div class="aiq-part"><div class="aiq-head">${icon("sparkles")}<span>Nhà cung cấp AI${model ? ` · <span data-no-i18n>${esc(model)}</span>` : ""}</span><span class="badge badge-${tone}">${label}</span></div>${figure}${reset}${tier}${unlock}</div>`;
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

/** 6.8.1: the learner's own AI tokens, as one button in the Assistant header (what is usable now, coloured by real state). */
export function quotaChip(data) {
    const own = data?.budget?.user;
    if (!own) return null;
    const usage = data.usage || {};
    const quota = data.provider_quota || {};
    const effective = usage.effective_remaining ?? own.remaining;
    const left = Math.max(0, Math.round((100 * effective) / (own.limit || 1)));
    if (quota.state === "NOT_CONFIGURED") {
        return { text: "Tắt AI", percent: 0, tone: "is-paused", label: "Chưa cấu hình AI, Trợ lý trả lời theo dữ liệu" };
    }
    if (quota.state === "EXHAUSTED" || usage.system_budget_out) {
        const label = quota.state === "EXHAUSTED"
            ? `AI chung tạm hết lượt, ngân sách cá nhân vẫn còn ${left}%`
            : "Ngân sách token chung hôm nay đã hết";
        return { text: "Tạm dừng", percent: left, tone: "is-paused", label };
    }
    if (left === 0) {
        return { text: "0%", percent: 0, tone: "is-bad", label: "Bạn đã dùng hết token AI hôm nay" };
    }
    if (quota.state === "LOW" && quota.remaining != null) {
        return { text: `~${quota.remaining} lượt`, percent: left, tone: "is-warn", label: `AI chung còn khoảng ${quota.remaining} lượt hôm nay · token cá nhân còn ${left}%` };
    }
    const tone = left <= 20 || quota.state === "BUSY" ? "is-warn" : "is-ok";
    const turns = usage.estimated_turns_left;
    const label = turns ? `Token AI còn ${left}% (ước tính còn khoảng ${number(turns)} lượt hỏi)` : `Token AI của bạn còn ${left}%`;
    return { text: `${left}%`, percent: left, tone, label };
}

/** What the button opens: real usability banner first when paused/limited, practical turns-left estimate, accurate
 * per-turn average (excluding auto-embeddings), and clear separation of interactive vs background usage. */
export function quotaDetail(data) {
    const own = data.budget.user;
    const usage = data.usage || { tasks: [] };
    const quota = data.provider_quota || {};
    const effective = usage.effective_remaining ?? own.remaining;
    const left = Math.max(0, Math.round((100 * effective) / (own.limit || 1)));
    const paused = quota.state === "EXHAUSTED" || quota.state === "NOT_CONFIGURED" || Boolean(usage.system_budget_out);
    const tone = paused ? "paused" : left === 0 ? "bad" : left <= 20 || quota.state === "LOW" ? "warn" : "good";
    const circumference = 2 * Math.PI * 30;
    const ring = `<svg class="aiq-ring is-${tone}" viewBox="0 0 72 72" role="img" aria-label="Còn ${left}%"><circle cx="36" cy="36" r="30" class="aiq-ring-track"/><circle cx="36" cy="36" r="30" class="aiq-ring-fill" stroke-dasharray="${((circumference * left) / 100).toFixed(1)} ${circumference.toFixed(1)}"/></svg><span class="aiq-ring-label"><b>${left}%</b><small>cá nhân</small></span>`;

    const turns = usage.estimated_turns_left;
    const turnsLine = paused
        ? `<p class="aiq-turns is-paused">Tạm chuyển sang tra cứu dữ liệu (không trừ token)</p>`
        : left === 0
            ? `<p class="aiq-turns is-bad">Bạn đã dùng hết ngân sách cá nhân hôm nay</p>`
            : turns != null
                ? `<p class="aiq-turns">Còn hỏi được khoảng <b>${number(turns)} lượt</b> hôm nay</p>`
                : "";

    const facts = [
        ["chart", "Đã dùng", number(own.used)],
        ["pulse", "Trung bình/bước", usage.average_per_call ? `≈ ${number(usage.average_per_call)}` : "Chưa tính"],
        ["clock", "Giới hạn nhịp", usage.rate_per_minute ? `${usage.rate_per_minute} lượt/phút` : "—"],
        ["refresh", "Đặt lại", fmtDateTime(usage.resets_at || data.budget.day_started_at)],
    ];

    let service = "";
    if (quota.state === "NOT_CONFIGURED") {
        service = `<div class="aiq-service">${icon("info")}<div><strong>Chế độ không dùng AI ngoài</strong><span>Trợ lý vẫn tra cứu kho kiến thức và dữ liệu học tập của bạn mà không tốn token.</span></div></div>`;
    } else if (quota.state === "EXHAUSTED") {
        service = `<div class="aiq-service is-paused">${icon("pause")}<div><strong>Lượt gọi AI chung hôm nay đã hết${quota.resets_at ? ` · mở lại ${fmtDateTime(quota.resets_at)}` : ""}</strong><span>Ngân sách cá nhân của bạn vẫn còn ${left}% (${number(effective)} token), nhưng khóa kết nối AI chung đã chạm trần lượt/ngày của nhà cung cấp. Trong lúc chờ, Trợ lý vẫn trả lời từ dữ liệu của bạn và không trừ token.</span></div></div>`;
    } else if (usage.system_budget_out) {
        service = `<div class="aiq-service is-paused">${icon("pause")}<div><strong>Ngân sách token chung hôm nay đã hết</strong><span>Mở lại lúc ${fmtDateTime(usage.resets_at || data.budget.day_started_at)}. Trong lúc chờ, Trợ lý vẫn trả lời từ dữ liệu của bạn.</span></div></div>`;
    } else if (quota.state === "BUSY") {
        service = `<div class="aiq-service is-paused">${icon("clock")}<div><strong>Đang chạm giới hạn tốc độ tạm thời</strong><span>Hãy chờ ít giây rồi gửi lại; token cá nhân của bạn không bị trừ cho lượt bị từ chối.</span></div></div>`;
    } else if (quota.limit) {
        service = `<div class="aiq-service ${quota.state === "LOW" ? "is-paused" : ""}">${icon("sparkles")}<div><strong>AI chung còn khoảng ${quota.remaining}/${quota.limit} lượt hôm nay</strong><span>Hạn mức lượt gọi của nhà cung cấp dùng chung cho toàn hệ thống (ước tính).</span></div></div>`;
    }

    const interactiveCalls = usage.interactive_calls ?? usage.calls ?? 0;
    const summaryRight = interactiveCalls
        ? `${interactiveCalls} bước xử lý · ${number(own.used)} token`
        : own.used ? `${number(own.used)} token tự động` : "";

    const top = Math.max(1, ...usage.tasks.map(task => task.tokens));
    const used = usage.tasks.length
        ? `<ul class="aiq-uses">${usage.tasks.map(task => `<li><div class="aiq-use-head"><span>${esc(task.label)}</span><b>${number(task.tokens)}</b></div><span class="aiq-use-bar" aria-hidden="true"><i style="width:${Math.max(2, Math.round((100 * task.tokens) / top))}%"></i></span><small>${task.background ? `Tự động (${task.calls} lần)` : `${task.calls} bước xử lý`}</small></li>`).join("")}</ul>`
        : `<p class="sub small">Hôm nay bạn chưa dùng token AI nào.</p>`;
    return `<div class="aiq-detail">
        <button type="button" class="aiq-back" data-assistant="back">${icon("arrow")}<span>Quay lại trò chuyện</span></button>
        ${paused || quota.state === "BUSY" || quota.state === "LOW" ? service : ""}
        <section class="aiq-hero"><div class="aiq-ring-box">${ring}</div>
            <div class="aiq-hero-main"><span class="aiq-eyebrow">Ngân sách token cá nhân hôm nay</span><strong class="aiq-big">${number(effective)}<small> / ${number(own.limit)}</small></strong>
                ${turnsLine}
                <ul class="aiq-facts">${facts.map(([name, label, value]) => `<li>${icon(name)}<span>${label}</span><b>${value}</b></li>`).join("")}</ul></div></section>
        ${!(paused || quota.state === "BUSY" || quota.state === "LOW") ? service : ""}
        <section class="aiq-section"><div class="aiq-section-head"><h3>Chi tiết sử dụng hôm nay</h3>${summaryRight ? `<span class="sub small">${summaryRight}</span>` : ""}</div>${used}</section>
        <details class="aiq-tips"><summary>${icon("sparkles")}<span>Mẹo dùng AI tiết kiệm</span></summary><ul>
            <li>Hỏi gọn một ý mỗi lần; câu dài và ảnh đính kèm tốn nhiều token hơn.</li>
            <li>Bấm nút + (hội thoại mới) khi đổi chủ đề: hội thoại dài gửi lại cả phần trước nên tốn hơn.</li>
            <li>Phân tích JD, gợi ý học liệu và nhận xét lộ trình được lưu lại; mở lại trong ngày không tốn thêm.</li>
            <li>Khi hết lượt chung hoặc hết token, Trợ lý vẫn trả lời từ dữ liệu của bạn mà không dùng AI.</li></ul></details></div>`;
}
