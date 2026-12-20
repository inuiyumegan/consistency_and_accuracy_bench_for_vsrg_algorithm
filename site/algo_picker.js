(() => {
  const FAMILIES = [
    {
      id: "daniel",
      name: "Daniel",
      algos: ["xdc1", "daniel"],
    },
    {
      id: "arily",
      name: "Arily",
      algos: ["arily"],
    },
    {
      id: "osu",
      name: "osu!",
      algos: ["osu-hold-fix", "sunny-rs", "osu-official", "osu-mania-former"],
    },
    {
      id: "enissay",
      name: "Enissay",
      algos: ["enissay_experimental", "enissay_test"],
    },
    {
      id: "spmrating",
      name: "SPMRating",
      algos: [
        "spmrating_compact",
        "spmrating",
        "spmrating_v1.2.0_compact",
        "spmrating_v1.2.0_detail",
        "spmrating_v1.1.1",
        "spmrating_v1.0.0",
        "spmrating_v0.4.0",
      ],
    },
    {
      id: "koishi",
      name: "Koishi",
      algos: ["koishi"],
    },
    {
      id: "mma",
      name: "MMA",
      algos: [
        "mixed",
        "roxy",
        "azusa",
        "mixed_v2.0.0",
        "roxy_v2.0.0",
        "mixed_v1.7.3",
        "roxy_v1.7.3",
        "azusa_v2.0.0",
        "azusa_v1.4.0",
      ],
    },
    {
      id: "dan-overlay",
      name: "Dan-Overlay",
      algos: ["dan-overlay_4.0", "dan-overlay", "dan-overlay_3.2", "dan-overlay_2.3.5"],
    },
    {
      id: "treestar",
      name: "Treestar",
      algos: ["treestar_v4", "treestar_v3", "treestar_v2", "treestar"],
    },
    {
      id: "lunacy",
      name: "Lunacy",
      algos: ["lunacy"],
    },
    {
      id: "etterna",
      name: "Etterna",
      algos: ["minacalc_0.75", "minacalc_0.74", "minacalc", "minacalc_0.70", "minacalc_0.68"],
    },
    {
      id: "interlude",
      name: "Interlude",
      algos: ["interlude"],
    },
    {
      id: "companella",
      name: "Companella",
      algos: ["companella", "companella_v7.3.3"],
    },
    {
      id: "quaver",
      name: "Quaver",
      algos: ["quaver"],
    },
  ];

  const _t = (zh, en) => window.CAB_I18N ? window.CAB_I18N.t(zh, en) : zh;
  const _ver = d => window.CAB_I18N ? window.CAB_I18N.versionDetailLabel(d) : d;

  const TAB_META = {
    leaderboard: { eyebrow: "LEADERBOARD & OVERVIEW" },
    acc:  { eyebrow: "GROUND-TRUTH ACCURACY" },
    ain:  { eyebrow: "ANTI-RATE-INVERSION" },
    asln: { eyebrow: "ANTI-SHORT LN" },
    ct:   { eyebrow: "CONTINUITY" },
    sp:   { eyebrow: "COMPUTATION SPEED" },
    aj:   { eyebrow: "ANTI-JITTER" },
    stress: { eyebrow: "EXTREME STRESS" },
  };

  function toSlug(id) {
    return String(id || "").replace(/^results_/, "").replace(/_standard$/, "");
  }

  function esc(s) {
    return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
  }

  const PICKER_STATE = {
    tab: "leaderboard",
    selectedSlug: "xdc1",
    collapsed: new Set(),
    bySlug: {},       // from data.json (rank, name, total, acc, rmse, ain, asln)
    extraBySlug: {},  // dimension scores enriched lazily from aj_asln / ct / ain / sp
    ranks: {},        // 1..24 by CAB total
  };

  function getFamilyOf(slug) {
    return FAMILIES.find(f => f.algos.includes(slug)) || FAMILIES[0];
  }

  function getDisplayScore(slug) {
    const rec = PICKER_STATE.bySlug[slug];
    const ex = PICKER_STATE.extraBySlug[slug] || {};
    if (!rec) return null;
    if (PICKER_STATE.tab === "leaderboard") return rec.total;
    if (PICKER_STATE.tab === "acc") return rec.acc;
    if (PICKER_STATE.tab === "ain") return ex.ain ?? rec.ain;
    if (PICKER_STATE.tab === "asln") return ex.asln ?? rec.asln;
    if (PICKER_STATE.tab === "sp") return ex.sp ?? rec.sp;
    if (PICKER_STATE.tab === "aj") return ex.aj ?? rec.aj;
    if (PICKER_STATE.tab === "ct") return ex.ct ?? rec.ct;
    return rec.total;
  }

  function getFamilyMaxTotal(fam) {
    let best = -Infinity;
    for (const slug of fam.algos) {
      const t = PICKER_STATE.bySlug[slug]?.total;
      if (t !== null && t !== undefined && t > best) best = t;
    }
    return best;
  }

  function getOrderedFamilies() {
    return FAMILIES
      .map((fam, idx) => ({ fam, idx, maxTotal: getFamilyMaxTotal(fam) }))
      .sort((a, b) => (b.maxTotal - a.maxTotal) || (a.idx - b.idx))
      .map(x => x.fam);
  }

  function renderTree() {
    const wrap = document.getElementById("algo-tree");
    if (!wrap || !Object.keys(PICKER_STATE.bySlug).length) return;

    const totalN = Object.keys(PICKER_STATE.bySlug).length;
    const subTree = document.getElementById("tree-sub-count");
    if (subTree) subTree.textContent = _t(`${totalN} 个模型`, `${totalN} models`);

    const allCollapsed = FAMILIES.every(f => PICKER_STATE.collapsed.has(f.id));
    const bulkBtn = document.getElementById("algo-bulk-toggle");
    if (bulkBtn) bulkBtn.textContent = allCollapsed ? _t("全部展开", "Expand all") : _t("全部收起", "Collapse all");

    const parts = [];
    for (const fam of getOrderedFamilies()) {
      const items = fam.algos.filter(s => PICKER_STATE.bySlug[s]);
      if (!items.length) continue;
      const isCol = PICKER_STATE.collapsed.has(fam.id);
      const famIcon = PICKER_STATE.bySlug[items[0]]?.icon || "";
      const famIcoHtml = famIcon ? `<img class="algo-ico algo-ico-sm" src="${esc(famIcon)}" alt="" loading="lazy">` : "";
      parts.push(`<div class="afam">`);
      parts.push(
        `<button class="afam-head" data-fam="${esc(fam.id)}" aria-expanded="${!isCol}">` +
          `<span class="afam-left"><span class="afam-chev">${isCol ? "▸" : "▾"}</span>${famIcoHtml}<span class="afam-name">${esc(fam.name)}</span></span>` +
          `<span class="afam-cnt">${items.length}</span>` +
        `</button>`
      );
      if (!isCol) {
        parts.push(`<div class="afam-list">`);
        for (const slug of items) {
          const rec = PICKER_STATE.bySlug[slug];
          const rank = PICKER_STATE.ranks[slug] || 0;
          const sc = getDisplayScore(slug);
          const scTxt = sc !== null && sc !== undefined ? sc.toFixed(1) : (rec.total !== null ? rec.total.toFixed(1) : "—");
          const isSel = slug === PICKER_STATE.selectedSlug;
          const showBase = rec.base_name || rec.name;
          const verTip = rec.version_detail ? " · " + esc(_ver(rec.version_detail)) : "";
          parts.push(
            `<button class="aitem ${isSel ? "active" : ""}" data-slug="${esc(slug)}" title="${esc(rec.name)}${verTip}">` +
              `<span class="aitem-rank">${String(rank).padStart(2, "0")}</span>` +
              `<span class="aitem-name"><span class="aitem-title">${esc(showBase)}</span></span>` +
              `<span class="aitem-score">${scTxt}</span>` +
            `</button>`
          );
        }
        parts.push(`</div>`);
      }
      parts.push(`</div>`);
    }
    wrap.innerHTML = parts.join("");

    wrap.querySelectorAll(".afam-head").forEach(btn => {
      btn.addEventListener("click", () => {
        const fid = btn.dataset.fam;
        if (PICKER_STATE.collapsed.has(fid)) PICKER_STATE.collapsed.delete(fid);
        else PICKER_STATE.collapsed.add(fid);
        renderTree();
      });
    });

    wrap.querySelectorAll(".aitem").forEach(btn => {
      btn.addEventListener("click", () => {
        selectAlgo(btn.dataset.slug, true);
      });
    });

    const activeEl = wrap.querySelector(".aitem.active");
    if (activeEl && activeEl.scrollIntoView) {
      activeEl.scrollIntoView({ block: "nearest" });
    }
  }

  function renderHero() {
    const slug = PICKER_STATE.selectedSlug;
    const rec = PICKER_STATE.bySlug[slug];
    if (!rec) return;
    const fam = getFamilyOf(slug);
    const rank = PICKER_STATE.ranks[slug] || 0;
    const tm = TAB_META[PICKER_STATE.tab] || TAB_META.leaderboard;
    const ex = PICKER_STATE.extraBySlug[slug] || {};

    const eye = document.getElementById("hero-eyebrow");
    const nameEl = document.getElementById("hero-algo-name");
    const subEl = document.getElementById("hero-algo-meta");
    const kpiBox = document.getElementById("hero-kpis");
    if (!eye || !nameEl || !kpiBox) return;

    const totalN = Object.keys(PICKER_STATE.bySlug).length || 24;
    eye.textContent = `// ${tm.eyebrow} / ${fam.name}`;
    const heroName = rec.base_name || rec.name;
    const heroIco = rec.icon ? `<img class="algo-ico algo-ico-lg" src="${esc(rec.icon)}" alt="">` : "";
    nameEl.innerHTML = `${heroIco}<span>${esc(heroName)}</span>`;
    const verMeta = rec.version_detail ? ` · ${_ver(rec.version_detail)}` : "";
    subEl.textContent = _t(
      `${fam.name}${verMeta} · 总榜第 ${rank} 名 / ${totalN} · 校准 RMSE ${rec.rmse?.toFixed(3) ?? "—"}`,
      `${fam.name}${verMeta} · Rank #${rank} / ${totalN} · Calib. RMSE ${rec.rmse?.toFixed(3) ?? "—"}`
    );

    let dimLabel = _t("ACC 基准分", "ACC Score");
    let dimVal = rec.acc !== null && rec.acc !== undefined ? rec.acc.toFixed(1) : "—";
    let thirdLabel = rec.isacc !== null && rec.isacc !== undefined ? _t("范围内 ISACC", "In-Scope ISACC") : _t("覆盖 RC 谱面", "RC Charts");
    let thirdVal = rec.isacc !== null && rec.isacc !== undefined ? rec.isacc.toFixed(1) : `${Object.keys(rec.preds || {}).length}`;

    if (PICKER_STATE.tab === "acc") {
      thirdLabel = _t("覆盖 RC 谱面", "RC Charts");
      thirdVal = `${Object.keys(rec.preds || {}).length}`;
    } else if (PICKER_STATE.tab === "ain") {
      dimLabel = _t("AIN 得分", "AIN Score");
      dimVal = (ex.ain ?? rec.ain)?.toFixed(1) ?? "—";
      thirdLabel = _t("倒吸谱面数", "Inverted Charts");
      thirdVal = ex.ain_inv !== undefined ? _t(`${ex.ain_inv} 张`, `${ex.ain_inv}`) : "—";
    } else if (PICKER_STATE.tab === "asln") {
      dimLabel = _t("ASLN 得分", "ASLN Score");
      dimVal = (ex.asln ?? rec.asln)?.toFixed(1) ?? "—";
      thirdLabel = _t("40–145ms 断崖", "40–145ms Cliffs");
      thirdVal = ex.asln_cliffs !== undefined ? _t(`${ex.asln_cliffs} 处`, `${ex.asln_cliffs}`) : "—";
    } else if (PICKER_STATE.tab === "sp") {
      dimLabel = _t("SP 速度分", "SP Score");
      dimVal = (ex.sp ?? rec.sp)?.toFixed(1) ?? "—";
      thirdLabel = _t("中位耗时", "Median Time");
      const med = ex.sp_med ?? rec.speed_ms;
      thirdVal = med !== null && med !== undefined ? `${med.toFixed(3)} ms/s` : "—";
    } else if (PICKER_STATE.tab === "aj") {
      dimLabel = _t("AJ 得分", "AJ Score");
      dimVal = (ex.aj ?? rec.aj)?.toFixed(1) ?? "—";
      thirdLabel = _t("排列敏感度", "Arr. Sensitivity");
      thirdVal = ex.aj_arr !== null && ex.aj_arr !== undefined ? `${ex.aj_arr.toFixed(1)}%` : "—";
    } else if (PICKER_STATE.tab === "ct") {
      dimLabel = _t("CT 得分", "CT Score");
      dimVal = (ex.ct ?? rec.ct)?.toFixed(1) ?? "—";
      thirdLabel = _t("断崖次数", "Cliffs");
      thirdVal = ex.ct_cliffs !== undefined ? _t(`${ex.ct_cliffs} 次`, `${ex.ct_cliffs}`) : "—";
    }

    const totVal = rec.total !== null && rec.total !== undefined ? rec.total.toFixed(1) : "—";
    kpiBox.innerHTML = `
      <div class="kpi-item">
        <div class="kpi-num ${rank === 1 ? "top1" : ""}">${totVal}</div>
        <div class="kpi-lbl">${_t("CAB 总分", "CAB Total")} · #${rank}</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-num">${dimVal}</div>
        <div class="kpi-lbl">${dimLabel}</div>
      </div>
      <div class="kpi-item">
        <div class="kpi-num" style="font-size:20px">${thirdVal}</div>
        <div class="kpi-lbl">${thirdLabel}</div>
      </div>
    `;
  }

  function syncSelectBridge(slug) {
    // Sync hidden/legacy <select> elements so existing tab modules react seamlessly
    const fullId = `results_${slug}_standard`;
    const landSel = document.getElementById("algo-select");
    if (landSel && [...landSel.options].some(o => o.value === fullId) && landSel.value !== fullId) {
      landSel.value = fullId;
      landSel.dispatchEvent(new Event("change"));
    }
    for (const selId of ["ain-algo-select", "asln-algo-select", "aj-algo-select", "ct-algo-select", "sp-algo-select", "stress-algo-select"]) {
      const el = document.getElementById(selId);
      if (el && [...el.options].some(o => o.value === slug) && el.value !== slug) {
        el.value = slug;
        el.dispatchEvent(new Event("change"));
      }
    }
  }

  function selectAlgo(rawId, propagate = false) {
    const slug = toSlug(rawId);
    if (!slug) return;
    PICKER_STATE.selectedSlug = slug;
    // Auto-expand the family containing selected algo
    const fam = getFamilyOf(slug);
    if (fam) PICKER_STATE.collapsed.delete(fam.id);
    renderTree();
    renderHero();
    if (propagate) {
      syncSelectBridge(slug);
    }
  }

  function registerLandscapeData(data) {
    const sorted = [...data.algorithms].sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
    sorted.forEach((a, idx) => {
      const slug = toSlug(a.id);
      PICKER_STATE.bySlug[slug] = a;
      PICKER_STATE.ranks[slug] = idx + 1;
    });
    if (!PICKER_STATE.bySlug[PICKER_STATE.selectedSlug] && sorted[0]) {
      PICKER_STATE.selectedSlug = toSlug(sorted[0].id);
    }
    renderTree();
    renderHero();
    window.dispatchEvent(new CustomEvent("cab:landscape-ready"));
  }

  function registerExtra(kind, algos) {
    for (const a of algos) {
      const slug = toSlug(a.id);
      const cur = (PICKER_STATE.extraBySlug[slug] = PICKER_STATE.extraBySlug[slug] || {});
      if (kind === "ain") {
        cur.ain = a.ain;
        cur.ain_inv = a.inverted_maps;
      } else if (kind === "aj_asln") {
        cur.asln = a.asln_score;
        cur.asln_cliffs = a.asln?.cliff_count;
        cur.aj = a.aj_score;
        cur.aj_arr = a.aj?.arr_sens_pct;
      } else if (kind === "ct") {
        cur.ct = a.ct_score;
        cur.ct_cliffs = a.cliff_count;
      } else if (kind === "sp") {
        cur.sp = a.sp_score;
        cur.sp_med = a.median_ms_per_s;
      }
    }
    renderTree();
    renderHero();
  }

  function getFamilyBestSlugs() {
    const out = new Set();
    for (const fam of FAMILIES) {
      let bestSlug = null;
      let bestTot = -Infinity;
      for (const slug of fam.algos) {
        const rec = PICKER_STATE.bySlug[slug];
        if (!rec) continue;
        const t = rec.total ?? -Infinity;
        if (bestSlug === null || t > bestTot) {
          bestTot = t;
          bestSlug = slug;
        }
      }
      if (bestSlug) out.add(bestSlug);
    }
    return out;
  }

  window.CAB_PICKER = {
    registerLandscapeData,
    registerExtra,
    selectAlgo,
    toSlug,
    getFamilyOf,
    getSlug: () => PICKER_STATE.selectedSlug,
    getFamilyBestSlugs,
  };

  window.addEventListener("tab-activated", evt => {
    const t = evt.detail?.tab;
    if (t && TAB_META[t]) {
      PICKER_STATE.tab = t;
      syncSelectBridge(PICKER_STATE.selectedSlug);
      renderTree();
      renderHero();
    }
  });

  window.addEventListener("cab:lang-change", () => {
    renderTree();
    renderHero();
  });

  window.addEventListener("DOMContentLoaded", () => {
    const bulkBtn = document.getElementById("algo-bulk-toggle");
    if (bulkBtn) {
      bulkBtn.addEventListener("click", () => {
        const allCol = FAMILIES.every(f => PICKER_STATE.collapsed.has(f.id));
        if (allCol) PICKER_STATE.collapsed.clear();
        else FAMILIES.forEach(f => PICKER_STATE.collapsed.add(f.id));
        renderTree();
      });
    }
    const rawHash = window.location.hash.replace(/^#/, "");
    const initHash = rawHash === "landscape" ? "acc" : (rawHash === "home" || !rawHash ? "leaderboard" : rawHash);
    if (TAB_META[initHash]) PICKER_STATE.tab = initHash;
  });
})();
