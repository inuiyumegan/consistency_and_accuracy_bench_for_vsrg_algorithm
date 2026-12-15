(() => {
  const HOME_STATE = {
    data: null,
    viewMode: "scores",    // "scores" | "raw" | "meta"
    barMetric: "total",    // "total" | "acc" | "isacc" | "ain" | "asln" | "ct" | "sp" | "aj"
    pool: "all",           // "all" | "readme21" | "no_refuse"
    search: "",
    sortKey: "total",
    sortDir: "desc",       // "desc" | "asc"
    selectedId: "",
    ndSpanSub: "growth",   // "growth" | "cum6"
  };

  const BAR_LABELS = {
    total: "CAB 总分",
    acc: "ACC 基准",
    isacc: "ISACC 域内",
    ain: "AIN 抗倒吸",
    asln: "ASLN 抗短面",
    ct: "CT 连续性",
    sp: "SP 计算速度",
    aj: "AJ 抗抖动",
  };

  const FAM_NAMES = {
    xdc1: "Daniel 体系", daniel: "Daniel 体系",
    arily: "Arily 体系",
    spmrating: "SPMRating 体系",
    spmrating_compact: "SPMRating 体系",
    "spmrating_v1.2.0_compact": "SPMRating 体系",
    "spmrating_v1.2.0_detail": "SPMRating 体系",
    "spmrating_v1.1.1": "SPMRating 体系",
    "spmrating_v1.0.0": "SPMRating 体系",
    "spmrating_v0.4.0": "SPMRating 体系",
    koishi: "Koishi 体系",
    "dan-overlay": "Dan-Overlay 体系", "dan-overlay_3.2": "Dan-Overlay 体系", "dan-overlay_2.3.5": "Dan-Overlay 体系",
    treestar_v4: "Treestar 体系", treestar_v3: "Treestar 体系", treestar_v2: "Treestar 体系", treestar: "Treestar 体系",
    lunacy: "Lunacy 体系",
    companella: "Companella 体系", "companella_v7.3.3": "Companella 体系",
    roxy: "MMA 体系", "roxy_v2.0.0": "MMA 体系", "roxy_v1.7.3": "MMA 体系",
    azusa: "MMA 体系", "azusa_v2.0.0": "MMA 体系", "azusa_v1.4.0": "MMA 体系",
    mixed: "MMA 体系", "mixed_v2.0.0": "MMA 体系", "mixed_v1.7.3": "MMA 体系",
    enissay_experimental: "Enissay 体系", enissay_test: "Enissay 体系",
    "sunny-rs": "osu! 体系", "osu-hold-fix": "osu! 体系",
    "osu-official": "osu! 体系", "osu-mania-former": "osu! 体系",
    minacalc_0_70: "Etterna 体系", "minacalc_0.70": "Etterna 体系",
    "minacalc_0.68": "Etterna 体系", minacalc: "Etterna 体系",
    "minacalc_0.74": "Etterna 体系", "minacalc_0.75": "Etterna 体系",
    interlude: "Interlude 体系", quaver: "Quaver 体系",
  };

  function toSlug(id) {
    return String(id || "").replace(/^results_/, "").replace(/_standard$/, "");
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getFilteredSortedAlgos() {
    if (!HOME_STATE.data) return [];
    const q = HOME_STATE.search.trim().toLowerCase();
    const list = HOME_STATE.data.algorithms.filter(a => {
      if (HOME_STATE.pool === "readme21" && !a.in_readme_21) return false;
      if (HOME_STATE.pool === "no_refuse" && a.ln_refusing) return false;
      if (q) {
        const fam = (FAM_NAMES[toSlug(a.id)] || "").toLowerCase();
        const hay = `${a.name} ${a.base_name || ""} ${a.version || ""} ${a.version_detail || ""} ${fam} ${a.author || ""} ${a.repo_label || ""} ${a.scp || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const key = HOME_STATE.sortKey;
    const dir = HOME_STATE.sortDir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      const va = a[key];
      const vb = b[key];
      const na = va === null || va === undefined || Number.isNaN(va);
      const nb = vb === null || vb === undefined || Number.isNaN(vb);
      if (na && nb) return (b.total ?? -1) - (a.total ?? -1);
      if (na) return 1;
      if (nb) return -1;
      if (va !== vb) return (va - vb) * dir;
      return (b.total ?? -1) - (a.total ?? -1);
    });
    return list;
  }

  function fmtNum(v, digits = 2, suffix = "") {
    if (v === null || v === undefined || Number.isNaN(v)) return `<span class="lb-dash">—</span>`;
    return `${Number(v).toFixed(digits)}${suffix}`;
  }

  function sortIcon(colKey) {
    if (HOME_STATE.sortKey !== colKey) return "";
    return HOME_STATE.sortDir === "asc" ? " ▲" : " ▼";
  }

  function renderHomeTable() {
    const wrap = document.getElementById("home-leaderboard-wrap");
    if (!wrap || !HOME_STATE.data) return;

    const rows = getFilteredSortedAlgos();
    const rankByTotal = {};
    [...HOME_STATE.data.algorithms]
      .sort((a, b) => (b.total ?? -1) - (a.total ?? -1))
      .forEach((a, i) => { rankByTotal[a.id] = i + 1; });

    const barKey = HOME_STATE.barMetric;
    const barTitle = BAR_LABELS[barKey] || "CAB 总分";
    const badge = document.getElementById("home-lb-badge");
    if (badge) {
      badge.textContent = `显示 ${rows.length} / ${HOME_STATE.data.algorithms.length} 款 · 横条: ${barTitle}`;
    }

    const statBox = document.getElementById("side-stat-leaderboard");
    if (statBox) {
      const rcN = HOME_STATE.data.meta?.total_rc ?? 1444;
      const top1 = HOME_STATE.data.algorithms[0];
      statBox.innerHTML =
        `<div>排行榜命中：<strong>${rows.length}</strong> / ${HOME_STATE.data.algorithms.length} 算法</div>` +
        `<div>榜首：<strong>${esc(top1?.name || "—")}</strong> (${top1?.total?.toFixed(2) ?? "—"}) · RC <strong>${rcN}</strong> 张</div>`;
    }

    if (!rows.length) {
      wrap.innerHTML = `<div style="padding:28px;text-align:center;color:var(--muted);font-size:15px">没有匹配当前筛选条件的算法，请尝试清空搜索词或切换算法池。</div>`;
      return;
    }

    const parts = [];
    parts.push(`<table class="lb-table">`);
    if (HOME_STATE.viewMode === "scores") {
      parts.push(`<thead><tr>
        <th class="col-rank" data-sort="total">名次</th>
        <th class="col-name">算法</th>
        <th class="col-bar" data-sort="${esc(barKey)}">${esc(barTitle)} 对比条（0–100）${sortIcon(barKey)}</th>
        <th class="col-num lb-sort" data-sort="total">CAB 总分${sortIcon("total")}</th>
        <th class="col-num lb-sort" data-sort="acc">ACC${sortIcon("acc")}</th>
        <th class="col-num lb-sort" data-sort="isacc">ISACC${sortIcon("isacc")}</th>
        <th class="col-scp">范围 (SCP)</th>
        <th class="col-num lb-sort" data-sort="ain">AIN${sortIcon("ain")}</th>
        <th class="col-num lb-sort" data-sort="asln">ASLN${sortIcon("asln")}</th>
        <th class="col-num lb-sort" data-sort="ct">CT${sortIcon("ct")}</th>
        <th class="col-num lb-sort" data-sort="sp">SP${sortIcon("sp")}</th>
        <th class="col-num lb-sort" data-sort="aj">AJ${sortIcon("aj")}</th>
      </tr></thead><tbody>`);

      // Identify per-column maxima (across currently displayed rows) for subtle bold emphasis like README
      const maxCols = {};
      for (const k of ["total", "acc", "isacc", "ain", "asln", "ct", "sp", "aj"]) {
        let best = -Infinity;
        for (const r of rows) {
          if (r[k] !== null && r[k] !== undefined && r[k] > best) best = r[k];
        }
        maxCols[k] = best;
      }

      rows.forEach((a, idx) => {
        const isSel = a.id === HOME_STATE.selectedId;
        const rk = rankByTotal[a.id] || (idx + 1);
        const fam = FAM_NAMES[toSlug(a.id)] || "";
        const barVal = a[barKey];
        const pct = barVal !== null && barVal !== undefined ? Math.max(0, Math.min(100, barVal)) : 0;
        const dag = a.ln_refusing ? `<sup class="lb-dag" title="拒绝 LN 谱面，ACC 已按键型覆盖率折算">†</sup>` : "";
        const baseName = a.base_name || a.name;
        const ico = a.icon ? `<img class="algo-ico" src="${esc(a.icon)}" alt="" loading="lazy">` : "";

        const cellScore = (k) => {
          const v = a[k];
          if (v === null || v === undefined) return `<span class="lb-dash">—</span>`;
          const isBest = Math.abs(v - maxCols[k]) < 0.005;
          return `<span class="${isBest ? "lb-best" : ""}">${v.toFixed(2)}</span>`;
        };

        const totPillClass = rk === 1 ? "lb-tot top1" : "lb-tot";
        const barColClass = rk === 1 ? "lb-bar-fill top1" : "lb-bar-fill";

        parts.push(`<tr class="lb-row ${isSel ? "active" : ""}" data-algo="${esc(a.id)}">
          <td class="col-rank"><span class="lb-rk ${rk <= 3 ? "top3" : ""}">${String(rk).padStart(2, "0")}</span></td>
          <td class="col-name">
            <div class="lb-name-main" title="${esc(a.version_detail || baseName)}">${ico}${esc(baseName)}${dag}</div>
          </td>
          <td class="col-bar">
            <div class="lb-bar-track" title="${esc(barTitle)}: ${barVal !== null && barVal !== undefined ? barVal.toFixed(2) : "—"}">
              <div class="lb-bar-ref" style="left:60%"></div>
              <div class="lb-bar-ref" style="left:80%"></div>
              ${barVal !== null && barVal !== undefined ? `<div class="${barColClass}" style="width:${pct.toFixed(1)}%"></div>` : ""}
            </div>
          </td>
          <td class="col-num"><span class="${totPillClass}">${a.total !== null && a.total !== undefined ? a.total.toFixed(2) : "—"}</span></td>
          <td class="col-num">${cellScore("acc")}</td>
          <td class="col-num">${cellScore("isacc")}</td>
          <td class="col-scp">${a.scp ? `<span class="lb-scp-pill">${esc(a.scp)}</span>` : `<span class="lb-dash">—</span>`}</td>
          <td class="col-num">${cellScore("ain")}</td>
          <td class="col-num">${cellScore("asln")}</td>
          <td class="col-num">${cellScore("ct")}</td>
          <td class="col-num">${cellScore("sp")}</td>
          <td class="col-num">${cellScore("aj")}</td>
        </tr>`);
      });
      parts.push(`</tbody>`);
    } else if (HOME_STATE.viewMode === "raw") {
      parts.push(`<thead><tr>
        <th class="col-rank">名次</th>
        <th class="col-name">算法</th>
        <th class="col-num lb-sort" data-sort="rmse">ND-RMSE ↓${sortIcon("rmse")}</th>
        <th class="col-num lb-sort" data-sort="mae">MAE ↓${sortIcon("mae")}</th>
        <th class="col-num lb-sort" data-sort="rho">Spearman ρ ↑${sortIcon("rho")}</th>
        <th class="col-num lb-sort" data-sort="inv_freq">倒吸指数 ↓${sortIcon("inv_freq")}</th>
        <th class="col-num lb-sort" data-sort="itr">ITR %${sortIcon("itr")}</th>
        <th class="col-num lb-sort" data-sort="sln_rmse">短面 RMSE ↓${sortIcon("sln_rmse")}</th>
        <th class="col-num lb-sort" data-sort="roughness">粗糙度 ↓${sortIcon("roughness")}</th>
        <th class="col-num lb-sort" data-sort="speed_ms">速度 ms/s ↓${sortIcon("speed_ms")}</th>
        <th class="col-num lb-sort" data-sort="jitter_rmse">抖动 RMSE ↓${sortIcon("jitter_rmse")}</th>
      </tr></thead><tbody>`);

      rows.forEach((a, idx) => {
        const isSel = a.id === HOME_STATE.selectedId;
        const rk = rankByTotal[a.id] || (idx + 1);
        const fam = FAM_NAMES[toSlug(a.id)] || "";
        const dag = a.ln_refusing ? `<sup class="lb-dag">†</sup>` : "";
        const baseName = a.base_name || a.name;
        const ico = a.icon ? `<img class="algo-ico" src="${esc(a.icon)}" alt="" loading="lazy">` : "";
        parts.push(`<tr class="lb-row ${isSel ? "active" : ""}" data-algo="${esc(a.id)}">
          <td class="col-rank"><span class="lb-rk ${rk <= 3 ? "top3" : ""}">${String(rk).padStart(2, "0")}</span></td>
          <td class="col-name">
            <div class="lb-name-main" title="${esc(a.version_detail || baseName)}">${ico}${esc(baseName)}${dag}</div>
          </td>
          <td class="col-num">${fmtNum(a.rmse, 4)}</td>
          <td class="col-num">${fmtNum(a.mae, 3)}</td>
          <td class="col-num">${fmtNum(a.rho, 3)}</td>
          <td class="col-num">${fmtNum(a.inv_freq, 3)}</td>
          <td class="col-num">${fmtNum(a.itr, 1)}</td>
          <td class="col-num">${fmtNum(a.sln_rmse, 3)}</td>
          <td class="col-num">${fmtNum(a.roughness, 3)}</td>
          <td class="col-num">${fmtNum(a.speed_ms, 4)}</td>
          <td class="col-num">${fmtNum(a.jitter_rmse, 3)}</td>
        </tr>`);
      });
      parts.push(`</tbody>`);
    } else if (HOME_STATE.viewMode === "domains") {
      const PAT_ZH = {
        jack: "叠键 Jack",
        speed: "乱键 Speed",
        stamina: "切换 Stamina",
        tech: "技巧 Tech",
        ln: "面条 LN",
        course: "段位 Course",
        unsigned: "未归类",
      };
      const fmtList = (dp, verdictKey, badgeCls) => {
        const verdicts = (dp && Array.isArray(dp.verdicts)) ? dp.verdicts.filter(v => v.verdict === verdictKey) : [];
        if (!verdicts.length) return `<span class="lb-dash">—</span>`;
        return verdicts.map(v => {
          const lbl = PAT_ZH[v.pattern] || v.pattern;
          return `<span class="dp-pill ${badgeCls}" title="RMSE ${Number(v.rmse).toFixed(3)} · 样本 ${v.samples} 张">${esc(lbl)} (${Number(v.ratio).toFixed(2)}x)</span>`;
        }).join(" ");
      };

      parts.push(`<thead><tr>
        <th class="col-rank">名次</th>
        <th class="col-name">算法</th>
        <th class="col-num">基线 RMSE</th>
        <th>擅长 (≤ 0.80x)</th>
        <th>达标 (0.80–1.20x)</th>
        <th>不擅长 (&gt; 1.20x)</th>
      </tr></thead><tbody>`);

      rows.forEach((a, idx) => {
        const isSel = a.id === HOME_STATE.selectedId;
        const rk = rankByTotal[a.id] || (idx + 1);
        const dag = a.ln_refusing ? `<sup class="lb-dag">†</sup>` : "";
        const baseName = a.base_name || a.name;
        const ico = a.icon ? `<img class="algo-ico" src="${esc(a.icon)}" alt="" loading="lazy">` : "";
        const dp = a.domain_profile;
        const baseRmse = dp && dp.baseline_rmse !== undefined && dp.baseline_rmse !== null
          ? Number(dp.baseline_rmse).toFixed(3)
          : "—";
        parts.push(`<tr class="lb-row ${isSel ? "active" : ""}" data-algo="${esc(a.id)}">
          <td class="col-rank"><span class="lb-rk ${rk <= 3 ? "top3" : ""}">${String(rk).padStart(2, "0")}</span></td>
          <td class="col-name"><div class="lb-name-main" title="${esc(a.version_detail || baseName)}">${ico}${esc(baseName)}${dag}</div></td>
          <td class="col-num">${baseRmse}</td>
          <td style="line-height:1.7">${fmtList(dp, "strength", "dp-str")}</td>
          <td style="line-height:1.7">${fmtList(dp, "adequate", "dp-ade")}</td>
          <td style="line-height:1.7">${fmtList(dp, "weakness", "dp-weak")}</td>
        </tr>`);
      });
      parts.push(`</tbody>`);
    } else {
      parts.push(`<thead><tr>
        <th class="col-rank">名次</th>
        <th class="col-name">算法</th>
        <th>所属体系</th>
        <th>收录版本 / 提交追踪</th>
        <th>作者 / 维护团队</th>
        <th>开源仓库</th>
        <th>评测范围与说明</th>
      </tr></thead><tbody>`);

      rows.forEach((a, idx) => {
        const isSel = a.id === HOME_STATE.selectedId;
        const rk = rankByTotal[a.id] || (idx + 1);
        const fam = FAM_NAMES[toSlug(a.id)] || "";
        const baseName = a.base_name || a.name;
        const ico = a.icon ? `<img class="algo-ico" src="${esc(a.icon)}" alt="" loading="lazy">` : "";
        const link = a.repo_url
          ? `<a class="lb-repo-link" href="${esc(a.repo_url)}" target="_blank" rel="noopener noreferrer">${esc(a.repo_label || a.repo_url)} ↗</a>`
          : `<span class="lb-dash">—</span>`;
        const covNote = a.ln_refusing
          ? `<span class="lb-warn-pill">† 拒绝 LN 谱面（按覆盖率折算）</span>`
          : (a.scp ? `<span class="lb-scp-pill">${esc(a.scp)}</span>` : `全量 1735 张谱面`);
        parts.push(`<tr class="lb-row ${isSel ? "active" : ""}" data-algo="${esc(a.id)}">
          <td class="col-rank"><span class="lb-rk ${rk <= 3 ? "top3" : ""}">${String(rk).padStart(2, "0")}</span></td>
          <td class="col-name"><div class="lb-name-main">${ico}${esc(baseName)}</div></td>
          <td>${esc(fam)}</td>
          <td style="font-size:13px;color:var(--muted)">${esc(a.version_detail || a.version || "—")}</td>
          <td>${esc(a.author || "—")}</td>
          <td>${link}</td>
          <td>${covNote}</td>
        </tr>`);
      });
      parts.push(`</tbody>`);
    }

    parts.push(`</table>`);
    wrap.innerHTML = parts.join("");

    wrap.querySelectorAll("th.lb-sort").forEach(th => {
      th.addEventListener("click", () => {
        const k = th.dataset.sort;
        if (HOME_STATE.sortKey === k) {
          HOME_STATE.sortDir = HOME_STATE.sortDir === "desc" ? "asc" : "desc";
        } else if (HOME_STATE.viewMode === "domains") {
      const PAT_ZH = {
        jack: "叠键 Jack",
        speed: "乱键 Speed",
        stamina: "切换 Stamina",
        tech: "技巧 Tech",
        ln: "面条 LN",
        course: "段位 Course",
        unsigned: "未归类",
      };
      const fmtList = (dp, verdictKey, badgeCls) => {
        const verdicts = (dp && Array.isArray(dp.verdicts)) ? dp.verdicts.filter(v => v.verdict === verdictKey) : [];
        if (!verdicts.length) return `<span class="lb-dash">—</span>`;
        return verdicts.map(v => {
          const lbl = PAT_ZH[v.pattern] || v.pattern;
          return `<span class="dp-pill ${badgeCls}" title="RMSE ${Number(v.rmse).toFixed(3)} · 样本 ${v.samples} 张">${esc(lbl)} (${Number(v.ratio).toFixed(2)}x)</span>`;
        }).join(" ");
      };

      parts.push(`<thead><tr>
        <th class="col-rank">名次</th>
        <th class="col-name">算法</th>
        <th class="col-num">基线 RMSE</th>
        <th>擅长 (≤ 0.80x)</th>
        <th>达标 (0.80–1.20x)</th>
        <th>不擅长 (&gt; 1.20x)</th>
      </tr></thead><tbody>`);

      rows.forEach((a, idx) => {
        const isSel = a.id === HOME_STATE.selectedId;
        const rk = rankByTotal[a.id] || (idx + 1);
        const dag = a.ln_refusing ? `<sup class="lb-dag">†</sup>` : "";
        const baseName = a.base_name || a.name;
        const ico = a.icon ? `<img class="algo-ico" src="${esc(a.icon)}" alt="" loading="lazy">` : "";
        const dp = a.domain_profile;
        const baseRmse = dp && dp.baseline_rmse !== undefined && dp.baseline_rmse !== null
          ? Number(dp.baseline_rmse).toFixed(3)
          : "—";
        parts.push(`<tr class="lb-row ${isSel ? "active" : ""}" data-algo="${esc(a.id)}">
          <td class="col-rank"><span class="lb-rk ${rk <= 3 ? "top3" : ""}">${String(rk).padStart(2, "0")}</span></td>
          <td class="col-name"><div class="lb-name-main" title="${esc(a.version_detail || baseName)}">${ico}${esc(baseName)}${dag}</div></td>
          <td class="col-num">${baseRmse}</td>
          <td style="line-height:1.7">${fmtList(dp, "strength", "dp-str")}</td>
          <td style="line-height:1.7">${fmtList(dp, "adequate", "dp-ade")}</td>
          <td style="line-height:1.7">${fmtList(dp, "weakness", "dp-weak")}</td>
        </tr>`);
      });
      parts.push(`</tbody>`);
    } else {
          HOME_STATE.sortKey = k;
          const lowerIsBetter = ["rmse", "mae", "inv_freq", "sln_rmse", "roughness", "speed_ms", "jitter_rmse"].includes(k);
          HOME_STATE.sortDir = lowerIsBetter ? "asc" : "desc";
        }
        renderHomeTable();
      });
    });

    wrap.querySelectorAll("tr.lb-row").forEach(tr => {
      tr.addEventListener("click", evt => {
        if (evt.target && evt.target.closest("a")) return;
        const id = tr.dataset.algo;
        HOME_STATE.selectedId = id;
        if (window.CAB_PICKER) window.CAB_PICKER.selectAlgo(id, true);
        renderHomeTable();
        renderNdSpanChart();
      });
    });
  }

  function showSpanTooltip(evt, html) {
    const tt = document.getElementById("tooltip");
    if (!tt) return;
    tt.innerHTML = html;
    tt.style.display = "block";
    const x = Math.min(window.innerWidth - 330, evt.clientX + 14);
    const y = Math.min(window.innerHeight - 230, evt.clientY + 14);
    tt.style.left = `${x}px`;
    tt.style.top = `${y}px`;
  }

  function hideSpanTooltip() {
    const tt = document.getElementById("tooltip");
    if (tt) tt.style.display = "none";
  }

  function buildPolySegments(xs, ys, sx, sy) {
    const segs = [];
    let cur = [];
    for (let i = 0; i < xs.length; i++) {
      const y = ys[i];
      if (y === null || y === undefined || !Number.isFinite(y)) {
        if (cur.length >= 2) segs.push(cur);
        cur = [];
      } else {
        cur.push(`${sx(xs[i]).toFixed(1)},${sy(y).toFixed(1)}`);
      }
    }
    if (cur.length >= 2) segs.push(cur);
    return segs.map(pts => `M${pts.join(" L")}`).join(" ");
  }

  function buildBandPath(xs, yLo, yHi, sx, sy) {
    const chunks = [];
    let cur = [];
    for (let i = 0; i < xs.length; i++) {
      const lo = yLo[i], hi = yHi[i];
      if (lo === null || lo === undefined || hi === null || hi === undefined || !Number.isFinite(lo) || !Number.isFinite(hi)) {
        if (cur.length >= 2) chunks.push(cur);
        cur = [];
      } else {
        cur.push(i);
      }
    }
    if (cur.length >= 2) chunks.push(cur);
    return chunks.map(idxs => {
      const upper = idxs.map(i => `${sx(xs[i]).toFixed(1)},${sy(yHi[i]).toFixed(1)}`);
      const lower = [...idxs].reverse().map(i => `${sx(xs[i]).toFixed(1)},${sy(yLo[i]).toFixed(1)}`);
      return `M${upper.join(" L")} L${lower.join(" L")} Z`;
    }).join(" ");
  }

  function renderNdSpanChart() {
    const host = document.getElementById("chart-nd-span");
    if (!host || !HOME_STATE.data || !HOME_STATE.data.nd_span) return;
    const ns = HOME_STATE.data.nd_span;
    const ndGrid = ns.nd_grid || [];
    if (!ndGrid.length) {
      host.innerHTML = `<div style="padding:20px;color:var(--muted)">暂无 ND 跨度曲线数据。</div>`;
      return;
    }

    const selAlgo = HOME_STATE.data.algorithms.find(a => a.id === HOME_STATE.selectedId) || HOME_STATE.data.algorithms[0];
    const selName = selAlgo ? (selAlgo.base_name || selAlgo.name) : "未选择";
    const selSpan = (selAlgo && Array.isArray(selAlgo.nd_span) && selAlgo.nd_span.length === ndGrid.length) ? selAlgo.nd_span : [];
    const selCum6 = (selAlgo && Array.isArray(selAlgo.nd_cum6) && selAlgo.nd_cum6.length === ndGrid.length) ? selAlgo.nd_cum6 : [];
    const selGrowth = selSpan.map(v => (v !== null && v !== undefined && v > 0) ? (Math.pow(v, 0.1) - 1.0) * 100.0 : null);

    const isCum = HOME_STATE.ndSpanSub === "cum6";
    const W = 1120, H = 595;
    const ml = 68, mr = 24;
    const topY0 = 34, topY1 = 294;
    const botY0 = 336, botY1 = 550;
    const pw = W - ml - mr;
    const xMin = ndGrid[0], xMax = ndGrid[ndGrid.length - 1];
    const sx = x => ml + ((x - xMin) / (xMax - xMin)) * pw;

    // Top y-domain: [1.00, >= 1.30]
    let topMax = 1.30;
    for (const v of selSpan) {
      if (v !== null && v !== undefined && Number.isFinite(v) && v > topMax - 0.01) {
        topMax = Math.min(1.50, Math.ceil((v + 0.015) * 20) / 20);
      }
    }
    const topMin = 1.00;
    const syTop = y => topY1 - ((Math.max(topMin, Math.min(topMax, y)) - topMin) / (topMax - topMin)) * (topY1 - topY0);

    // Bottom y-domain
    let botMin = 0.0, botMax = 1.85;
    if (isCum) {
      botMin = 0.40;
      botMax = 2.25;
      for (const v of selCum6) {
        if (v !== null && v !== undefined && Number.isFinite(v) && v > botMax - 0.05) {
          botMax = Math.min(3.0, Math.ceil((v + 0.08) * 5) / 5);
        }
      }
    } else {
      for (const v of selGrowth) {
        if (v !== null && v !== undefined && Number.isFinite(v) && v > botMax - 0.05) {
          botMax = Math.min(3.5, Math.ceil((v + 0.1) * 5) / 5);
        }
      }
    }
    const syBot = y => botY1 - ((Math.max(botMin, Math.min(botMax, y)) - botMin) / (botMax - botMin)) * (botY1 - botY0);

    const MEMBER_COLORS = [
      "#60a5fa", "#f59e0b", "#34d399", "#f472b6", "#a78bfa",
      "#b45309", "#ec4899", "#94a3b8", "#84cc16", "#06b6d4", "#fb7185",
    ];
    const DAN_GREEK = { 11: "11(α)", 12: "12(β)", 13: "13(γ)", 14: "14(δ)", 15: "15(ε)", 16: "16(ζ)", 17: "17(η)" };

    const svgParts = [`<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" style="user-select:none">`];
    svgParts.push(`<rect x="${ml}" y="${topY0}" width="${pw}" height="${topY1 - topY0}" fill="#fcfcfe" stroke="#cbd5e1" stroke-width="1"/>`);
    svgParts.push(`<rect x="${ml}" y="${botY0}" width="${pw}" height="${botY1 - botY0}" fill="#fcfcfe" stroke="#cbd5e1" stroke-width="1"/>`);

    // Tier shading on bottom cum6 view
    if (isCum) {
      const tiers = [
        [xMin, 10.5, "rgba(219,234,254,0.42)", "数字段"],
        [10.5, 15.5, "rgba(254,243,199,0.45)", "字母段"],
        [15.5, xMax, "rgba(254,226,226,0.42)", "非人类"],
      ];
      tiers.forEach(([a, b, fill, lbl]) => {
        const x0 = sx(a), x1 = sx(b);
        svgParts.push(`<rect x="${x0.toFixed(1)}" y="${botY0}" width="${(x1 - x0).toFixed(1)}" height="${botY1 - botY0}" fill="${fill}"/>`);
        svgParts.push(`<text x="${(x0 + 6).toFixed(1)}" y="${botY0 + 15}" font-size="11" font-weight="600" fill="#64748b">${lbl}</text>`);
      });
    }

    // Vertical integer ND grid lines across both subplots
    for (let d = -1; d <= 17; d++) {
      const gx = sx(d).toFixed(1);
      const major = d % 2 === 0 || d >= 11;
      svgParts.push(`<line x1="${gx}" y1="${topY0}" x2="${gx}" y2="${topY1}" stroke="#e2e8f0" stroke-dasharray="3,3" stroke-width="${major ? 1 : 0.7}"/>`);
      svgParts.push(`<line x1="${gx}" y1="${botY0}" x2="${gx}" y2="${botY1}" stroke="#e2e8f0" stroke-dasharray="3,3" stroke-width="${major ? 1 : 0.7}"/>`);
      const lbl = (isCum && DAN_GREEK[d]) ? DAN_GREEK[d] : String(d);
      svgParts.push(`<text x="${gx}" y="${botY1 + 18}" text-anchor="middle" font-size="11.5" fill="#475569">${lbl}</text>`);
    }
    svgParts.push(`<text x="${ml + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="12.5" font-weight="650" fill="#334155">真值难度 ND（0.1 步进平滑）</text>`);

    // Top subplot horizontal grid & labels
    for (let y = 1.05; y <= topMax + 1e-6; y += 0.05) {
      const gy = syTop(y).toFixed(1);
      svgParts.push(`<line x1="${ml}" y1="${gy}" x2="${W - mr}" y2="${gy}" stroke="#e2e8f0" stroke-dasharray="3,3" stroke-width="1"/>`);
      svgParts.push(`<text x="${ml - 8}" y="${Number(gy) + 4}" text-anchor="end" font-size="11.5" fill="#475569">${y.toFixed(2)}</text>`);
    }
    svgParts.push(`<text x="${ml - 8}" y="${topY1 + 4}" text-anchor="end" font-size="11.5" fill="#475569">1.00</text>`);
    svgParts.push(`<text x="18" y="${(topY0 + topY1) / 2}" text-anchor="middle" font-size="12" font-weight="650" fill="#334155" transform="rotate(-90 18 ${(topY0 + topY1) / 2})">+1.0 ND 等效倍速 (r)</text>`);
    svgParts.push(`<text x="${ml + 10}" y="${topY0 + 18}" font-size="12" font-weight="700" fill="#0f172a">A. 每提升 +1.0 ND 所需物理加速倍率 r(ND)</text>`);

    // Bottom subplot horizontal grid & labels
    if (isCum) {
      for (let y = 0.6; y <= botMax + 1e-6; y += 0.2) {
        const gy = syBot(y).toFixed(1);
        const isRef = Math.abs(y - 1.0) < 1e-6;
        svgParts.push(`<line x1="${ml}" y1="${gy}" x2="${W - mr}" y2="${gy}" stroke="${isRef ? "#64748b" : "#e2e8f0"}" stroke-dasharray="${isRef ? "5,4" : "3,3"}" stroke-width="${isRef ? 1.3 : 1}"/>`);
        svgParts.push(`<text x="${ml - 8}" y="${Number(gy) + 4}" text-anchor="end" font-size="11.5" fill="#475569">${y.toFixed(1)}×</text>`);
      }
      svgParts.push(`<text x="18" y="${(botY0 + botY1) / 2}" text-anchor="middle" font-size="12" font-weight="650" fill="#334155" transform="rotate(-90 18 ${(botY0 + botY1) / 2})">相对 ND 6 累计倍速 (×)</text>`);
      svgParts.push(`<text x="${ml + 10}" y="${botY0 + 18}" font-size="12" font-weight="700" fill="#0f172a">B. 相对 ND 6.0 累计倍速尺度（ND 6.0 = 1.00×）</text>`);
    } else {
      const step = botMax > 2.4 ? 0.5 : 0.2;
      for (let y = step; y <= botMax + 1e-6; y += step) {
        const gy = syBot(y).toFixed(1);
        svgParts.push(`<line x1="${ml}" y1="${gy}" x2="${W - mr}" y2="${gy}" stroke="#e2e8f0" stroke-dasharray="3,3" stroke-width="1"/>`);
        svgParts.push(`<text x="${ml - 8}" y="${Number(gy) + 4}" text-anchor="end" font-size="11.5" fill="#475569">${y.toFixed(1)}%</text>`);
      }
      svgParts.push(`<text x="${ml - 8}" y="${botY1 + 4}" text-anchor="end" font-size="11.5" fill="#475569">0.0%</text>`);
      svgParts.push(`<text x="18" y="${(botY0 + botY1) / 2}" text-anchor="middle" font-size="12" font-weight="650" fill="#334155" transform="rotate(-90 18 ${(botY0 + botY1) / 2})">每 +0.1 ND 增速 (%)</text>`);
      svgParts.push(`<text x="${ml + 10}" y="${botY0 + 18}" font-size="12" font-weight="700" fill="#0f172a">B. 每提升 +0.1 ND 所需微步增速 (%)</text>`);
    }

    // Top subplot curves: 11 thin members -> IQR band -> Ensemble Median -> Selected Algo
    (ns.members || []).forEach((m, mi) => {
      const dPath = buildPolySegments(ndGrid, m.curve || [], sx, syTop);
      if (dPath) {
        svgParts.push(`<path d="${dPath}" fill="none" stroke="${MEMBER_COLORS[mi % MEMBER_COLORS.length]}" stroke-width="1.2" stroke-opacity="0.46"/>`);
      }
    });
    const topBand = buildBandPath(ndGrid, ns.p25 || [], ns.p75 || [], sx, syTop);
    if (topBand) svgParts.push(`<path d="${topBand}" fill="rgba(100,116,139,0.19)"/>`);
    const topMedPath = buildPolySegments(ndGrid, ns.median || [], sx, syTop);
    if (topMedPath) svgParts.push(`<path d="${topMedPath}" fill="none" stroke="#0f172a" stroke-width="2.7" stroke-linejoin="round"/>`);
    const topSelPath = buildPolySegments(ndGrid, selSpan, sx, syTop);
    if (topSelPath) svgParts.push(`<path d="${topSelPath}" fill="none" stroke="#dc2626" stroke-width="2.6" stroke-linejoin="round"/>`);

    // Bottom subplot curves
    if (isCum) {
      (ns.members || []).forEach((m, mi) => {
        const dPath = buildPolySegments(ndGrid, m.cum6 || [], sx, syBot);
        if (dPath) svgParts.push(`<path d="${dPath}" fill="none" stroke="${MEMBER_COLORS[mi % MEMBER_COLORS.length]}" stroke-width="1.15" stroke-opacity="0.38"/>`);
      });
      const cBand = buildBandPath(ndGrid, ns.cum6_p25 || [], ns.cum6_p75 || [], sx, syBot);
      if (cBand) svgParts.push(`<path d="${cBand}" fill="rgba(37,99,235,0.14)"/>`);
      const cMedPath = buildPolySegments(ndGrid, ns.cum6_med || [], sx, syBot);
      if (cMedPath) svgParts.push(`<path d="${cMedPath}" fill="none" stroke="#0f172a" stroke-width="2.6" stroke-linejoin="round"/>`);
      const cSelPath = buildPolySegments(ndGrid, selCum6, sx, syBot);
      if (cSelPath) svgParts.push(`<path d="${cSelPath}" fill="none" stroke="#dc2626" stroke-width="2.1" stroke-dasharray="6,4" stroke-linejoin="round"/>`);

      // Key integer anchor tags on cum6
      for (const anchorNd of [0, 2, 4, 6, 8, 10, 12, 14, 16, 17]) {
        const idx = ndGrid.findIndex(v => Math.abs(v - anchorNd) < 1e-4);
        const cv = idx >= 0 ? (ns.cum6_med || [])[idx] : null;
        if (cv === null || cv === undefined) continue;
        const cx = sx(anchorNd), cy = syBot(cv);
        const dy = anchorNd <= 4 ? 14 : -9;
        svgParts.push(`<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4" fill="#e11d48" stroke="#ffffff" stroke-width="1.2"/>`);
        svgParts.push(`<text x="${cx.toFixed(1)}" y="${(cy + dy).toFixed(1)}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0f172a">${cv.toFixed(2)}×</text>`);
      }
    } else {
      const gBand = buildBandPath(ndGrid, ns.growth01_p25 || [], ns.growth01_p75 || [], sx, syBot);
      if (gBand) svgParts.push(`<path d="${gBand}" fill="rgba(37,99,235,0.14)"/>`);
      const gMedPath = buildPolySegments(ndGrid, ns.growth01_med || [], sx, syBot);
      if (gMedPath) svgParts.push(`<path d="${gMedPath}" fill="none" stroke="#1e3a8a" stroke-width="2.4" stroke-linejoin="round"/>`);
      const gSelPath = buildPolySegments(ndGrid, selGrowth, sx, syBot);
      if (gSelPath) svgParts.push(`<path d="${gSelPath}" fill="none" stroke="#dc2626" stroke-width="2.1" stroke-dasharray="6,4" stroke-linejoin="round"/>`);
    }

    // Compact legend box top-right of Top Subplot
    const legW = 490, legH = 44;
    const legX = W - mr - legW - 10, legY = topY0 + 8;
    svgParts.push(`<rect x="${legX}" y="${legY}" width="${legW}" height="${legH}" rx="7" fill="rgba(255,255,255,0.94)" stroke="#cbd5e1" stroke-width="1"/>`);
    svgParts.push(`<line x1="${legX + 12}" y1="${legY + 15}" x2="${legX + 32}" y2="${legY + 15}" stroke="#0f172a" stroke-width="2.8"/>`);
    svgParts.push(`<text x="${legX + 38}" y="${legY + 19}" font-size="11.5" font-weight="650" fill="#0f172a">11 算法集成中位</text>`);
    svgParts.push(`<rect x="${legX + 156}" y="${legY + 10}" width="16" height="10" rx="2" fill="rgba(100,116,139,0.28)"/>`);
    svgParts.push(`<text x="${legX + 178}" y="${legY + 19}" font-size="11.5" fill="#475569">IQR (25–75%)</text>`);
    svgParts.push(`<line x1="${legX + 318}" y1="${legY + 15}" x2="${legX + 338}" y2="${legY + 15}" stroke="#94a3b8" stroke-width="1.4" stroke-opacity="0.7"/>`);
    svgParts.push(`<text x="${legX + 344}" y="${legY + 19}" font-size="11.5" fill="#475569">参考成员 (11)</text>`);

    svgParts.push(`<line x1="${legX + 12}" y1="${legY + 33}" x2="${legX + 32}" y2="${legY + 33}" stroke="#dc2626" stroke-width="2.7"/>`);
    svgParts.push(`<text x="${legX + 38}" y="${legY + 37}" font-size="11.5" font-weight="700" fill="#dc2626">当前选中：${esc(selName)}</text>`);
    svgParts.push(`<line x1="${legX + 318}" y1="${legY + 33}" x2="${legX + 338}" y2="${legY + 33}" stroke="#dc2626" stroke-width="2.1" stroke-dasharray="5,3"/>`);
    svgParts.push(`<text x="${legX + 344}" y="${legY + 37}" font-size="11.5" fill="#dc2626">附图虚线同此算法</text>`);

    // Hover crosshair & dots (hidden initially)
    svgParts.push(`<g id="nd-span-cross" style="display:none;pointer-events:none">
      <line id="nd-span-cx-top" x1="0" y1="${topY0}" x2="0" y2="${topY1}" stroke="#64748b" stroke-width="1" stroke-dasharray="3,3"/>
      <line id="nd-span-cx-bot" x1="0" y1="${botY0}" x2="0" y2="${botY1}" stroke="#64748b" stroke-width="1" stroke-dasharray="3,3"/>
      <circle id="nd-dot-tmed" r="4.5" fill="#0f172a" stroke="#ffffff" stroke-width="1.5"/>
      <circle id="nd-dot-tsel" r="4.8" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
      <circle id="nd-dot-bmed" r="4.5" fill="#1e3a8a" stroke="#ffffff" stroke-width="1.5"/>
      <circle id="nd-dot-bsel" r="4.8" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
    </g>`);

    // Invisible interactive hover capture zone
    svgParts.push(`<rect id="nd-span-hover" x="${ml}" y="${topY0}" width="${pw}" height="${botY1 - topY0}" fill="transparent" style="cursor:crosshair"/>`);
    svgParts.push(`</svg>`);

    host.innerHTML = svgParts.join("");

    const badge = document.getElementById("nd-span-badge");
    if (badge) {
      const pick = ndVal => {
        const i = ndGrid.findIndex(v => Math.abs(v - ndVal) < 1e-4);
        const rv = i >= 0 ? (ns.median || [])[i] : null;
        return rv ? rv.toFixed(3) + "×" : "—";
      };
      badge.textContent = `中位：ND0 ${pick(0)} · ND10 ${pick(10)} · ND17 ${pick(17)}`;
    }

    const hoverRect = document.getElementById("nd-span-hover");
    const crossG = document.getElementById("nd-span-cross");
    const cxTop = document.getElementById("nd-span-cx-top");
    const cxBot = document.getElementById("nd-span-cx-bot");
    const dTmed = document.getElementById("nd-dot-tmed");
    const dTsel = document.getElementById("nd-dot-tsel");
    const dBmed = document.getElementById("nd-dot-bmed");
    const dBsel = document.getElementById("nd-dot-bsel");

    if (hoverRect && crossG) {
      hoverRect.addEventListener("mousemove", evt => {
        const svgEl = hoverRect.ownerSVGElement;
        const rect = svgEl.getBoundingClientRect();
        const svgX = ((evt.clientX - rect.left) / rect.width) * W;
        const ndRaw = xMin + ((svgX - ml) / pw) * (xMax - xMin);
        const clamped = Math.max(xMin, Math.min(xMax, ndRaw));
        const idx = Math.max(0, Math.min(ndGrid.length - 1, Math.round((clamped - xMin) / 0.1)));
        const ndVal = ndGrid[idx];
        const px = sx(ndVal).toFixed(1);

        crossG.style.display = "";
        cxTop.setAttribute("x1", px); cxTop.setAttribute("x2", px);
        cxBot.setAttribute("x1", px); cxBot.setAttribute("x2", px);

        const rMed = (ns.median || [])[idx];
        const rP25 = (ns.p25 || [])[idx];
        const rP75 = (ns.p75 || [])[idx];
        const gMed = (ns.growth01_med || [])[idx];
        const cMed = (ns.cum6_med || [])[idx];
        const rSel = selSpan[idx];
        const gSel = selGrowth[idx];
        const cSel = selCum6[idx];

        const placeDot = (dot, val, fn) => {
          if (val !== null && val !== undefined && Number.isFinite(val)) {
            dot.style.display = "";
            dot.setAttribute("cx", px);
            dot.setAttribute("cy", fn(val).toFixed(1));
          } else {
            dot.style.display = "none";
          }
        };
        placeDot(dTmed, rMed, syTop);
        placeDot(dTsel, rSel, syTop);
        placeDot(dBmed, isCum ? cMed : gMed, syBot);
        placeDot(dBsel, isCum ? cSel : gSel, syBot);

        const danLbl = DAN_GREEK[Math.round(ndVal)] && Math.abs(ndVal - Math.round(ndVal)) < 0.05
          ? ` (${DAN_GREEK[Math.round(ndVal)]})`
          : "";
        const fmt = (v, sfx = "") => (v !== null && v !== undefined && Number.isFinite(v)) ? `${v}${sfx}` : "—";
        const ttHtml = `
          <div style="font-weight:750;font-size:13px;margin-bottom:6px;color:#fff">ND ${ndVal.toFixed(1)}${danLbl}</div>
          <div style="font-size:12px;line-height:1.6">
            <div><span style="color:#cbd5e1">11 算法中位：</span><strong>${rMed ? rMed.toFixed(4) + "×" : "—"}</strong> <span style="color:#94a3b8">(IQR ${rP25 ? rP25.toFixed(3) : "—"}–${rP75 ? rP75.toFixed(3) : "—"})</span></div>
            <div style="color:#93c5fd">· +0.1 ND 增速：<strong>${gMed !== null && gMed !== undefined ? "+" + gMed.toFixed(2) + "%" : "—"}</strong> · 相对 ND 6：<strong>${fmt(cMed ? cMed.toFixed(2) : null, "×")}</strong></div>
            <div style="margin-top:4px;color:#fca5a5">${esc(selName)}：<strong>${rSel ? rSel.toFixed(4) + "×" : "域外"}</strong></div>
            <div style="color:#fecaca">· +0.1 ND 增速：<strong>${gSel !== null && gSel !== undefined ? "+" + gSel.toFixed(2) + "%" : "—"}</strong> · 相对 ND 6：<strong>${fmt(cSel ? cSel.toFixed(2) : null, "×")}</strong></div>
          </div>`;
        showSpanTooltip(evt, ttHtml);
      });
      hoverRect.addEventListener("mouseleave", () => {
        crossG.style.display = "none";
        hideSpanTooltip();
      });
    }
  }

  function initHomeUI(data) {
    HOME_STATE.data = data;
    HOME_STATE.selectedId = data.algorithms[0]?.id || "";

    document.querySelectorAll("#home-mode-tabs .toggle-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        HOME_STATE.viewMode = btn.dataset.mode;
        document.querySelectorAll("#home-mode-tabs .toggle-btn").forEach(b => b.classList.toggle("active", b === btn));
        renderHomeTable();
      });
    });

    const barSel = document.getElementById("home-bar-metric");
    if (barSel) {
      barSel.addEventListener("change", () => {
        HOME_STATE.barMetric = barSel.value;
        renderHomeTable();
      });
    }

    const poolSel = document.getElementById("home-pool-filter");
    if (poolSel) {
      poolSel.addEventListener("change", () => {
        HOME_STATE.pool = poolSel.value;
        renderHomeTable();
      });
    }

    const searchEl = document.getElementById("home-search-input");
    if (searchEl) {
      searchEl.addEventListener("input", () => {
        HOME_STATE.search = searchEl.value;
        renderHomeTable();
      });
    }

    const accSel = document.getElementById("algo-select");
    if (accSel) {
      accSel.addEventListener("change", () => {
        HOME_STATE.selectedId = accSel.value;
        renderHomeTable();
        renderNdSpanChart();
      });
    }

    document.querySelectorAll("#nd-span-submode .toggle-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        HOME_STATE.ndSpanSub = btn.dataset.sub || "growth";
        document.querySelectorAll("#nd-span-submode .toggle-btn").forEach(b => b.classList.toggle("active", b === btn));
        renderNdSpanChart();
      });
    });

    window.addEventListener("tab-reset", evt => {
      if (evt.detail?.tab !== "leaderboard") return;
      HOME_STATE.viewMode = "scores";
      HOME_STATE.barMetric = "total";
      HOME_STATE.pool = "all";
      HOME_STATE.search = "";
      HOME_STATE.sortKey = "total";
      HOME_STATE.sortDir = "desc";
      HOME_STATE.ndSpanSub = "growth";
      document.querySelectorAll("#home-mode-tabs .toggle-btn").forEach(b => b.classList.toggle("active", b.dataset.mode === "scores"));
      document.querySelectorAll("#nd-span-submode .toggle-btn").forEach(b => b.classList.toggle("active", b.dataset.sub === "growth"));
      if (barSel) barSel.value = "total";
      if (poolSel) poolSel.value = "all";
      if (searchEl) searchEl.value = "";
      renderHomeTable();
      renderNdSpanChart();
    });

    window.addEventListener("scroll", hideSpanTooltip, { passive: true });
    renderHomeTable();
    renderNdSpanChart();
  }

  window.CAB_HOME = { initHomeUI, renderHomeTable, renderNdSpanChart };
})();
