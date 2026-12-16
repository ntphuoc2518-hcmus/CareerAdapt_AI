/** 6.1 Tham khảo lương: the market report and what companies state in public job postings for data roles.
 *  Every figure comes from GET /career-process/salary with its source and checked date; this page only arranges it.
 *  A company opens its own detail (each position, salary as stated, city, experience, deadline, link to the posting). */
import { api, esc, fmtDate, openModal, register, safeUrl, setView } from "../core.js";
import { icon, tile } from "../icons.js";
import { lightHero } from "../hero.js";
import { translateText } from "../translate.js";

let filters = { city: "", query: "", sort: "high", all: false };
const FIRST_COMPANIES = 8; // 6.8.4: the rest open with one button
const range = (low, high) => (low === high ? `${low}` : `${low} - ${high}`);

function marketCard(market) {
    if (!market) return "";
    const top = Math.max(...market.bands.map(band => band.value), market.overall?.value || 0);
    const bar = (label, value) => `<div class="sal-band"><span>${esc(label)}</span><span class="sal-band-bar"><i style="width:${(100 * value) / top}%"></i></span><b>${value} triệu</b></div>`;
    const source = market.source || {};
    return `<section class="card sal-market"><div class="sal-section-head">${tile("growth", "brand", "tile-sm")}<div><h2>Mặt bằng thị trường</h2><p class="sub small">${esc(market.statistic)} · ${esc(market.role_label)}</p></div></div>
        <div class="sal-bands">${market.bands.map(band => bar(band.label, band.value)).join("")}${market.overall ? bar(market.overall.label, market.overall.value) : ""}</div>
        ${market.missing_bands?.length ? `<p class="sub small">${esc(market.missing_note || "")}</p>` : ""}</section>`;
}

/* 6.8.4: where the figures come from and what they do not say, in one dialog instead of three notes on the page. */
function sourcesDialog(market, data) {
    const source = market?.source || {};
    const marketLine = market ? `<li>${icon("growth")}<span><strong>Mặt bằng thị trường:</strong> <a href="${safeUrl(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.label)}</a>${source.sample_size ? ` · ${source.sample_size} người trả lời` : ""}${source.survey_period ? ` · khảo sát ${esc(source.survey_period)}` : ""}${source.checked_at ? ` · kiểm tra ${fmtDate(source.checked_at)}` : ""}</span></li>` : "";
    const companyLines = data.sources.map(item => `<li>${icon("link")}<span><strong>Theo công ty:</strong> <a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.label)}</a> · kiểm tra ${fmtDate(item.checked_at)}</span></li>`).join("");
    openModal(`<div class="modal-head"><h2>Nguồn và lưu ý</h2><button class="icon-btn" type="button" data-close-modal aria-label="Đóng">✕</button></div>
        <ul class="sal-sources">${marketLine}${companyLines}</ul>
        <p class="sal-note">${icon("info")}<span>${esc(data.scope_note)}</span></p>
        <p class="sub small">Số liệu chỉ để tham khảo, không gắn với kết quả học của bạn và không phải cam kết thu nhập.</p>`);
}

function companyCard(company, scale) {
    // 6.3: a one-sided figure (from X, or up to X) draws a short mark at the side it states; a USD-only
    // company has no bar, since its figure is not converted.
    const left = company.has_vnd ? (100 * company.salary_min) / scale : 0;
    const width = company.has_vnd ? Math.max(2, (100 * (company.salary_max - company.salary_min)) / scale) : 0;
    const open = company.postings.filter(posting => !posting.expired).length;
    return `<li><button type="button" class="sal-company" data-act="sal-open" data-id="${esc(company.company_id)}">
        <span class="sal-company-main"><strong>${esc(company.name)}</strong>
            <span class="sal-company-meta"><span class="jr-chip">${icon("dashboard")}${company.postings.length} vị trí</span>${company.cities.map(city => `<span class="jr-chip">${esc(city)}</span>`).join("")}${open < company.postings.length ? `<span class="jr-chip">${company.postings.length - open} tin đã hết hạn</span>` : ""}</span></span>
        <span class="sal-company-range"><b>${esc(company.range_text)}</b>${company.has_vnd ? `<span class="sal-range" aria-hidden="true"><i style="left:${left}%;width:${width}%"></i></span>` : `<small class="sub">Lương ghi bằng USD, không quy đổi</small>`}</span>
        <span class="sal-company-go">${icon("arrow")}</span></button></li>`;
}

function companyDetail(company, data) {
    const posting = item => `<li class="sal-posting ${item.expired ? "is-expired" : ""}"><div class="sal-posting-main"><strong>${esc(item.title)}</strong>
            <span class="sal-company-meta">${item.city ? `<span class="jr-chip">${icon("dashboard")}${esc(item.city)}</span>` : ""}${item.experience ? `<span class="jr-chip">${icon("clock")}Kinh nghiệm: <span>${esc(item.experience)}</span></span>` : ""}${item.deadline ? `<span class="jr-chip">${icon("calendar")}${item.expired ? `Đã hết hạn ${fmtDate(item.deadline)}` : `Hạn ứng tuyển ${fmtDate(item.deadline)}`}</span>` : ""}</span>
            <span class="sub small">${esc(item.source_kind)} · <span>${esc(item.source_label)}</span> · kiểm tra ${fmtDate(item.checked_at)}</span></div>
        <div class="sal-posting-side"><b>${esc(item.salary_text)}</b><small>${esc(item.unit || data.unit)}</small><a class="btn btn-secondary btn-sm" href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer nofollow">${icon("link")}<span>Xem tin gốc</span></a></div></li>`;
    openModal(`<div class="drawer-head"><div class="card-title">${tile("growth", "brand")}<div><h2>${esc(company.name)}</h2><p class="sub small">${company.postings.length} vị trí về dữ liệu · <span>${esc(company.range_text)}</span></p></div></div>
            <button class="icon-btn" type="button" data-close-modal aria-label="Đóng"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
        <ul class="sal-postings">${company.postings.map(posting).join("")}</ul>
        <p class="sal-note">${icon("info")}<span>${esc(data.scope_note)}</span></p>
        <div class="modal-actions"><button class="btn btn-secondary" type="button" data-close-modal>Đóng</button></div>`, { drawer: true });
}

function listView(data) {
    const query = filters.query.trim().toLowerCase();
    let shown = data.companies.filter(company => (!filters.city || company.cities.includes(filters.city)) && (!query || company.name.toLowerCase().includes(query) || translateText(company.name).toLowerCase().includes(query) || company.postings.some(posting => posting.title.toLowerCase().includes(query) || translateText(posting.title).toLowerCase().includes(query))));
    // Companies with VND figures are ordered by them; USD-only companies come last in every order but the name one.
    const usdLast = compare => (a, b) => (a.has_vnd === b.has_vnd ? compare(a, b) : a.has_vnd ? -1 : 1);
    const locale = window.i18n?.getLang() === "en" ? "en" : "vi";
    shown = [...shown].sort(filters.sort === "name" ? (a, b) => translateText(a.name).localeCompare(translateText(b.name), locale) : filters.sort === "low" ? usdLast((a, b) => a.salary_min - b.salary_min) : usdLast((a, b) => b.salary_max - a.salary_max));
    const scale = Math.max(...data.companies.filter(company => company.has_vnd).map(company => company.salary_max), 1);
    if (!shown.length) return `<p class="sub">Không có công ty phù hợp với bộ lọc.</p>`;
    // A search or a city filter shows every match; otherwise the first companies, and a button for the rest.
    const limited = !filters.all && !query && !filters.city && shown.length > FIRST_COMPANIES;
    const visible = limited ? shown.slice(0, FIRST_COMPANIES) : shown;
    return `<ul class="sal-companies">${visible.map(company => companyCard(company, scale)).join("")}</ul>${limited ? `<button type="button" class="btn btn-secondary btn-sm sal-more" data-act="sal-more">${icon("arrow")}<span>Xem thêm ${shown.length - FIRST_COMPANIES} công ty</span></button>` : ""}`;
}

export async function renderSalary() {
    setView(`<div class="stack"><div class="card skeleton skeleton-tall"></div><div class="card skeleton"></div></div>`);
    const { market, companies: data } = await api("/career-process/salary");
    // 6.8.10: a light block whose picture is the salary range itself: lowest to highest figure the companies wrote,
    // with the market median marked on it when the survey has one. Every figure is the server's.
    const median = market?.overall?.value;
    const span = data.salary_min === null ? null : [Number(data.salary_min), Number(data.salary_max)];
    const at = value => Math.max(0, Math.min(100, (100 * (value - span[0])) / ((span[1] - span[0]) || 1)));
    const rangeBar = span ? `<div class="sal-hero-range" role="img" aria-label="Khoảng lương ${range(span[0], span[1])} triệu${median ? `, trung vị thị trường ${median} triệu` : ""}">
            <div class="sal-hero-track">${median && median >= span[0] && median <= span[1] ? `<b class="sal-hero-mark" style="left:${at(median)}%"><span>Trung vị thị trường ${median} tr</span></b>` : ""}</div>
            <div class="sal-hero-ends"><span>${span[0]} tr</span><span>${span[1]} tr/tháng</span></div></div>` : "";
    const hero = lightHero({
        tone: "green", icon: "growth", kicker: "Tham khảo lương", title: "Lương các vị trí về dữ liệu theo công ty",
        meta: [["file", "Từ tin tuyển dụng công khai"], ...(data.checked_at ? [["calendar", `Kiểm tra ${fmtDate(data.checked_at)}`]] : [])],
        body: rangeBar,
        stats: [["dashboard", "Công ty", data.company_count], ["route", "Vị trí tuyển dụng", data.posting_count], ["home", "Thành phố", data.cities.length]],
    });
    const cities = [["", "Tất cả"], ...data.cities.map(city => [city, city])];
    setView(`<div class="stack">${hero}
        ${marketCard(market)}
        <section class="card sal-list"><div class="sal-section-head">${tile("dashboard", "brand", "tile-sm")}<div><h2>Theo công ty</h2></div><button type="button" class="btn btn-ghost btn-sm sal-sources-btn" data-act="sal-sources">${icon("info")}<span>Nguồn và lưu ý</span></button></div>
            <div class="sal-tools"><div class="pb-chips" role="group" aria-label="Nơi làm việc">${cities.map(([value, label]) => `<button type="button" class="pb-chip" data-act="sal-city" data-city="${esc(value)}" aria-pressed="${value === filters.city}"><span>${esc(label)}</span></button>`).join("")}</div>
                <input class="input sal-search" type="search" placeholder="Tìm công ty hoặc vị trí" aria-label="Tìm công ty hoặc vị trí" value="${esc(filters.query)}" data-sal-search>
                <select class="select sal-sort" aria-label="Sắp xếp" data-sal-sort><option value="high" ${filters.sort === "high" ? "selected" : ""}>Lương cao nhất</option><option value="low" ${filters.sort === "low" ? "selected" : ""}>Lương khởi điểm thấp nhất</option><option value="name" ${filters.sort === "name" ? "selected" : ""}>Tên công ty</option></select></div>
            <div id="sal-list">${listView(data)}</div></section></div>`);
    const redraw = () => { document.getElementById("sal-list").innerHTML = listView(data); };
    document.querySelector("[data-sal-search]").addEventListener("input", event => { filters.query = event.target.value; redraw(); });
    document.querySelector("[data-sal-sort]").addEventListener("change", event => { filters.sort = event.target.value; redraw(); });
    register({
        actions: {
            "sal-more": () => { filters.all = true; redraw(); },
            "sal-sources": () => sourcesDialog(market, data),
            "sal-open": element => { const company = data.companies.find(item => item.company_id === element.dataset.id); if (company) companyDetail(company, data); },
            "sal-city": element => {
                filters.city = element.dataset.city;
                document.querySelectorAll('[data-act="sal-city"]').forEach(button => button.setAttribute("aria-pressed", String(button === element)));
                redraw();
            },
        },
    });
}
