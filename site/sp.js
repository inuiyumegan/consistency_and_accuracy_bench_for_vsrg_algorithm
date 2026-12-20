(() => {
  const _t = (zh, en) => window.CAB_I18N ? window.CAB_I18N.t(zh, en) : zh;

  const SP_STATE = {
    loaded: false,
    loading: false,
    data: null,
    algoId: "xdc1",
    probeX: "notes",         // "notes" | "nps" | "idx"
    probeY: "ms_per_s",      // "ms_per_s" | "total_ms"
    hillLabelMode: "rep",    // "rep" | "all"
  };

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function spColor(score) {
    if (score === null || score === undefined) return "#94a3b8";
    if (score >= 85) return "#15803d";
    if (score >= 70) return "#16a34a";
    if (score >= 55) return "#ca8a04";
    if (score >= 40) return "#ea580c";
    return "#dc2626";
  }

  function slugOf(id) {
    return String(id || "").replace(/^results_/, "").replace(/_standard$/, "");
  }

  function getSpAlgo() {
    if (!SP_STATE.data) return null;
    return SP_STATE.data.algorithms.find(a => a.slug === SP_STATE.algoId || slugOf(a.id) === SP_STATE.algoId)
      || SP_STATE.data.algorithms[0];
  }

  function effRatio(a) {
    if (!a) return { ratio: null, derived: false };
    if (a.baseline_ratio !== null && a.baseline_ratio !== undefined && a.baseline_ratio > 0) {
      return { ratio: a.baseline_ratio, derived: false };
    }
    if (a.evaluated_count && a.sp_score !== null && a.sp_score !== undefined && a.sp_score > 0 && a.sp_score < 100) {
      const k = 100.0 / (SP_STATE.data?.meta?.anchor_score || 90.0) - 1.0;
      const gamma = SP_STATE.data?.meta?.anchor_gamma || 0.65;
      const r = Math.pow(((100.0 / a.sp_score) - 1.0) / k, 1.0 / gamma);
      if (Number.isFinite(r) && r > 0) return { ratio: r, derived: true };
    }
    return { ratio: null, derived: false };
  }

  function showSpTip(evt, html) {
    const tip = document.getElementById("tooltip");
    if (!tip) return;
    tip.innerHTML = html;
    tip.style.display = "block";
    moveSpTip(evt);
  }

  function moveSpTip(evt) {
    const tip = document.getElementById("tooltip");
    if (!tip || tip.style.display === "none") return;
    const pad = 14;
    let x = evt.clientX + pad;
    let y = evt.clientY + pad;
    const w = tip.offsetWidth || 280;
    const h = tip.offsetHeight || 120;
    if (x + w > window.innerWidth - 10) x = evt.clientX - w - pad;
    if (y + h > window.innerHeight - 10) y = evt.clientY - h - pad;
    tip.style.left = `${x}px`;
    tip.style.top = `${y}px`;
  }

  function hideSpTip() {
    const tip = document.getElementById("tooltip");
    if (tip) tip.style.display = "none";
  }

  function cpuBadgeText(a) {
    if (!a || !a.host_cpu) return "—";
    return a.host_cpu;
  }

  function cpuFullText(a) {
    if (!a || !a.cpu_model) return cpuBadgeText(a);
    const cores = a.cpu_cores ? _t(` (${a.cpu_cores} 核)`, ` (${a.cpu_cores} cores)`) : "";
    return `${a.cpu_model}${cores}`;
  }

  function cpuPillColors(cpu) {
    if (String(cpu).includes("i7-14650HX")) return { bg: "#ecfdf5", bd: "#a7f3d0", fg: "#047857" };
    if (String(cpu).includes("EPYC")) return { bg: "#fef3c7", bd: "#fde68a", fg: "#b45309" };
    return { bg: "#eff6ff", bd: "#bfdbfe", fg: "#1d4ed8" };
  }

  function updateSpSideStat() {
    const a = getSpAlgo();
    const box = document.getElementById("side-stat-sp");
    if (!a || !box) return;
    const er = effRatio(a);
    const ratioTxt = er.ratio ? `${er.derived ? "~" : ""}${er.ratio.toFixed(2)}x${er.derived ? "*" : ""}` : "—";
    const rtTxt = a.realtime_factor ? `${a.realtime_factor.toLocaleString()}x` : "—";
    box.innerHTML = _t(
      `<div>当前选中：<strong>${esc(a.name)}</strong> (SP <strong>${a.sp_score !== null && a.sp_score !== undefined ? a.sp_score.toFixed(1) : "—"}</strong>)</div>` +
      `<div>处理器 <strong>${esc(cpuBadgeText(a))}</strong> · 基准比 <strong>${ratioTxt}</strong></div>` +
      `<div>中位 <strong>${a.median_ms_per_s !== null && a.median_ms_per_s !== undefined ? a.median_ms_per_s.toFixed(4) + " ms/s" : "未测"}</strong> · 实时 <strong>${rtTxt}</strong></div>`,
      `<div>Selected: <strong>${esc(a.name)}</strong> (SP <strong>${a.sp_score !== null && a.sp_score !== undefined ? a.sp_score.toFixed(1) : "—"}</strong>)</div>` +
      `<div>CPU <strong>${esc(cpuBadgeText(a))}</strong> · Ratio <strong>${ratioTxt}</strong></div>` +
      `<div>Median <strong>${a.median_ms_per_s !== null && a.median_ms_per_s !== undefined ? a.median_ms_per_s.toFixed(4) + " ms/s" : "N/A"}</strong> · RT <strong>${rtTxt}</strong></div>`
    );
  }

  function renderSpRank() {
    const wrap = document.getElementById("sp-chart-rank");
    if (!wrap || !SP_STATE.data) return;

    const algos = [...SP_STATE.data.algorithms].sort((a, b) => {
      if (a.sp_score === null || a.sp_score === undefined) return 1;
      if (b.sp_score === null || b.sp_score === undefined) return -1;
      return b.sp_score - a.sp_score;
    });

    const W = 1296;
    const rowH = 29;
    const PAD = { top: 32, right: 542, bottom: 48, left: 256 };
    const PW = W - PAD.left - PAD.right;
    const PH = Math.max(algos.length * rowH, 80);
    const H = PAD.top + PH + PAD.bottom;

    const xLo = Math.log10(0.5);
    const xHi = Math.log10(350);
    const sx = v => PAD.left + ((clamp(Math.log10(Math.max(v, 0.5)), xLo, xHi) - xLo) / (xHi - xLo)) * PW;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    const ticks = [0.5, 1, 2, 5, 10, 30, 100, 300];
    for (const tv of ticks) {
      const px = sx(tv);
      const isRef = tv === 1;
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="${isRef ? "#2563eb" : "#f0ede6"}" stroke-width="${isRef ? 1.4 : 1}" ${isRef ? 'stroke-dasharray="4 3"' : ""}/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="14.5" fill="#646a73">${tv}x</text>`);
    }

    const refX = sx(1.0);
    const refText = _t("基准 1.0x (MinaCalc 0.72.3 = 90分)", "Baseline 1.0x (MinaCalc 0.72.3 = 90 pts)");
    parts.push(`<text x="${refX.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14" font-weight="650" fill="#1d4ed8">${refText}</text>`);
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("相对 MinaCalc 0.72.3 算力倍率 ρ（对数刻度，越小越快）", "Compute Ratio ρ vs MinaCalc 0.72.3 (log scale, lower = faster)")}</text>`);

    const colEnvX = PAD.left + PW + 16;
    const envPillW = 120;
    const colMedX = colEnvX + envPillW + 14;
    const colRhoX = colMedX + 106;
    const colRtX = colRhoX + 94;
    const colSpX = W - 12;
    parts.push(`<text x="${colEnvX + envPillW / 2}" y="${PAD.top - 9}" text-anchor="middle" font-size="14" font-weight="700" fill="#475569">${_t("处理器", "CPU")}</text>`);
    parts.push(`<text x="${colMedX + 86}" y="${PAD.top - 9}" text-anchor="end" font-size="14" font-weight="700" fill="#475569">${_t("单机中位", "Host Med.")}</text>`);
    parts.push(`<text x="${colRhoX + 78}" y="${PAD.top - 9}" text-anchor="end" font-size="14" font-weight="700" fill="#475569">${_t("相对基准 ρ", "Ratio ρ")}</text>`);
    parts.push(`<text x="${colRtX + 86}" y="${PAD.top - 9}" text-anchor="end" font-size="14" font-weight="700" fill="#475569">${_t("单机实时", "Host RT")}</text>`);
    parts.push(`<text x="${colSpX}" y="${PAD.top - 9}" text-anchor="end" font-size="14" font-weight="700" fill="#475569">${_t("SP 分", "SP")}</text>`);

    algos.forEach((a, idx) => {
      const y = PAD.top + idx * rowH;
      const yc = y + rowH / 2;
      const isSel = a.slug === SP_STATE.algoId;
      if (isSel) {
        parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" rx="4" fill="#2563eb" fill-opacity="0.10"/>`);
      } else if (idx % 2 === 1) {
        parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" rx="4" fill="#1f2328" fill-opacity="0.02"/>`);
      }

      parts.push(`<text x="${PAD.left - 8}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="${isSel ? 750 : 550}" fill="${isSel ? "#111827" : "#374151"}">${esc(a.name)}</text>`);

      const er = effRatio(a);
      const val = er.ratio;
      if (!a.evaluated_count || val === null || val === undefined || val <= 0) {
        parts.push(`<rect x="${PAD.left + 8}" y="${y + 4}" width="${PW - 16}" height="${rowH - 8}" rx="4" fill="#f1f5f9" stroke="#e2e8f0" stroke-width="0.8"/>`);
        parts.push(`<text x="${PAD.left + PW / 2}" y="${yc + 4.5}" text-anchor="middle" font-size="13.5" fill="#64748b" font-weight="600">${_t("未测评 SP 计算速度探针", "SP speed probes not evaluated")}</text>`);
      } else {
        const xEnd = sx(val);
        const col = spColor(a.sp_score);
        const isDerBar = er.derived;
        parts.push(`<rect x="${PAD.left}" y="${yc - 6}" width="${Math.max(4, xEnd - PAD.left).toFixed(1)}" height="12" rx="3" fill="${col}" fill-opacity="${isDerBar ? "0.46" : "0.72"}"${isDerBar ? ` stroke="${col}" stroke-width="1" stroke-dasharray="3 2"` : ""}/>`);
        parts.push(`<circle cx="${xEnd.toFixed(1)}" cy="${yc}" r="4.5" fill="${col}" stroke="#ffffff" stroke-width="1"/>`);
      }

      const pc = cpuPillColors(a.host_cpu);
      parts.push(`<rect x="${colEnvX}" y="${yc - 10}" width="${envPillW}" height="20" rx="5" fill="${pc.bg}" stroke="${pc.bd}" stroke-width="0.9"/>`);
      parts.push(`<text x="${colEnvX + envPillW / 2}" y="${yc + 4}" text-anchor="middle" font-size="11.5" font-weight="650" fill="${pc.fg}">${esc(cpuBadgeText(a))}</text>`);

      const medTxt = a.median_ms_per_s !== null && a.median_ms_per_s !== undefined ? `${a.median_ms_per_s.toFixed(4)} ms/s` : "—";
      const rhoTxt = er.ratio !== null ? `${er.derived ? "~" : ""}${er.ratio.toFixed(2)}x${er.derived ? "*" : ""}` : "—";
      const rtTxt = a.realtime_factor !== null && a.realtime_factor !== undefined ? `${Math.round(a.realtime_factor).toLocaleString()}x` : "—";
      const spTxt = a.sp_score !== null && a.sp_score !== undefined ? a.sp_score.toFixed(1) : "—";

      parts.push(`<text x="${colMedX + 86}" y="${yc + 5}" text-anchor="end" font-size="13.5" fill="#334155" style="font-variant-numeric:tabular-nums">${medTxt}</text>`);
      parts.push(`<text x="${colRhoX + 78}" y="${yc + 5}" text-anchor="end" font-size="13.5" fill="${er.derived ? "#64748b" : "#334155"}" style="font-variant-numeric:tabular-nums">${rhoTxt}</text>`);
      parts.push(`<text x="${colRtX + 86}" y="${yc + 5}" text-anchor="end" font-size="13.5" fill="#475569" style="font-variant-numeric:tabular-nums">${rtTxt}</text>`);
      parts.push(`<text x="${colSpX}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="750" fill="${spColor(a.sp_score)}" style="font-variant-numeric:tabular-nums">${spTxt}</text>`);

      parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" fill="transparent" class="sp-orow" data-slug="${esc(a.slug)}" style="cursor:pointer"/>`);
    });

    parts.push(`</svg>`);
    wrap.innerHTML = parts.join("");

    const bdg = document.getElementById("sp-rank-badge");
    if (bdg) {
      const valid = algos.filter(a => a.sp_score !== null && a.sp_score !== undefined).length;
      const pN = SP_STATE.data.probes?.length || 33;
      bdg.textContent = _t(`已测评 ${valid} / ${algos.length} 款 · ${pN} 张段位探针`, `Evaluated ${valid} / ${algos.length} · ${pN} Dan probes`);
    }

    wrap.querySelectorAll(".sp-orow").forEach(el => {
      const a = algos.find(x => x.slug === el.dataset.slug);
      el.addEventListener("click", () => {
        SP_STATE.algoId = a.slug;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(a.id, true);
        renderSpAll();
      });
      el.addEventListener("mouseenter", evt => {
        const er = effRatio(a);
        const rhoTip = er.ratio !== null
          ? (er.derived
            ? _t(`~${er.ratio.toFixed(2)}x（由绝对口径 SP 折算）`, `~${er.ratio.toFixed(2)}x (derived from abs. SP)`)
            : `${er.ratio.toFixed(2)}x`)
          : "—";
        showSpTip(evt, `
          <div class="tt-name">${esc(a.name)}</div>
          <div class="tt-sub">${_t(`SP 得分 ${a.sp_score !== null && a.sp_score !== undefined ? a.sp_score.toFixed(2) : "—"} · 覆盖 ${a.evaluated_count} 张探针`, `SP ${a.sp_score !== null && a.sp_score !== undefined ? a.sp_score.toFixed(2) : "—"} · ${a.evaluated_count} probes`)}</div>
          <div class="tt-row"><span>${_t("测试处理器", "CPU")}</span><strong>${esc(cpuFullText(a))}</strong></div>
          <div class="tt-row"><span>${_t("中位耗时", "Median Time")}</span><strong>${a.median_ms_per_s !== null ? a.median_ms_per_s.toFixed(4) + " ms/s" : "—"}</strong></div>
          <div class="tt-row"><span>${_t("P95 / 最慢谱面", "P95 / Slowest")}</span><strong>${a.p95_ms_per_s !== null ? a.p95_ms_per_s.toFixed(4) + " / " + a.max_ms_per_s.toFixed(4) + " ms/s" : "—"}</strong></div>
          <div class="tt-row"><span>${_t("相对基准 (MinaCalc 0.72.3)", "vs Baseline (MinaCalc 0.72.3)")}</span><strong>${rhoTip}</strong></div>
          <div class="tt-row"><span>${_t("全套 Standard 耗时", "Full Standard Suite Time")}</span><strong>${a.duration_seconds !== null ? a.duration_seconds.toFixed(1) + " s" : "—"}</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveSpTip);
      el.addEventListener("mouseleave", hideSpTip);
    });
  }

  function renderSpHill() {
    const wrap = document.getElementById("sp-chart-hill");
    if (!wrap || !SP_STATE.data) return;

    const W = 1240, H = 460;
    const PAD = { top: 34, right: 32, bottom: 54, left: 72 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;

    const xLo = Math.log10(0.5);
    const xHi = Math.log10(450);
    const sx = rho => PAD.left + ((clamp(Math.log10(Math.max(rho, 0.5)), xLo, xHi) - xLo) / (xHi - xLo)) * PW;
    const sy = sc => PAD.top + PH - (clamp(sc, 0, 100) / 100) * PH;

    const k = 100.0 / (SP_STATE.data.meta.anchor_score || 90.0) - 1.0;
    const gamma = SP_STATE.data.meta.anchor_gamma || 0.65;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    for (const tv of [0.5, 1, 2, 5, 10, 30, 100, 300]) {
      const px = sx(tv);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="${tv === 1 ? "#93c5fd" : "#f0ede6"}" stroke-width="${tv === 1 ? 1.2 : 1}" ${tv === 1 ? 'stroke-dasharray="4 3"' : ""}/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="14.5" fill="#646a73">${tv}x</text>`);
    }
    for (let yv = 0; yv <= 100; yv += 20) {
      const py = sy(yv);
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="${yv === 90 ? "#93c5fd" : "#f0ede6"}" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="14.5" fill="#646a73">${yv}</text>`);
    }

    // Hill theoretical curve
    const curvePts = [];
    for (let i = 0; i <= 140; i++) {
      const logR = xLo + (i / 140) * (xHi - xLo);
      const rho = Math.pow(10, logR);
      const sc = 100.0 / (1.0 + k * Math.pow(rho, gamma));
      curvePts.push(`${i === 0 ? "M" : "L"}${sx(rho).toFixed(1)},${sy(sc).toFixed(1)}`);
    }
    parts.push(`<path d="${curvePts.join(" ")}" fill="none" stroke="#64748b" stroke-width="2" stroke-opacity="0.6" stroke-dasharray="5 3"/>`);

    // Baseline anchor callout
    const ax = sx(1.0), ay = sy(90.0);
    parts.push(`<line x1="${PAD.left}" y1="${ay.toFixed(1)}" x2="${ax.toFixed(1)}" y2="${ay.toFixed(1)}" stroke="#2563eb" stroke-width="1.1" stroke-dasharray="3 3"/>`);
    parts.push(`<text x="${ax.toFixed(1)}" y="${PAD.top - 10}" text-anchor="middle" font-size="13.5" font-weight="650" fill="#1d4ed8">${_t("基准锚点（1.00x → 90.0 分）", "Baseline Anchor (1.00x → 90.0 pts)")}</text>`);

    const repSlugs = window.CAB_PICKER?.getFamilyBestSlugs?.() || new Set();
    const showAllLabels = SP_STATE.hillLabelMode === "all" || !repSlugs.size;

    const pts = SP_STATE.data.algorithms
      .map(a => ({ a, er: effRatio(a) }))
      .filter(x => x.er.ratio && x.a.sp_score !== null && x.a.sp_score !== undefined)
      .map(x => {
        const isSel = x.a.slug === SP_STATE.algoId;
        const isBaseRep = x.a.slug === "minacalc" || repSlugs.has(x.a.slug);
        const isRep = isSel || isBaseRep;
        return { a: x.a, er: x.er, px: sx(x.er.ratio), py: sy(x.a.sp_score), isSel, isBaseRep, isRep, showLbl: showAllLabels || isRep };
      });

    // Deterministic AABB label placement: place base labels first in fixed px order so clicking
    // any algorithm never moves existing labels; an extra non-rep selected label is placed last.
    const estW = txt => Math.max(40, txt.length * 8.0);
    const placedBoxes = [];
    const baseIdxs = pts.map((_, i) => i).filter(i => showAllLabels || pts[i].isBaseRep);
    const extraSelIdxs = pts.map((_, i) => i).filter(i => !showAllLabels && pts[i].isSel && !pts[i].isBaseRep);
    const labeledIdxs = [...baseIdxs, ...extraSelIdxs];
    const circleBoxes = pts.map(p => ({ x0: p.px - 9, x1: p.px + 9, y0: p.py - 9, y1: p.py + 9 }));
    const labelPos = new Array(pts.length).fill(null);

    function makeBox(x, y, anchor, w) {
      return { x0: anchor === "end" ? x - w : x, x1: anchor === "end" ? x : x + w, y0: y - 12, y1: y + 4 };
    }
    function overlaps(box, skipIdx, checkIdxs) {
      if (box.x0 < PAD.left + 4 || box.x1 > PAD.left + PW - 4 || box.y0 < PAD.top + 4 || box.y1 > PAD.top + PH - 4) return true;
      for (const b of placedBoxes) {
        if (!(box.x1 + 5 < b.x0 || box.x0 - 5 > b.x1 || box.y1 + 3 < b.y0 || box.y0 - 3 > b.y1)) return true;
      }
      for (const c of checkIdxs) {
        if (c === skipIdx) continue;
        const cb = circleBoxes[c];
        if (!(box.x1 + 3 < cb.x0 || box.x0 - 3 > cb.x1 || box.y1 + 2 < cb.y0 || box.y0 - 2 > cb.y1)) return true;
      }
      return false;
    }

    const baseOrder = [...baseIdxs].sort((i, j) => pts[i].px - pts[j].px);
    const placeOne = (i, rankIdx, checkIdxs) => {
      const p = pts[i];
      const w = estW(p.a.name);
      const preferAboveRight = p.px < PAD.left + PW * 0.78 && (rankIdx % 2 === 0 || p.px < PAD.left + PW * 0.25);
      const dirs = preferAboveRight
        ? [[14, -14, "start"], [16, 4.5, "start"], [-14, 22, "end"], [36, -28, "start"], [-16, 4.5, "end"]]
        : [[-14, 20, "end"], [-16, 4.5, "end"], [14, -14, "start"], [-36, 34, "end"], [16, 4.5, "start"]];
      let chosen = null;
      for (const dyOff of [0, -18, 18, -36, 36, -54, 54, -72, 72, -92, 92, -114, 114]) {
        for (const [dx, by, anch] of dirs) {
          const cx = p.px + dx, cy = p.py + by + dyOff;
          const box = makeBox(cx, cy, anch, w);
          if (!overlaps(box, i, checkIdxs)) {
            chosen = { x: cx, y: cy, anchor: anch, box };
            break;
          }
        }
        if (chosen) break;
      }
      if (!chosen) {
        const anch = p.px > PAD.left + PW * 0.65 ? "end" : "start";
        const fx = clamp(anch === "end" ? p.px - 12 : p.px + 12, anch === "end" ? PAD.left + w + 4 : PAD.left + 4, anch === "end" ? PAD.left + PW - 4 : PAD.left + PW - w - 4);
        const fy = clamp(p.py + 4.5, PAD.top + 16, PAD.top + PH - 6);
        chosen = { x: fx, y: fy, anchor: anch, box: makeBox(fx, fy, anch, w) };
      }
      labelPos[i] = { ...chosen, text: p.a.name };
      placedBoxes.push(chosen.box);
    };

    baseOrder.forEach((i, rankIdx) => placeOne(i, rankIdx, baseIdxs));
    extraSelIdxs.forEach((i, k) => placeOne(i, baseOrder.length + k, labeledIdxs));

    // Pass 1: leader lines for labeled points
    pts.forEach((p, i) => {
      const lp = labelPos[i];
      if (!lp) return;
      if (Math.hypot(lp.x - p.px, (lp.y - 4) - p.py) > 15) {
        parts.push(`<line x1="${p.px.toFixed(1)}" y1="${p.py.toFixed(1)}" x2="${lp.x.toFixed(1)}" y2="${(lp.y - 4).toFixed(1)}" stroke="${p.isSel ? "#475569" : "#cbd5e1"}" stroke-width="${p.isSel ? 1.3 : 1}" class="sp-hline" data-slug="${esc(p.a.slug)}"/>`);
      }
    });

    // Pass 2: unlabeled background dots first, then representative dots, then selected dot
    pts.filter(p => !p.showLbl).forEach(p => {
      const col = spColor(p.a.sp_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="4.5" fill="${col}" fill-opacity="0.42" stroke="#ffffff" stroke-width="0.9" class="sp-hpt" data-slug="${esc(p.a.slug)}" style="cursor:pointer"/>`);
    });
    pts.filter(p => p.showLbl && !p.isSel).forEach(p => {
      const col = spColor(p.a.sp_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="6.5" fill="${col}" fill-opacity="0.92" stroke="#ffffff" stroke-width="1.4" class="sp-hpt" data-slug="${esc(p.a.slug)}" style="cursor:pointer"/>`);
    });
    pts.filter(p => p.isSel).forEach(p => {
      const col = spColor(p.a.sp_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="9" fill="${col}" fill-opacity="0.96" stroke="#111827" stroke-width="2.4" class="sp-hpt" data-slug="${esc(p.a.slug)}" style="cursor:pointer"/>`);
    });
    parts.push(`<circle id="sp-hill-pulse" class="hover-pulse-ring" cx="0" cy="0" r="6" stroke="#2563eb" style="display:none"/>`);

    // Pass 3: labels on top (fixed font-size so selection never shifts layout)
    pts.forEach((p, i) => {
      const lp = labelPos[i];
      if (!lp) return;
      parts.push(`<text x="${lp.x.toFixed(1)}" y="${lp.y.toFixed(1)}" text-anchor="${lp.anchor}" font-size="13.5" font-weight="${p.isSel ? 750 : 550}" fill="${p.isSel ? "#0f172a" : "#374151"}" class="sp-hpt" data-slug="${esc(p.a.slug)}" style="cursor:pointer;paint-order:stroke;stroke:#ffffff;stroke-width:3.5px;stroke-linejoin:round">${esc(lp.text)}</text>`);
    });

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="15" font-weight="600" fill="#4b5563">${_t("相对基准倍率 ρ = v_algo / v_MinaCalc（对数刻度）", "Relative Ratio ρ = v_algo / v_MinaCalc (log scale)")}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="20" text-anchor="middle" font-size="15" font-weight="600" fill="#4b5563">${_t("SP 计算速度得分 (0–100)", "SP Computation Speed Score (0–100)")}</text>`);
    parts.push(`</svg>`);
    wrap.innerHTML = parts.join("");

    const pulseRing = wrap.querySelector("#sp-hill-pulse");
    const setHillHover = (slug, on) => {
      wrap.querySelectorAll(".sp-hpt.is-hover, .sp-hline.is-hover").forEach(n => n.classList.remove("is-hover"));
      if (!on) {
        if (pulseRing) pulseRing.style.display = "none";
        return;
      }
      const p = pts.find(x => x.a.slug === slug);
      wrap.querySelectorAll(`.sp-hpt[data-slug="${CSS.escape(slug)}"], .sp-hline[data-slug="${CSS.escape(slug)}"]`).forEach(n => n.classList.add("is-hover"));
      if (pulseRing && p) {
        pulseRing.setAttribute("cx", p.px.toFixed(1));
        pulseRing.setAttribute("cy", p.py.toFixed(1));
        pulseRing.setAttribute("r", p.isSel ? "9" : (p.showLbl ? "6.5" : "5"));
        pulseRing.setAttribute("stroke", spColor(p.a.sp_score));
        pulseRing.style.display = "";
      }
    };

    wrap.querySelectorAll(".sp-hpt").forEach(el => {
      const p = pts.find(x => x.a.slug === el.dataset.slug);
      el.addEventListener("click", () => {
        SP_STATE.algoId = p.a.slug;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(p.a.id, true);
        renderSpAll();
      });
      el.addEventListener("mouseenter", evt => {
        setHillHover(p.a.slug, true);
        const rhoStr = `${p.er.derived ? "~" : ""}${p.er.ratio.toFixed(2)}x${p.er.derived ? "*" : ""}`;
        showSpTip(evt, `
          <div class="tt-name">${esc(p.a.name)}</div>
          <div class="tt-sub">${_t(`SP ${p.a.sp_score.toFixed(2)} 分 · ρ = ${rhoStr}`, `SP ${p.a.sp_score.toFixed(2)} pts · ρ = ${rhoStr}`)}</div>
          <div class="tt-row"><span>${_t("测试处理器", "CPU")}</span><strong>${esc(cpuBadgeText(p.a))}</strong></div>
          <div class="tt-row"><span>${_t("中位单位耗时", "Median Normalized Time")}</span><strong>${p.a.median_ms_per_s.toFixed(4)} ms/s</strong></div>
          <div class="tt-row"><span>${_t("实时倍率", "Realtime Factor")}</span><strong>${Math.round(p.a.realtime_factor).toLocaleString()}x</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveSpTip);
      el.addEventListener("mouseleave", () => {
        setHillHover(p.a.slug, false);
        hideSpTip();
      });
    });
  }

  function renderSpProbes() {
    const wrap = document.getElementById("sp-chart-probes");
    const detail = document.getElementById("sp-detail-box");
    const titleEl = document.getElementById("sp-probes-title");
    const badgeEl = document.getElementById("sp-probes-badge");
    const algo = getSpAlgo();
    if (!wrap || !algo || !SP_STATE.data) return;

    const pN = SP_STATE.data.probes?.length || 33;
    if (titleEl) titleEl.textContent = _t(`C. ${algo.name}：${pN} 张段位探针耗时分布`, `C. ${algo.name}: ${pN} Dan Course Probes Timing`);
    if (badgeEl) badgeEl.textContent = algo.evaluated_count
      ? _t(`${algo.evaluated_count} / ${pN} 张 · 实时 ${Math.round(algo.realtime_factor || 0).toLocaleString()}x`, `${algo.evaluated_count} / ${pN} · RT ${Math.round(algo.realtime_factor || 0).toLocaleString()}x`)
      : _t("未测", "N/A");

    if (detail) {
      detail.innerHTML = algo.evaluated_count
        ? `<div class="detail-grid">
            <div class="detail-kv"><span>${_t("测试处理器：", "CPU: ")}</span><strong>${esc(cpuFullText(algo))}</strong></div>
            <div class="detail-kv"><span>${_t("中位耗时：", "Median: ")}</span><strong>${algo.median_ms_per_s.toFixed(4)} ms/s</strong></div>
            <div class="detail-kv"><span>${_t("平均耗时：", "Average: ")}</span><strong>${algo.avg_ms_per_s.toFixed(4)} ms/s</strong></div>
            <div class="detail-kv"><span>${_t("P95 / 最慢谱面：", "P95 / Slowest: ")}</span><strong>${algo.p95_ms_per_s.toFixed(4)} / ${algo.max_ms_per_s.toFixed(4)} ms/s</strong></div>
            <div class="detail-kv"><span>${_t("全量基准总耗时：", "Full Benchmark Time: ")}</span><strong>${algo.duration_seconds !== null ? algo.duration_seconds.toFixed(1) + " s" : "—"}</strong></div>
          </div>`
        : `<div style="color:var(--muted)">${_t(`${esc(algo.name)} 未运行 ${pN} 张段位计算速度探针。`, `${esc(algo.name)} was not evaluated on the ${pN} Dan speed probes.`)}</div>`;
    }

    const samples = (algo.samples || []).filter(([pidx]) => Boolean(SP_STATE.data.probes[pidx]));

    if (!samples.length) {
      const msg = algo.evaluated_count
        ? _t(`${algo.name} 共测得 ${algo.evaluated_count} 张探针（中位 ${algo.median_ms_per_s.toFixed(4)} ms/s，SP ${algo.sp_score?.toFixed(1)}），未附带逐谱面 CSV 明细`, `${algo.name} evaluated ${algo.evaluated_count} probes (median ${algo.median_ms_per_s.toFixed(4)} ms/s, SP ${algo.sp_score?.toFixed(1)}), without per-chart CSV breakdown`)
        : _t(`${algo.name} 未评测 SP 计算速度探针`, `${algo.name} has no SP speed probe data`);
      wrap.innerHTML = `<div style="padding:90px 24px;text-align:center;color:var(--muted);font-size:15px;background:#fafaf8;border:1px dashed var(--border);border-radius:10px">${esc(msg)}</div>`;
      return;
    }

    const isDanOrder = SP_STATE.probeX === "idx";
    const W = 1240, H = isDanOrder ? 406 : 390;
    const PAD = { top: 28, right: 28, bottom: isDanOrder ? 60 : 52, left: 76 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;

    const danAxisProbes = [...SP_STATE.data.probes]
      .sort((a, b) => ((a.group === "LN Dan v2" ? 1 : 0) - (b.group === "LN Dan v2" ? 1 : 0)) || (a.expected - b.expected) || (a.notes - b.notes));
    const danRankByIdx = new Map();
    danAxisProbes.forEach((pr, rank) => danRankByIdx.set(pr.idx, rank));

    const danTickLabel = pr => {
      const s = pr.short_name || "";
      if (pr.group === "LN Dan v2") {
        const m = s.match(/(\d+)/);
        return m ? `L${m[1]}` : s;
      }
      if (s.includes("INTRO-1st")) return "I1";
      if (s.includes("INTRO-2nd")) return "I2";
      if (s.includes("INTRO-3rd")) return "I3";
      if (s.includes("ALPHA")) return "α";
      if (s.includes("BETA")) return "β";
      if (s.includes("GAMMA")) return "γ";
      if (s.includes("DELTA")) return "δ";
      if (s.includes("EPSILON")) return "ε";
      const m = s.match(/(\d+)/);
      return m ? m[1] : s;
    };

    const pts = samples.map(([pidx, msPerS, totMs]) => {
      const pr = SP_STATE.data.probes[pidx];
      const xv = SP_STATE.probeX === "notes"
        ? pr.notes
        : (SP_STATE.probeX === "nps" ? pr.nps : (danRankByIdx.get(pr.idx) ?? 0));
      const yv = SP_STATE.probeY === "total_ms" ? totMs : msPerS;
      return { pr, msPerS, totMs, xv, yv };
    });

    const xVals = pts.map(p => p.xv);
    const yVals = pts.map(p => p.yv);
    const xMin = isDanOrder ? -0.6 : Math.min(...xVals) * 0.92;
    const xMax = isDanOrder ? Math.max(0.6, danAxisProbes.length - 0.4) : Math.max(...xVals) * 1.05;
    const yMax = Math.max(1e-4, Math.max(...yVals) * 1.12);

    const sx = v => PAD.left + ((v - xMin) / Math.max(xMax - xMin, 1e-6)) * PW;
    const sy = v => PAD.top + PH - (clamp(v, 0, yMax) / yMax) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    if (isDanOrder) {
      const firstLn = danAxisProbes.findIndex(pr => pr.group === "LN Dan v2");
      const hasRf = danAxisProbes.some(pr => pr.group !== "LN Dan v2");
      const hasLn = firstLn >= 0;
      if (hasRf && hasLn) {
        const splitX = sx(firstLn - 0.5);
        parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${(splitX - PAD.left).toFixed(1)}" height="${PH}" fill="#fff7ed" fill-opacity="0.55"/>`);
        parts.push(`<rect x="${splitX.toFixed(1)}" y="${PAD.top}" width="${(PAD.left + PW - splitX).toFixed(1)}" height="${PH}" fill="#eff6ff" fill-opacity="0.55"/>`);
        parts.push(`<line x1="${splitX.toFixed(1)}" y1="${PAD.top}" x2="${splitX.toFixed(1)}" y2="${PAD.top + PH}" stroke="#94a3b8" stroke-width="1.3" stroke-dasharray="5 3"/>`);
      }
      danAxisProbes.forEach((pr, rank) => {
        const px = sx(rank);
        const isLn = pr.group === "LN Dan v2";
        parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="0.9"/>`);
        parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 18}" text-anchor="middle" font-size="12" font-weight="600" fill="${isLn ? "#1d4ed8" : "#c2410c"}">${esc(danTickLabel(pr))}</text>`);
        if (rank === 0 || pr.expected % 5 === 0 || (firstLn >= 0 && rank === firstLn)) {
          parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 33}" text-anchor="middle" font-size="10.5" fill="#64748b">${pr.expected}</text>`);
        }
      });
    } else {
      for (let k = 0; k <= 4; k++) {
        const xv = xMin + (k / 4) * (xMax - xMin);
        const px = sx(xv);
        parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
        const xTxt = SP_STATE.probeX === "notes" ? `${(xv / 1000).toFixed(1)}k` : xv.toFixed(0);
        parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="14.5" fill="#646a73">${xTxt}</text>`);
      }
    }
    for (let k = 0; k <= 4; k++) {
      const yv = (k / 4) * yMax;
      const py = sy(yv);
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      const yTxt = SP_STATE.probeY === "total_ms" ? `${yv.toFixed(0)}` : (yMax >= 1 ? yv.toFixed(2) : yv.toFixed(3));
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="14.5" fill="#646a73">${yTxt}</text>`);
    }

    // Median reference horizontal line
    const medLineY = SP_STATE.probeY === "total_ms" ? null : sy(algo.median_ms_per_s);
    if (medLineY !== null && medLineY >= PAD.top && medLineY <= PAD.top + PH) {
      parts.push(`<line x1="${PAD.left}" y1="${medLineY.toFixed(1)}" x2="${PAD.left + PW}" y2="${medLineY.toFixed(1)}" stroke="#475569" stroke-width="1.2" stroke-dasharray="4 3"/>`);
      parts.push(`<text x="${PAD.left + PW - 6}" y="${(medLineY - 6).toFixed(1)}" text-anchor="end" font-size="13" font-weight="650" fill="#334155">${_t("中位", "Median")} ${algo.median_ms_per_s.toFixed(4)} ms/s</text>`);
    }

    pts.forEach((p, idx) => {
      const col = p.pr.group === "LN Dan v2" ? "#2563eb" : "#ea580c";
      const px = sx(p.xv), py = sy(p.yv);
      parts.push(`<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="6" fill="${col}" fill-opacity="0.82" stroke="#ffffff" stroke-width="1.2" class="sp-ppt" data-pidx="${idx}" style="cursor:pointer"/>`);
    });

    const xLabel = SP_STATE.probeX === "notes"
      ? _t("谱面总音符数 Notes", "Total Notes")
      : (SP_STATE.probeX === "nps"
        ? _t("平均音符密度 NPS", "Average Density (NPS)")
        : _t("按段位 ND 升序排列（左侧 REFORM 纯米段位 · 右侧 LN Dan v2）", "Ordered by Dan ND (Left: REFORM Rice · Right: LN Dan v2)"));
    const yLabel = SP_STATE.probeY === "total_ms"
      ? _t("谱面计算总耗时（ms）", "Total Chart Runtime (ms)")
      : _t("单位耗时（ms/s 音频时长）", "Normalized Time (ms/s audio)");
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="14.5" font-weight="600" fill="#4b5563">${xLabel}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="15" font-weight="600" fill="#4b5563">${yLabel}</text>`);
    parts.push(`</svg>`);
    wrap.innerHTML = parts.join("");

    wrap.querySelectorAll(".sp-ppt").forEach(el => {
      const p = pts[parseInt(el.dataset.pidx, 10)];
      el.addEventListener("mouseenter", evt => {
        showSpTip(evt, `
          <div class="tt-name">${esc(p.pr.short_name)}</div>
          <div class="tt-sub">${esc(p.pr.group)} · ND ${p.pr.expected} · ${p.pr.duration_s.toFixed(0)}s · ${p.pr.notes.toLocaleString()} ${_t("个音符", "notes")} (${p.pr.nps.toFixed(1)} NPS)</div>
          <div class="tt-row"><span>${_t("单位耗时", "Normalized Time")}</span><strong>${p.msPerS.toFixed(4)} ms/s</strong></div>
          <div class="tt-row"><span>${_t("谱面总耗时", "Total Runtime")}</span><strong>${p.totMs.toFixed(2)} ms</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveSpTip);
      el.addEventListener("mouseleave", hideSpTip);
    });
  }

  function renderSpAll() {
    updateSpSideStat();
    renderSpRank();
    renderSpHill();
    renderSpProbes();
  }

  function initSpUI(data) {
    SP_STATE.data = data;
    SP_STATE.loaded = true;

    const sel = document.getElementById("sp-algo-select");
    if (sel) {
      sel.innerHTML = "";
      for (const a of data.algorithms) {
        const opt = document.createElement("option");
        opt.value = a.slug;
        opt.textContent = a.name;
        sel.appendChild(opt);
      }
      const curSlug = window.CAB_PICKER?.getSlug?.() || "xdc1";
      SP_STATE.algoId = data.algorithms.some(a => a.slug === curSlug) ? curSlug : data.algorithms[0].slug;
      sel.value = SP_STATE.algoId;
      sel.addEventListener("change", () => {
        SP_STATE.algoId = sel.value;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(sel.value, false);
        renderSpAll();
      });
    }

    if (window.CAB_PICKER?.registerExtra) {
      window.CAB_PICKER.registerExtra("sp", data.algorithms);
    }

    const xSel = document.getElementById("sp-probe-x");
    if (xSel) {
      xSel.addEventListener("change", () => {
        SP_STATE.probeX = xSel.value;
        renderSpProbes();
      });
    }
    const ySel = document.getElementById("sp-probe-y");
    if (ySel) {
      ySel.addEventListener("change", () => {
        SP_STATE.probeY = ySel.value;
        renderSpProbes();
      });
    }

    document.querySelectorAll("#sp-hill-label-mode .toggle-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        SP_STATE.hillLabelMode = btn.dataset.mode || "rep";
        document.querySelectorAll("#sp-hill-label-mode .toggle-btn").forEach(b => b.classList.toggle("active", b === btn));
        renderSpHill();
      });
    });

    window.addEventListener("tab-reset", evt => {
      if (evt.detail?.tab !== "sp") return;
      SP_STATE.probeX = "notes";
      SP_STATE.probeY = "ms_per_s";
      SP_STATE.hillLabelMode = "rep";
      if (xSel) xSel.value = "notes";
      if (ySel) ySel.value = "ms_per_s";
      document.querySelectorAll("#sp-hill-label-mode .toggle-btn").forEach(b => b.classList.toggle("active", b.dataset.mode === "rep"));
      renderSpAll();
    });

    window.addEventListener("cab:lang-change", () => {
      if (!SP_STATE.loaded) return;
      renderSpAll();
    });

    window.addEventListener("cab:landscape-ready", () => {
      if (!SP_STATE.loaded) return;
      renderSpHill();
    });

    renderSpAll();
  }

  async function ensureLoaded() {
    if (SP_STATE.loaded || SP_STATE.loading) return;
    SP_STATE.loading = true;
    try {
      const res = await fetch("sp_data.json?v=20261220b");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      initSpUI(d);
    } catch (err) {
      const banner = document.getElementById("error-banner");
      if (banner) {
        banner.style.display = "block";
        banner.textContent = _t(`无法加载 sp_data.json（${err.message}）`, `Failed to load sp_data.json (${err.message})`);
      }
    } finally {
      SP_STATE.loading = false;
    }
  }

  window.addEventListener("tab-activated", evt => {
    if (evt.detail?.tab === "sp") ensureLoaded();
  });

  if (window.location.hash === "#sp") {
    ensureLoaded();
  }
})();
