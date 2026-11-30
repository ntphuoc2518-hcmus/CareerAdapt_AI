/** The coloured summary band at the top of the Kế hoạch Career Adapt tabs (same look as the Nhắc nhở band).
 *  Callers pass text that is already escaped; every figure comes from data the page already loaded. */
import { icon } from "./icons.js";

/**
 * @param {object} options
 * @param {string} options.tone   accent of this tab: brand, violet, teal, green, amber
 * @param {string} options.icon   icon name for the small label
 * @param {string} options.kicker small label above the title
 * @param {string} options.title  one sentence that says where the learner stands
 * @param {string} [options.text] one line of context under the title
 * @param {Array<[string, string]>} [options.meta] small facts shown as chips under the title: [icon, escaped text]
 * @param {Array<[string, string, string|number, string?]>} [options.stats] [icon, label, value, tone]
 */
export function pageHero({ tone = "brand", icon: name, kicker, title, text = "", meta = [], stats = [] }) {
    const tiles = stats.map(([statIcon, label, value, statTone = "brand"]) => {
        // Words and dates are set smaller than counts so every tile keeps one line.
        const wordy = String(value).length > 6 ? ' class="is-text"' : "";
        return `<div class="rm-kpi is-${statTone}"><span class="rm-kpi-icon">${icon(statIcon)}</span><b${wordy}>${value}</b><span>${label}</span></div>`;
    }).join("");
    return `<section class="rm-hero page-hero is-${tone}"><div class="rm-hero-text"><span class="rm-hero-kicker">${icon(name)}<span>${kicker}</span></span><h2>${title}</h2>${text ? `<p>${text}</p>` : ""}${meta.length ? `<ul class="rm-hero-meta">${meta.map(([metaIcon, value]) => `<li>${icon(metaIcon)}<span>${value}</span></li>`).join("")}</ul>` : ""}</div>
        ${tiles ? `<div class="rm-hero-stats" style="--n:${stats.length}">${tiles}</div>` : ""}</section>`;
}

/* 6.8.10: the light summary block of the Kế hoạch tabs (Khoảng cách kỹ năng, Tham khảo lương; Khai báo và JD and Kết
   quả bài làm have their own of the same family): an optional visual on the left (a ring, a range), the kicker, the
   title, a line under it, chips of facts, and up to three counts on the right. Callers pass escaped text. */
export function lightHero({ tone = "brand", visual = "", icon: name, kicker, title, sub = "", meta = [], body = "", stats = [] }) {
    const chips = meta.length ? `<ul class="lt-hero-meta">${meta.map(([metaIcon, value]) => `<li>${icon(metaIcon)}<span>${value}</span></li>`).join("")}</ul>` : "";
    const counts = stats.length ? `<ul class="lt-hero-stats" style="--n:${stats.length}">${stats.map(([statIcon, label, value, statTone = "", hint = ""]) => `<li class="lt-hero-stat ${statTone ? `is-${statTone}` : ""}"${hint ? ` title="${hint}"` : ""}>${icon(statIcon)}<b>${value}</b><span>${label}</span></li>`).join("")}</ul>` : "";
    return `<section class="card lt-hero is-${tone} ${visual ? "" : "no-visual"}">${visual ? `<div class="lt-hero-visual">${visual}</div>` : ""}
        <div class="lt-hero-main"><span class="lt-hero-kicker">${icon(name)}<span>${kicker}</span></span><h2>${title}</h2>${sub ? `<p class="lt-hero-sub">${sub}</p>` : ""}${chips}${body}</div>${counts}</section>`;
}

/** A ring for lightHero: `share` from 0 to 1, the big figure and the small label under it. */
export function heroRing(share, figure, label, aria) {
    const length = 2 * Math.PI * 30;
    const part = Math.max(0, Math.min(1, Number(share) || 0));
    return `<div class="lt-ring" role="img" aria-label="${aria}"><svg viewBox="0 0 72 72" aria-hidden="true"><circle cx="36" cy="36" r="30" class="lt-ring-track"/>${part > 0 ? `<circle cx="36" cy="36" r="30" class="lt-ring-fill" stroke-dasharray="${(length * part).toFixed(1)} ${length.toFixed(1)}"/>` : ""}</svg><span><b>${figure}</b><small>${label}</small></span></div>`;
}
