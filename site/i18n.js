(() => {
  const STORAGE_KEY = "cab_lang";

  function detectInitialLang() {
    try {
      const urlLang = new URLSearchParams(window.location.search).get("lang");
      if (urlLang === "en" || urlLang === "zh") return urlLang;
    } catch (_) {}
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "en" || saved === "zh") return saved;
    } catch (_) {}
    return "zh";
  }

  let currentLang = detectInitialLang();

  function isEn() {
    return currentLang === "en";
  }

  function t(zh, en) {
    return currentLang === "en" ? en : zh;
  }

  function fmtRate(v, digits = 2) {
    const s = typeof v === "number" ? v.toFixed(digits) : String(v);
    return currentLang === "en" ? `${s}x` : `${s}倍速`;
  }

  const PAT_LABELS = {
    jack: ["叠键 Jack", "Jack"],
    speed: ["乱键 Speed", "Speed"],
    stamina: ["切换 Stamina", "Stamina"],
    tech: ["技巧 Tech", "Tech"],
    ln: ["面条 LN", "LN"],
    course: ["段位 Course", "Dan Course"],
    unsigned: ["未归类", "Unsigned"],
  };

  function patLabel(p) {
    const k = String(p || "").toLowerCase();
    const pair = PAT_LABELS[k];
    if (!pair) return String(p || "");
    return currentLang === "en" ? pair[1] : pair[0];
  }

  function scpLabel(scp) {
    if (!scp) return "";
    if (currentLang !== "en") return String(scp);
    return String(scp)
      .replace(/排除\s*LN、jack/g, "Excl. LN, Jack")
      .replace(/排除\s*LN/g, "Excl. LN")
      .replace(/自定义域/g, "Custom Scope")
      .replace(/；/g, "; ");
  }

  function famLabel(zhFam) {
    if (!zhFam) return "";
    if (currentLang !== "en") return String(zhFam);
    return String(zhFam).replace(/\s*体系$/, " Family");
  }

  function versionDetailLabel(detail) {
    if (!detail) return "";
    if (currentLang !== "en") return String(detail);
    return String(detail)
      .replace(/测试版/g, "Beta")
      .replace(/旧版/g, "Legacy")
      .replace(/默认模型/g, "default model")
      .replace(/初版/g, "initial")
      .replace(/至\s*(v[\d.]+)\s*未再?改动/g, "unchanged through $1")
      .replace(/至\s*(v[\d.]+)\s*未改算子/g, "estimator unchanged through $1")
      .replace(/至\s*(v[\d.]+)\s*未改路由与算子/g, "routing & estimator unchanged through $1")
      .replace(/早于 Roxy 独立全段位版/g, "pre-Roxy full-dan build")
      .replace(/全 ND 设计范围/g, "full-ND design scope")
      .replace(/CAB SP 计算速度基准/g, "CAB SP compute baseline")
      .replace(/，/g, ", ");
  }

  function applyStaticDom() {
    document.documentElement.lang = currentLang === "en" ? "en" : "zh-CN";
    document.title = t(
      "CAB-VA · 4K VSRG 难度算法基准与六维诊断站",
      "CAB-VA · 4K VSRG Difficulty Benchmark & 6D Diagnostics"
    );

    document.querySelectorAll("[data-en]").forEach(el => {
      if (el.dataset.zh === undefined) {
        el.dataset.zh = el.textContent;
      }
      el.textContent = currentLang === "en" ? el.dataset.en : el.dataset.zh;
    });

    document.querySelectorAll("[data-en-html]").forEach(el => {
      if (el.dataset.zhHtml === undefined) {
        el.dataset.zhHtml = el.innerHTML;
      }
      el.innerHTML = currentLang === "en" ? el.dataset.enHtml : el.dataset.zhHtml;
    });

    document.querySelectorAll("[data-en-placeholder]").forEach(el => {
      if (el.dataset.zhPlaceholder === undefined) {
        el.dataset.zhPlaceholder = el.getAttribute("placeholder") || "";
      }
      el.setAttribute(
        "placeholder",
        currentLang === "en" ? el.dataset.enPlaceholder : el.dataset.zhPlaceholder
      );
    });

    document.querySelectorAll("[data-en-title]").forEach(el => {
      if (el.dataset.zhTitle === undefined) {
        el.dataset.zhTitle = el.getAttribute("title") || "";
      }
      el.setAttribute(
        "title",
        currentLang === "en" ? el.dataset.enTitle : el.dataset.zhTitle
      );
    });

    document.querySelectorAll(".lang-opt").forEach(btn => {
      const active = btn.dataset.lang === currentLang;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function setLang(lang) {
    if (lang !== "zh" && lang !== "en") return;
    currentLang = lang;
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {}
    applyStaticDom();
    window.dispatchEvent(new CustomEvent("cab:lang-change", { detail: { lang } }));
  }

  function initSwitcher() {
    document.querySelectorAll(".lang-opt").forEach(btn => {
      btn.addEventListener("click", () => {
        if (btn.dataset.lang && btn.dataset.lang !== currentLang) {
          setLang(btn.dataset.lang);
        }
      });
    });
    applyStaticDom();
  }

  window.CAB_I18N = {
    lang: () => currentLang,
    isEn,
    t,
    fmtRate,
    patLabel,
    scpLabel,
    famLabel,
    versionDetailLabel,
    setLang,
    applyStaticDom,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSwitcher);
  } else {
    initSwitcher();
  }
})();
