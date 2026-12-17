(() => {
  const _t = (zh, en) => window.CAB_I18N ? window.CAB_I18N.t(zh, en) : zh;
  const _rate = (v, d = 2) => window.CAB_I18N ? window.CAB_I18N.fmtRate(v, d) : `${Number(v).toFixed(d)}倍速`;

  const CURVE_PALETTE = [
    "#1d4ed8", "#dc2626", "#16a34a", "#d97706",
    "#7c3aed", "#0891b2", "#db2777", "#4f46e5",
    "#059669", "#ea580c",
  ];

  const DEFAULT_OVERLAY_SLUGS = [
    "spmrating",
    "treestar_v4",
    "xdc1",
    "mixed",
    "sunny-rs",
    "osu-official",
    "minacalc",
    "enissay_experimental",
  ];

  const LATEST_SLUGS = new Set([
    "spmrating", "spmrating_compact",
    "treestar_v4", "xdc1", "arily",
    "mixed", "roxy", "azusa", "companella",
    "interlude", "koishi", "dan-overlay",
    "sunny-rs", "osu-official", "osu-hold-fix",
    "enissay_experimental", "minacalc_0.75", "quaver", "lunacy",
  ]);

  const STRESS_STATE = {
    loaded: false,
    loading: false,
    data: null,
    chartIdx: 0,
    rateIdx: 5,           // 0.75 + 5*0.05 = 1.00
    algoSlug: "treestar_v4",
    pool: "family_best",  // "family_best" | "latest" | "all"
    scaleMode: "nd",      // "nd" | "ratio" | "raw"
    clampOutliers: true,
    matrixMode: "rate",   // "rate" | "inv"
    galleryCollapsed: false,
    overlaySlugs: [...DEFAULT_OVERLAY_SLUGS],
  };

  function toSlug(id) {
    return window.CAB_PICKER ? window.CAB_PICKER.toSlug(id) : String(id || "").replace(/^results_/, "").replace(/_standard$/, "");
  }

  function esc(s) {
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function lerpHex(c1, c2, t) {
    t = clamp(t, 0, 1);
    const a = [parseInt(c1.slice(1, 3), 16), parseInt(c1.slice(3, 5), 16), parseInt(c1.slice(5, 7), 16)];
    const b = [parseInt(c2.slice(1, 3), 16), parseInt(c2.slice(3, 5), 16), parseInt(c2.slice(5, 7), 16)];
    return `rgb(${Math.round(a[0] + (b[0] - a[0]) * t)},${Math.round(a[1] + (b[1] - a[1]) * t)},${Math.round(a[2] + (b[2] - a[2]) * t)})`;
  }

  function showTooltip(evt, html) {
    const tt = document.getElementById("tooltip");
    if (!tt) return;
    tt.innerHTML = html;
    tt.style.display = "block";
    const pad = 14;
    const rect = tt.getBoundingClientRect();
    let x = evt.clientX + pad;
    let y = evt.clientY + pad;
    if (x + rect.width > window.innerWidth - 10) x = evt.clientX - rect.width - pad;
    if (y + rect.height > window.innerHeight - 10) y = evt.clientY - rect.height - pad;
    tt.style.left = `${Math.max(8, x)}px`;
    tt.style.top = `${Math.max(8, y)}px`;
  }

  function hideTooltip() {
    const tt = document.getElementById("tooltip");
    if (tt) tt.style.display = "none";
  }

  function getFilteredAlgos() {
    if (!STRESS_STATE.data) return [];
    const all = STRESS_STATE.data.algorithms;
    if (STRESS_STATE.pool === "family_best" && window.CAB_PICKER) {
      const best = window.CAB_PICKER.getFamilyBestSlugs();
      const filtered = all.filter(a => best.has(toSlug(a.id)));
      if (filtered.length) return filtered;
    } else if (STRESS_STATE.pool === "latest") {
      return all.filter(a => LATEST_SLUGS.has(toSlug(a.id)));
    }
    return all;
  }

  function getSelectedAlgo() {
    if (!STRESS_STATE.data) return null;
    const all = STRESS_STATE.data.algorithms;
    return all.find(a => toSlug(a.id) === STRESS_STATE.algoSlug) || all[0] || null;
  }

  function getValueAt(algo, ci, ri, mode) {
    if (!algo) return null;
    if (mode === "raw") return algo.raw[ci][ri];
    if (mode === "ratio") {
      const idx100 = STRESS_STATE.data.rates.indexOf(1.0);
      const base = algo.nd[ci][idx100 >= 0 ? idx100 : 5];
      const cur = algo.nd[ci][ri];
      if (cur == null || base == null || base <= 0.25) return null;
      return cur / base;
    }
    return algo.nd[ci][ri];
  }

  function fmtVal(v, mode) {
    if (v == null || !Number.isFinite(v)) return _t("拒测 / 无", "N/A");
    if (mode === "ratio") return `${v.toFixed(2)}x`;
    if (mode === "raw") return Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2);
    return `${Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2)} ND`;
  }

  function syncAlgoBridge(slug) {
    STRESS_STATE.algoSlug = slug;
    if (!STRESS_STATE.overlaySlugs.includes(slug)) {
      STRESS_STATE.overlaySlugs = [slug, ...STRESS_STATE.overlaySlugs.slice(0, 7)];
    }
    const sel = document.getElementById("stress-algo-select");
    if (sel && sel.value !== slug) sel.value = slug;
  }

  function renderGallery() {
    const grid = document.getElementById("stress-gallery-grid");
    const toggleBtn = document.getElementById("stress-gallery-toggle");
    if (!grid || !STRESS_STATE.data) return;
    grid.style.display = STRESS_STATE.galleryCollapsed ? "none" : "";
    if (toggleBtn) {
      toggleBtn.textContent = STRESS_STATE.galleryCollapsed
        ? _t("展开图鉴", "Expand")
        : _t("收起图鉴", "Collapse");
    }
    if (STRESS_STATE.galleryCollapsed) return;

    const isEn = window.CAB_I18N && window.CAB_I18N.isEn();
    const cardsHtml = STRESS_STATE.data.charts.map((c, ci) => {
      const isAct = ci === STRESS_STATE.chartIdx;
      const tags = isEn ? c.tags_en : c.tags_zh;
      const topTag = tags && tags.length ? tags[0] : `OD ${c.od}`;
      return `<button type="button" class="stress-card${isAct ? " active" : ""}" data-ci="${ci}" title="${esc(c.title + " [" + c.version + "]")}">` +
        (c.bg ? `<img src="${esc(c.bg)}" alt="${esc(c.name)}" loading="lazy" />` : "") +
        `<div class="stress-card-overlay">` +
          `<div class="stress-card-top">` +
            `<span class="stress-card-pill">${esc(topTag)}</span>` +
            `<span class="stress-card-nps">${c.nps.toFixed(1)} NPS</span>` +
          `</div>` +
          `<div>` +
            `<div class="stress-card-title">${esc(c.name)}</div>` +
            `<div class="stress-card-sub">LN ${c.ln_pct.toFixed(0)}% · OD ${c.od} · ${c.notes}n</div>` +
          `</div>` +
        `</div>` +
      `</button>`;
    }).join("");
    grid.innerHTML = cardsHtml;

    grid.querySelectorAll(".stress-card").forEach(btn => {
      btn.addEventListener("click", () => {
        STRESS_STATE.chartIdx = Number(btn.dataset.ci) || 0;
        const csel = document.getElementById("stress-chart-select");
        if (csel) csel.value = String(STRESS_STATE.chartIdx);
        renderAllStress();
      });
    });
  }

  function renderSideSummary() {
    const statEl = document.getElementById("side-stat-stress");
    if (!statEl || !STRESS_STATE.data) return;
    const d = STRESS_STATE.data;
    const c = d.charts[STRESS_STATE.chartIdx];
    const r = d.rates[STRESS_STATE.rateIdx];
    const selA = getSelectedAlgo();
    const nd = selA ? selA.nd[c.idx][STRESS_STATE.rateIdx] : null;
    const raw = selA ? selA.raw[c.idx][STRESS_STATE.rateIdx] : null;
    const tags = (window.CAB_I18N && window.CAB_I18N.isEn() ? c.tags_en : c.tags_zh).join(" · ");
    statEl.innerHTML =
      `<div><strong>${esc(c.name)}</strong> @ <strong>${esc(_rate(r, 2))}</strong></div>` +
      `<div>${_t("音符", "Notes")} ${c.notes} · LN ${c.ln_pct.toFixed(1)}% · ${c.nps.toFixed(1)} NPS · OD ${c.od}</div>` +
      (tags ? `<div style="color:#1d4ed8">${esc(tags)}</div>` : "") +
      (selA
        ? `<div style="margin-top:3px">${esc(selA.name)}：<strong>${esc(fmtVal(nd, "nd"))}</strong>` +
          (raw != null ? ` <span style="opacity:.8">(${_t("原值", "Raw")} ${raw.toFixed(2)})</span>` : "") +
          `</div>`
        : "");
  }

  function renderOverlayChips() {
    const wrap = document.getElementById("stress-overlay-chips");
    if (!wrap || !STRESS_STATE.data) return;
    const algos = STRESS_STATE.data.algorithms;
    const bySlug = new Map(algos.map(a => [toSlug(a.id), a]));
    const activeSlugs = STRESS_STATE.overlaySlugs.filter(s => bySlug.has(s));

    let html = `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">`;
    activeSlugs.forEach((slug, i) => {
      const a = bySlug.get(slug);
      const col = CURVE_PALETTE[i % CURVE_PALETTE.length];
      const isSel = slug === STRESS_STATE.algoSlug;
      html += `<button type="button" class="ain-chip${isSel ? " active" : ""}" data-remove-slug="${esc(slug)}" ` +
        `style="border-color:${col};${isSel ? `background:${col};color:#fff;` : `color:${col};background:#fff;`}" ` +
        `title="${esc(_t("点击移除曲线（Alt+点击仅高亮）", "Click to remove curve"))}">` +
        `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${isSel ? "#fff" : col};margin-right:5px"></span>` +
        `${esc(a.name)} ×</button>`;
    });
    html += `<select id="stress-add-overlay" style="font-size:13px;padding:3px 7px;border-radius:6px;border:1px solid var(--border);max-width:210px">` +
      `<option value="">${esc(_t("+ 添加算法叠加...", "+ Add algorithm..."))}</option>`;
    for (const a of algos) {
      const slug = toSlug(a.id);
      if (!activeSlugs.includes(slug)) {
        html += `<option value="${esc(slug)}">${esc(a.name)}</option>`;
      }
    }
    html += `</select>`;
    html += `<button type="button" class="side-reset" id="stress-preset-reps">${esc(_t("代表组合", "Family Reps"))}</button>`;
    html += `<button type="button" class="side-reset" id="stress-preset-fam">${esc(_t("当前体系全版本", "Same Family"))}</button>`;
    html += `</div>`;
    wrap.innerHTML = html;

    wrap.querySelectorAll("[data-remove-slug]").forEach(btn => {
      btn.addEventListener("click", () => {
        const rm = btn.dataset.removeSlug;
        if (STRESS_STATE.overlaySlugs.length <= 1) return;
        STRESS_STATE.overlaySlugs = STRESS_STATE.overlaySlugs.filter(s => s !== rm);
        renderOverlayChips();
        renderCurves();
      });
    });

    const addSel = document.getElementById("stress-add-overlay");
    if (addSel) {
      addSel.addEventListener("change", () => {
        const s = addSel.value;
        if (!s) return;
        if (!STRESS_STATE.overlaySlugs.includes(s)) {
          STRESS_STATE.overlaySlugs.push(s);
        }
        renderOverlayChips();
        renderCurves();
      });
    }

    const repBtn = document.getElementById("stress-preset-reps");
    if (repBtn) {
      repBtn.addEventListener("click", () => {
        STRESS_STATE.overlaySlugs = [...DEFAULT_OVERLAY_SLUGS];
        if (!STRESS_STATE.overlaySlugs.includes(STRESS_STATE.algoSlug)) {
          STRESS_STATE.overlaySlugs.unshift(STRESS_STATE.algoSlug);
        }
        renderOverlayChips();
        renderCurves();
      });
    }

    const famBtn = document.getElementById("stress-preset-fam");
    if (famBtn) {
      famBtn.addEventListener("click", () => {
        const fam = window.CAB_PICKER ? window.CAB_PICKER.getFamilyOf(STRESS_STATE.algoSlug) : null;
        if (fam && fam.algos && fam.algos.length) {
          STRESS_STATE.overlaySlugs = fam.algos.slice(0, 10);
          renderOverlayChips();
          renderCurves();
        }
      });
    }
  }

  function renderBars() {
    const wrap = document.getElementById("stress-chart-bars");
    const badge = document.getElementById("stress-bars-badge");
    const title = document.getElementById("stress-bars-title");
    if (!wrap || !STRESS_STATE.data) return;

    const d = STRESS_STATE.data;
    const ci = STRESS_STATE.chartIdx;
    const ri = STRESS_STATE.rateIdx;
    const chart = d.charts[ci];
    const r = d.rates[ri];
    const mode = STRESS_STATE.scaleMode;
    const poolAlgos = getFilteredAlgos();

    if (title) {
      title.textContent = _t(
        `A. 全库算法在「${chart.name}」@ ${_rate(r, 2)} 下的横向对比`,
        `A. Cross-Algorithm Comparison on "${chart.name}" @ ${_rate(r, 2)}`
      );
    }

    const rows = poolAlgos.map(a => {
      const val = getValueAt(a, ci, ri, mode);
      const raw = a.raw[ci][ri];
      const nd = a.nd[ci][ri];
      const err = a.errors[ci][ri];
      return { algo: a, slug: toSlug(a.id), val, raw, nd, err };
    });

    rows.sort((a, b) => {
      if (a.val == null && b.val == null) return (b.algo.total ?? 0) - (a.algo.total ?? 0);
      if (a.val == null) return 1;
      if (b.val == null) return -1;
      return b.val - a.val;
    });

    const validVals = rows.map(x => x.val).filter(v => v != null && Number.isFinite(v));
    let capMax = mode === "ratio" ? 2.5 : (mode === "nd" ? 32 : 35);
    const nonExploded = validVals.filter(v => v <= (mode === "ratio" ? 4.0 : 40));
    if (nonExploded.length) {
      const m = Math.max(...nonExploded);
      capMax = Math.max(mode === "ratio" ? 1.8 : 22, m * 1.08);
    } else if (validVals.length) {
      capMax = Math.max(...validVals) * 1.08;
    }
    if (!STRESS_STATE.clampOutliers && validVals.length) {
      capMax = Math.max(...validVals) * 1.05;
    }
    const minAxis = mode === "nd" ? Math.min(0, ...(validVals.length ? validVals : [0])) : 0;
    const span = Math.max(1e-6, capMax - minAxis);

    const rowH = 27;
    const pad = { l: 215, r: 120, t: 28, b: 26 };
    const W = 1280;
    const H = pad.t + pad.b + rows.length * rowH;
    const PW = W - pad.l - pad.r;
    const sx = v => pad.l + clamp((v - minAxis) / span, 0, 1) * PW;

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;
    // Grid ticks
    const tickCount = 6;
    for (let i = 0; i <= tickCount; i++) {
      const tv = minAxis + (span * i) / tickCount;
      const x = pad.l + (PW * i) / tickCount;
      svg += `<line x1="${x.toFixed(1)}" y1="${pad.t}" x2="${x.toFixed(1)}" y2="${H - pad.b}" stroke="#e2e8f0" stroke-width="1"/>`;
      const lbl = mode === "ratio" ? `${tv.toFixed(2)}x` : tv.toFixed(1);
      svg += `<text x="${x.toFixed(1)}" y="${pad.t - 8}" text-anchor="middle" font-size="12" fill="#64748b">${lbl}</text>`;
    }
    if (mode === "ratio" && minAxis < 1.0 && capMax > 1.0) {
      const x1 = sx(1.0);
      svg += `<line x1="${x1.toFixed(1)}" y1="${pad.t}" x2="${x1.toFixed(1)}" y2="${H - pad.b}" stroke="#1d4ed8" stroke-dasharray="4 3" stroke-width="1.5"/>`;
    }
    if (mode === "nd" && 18 >= minAxis && 18 <= capMax) {
      const x18 = sx(18);
      svg += `<line x1="${x18.toFixed(1)}" y1="${pad.t}" x2="${x18.toFixed(1)}" y2="${H - pad.b}" stroke="#94a3b8" stroke-dasharray="4 3" stroke-width="1.2"/>`;
      svg += `<text x="${x18.toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="11.5" fill="#64748b">Theta (18 ND)</text>`;
    }

    rows.forEach((row, idx) => {
      const y = pad.t + idx * rowH;
      const cy = y + rowH / 2;
      const isSel = row.slug === STRESS_STATE.algoSlug;
      if (isSel) {
        svg += `<rect x="4" y="${y + 1}" width="${W - 8}" height="${rowH - 2}" rx="6" fill="#eff6ff" stroke="#93c5fd" stroke-width="1"/>`;
      } else if (idx % 2 === 1) {
        svg += `<rect x="4" y="${y + 1}" width="${W - 8}" height="${rowH - 2}" rx="4" fill="#f8fafc"/>`;
      }

      svg += `<text x="${pad.l - 10}" y="${cy + 4.5}" text-anchor="end" font-size="13.5" font-weight="${isSel ? 750 : 560}" fill="${isSel ? "#1d4ed8" : "#1e293b"}">${esc(row.algo.name)}</text>`;

      if (row.val == null) {
        svg += `<rect x="${pad.l}" y="${y + 5}" width="175" height="${rowH - 10}" rx="4" fill="#f1f5f9" stroke="#cbd5e1" stroke-dasharray="3 2"/>`;
        svg += `<text x="${pad.l + 87}" y="${cy + 4}" text-anchor="middle" font-size="11.5" fill="#64748b">${esc(_t("拒测 / 超时 / 无输出", "Refused / No Output"))}</text>`;
      } else {
        const overflow = STRESS_STATE.clampOutliers && row.val > capMax;
        const zeroX = sx(Math.max(minAxis, 0));
        const valX = sx(row.val);
        const bx = Math.min(zeroX, valX);
        const bw = Math.max(3, Math.abs(valX - zeroX));
        const barColor = overflow
          ? "#be123c"
          : (row.val <= 0 ? "#f59e0b" : (isSel ? "#1d4ed8" : "#3b82f6"));
        svg += `<rect x="${bx.toFixed(1)}" y="${y + 5}" width="${bw.toFixed(1)}" height="${rowH - 10}" rx="4" fill="${barColor}" fill-opacity="${isSel ? 0.95 : 0.78}"/>`;
        if (overflow) {
          // Jagged break mark at right edge
          const rx = pad.l + PW;
          svg += `<path d="M${rx - 8},${y + 4} l5,6 l-5,6 l5,7" fill="none" stroke="#fff" stroke-width="2"/>`;
        }
        const valStr = overflow
          ? `⚡ ${fmtVal(row.val, mode)}`
          : fmtVal(row.val, mode);
        svg += `<text x="${Math.min(W - 8, bx + bw + 8).toFixed(1)}" y="${cy + 4.5}" font-size="12.5" font-weight="${overflow || isSel ? 720 : 600}" fill="${overflow ? "#be123c" : "#0f172a"}">${esc(valStr)}</text>`;
      }

      svg += `<rect class="stress-bar-hit" data-idx="${idx}" x="0" y="${y}" width="${W}" height="${rowH}" fill="transparent" style="cursor:pointer"/>`;
    });

    svg += `</svg>`;
    wrap.innerHTML = svg;

    if (badge) {
      const refusedCnt = rows.filter(x => x.val == null).length;
      const ovCnt = STRESS_STATE.clampOutliers ? rows.filter(x => x.val != null && x.val > capMax).length : 0;
      badge.textContent = _t(
        `${rows.length} 算法 · ${refusedCnt} 拒测${ovCnt ? ` · ${ovCnt} 爆表裁剪` : ""}`,
        `${rows.length} algos · ${refusedCnt} refused${ovCnt ? ` · ${ovCnt} clamped` : ""}`
      );
    }

    wrap.querySelectorAll(".stress-bar-hit").forEach(el => {
      const row = rows[Number(el.dataset.idx)];
      el.addEventListener("mousemove", evt => {
        showTooltip(evt,
          `<div style="font-weight:700;margin-bottom:3px">${esc(row.algo.name)}</div>` +
          `<div>${esc(chart.name)} @ <strong>${esc(_rate(r, 2))}</strong></div>` +
          `<div>${_t("校准等效 ND", "Calib ND")}: <strong>${esc(fmtVal(row.nd, "nd"))}</strong></div>` +
          `<div>${_t("算法原始输出", "Raw Output")}: <strong>${row.raw != null ? row.raw.toFixed(4) : "—"}</strong></div>` +
          `<div>${_t("相对 1.00x 比值", "Ratio vs 1.00x")}: <strong>${esc(fmtVal(getValueAt(row.algo, ci, ri, "ratio"), "ratio"))}</strong></div>` +
          (row.err ? `<div style="color:#fca5a5;margin-top:3px">${esc(row.err)}</div>` : "")
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", () => {
        syncAlgoBridge(row.slug);
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(row.slug, true);
        renderAllStress();
      });
    });
  }

  function renderCurves() {
    const wrap = document.getElementById("stress-chart-curves");
    const badge = document.getElementById("stress-curves-badge");
    const title = document.getElementById("stress-curves-title");
    if (!wrap || !STRESS_STATE.data) return;

    const d = STRESS_STATE.data;
    const ci = STRESS_STATE.chartIdx;
    const chart = d.charts[ci];
    const rates = d.rates;
    const mode = STRESS_STATE.scaleMode;
    const bySlug = new Map(d.algorithms.map(a => [toSlug(a.id), a]));

    if (title) {
      title.textContent = _t(
        `B. 多算法倍速响应曲线对比 — ${chart.name}（0.75x → 1.50x）`,
        `B. Multi-Algorithm Rate Response Curves — ${chart.name} (0.75x → 1.50x)`
      );
    }

    const activeAlgos = STRESS_STATE.overlaySlugs.map(s => bySlug.get(s)).filter(Boolean);
    const series = activeAlgos.map((a, idx) => ({
      algo: a,
      slug: toSlug(a.id),
      color: CURVE_PALETTE[idx % CURVE_PALETTE.length],
      vals: rates.map((_, ri) => getValueAt(a, ci, ri, mode)),
    }));

    const allVals = series.flatMap(s => s.vals).filter(v => v != null && Number.isFinite(v));
    const capCeiling = mode === "ratio" ? 3.0 : 35.0;
    const inRange = STRESS_STATE.clampOutliers ? allVals.filter(v => v <= capCeiling) : allVals;
    const yMin = inRange.length ? Math.min(...inRange, mode === "ratio" ? 0.6 : 0) : (mode === "ratio" ? 0.5 : 0);
    let yMax = inRange.length ? Math.max(...inRange) : (mode === "ratio" ? 1.8 : 20);
    if (yMax <= yMin + 1e-6) yMax = yMin + 1;
    const padY = (yMax - yMin) * 0.08;
    const lo = yMin - padY;
    const hi = yMax + padY;

    const W = 1280, H = 410;
    const pad = { l: 64, r: 225, t: 24, b: 42 };
    const PW = W - pad.l - pad.r;
    const PH = H - pad.t - pad.b;
    const sx = ri => pad.l + (ri / (rates.length - 1)) * PW;
    const sy = v => pad.t + (1 - clamp((v - lo) / Math.max(1e-9, hi - lo), 0, 1)) * PH;

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;
    // Y grid
    for (let i = 0; i <= 5; i++) {
      const tv = lo + ((hi - lo) * i) / 5;
      const y = sy(tv);
      svg += `<line x1="${pad.l}" y1="${y.toFixed(1)}" x2="${W - pad.r}" y2="${y.toFixed(1)}" stroke="#e2e8f0" stroke-width="1"/>`;
      svg += `<text x="${pad.l - 8}" y="${y + 4}" text-anchor="end" font-size="12" fill="#64748b">${mode === "ratio" ? `${tv.toFixed(2)}x` : tv.toFixed(1)}</text>`;
    }
    // X grid
    rates.forEach((r, ri) => {
      const x = sx(ri);
      const isBase = Math.abs(r - 1.0) < 1e-6;
      const isCur = ri === STRESS_STATE.rateIdx;
      svg += `<line x1="${x.toFixed(1)}" y1="${pad.t}" x2="${x.toFixed(1)}" y2="${H - pad.b}" stroke="${isCur ? "#1d4ed8" : (isBase ? "#94a3b8" : "#f1f5f9")}" stroke-width="${isCur ? 2 : 1}" ${isCur || isBase ? 'stroke-dasharray="4 3"' : ""}/>`;
      svg += `<text x="${x.toFixed(1)}" y="${H - 16}" text-anchor="middle" font-size="12" font-weight="${isCur ? 750 : 500}" fill="${isCur ? "#1d4ed8" : "#475569"}">${r.toFixed(2)}x</text>`;
    });
    if (mode === "ratio" && lo < 1.0 && hi > 1.0) {
      const y1 = sy(1.0);
      svg += `<line x1="${pad.l}" y1="${y1.toFixed(1)}" x2="${W - pad.r}" y2="${y1.toFixed(1)}" stroke="#64748b" stroke-dasharray="3 3"/>`;
    }

    // Series polylines
    const rightLabels = [];
    series.forEach(s => {
      const isSel = s.slug === STRESS_STATE.algoSlug;
      let pathD = "";
      let prevValid = false;
      let lastPt = null;
      s.vals.forEach((v, ri) => {
        if (v == null || !Number.isFinite(v)) {
          prevValid = false;
          return;
        }
        const x = sx(ri);
        const y = sy(v);
        pathD += `${prevValid ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)} `;
        prevValid = true;
        lastPt = { x, y, v };
      });
      if (pathD) {
        svg += `<path d="${pathD}" fill="none" stroke="${s.color}" stroke-width="${isSel ? 3.2 : 2.1}" stroke-opacity="${isSel ? 1 : 0.82}" stroke-linejoin="round"/>`;
      }
      s.vals.forEach((v, ri) => {
        if (v == null) return;
        const x = sx(ri), y = sy(v);
        const clipped = STRESS_STATE.clampOutliers && v > hi;
        svg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${ri === STRESS_STATE.rateIdx ? 4.8 : (isSel ? 3.4 : 2.6)}" fill="${clipped ? "#be123c" : s.color}" stroke="#fff" stroke-width="1"/>`;
      });
      if (lastPt) {
        rightLabels.push({ name: s.algo.name, y: lastPt.y, color: s.color, v: lastPt.v, isSel });
      }
    });

    // Simple collision-spread right labels (forward + backward pass)
    rightLabels.sort((a, b) => a.y - b.y);
    for (let i = 1; i < rightLabels.length; i++) {
      if (rightLabels[i].y - rightLabels[i - 1].y < 17) {
        rightLabels[i].y = rightLabels[i - 1].y + 17;
      }
    }
    if (rightLabels.length) {
      rightLabels[rightLabels.length - 1].y = Math.min(rightLabels[rightLabels.length - 1].y, H - pad.b - 6);
      for (let i = rightLabels.length - 2; i >= 0; i--) {
        if (rightLabels[i + 1].y - rightLabels[i].y < 17) {
          rightLabels[i].y = rightLabels[i + 1].y - 17;
        }
      }
    }
    rightLabels.forEach(lb => {
      const ty = clamp(lb.y, pad.t + 10, H - pad.b - 6);
      svg += `<text x="${W - pad.r + 8}" y="${(ty + 4).toFixed(1)}" font-size="12" font-weight="${lb.isSel ? 750 : 600}" fill="${lb.color}">${esc(lb.name)}</text>`;
    });

    // Hover columns per rate step
    rates.forEach((r, ri) => {
      const colW = PW / rates.length;
      const x = sx(ri) - colW / 2;
      svg += `<rect class="stress-rate-col" data-ri="${ri}" x="${x.toFixed(1)}" y="${pad.t}" width="${colW.toFixed(1)}" height="${PH}" fill="transparent" style="cursor:crosshair"/>`;
    });

    svg += `</svg>`;
    wrap.innerHTML = svg;

    if (badge) {
      badge.textContent = _t(
        `叠加 ${series.length} 个算法 · 蓝线 = 当前 ${_rate(rates[STRESS_STATE.rateIdx], 2)}`,
        `${series.length} overlaid · Blue line = ${_rate(rates[STRESS_STATE.rateIdx], 2)}`
      );
    }

    wrap.querySelectorAll(".stress-rate-col").forEach(el => {
      const ri = Number(el.dataset.ri);
      const r = rates[ri];
      el.addEventListener("mousemove", evt => {
        const lines = series.map(s => {
          const v = s.vals[ri];
          return `<div><span style="color:${s.color}">●</span> ${esc(s.algo.name)}: <strong>${esc(fmtVal(v, mode))}</strong></div>`;
        }).join("");
        showTooltip(evt, `<div style="font-weight:700;margin-bottom:4px">${esc(chart.name)} @ ${esc(_rate(r, 2))}</div>${lines}`);
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", () => {
        STRESS_STATE.rateIdx = ri;
        const slider = document.getElementById("stress-rate-slider");
        if (slider) slider.value = r.toFixed(2);
        const lbl = document.getElementById("stress-rate-label");
        if (lbl) lbl.textContent = _rate(r, 2);
        renderAllStress();
      });
    });
  }

  function renderMatrix() {
    const wrap = document.getElementById("stress-chart-matrix");
    const badge = document.getElementById("stress-matrix-badge");
    if (!wrap || !STRESS_STATE.data) return;

    const d = STRESS_STATE.data;
    const algos = getFilteredAlgos();
    const charts = d.charts;
    const ri = STRESS_STATE.rateIdx;
    const r = d.rates[ri];
    const mMode = STRESS_STATE.matrixMode;

    const leftW = 295;
    const topH = 148;
    const cellW = Math.max(24, Math.min(46, Math.floor(980 / Math.max(1, algos.length))));
    const cellH = 26;
    const W = leftW + algos.length * cellW + 115;
    const H = topH + charts.length * cellH + 16;

    let svg = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`;

    // Column headers (rotated)
    algos.forEach((a, ai) => {
      const cx = leftW + ai * cellW + cellW / 2;
      const isSel = toSlug(a.id) === STRESS_STATE.algoSlug;
      svg += `<g transform="translate(${cx.toFixed(1)}, ${topH - 8}) rotate(-52)">`;
      svg += `<text x="0" y="0" text-anchor="start" font-size="${cellW >= 32 ? 11.5 : 10}" font-weight="${isSel ? 750 : 550}" fill="${isSel ? "#1d4ed8" : "#334155"}">${esc(a.name)}</text>`;
      svg += `</g>`;
    });

    charts.forEach((c, ci) => {
      const y = topH + ci * cellH;
      const isCurChart = ci === STRESS_STATE.chartIdx;
      if (isCurChart) {
        svg += `<rect x="2" y="${y}" width="${W - 4}" height="${cellH}" rx="4" fill="#eff6ff"/>`;
      }
      svg += `<text x="${leftW - 10}" y="${y + 17}" text-anchor="end" font-size="12.5" font-weight="${isCurChart ? 750 : 580}" fill="${isCurChart ? "#1d4ed8" : "#1e293b"}">${esc(c.name)}</text>`;

      algos.forEach((a, ai) => {
        const x = leftW + ai * cellW;
        const nd = a.nd[ci][ri];
        const st = a.chart_stats[ci];
        let fill = "#e2e8f0";
        let txt = "";
        let txtColor = "#0f172a";

        if (mMode === "inv") {
          if (st.ok === 0) {
            fill = "#e2e8f0";
            txt = "—";
            txtColor = "#64748b";
          } else if (st.invs === 0) {
            fill = "#dcfce7";
            txt = "0";
            txtColor = "#166534";
          } else {
            fill = st.invs >= 5 ? "#dc2626" : lerpHex("#fef3c7", "#f97316", clamp(st.invs / 5, 0, 1));
            txt = String(st.invs);
            txtColor = st.invs >= 4 ? "#fff" : "#7c2d12";
          }
        } else {
          if (nd == null) {
            fill = "#e2e8f0";
            txt = "×";
            txtColor = "#64748b";
          } else if (nd <= 0) {
            fill = "#fef08a";
            txt = "0";
            txtColor = "#854d0e";
          } else if (nd > 35) {
            fill = "#be123c";
            txt = "⚡";
            txtColor = "#fff";
          } else {
            const t = clamp((nd - 6) / 18, 0, 1);
            fill = t < 0.5
              ? lerpHex("#dbeafe", "#fbbf24", t * 2)
              : lerpHex("#fbbf24", "#ea580c", (t - 0.5) * 2);
            if (cellW >= 28) txt = nd >= 10 ? nd.toFixed(0) : nd.toFixed(1);
            txtColor = t > 0.72 ? "#fff" : "#0f172a";
          }
        }

        const isSelCell = isCurChart && toSlug(a.id) === STRESS_STATE.algoSlug;
        svg += `<rect class="stress-cell" data-ci="${ci}" data-ai="${ai}" x="${x + 1}" y="${y + 1}" width="${cellW - 2}" height="${cellH - 2}" rx="3" fill="${fill}" stroke="${isSelCell ? "#1d4ed8" : "#fff"}" stroke-width="${isSelCell ? 2 : 1}" style="cursor:pointer"/>`;
        if (txt && cellW >= 24) {
          svg += `<text x="${x + cellW / 2}" y="${y + 17}" text-anchor="middle" font-size="10.5" font-weight="650" fill="${txtColor}" pointer-events="none">${esc(txt)}</text>`;
        }
      });
    });

    svg += `</svg>`;
    wrap.innerHTML = svg;

    if (badge) {
      badge.textContent = mMode === "inv"
        ? _t(`${charts.length} 极端谱 × ${algos.length} 算法 · 0.75x→1.50x 倒吸步数`, `${charts.length} charts × ${algos.length} algos · Inversion steps`)
        : _t(`${charts.length} 极端谱 × ${algos.length} 算法 @ ${_rate(r, 2)}`, `${charts.length} charts × ${algos.length} algos @ ${_rate(r, 2)}`);
    }

    wrap.querySelectorAll(".stress-cell").forEach(el => {
      const ci = Number(el.dataset.ci);
      const ai = Number(el.dataset.ai);
      const c = charts[ci];
      const a = algos[ai];
      el.addEventListener("mousemove", evt => {
        const nd = a.nd[ci][ri];
        const raw = a.raw[ci][ri];
        const st = a.chart_stats[ci];
        showTooltip(evt,
          `<div style="font-weight:700;margin-bottom:3px">${esc(a.name)}</div>` +
          `<div>${esc(c.name)} (${c.nps.toFixed(1)} NPS · LN ${c.ln_pct.toFixed(1)}%)</div>` +
          `<div>@ ${esc(_rate(r, 2))}: <strong>${esc(fmtVal(nd, "nd"))}</strong>` +
          (raw != null ? ` (Raw ${raw.toFixed(3)})` : "") + `</div>` +
          `<div>${_t("全倍速 1.50x/1.00x", "1.50x/1.00x Ratio")}: <strong>${st.ratio_150_100 != null ? `${st.ratio_150_100.toFixed(2)}x` : "—"}</strong> · ${_t("倒吸步数", "Inv. steps")}: <strong>${st.invs}</strong></div>`
        );
      });
      el.addEventListener("mouseleave", hideTooltip);
      el.addEventListener("click", () => {
        STRESS_STATE.chartIdx = ci;
        const csel = document.getElementById("stress-chart-select");
        if (csel) csel.value = String(ci);
        const slug = toSlug(a.id);
        syncAlgoBridge(slug);
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(slug, true);
        renderAllStress();
      });
    });
  }

  function renderDetailBox() {
    const box = document.getElementById("stress-detail-box");
    if (!box || !STRESS_STATE.data) return;
    const d = STRESS_STATE.data;
    const ci = STRESS_STATE.chartIdx;
    const ri = STRESS_STATE.rateIdx;
    const c = d.charts[ci];
    const a = getSelectedAlgo();
    if (!a) return;
    const st = a.chart_stats[ci];
    const idx075 = 0;
    const idx150 = d.rates.length - 1;
    const nd075 = a.nd[ci][idx075];
    const nd150 = a.nd[ci][idx150];
    const ndCur = a.nd[ci][ri];
    const rawCur = a.raw[ci][ri];
    const tags = (window.CAB_I18N && window.CAB_I18N.isEn() ? c.tags_en : c.tags_zh).join(" · ");

    box.innerHTML =
      `<div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;align-items:center">` +
        `<div><strong>${esc(c.name)}</strong> <span style="color:#64748b;font-size:13px">(${esc(c.artist)} — ${esc(c.title)} [${esc(c.version)}])</span>` +
        (c.bid ? ` <a href="https://osu.ppy.sh/b/${c.bid}" target="_blank" rel="noopener" style="font-size:12.5px;color:#2563eb;text-decoration:none;font-weight:600">osu! #${c.bid} ↗</a>` : "") +
        (c.note ? ` <span class="badge-note" style="background:#dbeafe;color:#1d4ed8">${esc(c.note)}</span>` : "") +
        `</div>` +
        `<div style="font-size:13.5px;color:#475569">${esc(tags)} · Notes ${c.notes} · LN ${c.ln_pct.toFixed(1)}% · ${c.duration_s.toFixed(1)}s · ${c.nps.toFixed(1)} NPS · OD ${c.od} · BPM ${c.bpm_min ?? "?"}–${c.bpm_max ?? "?"}</div>` +
      `</div>` +
      `<div style="margin-top:6px;font-size:14px;display:flex;flex-wrap:wrap;gap:16px">` +
        `<span><strong>${esc(a.name)}</strong></span>` +
        `<span>${_t("当前倍速", "Current Rate")} (${esc(_rate(d.rates[ri], 2))}): <strong>${esc(fmtVal(ndCur, "nd"))}</strong>${rawCur != null ? ` (Raw ${rawCur.toFixed(3)})` : ""}</span>` +
        `<span>0.75x → 1.50x: <strong>${esc(fmtVal(nd075, "nd"))}</strong> → <strong>${esc(fmtVal(nd150, "nd"))}</strong></span>` +
        `<span>${_t("1.50x/1.00x 倍率", "1.50x/1.00x")}: <strong>${st.ratio_150_100 != null ? `${st.ratio_150_100.toFixed(2)}x` : "—"}</strong></span>` +
        `<span>${_t("单调倒吸步数", "Inversion Steps")}: <strong>${st.invs}</strong> (${st.ok}/16 ok)</span>` +
      `</div>`;
  }

  function renderAllStress() {
    if (!STRESS_STATE.data) return;
    const rlabel = document.getElementById("stress-rate-label");
    if (rlabel) rlabel.textContent = _rate(STRESS_STATE.data.rates[STRESS_STATE.rateIdx], 2);
    renderGallery();
    renderSideSummary();
    renderOverlayChips();
    renderBars();
    renderCurves();
    renderMatrix();
    renderDetailBox();
  }

  function initStressUI(data) {
    STRESS_STATE.data = data;
    STRESS_STATE.loaded = true;

    const csel = document.getElementById("stress-chart-select");
    if (csel) {
      csel.innerHTML = "";
      data.charts.forEach((c, ci) => {
        const opt = document.createElement("option");
        opt.value = String(ci);
        opt.textContent = `${c.name} (${c.nps.toFixed(1)} NPS · LN ${c.ln_pct.toFixed(0)}%)`;
        csel.appendChild(opt);
      });
      csel.value = String(STRESS_STATE.chartIdx);
      csel.addEventListener("change", () => {
        STRESS_STATE.chartIdx = Number(csel.value) || 0;
        renderAllStress();
      });
    }

    const asel = document.getElementById("stress-algo-select");
    if (asel) {
      asel.innerHTML = "";
      for (const a of data.algorithms) {
        const opt = document.createElement("option");
        opt.value = toSlug(a.id);
        opt.textContent = a.name;
        asel.appendChild(opt);
      }
      if (window.CAB_PICKER && window.CAB_PICKER.getSlug && window.CAB_PICKER.getSlug()) {
        STRESS_STATE.algoSlug = window.CAB_PICKER.getSlug();
      }
      syncAlgoBridge(STRESS_STATE.algoSlug);
      asel.addEventListener("change", () => {
        syncAlgoBridge(asel.value);
        renderAllStress();
      });
    }

    const slider = document.getElementById("stress-rate-slider");
    const rlabel = document.getElementById("stress-rate-label");
    if (slider) {
      slider.value = data.rates[STRESS_STATE.rateIdx].toFixed(2);
      if (rlabel) rlabel.textContent = _rate(data.rates[STRESS_STATE.rateIdx], 2);
      slider.addEventListener("input", () => {
        const val = parseFloat(slider.value);
        let bestIdx = 0;
        let bestDiff = Infinity;
        data.rates.forEach((r, idx) => {
          const df = Math.abs(r - val);
          if (df < bestDiff) { bestDiff = df; bestIdx = idx; }
        });
        STRESS_STATE.rateIdx = bestIdx;
        if (rlabel) rlabel.textContent = _rate(data.rates[bestIdx], 2);
        renderAllStress();
      });
    }

    document.querySelectorAll("[data-stress-rate]").forEach(btn => {
      btn.addEventListener("click", () => {
        const target = parseFloat(btn.dataset.stressRate);
        const idx = data.rates.findIndex(r => Math.abs(r - target) < 1e-4);
        if (idx >= 0) {
          STRESS_STATE.rateIdx = idx;
          if (slider) slider.value = target.toFixed(2);
          if (rlabel) rlabel.textContent = _rate(target, 2);
          renderAllStress();
        }
      });
    });

    const poolSel = document.getElementById("stress-pool-filter");
    if (poolSel) {
      poolSel.value = STRESS_STATE.pool;
      poolSel.addEventListener("change", () => {
        STRESS_STATE.pool = poolSel.value;
        renderAllStress();
      });
    }

    const scaleSel = document.getElementById("stress-scale-mode");
    if (scaleSel) {
      scaleSel.value = STRESS_STATE.scaleMode;
      scaleSel.addEventListener("change", () => {
        STRESS_STATE.scaleMode = scaleSel.value;
        renderAllStress();
      });
    }

    const matSel = document.getElementById("stress-matrix-mode");
    if (matSel) {
      matSel.value = STRESS_STATE.matrixMode;
      matSel.addEventListener("change", () => {
        STRESS_STATE.matrixMode = matSel.value;
        renderMatrix();
      });
    }

    const galToggle = document.getElementById("stress-gallery-toggle");
    if (galToggle) {
      galToggle.addEventListener("click", () => {
        STRESS_STATE.galleryCollapsed = !STRESS_STATE.galleryCollapsed;
        renderGallery();
      });
    }

    const clampBtn = document.getElementById("stress-clamp-btn");
    if (clampBtn) {
      clampBtn.classList.toggle("active", STRESS_STATE.clampOutliers);
      clampBtn.addEventListener("click", () => {
        STRESS_STATE.clampOutliers = !STRESS_STATE.clampOutliers;
        clampBtn.classList.toggle("active", STRESS_STATE.clampOutliers);
        renderBars();
        renderCurves();
      });
    }

    window.addEventListener("tab-reset", ev => {
      if (ev.detail && ev.detail.tab === "stress") {
        STRESS_STATE.chartIdx = 0;
        STRESS_STATE.rateIdx = 5;
        STRESS_STATE.pool = "family_best";
        STRESS_STATE.scaleMode = "nd";
        STRESS_STATE.matrixMode = "rate";
        STRESS_STATE.clampOutliers = true;
        STRESS_STATE.overlaySlugs = [...DEFAULT_OVERLAY_SLUGS];
        if (csel) csel.value = "0";
        if (slider) slider.value = "1.00";
        if (rlabel) rlabel.textContent = _rate(1.0, 2);
        if (poolSel) poolSel.value = "family_best";
        if (scaleSel) scaleSel.value = "nd";
        if (matSel) matSel.value = "rate";
        if (clampBtn) clampBtn.classList.add("active");
        renderAllStress();
      }
    });

    window.addEventListener("cab:lang-change", renderAllStress);
    renderAllStress();
  }

  window.addEventListener("tab-activated", async ev => {
    if (!ev.detail || ev.detail.tab !== "stress") return;
    if (STRESS_STATE.loaded || STRESS_STATE.loading) {
      if (STRESS_STATE.loaded) renderAllStress();
      return;
    }
    STRESS_STATE.loading = true;
    try {
      const res = await fetch("stress_data.json?v=20261217c");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      initStressUI(d);
    } catch (err) {
      const banner = document.getElementById("error-banner");
      if (banner) {
        banner.style.display = "block";
        banner.textContent = _t(`无法加载 stress_data.json（${err.message}）`, `Failed to load stress_data.json (${err.message})`);
      }
    } finally {
      STRESS_STATE.loading = false;
    }
  });
})();
