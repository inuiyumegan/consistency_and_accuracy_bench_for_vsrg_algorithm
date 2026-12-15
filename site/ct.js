(() => {
  const _t = (zh, en) => window.CAB_I18N ? window.CAB_I18N.t(zh, en) : zh;
  const _rate = (v, d = 2) => window.CAB_I18N ? window.CAB_I18N.fmtRate(v, d) : `${Number(v).toFixed(d)}倍速`;

  const PAT_META = {
    jack:     { label: "Jack",     short: "Jack",     color: "#c84b31" },
    tech:     { label: "Tech",     short: "Tech",     color: "#2563eb" },
    speed:    { label: "Speed",    short: "Speed",    color: "#d97706" },
    stamina:  { label: "Stamina",  short: "Stamina",  color: "#16a34a" },
    Unsigned: { label: "Unsigned", short: "Unsigned", color: "#64748b" },
  };

  const CT_STATE = {
    loaded: false,
    loading: false,
    ctData: null,
    charts: null,
    bins: null,
    curvesCache: {},
    stepsCache: {},
    algoId: "mixed",
    sortMode: "ct_asc",       // "ct_asc" | "rough_desc" | "cab_desc"
    matrixMetric: "mean_imp", // "mean_imp" | "cliff_pct" | "max_imp"
    patFilter: "all",
    chartIdx: null,
    normMode: true,
  };

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function lerpHex(hexA, hexB, t) {
    t = clamp(t, 0, 1);
    const a = [parseInt(hexA.slice(1,3),16), parseInt(hexA.slice(3,5),16), parseInt(hexA.slice(5,7),16)];
    const b = [parseInt(hexB.slice(1,3),16), parseInt(hexB.slice(3,5),16), parseInt(hexB.slice(5,7),16)];
    return `rgb(${Math.round(a[0]+(b[0]-a[0])*t)},${Math.round(a[1]+(b[1]-a[1])*t)},${Math.round(a[2]+(b[2]-a[2])*t)})`;
  }

  function ctHeatColor(val, maxVal) {
    if (val <= 0) return "#f1f5f9";
    const t = clamp(val / maxVal, 0, 1);
    if (t < 0.35) return lerpHex("#dbeafe", "#3b82f6", t / 0.35);
    if (t < 0.70) return lerpHex("#3b82f6", "#dc2626", (t - 0.35) / 0.35);
    return lerpHex("#dc2626", "#7f1d1d", (t - 0.70) / 0.30);
  }

  function scoreColor(score) {
    if (score === null || score === undefined) return "#9ca3af";
    if (score < 60) return lerpHex("#dc2626", "#f59e0b", clamp(score / 60, 0, 1));
    return lerpHex("#f59e0b", "#16a34a", clamp((score - 60) / 40, 0, 1));
  }

  function esc(s) {
    return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
  }

  function showTip(evt, html) {
    const tt = document.getElementById("tooltip");
    if (!tt) return;
    tt.innerHTML = html;
    tt.style.display = "block";
    moveTip(evt);
  }
  function moveTip(evt) {
    const tt = document.getElementById("tooltip");
    if (!tt || tt.style.display === "none") return;
    tt.style.left = `${Math.min(window.innerWidth - 330, evt.clientX + 14)}px`;
    tt.style.top = `${Math.min(window.innerHeight - 210, evt.clientY + 14)}px`;
  }
  function hideTip() {
    const tt = document.getElementById("tooltip");
    if (tt) tt.style.display = "none";
  }

  function getAlgo(id = CT_STATE.algoId) {
    return CT_STATE.ctData.algorithms.find(a => a.id === id) || CT_STATE.ctData.algorithms[0];
  }

  function sortedAlgos() {
    const list = [...CT_STATE.ctData.algorithms];
    if (CT_STATE.sortMode === "ct_asc") {
      list.sort((a, b) => {
        if (a.ct_score !== b.ct_score) return a.ct_score - b.ct_score;
        return b.mean_roughness - a.mean_roughness;
      });
    } else if (CT_STATE.sortMode === "rough_desc") {
      list.sort((a, b) => b.mean_roughness - a.mean_roughness);
    } else {
      list.sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
    }
    return list;
  }

  function filteredChartIndices() {
    const out = [];
    for (let i = 0; i < CT_STATE.charts.length; i++) {
      if (CT_STATE.patFilter === "all" || CT_STATE.charts[i].pattern === CT_STATE.patFilter) out.push(i);
    }
    return out;
  }

  function pickDefaultChartIdx(algo) {
    const allowed = new Set(filteredChartIndices());
    if (CT_STATE.chartIdx !== null && allowed.has(CT_STATE.chartIdx) && algo.imp_matrix[CT_STATE.chartIdx]) {
      return CT_STATE.chartIdx;
    }
    const tc = (algo.top_cliffs || []).find(c => allowed.has(c.idx));
    if (tc) return tc.idx;
    const tr = (algo.top_rough || []).find(c => allowed.has(c.idx));
    if (tr) return tr.idx;
    const cand = [...allowed].filter(i => algo.imp_matrix[i]);
    return cand.length ? cand[Math.floor(cand.length * 0.5)] : 0;
  }

  async function ensureCurveAndSteps(algoId) {
    if (!CT_STATE.curvesCache[algoId]) {
      const r1 = await fetch(`ain_curves/${encodeURIComponent(algoId)}.json`);
      if (!r1.ok) throw new Error(`HTTP ${r1.status}`);
      CT_STATE.curvesCache[algoId] = await r1.json();
    }
    if (!CT_STATE.stepsCache[algoId]) {
      const r2 = await fetch(`ct_steps/${encodeURIComponent(algoId)}.json`);
      if (!r2.ok) throw new Error(`HTTP ${r2.status}`);
      CT_STATE.stepsCache[algoId] = await r2.json();
    }
    return { curves: CT_STATE.curvesCache[algoId], steps: CT_STATE.stepsCache[algoId] };
  }

  function colorbarHtml(leftLabel, rightLabel, gradCss) {
    return `<span>${leftLabel}</span><span class="cb-grad" style="background:${gradCss};width:150px"></span><span>${rightLabel}</span>`;
  }

  function renderMatrix() {
    const algos = sortedAlgos();
    const bins = CT_STATE.bins;
    const nBins = bins.length;
    const metric = CT_STATE.matrixMetric;

    const W = 1280;
    const rowH = 29;
    const PAD = { top: 32, right: 345, bottom: 48, left: 268 };
    const PW = W - PAD.left - PAD.right;
    const PH = algos.length * rowH;
    const H = PAD.top + PH + PAD.bottom;
    const cellW = PW / nBins;

    const scaleMax = metric === "mean_imp" ? 1.5 : (metric === "cliff_pct" ? 12 : 12);
    const metricLbl = metric === "mean_imp"
      ? _t("平均脉冲", "Mean Impulse")
      : (metric === "cliff_pct" ? _t("断崖占比 %", "Cliff Rate %") : _t("最大脉冲", "Max Impulse"));

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    for (let r = 1.0; r <= 2.001; r += 0.1) {
      const x = PAD.left + ((r - 1.0) / 0.02) * cellW;
      parts.push(`<line x1="${x.toFixed(1)}" y1="${PAD.top}" x2="${x.toFixed(1)}" y2="${PAD.top + PH}" stroke="#e7e4dc" stroke-width="0.8"/>`);
      parts.push(`<text x="${x.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
    }
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("倍速槽（1.00倍速 → 2.00倍速，每格步长 0.02倍速）", "Rate Bins (1.00x → 2.00x, 0.02x step)")}</text>`);

    // Right column headers
    const rghX = PAD.left + PW + 16;
    const clfX = rghX + 124;
    const ctX = W - 10;
    parts.push(`<text x="${rghX}" y="${PAD.top - 9}" font-size="14.5" font-weight="700" fill="#475569">${_t("斜率波动", "Roughness")}</text>`);
    parts.push(`<text x="${clfX + 40}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" font-weight="700" fill="#475569">${_t("断崖", "Cliffs")}</text>`);
    parts.push(`<text x="${ctX}" y="${PAD.top - 9}" text-anchor="end" font-size="14.5" font-weight="700" fill="#475569">${_t("CT 分", "CT")}</text>`);

    algos.forEach((a, rIdx) => {
      const y = PAD.top + rIdx * rowH;
      const yc = y + rowH / 2;
      const isSel = a.id === CT_STATE.algoId;
      const arr = metric === "mean_imp" ? a.bin_mean_imp : (metric === "cliff_pct" ? a.bin_cliff_pct : a.bin_max_imp);

      if (isSel) {
        parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" rx="4" fill="#1f2328" fill-opacity="0.06"/>`);
      }

      parts.push(`<text x="${PAD.left - 8}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="${isSel ? 750 : 550}" fill="${isSel ? "#111827" : "#374151"}" class="ct-row-hit" data-algo="${esc(a.id)}" style="cursor:pointer">${esc(a.name)}</text>`);

      for (let b = 0; b < nBins; b++) {
        const val = arr[b] || 0;
        const x = PAD.left + b * cellW;
        parts.push(`<rect x="${(x + 0.4).toFixed(2)}" y="${(y + 1.4).toFixed(2)}" width="${Math.max(1, cellW - 0.8).toFixed(2)}" height="${rowH - 2.8}" rx="1.5" fill="${ctHeatColor(val, scaleMax)}" class="ct-mcell" data-algo="${esc(a.id)}" data-bin="${b}" style="cursor:pointer"/>`);
      }

      if (isSel) {
        parts.push(`<rect x="${PAD.left}" y="${y + 0.5}" width="${PW}" height="${rowH - 1}" fill="none" stroke="#1f2328" stroke-width="1.8" pointer-events="none"/>`);
      }

      // Roughness bar
      const rW = 58;
      const rFill = clamp(a.mean_roughness / 0.95, 0, 1) * rW;
      parts.push(`<rect x="${rghX}" y="${yc - 6}" width="${rW}" height="12" rx="2.5" fill="#f1f5f9"/>`);
      parts.push(`<rect x="${rghX}" y="${yc - 6}" width="${Math.max(1.5, rFill).toFixed(1)}" height="12" rx="2.5" fill="${ctHeatColor(a.mean_roughness, 0.85)}"/>`);
      parts.push(`<text x="${rghX + rW + 6}" y="${yc + 5}" font-size="14" fill="#475569" style="font-variant-numeric:tabular-nums">${a.mean_roughness.toFixed(2)}</text>`);

      // Cliff count badge
      if (a.cliff_count > 0) {
        parts.push(`<rect x="${clfX}" y="${yc - 10}" width="80" height="20" rx="10" fill="#faf5ff" stroke="#d8b4fe" stroke-width="0.9"/>`);
        parts.push(`<text x="${clfX + 40}" y="${yc + 5}" text-anchor="middle" font-size="14" font-weight="700" fill="#7e22ce">${_t(`${a.cliff_count} 次`, `${a.cliff_count}`)}</text>`);
      } else {
        parts.push(`<text x="${clfX + 40}" y="${yc + 5}" text-anchor="middle" font-size="14.5" font-weight="600" fill="#15803d">0</text>`);
      }

      parts.push(`<text x="${ctX}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="750" fill="${scoreColor(a.ct_score)}" class="ct-row-hit" data-algo="${esc(a.id)}" style="cursor:pointer">${a.ct_score.toFixed(1)}</text>`);
    });

    for (const [capR, lbl] of [
      [1.25, _rate(1.25)],
      [1.50, _t("1.50倍速（Greek 上限）", "1.50x (Greek Cap)")],
    ]) {
      const cx = PAD.left + ((capR - 1.0) / 0.02) * cellW;
      parts.push(`<line x1="${cx.toFixed(1)}" y1="${PAD.top}" x2="${cx.toFixed(1)}" y2="${PAD.top + PH}" stroke="#334155" stroke-width="1.1" stroke-dasharray="4 3" pointer-events="none"/>`);
      parts.push(`<text x="${cx.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14" font-weight="650" fill="#475569">${lbl}</text>`);
    }

    parts.push(`</svg>`);
    const wrap = document.getElementById("ct-chart-matrix");
    wrap.innerHTML = parts.join("");

    const cur = getAlgo();
    document.getElementById("ct-matrix-badge").textContent = _t(
      `已选中 ${cur.name} · CT ${cur.ct_score.toFixed(2)} · ${cur.cliff_count} 次断崖 · 斜率波动 ${cur.mean_roughness.toFixed(3)}`,
      `Selected ${cur.name} · CT ${cur.ct_score.toFixed(2)} · ${cur.cliff_count} cliffs · Roughness ${cur.mean_roughness.toFixed(3)}`
    );
    const sideStat = document.getElementById("side-stat-ct");
    if (sideStat) {
      sideStat.innerHTML = _t(
        `<div>已选：<strong>${esc(cur.name)}</strong></div><div>CT <strong>${cur.ct_score.toFixed(2)}</strong> · 断崖 <strong>${cur.cliff_count}</strong> 次</div><div>斜率波动 <strong>${cur.mean_roughness.toFixed(3)}</strong> · maxLip <strong>${cur.max_norm_lip.toFixed(1)}</strong></div>`,
        `<div>Selected: <strong>${esc(cur.name)}</strong></div><div>CT <strong>${cur.ct_score.toFixed(2)}</strong> · Cliffs: <strong>${cur.cliff_count}</strong></div><div>Roughness <strong>${cur.mean_roughness.toFixed(3)}</strong> · maxLip <strong>${cur.max_norm_lip.toFixed(1)}</strong></div>`
      );
    }
    document.getElementById("ct-cb-matrix").innerHTML = colorbarHtml(
      _t("0 平滑", "0 Smooth"),
      `≥${scaleMax} (${metricLbl})`,
      "linear-gradient(90deg, #f1f5f9 0%, #dbeafe 20%, #3b82f6 50%, #dc2626 80%, #7f1d1d 100%)"
    );

    wrap.querySelectorAll(".ct-mcell").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const a = getAlgo(el.dataset.algo);
        const b = parseInt(el.dataset.bin, 10);
        const [r0, r1] = bins[b];
        showTip(evt, `
          <div class="tt-name">${esc(a.name)} · [${_rate(r0)}, ${_rate(r1)})</div>
          <div class="tt-sub">${_t(`CT ${a.ct_score.toFixed(2)} · 总断崖 ${a.cliff_count} 次 · 平均斜率波动 ${a.mean_roughness.toFixed(4)}`, `CT ${a.ct_score.toFixed(2)} · ${a.cliff_count} cliffs · Roughness ${a.mean_roughness.toFixed(4)}`)}</div>
          <div class="tt-row"><span>${_t("槽内平均双边脉冲", "Mean Bilateral Impulse")}</span><strong>${a.bin_mean_imp[b].toFixed(3)}</strong></div>
          <div class="tt-row"><span>${_t("触发断崖谱面占比", "Charts Triggering Cliff")}</span><strong>${a.bin_cliff_pct[b].toFixed(1)}% (${_t(`${a.bin_cliff_cnt[b]} 张`, `${a.bin_cliff_cnt[b]}`)})</strong></div>
          <div class="tt-row"><span>${_t("槽内单张谱面最大脉冲", "Max Single-Chart Impulse")}</span><strong>${a.bin_max_imp[b].toFixed(2)}</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
      el.addEventListener("click", () => selectCtAlgo(el.dataset.algo));
    });
    wrap.querySelectorAll(".ct-row-hit").forEach(el => {
      el.addEventListener("click", () => selectCtAlgo(el.dataset.algo));
    });
  }

  function renderPhaseHeatmap() {
    const algo = getAlgo();
    const charts = CT_STATE.charts;
    const bins = CT_STATE.bins;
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

    let gStart = 0;
    for (let k = 0; k <= indices.length; k++) {
      const curPat = k < indices.length ? charts[indices[k]].pattern : null;
      const prevPat = k > 0 ? charts[indices[k - 1]].pattern : null;
      if (k > 0 && curPat !== prevPat) {
        const y0 = PAD.top + gStart * rowH;
        const gh = (k - gStart) * rowH;
        const pm = PAT_META[prevPat] || PAT_META.Unsigned;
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

    for (let pos = 0; pos < indices.length; pos++) {
      const cIdx = indices[pos];
      const impArr = algo.imp_matrix[cIdx];
      const y = PAD.top + pos * rowH;

      if (!impArr) {
        parts.push(`<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${rowH.toFixed(2)}" fill="#e2e8f0"/>`);
        continue;
      }

      const firstMasked = impArr.indexOf(-1);
      if (firstMasked >= 0) {
        const mx = PAD.left + firstMasked * cellW;
        parts.push(`<rect x="${mx.toFixed(2)}" y="${y.toFixed(2)}" width="${(PAD.left + PW - mx).toFixed(2)}" height="${rowH.toFixed(2)}" fill="#e5e7eb"/>`);
      }

      const cliffMap = algo.cliff_sparse[String(cIdx)] || {};
      for (let b = 0; b < nBins; b++) {
        const v = impArr[b];
        const cj = cliffMap[String(b)];
        if (cj !== undefined) {
          // Signed cliff: >0 blue upward jump, <0 crimson downward cliff
          const col = cj >= 0
            ? lerpHex("#3b82f6", "#1e3a8a", clamp(cj / 250, 0, 1))
            : lerpHex("#ef4444", "#991b1b", clamp(Math.abs(cj) / 250, 0, 1));
          parts.push(`<rect x="${(PAD.left + b * cellW).toFixed(2)}" y="${y.toFixed(2)}" width="${(cellW + 0.4).toFixed(2)}" height="${Math.max(1.8, rowH).toFixed(2)}" fill="${col}"/>`);
        } else if (v > 12) {
          // Sub-cliff roughness amber highlight (v is imp * 100)
          const impVal = v / 100.0;
          const col = lerpHex("#fef3c7", "#d97706", clamp((impVal - 0.12) / 1.8, 0, 1));
          parts.push(`<rect x="${(PAD.left + b * cellW).toFixed(2)}" y="${y.toFixed(2)}" width="${(cellW + 0.3).toFixed(2)}" height="${Math.max(1.5, rowH).toFixed(2)}" fill="${col}"/>`);
        }
      }

      if (cIdx === CT_STATE.chartIdx) {
        parts.push(`<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${Math.max(2, rowH).toFixed(2)}" fill="none" stroke="#111827" stroke-width="1.5"/>`);
      }
    }

    for (let r = 1.0; r <= 2.001; r += 0.2) {
      const x = PAD.left + ((r - 1.0) / 0.02) * cellW;
      parts.push(`<line x1="${x.toFixed(1)}" y1="${PAD.top}" x2="${x.toFixed(1)}" y2="${PAD.top + PH}" stroke="#94a3b8" stroke-opacity="0.35" stroke-width="0.8"/>`);
      parts.push(`<text x="${x.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
    }
    const x150 = PAD.left + 25 * cellW;
    parts.push(`<line x1="${x150.toFixed(1)}" y1="${PAD.top}" x2="${x150.toFixed(1)}" y2="${PAD.top + PH}" stroke="#475569" stroke-width="1" stroke-dasharray="4 3"/>`);
    parts.push(`<text x="${x150.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" fill="#475569">${_t("1.50倍速（Greek 协议上限）", "1.50x (Greek Cap)")}</text>`);
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("倍速（1.00倍速 → 2.00倍速）", "Rate (1.00x → 2.00x)")}</text>`);

    for (let pos = 0; pos < indices.length; pos++) {
      const cIdx = indices[pos];
      const y = PAD.top + pos * rowH;
      parts.push(`<rect x="${PAD.left}" y="${y.toFixed(2)}" width="${PW}" height="${rowH.toFixed(2)}" fill="transparent" class="ct-prow" data-cidx="${cIdx}" style="cursor:pointer"/>`);
    }

    parts.push(`</svg>`);
    const wrap = document.getElementById("ct-chart-phase");
    wrap.innerHTML = parts.join("");

    document.getElementById("ct-phase-title").textContent = _t(`B. ${algo.name}：倍速 × 探针谱面 断崖相图`, `B. ${algo.name}: Rate × Probe Charts Cliff Phase Map`);
    document.getElementById("ct-phase-badge").textContent = _t(`断崖 ${algo.cliff_count} 次 · 平均斜率波动 ${algo.mean_roughness.toFixed(3)}`, `${algo.cliff_count} cliffs · Roughness ${algo.mean_roughness.toFixed(3)}`);
    document.getElementById("ct-cb-phase").innerHTML = colorbarHtml(
      _t("0 平滑", "0 Smooth"),
      _t("斜率波动(琥珀) / 蓝(+Δ) / 红(-Δ)", "Roughness (Amber) / Blue (+Δ) / Red (−Δ)"),
      "linear-gradient(90deg, #f1f5f9 0%, #fef3c7 30%, #f59e0b 55%, #2563eb 80%, #dc2626 100%)"
    );

    wrap.querySelectorAll(".ct-prow").forEach(el => {
      el.addEventListener("mousemove", evt => {
        const cIdx = parseInt(el.dataset.cidx, 10);
        const ch = charts[cIdx];
        const impArr = algo.imp_matrix[cIdx];
        const rect = el.getBoundingClientRect();
        const relX = clamp((evt.clientX - rect.left) / Math.max(rect.width, 1), 0, 0.9999);
        const b = Math.floor(relX * nBins);
        const [r0, r1] = bins[b];
        const v = impArr ? impArr[b] : -1;
        const cj = algo.cliff_sparse[String(cIdx)]?.[String(b)];
        const pm = PAT_META[ch.pattern] || PAT_META.Unsigned;
        const stateStr = !impArr
          ? _t("未评测", "Not evaluated")
          : v < 0
            ? _t(`超出协议上限（≤ ${_rate(ch.rate_max)}）`, `Beyond protocol cap (≤ ${_rate(ch.rate_max)})`)
            : `${(v / 100).toFixed(2)}${cj !== undefined ? _t(` · 触发断崖（${cj >= 0 ? "+" : ""}${(cj / 10).toFixed(1)}%）`, ` · Cliff (${cj >= 0 ? "+" : ""}${(cj / 10).toFixed(1)}%)`) : ""}`;
        showTip(evt, `
          <div class="tt-name">${esc(ch.name)}</div>
          <div class="tt-sub"><span style="color:${pm.color};font-weight:700">${pm.label}</span> · ND ${ch.expected.toFixed(1)} · ${_t("谱面斜率波动", "Chart Roughness")} ${algo.map_roughness[cIdx]?.toFixed(3) ?? "—"}</div>
          <div class="tt-row"><span>${_t("当前倍速槽", "Rate Bin")}</span><strong>[${_rate(r0)}, ${_rate(r1)})</strong></div>
          <div class="tt-row"><span>${_t("局部脉冲 / 断崖", "Local Impulse / Cliff")}</span><strong>${stateStr}</strong></div>
        `);
      });
      el.addEventListener("mouseleave", hideTip);
      el.addEventListener("click", () => {
        CT_STATE.chartIdx = parseInt(el.dataset.cidx, 10);
        renderPhaseHeatmap();
        renderImpulseChart();
      });
    });
  }

  function renderWorstChips() {
    const algo = getAlgo();
    const allowed = new Set(filteredChartIndices());
    const box = document.getElementById("ct-worst-chips");

    // Deduplicate top_cliffs by chart_idx keeping largest |jump|
    const seen = new Set();
    const cliffChips = [];
    for (const ev of algo.top_cliffs || []) {
      if (!allowed.has(ev.idx) || seen.has(ev.idx)) continue;
      seen.add(ev.idx);
      cliffChips.push(ev);
      if (cliffChips.length >= 6) break;
    }

    if (cliffChips.length > 0) {
      box.innerHTML = `<span style="font-size:14.5px;color:var(--muted);font-weight:600;align-self:center">${_t("最剧烈断崖：", "Sharpest cliffs: ")}</span>` +
        cliffChips.map(ev => {
          const jCol = ev.jump_pct >= 0 ? "#2563eb" : "#dc2626";
          const tagCol = ev.idx === CT_STATE.chartIdx ? (ev.jump_pct >= 0 ? "#93c5fd" : "#fca5a5") : jCol;
          return `
            <button class="ain-chip ${ev.idx === CT_STATE.chartIdx ? "active" : ""}" data-cidx="${ev.idx}">
              <span>${esc(ev.name.length > 18 ? ev.name.slice(0, 18) + "…" : ev.name)}</span>
              <span class="drop-tag" style="color:${tagCol}">${ev.jump_pct >= 0 ? "+" : ""}${ev.jump_pct.toFixed(1)}%</span>
            </button>
          `;
        }).join("");
    } else {
      const roughPicks = (algo.top_rough || []).filter(x => allowed.has(x.idx)).slice(0, 4);
      box.innerHTML = `<span style="font-size:14.5px;color:#15803d;font-weight:650;align-self:center">${_t("0 断崖 · 波动最大抽样：", "0 cliffs · Roughest samples: ")}</span>` +
        roughPicks.map(x => `
          <button class="ain-chip ${x.idx === CT_STATE.chartIdx ? "active" : ""}" data-cidx="${x.idx}">
            ${esc(x.name.length > 18 ? x.name.slice(0, 18) + "…" : x.name)} · ${_t("波动", "Rough")} ${x.rough.toFixed(3)}
          </button>
        `).join("");
    }

    box.querySelectorAll(".ain-chip").forEach(btn => {
      btn.addEventListener("click", () => {
        CT_STATE.chartIdx = parseInt(btn.dataset.cidx, 10);
        renderPhaseHeatmap();
        renderImpulseChart();
      });
    });
  }

  async function renderImpulseChart() {
    renderWorstChips();
    const algo = getAlgo();
    const cIdx = CT_STATE.chartIdx;
    const ch = CT_STATE.charts[cIdx];
    const wrap = document.getElementById("ct-chart-impulse");
    const detailBox = document.getElementById("ct-detail-box");

    let bundle;
    try {
      bundle = await ensureCurveAndSteps(algo.id);
    } catch (err) {
      wrap.innerHTML = `<div style="padding:24px;color:#b91c1c">${_t("加载脉冲明细失败：", "Failed to load impulse details: ")}${esc(err.message)}</div>`;
      return;
    }

    const cEntry = bundle.curves[String(cIdx)];
    const sEntry = bundle.steps[String(cIdx)];
    if (!cEntry || !sEntry) {
      wrap.innerHTML = `<div style="padding:24px;color:var(--muted)">${_t("未找到该谱面的脉冲数据。", "No impulse data found for this chart.")}</div>`;
      detailBox.innerHTML = "";
      return;
    }

    // Steps format: [mid_r, g_norm, env_lo, env_hi, impulse, is_cliff, rel_jump_pct]
    const steps = sEntry.steps;
    const evalR = cEntry.eval_r;
    const evalD = cEntry.eval_d;
    const baseD = evalD[0];
    const canNorm = CT_STATE.normMode && baseD > 0.25;
    const toTopY = v => canNorm ? (v / baseD) : v;

    const xMin = 1.0, xMax = Math.max(ch.rate_max, evalR[evalR.length - 1] || 1.50);
    const W = 640, H = 468;
    const PAD = { left: 72, right: 18 };
    const PW = W - PAD.left - PAD.right;
    const sx = r => PAD.left + ((clamp(r, xMin, xMax) - xMin) / (xMax - xMin)) * PW;

    // Top subplot (raw/normalized curve): y in [20, 186]
    const T_TOP = 26, T_BOT = 202, T_H = T_BOT - T_TOP;
    const topVals = evalD.map(toTopY);
    let tyMin = Math.min(...topVals), tyMax = Math.max(...topVals);
    const tSpan = Math.max(tyMax - tyMin, 0.2);
    tyMin -= tSpan * 0.08; tyMax += tSpan * 0.10;
    const syTop = v => T_BOT - ((v - tyMin) / (tyMax - tyMin)) * T_H;

    // Bottom subplot (normalized slope & bilateral neighbor envelope): y in [224, 388]
    const B_TOP = 248, B_BOT = 418, B_H = B_BOT - B_TOP;
    const gAll = [
      ...steps.map(s => s[1]),
      ...steps.map(s => s[2]),
      ...steps.map(s => s[3]),
    ];
    let byMin = Math.min(0, ...gAll), byMax = Math.max(1.5, ...gAll);
    const bSpan = Math.max(byMax - byMin, 0.5);
    byMin -= bSpan * 0.08; byMax += bSpan * 0.10;
    const syBot = v => B_BOT - ((v - byMin) / (byMax - byMin)) * B_H;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);

    // Titles above panels
    parts.push(`<text x="${PAD.left}" y="18" font-size="14.5" font-weight="700" fill="#374151">${_t(`上：${canNorm ? "相对 1.00倍速倍率 D(r)/D(1.0)" : "原始难度读数 D(r)"}（竖带标出触发断崖步间）`, `Top: ${canNorm ? "Normalized Ratio D(r)/D(1.0x)" : "Raw Rating D(r)"} (shaded bands = cliff steps)`)}</text>`);
    parts.push(`<text x="${PAD.left}" y="236" font-size="14.5" font-weight="700" fill="#374151">${_t("下：标准化斜率 g_norm vs 左右邻域包络 [lo, hi]（刺出灰带触发断崖）", "Bottom: Normalized Slope g_norm vs Neighbor Envelope [lo, hi] (spikes = cliffs)")}</text>`);

    parts.push(`<rect x="${PAD.left}" y="${T_TOP}" width="${PW}" height="${T_H}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);
    parts.push(`<rect x="${PAD.left}" y="${B_TOP}" width="${PW}" height="${B_H}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    // Vertical rate grid lines across BOTH panels
    for (let r = 1.0; r <= xMax + 1e-6; r += 0.1) {
      const px = sx(r);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${T_TOP}" x2="${px.toFixed(1)}" y2="${T_BOT}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${B_TOP}" x2="${px.toFixed(1)}" y2="${B_BOT}" stroke="#f0ede6" stroke-width="1"/>`);
      if (Math.round(r * 10) % 2 === 0) {
        parts.push(`<text x="${px.toFixed(1)}" y="${B_BOT + 20}" text-anchor="middle" font-size="15" fill="#646a73">${r.toFixed(1)}</text>`);
      }
    }

    // Horizontal ticks for top & bottom
    for (let k = 0; k <= 3; k++) {
      const yv = tyMin + (k / 3) * (tyMax - tyMin);
      const py = syTop(yv);
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="14" fill="#646a73">${canNorm ? yv.toFixed(2) + "x" : yv.toFixed(1)}</text>`);
    }
    for (let k = 0; k <= 3; k++) {
      const yv = byMin + (k / 3) * (byMax - byMin);
      const py = syBot(yv);
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="14" fill="#646a73">${yv.toFixed(1)}</text>`);
    }
    if (byMin < 0 && byMax > 0) {
      const zy = syBot(0);
      parts.push(`<line x1="${PAD.left}" y1="${zy.toFixed(1)}" x2="${PAD.left + PW}" y2="${zy.toFixed(1)}" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3 3"/>`);
    }

    // Shaded Cliff step bands across both panels
    steps.forEach((st, i) => {
      if (!st[5]) return;
      const r0 = evalR[i], r1 = evalR[i + 1];
      if (r0 === undefined || r1 === undefined) return;
      const x0 = sx(r0), x1 = sx(r1);
      const col = st[6] >= 0 ? "#2563eb" : "#dc2626";
      parts.push(`<rect x="${x0.toFixed(1)}" y="${T_TOP}" width="${Math.max(3, x1 - x0).toFixed(1)}" height="${T_H}" fill="${col}" fill-opacity="0.16"/>`);
      parts.push(`<rect x="${x0.toFixed(1)}" y="${B_TOP}" width="${Math.max(3, x1 - x0).toFixed(1)}" height="${B_H}" fill="${col}" fill-opacity="0.14"/>`);
    });

    // Top curve D(r) + highlighted cliff step endpoints
    const topLine = evalR.map((r, i) => `${sx(r).toFixed(1)},${syTop(toTopY(evalD[i])).toFixed(1)}`).join(" ");
    parts.push(`<polyline points="${topLine}" fill="none" stroke="#1f2328" stroke-width="2.1"/>`);
    steps.forEach((st, i) => {
      if (!st[5] || evalR[i + 1] === undefined) return;
      const px = sx(evalR[i + 1]), py = syTop(toTopY(evalD[i + 1]));
      const col = st[6] >= 0 ? "#2563eb" : "#dc2626";
      parts.push(`<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="4.2" fill="${col}" stroke="#ffffff" stroke-width="1.1"/>`);
    });

    // Bottom panel: neighbor envelope polygon [env_lo, env_hi]
    if (steps.length >= 2) {
      const hiPts = steps.map(s => `${sx(s[0]).toFixed(1)},${syBot(s[3]).toFixed(1)}`);
      const loPts = [...steps].reverse().map(s => `${sx(s[0]).toFixed(1)},${syBot(s[2]).toFixed(1)}`);
      parts.push(`<polygon points="${hiPts.concat(loPts).join(" ")}" fill="#64748b" fill-opacity="0.18"/>`);
      parts.push(`<polyline points="${hiPts.join(" ")}" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 2"/>`);
      parts.push(`<polyline points="${loPts.reverse().join(" ")}" fill="none" stroke="#64748b" stroke-width="1" stroke-dasharray="3 2"/>`);
    }

    // Bottom stems: g_norm[i] vs baseline inside envelope
    steps.forEach((st, idx) => {
      const [midR, gNorm, lo, hi, imp, isClf] = st;
      const px = sx(midR);
      const yAnchor = syBot(clamp(gNorm, lo, hi));
      const yTip = syBot(gNorm);
      const col = isClf ? (st[6] >= 0 ? "#2563eb" : "#dc2626") : (imp > 0.15 ? "#d97706" : "#475569");
      parts.push(`<line x1="${px.toFixed(1)}" y1="${yAnchor.toFixed(1)}" x2="${px.toFixed(1)}" y2="${yTip.toFixed(1)}" stroke="${col}" stroke-width="${isClf ? 2.4 : 1.4}" stroke-opacity="${isClf ? 0.95 : 0.7}"/>`);
      parts.push(`<circle cx="${px.toFixed(1)}" cy="${yTip.toFixed(1)}" r="${isClf ? 4.1 : 2.3}" fill="${col}" stroke="#ffffff" stroke-width="0.9" class="ct-snode" data-i="${idx}" style="cursor:pointer"/>`);
    });

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t(`倍速（1.00倍速 → ${_rate(xMax)}）`, `Rate (1.00x → ${_rate(xMax)})`)}</text>`);
    parts.push(`</svg>`);

    wrap.innerHTML = parts.join("");
    document.getElementById("ct-curve-title").textContent = `C. ${ch.name}`;
    document.getElementById("ct-curve-badge").textContent = _t(`断崖 ${sEntry.cliffs} 次 · 斜率波动 ${sEntry.rough.toFixed(3)}`, `${sEntry.cliffs} cliffs · Roughness ${sEntry.rough.toFixed(3)}`);

    wrap.querySelectorAll(".ct-snode").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const idx = parseInt(el.dataset.i, 10);
        const st = steps[idx];
        const r0 = evalR[idx], r1 = evalR[idx + 1];
        const d0 = evalD[idx], d1 = evalD[idx + 1];
        showTip(evt, `
          <div class="tt-name">${esc(algo.name)} · ${_rate(r0)} → ${_rate(r1)}</div>
          <div class="tt-sub">${st[5] ? _t("触发 CT 断崖孤立脉冲", "Triggered CT Cliff Impulse") : _t("常规步进区间", "Normal Step")}</div>
          <div class="tt-row"><span>${_t("读数变化 D(r)", "Rating Change D(r)")}</span><strong>${d0?.toFixed(3)} → ${d1?.toFixed(3)} (${st[6] >= 0 ? "+" : ""}${st[6].toFixed(2)}%)</strong></div>
          <div class="tt-row"><span>${_t("无量纲斜率 g_norm", "Normalized Slope g_norm")}</span><strong>${st[1].toFixed(3)}</strong></div>
          <div class="tt-row"><span>${_t("邻域斜率包络 [lo, hi]", "Neighbor Envelope [lo, hi]")}</span><strong>[${st[2].toFixed(2)}, ${st[3].toFixed(2)}]</strong></div>
          <div class="tt-row"><span>${_t("冲出邻域脉冲 Impulse", "Out-of-Envelope Impulse")}</span><strong>${st[4].toFixed(3)}</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
    });

    const pm = PAT_META[ch.pattern] || PAT_META.Unsigned;
    const structStr = ch.span !== null
      ? _t(`span ${ch.span.toFixed(3)} · 熵 H ${ch.entropy.toFixed(3)} bit · 相对密度 ${ch.rel_density.toFixed(3)}x`, `span ${ch.span.toFixed(3)} · H ${ch.entropy.toFixed(3)} bit · rel. density ${ch.rel_density.toFixed(3)}x`)
      : _t(`非 RC 主池探针 (ND ${ch.expected.toFixed(1)})`, `Non-RC probe (ND ${ch.expected.toFixed(1)})`);

    const worstStep = [...steps].sort((a, b) => Math.abs(b[6]) - Math.abs(a[6]))[0];
    const wIdx = worstStep ? steps.indexOf(worstStep) : -1;
    const wStr = worstStep && wIdx >= 0
      ? `${evalR[wIdx].toFixed(2)}→${_rate(evalR[wIdx + 1])} (${worstStep[6] >= 0 ? "+" : ""}${worstStep[6].toFixed(1)}%)`
      : "—";

    detailBox.innerHTML = `
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;align-items:center">
        <div><strong style="color:${pm.color}">${pm.label}</strong> · ${esc(ch.sub_pattern)} · ${_t("真值 ND", "Truth ND")} <strong>${ch.expected.toFixed(1)}</strong> · ${_t("上限", "Cap")} <strong>${_rate(ch.rate_max)}</strong></div>
        <div style="font-size:14.5px;color:var(--muted)">${structStr}</div>
      </div>
      <div class="detail-grid" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:8px">
        <div class="detail-kv"><span>${_t("谱面斜率波动：", "Chart Roughness: ")}</span><strong>${sEntry.rough.toFixed(3)}</strong></div>
        <div class="detail-kv"><span>${_t("最大无量纲斜率：", "Max Norm. Slope: ")}</span><strong>${sEntry.max_lip.toFixed(2)}</strong></div>
        <div class="detail-kv"><span>${_t("最大单步跳变：", "Largest Step Jump: ")}</span><strong style="color:${sEntry.cliffs > 0 ? "#2563eb" : "#15803d"}">${wStr}</strong></div>
      </div>
    `;
  }

  function selectCtAlgo(algoId) {
    CT_STATE.algoId = algoId;
    const sel = document.getElementById("ct-algo-select");
    if (sel) sel.value = algoId;
    if (window.CAB_PICKER && window.CAB_PICKER.getSlug() !== algoId) {
      window.CAB_PICKER.selectAlgo(algoId, false);
    }
    CT_STATE.chartIdx = pickDefaultChartIdx(getAlgo());
    renderMatrix();
    renderPhaseHeatmap();
    renderImpulseChart();
  }

  function initCtUI(ctData, ainData) {
    CT_STATE.ctData = ctData;
    CT_STATE.charts = ainData.charts;
    CT_STATE.bins = ctData.bins;
    CT_STATE.loaded = true;
    if (window.CAB_PICKER) {
      window.CAB_PICKER.registerExtra("ct", ctData.algorithms);
      const picked = window.CAB_PICKER.getSlug();
      if (ctData.algorithms.some(a => a.id === picked)) CT_STATE.algoId = picked;
    }

    if (!ctData.algorithms.some(a => a.id === CT_STATE.algoId)) {
      CT_STATE.algoId = sortedAlgos()[0]?.id || ctData.algorithms[0].id;
    }

    const sel = document.getElementById("ct-algo-select");
    sel.innerHTML = "";
    for (const a of sortedAlgos()) {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = _t(`${a.name}（CT ${a.ct_score.toFixed(1)} / ${a.cliff_count} 次断崖）`, `${a.name} (CT ${a.ct_score.toFixed(1)} / ${a.cliff_count} cliffs)`);
      sel.appendChild(o);
    }
    sel.value = CT_STATE.algoId;
    sel.addEventListener("change", () => selectCtAlgo(sel.value));

    document.getElementById("ct-sort-select").addEventListener("change", e => {
      CT_STATE.sortMode = e.target.value;
      renderMatrix();
    });
    document.getElementById("ct-matrix-metric").addEventListener("change", e => {
      CT_STATE.matrixMetric = e.target.value;
      renderMatrix();
    });

    const normBtn = document.getElementById("ct-norm-btn");
    normBtn.addEventListener("click", () => {
      CT_STATE.normMode = !CT_STATE.normMode;
      normBtn.classList.toggle("active", CT_STATE.normMode);
      renderImpulseChart();
    });

    const patBox = document.getElementById("ct-pattern-filter");
    patBox.innerHTML = "";
    const counts = { all: CT_STATE.charts.length };
    for (const c of CT_STATE.charts) counts[c.pattern] = (counts[c.pattern] || 0) + 1;
    function refreshCtPatButtons() {
      patBox.querySelectorAll(".pat-btn").forEach(b => {
        const pk = b.dataset.pat;
        const meta = PAT_META[pk];
        b.innerHTML = `${meta ? `<span class="pat-dot" style="background:${meta.color}"></span>` : ""}${pk === "all" ? _t("全部", "All") : meta.short} (${counts[pk]})`;
      });
    }
    for (const pk of ["all", "jack", "tech", "speed", "stamina", "Unsigned"]) {
      if (!counts[pk]) continue;
      const btn = document.createElement("button");
      const meta = PAT_META[pk];
      btn.className = "pat-btn" + (pk === CT_STATE.patFilter ? "" : " off");
      btn.dataset.pat = pk;
      btn.innerHTML = `${meta ? `<span class="pat-dot" style="background:${meta.color}"></span>` : ""}${pk === "all" ? _t("全部", "All") : meta.short} (${counts[pk]})`;
      btn.addEventListener("click", () => {
        CT_STATE.patFilter = pk;
        patBox.querySelectorAll(".pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== pk));
        CT_STATE.chartIdx = pickDefaultChartIdx(getAlgo());
        renderPhaseHeatmap();
        renderImpulseChart();
      });
      patBox.appendChild(btn);
    }

    window.addEventListener("cab:lang-change", () => {
      if (!CT_STATE.loaded) return;
      refreshCtPatButtons();
      renderMatrix();
      renderPhaseHeatmap();
      renderImpulseChart();
    });

    window.addEventListener("tab-reset", evt => {
      if (evt.detail?.tab !== "ct") return;
      CT_STATE.patFilter = "all";
      CT_STATE.matrixMetric = "mean_imp";
      CT_STATE.sortMode = "ct_asc";
      CT_STATE.normMode = true;
      document.getElementById("ct-matrix-metric").value = "mean_imp";
      document.getElementById("ct-sort-select").value = "ct_asc";
      document.getElementById("ct-norm-btn").classList.add("active");
      patBox.querySelectorAll(".pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== "all"));
      CT_STATE.chartIdx = pickDefaultChartIdx(getAlgo());
      renderMatrix();
      renderPhaseHeatmap();
      renderImpulseChart();
    });

    CT_STATE.chartIdx = pickDefaultChartIdx(getAlgo());
    renderMatrix();
    renderPhaseHeatmap();
    renderImpulseChart();
  }

  async function ensureLoaded() {
    if (CT_STATE.loaded || CT_STATE.loading) return;
    CT_STATE.loading = true;
    try {
      const [rCt, rAin] = await Promise.all([fetch("ct_data.json?v=20261215b"), fetch("ain_data.json?v=20261215b")]);
      if (!rCt.ok) throw new Error(`ct_data HTTP ${rCt.status}`);
      if (!rAin.ok) throw new Error(`ain_data HTTP ${rAin.status}`);
      const [ctData, ainData] = await Promise.all([rCt.json(), rAin.json()]);
      initCtUI(ctData, ainData);
    } catch (err) {
        const banner = document.getElementById("error-banner");
        if (banner) {
          banner.style.display = "block";
          banner.textContent = _t(`无法加载 CT 数据（${err.message}）`, `Failed to load CT data (${err.message})`);
        }
    } finally {
      CT_STATE.loading = false;
    }
  }

  window.addEventListener("tab-activated", evt => {
    if (evt.detail?.tab === "ct") ensureLoaded();
  });

  if (window.location.hash === "#ct") {
    ensureLoaded();
  }
})();
