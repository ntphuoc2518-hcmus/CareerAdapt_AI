import { api, emptyView, esc, fmtDate, fmtHours, formData, register, safeUrl, setView, skillName, statusBadge } from "../core.js";
import { icon, skillIcon, tile } from "../icons.js";
import { pageHero } from "../hero.js";

const TYPES = { COURSE: "Khóa học", LECTURE: "Bài giảng", EXERCISE: "Bài tập", OFFICIAL_DOC: "Tài liệu chính thức", ARTICLE: "Bài viết", INTERNAL_GUIDE: "Hướng dẫn nội bộ" };
// Provider logos are not ours to use; the tile shows the kind of resource instead.
const TYPE_TILES = { COURSE: ["book", "brand"], LECTURE: ["chat", "s3"], EXERCISE: ["code", "s4"], OFFICIAL_DOC: ["file", "s1"], ARTICLE: ["file", "s2"], INTERNAL_GUIDE: ["pen", "s5"] };

function card(item) {
    const [name, tone] = TYPE_TILES[item.resource_type] || ["book", "brand"];
    return `<article class="card stack-sm"><div class="card-head" style="margin-bottom:0"><div class="card-title">${tile(name, tone)}<div><h3><a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.title)}</a></h3>
        <p class="sub">${esc(item.provider)} · ${esc(TYPES[item.resource_type] || item.resource_type)} · ${item.language === "vi" ? "Tiếng Việt" : "Tiếng Anh"}</p></div></div><span class="badge badge-good">${icon("check")}<span>Đã duyệt</span></span></div>
        <p class="small">${esc(item.learning_outcome)}</p>
        <div class="row">${item.topic ? `<span class="badge">${icon("book")}<span>${esc(item.topic)}</span></span>` : ""}${item.skill_ids.map(code => `<span class="badge">${skillIcon(code)}${esc(skillName(code))}</span>`).join("")}<span class="badge badge-muted">${icon("chart")}<span>Mức ${item.level}</span></span></div>
        <p class="meta">${icon("clock")}<span>≈ ${fmtHours(item.estimated_minutes / 60)} (${esc(item.duration_source)}) · ${esc(item.cost_access)}</span></p>
        <p class="sub small">${statusBadge(item.link_status)} Kiểm tra link: ${fmtDate(item.last_checked_at)}</p></article>`;
}

/* 5.57: the shared page hero counts the catalogue as it stood on the first, unfiltered load; filtering only changes
   the result line under the toolbar, which is announced to screen readers. */
function resourcesHero(overview) {
    return pageHero({
        tone: "green", icon: "learn", kicker: "Học liệu", title: "Học liệu đã duyệt cho lộ trình của bạn",
        text: "Chỉ hiển thị học liệu đã duyệt, đã kiểm tra link và không bị tạm ẩn. Hệ thống không tự sinh liên kết.",
        stats: [["book", "Học liệu", overview.total, "good"], ["chart", "Kỹ năng có học liệu", overview.skills, "teal"], ["user", "Nguồn cung cấp", overview.providers, "violet"]],
    });
}

const GROUP_SHOWN = 4;
const PAGE = 12;

/** A list of cards where only the first ``shown`` are visible; the rest open with "Xem thêm" (5.88). */
function cardList(items, key, shown) {
    const extra = items.length - shown;
    return `<div class="grid grid-2 res-list" data-res-list="${esc(key)}">${items.map((item, index) => card(item).replace("<article ", `<article ${index >= shown ? "hidden " : ""}`)).join("")}</div>
        ${extra > 0 ? `<button class="btn btn-ghost res-more" type="button" data-act="more" data-list="${esc(key)}">${icon("arrow")}<span data-more-label>Xem thêm ${extra} học liệu</span></button>` : ""}`;
}

/** Unfiltered view: this week's resources first, then one section per skill. Each resource appears once. */
function groupedView(data) {
    const byId = Object.fromEntries(data.items.map(item => [item.resource_id, item]));
    const weekIds = (data.this_week?.resource_ids || []).filter(id => byId[id]);
    const used = new Set(weekIds);
    const week = weekIds.length
        ? `<section class="res-group is-week" id="res-week"><h2 class="h-ic">${icon("calendar")}<span>Cho tuần ${data.this_week.week_number} của lộ trình</span></h2>
            <p class="sub small">Học liệu của các bài trong tuần học hiện tại.</p>${cardList(weekIds.map(id => byId[id]), "week", GROUP_SHOWN)}</section>` : "";
    const groups = new Map();
    data.items.filter(item => !used.has(item.resource_id)).forEach(item => {
        const skill = item.skill_ids[0] || "";
        if (!groups.has(skill)) groups.set(skill, []);
        groups.get(skill).push(item);
    });
    const sections = [...groups.entries()].map(([skill, items]) => `<section class="res-group" id="res-${esc(skill || "other")}"><h2 class="h-ic">${skill ? skillIcon(skill) : icon("book")}<span>${skill ? esc(skillName(skill)) : "Khác"}</span><span class="badge badge-muted">${items.length}</span></h2>
        ${cardList(items, `skill-${skill}`, GROUP_SHOWN)}</section>`).join("");
    // 6.4: a jump bar to each group, since the full list is long (one chip per group, with its count).
    const chips = [...(week ? [["res-week", "calendar", `Tuần ${data.this_week.week_number}`, weekIds.length]] : []),
        ...[...groups.entries()].map(([skill, items]) => [`res-${skill || "other"}`, null, skill ? skillName(skill) : "Khác", items.length, skill])];
    const jump = chips.length > 2 ? `<nav class="res-jump" aria-label="Đi tới nhóm học liệu">${chips.map(([id, name, label, count, skill]) => `<a class="res-jump-chip" href="#${esc(id)}" data-act="res-jump" data-target="${esc(id)}">${skill ? skillIcon(skill) : icon(name || "book")}<span>${esc(label)}</span><b>${count}</b></a>`).join("")}</nav>` : "";
    return jump + week + sections;
}

export async function renderResources() {
    let overview = null;
    const draw = async (filters, { focusResults = false } = {}) => {
        const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();
        const data = await api(`/learning-resources${query ? `?${query}` : ""}`);
        overview = overview || { total: data.total, skills: data.filters.skills.length, providers: data.filters.providers.length };
        const filtered = Object.values(filters).some(Boolean);
        const options = (values, selected, map = value => value) => values.map(value => `<option value="${esc(value)}" ${selected === value ? "selected" : ""}>${esc(map(value))}</option>`).join("");
        setView(`<div class="stack">${resourcesHero(overview)}
            <form class="card res-filter" data-form="filter" role="search" aria-label="Bộ lọc học liệu"><div class="res-filter-grid">
                <label class="field res-search"><span>Tìm kiếm</span><span class="res-search-box">${icon("search")}<input class="input" name="q" value="${esc(filters.q || "")}" placeholder="Tên, nhà cung cấp hoặc kết quả học tập"></span></label>
                <label class="field"><span>Kỹ năng</span><select class="select" name="skill_id"><option value="">Tất cả</option>${options(data.filters.skills, filters.skill_id, skillName)}</select></label>
                <label class="field"><span>Mức</span><select class="select" name="level"><option value="">Tất cả</option>${options(["1", "2", "3"], filters.level)}</select></label>
                <label class="field"><span>Nhà cung cấp</span><select class="select" name="provider"><option value="">Tất cả</option>${options(data.filters.providers, filters.provider)}</select></label>
                <div class="res-filter-actions"><button class="btn btn-primary" type="submit">${icon("filter")}<span>Lọc</span></button>${filtered ? '<button class="btn btn-ghost" type="button" data-act="clear-filters">Bỏ lọc</button>' : ""}</div></div></form>
            <p class="sub res-count" id="res-count" tabindex="-1" aria-live="polite">${data.total} học liệu</p>
            ${!data.items.length ? `<div class="card">${emptyView("Không có học liệu phù hợp", "Hãy đổi bộ lọc.")}</div>` : filtered ? cardList(data.items, "results", PAGE) : groupedView(data)}</div>`);
        if (focusResults) document.getElementById("res-count")?.focus({ preventScroll: true });
    };
    await draw({});
    register({
        actions: {
            "res-jump": element => document.getElementById(element.dataset.target)?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }),
            "clear-filters": () => draw({}, { focusResults: true }),
            // Reveal the next cards of one list; the first newly shown card takes focus so keyboard users keep their place.
            more: element => {
                const list = document.querySelector(`[data-res-list="${CSS.escape(element.dataset.list)}"]`);
                const hidden = [...list.querySelectorAll(":scope > article[hidden]")];
                const step = element.dataset.list === "results" ? PAGE : hidden.length;
                hidden.slice(0, step).forEach(item => { item.hidden = false; });
                hidden[0]?.querySelector("a")?.focus({ preventScroll: true });
                const left = hidden.length - step;
                if (left > 0) {
                    element.querySelector("[data-more-label]").textContent = `Xem thêm ${left} học liệu`;
                } else element.remove();
            },
        },
        forms: { filter: async form => draw(formData(form), { focusResults: true }) },
    });
}
