/* Terms and privacy page (5.87): the full text is written in both languages, so the page shows the block that matches the
   chosen language instead of translating sentence by sentence. Anchors from either language land on the right section. */
(() => {
    const ANCHORS = { "dieu-khoan": "terms", "quyen-rieng-tu": "privacy", terms: "dieu-khoan", privacy: "quyen-rieng-tu" };
    function show(lang) {
        const active = lang === "en" ? "en" : "vi";
        document.querySelectorAll("[data-legal]").forEach(block => { block.hidden = block.dataset.legal !== active; });
        document.documentElement.lang = active;
        const target = window.location.hash.slice(1);
        if (target && !document.getElementById(target)?.offsetParent && ANCHORS[target]) {
            document.getElementById(ANCHORS[target])?.scrollIntoView();
        }
    }
    const lang = () => (window.i18n && window.i18n.getLang ? window.i18n.getLang() : "vi");
    show(lang());
    if (window.i18n && window.i18n.onChange) window.i18n.onChange(next => show(typeof next === "string" ? next : lang()));
})();
