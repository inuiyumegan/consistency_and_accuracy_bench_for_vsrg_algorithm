(() => {
  const _t = (zh, en) => window.CAB_I18N ? window.CAB_I18N.t(zh, en) : zh;
  const _rate = (v, d = 2) => window.CAB_I18N ? window.CAB_I18N.fmtRate(v, d) : `${Number(v).toFixed(d)}倍速`;

  const AIN_PAT_META = {
    jack:     { label: "Jack",     short: "Jack",     color: "#c84b31" },
    tech:     { label: "Tech",     short: "Tech",     color: "#2563eb" },
    speed:    { label: "Speed",    short: "Speed",    color: "#d97706" },
    stamina:  { label: "Stamina",  short: "Stamina",  color: "#16a34a" },
    Unsigned: { label: "Unsigned", short: "Unsigned", color: "#64748b" },
  };

  const AIN_STATE = {
    loaded: false,
    loading: false,
    data: null,
    curvesCache: {},
    algoId: "minacalc_0.74",
    refAlgoId: "arily",
    matrixMetric: "dd_pct", // "dd_pct" | "inv_pct" | "max_drop"
    sortMode: "ain_asc",    // "ain_asc" | "cab_desc"
    patFilter: "all",       // "all" | "jack" | "tech" | "speed" | "stamina" | "Unsigned"
    chartIdx: null,
    normMode: true,
  };

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function lerpHex(hexA, hexB, t) {
    t = clamp(t, 0, 1);
    const pa = [parseInt(hexA.slice(1, 3), 16), parseInt(hexA.slice(3, 5), 16), parseInt(hexA.slice(5, 7), 16)];
    const pb = [parseInt(hexB.slice(1, 3), 16), parseInt(hexB.slice(3, 5), 16), parseInt(hexB.slice(5, 7), 16)];
    const r = Math.round(pa[0] + (pb[0] - pa[0]) * t);
    const g = Math.round(pa[1] + (pb[1] - pa[1]) * t);
    const b = Math.round(pa[2] + (pb[2] - pa[2]) * t);
    return `rgb(${r},${g},${b})`;
  }

  function heatColor(val, maxVal) {
    if (val <= 0) return "#f1f5f9";
    const t = clamp(val / maxVal, 0, 1);
    if (t < 0.35) return lerpHex("#fef3c7", "#fb923c", t / 0.35);
    if (t < 0.72) return lerpHex("#fb923c", "#dc2626", (t - 0.35) / 0.37);
    return lerpHex("#dc2626", "#881337", (t - 0.72) / 0.28);
  }

  function escHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function showAinTooltip(evt, html) {
    const tt = document.getElementById("tooltip");
    if (!tt) return;
    tt.innerHTML = html;
    tt.style.display = "block";
    moveAinTooltip(evt);
  }

  function moveAinTooltip(evt) {
    const tt = document.getElementById("tooltip");
    if (!tt || tt.style.display === "none") return;
    const x = Math.min(window.innerWidth - 330, evt.clientX + 14);
    const y = Math.min(window.innerHeight - 210, evt.clientY + 14);
    tt.style.left = `${x}px`;
    tt.style.top = `${y}px`;
  }

  function hideAinTooltip() {
    const tt = document.getElementById("tooltip");
    if (tt) tt.style.display = "none";
  }

  function getAinAlgo(id = AIN_STATE.algoId) {
    return AIN_STATE.data.algorithms.find(a => a.id === id) || AIN_STATE.data.algorithms[0];
  }

  function sortedAlgos() {
    const list = [...AIN_STATE.data.algorithms];
    if (AIN_STATE.sortMode === "ain_asc") {
      list.sort((a, b) => {
        const va = a.ain ?? 999, vb = b.ain ?? 999;
        if (va !== vb) return va - vb;
        return (b.max_rel_drop_pct || 0) - (a.max_rel_drop_pct || 0);
      });
    } else {
      list.sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
    }
    return list;
  }

  async function ensureCurves(algoId) {
    if (!algoId || algoId === "none") return null;
    if (AIN_STATE.curvesCache[algoId]) return AIN_STATE.curvesCache[algoId];
    const res = await fetch(`ain_curves/${encodeURIComponent(algoId)}.json`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const obj = await res.json();
    AIN_STATE.curvesCache[algoId] = obj;
    return obj;
  }

  function pickDefaultChartIdx(algo) {
    const allowed = new Set(filteredChartIndices());
    if (AIN_STATE.chartIdx !== null && allowed.has(AIN_STATE.chartIdx) && algo.dd_matrix[AIN_STATE.chartIdx]) {
      return AIN_STATE.chartIdx;
    }
    const tw = (algo.top_worst || []).find(w => allowed.has(w.idx));
    if (tw) return tw.idx;
    // Fallback: pick a mid-to-high ND chart inside current filter
    const candidates = [...allowed].filter(i => algo.dd_matrix[i]);
    if (!candidates.length) return 0;
    return candidates[Math.floor(candidates.length * 0.65)];
  }

  function filteredChartIndices() {
    const charts = AIN_STATE.data.charts;
    const out = [];
    for (let i = 0; i < charts.length; i++) {
      if (AIN_STATE.patFilter === "all" || charts[i].pattern === AIN_STATE.patFilter) {
        out.push(i);
      }
    }
    return out;
  }

  function colorbarHtml(leftLabel, rightLabel, gradCss) {
    return `<span>${leftLabel}</span><span class="cb-grad" style="background:${gradCss};width:150px"></span><span>${rightLabel}</span>`;
  }

  function renderMatrix() {
    const algos = sortedAlgos();
    const bins = AIN_STATE.data.bins;
    const nBins = bins.length;
    const metric = AIN_STATE.matrixMetric;

    const W = 1320;
    const PAD = { top: 32, right: 278, bottom: 46, left: 268 };
    const rowH = 28;
    const PW = W - PAD.left - PAD.right;
    const PH = algos.length * rowH;
    const H = PAD.top + PH + PAD.bottom;
    const cellW = PW / nBins;

    const scaleMax = metric === "dd_pct" ? 45 : (metric === "inv_pct" ? 25 : 22);
    const metricLabel = metric === "dd_pct"
      ? _t("处于回撤谱面占比", "Drawdown Chart Share")
      : (metric === "inv_pct" ? _t("步进倒吸占比", "Step Inversion Rate") : _t("槽内最大回撤", "Max Drawdown in Bin"));

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    // Top & bottom rate ticks every 0.10x
    for (let r = 1.0; r <= 2.001; r += 0.1) {
      const bFloat = (r - 1.0) / 0.02;
      const x = PAD.left + bFloat * cellW;
      parts.push(`<line x1="${x.toFixed(1)}" y1="${PAD.top}" x2="${x.toFixed(1)}" y2="${PAD.top + PH}" stroke="#e7e4dc" stroke-width="0.8"/>`);
      parts.push(`<text x="${x.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
    }
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("倍速槽（1.00倍速 → 2.00倍速，每格步长 0.02倍速）", "Rate Bins (1.00x → 2.00x, 0.02x step)")}</text>`);

    for (let rIdx = 0; rIdx < algos.length; rIdx++) {
      const a = algos[rIdx];
      const y = PAD.top + rIdx * rowH;
      const isSel = a.id === AIN_STATE.algoId;
      const arr = metric === "dd_pct" ? a.bin_dd_pct : (metric === "inv_pct" ? a.bin_inv_pct : a.bin_max_drop_pct);

      if (isSel) {
        parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" rx="4" fill="#1f2328" fill-opacity="0.06"/>`);
      }

      // Algo label left
      parts.push(
        `<text x="${PAD.left - 8}" y="${y + rowH * 0.68}" text-anchor="end" font-size="15" font-weight="${isSel ? "750" : "550"}" fill="${isSel ? "#111827" : "#374151"}" class="ain-row-hit" data-algo="${escHtml(a.id)}" style="cursor:pointer">${escHtml(a.name)}</text>`
      );

      for (let b = 0; b < nBins; b++) {
        const val = arr[b] || 0;
        const x = PAD.left + b * cellW;
        const fill = heatColor(val, scaleMax);
        parts.push(
          `<rect x="${(x + 0.4).toFixed(2)}" y="${(y + 1.4).toFixed(2)}" width="${Math.max(1, cellW - 0.8).toFixed(2)}" height="${rowH - 2.8}" rx="1.5" fill="${fill}" class="ain-mcell" data-algo="${escHtml(a.id)}" data-bin="${b}" style="cursor:pointer"/>`
        );
      }

      if (isSel) {
        parts.push(`<rect x="${PAD.left}" y="${y + 0.5}" width="${PW}" height="${rowH - 1}" fill="none" stroke="#1f2328" stroke-width="1.8" pointer-events="none"/>`);
      }

      // Right summary stats
      const ainTxt = a.ain !== null ? a.ain.toFixed(1) : "—";
      const invTxt = `${a.inverted_maps}/${a.total_maps}`;
      const maxTxt = a.max_rel_drop_pct > 0 ? `-${a.max_rel_drop_pct.toFixed(1)}%` : "0.0%";
      const statCol = a.inverted_maps === 0 ? "#15803d" : (a.max_rel_drop_pct >= 12 ? "#b91c1c" : "#4b5563");
      parts.push(
        `<text x="${PAD.left + PW + 10}" y="${y + rowH * 0.68}" font-size="14.5" font-weight="${isSel ? "700" : "500"}" fill="${statCol}" style="font-variant-numeric:tabular-nums;cursor:pointer" class="ain-row-hit" data-algo="${escHtml(a.id)}">AIN ${ainTxt} · ${invTxt} · max ${maxTxt}</text>`
      );
    }

    // Protocol rate cap vertical dashed reference lines (1.25x & 1.50x)
    for (const [capR, lbl] of [
      [1.25, _t("1.25倍速（Inhuman 上限）", "1.25x (Inhuman Cap)")],
      [1.50, _t("1.50倍速（Greek 上限）", "1.50x (Greek Cap)")],
    ]) {
      const cx = PAD.left + ((capR - 1.0) / 0.02) * cellW;
      parts.push(`<line x1="${cx.toFixed(1)}" y1="${PAD.top}" x2="${cx.toFixed(1)}" y2="${PAD.top + PH}" stroke="#334155" stroke-width="1.2" stroke-dasharray="4 3" pointer-events="none"/>`);
      parts.push(`<text x="${cx.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" font-weight="650" fill="#475569">${lbl}</text>`);
    }

    parts.push(`</svg>`);
    const wrap = document.getElementById("ain-chart-matrix");
    wrap.innerHTML = parts.join("");

    const curAlgo = getAinAlgo();
    document.getElementById("ain-matrix-badge").textContent = _t(
      `已选中 ${curAlgo.name} · AIN ${curAlgo.ain ?? "—"} · 倒吸 ${curAlgo.inverted_maps}/${curAlgo.total_maps} 张`,
      `Selected ${curAlgo.name} · AIN ${curAlgo.ain ?? "—"} · Inverted ${curAlgo.inverted_maps}/${curAlgo.total_maps}`
    );
    const ainSideStat = document.getElementById("side-stat-ain");
    if (ainSideStat) {
      ainSideStat.innerHTML = _t(
        `<div>已选：<strong>${escHtml(curAlgo.name)}</strong></div><div>AIN <strong>${curAlgo.ain ?? "—"}</strong> · 倒吸 <strong>${curAlgo.inverted_maps}/${curAlgo.total_maps}</strong> · 最大 <strong>-${curAlgo.max_rel_drop_pct.toFixed(1)}%</strong></div>`,
        `<div>Selected: <strong>${escHtml(curAlgo.name)}</strong></div><div>AIN <strong>${curAlgo.ain ?? "—"}</strong> · Inv. <strong>${curAlgo.inverted_maps}/${curAlgo.total_maps}</strong> · Max <strong>-${curAlgo.max_rel_drop_pct.toFixed(1)}%</strong></div>`
      );
    }
    document.getElementById("ain-cb-matrix").innerHTML = colorbarHtml(
      _t("0% 正常", "0% Monotonic"),
      `≥${scaleMax}% (${metricLabel})`,
      "linear-gradient(90deg, #f1f5f9 0%, #fef3c7 18%, #fb923c 48%, #dc2626 78%, #881337 100%)"
    );

    wrap.querySelectorAll(".ain-mcell").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const algo = getAinAlgo(el.dataset.algo);
        const b = parseInt(el.dataset.bin, 10);
        const [r0, r1] = bins[b];
        showAinTooltip(evt, `
          <div class="tt-name">${escHtml(algo.name)} · [${_rate(r0)}, ${_rate(r1)})</div>
          <div class="tt-sub">${_t(`AIN ${algo.ain ?? "—"} · CAB ${algo.total ?? "—"} · 共 ${algo.inverted_maps}/${algo.total_maps} 张倒吸`, `AIN ${algo.ain ?? "—"} · CAB ${algo.total ?? "—"} · ${algo.inverted_maps}/${algo.total_maps} inverted`)}</div>
          <div class="tt-row"><span>${_t("处于包络回撤谱面占比", "Charts in Envelope Drawdown")}</span><strong>${algo.bin_dd_pct[b].toFixed(1)}%</strong></div>
          <div class="tt-row"><span>${_t("本步负斜率倒吸占比", "Step Negative-Slope Rate")}</span><strong>${algo.bin_inv_pct[b].toFixed(1)}%</strong></div>
          <div class="tt-row"><span>${_t("槽内单张谱面最大回撤", "Max Single-Chart Drawdown")}</span><strong>${algo.bin_max_drop_pct[b].toFixed(2)}%</strong></div>
          <div class="tt-row"><span>${_t("槽内平均回撤深度", "Mean Drawdown Depth")}</span><strong>${algo.bin_mean_drop_pct[b].toFixed(3)}%</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveAinTooltip);
      el.addEventListener("mouseleave", hideAinTooltip);
      el.addEventListener("click", () => {
        selectAinAlgo(el.dataset.algo);
      });
    });

    wrap.querySelectorAll(".ain-row-hit").forEach(el => {
      el.addEventListener("click", () => selectAinAlgo(el.dataset.algo));
    });
  }

  function renderPhaseHeatmap() {
    const algo = getAinAlgo();
    const charts = AIN_STATE.data.charts;
    const bins = AIN_STATE.data.bins;
    const nBins = bins.length;
    const indices = filteredChartIndices();

    const W = 720;
    const PAD = { top: 30, right: 16, bottom: 44, left: 124 };
    const PW = W - PAD.left - PAD.right;
    const rowH = clamp(500 / Math.max(indices.length, 1), 2.7, 13);
    const PH = indices.length * rowH;
    const H = PAD.top + PH + PAD.bottom;
    const cellW = PW / nBins;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#f1f5f9" stroke="#d4d0c7" stroke-width="1"/>`);

    // Group spans for left pattern strip
    let gStart = 0;
    for (let k = 0; k <= indices.length; k++) {
      const curPat = k < indices.length ? charts[indices[k]].pattern : null;
      const prevPat = k > 0 ? charts[indices[k - 1]].pattern : null;
      if (k > 0 && curPat !== prevPat) {
        const y0 = PAD.top + gStart * rowH;
        const gh = (k - gStart) * rowH;
        const pm = AIN_PAT_META[prevPat] || AIN_PAT_META.Unsigned;
        parts.push(`<rect x="6" y="${y0 + 0.5}" width="5" height="${Math.max(1, gh - 1)}" rx="2" fill="${pm.color}"/>`);
        if (gh >= 14) {
          parts.push(`<text x="16" y="${y0 + gh / 2 + 5}" font-size="14.5" font-weight="650" fill="#374151">${pm.short} (${k - gStart})</text>`);
        }
        if (k < indices.length) {
          parts.push(`<line x1="${PAD.left}" y1="${(PAD.top + k * rowH).toFixed(1)}" x2="${PAD.left + PW}" y2="${(PAD.top + k * rowH).toFixed(1)}" stroke="#cbd5e1" stroke-width="0.9"/>`);
        }
        gStart = k;
      }
    }

    // Draw rows: masked out-of-rate-bound strip + highlighted drawdown cells
    const maxScale = Math.max(8, Math.min(20, algo.max_rel_drop_pct || 10));
    for (let pos = 0; pos < indices.length; pos++) {
      const cIdx = indices[pos];
      const ch = charts[cIdx];
      const ddArr = algo.dd_matrix[cIdx];
      const y = PAD.top + pos * rowH;

      if (!ddArr) {
        parts.push(`<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${rowH.toFixed(2)}" fill="#e2e8f0"/>`);
        continue;
      }

      // Count masked suffix bins (-1) to render a single grey rect for the capped suffix
      const firstMasked = ddArr.indexOf(-1);
      if (firstMasked >= 0) {
        const mx = PAD.left + firstMasked * cellW;
        parts.push(`<rect x="${mx.toFixed(2)}" y="${y.toFixed(2)}" width="${(PAD.left + PW - mx).toFixed(2)}" height="${rowH.toFixed(2)}" fill="#e5e7eb"/>`);
      }

      const invMap = algo.inv_steps[String(cIdx)] || {};
      for (let b = 0; b < nBins; b++) {
        const v = ddArr[b];
        if (v <= 0 && !invMap[String(b)]) continue;
        const ddPct = Math.max(0, v) / 100.0;
        const stepDrop = (invMap[String(b)] || 0) / 100.0;
        const col = heatColor(Math.max(ddPct, stepDrop), maxScale);
        parts.push(
          `<rect x="${(PAD.left + b * cellW).toFixed(2)}" y="${y.toFixed(2)}" width="${(cellW + 0.3).toFixed(2)}" height="${Math.max(1.5, rowH).toFixed(2)}" fill="${col}"/>`
        );
      }

      if (cIdx === AIN_STATE.chartIdx) {
        parts.push(`<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${Math.max(2, rowH).toFixed(2)}" fill="none" stroke="#111827" stroke-width="1.5"/>`);
      }
    }

    // X ticks & 1.50x vertical guide
    for (let r = 1.0; r <= 2.001; r += 0.2) {
      const bFloat = (r - 1.0) / 0.02;
      const x = PAD.left + bFloat * cellW;
      parts.push(`<line x1="${x.toFixed(1)}" y1="${PAD.top}" x2="${x.toFixed(1)}" y2="${PAD.top + PH}" stroke="#94a3b8" stroke-opacity="0.35" stroke-width="0.8"/>`);
      parts.push(`<text x="${x.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
    }
    const x150 = PAD.left + 25 * cellW;
    parts.push(`<line x1="${x150.toFixed(1)}" y1="${PAD.top}" x2="${x150.toFixed(1)}" y2="${PAD.top + PH}" stroke="#475569" stroke-width="1" stroke-dasharray="4 3"/>`);
    parts.push(`<text x="${x150.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" fill="#475569">${_t("1.50倍速（Greek 协议上限）", "1.50x (Greek Cap)")}</text>`);
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("倍速（1.00倍速 → 2.00倍速）", "Rate (1.00x → 2.00x)")}</text>`);

    // Invisible interactive overlay rows so every row is easy to hover/click
    for (let pos = 0; pos < indices.length; pos++) {
      const cIdx = indices[pos];
      const y = PAD.top + pos * rowH;
      parts.push(
        `<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${rowH.toFixed(2)}" fill="transparent" class="ain-prow" data-cidx="${cIdx}" style="cursor:pointer"/>`
      );
    }

    parts.push(`</svg>`);
    const wrap = document.getElementById("ain-chart-phase");
    wrap.innerHTML = parts.join("");

    document.getElementById("ain-phase-title").textContent = _t(`B. ${algo.name}：倍速 × 探针谱面 倒吸相图`, `B. ${algo.name}: Rate × Probe Charts Inversion Phase Map`);
    document.getElementById("ain-phase-badge").textContent = _t(`倒吸 ${algo.inverted_maps} / ${algo.total_maps} 张 · IF ${algo.inv_freq_pct.toFixed(2)}%`, `Inverted ${algo.inverted_maps} / ${algo.total_maps} · IF ${algo.inv_freq_pct.toFixed(2)}%`);
    document.getElementById("ain-cb-phase").innerHTML = colorbarHtml(
      _t("0% 回撤", "0% Drawdown"),
      _t(`≥${maxScale.toFixed(0)}% 回撤`, `≥${maxScale.toFixed(0)}% Drawdown`),
      "linear-gradient(90deg, #f1f5f9 0%, #fef3c7 18%, #fb923c 50%, #dc2626 80%, #881337 100%)"
    );

    wrap.querySelectorAll(".ain-prow").forEach(el => {
      el.addEventListener("mousemove", evt => {
        const cIdx = parseInt(el.dataset.cidx, 10);
        const ch = charts[cIdx];
        const ddArr = algo.dd_matrix[cIdx];
        const rect = el.getBoundingClientRect();
        const relX = clamp((evt.clientX - rect.left) / Math.max(rect.width, 1), 0, 0.9999);
        const b = Math.floor(relX * nBins);
        const [r0, r1] = bins[b];
        const ddVal = ddArr ? ddArr[b] : -1;
        const stepDrop = algo.inv_steps[String(cIdx)]?.[String(b)];
        const pm = AIN_PAT_META[ch.pattern] || AIN_PAT_META.Unsigned;
        const statusStr = !ddArr
          ? _t("该算法未评测该谱面", "Not evaluated by this model")
          : ddVal < 0
            ? _t(`超出协议上限（≤ ${_rate(ch.rate_max)}）`, `Beyond protocol cap (≤ ${_rate(ch.rate_max)})`)
            : `${(ddVal / 100).toFixed(2)}%${stepDrop ? _t(`（本步跌 -${(stepDrop / 100).toFixed(2)}%）`, ` (step drop -${(stepDrop / 100).toFixed(2)}%)`) : ""}`;
        showAinTooltip(evt, `
          <div class="tt-name">${escHtml(ch.name)}</div>
          <div class="tt-sub"><span style="color:${pm.color};font-weight:700">${pm.label}</span> · ND ${ch.expected.toFixed(1)} · ${_t("上限", "Cap")} ${_rate(ch.rate_max)}</div>
          <div class="tt-row"><span>${_t("当前倍速槽", "Rate Bin")}</span><strong>[${_rate(r0)}, ${_rate(r1)})</strong></div>
          <div class="tt-row"><span>${_t("峰谷回撤深度", "Peak-to-Trough Drawdown")}</span><strong>${statusStr}</strong></div>
        `);
      });
      el.addEventListener("mouseleave", hideAinTooltip);
      el.addEventListener("click", () => {
        AIN_STATE.chartIdx = parseInt(el.dataset.cidx, 10);
        renderPhaseHeatmap();
        renderCurveChart();
      });
    });
  }

  function renderWorstChips() {
    const algo = getAinAlgo();
    const allowed = new Set(filteredChartIndices());
    const box = document.getElementById("ain-worst-chips");
    let items = (algo.top_worst || []).filter(w => allowed.has(w.idx)).slice(0, 6);

    if (!items.length) {
      // Algorithm has 0 inversions in current filter: provide 4 sample charts across ND span
      const cand = [...allowed].filter(i => algo.dd_matrix[i]);
      const picks = [0, 0.35, 0.7, 0.92].map(q => cand[Math.min(cand.length - 1, Math.floor(cand.length * q))]).filter(v => v !== undefined);
      const uniq = [...new Set(picks)];
      box.innerHTML = `<span style="font-size:14.5px;color:#15803d;font-weight:650;align-self:center">${_t("当前键型 0 倒吸 · 抽样查看：", "0 inversions in filter · Samples: ")}</span>` +
        uniq.map(i => {
          const ch = AIN_STATE.data.charts[i];
          return `<button class="ain-chip ${i === AIN_STATE.chartIdx ? "active" : ""}" data-cidx="${i}">${escHtml(ch.name.slice(0, 22))} · ND ${ch.expected.toFixed(1)}</button>`;
        }).join("");
    } else {
      box.innerHTML = `<span style="font-size:14.5px;color:var(--muted);font-weight:600;align-self:center">${_t("倒吸最严重：", "Worst inversions: ")}</span>` +
        items.map(w => `
          <button class="ain-chip ${w.idx === AIN_STATE.chartIdx ? "active" : ""}" data-cidx="${w.idx}">
            <span>${escHtml(w.name.length > 20 ? w.name.slice(0, 20) + "…" : w.name)}</span>
            <span class="drop-tag">-${w.max_drop_pct.toFixed(1)}%</span>
          </button>
        `).join("");
    }

    box.querySelectorAll(".ain-chip").forEach(btn => {
      btn.addEventListener("click", () => {
        AIN_STATE.chartIdx = parseInt(btn.dataset.cidx, 10);
        renderPhaseHeatmap();
        renderCurveChart();
      });
    });
  }

  async function renderCurveChart() {
    renderWorstChips();
    const algo = getAinAlgo();
    const refAlgo = AIN_STATE.refAlgoId !== "none" && AIN_STATE.refAlgoId !== algo.id ? getAinAlgo(AIN_STATE.refAlgoId) : null;
    const cIdx = AIN_STATE.chartIdx;
    const ch = AIN_STATE.data.charts[cIdx];

    const wrap = document.getElementById("ain-chart-curve");
    const detailBox = document.getElementById("ain-curve-detail");

    let mainCurves, refCurves = null;
    try {
      mainCurves = await ensureCurves(algo.id);
      if (refAlgo) refCurves = await ensureCurves(refAlgo.id);
    } catch (err) {
      wrap.innerHTML = `<div style="padding:24px;color:#b91c1c">${_t("加载倍速曲线失败：", "Failed to load rate curve: ")}${escHtml(err.message)}</div>`;
      return;
    }

    const entry = mainCurves[String(cIdx)];
    if (!entry) {
      wrap.innerHTML = `<div style="padding:24px;color:var(--muted)">${escHtml(algo.name)} ${_t("未收录该谱面的倍速曲线。", "has no rate curve for this chart.")}</div>`;
      detailBox.innerHTML = "";
      return;
    }

    const refEntry = refCurves ? refCurves[String(cIdx)] : null;
    // Check whether normalization to D(1.00x) is mathematically clean (> 0.25)
    const idx10 = entry.eval_r.findIndex(r => Math.abs(r - 1.0) < 0.02);
    const baseMain = entry.eval_d[idx10 >= 0 ? idx10 : 0];
    const canNorm = AIN_STATE.normMode && baseMain > 0.25;

    const toYMain = v => canNorm ? (v / baseMain) : v;
    let baseRef = 1.0;
    let canRefNorm = false;
    if (refEntry) {
      const rIdx10 = refEntry.eval_r.findIndex(r => Math.abs(r - 1.0) < 0.02);
      baseRef = refEntry.eval_d[rIdx10 >= 0 ? rIdx10 : 0];
      canRefNorm = canNorm && baseRef > 0.25;
    }
    const toYRef = v => canRefNorm ? (v / baseRef) : v;

    // Gather x & y bounds across full curve (including 0.90/0.95) and eval curve + running max + optional ref
    const allX = entry.full.map(p => p[0]);
    const allY = [
      ...entry.full.map(p => toYMain(p[1])),
      ...entry.run_max.map(m => toYMain(m)),
    ];
    if (refEntry && (!AIN_STATE.normMode || canRefNorm)) {
      allX.push(...refEntry.full.map(p => p[0]));
      allY.push(...refEntry.full.map(p => toYRef(p[1])));
    }

    const xMin = Math.min(0.90, ...allX);
    const xMax = Math.max(ch.rate_max, ...allX, 1.50);
    let yMin = Math.min(...allY);
    let yMax = Math.max(...allY);
    const ySpan = Math.max(yMax - yMin, 0.2);
    yMin -= ySpan * 0.08;
    yMax += ySpan * 0.10;

    const W = 640, H = 382;
    const PAD = { top: 30, right: 20, bottom: 52, left: 72 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;
    const sx = r => PAD.left + ((r - xMin) / (xMax - xMin)) * PW;
    const sy = y => PAD.top + PH - ((y - yMin) / (yMax - yMin)) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    // Grid lines
    for (let r = Math.ceil(xMin * 10) / 10; r <= xMax + 1e-6; r += 0.1) {
      const px = sx(r);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
      if (Math.round(r * 10) % 2 === 0 || Math.abs(r - 1.0) < 0.01) {
        parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
      }
    }
    for (let k = 0; k <= 5; k++) {
      const yv = yMin + (k / 5) * (yMax - yMin);
      const py = sy(yv);
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${canNorm ? yv.toFixed(2) + "x" : yv.toFixed(1)}</text>`);
    }

    // 1.00x baseline vertical guide (label above top border to avoid curve/legend overlap)
    const x10 = sx(1.0);
    parts.push(`<line x1="${x10.toFixed(1)}" y1="${PAD.top}" x2="${x10.toFixed(1)}" y2="${PAD.top + PH}" stroke="#94a3b8" stroke-width="1.1" stroke-dasharray="4 3"/>`);
    parts.push(`<text x="${x10.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" font-weight="600" fill="#64748b">${_t("1.00倍速起评线", "1.00x Start")}</text>`);

    // Red shaded IDA area between running_max and eval_d
    if (entry.eval_r.length >= 2) {
      const topPts = entry.eval_r.map((r, i) => `${sx(r).toFixed(1)},${sy(toYMain(entry.run_max[i])).toFixed(1)}`);
      const botPts = [...entry.eval_r].reverse().map((r, i) => {
        const revI = entry.eval_r.length - 1 - i;
        return `${sx(r).toFixed(1)},${sy(toYMain(entry.eval_d[revI])).toFixed(1)}`;
      });
      parts.push(`<polygon points="${topPts.concat(botPts).join(" ")}" fill="#dc2626" fill-opacity="0.22"/>`);

      // Running peak envelope M(r)
      parts.push(`<polyline points="${topPts.join(" ")}" fill="none" stroke="#64748b" stroke-width="1.3" stroke-dasharray="4 3"/>`);
    }

    // Optional reference comparison curve (only drawn if compatible or normalized)
    if (refEntry && (!AIN_STATE.normMode || canRefNorm)) {
      const refPts = refEntry.full.map(p => `${sx(p[0]).toFixed(1)},${sy(toYRef(p[1])).toFixed(1)}`).join(" ");
      parts.push(`<polyline points="${refPts}" fill="none" stroke="#2563eb" stroke-width="2" stroke-dasharray="6 3" stroke-opacity="0.85"/>`);
    }

    // Sub-1.0x reference segment + full evaluated curve
    const fullPts = entry.full.map(p => `${sx(p[0]).toFixed(1)},${sy(toYMain(p[1])).toFixed(1)}`).join(" ");
    parts.push(`<polyline points="${fullPts}" fill="none" stroke="#1f2328" stroke-width="2.3"/>`);

    // Plot dots, highlighting step-inversion target nodes in bright red
    const invTargetSet = new Set((entry.inv_step_idx || []).map(i => i + 1));
    for (let i = 0; i < entry.eval_r.length; i++) {
      const r = entry.eval_r[i];
      const d = entry.eval_d[i];
      const m = entry.run_max[i];
      const px = sx(r), py = sy(toYMain(d));
      const isInv = invTargetSet.has(i);
      const ddPct = m > 0.01 ? ((m - d) / Math.max(m, 1.0)) * 100 : 0;
      parts.push(
        `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${isInv ? 4.4 : 2.6}" fill="${isInv ? "#dc2626" : "#1f2328"}" stroke="#ffffff" stroke-width="1.1" class="ain-cnode" data-r="${r}" data-d="${d}" data-m="${m}" data-dd="${ddPct.toFixed(2)}"/>`
      );
    }

    // Stacked top-left legend (width/name-length safe)
    const legRows = [
      { label: algo.name, color: "#1f2328", dash: "", w: 2.3 },
      { label: _t("单调峰值包络 M(r)", "Monotonic Peak M(r)"), color: "#64748b", dash: "4 3", w: 1.4 },
    ];
    if (refEntry && (!AIN_STATE.normMode || canRefNorm)) {
      legRows.push({ label: `${_t("对比：", "Ref: ")}${refAlgo.name}`, color: "#2563eb", dash: "5 3", w: 2.0 });
    }
    const legX = PAD.left + 10;
    const legY0 = PAD.top + 8;
    const boxW = Math.min(340, Math.max(...legRows.map(r => r.label.length * 10.2 + 50)));
    const boxH = legRows.length * 22 + 12;
    parts.push(`<rect x="${legX}" y="${legY0}" width="${boxW.toFixed(0)}" height="${boxH}" rx="6" fill="#ffffff" fill-opacity="0.88" stroke="#e5e7eb" stroke-width="0.8" pointer-events="none"/>`);
    legRows.forEach((lr, idx) => {
      const ly = legY0 + 17 + idx * 22;
      parts.push(`<line x1="${legX + 8}" y1="${ly - 3}" x2="${legX + 24}" y2="${ly - 3}" stroke="${lr.color}" stroke-width="${lr.w}" ${lr.dash ? `stroke-dasharray="${lr.dash}"` : ""} pointer-events="none"/>`);
      parts.push(`<text x="${legX + 29}" y="${ly}" font-size="14.5" fill="${lr.color === "#64748b" ? "#475569" : lr.color}" font-weight="650" pointer-events="none">${escHtml(lr.label)}</text>`);
    });

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="16" font-weight="600" fill="#4b5563">${_t(`倍速（${_rate(xMin)} ~ ${_rate(xMax)}）`, `Rate (${_rate(xMin)} – ${_rate(xMax)})`)}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="16" font-weight="600" fill="#4b5563">${canNorm ? _t("相对 1.00倍速难度倍率 D(r)/D(1.0)", "Normalized Ratio D(r)/D(1.0x)") : _t("原始算法读数 D(r)", "Raw Rating D(r)")}</text>`);
    parts.push(`</svg>`);

    wrap.innerHTML = parts.join("");
    document.getElementById("ain-curve-title").textContent = `C. ${ch.name}`;
    const cBadge = document.getElementById("ain-curve-badge");
    if (cBadge) cBadge.textContent = canNorm ? _t("相对 1.0倍速倍率", "Relative to 1.0x") : _t("原始读数", "Raw Scale");

    wrap.querySelectorAll(".ain-cnode").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const r = parseFloat(el.dataset.r), d = parseFloat(el.dataset.d), m = parseFloat(el.dataset.m), dd = el.dataset.dd;
        showAinTooltip(evt, `
          <div class="tt-name">${escHtml(algo.name)} @ ${_rate(r)}</div>
          <div class="tt-row"><span>${_t("实测读数 D(r)", "Observed D(r)")}</span><strong>${d.toFixed(3)}</strong></div>
          <div class="tt-row"><span>${_t("当前峰值包络 M(r)", "Running Peak M(r)")}</span><strong>${m.toFixed(3)}</strong></div>
          <div class="tt-row"><span>${_t("相对峰谷回撤", "Peak Drawdown")}</span><strong>${dd}%</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveAinTooltip);
      el.addEventListener("mouseleave", hideAinTooltip);
    });

    const pm = AIN_PAT_META[ch.pattern] || AIN_PAT_META.Unsigned;
    const structStr = ch.span !== null
      ? _t(`span ${ch.span.toFixed(3)} · 熵 H ${ch.entropy.toFixed(3)} bit · 相对密度 ${ch.rel_density.toFixed(3)}x`, `span ${ch.span.toFixed(3)} · H ${ch.entropy.toFixed(3)} bit · rel. density ${ch.rel_density.toFixed(3)}x`)
      : _t(`非 RC 主池探针 (ND ${ch.expected.toFixed(1)})`, `Non-RC probe (ND ${ch.expected.toFixed(1)})`);

    detailBox.innerHTML = `
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;align-items:center">
        <div><strong style="color:${pm.color}">${pm.label}</strong> · ${escHtml(ch.sub_pattern)} · ${_t("真值 ND", "Truth ND")} <strong>${ch.expected.toFixed(1)}</strong> · ${_t("协议上限", "Cap")} <strong>${_rate(ch.rate_max)}</strong></div>
        <div style="font-size:14.5px;color:var(--muted)">${structStr}</div>
      </div>
      <div class="detail-grid" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:8px">
        <div class="detail-kv"><span>${_t("最大回撤：", "Max Drawdown: ")}</span><strong style="color:${entry.max_dd_pct > 0 ? "#dc2626" : "#15803d"}">-${entry.max_dd_pct.toFixed(2)}%</strong></div>
        <div class="detail-kv"><span>${_t("AUC 缺口：", "IDA Gap: ")}</span><strong>${entry.auc_pct.toFixed(3)}%</strong></div>
        <div class="detail-kv"><span>${_t("倒吸步数：", "Inv. Steps: ")}</span><strong>${_t(`${entry.inv_step_idx.length} 步`, `${entry.inv_step_idx.length}`)}</strong></div>
      </div>
    `;
  }

  function selectAinAlgo(algoId) {
    AIN_STATE.algoId = algoId;
    const sel = document.getElementById("ain-algo-select");
    if (sel) sel.value = algoId;
    if (window.CAB_PICKER && window.CAB_PICKER.getSlug() !== algoId) {
      window.CAB_PICKER.selectAlgo(algoId, false);
    }
    AIN_STATE.chartIdx = pickDefaultChartIdx(getAinAlgo());
    renderMatrix();
    renderPhaseHeatmap();
    renderCurveChart();
  }

  function initAinUI(data) {
    AIN_STATE.data = data;
    AIN_STATE.loaded = true;
    if (window.CAB_PICKER) {
      window.CAB_PICKER.registerExtra("ain", data.algorithms);
      const picked = window.CAB_PICKER.getSlug();
      if (data.algorithms.some(a => a.id === picked)) AIN_STATE.algoId = picked;
    }
    if (!data.algorithms.some(a => a.id === AIN_STATE.algoId)) {
      AIN_STATE.algoId = sortedAlgos()[0]?.id || data.algorithms[0].id;
    }

    const sel = document.getElementById("ain-algo-select");
    const refSel = document.getElementById("ain-ref-select");
    sel.innerHTML = "";
    refSel.innerHTML = `<option value="none">${_t("不叠加对比算法", "No reference overlay")}</option>`;

    for (const a of sortedAlgos()) {
      const o1 = document.createElement("option");
      o1.value = a.id;
      o1.textContent = _t(`${a.name}（AIN ${a.ain?.toFixed(1) ?? "—"} / 倒吸 ${a.inverted_maps} 张）`, `${a.name} (AIN ${a.ain?.toFixed(1) ?? "—"} / ${a.inverted_maps} inv.)`);
      sel.appendChild(o1);

      const o2 = document.createElement("option");
      o2.value = a.id;
      o2.textContent = `${a.name} (AIN ${a.ain?.toFixed(1) ?? "—"})`;
      refSel.appendChild(o2);
    }
    sel.value = AIN_STATE.algoId;
    refSel.value = data.algorithms.some(a => a.id === AIN_STATE.refAlgoId) ? AIN_STATE.refAlgoId : "none";

    sel.addEventListener("change", () => selectAinAlgo(sel.value));
    refSel.addEventListener("change", () => {
      AIN_STATE.refAlgoId = refSel.value;
      renderCurveChart();
    });
    document.getElementById("ain-matrix-metric").addEventListener("change", e => {
      AIN_STATE.matrixMetric = e.target.value;
      renderMatrix();
    });
    document.getElementById("ain-sort-select").addEventListener("change", e => {
      AIN_STATE.sortMode = e.target.value;
      renderMatrix();
    });

    const normBtn = document.getElementById("ain-norm-btn");
    normBtn.addEventListener("click", () => {
      AIN_STATE.normMode = !AIN_STATE.normMode;
      normBtn.classList.toggle("active", AIN_STATE.normMode);
      renderCurveChart();
    });

    // Pattern filter buttons
    const patBox = document.getElementById("ain-pattern-filter");
    const counts = { all: data.charts.length };
    for (const c of data.charts) counts[c.pattern] = (counts[c.pattern] || 0) + 1;
    const patKeys = ["all", "jack", "tech", "speed", "stamina", "Unsigned"];
    function refreshAinPatButtons() {
      patBox.querySelectorAll(".pat-btn").forEach(b => {
        const pk = b.dataset.pat;
        const meta = AIN_PAT_META[pk];
        const lbl = pk === "all" ? _t("全部", "All") : meta.short;
        b.innerHTML = `${meta ? `<span class="pat-dot" style="background:${meta.color}"></span>` : ""}${lbl} (${counts[pk]})`;
      });
    }
    for (const pk of patKeys) {
      if (!counts[pk]) continue;
      const btn = document.createElement("button");
      btn.className = "pat-btn" + (pk === AIN_STATE.patFilter ? "" : " off");
      const meta = AIN_PAT_META[pk];
      const lbl = pk === "all" ? _t("全部", "All") : meta.short;
      btn.innerHTML = `${meta ? `<span class="pat-dot" style="background:${meta.color}"></span>` : ""}${lbl} (${counts[pk]})`;
      btn.dataset.pat = pk;
      btn.addEventListener("click", () => {
        AIN_STATE.patFilter = pk;
        patBox.querySelectorAll(".pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== pk));
        AIN_STATE.chartIdx = pickDefaultChartIdx(getAinAlgo());
        renderPhaseHeatmap();
        renderCurveChart();
      });
      patBox.appendChild(btn);
    }

    AIN_STATE.chartIdx = pickDefaultChartIdx(getAinAlgo());
    renderMatrix();
    renderPhaseHeatmap();
    renderCurveChart();

    window.addEventListener("cab:lang-change", () => {
      if (!AIN_STATE.loaded) return;
      const noneOpt = refSel.querySelector('option[value="none"]');
      if (noneOpt) noneOpt.textContent = _t("不叠加对比算法", "No reference overlay");
      refreshAinPatButtons();
      renderMatrix();
      renderPhaseHeatmap();
      renderCurveChart();
    });

    window.addEventListener("ain-reset", () => {
      AIN_STATE.patFilter = "all";
      AIN_STATE.matrixMetric = "dd_pct";
      AIN_STATE.sortMode = "ain_asc";
      AIN_STATE.normMode = true;
      AIN_STATE.refAlgoId = data.algorithms.some(a => a.id === "arily") ? "arily" : "none";
      document.getElementById("ain-matrix-metric").value = AIN_STATE.matrixMetric;
      document.getElementById("ain-sort-select").value = AIN_STATE.sortMode;
      document.getElementById("ain-ref-select").value = AIN_STATE.refAlgoId;
      document.getElementById("ain-norm-btn").classList.add("active");
      patBox.querySelectorAll(".pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== "all"));
      AIN_STATE.chartIdx = pickDefaultChartIdx(getAinAlgo());
      renderMatrix();
      renderPhaseHeatmap();
      renderCurveChart();
    });
  }

  const ALL_TABS = ["leaderboard", "acc", "ain", "asln", "ct", "sp", "aj", "stress"];

  async function activateTab(tabName) {
    if (tabName === "landscape") tabName = "acc";
    if (tabName === "home") tabName = "leaderboard";
    if (!ALL_TABS.includes(tabName)) tabName = "leaderboard";
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tabName));
    for (const t of ALL_TABS) {
      const p = document.getElementById(`panel-${t}`);
      const s = document.getElementById(`sidebar-${t}`);
      if (p) p.style.display = t === tabName ? "" : "none";
      if (s) s.style.display = t === tabName ? "" : "none";
    }
    hideAinTooltip();
    if (history.replaceState) {
      history.replaceState(null, "", `#${tabName}`);
    }
    window.dispatchEvent(new CustomEvent("tab-activated", { detail: { tab: tabName } }));

    if (tabName === "ain" && !AIN_STATE.loaded && !AIN_STATE.loading) {
      AIN_STATE.loading = true;
      try {
        const res = await fetch("ain_data.json?v=20261218a");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const d = await res.json();
        initAinUI(d);
      } catch (err) {
        const banner = document.getElementById("error-banner");
        banner.style.display = "block";
        banner.textContent = _t(`无法加载 ain_data.json（${err.message}）`, `Failed to load ain_data.json (${err.message})`);
      } finally {
        AIN_STATE.loading = false;
      }
    }
  }

  function bootAinTabs() {
    document.querySelectorAll(".tab-btn").forEach(btn => {
      btn.addEventListener("click", () => activateTab(btn.dataset.tab));
    });
    window.addEventListener("scroll", hideAinTooltip, { passive: true });
    const rawHash = window.location.hash.replace(/^#/, "");
    const hash = rawHash === "landscape" ? "acc" : (rawHash === "home" ? "leaderboard" : rawHash);
    if (ALL_TABS.includes(hash) && hash !== "leaderboard") {
      activateTab(hash);
    } else {
      activateTab("leaderboard");
    }
  }

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", bootAinTabs);
  } else {
    bootAinTabs();
  }
})();
