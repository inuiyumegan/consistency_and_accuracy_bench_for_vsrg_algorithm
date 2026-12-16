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
  const PAT_LIST = ["jack", "tech", "speed", "stamina", "Unsigned"];

  const S2 = {
    loaded: false,
    loading: false,
    data: null,
    asln: {
      algoId: "xdc1",
      sort: "asln_desc",      // "asln_desc" | "rstar_dev" | "cab_desc"
      gateFilter: "all",      // "all" | "no_bf" | "cliffs_only"
      metric: "rstar",        // "rstar" | "rel_pct"
      patFilter: "all",
    },
    aj: {
      algoId: "koishi",
      quadY: "rstar",         // "rstar" | "abs_dev"
      metric: "rstar",        // "rstar" | "rel_pct"
      xAxis: "expected",      // "expected" | "span"
      patFilter: "all",
      labelMode: "rep",       // "rep" | "all"
    },
  };

  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function lerpHex(hexA, hexB, t) {
    t = clamp(t, 0, 1);
    const a = [parseInt(hexA.slice(1,3),16), parseInt(hexA.slice(3,5),16), parseInt(hexA.slice(5,7),16)];
    const b = [parseInt(hexB.slice(1,3),16), parseInt(hexB.slice(3,5),16), parseInt(hexB.slice(5,7),16)];
    return `rgb(${Math.round(a[0]+(b[0]-a[0])*t)},${Math.round(a[1]+(b[1]-a[1])*t)},${Math.round(a[2]+(b[2]-a[2])*t)})`;
  }

  function scoreColor(score) {
    if (score === null || score === undefined) return "#9ca3af";
    if (score < 45) return lerpHex("#dc2626", "#f59e0b", clamp(score / 45, 0, 1));
    return lerpHex("#f59e0b", "#16a34a", clamp((score - 45) / 50, 0, 1));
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

  function getAlgo(id) {
    return S2.data.algorithms.find(a => a.id === id) || S2.data.algorithms[0];
  }

  function pctQuantile(arr, q) {
    if (!arr.length) return 0;
    const s = [...arr].sort((a, b) => a - b);
    const idx = clamp((s.length - 1) * q, 0, s.length - 1);
    const lo = Math.floor(idx), hi = Math.ceil(idx);
    return s[lo] + (s[hi] - s[lo]) * (idx - lo);
  }

  // ==================== TAB 3: ASLN ====================

  function aslnFilteredAlgos() {
    let list = [...S2.data.algorithms];
    if (S2.asln.gateFilter === "no_bf") {
      list = list.filter(a => !a.asln.is_brute_force && a.asln.rstar_coverage > 0);
    } else if (S2.asln.gateFilter === "cliffs_only") {
      list = list.filter(a => a.asln.cliff_count > 0);
    }
    if (S2.asln.sort === "asln_desc") {
      list.sort((a, b) => (b.asln_score ?? -1) - (a.asln_score ?? -1));
    } else if (S2.asln.sort === "rstar_dev") {
      list.sort((a, b) => {
        const da = a.asln.rstar_median ? Math.abs(a.asln.rstar_median - 1.0) : -1;
        const db = b.asln.rstar_median ? Math.abs(b.asln.rstar_median - 1.0) : -1;
        return db - da;
      });
    } else {
      list.sort((a, b) => (b.total ?? -1) - (a.total ?? -1));
    }
    return list;
  }

  function renderAslnOverview() {
    const algos = aslnFilteredAlgos();
    const cur = getAlgo(S2.asln.algoId);

    const W = 1200;
    const rowH = 29;
    const PAD = { top: 32, right: 425, bottom: 48, left: 268 };
    const PW = W - PAD.left - PAD.right;
    const PH = Math.max(algos.length * rowH, 60);
    const H = PAD.top + PH + PAD.bottom;

    const xMin = 0.88, xMax = 1.32;
    const sx = v => PAD.left + ((clamp(v, xMin, xMax) - xMin) / (xMax - xMin)) * PW;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    // Green tolerance band [0.90, 1.10] & 1.00 baseline
    const gx0 = sx(0.90), gx1 = sx(1.10), x10 = sx(1.00);
    parts.push(`<rect x="${gx0.toFixed(1)}" y="${PAD.top}" width="${(gx1 - gx0).toFixed(1)}" height="${PH}" fill="#16a34a" fill-opacity="0.07"/>`);
    for (let xv = 0.90; xv <= 1.31; xv += 0.05) {
      const px = sx(xv);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${xv.toFixed(2)}</text>`);
    }
    parts.push(`<line x1="${x10.toFixed(1)}" y1="${PAD.top}" x2="${x10.toFixed(1)}" y2="${PAD.top + PH}" stroke="#334155" stroke-width="1.2" stroke-dasharray="4 3"/>`);
    parts.push(`<text x="${x10.toFixed(1)}" y="${PAD.top - 9}" text-anchor="middle" font-size="14.5" font-weight="650" fill="#334155">${_t("目标 1.00倍速（无虚高）", "Target 1.00x (No Inflation)")}</text>`);
    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 6}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("49~59ms 短面注入等效倍速 r*_sln（P10–P90 / IQR / 中位数）", "49–59ms Short LN Equivalent Rate r*_sln (P10–P90 / IQR / Median)")}</text>`);

    // Right columns headers
    const hoX = PAD.left + PW + 16;
    const cliffX = hoX + 142;
    const scoreX = W - 12;
    parts.push(`<text x="${hoX}" y="${PAD.top - 9}" font-size="14.5" font-weight="700" fill="#475569">${_t("HO 长键响应 %", "HO LN Resp. %")}</text>`);
    parts.push(`<text x="${cliffX}" y="${PAD.top - 9}" font-size="14.5" font-weight="700" fill="#475569">${_t("40–145ms 断崖", "40–145ms Cliffs")}</text>`);
    parts.push(`<text x="${scoreX}" y="${PAD.top - 9}" text-anchor="end" font-size="14.5" font-weight="700" fill="#475569">ASLN</text>`);

    algos.forEach((a, idx) => {
      const y = PAD.top + idx * rowH;
      const yc = y + rowH / 2;
      const isSel = a.id === S2.asln.algoId;
      const asln = a.asln;

      if (isSel) {
        parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" rx="4" fill="#1f2328" fill-opacity="0.065"/>`);
      }

      parts.push(`<text x="${PAD.left - 8}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="${isSel ? 750 : 550}" fill="${isSel ? "#111827" : "#374151"}">${esc(a.name)}</text>`);

      if (asln.is_brute_force || !asln.rstar_coverage) {
        const msg = asln.is_brute_force
          ? _t("无长键响应（HO = 0%）", "LN-Blind (HO = 0%)")
          : _t("未测评短面探针（覆盖率为 0）", "Short LN probes not evaluated");
        parts.push(`<rect x="${PAD.left + 8}" y="${y + 3}" width="${PW - 16}" height="${rowH - 6}" rx="4" fill="#f1f5f9" stroke="#e2e8f0" stroke-width="0.8"/>`);
        parts.push(`<text x="${PAD.left + PW / 2}" y="${yc + 4.5}" text-anchor="middle" font-size="14" fill="#64748b" font-weight="600">${msg}</text>`);
      } else if (asln.rstar_q) {
        const [p10, p25, p50, p75, p90] = asln.rstar_q;
        const barCol = scoreColor(a.asln_score);
        // P10-P90 whisker
        parts.push(`<line x1="${sx(p10).toFixed(1)}" y1="${yc}" x2="${sx(p90).toFixed(1)}" y2="${yc}" stroke="#94a3b8" stroke-width="1.5"/>`);
        // IQR box
        const bx0 = sx(p25), bx1 = sx(p75);
        parts.push(`<rect x="${bx0.toFixed(1)}" y="${(yc - 5).toFixed(1)}" width="${Math.max(2, bx1 - bx0).toFixed(1)}" height="10" rx="2.5" fill="${barCol}" fill-opacity="0.45" stroke="${barCol}" stroke-width="1.1"/>`);
        // Median diamond
        const mx = sx(p50);
        parts.push(`<polygon points="${mx},${yc - 5.5} ${mx + 4.5},${yc} ${mx},${yc + 5.5} ${mx - 4.5},${yc}" fill="${barCol}" stroke="#111827" stroke-width="0.9"/>`);
        if (p90 > xMax) {
          parts.push(`<rect x="${PAD.left + PW - 60}" y="${yc - 9}" width="58" height="18" rx="4" fill="#ffffff" fill-opacity="0.92"/>`);
          parts.push(`<text x="${PAD.left + PW - 5}" y="${yc + 5}" text-anchor="end" font-size="14" fill="#b91c1c" font-weight="700">${_rate(p90)}→</text>`);
        }
      }

      // HO bar (0..30%)
      const hoVal = asln.ho_delta_pct ?? 0;
      const hoMaxW = 72;
      const hoFillW = clamp(hoVal / 30, 0, 1) * hoMaxW;
      const tauX = hoX + (5 / 30) * hoMaxW;
      parts.push(`<rect x="${hoX}" y="${yc - 6}" width="${hoMaxW}" height="12" rx="2.5" fill="#f1f5f9"/>`);
      if (hoVal > 0) {
        parts.push(`<rect x="${hoX}" y="${yc - 6}" width="${Math.max(2, hoFillW).toFixed(1)}" height="12" rx="2.5" fill="${hoVal >= 5 ? "#0284c7" : "#f59e0b"}" fill-opacity="0.75"/>`);
      }
      parts.push(`<line x1="${tauX.toFixed(1)}" y1="${yc - 7.5}" x2="${tauX.toFixed(1)}" y2="${yc + 7.5}" stroke="#64748b" stroke-width="0.9" stroke-dasharray="2 2"/>`);
      parts.push(`<text x="${hoX + hoMaxW + 8}" y="${yc + 5}" text-anchor="start" font-size="14" font-weight="650" fill="${hoVal <= 0.1 ? "#b91c1c" : "#0f172a"}" style="font-variant-numeric:tabular-nums">${asln.ho_delta_pct !== null && asln.ho_delta_pct !== undefined ? hoVal.toFixed(1) + "%" : "—"}</text>`);

      // Cliff pill
      if (asln.cliff_count > 0 && asln.cliffs.length) {
        const c0 = asln.cliffs[0];
        const cTxt = `${asln.cliff_count}@${Math.round(c0.b_ms)}-${Math.round(c0.a_ms)}ms`;
        parts.push(`<rect x="${cliffX}" y="${yc - 10}" width="136" height="20" rx="10" fill="#fef2f2" stroke="#fca5a5" stroke-width="0.9"/>`);
        parts.push(`<text x="${cliffX + 68}" y="${yc + 5}" text-anchor="middle" font-size="14" font-weight="700" fill="#b91c1c">${cTxt}</text>`);
      } else {
        const noCliffCol = asln.is_brute_force || !asln.rstar_coverage ? "#64748b" : "#15803d";
        const noCliffTxt = asln.is_brute_force ? _t("无响应", "LN-Blind") : (!asln.rstar_coverage ? _t("未测", "N/A") : _t("0 断崖", "0 cliffs"));
        parts.push(`<text x="${cliffX + 48}" y="${yc + 5}" text-anchor="middle" font-size="14.5" font-weight="600" fill="${noCliffCol}">${noCliffTxt}</text>`);
      }

      // ASLN score
      const sc = a.asln_score;
      parts.push(`<text x="${scoreX}" y="${yc + 5}" text-anchor="end" font-size="15" font-weight="750" fill="${scoreColor(sc)}">${sc !== null && sc !== undefined ? sc.toFixed(1) : "—"}</text>`);

      // Row click/hover hitbox
      parts.push(`<rect x="4" y="${y}" width="${W - 8}" height="${rowH}" fill="transparent" class="asln-orow" data-algo="${esc(a.id)}" style="cursor:pointer"/>`);
    });

    parts.push(`</svg>`);
    const wrap = document.getElementById("asln-chart-overview");
    wrap.innerHTML = parts.join("");

    document.getElementById("asln-overview-badge").textContent = _t(
      `已选中 ${cur.name} · ASLN ${cur.asln_score?.toFixed(1) ?? "—"} · ${cur.asln.cliff_count} 处断崖`,
      `Selected ${cur.name} · ASLN ${cur.asln_score?.toFixed(1) ?? "—"} · ${cur.asln.cliff_count} cliffs`
    );
    const sideStat = document.getElementById("side-stat-asln");
    if (sideStat) {
      const cNote = cur.asln.cliff_count > 0 && cur.asln.cliffs[0]
        ? _t(`${cur.asln.cliff_count} 断崖 @${Math.round(cur.asln.cliffs[0].b_ms)}→${Math.round(cur.asln.cliffs[0].a_ms)}ms`, `${cur.asln.cliff_count} cliffs @${Math.round(cur.asln.cliffs[0].b_ms)}→${Math.round(cur.asln.cliffs[0].a_ms)}ms`)
        : (cur.asln.is_brute_force ? _t("无长键响应", "LN-Blind") : _t("0 断崖", "0 cliffs"));
      sideStat.innerHTML = `<div>${_t("已选：", "Selected: ")}<strong>${esc(cur.name)}</strong></div><div>ASLN <strong>${cur.asln_score?.toFixed(2) ?? "—"}</strong> · r* <strong>${cur.asln.rstar_median?.toFixed(3) ?? "—"}</strong></div><div>HO <strong>${cur.asln.ho_delta_pct?.toFixed(1) ?? "—"}%</strong> · ${cNote}</div>`;
    }

    wrap.querySelectorAll(".asln-orow").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const a = getAlgo(el.dataset.algo);
        const q = a.asln.rstar_q;
        showTip(evt, `
          <div class="tt-name">${esc(a.name)}</div>
          <div class="tt-sub">${esc(a.asln.immunity_grade || "—")}</div>
          <div class="tt-row"><span>${_t("ASLN 得分", "ASLN Score")}</span><strong>${a.asln_score?.toFixed(2) ?? "—"}</strong></div>
          <div class="tt-row"><span>${_t("r*_sln 中位 / IQR", "Median r*_sln / IQR")}</span><strong>${a.asln.rstar_median?.toFixed(3) ?? "—"} (${q ? `${q[1].toFixed(3)}–${q[3].toFixed(3)}` : "—"})</strong></div>
          <div class="tt-row"><span>${_t("HO 长键敏感度", "HO LN Sensitivity")}</span><strong>${a.asln.ho_delta_pct !== null && a.asln.ho_delta_pct !== undefined ? a.asln.ho_delta_pct.toFixed(2) + "%" : "—"}</strong></div>
          <div class="tt-row"><span>${_t("40–145ms 时长断崖", "40–145ms Duration Cliffs")}</span><strong>${_t(`${a.asln.cliff_count} 处（连续性 ×${a.asln.dur_gate?.toFixed(3) ?? "—"}）`, `${a.asln.cliff_count} (gate ×${a.asln.dur_gate?.toFixed(3) ?? "—"})`)}</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
      el.addEventListener("click", () => {
        S2.asln.algoId = el.dataset.algo;
        document.getElementById("asln-algo-select").value = el.dataset.algo;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(el.dataset.algo, false);
        renderAslnAll();
      });
    });
  }

  function renderAslnScatter() {
    const algo = getAlgo(S2.asln.algoId);
    const charts = S2.data.charts;
    const isPct = S2.asln.metric === "rel_pct";
    const arr = isPct ? algo.sp : algo.rs;

    const pts = [];
    for (let i = 0; i < charts.length; i++) {
      if (S2.asln.patFilter !== "all" && charts[i].pattern !== S2.asln.patFilter) continue;
      if (arr[i] === null || arr[i] === undefined) continue;
      pts.push({ c: charts[i], val: arr[i], rstar: algo.rs[i], pct: algo.sp[i] });
    }

    const W = 660, H = 424;
    const PAD = { top: 28, right: 20, bottom: 54, left: 74 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;

    const vals = pts.map(p => p.val);
    let yMin = isPct ? Math.min(-8, pctQuantile(vals, 0.02) - 2) : Math.min(0.92, pctQuantile(vals, 0.02) - 0.02);
    let yMax = isPct ? Math.max(25, pctQuantile(vals, 0.98) + 4) : Math.max(1.22, pctQuantile(vals, 0.98) + 0.03);
    yMin = isPct ? Math.max(-45, yMin) : Math.max(0.75, yMin);
    yMax = isPct ? Math.min(100, yMax) : Math.min(1.65, yMax);
    if (yMax - yMin < (isPct ? 15 : 0.15)) { yMin -= isPct ? 8 : 0.08; yMax += isPct ? 8 : 0.08; }

    const xMin = -2.2, xMax = 18.8;
    const sx = x => PAD.left + ((clamp(x, xMin, xMax) - xMin) / (xMax - xMin)) * PW;
    const sy = y => PAD.top + PH - ((clamp(y, yMin + (yMax - yMin) * 0.025, yMax - (yMax - yMin) * 0.025) - yMin) / (yMax - yMin)) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    for (let x = 0; x <= 18; x += 3) {
      const px = sx(x);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${x}</text>`);
    }
    for (let k = 0; k <= 5; k++) {
      const yv = yMin + (k / 5) * (yMax - yMin);
      const py = PAD.top + PH - (k / 5) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${isPct ? yv.toFixed(0) + "%" : yv.toFixed(2) + "x"}</text>`);
    }

    const baseTarget = isPct ? 0 : 1.0;
    if (baseTarget >= yMin && baseTarget <= yMax) {
      const by = PAD.top + PH - ((baseTarget - yMin) / (yMax - yMin)) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${by.toFixed(1)}" x2="${PAD.left + PW}" y2="${by.toFixed(1)}" stroke="#475569" stroke-width="1.2" stroke-dasharray="5 4"/>`);
    }

    pts.forEach((p, idx) => {
      const pm = PAT_META[p.c.pattern] || PAT_META.Unsigned;
      const clipped = p.val > yMax - (yMax - yMin) * 0.025 || p.val < yMin + (yMax - yMin) * 0.025;
      const px = sx(p.c.expected), py = sy(p.val);
      parts.push(
        `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${clipped ? 4.3 : 3.7}" fill="${pm.color}" fill-opacity="0.72" stroke="${clipped ? "#111827" : "#ffffff"}" stroke-width="${clipped ? 1.2 : 0.7}" class="asln-pt" data-i="${idx}"/>`
      );
    });

    if (algo.asln.is_brute_force || !pts.length) {
      const msg = algo.asln.is_brute_force
        ? _t(`${algo.name} 忽略长键尾判：短面读数与原谱面重合在 1.00倍速`, `${algo.name} strips LN tails: Short LN readings collapse to 1.00x`)
        : _t(`${algo.name} 暂无短面探针数据`, `No Short LN probe data for ${algo.name}`);
      parts.push(`<rect x="${PAD.left + 30}" y="${PAD.top + 14}" width="${PW - 60}" height="28" rx="6" fill="#fef2f2" stroke="#fca5a5" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left + PW / 2}" y="${PAD.top + 38}" text-anchor="middle" font-size="15.5" font-weight="650" fill="#991b1b">${esc(msg)}</text>`);
    }

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t(`谱面真值难度 ND (${xMin.toFixed(0)} ~ 18.5)`, `Ground-Truth ND (${xMin.toFixed(0)} – 18.5)`)}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${isPct ? _t("短面注入相对涨跌幅 (%)", "Short LN Relative Shift (%)") : _t("短面等效倍速 r*_sln", "Short LN Equiv. Rate r*_sln")}</text>`);
    parts.push(`</svg>`);

    const wrap = document.getElementById("asln-chart-scatter");
    wrap.innerHTML = parts.join("");

    document.getElementById("asln-scatter-title").textContent = _t(
      `B. ${algo.name}：短面扰动分布（ND × ${isPct ? "涨跌 %" : "r*_sln"}）`,
      `B. ${algo.name}: Short LN Shift (ND × ${isPct ? "Shift %" : "r*_sln"})`
    );
    document.getElementById("asln-scatter-badge").textContent = _t(
      `样本 ${pts.length} 张 · 中位 ${isPct ? (pctQuantile(vals, 0.5).toFixed(2) + "%") : (algo.asln.rstar_median?.toFixed(3) ?? "—")}`,
      `${pts.length} charts · Median ${isPct ? (pctQuantile(vals, 0.5).toFixed(2) + "%") : (algo.asln.rstar_median?.toFixed(3) ?? "—")}`
    );

    wrap.querySelectorAll(".asln-pt").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const p = pts[parseInt(el.dataset.i, 10)];
        const pm = PAT_META[p.c.pattern] || PAT_META.Unsigned;
        showTip(evt, `
          <div class="tt-name">${esc(p.c.name)}</div>
          <div class="tt-sub"><span style="color:${pm.color};font-weight:700">${pm.label}</span> · ${_t("真值 ND", "Truth ND")} ${p.c.expected.toFixed(1)}</div>
          <div class="tt-row"><span>${_t("等效倍速 r*_sln", "Equiv. Rate r*_sln")}</span><strong>${p.rstar !== null ? _rate(p.rstar, 4) : "—"}</strong></div>
          <div class="tt-row"><span>${_t("短面相对变动", "Relative Shift")}</span><strong>${p.pct !== null ? (p.pct >= 0 ? "+" : "") + p.pct.toFixed(2) + "%" : "—"}</strong></div>
          ${p.c.span !== null ? `<div class="tt-row"><span>${_t("结构 span / 熵 H", "Span / Entropy H")}</span><strong>${p.c.span.toFixed(2)} / ${p.c.entropy.toFixed(2)} bit</strong></div>` : ""}
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
    });
  }

  function renderAslnCliffAndTable() {
    const algo = getAlgo(S2.asln.algoId);
    const cliffs = algo.asln.cliffs || [];
    const wrap = document.getElementById("asln-chart-cliff");

    if (cliffs.length > 0) {
      // 40-145ms hard-cutoff cliff jump chart
      const W = 640, H = 288;
      const PAD = { top: 34, right: 20, bottom: 52, left: 74 };
      const PW = W - PAD.left - PAD.right;
      const PH = H - PAD.top - PAD.bottom;
      const xMin = 40, xMax = 145;
      const maxJ = Math.max(30, ...cliffs.map(c => c.jump_pct || 0)) * 1.12;
      const sx = ms => PAD.left + ((ms - xMin) / (xMax - xMin)) * PW;
      const sy = j => PAD.top + PH - (j / maxJ) * PH;

      const parts = [];
      parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
      parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);
      for (let ms = 40; ms <= 145; ms += 15) {
        const px = sx(ms);
        parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
        parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="${ms === 40 ? "start" : "middle"}" font-size="15" fill="#646a73">${ms}ms</text>`);
      }
      for (let k = 0; k <= 4; k++) {
        const yv = (k / 4) * maxJ;
        const py = sy(yv);
        parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
        parts.push(`<text x="${PAD.left - 9}" y="${(k === 0 ? py - 2 : py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">+${yv.toFixed(0)}%</text>`);
      }

      // Highlight dominant cutoff band [b_ms, a_ms]
      const bMs = cliffs[0].b_ms, aMs = cliffs[0].a_ms;
      const bx0 = sx(bMs), bx1 = sx(aMs);
      parts.push(`<rect x="${bx0.toFixed(1)}" y="${PAD.top}" width="${Math.max(4, bx1 - bx0).toFixed(1)}" height="${PH}" fill="#dc2626" fill-opacity="0.14"/>`);
      parts.push(`<text x="${((bx0 + bx1) / 2).toFixed(1)}" y="${PAD.top - 11}" text-anchor="middle" font-size="14.5" font-weight="700" fill="#b91c1c">${_t(`阶跃区间 ${bMs.toFixed(0)}→${aMs.toFixed(0)}ms`, `Cutoff Band ${bMs.toFixed(0)}→${aMs.toFixed(0)}ms`)}</text>`);

      let lastLblY = -999;
      cliffs.forEach((c, idx) => {
        const cx = sx((c.b_ms + c.a_ms) / 2) + ((idx % 5) - 2) * 3.5;
        const py = sy(c.jump_pct || 0);
        parts.push(`<line x1="${cx.toFixed(1)}" y1="${PAD.top + PH}" x2="${cx.toFixed(1)}" y2="${py.toFixed(1)}" stroke="#dc2626" stroke-width="2.2" stroke-opacity="0.7"/>`);
        parts.push(`<circle cx="${cx.toFixed(1)}" cy="${py.toFixed(1)}" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1" class="asln-cnode" data-i="${idx}" style="cursor:pointer"/>`);
        if (idx < 3) {
          let ly = py + 3;
          if (ly - lastLblY < 16) ly = lastLblY + 16;
          lastLblY = ly;
          const placeLeft = cx > PAD.left + PW * 0.56;
          const lx = placeLeft ? cx - 14 : cx + 14;
          parts.push(`<line x1="${cx.toFixed(1)}" y1="${py.toFixed(1)}" x2="${lx.toFixed(1)}" y2="${(ly - 3).toFixed(1)}" stroke="#fca5a5" stroke-width="0.9" pointer-events="none"/>`);
          parts.push(`<text x="${(placeLeft ? lx - 3 : lx + 3).toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${placeLeft ? "end" : "start"}" font-size="14" font-weight="650" fill="#991b1b" pointer-events="none">${esc(c.map.slice(0, 14))} (+${c.jump_pct.toFixed(1)}%)</text>`);
        }
      });

      parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("长键时长连续扫频区间（40ms → 145ms，步长 5ms）", "Continuous LN Duration Sweep (40ms → 145ms, 5ms step)")}</text>`);
      parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("单步跳变幅度 (%)", "Single-Step Jump (%)")}</text>`);
      parts.push(`</svg>`);

      wrap.innerHTML = parts.join("");
      document.getElementById("asln-cliff-title").textContent = _t(`C. ${algo.name}：40–145ms 长键断崖（${cliffs.length} 处）`, `C. ${algo.name}: 40–145ms LN Cliffs (${cliffs.length})`);
      document.getElementById("asln-cliff-badge").textContent = _t(`连续性系数 ×${algo.asln.dur_gate?.toFixed(3) ?? "—"}`, `Continuity Gate ×${algo.asln.dur_gate?.toFixed(3) ?? "—"}`);

      wrap.querySelectorAll(".asln-cnode").forEach(el => {
        el.addEventListener("mouseenter", evt => {
          const c = cliffs[parseInt(el.dataset.i, 10)];
          showTip(evt, `
            <div class="tt-name">${esc(c.map)}</div>
            <div class="tt-sub">${_t(`长键时长由 ${c.b_ms}ms 增至 ${c.a_ms}ms 发生台阶跳变`, `Step jump as LN duration increases ${c.b_ms}ms → ${c.a_ms}ms`)}</div>
            <div class="tt-row"><span>${_t(`跳变前读数 (${c.b_ms}ms)`, `Before (${c.b_ms}ms)`)}</span><strong>${c.d_before.toFixed(3)}</strong></div>
            <div class="tt-row"><span>${_t(`跳变后读数 (${c.a_ms}ms)`, `After (${c.a_ms}ms)`)}</span><strong>${c.d_after.toFixed(3)}</strong></div>
            <div class="tt-row"><span>${_t("单步跳变涨幅", "Step Jump")}</span><strong style="color:#f87171">+${c.jump_pct.toFixed(2)}%</strong></div>
          `);
        });
        el.addEventListener("mousemove", moveTip);
        el.addEventListener("mouseleave", hideTip);
      });
    } else {
      // Zero cliff -> show per-pattern r*_sln box plot + continuity pass banner
      const W = 640, H = 260;
      const PAD = { top: 38, right: 20, bottom: 40, left: 66 };
      const PW = W - PAD.left - PAD.right;
      const PH = H - PAD.top - PAD.bottom;
      const parts = [];
      parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
      const bannerTxt = algo.asln.is_brute_force
        ? _t("未发现 40–145ms 断崖，且长键响应为 0%", "No 40–145ms cliffs detected, but LN-blind (HO = 0%)")
        : (algo.asln.rstar_coverage
          ? _t("通过 40–145ms 时长连续性测试（0 断崖）", "Passed 40–145ms duration continuity sweep (0 cliffs)")
          : _t("未收录短面与时长连续探针", "Short LN & duration sweep probes not evaluated"));
      const bannerCol = algo.asln.is_brute_force || !algo.asln.rstar_coverage ? "#64748b" : "#15803d";
      parts.push(`<text x="${W / 2}" y="25" text-anchor="middle" font-size="15.5" font-weight="700" fill="${bannerCol}">${bannerTxt}</text>`);
      parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

      const yMin = 0.90, yMax = 1.32;
      const sy = v => PAD.top + PH - ((clamp(v, yMin, yMax) - yMin) / (yMax - yMin)) * PH;
      for (let yv = 0.90; yv <= 1.31; yv += 0.10) {
        const py = sy(yv);
        parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
        parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${yv.toFixed(2)}x</text>`);
      }
      parts.push(`<line x1="${PAD.left}" y1="${sy(1.0).toFixed(1)}" x2="${PAD.left + PW}" y2="${sy(1.0).toFixed(1)}" stroke="#475569" stroke-width="1.2" stroke-dasharray="4 3"/>`);

      PAT_LIST.forEach((pat, idx) => {
        const bp = algo.asln.by_pattern[pat];
        const pm = PAT_META[pat];
        const xc = PAD.left + ((idx + 0.5) / PAT_LIST.length) * PW;
        parts.push(`<text x="${xc.toFixed(1)}" y="${PAD.top + PH + 24}" text-anchor="middle" font-size="15.5" font-weight="650" fill="${pm.color}">${pm.short}</text>`);
        if (bp && bp.rstar_q) {
          const [p10, p25, p50, p75, p90] = bp.rstar_q;
          parts.push(`<line x1="${xc.toFixed(1)}" y1="${sy(p10).toFixed(1)}" x2="${xc.toFixed(1)}" y2="${sy(p90).toFixed(1)}" stroke="#94a3b8" stroke-width="1.5"/>`);
          const yt = sy(p75), yb = sy(p25);
          parts.push(`<rect x="${(xc - 18).toFixed(1)}" y="${yt.toFixed(1)}" width="36" height="${Math.max(2, yb - yt).toFixed(1)}" rx="3" fill="${pm.color}" fill-opacity="0.32" stroke="${pm.color}" stroke-width="1.2"/>`);
          parts.push(`<line x1="${(xc - 18).toFixed(1)}" y1="${sy(p50).toFixed(1)}" x2="${(xc + 18).toFixed(1)}" y2="${sy(p50).toFixed(1)}" stroke="#111827" stroke-width="2"/>`);
        }
      });
      parts.push(`</svg>`);
      wrap.innerHTML = parts.join("");
      document.getElementById("asln-cliff-title").textContent = _t(`C. ${algo.name}：各键型 r*_sln 分布（0 断崖）`, `C. ${algo.name}: Per-Pattern r*_sln (0 Cliffs)`);
      document.getElementById("asln-cliff-badge").textContent = algo.asln.dur_gate !== null && algo.asln.dur_gate !== undefined ? `${_t("连续性", "Gate")} ${algo.asln.dur_gate.toFixed(3)}` : "—";
    }

    // Per-pattern summary table
    const tbody = document.querySelector("#asln-pat-table tbody");
    tbody.innerHTML = PAT_LIST.map(pat => {
      const pm = PAT_META[pat];
      const bp = algo.asln.by_pattern[pat];
      if (!bp) return "";
      const rq = bp.rstar_q, pq = bp.pct_q;
      return `
        <tr>
          <td><span class="pat-dot" style="background:${pm.color};margin-right:6px"></span>${pm.label}</td>
          <td>${bp.n}</td>
          <td><strong>${rq ? _rate(rq[2], 3) : "—"}</strong></td>
          <td>${rq ? `${rq[1].toFixed(3)} – ${rq[3].toFixed(3)}` : "—"}</td>
          <td>${pq ? `${pq[2] >= 0 ? "+" : ""}${pq[2].toFixed(2)}%` : "—"}</td>
        </tr>
      `;
    }).join("");
  }

  function renderAslnAll() {
    renderAslnOverview();
    renderAslnScatter();
    renderAslnCliffAndTable();
  }

  // ==================== TAB 4: AJ ====================

  function renderAjQuad() {
    const algos = S2.data.algorithms;
    const cur = getAlgo(S2.aj.algoId);
    const isAbs = S2.aj.quadY === "abs_dev";

    const W = 1200, H = 540;
    const PAD = { top: 34, right: 36, bottom: 56, left: 84 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;

    // Sqrt x-axis for arrangement sensitivity %: spreads [2%..25%] clearly while keeping 103% in view
    const maxArr = 112;
    const sx = arr => PAD.left + (Math.sqrt(clamp(arr, 0.5, maxArr)) / Math.sqrt(maxArr)) * PW;

    const yMin = isAbs ? -0.005 : 0.982;
    const yMax = isAbs ? 0.102 : 1.102;
    const sy = y => PAD.top + PH - ((clamp(y, yMin, yMax) - yMin) / (yMax - yMin)) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    // Density-blind zone (arr < 3.5%)
    const xGate = sx(3.5);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${(xGate - PAD.left).toFixed(1)}" height="${PH}" fill="#94a3b8" fill-opacity="0.12"/>`);
    parts.push(`<line x1="${xGate.toFixed(1)}" y1="${PAD.top}" x2="${xGate.toFixed(1)}" y2="${PAD.top + PH}" stroke="#dc2626" stroke-width="1.3" stroke-dasharray="5 3"/>`);
    parts.push(`<text x="${(xGate + 6).toFixed(1)}" y="${PAD.top + 19}" font-size="14.5" font-weight="700" fill="#b91c1c">${_t("排列敏感度基准线 3.5%（左侧为低排列敏感区）", "Arrangement Sensitivity Floor 3.5% (Left = Arrangement-Blind)")}</text>`);

    // Vertical grid ticks
    for (const xt of [2, 5, 10, 20, 35, 60, 100]) {
      const px = sx(xt);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${xt}%</text>`);
    }

    // Horizontal grid ticks + drop-side 4x penalty shading
    if (!isAbs) {
      const y10 = sy(1.0);
      parts.push(`<rect x="${PAD.left}" y="${y10.toFixed(1)}" width="${PW}" height="${(PAD.top + PH - y10).toFixed(1)}" fill="#dc2626" fill-opacity="0.055"/>`);
      parts.push(`<line x1="${PAD.left}" y1="${y10.toFixed(1)}" x2="${PAD.left + PW}" y2="${y10.toFixed(1)}" stroke="#334155" stroke-width="1.2" stroke-dasharray="5 4"/>`);
      parts.push(`<text x="${PAD.left + PW - 8}" y="${(y10 + 19).toFixed(1)}" text-anchor="end" font-size="14.5" fill="#b91c1c" font-weight="650">${_t("r* < 1.00 虚低区", "r* < 1.00 Underrated Zone")}</text>`);
      for (let yv = 0.99; yv <= 1.101; yv += 0.02) {
        const py = sy(yv);
        parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
        parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${yv.toFixed(2)}x</text>`);
      }
    } else {
      for (let yv = 0; yv <= 0.101; yv += 0.02) {
        const py = sy(yv);
        parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
        parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${(yv * 100).toFixed(0)}%</text>`);
      }
    }

    // Plot points with deterministic anti-overlap label nudging
    const repSlugs = window.CAB_PICKER?.getFamilyBestSlugs?.() || new Set();
    const showAllLabels = S2.aj.labelMode === "all" || !repSlugs.size;

    const pts = algos.map(a => {
      const rj = a.aj.rstar_median ?? 1.0;
      const arr = a.aj.arr_sens_pct ?? 0;
      const yv = isAbs ? Math.abs(rj - 1.0) : rj;
      const isSel = a.id === S2.aj.algoId;
      const isBaseRep = repSlugs.has(a.id);
      const isRep = isSel || isBaseRep;
      return { a, px: sx(arr), py: sy(yv), rj, arr, yv, isSel, isBaseRep, isRep, showLbl: showAllLabels || isRep };
    });

    // Deterministic AABB label placement: place base labels first in fixed py order so clicking
    // any algorithm never shifts existing labels; an extra non-rep selected label is placed last.
    const estW = txt => Math.max(40, txt.length * 8.0);
    const placedBoxes = [];
    const baseIdxs = pts.map((_, i) => i).filter(i => showAllLabels || pts[i].isBaseRep);
    const extraSelIdxs = pts.map((_, i) => i).filter(i => !showAllLabels && pts[i].isSel && !pts[i].isBaseRep);
    const labeledIdxs = [...baseIdxs, ...extraSelIdxs];
    const circleBoxes = pts.map(p => ({ x0: p.px - 10, x1: p.px + 10, y0: p.py - 10, y1: p.py + 10 }));
    const labelPos = new Array(pts.length).fill(null);

    function makeBox(x, y, anchor, w) {
      const x0 = anchor === "end" ? x - w : x;
      const x1 = anchor === "end" ? x : x + w;
      return { x0, x1, y0: y - 13, y1: y + 4 };
    }
    function overlapsAny(box, ignoreCircleIdx, checkIdxs) {
      if (box.x0 < PAD.left + 4 || box.x1 > PAD.left + PW - 4 || box.y0 < PAD.top + 4 || box.y1 > PAD.top + PH - 3) return true;
      for (const b of placedBoxes) {
        if (!(box.x1 + 5 < b.x0 || box.x0 - 5 > b.x1 || box.y1 + 3 < b.y0 || box.y0 - 3 > b.y1)) return true;
      }
      for (const c of checkIdxs) {
        if (c === ignoreCircleIdx) continue;
        const cb = circleBoxes[c];
        if (!(box.x1 + 3 < cb.x0 || box.x0 - 3 > cb.x1 || box.y1 + 2 < cb.y0 || box.y0 - 2 > cb.y1)) return true;
      }
      return false;
    }

    const placeOne = (i, checkIdxs) => {
      const p = pts[i];
      const w = estW(p.a.name);
      const prefLeft = p.px > PAD.left + PW - 160;
      const cands = [];
      const nearLeft = p.px < PAD.left + 210;
      const baseDirs = prefLeft
        ? [[-12, 4.5, "end"], [12, 4.5, "start"], [-36, 4.5, "end"]]
        : nearLeft
          ? [[12, 4.5, "start"], [38, 4.5, "start"], [72, 4.5, "start"], [110, 4.5, "start"], [-12, 4.5, "end"]]
          : [[12, 4.5, "start"], [-12, 4.5, "end"], [36, 4.5, "start"], [-36, 4.5, "end"]];
      for (const dyOff of [0, -18, 19, -36, 37, -54, 55, -72, 73, -90, 91, -110, 111, -130, 131, -155, 156, -185, 186]) {
        for (const [dx, by, anch] of baseDirs) {
          cands.push({ x: p.px + dx, y: p.py + by + dyOff, anchor: anch });
        }
      }
      let chosen = null;
      for (const c of cands) {
        const box = makeBox(c.x, c.y, c.anchor, w);
        if (!overlapsAny(box, i, checkIdxs)) {
          chosen = { ...c, box };
          break;
        }
      }
      if (!chosen) {
        const anch = prefLeft ? "end" : "start";
        const fx = clamp(prefLeft ? p.px - 12 : p.px + 12, anch === "end" ? PAD.left + w + 4 : PAD.left + 4, anch === "end" ? PAD.left + PW - 4 : PAD.left + PW - w - 4);
        const fy = clamp(p.py + 4.5, PAD.top + 18, PAD.top + PH - 8);
        chosen = { x: fx, y: fy, anchor: anch, box: makeBox(fx, fy, anch, w) };
      }
      labelPos[i] = { x: chosen.x, y: chosen.y, anchor: chosen.anchor, text: p.a.name };
      placedBoxes.push(chosen.box);
    };

    const baseOrder = [...baseIdxs].sort((i, j) => pts[i].py - pts[j].py);
    baseOrder.forEach(i => placeOne(i, baseIdxs));
    extraSelIdxs.forEach(i => placeOne(i, labeledIdxs));

    // Pass 1: leader lines for labeled points
    pts.forEach((p, i) => {
      const lp = labelPos[i];
      if (!lp) return;
      if (Math.hypot(lp.x - p.px, (lp.y - 4) - p.py) > 16) {
        parts.push(`<line x1="${p.px.toFixed(1)}" y1="${p.py.toFixed(1)}" x2="${lp.x.toFixed(1)}" y2="${(lp.y - 4).toFixed(1)}" stroke="${p.isSel ? "#475569" : "#cbd5e1"}" stroke-width="${p.isSel ? 1.3 : 1}" class="aj-qline" data-algo="${esc(p.a.id)}"/>`);
      }
    });

    // Pass 2: unlabeled background circles -> representative circles -> selected circle
    pts.filter(p => !p.showLbl).forEach(p => {
      const col = scoreColor(p.a.aj_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="5" fill="${col}" fill-opacity="0.40" stroke="#ffffff" stroke-width="0.9" class="aj-qpt" data-algo="${esc(p.a.id)}" style="cursor:pointer"/>`);
    });
    pts.filter(p => p.showLbl && !p.isSel).forEach(p => {
      const col = scoreColor(p.a.aj_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="7" fill="${col}" fill-opacity="0.90" stroke="#ffffff" stroke-width="1.4" class="aj-qpt" data-algo="${esc(p.a.id)}" style="cursor:pointer"/>`);
    });
    pts.filter(p => p.isSel).forEach(p => {
      const col = scoreColor(p.a.aj_score);
      parts.push(`<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="9.5" fill="${col}" fill-opacity="0.96" stroke="#111827" stroke-width="2.4" class="aj-qpt" data-algo="${esc(p.a.id)}" style="cursor:pointer"/>`);
    });
    parts.push(`<circle id="aj-quad-pulse" class="hover-pulse-ring" cx="0" cy="0" r="7" stroke="#2563eb" style="display:none"/>`);

    // Pass 3: labels with crisp white halo on top (fixed font-size so selection never shifts layout)
    pts.forEach((p, i) => {
      const lp = labelPos[i];
      if (!lp) return;
      parts.push(
        `<text x="${lp.x.toFixed(1)}" y="${lp.y.toFixed(1)}" text-anchor="${lp.anchor}" font-size="14" font-weight="${p.isSel ? 750 : 550}" fill="${p.isSel ? "#0f172a" : "#374151"}" class="aj-qpt" data-algo="${esc(p.a.id)}" style="cursor:pointer;paint-order:stroke;stroke:#ffffff;stroke-width:3.5px;stroke-linejoin:round">${esc(lp.text)}</text>`
      );
    });

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 9}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${_t("同密度排列敏感度 arr%（平方根展开，越高越懂读谱排列）", "Iso-Density Arrangement Sensitivity arr% (sqrt scale, higher = more pattern-aware)")}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="21" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${isAbs ? _t("抖动偏移幅度 |r*_jitter - 1|", "Jitter Deviation |r*_jitter − 1|") : _t("抖动等效倍速中位数 r*_jitter", "Median Jitter Equiv. Rate r*_jitter")}</text>`);
    parts.push(`</svg>`);

    const wrap = document.getElementById("aj-chart-quad");
    wrap.innerHTML = parts.join("");

    document.getElementById("aj-quad-badge").textContent = _t(
      `已选中 ${cur.name} · AJ ${cur.aj_score?.toFixed(1) ?? "—"} · 排列敏感 ${cur.aj.arr_sens_pct?.toFixed(1) ?? "—"}%`,
      `Selected ${cur.name} · AJ ${cur.aj_score?.toFixed(1) ?? "—"} · Arr. ${cur.aj.arr_sens_pct?.toFixed(1) ?? "—"}%`
    );
    const sideStat = document.getElementById("side-stat-aj");
    if (sideStat) {
      sideStat.innerHTML = _t(
        `<div>已选：<strong>${esc(cur.name)}</strong></div><div>AJ <strong>${cur.aj_score?.toFixed(2) ?? "—"}</strong> · r* <strong>${cur.aj.rstar_median?.toFixed(3) ?? "—"}</strong></div><div>排列敏感 <strong>${cur.aj.arr_sens_pct?.toFixed(1) ?? "—"}%</strong> · 虚高占 <strong>${((cur.aj.hardening_share ?? 0) * 100).toFixed(0)}%</strong></div>`,
        `<div>Selected: <strong>${esc(cur.name)}</strong></div><div>AJ <strong>${cur.aj_score?.toFixed(2) ?? "—"}</strong> · r* <strong>${cur.aj.rstar_median?.toFixed(3) ?? "—"}</strong></div><div>Arr. <strong>${cur.aj.arr_sens_pct?.toFixed(1) ?? "—"}%</strong> · Overrated <strong>${((cur.aj.hardening_share ?? 0) * 100).toFixed(0)}%</strong></div>`
      );
    }

    const pulseRing = wrap.querySelector("#aj-quad-pulse");
    const setQuadHover = (algoId, on) => {
      wrap.querySelectorAll(".aj-qpt.is-hover, .aj-qline.is-hover").forEach(n => n.classList.remove("is-hover"));
      if (!on) {
        if (pulseRing) pulseRing.style.display = "none";
        return;
      }
      const p = pts.find(x => x.a.id === algoId);
      wrap.querySelectorAll(`.aj-qpt[data-algo="${CSS.escape(algoId)}"], .aj-qline[data-algo="${CSS.escape(algoId)}"]`).forEach(n => n.classList.add("is-hover"));
      if (pulseRing && p) {
        pulseRing.setAttribute("cx", p.px.toFixed(1));
        pulseRing.setAttribute("cy", p.py.toFixed(1));
        pulseRing.setAttribute("r", p.isSel ? "9.5" : (p.showLbl ? "7" : "5"));
        pulseRing.setAttribute("stroke", scoreColor(p.a.aj_score));
        pulseRing.style.display = "";
      }
    };

    wrap.querySelectorAll(".aj-qpt").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const algoId = el.dataset.algo;
        setQuadHover(algoId, true);
        const a = getAlgo(algoId);
        showTip(evt, `
          <div class="tt-name">${esc(a.name)}</div>
          <div class="tt-sub">${a.aj.is_arr_blind ? _t("排列敏感度低于基准线", "Below arrangement sensitivity floor") : _t("具备排列敏感度", "Arrangement-sensitive")}</div>
          <div class="tt-row"><span>${_t("AJ 综合得分", "AJ Score")}</span><strong>${a.aj_score?.toFixed(2) ?? "—"}</strong></div>
          <div class="tt-row"><span>${_t("r*_jitter 中位数", "Median r*_jitter")}</span><strong>${a.aj.rstar_median !== null && a.aj.rstar_median !== undefined ? _rate(a.aj.rstar_median, 4) : "—"}</strong></div>
          <div class="tt-row"><span>${_t("排列敏感度 arr%", "Arrangement Sens. arr%")}</span><strong>${a.aj.arr_sens_pct?.toFixed(2) ?? "—"}%</strong></div>
          <div class="tt-row"><span>${_t("虚高占比 / 虚低占比", "Overrated / Underrated")}</span><strong>${((a.aj.hardening_share ?? 0) * 100).toFixed(0)}% / ${((a.aj.softening_share ?? 0) * 100).toFixed(0)}%</strong></div>
          <div class="tt-row"><span>${_t("抖动 MAPE", "Jitter MAPE")}</span><strong>${a.aj.mape?.toFixed(2) ?? "—"}%</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", () => {
        setQuadHover(el.dataset.algo, false);
        hideTip();
      });
      el.addEventListener("click", () => {
        S2.aj.algoId = el.dataset.algo;
        document.getElementById("aj-algo-select").value = el.dataset.algo;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(el.dataset.algo, false);
        renderAjAll();
      });
    });
  }

  function renderAjPatternBoxes() {
    const algo = getAlgo(S2.aj.algoId);
    const charts = S2.data.charts;
    const isPct = S2.aj.metric === "rel_pct";
    const valsAll = isPct ? algo.jp : algo.rj;

    const groups = {};
    for (const pat of PAT_LIST) groups[pat] = [];
    for (let i = 0; i < charts.length; i++) {
      const v = valsAll[i];
      if (v !== null && v !== undefined && groups[charts[i].pattern]) {
        groups[charts[i].pattern].push({ c: charts[i], v, rj: algo.rj[i], jp: algo.jp[i] });
      }
    }

    const flatVals = Object.values(groups).flat().map(x => x.v);
    let yMin = isPct ? Math.min(-10, pctQuantile(flatVals, 0.02) - 3) : Math.min(0.92, pctQuantile(flatVals, 0.02) - 0.02);
    let yMax = isPct ? Math.max(18, pctQuantile(flatVals, 0.98) + 4) : Math.max(1.14, pctQuantile(flatVals, 0.98) + 0.03);
    yMin = isPct ? Math.max(-30, yMin) : Math.max(0.75, yMin);
    yMax = isPct ? Math.min(55, yMax) : Math.min(1.55, yMax);

    const W = 640, H = 404;
    const PAD = { top: 50, right: 16, bottom: 48, left: 72 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;
    const sy = v => PAD.top + PH - ((clamp(v, yMin + (yMax - yMin) * 0.02, yMax - (yMax - yMin) * 0.02) - yMin) / (yMax - yMin)) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    for (let k = 0; k <= 5; k++) {
      const yv = yMin + (k / 5) * (yMax - yMin);
      const py = PAD.top + PH - (k / 5) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${isPct ? yv.toFixed(0) + "%" : yv.toFixed(2) + "x"}</text>`);
    }

    const baseVal = isPct ? 0 : 1.0;
    if (baseVal >= yMin && baseVal <= yMax) {
      const by = PAD.top + PH - ((baseVal - yMin) / (yMax - yMin)) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${by.toFixed(1)}" x2="${PAD.left + PW}" y2="${by.toFixed(1)}" stroke="#334155" stroke-width="1.2" stroke-dasharray="5 4"/>`);
    }

    const tipPts = [];
    PAT_LIST.forEach((pat, gIdx) => {
      const pm = PAT_META[pat];
      const bp = algo.aj.by_pattern[pat];
      const xc = PAD.left + ((gIdx + 0.5) / PAT_LIST.length) * PW;
      const items = groups[pat];

      if (bp) {
        parts.push(`<text x="${xc.toFixed(1)}" y="17" text-anchor="middle" font-size="14.5" font-weight="700" fill="#dc2626">↑${bp.hard_pct.toFixed(0)}%</text>`);
        parts.push(`<text x="${xc.toFixed(1)}" y="38" text-anchor="middle" font-size="14.5" font-weight="700" fill="#2563eb">↓${bp.soft_pct.toFixed(0)}%</text>`);
      }
      parts.push(`<text x="${xc.toFixed(1)}" y="${PAD.top + PH + 24}" text-anchor="middle" font-size="15.5" font-weight="650" fill="${pm.color}">${pm.short} (${items.length})</text>`);

      const q = isPct ? bp?.pct_q : bp?.rstar_q;
      if (q) {
        const [p10, p25, , p75, p90] = q;
        parts.push(`<line x1="${xc.toFixed(1)}" y1="${sy(p10).toFixed(1)}" x2="${xc.toFixed(1)}" y2="${sy(p90).toFixed(1)}" stroke="#475569" stroke-width="1.5" pointer-events="none"/>`);
        const yt = sy(p75), yb = sy(p25);
        parts.push(`<rect x="${(xc - 20).toFixed(1)}" y="${yt.toFixed(1)}" width="40" height="${Math.max(2, yb - yt).toFixed(1)}" rx="3" fill="${pm.color}" fill-opacity="0.16" stroke="${pm.color}" stroke-width="1.5" pointer-events="none"/>`);
      }

      // Deterministic horizontal jitter scatter drawn ON TOP of the IQR box so points stay visible and clickable
      items.forEach((it, j) => {
        const jx = xc + (((j * 37) % 29) - 14) * 1.4;
        const py = sy(it.v);
        const tid = tipPts.length;
        tipPts.push(it);
        parts.push(
          `<circle cx="${jx.toFixed(1)}" cy="${py.toFixed(1)}" r="3.0" fill="${pm.color}" fill-opacity="0.72" stroke="#ffffff" stroke-width="0.6" class="aj-bpt" data-i="${tid}" style="cursor:pointer"/>`
        );
      });

      if (q) {
        const p50 = q[2];
        parts.push(`<line x1="${(xc - 20).toFixed(1)}" y1="${sy(p50).toFixed(1)}" x2="${(xc + 20).toFixed(1)}" y2="${sy(p50).toFixed(1)}" stroke="#111827" stroke-width="2.2" pointer-events="none"/>`);
      }
    });

    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${isPct ? _t("抖动相对涨跌 (%)", "Jitter Relative Shift (%)") : _t("抖动等效倍速 r*_jitter", "Jitter Equiv. Rate r*_jitter")}</text>`);
    parts.push(`</svg>`);

    const wrap = document.getElementById("aj-chart-pat");
    wrap.innerHTML = parts.join("");

    document.getElementById("aj-pat-title").textContent = _t(`B. ${algo.name}：各键型抖动方向对比`, `B. ${algo.name}: Jitter Direction by Pattern`);
    document.getElementById("aj-pat-badge").textContent = _t(`虚高 ${(algo.aj.hardening_share * 100).toFixed(0)}% · 虚低 ${(algo.aj.softening_share * 100).toFixed(0)}%`, `Over ${(algo.aj.hardening_share * 100).toFixed(0)}% · Under ${(algo.aj.softening_share * 100).toFixed(0)}%`);

    wrap.querySelectorAll(".aj-bpt").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const it = tipPts[parseInt(el.dataset.i, 10)];
        const pm = PAT_META[it.c.pattern] || PAT_META.Unsigned;
        showTip(evt, `
          <div class="tt-name">${esc(it.c.name)}</div>
          <div class="tt-sub"><span style="color:${pm.color};font-weight:700">${pm.label}</span> · ND ${it.c.expected.toFixed(1)}</div>
          <div class="tt-row"><span>r*_jitter</span><strong>${it.rj !== null ? _rate(it.rj, 4) : "—"}</strong></div>
          <div class="tt-row"><span>${_t("抖动相对变动", "Jitter Relative Shift")}</span><strong>${it.jp !== null ? (it.jp >= 0 ? "+" : "") + it.jp.toFixed(2) + "%" : "—"}</strong></div>
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
    });
  }

  function renderAjStructScatter() {
    const algo = getAlgo(S2.aj.algoId);
    const charts = S2.data.charts;
    const isPct = S2.aj.metric === "rel_pct";
    const isSpan = S2.aj.xAxis === "span";
    const valsAll = isPct ? algo.jp : algo.rj;

    const pts = [];
    for (let i = 0; i < charts.length; i++) {
      if (S2.aj.patFilter !== "all" && charts[i].pattern !== S2.aj.patFilter) continue;
      const xv = isSpan ? charts[i].span : charts[i].expected;
      const yv = valsAll[i];
      if (xv === null || xv === undefined || yv === null || yv === undefined) continue;
      pts.push({ c: charts[i], x: xv, y: yv, rj: algo.rj[i], jp: algo.jp[i] });
    }

    const W = 640, H = 325;
    const PAD = { top: 26, right: 18, bottom: 52, left: 72 };
    const PW = W - PAD.left - PAD.right;
    const PH = H - PAD.top - PAD.bottom;

    const xMin = isSpan ? 0 : -2.2;
    const xMax = isSpan ? 2.45 : 18.8;
    const ys = pts.map(p => p.y);
    let yMin = isPct ? Math.min(-10, pctQuantile(ys, 0.02) - 3) : Math.min(0.92, pctQuantile(ys, 0.02) - 0.02);
    let yMax = isPct ? Math.max(18, pctQuantile(ys, 0.98) + 4) : Math.max(1.14, pctQuantile(ys, 0.98) + 0.03);
    yMin = isPct ? Math.max(-30, yMin) : Math.max(0.75, yMin);
    yMax = isPct ? Math.min(55, yMax) : Math.min(1.55, yMax);

    const sx = x => PAD.left + ((clamp(x, xMin, xMax) - xMin) / (xMax - xMin)) * PW;
    const sy = y => PAD.top + PH - ((clamp(y, yMin + (yMax - yMin) * 0.03, yMax - (yMax - yMin) * 0.03) - yMin) / (yMax - yMin)) * PH;

    const parts = [];
    parts.push(`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">`);
    parts.push(`<rect x="${PAD.left}" y="${PAD.top}" width="${PW}" height="${PH}" fill="#ffffff" stroke="#d4d0c7" stroke-width="1"/>`);

    const xTicks = isSpan ? [0, 0.5, 1.0, 1.5, 2.0] : [0, 3, 6, 9, 12, 15, 18];
    for (const xt of xTicks) {
      const px = sx(xt);
      parts.push(`<line x1="${px.toFixed(1)}" y1="${PAD.top}" x2="${px.toFixed(1)}" y2="${PAD.top + PH}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${px.toFixed(1)}" y="${PAD.top + PH + 20}" text-anchor="middle" font-size="15" fill="#646a73">${isSpan ? xt.toFixed(1) : xt}</text>`);
    }
    for (let k = 0; k <= 4; k++) {
      const yv = yMin + (k / 4) * (yMax - yMin);
      const py = PAD.top + PH - (k / 4) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${py.toFixed(1)}" x2="${PAD.left + PW}" y2="${py.toFixed(1)}" stroke="#f0ede6" stroke-width="1"/>`);
      parts.push(`<text x="${PAD.left - 9}" y="${(py + 5).toFixed(1)}" text-anchor="end" font-size="15" fill="#646a73">${isPct ? yv.toFixed(0) + "%" : yv.toFixed(2) + "x"}</text>`);
    }

    const baseVal = isPct ? 0 : 1.0;
    if (baseVal >= yMin && baseVal <= yMax) {
      const by = PAD.top + PH - ((baseVal - yMin) / (yMax - yMin)) * PH;
      parts.push(`<line x1="${PAD.left}" y1="${by.toFixed(1)}" x2="${PAD.left + PW}" y2="${by.toFixed(1)}" stroke="#475569" stroke-width="1.2" stroke-dasharray="5 4"/>`);
    }

    pts.forEach((p, idx) => {
      const pm = PAT_META[p.c.pattern] || PAT_META.Unsigned;
      parts.push(
        `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="3.6" fill="${pm.color}" fill-opacity="0.72" stroke="#ffffff" stroke-width="0.7" class="aj-spt" data-i="${idx}"/>`
      );
    });

    parts.push(`<text x="${PAD.left + PW / 2}" y="${H - 8}" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${isSpan ? _t("行跨度 span（0–3，仅含 RC 谱面）", "Row Span (0–3, RC charts only)") : _t("谱面真值难度 ND", "Ground-Truth ND")}</text>`);
    parts.push(`<text transform="rotate(-90)" x="${-(PAD.top + PH / 2)}" y="19" text-anchor="middle" font-size="15.5" font-weight="600" fill="#4b5563">${isPct ? _t("抖动涨跌 %", "Jitter Shift %") : "r*_jitter"}</text>`);
    parts.push(`</svg>`);

    const wrap = document.getElementById("aj-chart-struct");
    wrap.innerHTML = parts.join("");

    document.getElementById("aj-struct-title").textContent = _t(`C. ${algo.name}：抖动偏移 × ${isSpan ? "行跨度 span" : "真值 ND"}`, `C. ${algo.name}: Jitter Shift × ${isSpan ? "Row Span" : "Truth ND"}`);
    document.getElementById("aj-struct-badge").textContent = _t(`MAPE ${algo.aj.mape?.toFixed(2) ?? "—"}% · 显示 ${pts.length} 张`, `MAPE ${algo.aj.mape?.toFixed(2) ?? "—"}% · ${pts.length} charts`);

    wrap.querySelectorAll(".aj-spt").forEach(el => {
      el.addEventListener("mouseenter", evt => {
        const p = pts[parseInt(el.dataset.i, 10)];
        const pm = PAT_META[p.c.pattern] || PAT_META.Unsigned;
        showTip(evt, `
          <div class="tt-name">${esc(p.c.name)}</div>
          <div class="tt-sub"><span style="color:${pm.color};font-weight:700">${pm.label}</span> · ND ${p.c.expected.toFixed(1)}</div>
          <div class="tt-row"><span>r*_jitter</span><strong>${p.rj !== null ? _rate(p.rj, 4) : "—"}</strong></div>
          <div class="tt-row"><span>${_t("抖动相对变动", "Jitter Relative Shift")}</span><strong>${p.jp !== null ? (p.jp >= 0 ? "+" : "") + p.jp.toFixed(2) + "%" : "—"}</strong></div>
          ${p.c.span !== null ? `<div class="tt-row"><span>${_t("span / 熵 H", "Span / Entropy H")}</span><strong>${p.c.span.toFixed(3)} / ${p.c.entropy.toFixed(3)} bit</strong></div>` : ""}
        `);
      });
      el.addEventListener("mousemove", moveTip);
      el.addEventListener("mouseleave", hideTip);
    });

    // Extreme examples + gating breakdown
    const topPos = [...pts].sort((a, b) => (b.jp ?? -999) - (a.jp ?? -999)).slice(0, 2);
    const topNeg = [...pts].sort((a, b) => (a.jp ?? 999) - (b.jp ?? 999)).slice(0, 2);
    const posStr = topPos.map(x => `${esc(x.c.name.slice(0, 18))}(+${x.jp?.toFixed(1)}%)`).join(" · ") || "—";
    const negStr = topNeg.map(x => `${esc(x.c.name.slice(0, 18))}(${x.jp?.toFixed(1)}%)`).join(" · ") || "—";

    document.getElementById("aj-detail-box").innerHTML = `
      <div class="detail-grid" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:0">
        <div class="detail-kv"><span>${_t("AJ 综合得分：", "AJ Score: ")}</span><strong>${algo.aj_score?.toFixed(2) ?? "—"}</strong></div>
        <div class="detail-kv"><span>${_t("排列敏感度：", "Arr. Sens.: ")}</span><strong style="color:${algo.aj.is_arr_blind ? "#dc2626" : "#15803d"}">${algo.aj.arr_sens_pct?.toFixed(1) ?? "—"}%</strong></div>
        <div class="detail-kv"><span>${_t("方向(虚高/虚低)：", "Over / Under: ")}</span><strong>${((algo.aj.hardening_share ?? 0) * 100).toFixed(0)}% / ${((algo.aj.softening_share ?? 0) * 100).toFixed(0)}%</strong></div>
      </div>
      <div style="margin-top:8px;font-size:14.5px;color:var(--muted)">${_t("最大虚高样本：", "Top overrated: ")}${posStr}</div>
      <div style="margin-top:4px;font-size:14.5px;color:var(--muted)">${_t("最大虚低样本：", "Top underrated: ")}${negStr}</div>
    `;
  }

  function renderAjAll() {
    renderAjQuad();
    renderAjPatternBoxes();
    renderAjStructScatter();
  }

  // ==================== BOOT & WIRING ====================

  function buildPatFilter(containerId, activeGetter, onSelect) {
    const box = document.getElementById(containerId);
    box.innerHTML = "";
    const counts = { all: S2.data.charts.length };
    for (const c of S2.data.charts) counts[c.pattern] = (counts[c.pattern] || 0) + 1;
    for (const pk of ["all", ...PAT_LIST]) {
      if (!counts[pk]) continue;
      const btn = document.createElement("button");
      const meta = PAT_META[pk];
      btn.className = "pat-btn" + (pk === activeGetter() ? "" : " off");
      btn.dataset.pat = pk;
      btn.innerHTML = `${meta ? `<span class="pat-dot" style="background:${meta.color}"></span>` : ""}${pk === "all" ? _t("全部", "All") : meta.short} (${counts[pk]})`;
      btn.addEventListener("click", () => {
        onSelect(pk);
        box.querySelectorAll(".pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== pk));
      });
      box.appendChild(btn);
    }
  }

  function initAjAslnUI(data) {
    S2.data = data;
    S2.loaded = true;
    if (window.CAB_PICKER) {
      window.CAB_PICKER.registerExtra("aj_asln", data.algorithms);
      const picked = window.CAB_PICKER.getSlug();
      if (data.algorithms.some(a => a.id === picked)) {
        S2.asln.algoId = picked;
        S2.aj.algoId = picked;
      }
    }

    // Populate ASLN algo dropdown
    const aslnSel = document.getElementById("asln-algo-select");
    aslnSel.innerHTML = "";
    for (const a of [...data.algorithms].sort((x, y) => (y.asln_score ?? -1) - (x.asln_score ?? -1))) {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = _t(`${a.name}（ASLN ${a.asln_score?.toFixed(1) ?? "—"} / 断崖 ${a.asln.cliff_count}）`, `${a.name} (ASLN ${a.asln_score?.toFixed(1) ?? "—"} / ${a.asln.cliff_count} cliffs)`);
      aslnSel.appendChild(o);
    }
    aslnSel.value = S2.asln.algoId;
    aslnSel.addEventListener("change", () => {
      S2.asln.algoId = aslnSel.value;
      if (window.CAB_PICKER && window.CAB_PICKER.getSlug() !== aslnSel.value) window.CAB_PICKER.selectAlgo(aslnSel.value, false);
      renderAslnAll();
    });

    document.getElementById("asln-sort-select").addEventListener("change", e => {
      S2.asln.sort = e.target.value;
      renderAslnOverview();
    });
    document.getElementById("asln-gate-filter").addEventListener("change", e => {
      S2.asln.gateFilter = e.target.value;
      renderAslnOverview();
    });
    document.getElementById("asln-metric-select").addEventListener("change", e => {
      S2.asln.metric = e.target.value;
      renderAslnScatter();
    });
    buildPatFilter("asln-pattern-filter", () => S2.asln.patFilter, pk => {
      S2.asln.patFilter = pk;
      renderAslnScatter();
    });

    // Populate AJ algo dropdown
    const ajSel = document.getElementById("aj-algo-select");
    ajSel.innerHTML = "";
    for (const a of [...data.algorithms].sort((x, y) => (y.aj_score ?? -1) - (x.aj_score ?? -1))) {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = `${a.name} (AJ ${a.aj_score?.toFixed(1) ?? "—"} / arr ${a.aj.arr_sens_pct?.toFixed(0) ?? "—"}%)`;
      ajSel.appendChild(o);
    }
    ajSel.value = S2.aj.algoId;
    ajSel.addEventListener("change", () => {
      S2.aj.algoId = ajSel.value;
      if (window.CAB_PICKER && window.CAB_PICKER.getSlug() !== ajSel.value) window.CAB_PICKER.selectAlgo(ajSel.value, false);
      renderAjAll();
    });

    document.getElementById("aj-quad-y").addEventListener("change", e => {
      S2.aj.quadY = e.target.value;
      renderAjQuad();
    });
    document.getElementById("aj-metric-select").addEventListener("change", e => {
      S2.aj.metric = e.target.value;
      renderAjPatternBoxes();
      renderAjStructScatter();
    });
    document.getElementById("aj-x-select").addEventListener("change", e => {
      S2.aj.xAxis = e.target.value;
      renderAjStructScatter();
    });
    buildPatFilter("aj-pattern-filter", () => S2.aj.patFilter, pk => {
      S2.aj.patFilter = pk;
      renderAjStructScatter();
    });

    document.querySelectorAll("#aj-quad-label-mode .toggle-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        S2.aj.labelMode = btn.dataset.mode || "rep";
        document.querySelectorAll("#aj-quad-label-mode .toggle-btn").forEach(b => b.classList.toggle("active", b === btn));
        renderAjQuad();
      });
    });

    window.addEventListener("tab-reset", evt => {
      const t = evt.detail?.tab;
      if (t === "asln") {
        S2.asln.sort = "asln_desc";
        S2.asln.gateFilter = "all";
        S2.asln.metric = "rstar";
        S2.asln.patFilter = "all";
        document.getElementById("asln-sort-select").value = "asln_desc";
        document.getElementById("asln-gate-filter").value = "all";
        document.getElementById("asln-metric-select").value = "rstar";
        document.querySelectorAll("#asln-pattern-filter .pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== "all"));
        renderAslnAll();
      } else if (t === "aj") {
        S2.aj.quadY = "rstar";
        S2.aj.metric = "rstar";
        S2.aj.xAxis = "expected";
        S2.aj.patFilter = "all";
        S2.aj.labelMode = "rep";
        document.getElementById("aj-quad-y").value = "rstar";
        document.getElementById("aj-metric-select").value = "rstar";
        document.getElementById("aj-x-select").value = "expected";
        document.querySelectorAll("#aj-pattern-filter .pat-btn").forEach(b => b.classList.toggle("off", b.dataset.pat !== "all"));
        document.querySelectorAll("#aj-quad-label-mode .toggle-btn").forEach(b => b.classList.toggle("active", b.dataset.mode === "rep"));
        renderAjAll();
      }
    });

    window.addEventListener("cab:lang-change", () => {
      if (!S2.loaded) return;
      buildPatFilter("asln-pattern-filter", () => S2.asln.patFilter, pk => {
        S2.asln.patFilter = pk;
        renderAslnScatter();
      });
      buildPatFilter("aj-pattern-filter", () => S2.aj.patFilter, pk => {
        S2.aj.patFilter = pk;
        renderAjStructScatter();
      });
      renderAslnAll();
      renderAjAll();
    });

    window.addEventListener("cab:landscape-ready", () => {
      if (!S2.loaded) return;
      renderAjQuad();
    });

    renderAslnAll();
    renderAjAll();
  }

  async function ensureLoaded() {
    if (S2.loaded || S2.loading) return;
    S2.loading = true;
    try {
      const res = await fetch("aj_asln_data.json?v=20261215b");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      initAjAslnUI(d);
    } catch (err) {
      const banner = document.getElementById("error-banner");
      if (banner) {
        banner.style.display = "block";
        banner.textContent = _t(`无法加载 aj_asln_data.json（${err.message}）`, `Failed to load aj_asln_data.json (${err.message})`);
      }
    } finally {
      S2.loading = false;
    }
  }

  window.addEventListener("tab-activated", evt => {
    const tab = evt.detail?.tab;
    if (tab === "asln" || tab === "aj") {
      ensureLoaded();
    }
  });

  const initHash = window.location.hash.replace(/^#/, "");
  if (initHash === "asln" || initHash === "aj") {
    ensureLoaded();
  }
})();
