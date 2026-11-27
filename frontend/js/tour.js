/**
 * Hướng dẫn cho người mới (5.68): a guided tour over the real screen. Each step lights up one part of the app
 * (menu, bell, language, Assistant...) and says what it is for; the first and last steps follow the learner's own
 * Career Adapt process (read from the server), so the tour ends on the next real thing to do.
 *
 * Opens by itself once per account in this browser (a convenience kept in localStorage, never progress data), and
 * again at any time from the "?" button in the header. Keys: → or Enter next, ← back, Esc close.
 */
import { api, app, esc } from "./core.js";
import { icon } from "./icons.js";

const SEEN_PREFIX = "careeradapt_tour_seen_";
const PROCESS_STEPS = [["user", "Báo cáo kỹ năng", "Bạn tự khai mức từng kỹ năng."], ["file", "Chọn JD", "Chọn công việc bạn nhắm tới."], ["quiz", "Bài kiểm tra", "Làm một lần, chấm theo đáp án."], ["chart", "Kết quả", "Mức đã xác thực từng kỹ năng."], ["route", "Lộ trình", "Bài học xếp theo tuần."], ["trophy", "Hoàn tất", "Theo dõi tiến độ trong Kế hoạch."]];
const STEP_CODES = ["SKILLS", "JD", "EXAM", "RESULT", "ROADMAP", "DONE"];

let tour = null;

// The whole-app tour uses the plain key; a page guide (5.72) adds its own name, e.g. careeradapt_tour_seen_lesson_<id>.
const seenKey = (name = "") => `${SEEN_PREFIX}${name ? `${name}_` : ""}${app.user?.id || "guest"}`;
function markSeen(name = "") { try { localStorage.setItem(seenKey(name), "1"); } catch { /* Then it may open again next time. */ } }
export function wasSeen(name = "") { try { return localStorage.getItem(seenKey(name)) === "1"; } catch { return true; } }

/** A target counts only when it is on screen and inside the window (a closed phone drawer is not). */
function visible(element) {
    if (!element || element.closest("[hidden]")) return false;
    const box = element.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) return false;
    return box.right > 0 && box.left < window.innerWidth && getComputedStyle(element).visibility !== "hidden";
}

function findTarget(step) {
    for (const selector of step.targets || []) {
        const element = document.querySelector(selector);
        if (visible(element)) return element;
    }
    return null;
}

function processDiagram(state) {
    const current = state?.run ? STEP_CODES.indexOf(state.run.step) : -1;
    return `<ol class="tour-steps">${PROCESS_STEPS.map(([name, label, text], index) => `<li class="${index < current || state?.run?.status === "COMPLETED" ? "is-done" : index === current ? "is-current" : ""}" style="--i:${index}"><span class="tour-step-icon">${icon(name)}</span><span><strong>${esc(label)}</strong><small>${esc(text)}</small></span></li>`).join("")}</ol>`;
}

function nextMove(state) {
    const run = state?.run;
    if (!run) return { href: "#/process", label: "Bắt đầu Quy trình Career Adapt", text: "Bạn chưa bắt đầu quy trình. Hãy bắt đầu từ bước Báo cáo kỹ năng: chỉ mất vài phút." };
    if (run.status === "COMPLETED" || run.step === "DONE") return { href: "#/plan/da/overview", label: "Mở Kế hoạch Career Adapt", text: "Bạn đã hoàn tất quy trình. Mỗi tuần, hãy mở Kế hoạch để học bài tiếp theo và cập nhật tiến độ." };
    const label = PROCESS_STEPS[Math.max(0, STEP_CODES.indexOf(run.step))][1];
    return { href: "#/flow", label: `Tiếp tục bước ${label}`, text: `Bạn đang ở bước ${label} của quy trình. Tiếp tục từ đúng chỗ bạn đã dừng.` };
}

function buildSteps(state) {
    const move = nextMove(state);
    return [
        { title: "Chào mừng bạn đến với CareerAdapt AI", center: true,
          html: `<p>CareerAdapt AI giúp bạn biết mình đang ở đâu so với công việc mơ ước, rồi lập lộ trình học để lấp khoảng cách đó.</p><div class="tour-flow"><span>${icon("user")}<em>Khai kỹ năng</em></span><span>${icon("file")}<em>Chọn JD</em></span><span>${icon("quiz")}<em>Làm bài kiểm tra</em></span><span>${icon("route")}<em>Học theo lộ trình</em></span></div><p class="tour-note">Hướng dẫn này mất khoảng 1 phút. Bạn có thể bỏ qua và xem lại bất cứ lúc nào.</p>` },
        { title: "Bảng điều khiển", targets: ['#nav [data-nav="#/"]', "#menu-btn"],
          html: "<p>Trang đầu tiên mỗi khi đăng nhập: tổng quan tiến độ, hoạt động gần đây và lối tắt tới việc nên làm tiếp.</p>" },
        { title: "Quy trình Career Adapt", targets: ['#nav [data-nav="#/process"]', "#menu-btn"],
          html: `<p>Điểm xuất phát của mọi thứ: 6 bước làm theo thứ tự, không quay lại được, để kết quả trung thực.</p>${processDiagram(state)}` },
        { title: "Kế hoạch Career Adapt", targets: ['#nav [data-nav="#/plan"]', "#menu-btn"],
          html: "<p>Sau khi xong quy trình, mọi thứ của bạn nằm ở đây: kết quả bài làm, khoảng cách kỹ năng, xếp hạng và lương tham khảo, lộ trình theo tuần và tiến độ.</p>" },
        { title: "Học liệu", targets: ['#nav [data-nav="#/resources"]', "#menu-btn"],
          html: "<p>Các nguồn học đã được duyệt cho từng kỹ năng, có lọc theo kỹ năng và mức độ. Đường dẫn được kiểm tra định kỳ.</p>" },
        { title: "Kiểm tra kiến thức", targets: ['#nav [data-nav="#/tests"]', "#menu-btn"],
          html: "<p>Các bài trắc nghiệm ngắn theo từng kỹ năng để tự luyện và ôn tập; đáp án và giải thích hiện sau khi nộp.</p><p class=\"tour-note\">Bài luyện tập không làm thay đổi kết quả của Quy trình Career Adapt.</p>" },
        { title: "Đóng góp câu hỏi", when: () => Boolean(app.user?.contributor), targets: ['#nav [data-nav="#/contribute"]', "#menu-btn"],
          html: "<p>Dành cho tài khoản được cấp quyền đóng góp: viết câu hỏi mới kèm đáp án và giải thích. Hệ thống tự kiểm tra lỗi thường gặp, rồi người duyệt xem xét theo danh sách tiêu chí trước khi câu hỏi được dùng.</p><p class=\"tour-note\">Câu hỏi do chuyên gia viết; hệ thống không dùng AI để tạo câu hỏi.</p>" },
        { title: "Quản trị nội dung", when: () => app.user?.role === "admin", targets: ['#nav [data-nav="#/admin"]', "#menu-btn"],
          html: "<p>Dành cho quản trị viên: duyệt JD, học liệu, tài liệu cho Trợ lý và câu hỏi được đóng góp; cấp quyền đóng góp cho tài khoản khác.</p>" },
        { title: "Nhắc nhở", targets: ["#bell"],
          html: "<p>Chuông báo bài học đến hạn, bài ôn tập và việc cần làm tiếp. Số đỏ là số nhắc nhở chưa xử lý.</p>" },
        { title: "Ngôn ngữ và giao diện", targets: [".topbar .lang-switch", "[data-theme-cycle]"],
          html: "<p>Chuyển giữa tiếng Việt và tiếng Anh, hoặc đổi giao diện sáng, tối ở nút bên cạnh. Lựa chọn được lưu cho lần sau.</p>" },
        { title: "Trợ lý CareerAdapt AI", targets: ["#assistant-fab", "#ai-card"],
          html: "<p>Hỏi Trợ lý bất cứ điều gì về kỹ năng, JD hay lộ trình của bạn. Trợ lý tạm dừng trong lúc làm bài kiểm tra để bài làm là của riêng bạn, và không bao giờ tự cho điểm.</p>" },
        { title: "Hồ sơ của bạn", targets: [".topbar .user-chip", '#nav [data-nav="#/profile"]'],
          html: "<p>Bấm vào tên của bạn để mở Hồ sơ: cập nhật tên, ảnh đại diện và mật khẩu, xem lịch sử học tập, chỉnh nhắc nhở và bật tắt gợi ý của Trợ lý AI.</p>" },
        { title: "Bạn đã sẵn sàng!", center: true, final: move,
          html: `<p>${esc(move.text)}</p><p class="tour-note">Muốn xem lại hướng dẫn này, bấm nút chữ i ở đầu trang, cạnh chuông nhắc nhở.</p>` },
    ].filter(step => !step.when || step.when());
}

function place() {
    if (!tour) return;
    const { root, spot, card } = tour;
    const step = tour.steps[tour.index];
    const target = step.center ? null : findTarget(step);
    const phone = window.innerWidth < 640;
    card.classList.toggle("is-docked", phone && Boolean(target));
    if (!target) {
        spot.classList.add("is-hidden");
        root.classList.add("is-dim");
        card.style.left = `${Math.max(12, (window.innerWidth - card.offsetWidth) / 2)}px`;
        card.style.top = `${Math.max(12, (window.innerHeight - card.offsetHeight) / 2)}px`;
        card.dataset.side = "center";
        return;
    }
    root.classList.remove("is-dim");
    spot.classList.remove("is-hidden");
    const box = target.getBoundingClientRect();
    const pad = 6;
    Object.assign(spot.style, { left: `${box.left - pad}px`, top: `${box.top - pad}px`, width: `${box.width + pad * 2}px`, height: `${box.height + pad * 2}px` });
    if (phone) {
        card.style.left = "12px";
        const below = box.bottom + 16;
        card.style.top = below + card.offsetHeight < window.innerHeight - 12 ? `${below}px` : `${Math.max(12, box.top - card.offsetHeight - 16)}px`;
        card.dataset.side = "none";
        return;
    }
    const width = card.offsetWidth;
    const height = card.offsetHeight;
    const gap = 18;
    const room = { right: window.innerWidth - box.right, left: box.left, bottom: window.innerHeight - box.bottom, top: box.top };
    let side = room.right >= width + gap + 12 ? "right" : room.bottom >= height + gap + 12 ? "bottom" : room.left >= width + gap + 12 ? "left" : "top";
    let left = side === "right" ? box.right + gap : side === "left" ? box.left - width - gap : box.left + box.width / 2 - width / 2;
    let top = side === "bottom" ? box.bottom + gap : side === "top" ? box.top - height - gap : box.top + box.height / 2 - height / 2;
    left = Math.max(12, Math.min(left, window.innerWidth - width - 12));
    top = Math.max(12, Math.min(top, window.innerHeight - height - 12));
    card.style.left = `${Math.round(left)}px`;
    card.style.top = `${Math.round(top)}px`;
    card.dataset.side = side;
    card.style.setProperty("--arrow", side === "right" || side === "left" ? `${Math.round(box.top + box.height / 2 - top)}px` : `${Math.round(box.left + box.width / 2 - left)}px`);
}

function show(index) {
    if (!tour) return;
    tour.index = Math.max(0, Math.min(index, tour.steps.length - 1));
    const step = tour.steps[tour.index];
    const target = step.center ? null : findTarget(step);
    const total = tour.steps.length;
    const last = tour.index === total - 1;
    const viaMenu = target?.id === "menu-btn";
    tour.card.innerHTML = `<div class="tour-top"><span class="tour-count">${tour.index + 1}/${total}</span><button type="button" class="tour-close" data-tour="close" aria-label="Đóng hướng dẫn">${icon("close")}</button></div>
        <h2 id="tour-title">${esc(step.title)}</h2><div class="tour-body" id="tour-body">${step.html}${viaMenu ? '<p class="tour-note">Trên điện thoại, mục này nằm trong menu ☰.</p>' : ""}</div>
        <div class="tour-dots" aria-hidden="true">${tour.steps.map((_, dot) => `<span class="${dot === tour.index ? "is-on" : dot < tour.index ? "is-past" : ""}"></span>`).join("")}</div>
        <div class="tour-actions">${tour.index ? '<button type="button" class="btn btn-ghost btn-sm" data-tour="back">Quay lại</button>' : '<button type="button" class="btn btn-ghost btn-sm" data-tour="close">Bỏ qua</button>'}
        ${last ? (step.final?.href ? `<a class="btn btn-primary btn-sm" data-tour="finish" href="${esc(step.final.href)}">${esc(step.final.label)}</a>` : `<button type="button" class="btn btn-primary btn-sm" data-tour="close">${esc(step.final?.label || "Đã hiểu")}</button>`) : `<button type="button" class="btn btn-primary btn-sm" data-tour="next">${tour.index ? "Tiếp" : "Bắt đầu xem"}</button>`}</div>`;
    tour.card.classList.remove("is-in");
    void tour.card.offsetWidth;
    tour.card.classList.add("is-in");
    if (target) target.scrollIntoView({ block: "nearest", inline: "nearest" });
    place();
    (tour.card.querySelector("[data-tour=next], [data-tour=finish]") || tour.card.querySelector(".tour-actions [data-tour=close]:last-child"))?.focus({ preventScroll: true });
}

export function closeTour() {
    if (!tour) return;
    markSeen(tour.name);
    window.removeEventListener("resize", tour.reposition);
    window.removeEventListener("scroll", tour.reposition, true);
    document.removeEventListener("keydown", tour.keys, true);
    tour.root.remove();
    document.body.classList.remove("tour-open");
    tour.opener?.focus?.({ preventScroll: true });
    tour = null;
}

/** Opens a guide. Without options it is the whole-app tour; a page passes its own steps and a name for its "seen" mark. */
export async function startTour(opener = null, options = {}) {
    if (tour) return;
    const steps = options.steps || buildSteps(await api("/career-process/state").catch(() => null));
    if (tour || !steps.length) return;
    const root = document.createElement("div");
    root.className = "tour-root";
    root.innerHTML = '<div class="tour-spot is-hidden"></div><div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-body" tabindex="-1"></div>';
    document.body.append(root);
    document.body.classList.add("tour-open");
    tour = { root, spot: root.querySelector(".tour-spot"), card: root.querySelector(".tour-card"), steps, index: 0, opener, name: options.name || "" };
    tour.reposition = () => requestAnimationFrame(place);
    tour.keys = event => {
        if (!tour) return;
        if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeTour(); return; }
        if (event.target.closest?.("button, a") && event.key === "Enter") return;
        if (event.key === "ArrowRight" || event.key === "Enter") { event.preventDefault(); event.stopPropagation(); if (tour.index < tour.steps.length - 1) show(tour.index + 1); }
        if (event.key === "ArrowLeft") { event.preventDefault(); event.stopPropagation(); show(tour.index - 1); }
        if (event.key === "Tab") {
            // Focus stays inside the card while the tour is open.
            const items = [...tour.card.querySelectorAll("button, a[href]")];
            const first = items[0];
            const lastItem = items[items.length - 1];
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); lastItem.focus(); } else if (!event.shiftKey && document.activeElement === lastItem) { event.preventDefault(); first.focus(); }
        }
    };
    root.addEventListener("click", event => {
        const action = event.target.closest("[data-tour]")?.dataset.tour;
        if (action === "next") show(tour.index + 1);
        else if (action === "back") show(tour.index - 1);
        else if (action === "close") closeTour();
        else if (action === "finish") closeTour();
    });
    window.addEventListener("resize", tour.reposition);
    window.addEventListener("scroll", tour.reposition, true);
    document.addEventListener("keydown", tour.keys, true);
    show(0);
}

/** The "?" button in the header, and the first visit of a new account. */
export function initTour() {
    const bell = document.querySelector(".topbar .bell-wrap");
    if (bell && !document.getElementById("tour-btn")) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "icon-btn tour-btn";
        button.id = "tour-btn";
        button.setAttribute("aria-label", "Hướng dẫn sử dụng");
        button.title = "Hướng dẫn sử dụng";
        button.innerHTML = icon("info");
        button.addEventListener("click", () => startTour(button));
        bell.before(button);
    }
}

/** Opens by itself only for a new learner: on the dashboard, never seen here, and with no process started yet.
 *  Someone who already uses the system is not interrupted on a new browser; the "?" button is always there. */
export async function maybeAutoStartTour() {
    const onDashboard = () => (window.location.hash.slice(1) || "/").split("?")[0] === "/";
    if (wasSeen() || !onDashboard() || app.user?.role === "admin") return;
    const state = await api("/career-process/state").catch(() => null);
    if (!state) return;
    if (state.run) { markSeen(); return; }
    setTimeout(() => { if (!tour && onDashboard()) startTour(); }, 900);
}
