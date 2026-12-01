/* Kompresör Harita İzleme — istemci
 * - WebSocket canlı veri (başarısız olursa HTTP polling)
 * - Plotly harita + "yılan" kuyruğu
 * - Surge/Choke görsel + WebAudio sesli alarm (susturulabilir)
 * - Eksen ölçek kilidi
 * - Ayarlar çekmecesi (PLC, plot, yoğunluk, alarm, dosyalar, preset, disk)
 */
(() => {
  "use strict";

  const PLOT_IDS = ["plot1", "plot2"];
  const LEVEL_COLOR = { OK: "#22c55e", WARNING: "#f5b301", CRITICAL: "#ef4444", NA: "#6b7280" };
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const S = {
    state: null,          // /api/state
    config: null,         // düzenlenen kopya (ayarlar)
    plots: {},            // pid -> {el, div, geomVersion, tail:[], traceIdx:{}, ready}
    lastLive: null,
    ws: null, wsFails: 0, pollTimer: null,
  };

  // ------------------------------------------------------------ yardımcılar
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* yoksay */ } },
  };
  const fmt = (v, nd = 3) => (v === null || v === undefined || !isFinite(v)) ? "—" :
    (Math.abs(v) >= 1e5 || (Math.abs(v) < 1e-3 && v !== 0) ? Number(v).toExponential(3) : Number(v).toFixed(nd));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const getPath = (obj, path) => path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
  const setPath = (obj, path, val) => {
    const ks = path.split("."); let o = obj;
    ks.slice(0, -1).forEach((k) => { if (o[k] == null || typeof o[k] !== "object") o[k] = {}; o = o[k]; });
    o[ks[ks.length - 1]] = val;
  };
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function toast(msg, err = false) {
    const t = $("#toast");
    t.textContent = msg; t.classList.toggle("err", err); t.hidden = false;
    clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), err ? 6000 : 2500);
  }

  async function api(method, url, body, isForm = false) {
    const opt = { method, headers: {} };
    if (body !== undefined) {
      if (isForm) opt.body = body;
      else { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
    }
    const res = await fetch(url, opt);
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.text();
    if (!res.ok) throw new Error((data && data.detail) || res.statusText || "İstek başarısız");
    return data;
  }

  // ============================================================ SES
  const Sound = {
    ctx: null, muted: store.get("alarmMuted", false), level: "OK", timer: null,
    init() {
      this.renderBtn();
      const unlock = () => { this.ensure(); };
      document.addEventListener("pointerdown", unlock, { passive: true });
      document.addEventListener("keydown", unlock);
      $("#muteBtn").addEventListener("click", () => {
        this.muted = !this.muted; store.set("alarmMuted", this.muted); this.ensure(); this.renderBtn(); this.update(this.level, true);
      });
    },
    ensure() {
      try {
        if (!this.ctx) { const AC = window.AudioContext || window.webkitAudioContext; if (AC) this.ctx = new AC(); }
        if (this.ctx && this.ctx.state === "suspended") this.ctx.resume();
      } catch { /* ses desteklenmiyor */ }
      this.renderBtn();
    },
    renderBtn() {
      const b = $("#muteBtn");
      b.setAttribute("aria-pressed", String(this.muted));
      const needs = !this.muted && (!this.ctx || this.ctx.state !== "running");
      b.classList.toggle("needs-gesture", needs);
      $(".lbl", b).textContent = this.muted ? "Sessiz" : (needs ? "Ses (etkinleştirmek için tıkla)" : "Ses açık");
    },
    beep(freq, dur, when = 0, vol = 0.25) {
      if (!this.ctx || this.ctx.state !== "running") return;
      const t0 = this.ctx.currentTime + when;
      const o = this.ctx.createOscillator(); const g = this.ctx.createGain();
      o.type = "square"; o.frequency.value = freq;
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol, t0 + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(g).connect(this.ctx.destination); o.start(t0); o.stop(t0 + dur + 0.02);
    },
    update(level, force = false) {
      if (level === this.level && !force) return;
      this.level = level;
      clearInterval(this.timer); this.timer = null;
      if (this.muted || (level !== "WARNING" && level !== "CRITICAL")) return;
      const pattern = level === "CRITICAL"
        ? () => { this.beep(1320, 0.12); this.beep(1320, 0.12, 0.18); }
        : () => { this.beep(880, 0.25, 0, 0.18); };
      pattern();
      this.timer = setInterval(pattern, level === "CRITICAL" ? 700 : 1400);
    },
  };

  // ============================================================ PLOT PANELLERİ
  function unitOptions(sel, list, labels = {}) {
    sel.innerHTML = list.map((u) => `<option value="${esc(u)}">${esc(labels[u] || u)}</option>`).join("");
  }
  function flowOptionsHTML(units) {
    return `<optgroup label="Kütlesel">${units.flow_mass.map((u) => `<option>${esc(u)}</option>`).join("")}</optgroup>` +
      `<optgroup label="Hacimsel">${units.flow_vol.map((u) => `<option>${esc(u)}</option>`).join("")}</optgroup>`;
  }

  function buildPanels() {
    const host = $("#plots"); host.innerHTML = "";
    const units = S.state.units;
    PLOT_IDS.forEach((pid) => {
      const node = $("#plotTpl").content.firstElementChild.cloneNode(true);
      node.dataset.plot = pid;
      host.appendChild(node);
      const P = S.plots[pid] = { el: node, div: $(".plot", node), canvas: $(".snake", node), geomVersion: null,
        tail: [], traceIdx: {}, ready: false, geom: null };
      if (window.ResizeObserver) new ResizeObserver(() => drawTail(pid)).observe(P.div);
      $(".x-unit", node).innerHTML = flowOptionsHTML(units);
      unitOptions($(".y-unit", node), units.pressure, units.pressure_labels);
      $(".export-png", node).href = `/api/export/${pid}.png`;

      $(".x-unit", node).addEventListener("change", (e) => patchPlot(pid, { x_unit: e.target.value, axis_lock: { locked: false } }));
      $(".y-unit", node).addEventListener("change", (e) => patchPlot(pid, { y_unit: e.target.value, axis_lock: { locked: false } }));
      $(".map-select", node).addEventListener("change", (e) => patchPlot(pid, { map: e.target.value || null }));
      $(".lock-toggle", node).addEventListener("change", (e) => toggleLock(pid, e.target.checked));
      $(".lock-current", node).addEventListener("click", () => lockCurrentView(pid));
      $(".apply-lock", node).addEventListener("click", () => applyManualLock(pid));
      $(".clear-tail", node).addEventListener("click", () => { P.tail = []; drawTail(pid); });
    });
    syncPanelControls();
  }

  function syncPanelControls() {
    const cfg = S.state.config;
    PLOT_IDS.forEach((pid) => {
      const P = S.plots[pid]; const pc = cfg.plots[pid]; const node = P.el;
      $(".title", node).textContent = pc.title || pid;
      $(".x-unit", node).value = pc.x_unit;
      $(".y-unit", node).value = pc.y_unit;
      const ms = $(".map-select", node);
      ms.innerHTML = `<option value="">— yok —</option>` + S.state.maps.map((m) => `<option>${esc(m.name)}</option>`).join("");
      ms.value = pc.map || "";
      const lock = pc.axis_lock || {};
      $(".lock-toggle", node).checked = !!lock.locked;
      $(".lock-row", node).hidden = !lock.locked;
      $(".x-min", node).value = lock.x_min ?? ""; $(".x-max", node).value = lock.x_max ?? "";
      $(".y-min", node).value = lock.y_min ?? ""; $(".y-max", node).value = lock.y_max ?? "";
      const sum = S.state.map_summaries?.[pid];
      const corr = sum?.x_kind === "mflow_corr";
      $$(".x-unit optgroup", node).forEach((g, i) => { if (i === 1) g.disabled = corr; });
      let mapTxt = sum ? `${sum.name}` : (S.state.map_errors?.[pid] || "harita yok");
      if (sum?.x_label) mapTxt += ` · ${sum.x_label} / ${sum.y_label}`;
      else if (sum) mapTxt += ` · harita: ${sum.flow_unit} / ${sum.y_unit}`;
      if (sum?.design) mapTxt += ` · tasarım: ${designText(sum.design)}`;
      $(".map-name", node).textContent = mapTxt;
      if (P.ready) applyAxisLayout(pid);
    });
  }

  async function patchPlot(pid, patch) {
    try {
      const r = await api("PATCH", `/api/config/plot/${pid}`, patch);
      S.state.config.plots[pid] = r.plot;
      if (patch.x_unit || patch.y_unit || "map" in patch) { S.plots[pid].tail = []; S.plots[pid].geomVersion = null; }
      await refreshState(false);
      syncPanelControls();
    } catch (e) { toast(e.message, true); syncPanelControls(); }
  }

  // ------------------------------------------------------------ eksen kilidi
  function toggleLock(pid, on) {
    const P = S.plots[pid];
    const lock = { ...(S.state.config.plots[pid].axis_lock || {}), locked: on };
    if (on && [lock.x_min, lock.x_max, lock.y_min, lock.y_max].some((v) => v === null || v === undefined)) {
      const r = currentRanges(P);
      if (r) Object.assign(lock, r);
    }
    patchPlot(pid, { axis_lock: lock });
  }
  function currentRanges(P) {
    const fl = P.div._fullLayout; if (!fl || !fl.xaxis) return null;
    const rnd = (v) => Number(Number(v).toPrecision(6));
    return { x_min: rnd(fl.xaxis.range[0]), x_max: rnd(fl.xaxis.range[1]), y_min: rnd(fl.yaxis.range[0]), y_max: rnd(fl.yaxis.range[1]) };
  }
  function lockCurrentView(pid) {
    const r = currentRanges(S.plots[pid]); if (!r) return toast("Grafik henüz çizilmedi", true);
    patchPlot(pid, { axis_lock: { locked: true, ...r } });
  }
  function applyManualLock(pid) {
    const node = S.plots[pid].el; const num = (c) => { const v = $(c, node).value; return v === "" ? null : Number(v); };
    const lock = { locked: true, x_min: num(".x-min"), x_max: num(".x-max"), y_min: num(".y-min"), y_max: num(".y-max") };
    if (lock.x_min !== null && lock.x_max !== null && lock.x_min >= lock.x_max) return toast("X min, X maks'tan küçük olmalı", true);
    if (lock.y_min !== null && lock.y_max !== null && lock.y_min >= lock.y_max) return toast("Y min, Y maks'tan küçük olmalı", true);
    patchPlot(pid, { axis_lock: lock });
  }
  function axisSpec(pid) {
    const lock = S.state.config.plots[pid].axis_lock || {};
    const x = {}, y = {};
    if (lock.locked) {
      if (lock.x_min !== null && lock.x_max !== null) Object.assign(x, { range: [lock.x_min, lock.x_max], autorange: false, fixedrange: true });
      if (lock.y_min !== null && lock.y_max !== null) Object.assign(y, { range: [lock.y_min, lock.y_max], autorange: false, fixedrange: true });
    } else {
      Object.assign(x, { autorange: true, fixedrange: false }); Object.assign(y, { autorange: true, fixedrange: false });
    }
    return { x, y, locked: !!lock.locked };
  }
  function applyAxisLayout(pid) {
    if (!window.Plotly) return;
    const P = S.plots[pid]; const a = axisSpec(pid);
    const upd = {};
    Object.entries(a.x).forEach(([k, v]) => (upd[`xaxis.${k}`] = v));
    Object.entries(a.y).forEach(([k, v]) => (upd[`yaxis.${k}`] = v));
    // kilit değişince uirevision değişir -> Plotly yeni aralığı uygular
    upd.uirevision = `${pid}-${a.locked ? JSON.stringify(a.x.range) + JSON.stringify(a.y.range) : "auto"}-${P.geomVersion}`;
    Plotly.relayout(P.div, upd);
  }

  // ------------------------------------------------------------ geometri çizimi
  async function loadGeometry(pid, version) {
    const P = S.plots[pid];
    if (P.loading) return; P.loading = true;
    try {
      const [geom, hist] = await Promise.all([
        api("GET", `/api/plot/${pid}/geometry`),
        P.tail.length ? Promise.resolve(null) : api("GET", `/api/plot/${pid}/history`),
      ]);
      if (hist) P.tail = hist.points || [];
      P.geom = geom; P.geomVersion = geom.version ?? version;
      drawBase(pid);
    } catch (e) {
      showPlotMsg(pid, `Geometri alınamadı: ${e.message}`);
    } finally { P.loading = false; }
  }

  function showPlotMsg(pid, msg) {
    const m = $(".plot-msg", S.plots[pid].el); m.textContent = msg || ""; m.hidden = !msg;
  }

  function drawBase(pid) {
    const P = S.plots[pid]; const g = P.geom; const pc = S.state.config.plots[pid];
    if (!window.Plotly) { showPlotMsg(pid, "Plotly.js yüklenemedi (/vendor/plotly.min.js)."); return; }
    const m = g.map || {};
    const traces = []; const idx = {};
    const speedColor = css("--speed") || "#7d8aa0";

    if (m.eff_contour && pc.show_eff !== false) {
      traces.push({ type: "contour", x: m.eff_contour.x, y: m.eff_contour.y, z: m.eff_contour.z, showscale: false,
        hoverinfo: "skip", name: "η", ncontours: 10,
        contours: { coloring: "none", showlabels: true, labelfont: { size: 10, color: "#7f8fb0" } },
        line: { color: "rgba(127,143,176,0.55)", width: 1, dash: "dot" } });
    }
    (m.eff_lines || []).forEach((c) => traces.push({ type: "scatter", mode: "lines", x: c.flow, y: c.y, name: c.label,
      line: { color: "rgba(127,143,176,0.8)", width: 1, dash: "dot" }, hoverinfo: "name" }));
    (m.speed_lines || []).forEach((c) => traces.push({ type: "scatter", mode: "lines+text", x: c.flow, y: c.y, name: c.label,
      text: c.flow.map((_, i) => (i === c.flow.length - 1 ? c.label : "")), textposition: "middle right",
      textfont: { size: 10, color: speedColor }, showlegend: false, line: { color: speedColor, width: 1.4 },
      hovertemplate: `${esc(c.label)}<br>%{x:.4g}, %{y:.4g}<extra></extra>` }));
    if (m.surge) traces.push({ type: "scatter", mode: "lines", x: m.surge.flow, y: m.surge.y, name: m.surge.label || "Surge",
      line: { color: "#ef4444", width: 3 } });
    if (m.choke) traces.push({ type: "scatter", mode: "lines", x: m.choke.flow, y: m.choke.y, name: m.choke.label || "Choke",
      line: { color: "#f97316", width: 3, dash: "dash" } });

    P.traceIdx = idx;

    const a = axisSpec(pid);
    const text = css("--text"), grid = css("--grid");
    const layout = {
      paper_bgcolor: css("--panel"), plot_bgcolor: css("--plot-bg"),
      font: { color: text, size: 12 },
      margin: { l: 64, r: 70, t: 10, b: 50 },
      xaxis: { title: { text: g.x_title }, gridcolor: grid, zeroline: false, ...a.x },
      yaxis: { title: { text: g.y_title }, gridcolor: grid, zeroline: false, ...a.y },
      legend: { orientation: "h", y: 1.02, yanchor: "bottom", x: 0, font: { size: 11 } },
      uirevision: `${pid}-${a.locked ? JSON.stringify(a.x.range) + JSON.stringify(a.y.range) : "auto"}-${P.geomVersion}`,
      showlegend: true, hovermode: "closest",
    };
    const config = { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d"],
      toImageButtonOptions: { filename: `${pid}_harita`, scale: 2 } };
    Plotly.react(P.div, traces, layout, config);
    P.ready = true;
    if (!P.hooked && P.div.on) {
      // taban grafik yalnız harita/zoom değişince çizilir; yılan ayrı canvas katmanında
      P.div.on("plotly_afterplot", () => drawTail(pid));
      P.div.on("plotly_relayout", () => drawTail(pid));
      P.hooked = true;
    }
    showPlotMsg(pid, g.map ? "" : (g.error || "Bu plot için harita seçilmedi."));
    drawTail(pid);
  }

  // ------------------------------------------------------------ yılan: canvas katmanı
  // Plotly.restyle her tick'te tüm grafiği (kontur, hız çizgileri, etiketler) yeniden
  // çizdiği için ana thread'i kilitliyordu (açılır listeler geç açılıyordu). Yılan artık
  // grafiğin eksen dönüşümleri kullanılarak ayrı bir <canvas> üzerine çiziliyor.
  function drawTail(pid) {
    const P = S.plots[pid]; if (!P || !P.ready) return;
    if (P.raf) return;
    P.raf = requestAnimationFrame(() => { P.raf = null; drawOverlay(pid); });
  }

  function drawOverlay(pid) {
    const P = S.plots[pid]; const gd = P.div; const cv = P.canvas;
    const fl = gd._fullLayout; if (!cv || !fl || !fl.xaxis || !fl.xaxis.l2p) return;
    const dpr = window.devicePixelRatio || 1;
    const w = gd.clientWidth, h = gd.clientHeight;
    cv.style.left = `${gd.offsetLeft}px`; cv.style.top = `${gd.offsetTop}px`;
    cv.style.width = `${w}px`; cv.style.height = `${h}px`;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    }
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const xa = fl.xaxis, ya = fl.yaxis;
    const X0 = xa._offset, Y0 = ya._offset, W = xa._length, H = ya._length;
    const px = (v) => X0 + xa.l2p(v), py = (v) => Y0 + ya.l2p(v);
    const pts = P.tail.filter((p) => p.x != null && p.y != null && isFinite(p.x) && isFinite(p.y));
    const n = pts.length; if (!n) return;

    ctx.save();
    ctx.beginPath(); ctx.rect(X0, Y0, W, H); ctx.clip();
    ctx.lineWidth = 2; ctx.lineCap = "round";
    for (let i = 1; i < n; i++) {
      const a = 0.06 + 0.6 * (i / (n - 1));
      ctx.strokeStyle = `rgba(56,189,248,${a.toFixed(3)})`;
      ctx.beginPath(); ctx.moveTo(px(pts[i - 1].x), py(pts[i - 1].y)); ctx.lineTo(px(pts[i].x), py(pts[i].y)); ctx.stroke();
    }
    for (let i = 0; i < n - 1; i++) {
      const f = i / Math.max(1, n - 1);
      ctx.globalAlpha = 0.1 + 0.85 * f;
      ctx.fillStyle = LEVEL_COLOR[pts[i].level] || "#38bdf8";
      ctx.beginPath(); ctx.arc(px(pts[i].x), py(pts[i].y), 1.5 + 3 * f, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
    ctx.restore();

    // çalışma noktası (baş)
    const last = pts[n - 1];
    const col = LEVEL_COLOR[last.level] || LEVEL_COLOR.OK;
    let hx = px(last.x), hy = py(last.y);
    const inside = hx >= X0 && hx <= X0 + W && hy >= Y0 && hy <= Y0 + H;
    if (inside) {
      if (last.level === "WARNING" || last.level === "CRITICAL") {
        ctx.strokeStyle = col; ctx.globalAlpha = 0.35; ctx.lineWidth = 6;
        ctx.beginPath(); ctx.arc(hx, hy, 15, 0, Math.PI * 2); ctx.stroke(); ctx.globalAlpha = 1;
      }
      ctx.fillStyle = col; ctx.strokeStyle = "#fff"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(hx, hy, 8, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    } else {
      // görüntü dışında: kenara sabitlenmiş ok + etiket
      const cx = Math.min(Math.max(hx, X0 + 10), X0 + W - 10), cy = Math.min(Math.max(hy, Y0 + 10), Y0 + H - 10);
      const ang = Math.atan2(hy - cy, hx - cx);
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(ang);
      ctx.fillStyle = col; ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(10, 0); ctx.lineTo(-7, -7); ctx.lineTo(-7, 7); ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.restore();
      ctx.font = "11px system-ui, sans-serif"; ctx.fillStyle = css("--text") || "#fff";
      ctx.textAlign = cx > X0 + W / 2 ? "right" : "left";
      ctx.fillText("nokta görüntü dışında", cx + (cx > X0 + W / 2 ? -14 : 14), cy + (cy > Y0 + H / 2 ? -12 : 20));
    }
  }

  // ------------------------------------------------------------ canlı veri
  function onLive(msg) {
    if (!msg || msg.type !== "live" || !S.state) return;
    S.lastLive = msg;
    renderPlc(msg.plc);
    let worst = { level: "OK", text: "" };
    const rank = { NA: -1, OK: 0, WARNING: 1, CRITICAL: 2 };

    PLOT_IDS.forEach((pid) => {
      const d = msg.plots?.[pid]; const P = S.plots[pid]; if (!d || !P) return;
      if (P.geomVersion !== d.geom_version && !P.loading) loadGeometry(pid, d.geom_version);

      const node = P.el; const al = d.alarm || { level: "NA" };
      node.dataset.level = al.level;
      const setMargin = (cls, m) => {
        const el = $(`.margin.${cls}`, node); el.dataset.level = m?.level || "NA";
        $(".v", el).textContent = m?.margin_pct === null || m?.margin_pct === undefined ? "—" : `%${m.margin_pct.toFixed(1)}`;
      };
      setMargin("surge", al.surge); setMargin("choke", al.choke);
      const ban = $(".alarm-banner", node);
      if (al.level === "WARNING" || al.level === "CRITICAL") {
        ban.hidden = false; ban.className = `alarm-banner ${al.level.toLowerCase()}`; ban.textContent = al.message;
        if (rank[al.level] > rank[worst.level]) worst = { level: al.level, text: `${d.title}: ${al.message}` };
      } else ban.hidden = true;

      const bar = (pa, nd = 4) => (pa != null ? `${fmt(pa / 1e5, nd)} bar` : "—");
      const setTxt = (cls, v) => { const e = $(cls, node); if (e) e.textContent = v; };
      setTxt(".r-flow", d.flow_raw != null ? `${fmt(d.flow_raw)} ${d.flow_raw_unit || ""}` : "—");
      setTxt(".r-mcorr", d.m_corr != null ? `${fmt(d.m_corr, 4)} kg/s` : "—");
      setTxt(".r-pin", bar(d.p_in_pa));
      setTxt(".r-pout", bar(d.p_out_pa));
      setTxt(".r-pint", bar(d.p_in_t_pa));
      setTxt(".r-poutt", bar(d.p_out_t_pa));
      setTxt(".r-prtt", fmt(d.pr_tt, 4));
      setTxt(".r-prts", fmt(d.pr_ts, 4));
      setTxt(".r-mach", d.mach_in != null ? `${fmt(d.mach_in, 3)} / ${fmt(d.mach_out, 3)}` : "—");
      const tu = d.temperature_unit || "°C";
      setTxt(".r-temp", d.temperature != null ? `${fmt(d.temperature, 1)} ${tu}` : "—");
      $$(".thermo-only", node).forEach((e) => (e.hidden = !d.thermo_enabled));
      const srcLbl = { plc: "PLC", manual: "manuel", lut: "LUT", ideal: "ideal gaz", fallback: "yedek" }[d.rho_source] || "";
      $(".r-rho", node).innerHTML = d.rho_display != null
        ? `${fmt(d.rho_display, 4)} ${esc(d.rho_display_unit)}<span class="src ${d.rho_source === "fallback" ? "fallback" : ""}">${srcLbl}</span>` : "—";
      const pc = S.state.config.plots[pid];
      setTxt(".r-point", d.x != null ? `${fmt(d.x, 4)} ${pc.x_unit}  ·  ${fmt(d.y, 4)} ${pc.y_unit}` : "—");
      const warn = $(".panel-warn", node); warn.hidden = !d.warning; warn.textContent = d.warning || "";
      const err = $(".panel-error", node); err.hidden = !d.error; err.textContent = d.error || "";

      if (d.x != null && d.y != null && msg.plc?.connected) {
        const tl = pc.tail_length || 150;
        P.tail.push({ t: msg.t, x: d.x, y: d.y, level: al.level });
        if (P.tail.length > tl) P.tail.splice(0, P.tail.length - tl);
        drawTail(pid);
      }
    });

    const gb = $("#globalBanner");
    if (worst.level === "WARNING" || worst.level === "CRITICAL") {
      gb.className = `global-banner ${worst.level.toLowerCase()}`; gb.textContent = worst.text;
      document.title = `⚠ ${worst.text}`;
    } else { gb.className = "global-banner"; gb.textContent = ""; document.title = "Kompresör Harita İzleme"; }
    Sound.update(worst.level);
    if (!$("#settings").hidden) renderChannelLive(msg.values || {});
  }

  function renderPlc(plc) {
    const el = $("#plcStatus"); if (!plc) return;
    el.className = "pill " + (plc.connected ? (plc.source === "simulation" ? "pill-warn" : "pill-ok") : "pill-err");
    let txt;
    if (!plc.connected) txt = "PLC bağlantı yok";
    else if (plc.source === "simulation") txt = "SİMÜLASYON";
    else if (plc.mode === "notification") {
      txt = `PLC · abonelik ${plc.notifications ?? 0} kanal` + (plc.updates_per_s != null ? ` · ${plc.updates_per_s}/s` : "");
      if (plc.plc_state && plc.plc_state !== "RUN") { txt += ` · ${plc.plc_state}`; el.className = "pill pill-warn"; }
    } else txt = `PLC · polling · ${plc.latency_ms ?? "?"} ms`;
    const nErr = Object.keys(plc.channel_errors || {}).length;
    if (nErr) { txt += ` · ${nErr} sembol hatalı`; el.className = "pill pill-warn"; }
    $(".txt", el).textContent = txt;
    el.title = plc.error || Object.entries(plc.channel_errors || {}).map(([k, v]) => `${k}: ${v}`).join("\n") || "";
    S.channelErrors = plc.channel_errors || {};
  }
  function setLink(ok, txt) {
    const el = $("#linkStatus"); el.className = "pill " + (ok ? "pill-ok" : "pill-err"); $(".txt", el).textContent = txt;
  }

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    let ws;
    try { ws = new WebSocket(`${proto}://${location.host}/ws`); } catch { return startPolling(); }
    S.ws = ws;
    ws.onopen = () => { S.wsFails = 0; stopPolling(); setLink(true, "Canlı (WS)"); };
    ws.onmessage = (ev) => { try { onLive(JSON.parse(ev.data)); } catch (e) { console.error(e); } };
    ws.onclose = () => {
      S.ws = null; S.wsFails++;
      if (S.wsFails >= 3) startPolling();
      else setLink(false, "Yeniden bağlanıyor");
      setTimeout(connectWS, S.wsFails >= 3 ? 30000 : 1500);
    };
    ws.onerror = () => { try { ws.close(); } catch { /* */ } };
  }
  function startPolling() {
    if (S.pollTimer) return;
    setLink(true, "Canlı (HTTP)");
    const hz = S.state?.config?.ui?.refresh_hz || 5;
    S.pollTimer = setInterval(async () => {
      try { onLive(await api("GET", "/api/live")); setLink(true, "Canlı (HTTP)"); }
      catch { setLink(false, "Sunucu yok"); }
    }, 1000 / Math.min(hz, 5));
  }
  function stopPolling() { clearInterval(S.pollTimer); S.pollTimer = null; }
  setInterval(() => { if (S.ws && S.ws.readyState === 1) S.ws.send("ping"); }, 20000);

  // ============================================================ AYARLAR
  async function refreshState(rebuildForms = true) {
    S.state = await api("GET", "/api/state");
    if (rebuildForms) S.config = structuredClone(S.state.config);
    return S.state;
  }

  function openSettings() {
    S.config = structuredClone(S.state.config);
    S.fileSig = JSON.stringify([S.state.maps.map((m) => m.name), S.state.luts.map((m) => m.name)]);
    renderSettings();
    $("#settings").hidden = false;
    refreshFiles();
  }
  function closeSettings() { $("#settings").hidden = true; }

  function renderSettings() {
    const cfg = S.config; const units = S.state.units;
    $$("#settings [data-units='density']").forEach((s) => unitOptions(s, units.density));
    bindInputs($("#tab-plc"), cfg); bindInputs($("#tab-system"), cfg);
    renderChannels();
    PLOT_IDS.forEach((pid) => renderPlotSettings(pid));
    $("#saveMsg").textContent = "";
  }

  function bindInputs(root, cfg) {
    $$("[data-k]", root).forEach((inp) => {
      const k = inp.dataset.k; const v = getPath(cfg, k);
      if (inp.type === "checkbox") inp.checked = !!v; else inp.value = v ?? "";
      inp.onchange = () => {
        let val = inp.type === "checkbox" ? inp.checked : inp.value;
        if (inp.type === "number") val = inp.value === "" ? null : Number(inp.value);
        setPath(cfg, k, val); markDirty();
      };
    });
  }
  function markDirty() { $("#saveMsg").textContent = "Kaydedilmemiş değişiklikler var"; }

  const PLC_TYPES = ["LREAL", "REAL", "DINT", "INT", "UDINT", "UINT", "WORD", "DWORD", "SINT", "USINT", "BYTE", "BOOL"];
  function renderChannels() {
    const tb = $("table.channels tbody"); const ch = S.config.plc.channels; const units = S.state.units;
    const allUnits = [...units.flow_mass, ...units.flow_vol, ...units.pressure.filter((u) => !["PR", "head"].includes(u)), ...units.density, "°C"];
    tb.innerHTML = Object.entries(ch).map(([name, c]) => `
      <tr data-name="${esc(name)}">
        <td><input class="c-name" value="${esc(name)}"></td>
        <td><input class="c-symbol" value="${esc(c.symbol)}"></td>
        <td><select class="c-type">${PLC_TYPES.map((t) => `<option ${t === c.plc_type ? "selected" : ""}>${t}</option>`).join("")}</select></td>
        <td><select class="c-unit">${allUnits.map((u) => `<option ${u === c.unit ? "selected" : ""}>${esc(u)}</option>`).join("")}</select></td>
        <td><input class="c-scale" type="number" step="any" value="${c.scale ?? 1}"></td>
        <td><input class="c-offset" type="number" step="any" value="${c.offset ?? 0}"></td>
        <td class="live" data-live="${esc(name)}">—</td>
        <td><button class="btn btn-sm btn-ghost btn-danger c-del" title="Sil">✕</button></td>
      </tr>`).join("");
    $$("tr", tb).forEach((tr) => {
      tr.addEventListener("change", () => { readChannels(); markDirty(); });
      $(".c-del", tr).addEventListener("click", () => { tr.remove(); readChannels(); markDirty(); PLOT_IDS.forEach(renderPlotSettings); });
    });
  }
  function readChannels() {
    const out = {};
    $$("table.channels tbody tr").forEach((tr) => {
      const name = $(".c-name", tr).value.trim(); if (!name) return;
      out[name] = { symbol: $(".c-symbol", tr).value.trim(), plc_type: $(".c-type", tr).value, unit: $(".c-unit", tr).value,
        scale: Number($(".c-scale", tr).value || 1), offset: Number($(".c-offset", tr).value || 0) };
    });
    S.config.plc.channels = out;
  }
  function renderChannelLive(values) {
    const errs = S.channelErrors || {};
    $$("td[data-live]").forEach((td) => {
      const k = td.dataset.live; const e = errs[k];
      const txt = e ? "HATA" : fmt(values[k], 4);
      if (td.textContent !== txt) td.textContent = txt;   // gereksiz DOM yazımı yok
      td.title = e || ""; td.classList.toggle("err", !!e);
    });
  }
  $("#addChannel").addEventListener("click", () => {
    readChannels(); let i = 1; while (S.config.plc.channels[`kanal${i}`]) i++;
    S.config.plc.channels[`kanal${i}`] = { symbol: "MAIN.", plc_type: "LREAL", unit: "bar", scale: 1, offset: 0 };
    renderChannels(); PLOT_IDS.forEach(renderPlotSettings); markDirty();
  });

  const TYPE_OPTS = `<option value="static">Statik</option><option value="total">Total</option>`;

  function designText(d) {
    if (!d) return "";
    const parts = [];
    if (d.p_t_in_pa) parts.push(`Pt ${fmt(d.p_t_in_pa / 1e5, 3)} bar`);
    if (d.t_t_in_k) parts.push(`Tt ${fmt(d.t_t_in_k - 273.15, 1)} °C`);
    if (d.rho_in) parts.push(`ρt ${fmt(d.rho_in, 3)} kg/m³`);
    if (d.r_gas) parts.push(`R ${fmt(d.r_gas, 1)}`);
    return parts.join(" · ");
  }

  function renderPlotSettings(pid) {
    const root = $(`#tab-${pid}`); const pc = S.config.plots[pid]; const units = S.state.units;
    const chNames = Object.keys(S.config.plc.channels);
    const chSel = (role, optional) => `<select data-k="plots.${pid}.signals.${role}">${optional ? '<option value="">— yok —</option>' : ""}${chNames.map((n) => `<option>${esc(n)}</option>`).join("")}</select>`;
    const maps = S.state.maps.map((m) => `<option>${esc(m.name)}</option>`).join("");
    const luts = S.state.luts.map((m) => `<option>${esc(m.name)}</option>`).join("");
    const info = S.state.map_summaries?.[pid];
    const sameMap = info && pc.map === S.state.config.plots[pid].map;
    const opt = sameMap ? info.options : null;
    const qSel = (key, list, allowNone) => `<select data-k="plots.${pid}.map_view.${key}">${allowNone ? '<option value="">— yok —</option>' : ""}` +
      list.map((q) => `<option value="${esc(q)}">${esc(q)} [${esc(opt.units[q])}]</option>`).join("") + "</select>";
    const viewHTML = opt ? `
      <h3>Harita görünümü (tablo formatı)</h3>
      <p class="hint">${esc(info.points)} nokta · ${esc(info.speed_lines ?? "?")} hız çizgisi${info.extra_points ? ` · RPM'i her noktada değişen ${esc(info.extra_points)} noktalık ayrı seri kesikli çizilir (surge/choke hesabına katılmaz)` : ""}.
        Surge = her hız çizgisinin en düşük debili ucu, Choke = en yüksek debili ucu.</p>
      <div class="grid2">
        <label>X ekseni ${qSel("x", opt.x)}</label>
        <label>Y ekseni ${qSel("y", opt.y)}</label>
        <label>Hız çizgisi grubu ${qSel("group", opt.group)}</label>
        <label>Kontur ${qSel("contour", opt.contour, true)}</label>
      </div>
      ${info.design ? `<p class="hint">Haritadan çıkarılan tasarım giriş koşulları: <b>${esc(designText(info.design))}</b>
        (düzeltilmiş devir/debi oranlarından, T<sub>ref</sub>=288.15 K, P<sub>ref</sub>=101325 Pa varsayımıyla).</p>` : ""}`
      : (pc.map && !sameMap ? `<p class="hint">Harita değişti: görünüm seçenekleri için önce <b>Uygula &amp; Kaydet</b>.</p>` : "");
    root.innerHTML = `
      <div class="grid2">
        <label>Başlık <input data-k="plots.${pid}.title"></label>
        <label class="check"><input type="checkbox" data-k="plots.${pid}.show_eff"> Konturları göster</label>
        <label>Harita (.txt) <select data-k="plots.${pid}.map"><option value="">— yok —</option>${maps}</select></label>
        <label>Yılan kuyruk uzunluğu [nokta] <input type="number" data-k="plots.${pid}.tail_length"></label>
        <label>X birimi <select data-k="plots.${pid}.x_unit">${flowOptionsHTML(units)}</select></label>
        <label>Y birimi <select data-k="plots.${pid}.y_unit">${units.pressure.map((u) => `<option value="${u}">${esc(units.pressure_labels[u])}</option>`).join("")}</select></label>
      </div>
      ${viewHTML}
      <h3>Sinyal eşleme</h3>
      <div class="grid2">
        <label>Debi ${chSel("flow")}</label>
        <label>Çıkış basıncı ${chSel("p_out")}</label>
        <label>Giriş basıncı ${chSel("p_in", true)}</label>
        <label>Giriş sıcaklığı ${chSel("temperature", true)}</label>
        <label>Çıkış sıcaklığı ${chSel("temperature_out", true)}</label>
        <label>Yoğunluk sensörü ${chSel("density", true)}</label>
      </div>
      <h3>Statik → Total dönüşümü</h3>
      <p class="hint">Ölçüm noktasındaki boru iç çapı ve kütlesel debiden hız ve Mach sayısı hesaplanır:
        Pt = Ps·(1+(γ−1)/2·M²)^(γ/(γ−1)). Harita PR TT ve PR TS eksenleri bu total/statik değerlerden çizilir.
        Çıkış sıcaklığı sinyali yoksa çıkış yoğunluğu tahmini verimle hesaplanır.</p>
      <div class="grid2">
        <label class="check"><input type="checkbox" data-k="plots.${pid}.thermo.enabled"> Dönüşüm açık</label>
        <label>Giriş basıncı ölçümü <select data-k="plots.${pid}.thermo.p_in_type">${TYPE_OPTS}</select></label>
        <label>Çıkış basıncı ölçümü <select data-k="plots.${pid}.thermo.p_out_type">${TYPE_OPTS}</select></label>
        <label>Giriş sıcaklığı ölçümü <select data-k="plots.${pid}.thermo.t_in_type">${TYPE_OPTS}</select></label>
        <label>Çıkış sıcaklığı ölçümü <select data-k="plots.${pid}.thermo.t_out_type">${TYPE_OPTS}</select></label>
        <label>Giriş ölçüm noktası iç çapı [mm] <input type="number" step="any" data-k="plots.${pid}.thermo.d_in_mm"></label>
        <label>Çıkış ölçüm noktası iç çapı [mm] <input type="number" step="any" data-k="plots.${pid}.thermo.d_out_mm"></label>
        <label>γ (cp/cv) <input type="number" step="any" data-k="plots.${pid}.thermo.gamma"></label>
        <label>R gaz sabiti [J/kg·K] <input type="number" step="any" data-k="plots.${pid}.thermo.r_gas"></label>
        <label>Tahmini verim (çıkış T yoksa) <input type="number" step="any" data-k="plots.${pid}.thermo.eta_est"></label>
        <label>Referans sıcaklık T_ref [K] <input type="number" step="any" data-k="plots.${pid}.thermo.t_ref_k"></label>
        <label>Referans basınç P_ref [Pa] <input type="number" step="any" data-k="plots.${pid}.thermo.p_ref_pa"></label>
        <label>Blok (.txt) haritalarda Y tabanı <select data-k="plots.${pid}.thermo.legacy_basis"><option value="total">Total</option><option value="static">Statik</option></select></label>
      </div>
      <h3>Yoğunluk (ρ) motoru</h3>
      <div class="density-mode">
        <label><input type="radio" name="dm-${pid}" value="ideal"> İdeal gaz (P/RT)</label>
        <label><input type="radio" name="dm-${pid}" value="plc"> PLC sensörü</label>
        <label><input type="radio" name="dm-${pid}" value="manual"> Manuel</label>
        <label><input type="radio" name="dm-${pid}" value="lut"> LUT (.csv)</label>
      </div>
      <div class="grid2">
        <label class="dm dm-manual">Manuel değer <input type="number" step="any" data-k="plots.${pid}.density.manual_value"></label>
        <label class="dm dm-manual dm-lut">Birim (manuel / LUT ρ sütunu) <select data-k="plots.${pid}.density.unit">${units.density.map((u) => `<option>${esc(u)}</option>`).join("")}</select></label>
        <label class="dm dm-lut">LUT dosyası <select data-k="plots.${pid}.density.lut_file"><option value="">— seç —</option>${luts}</select></label>
        <label class="dm dm-lut">LUT basınç sütunu birimi <select data-k="plots.${pid}.density.lut_pressure_unit">${["Pa", "kPa", "bar", "mbar"].map((u) => `<option>${u}</option>`).join("")}</select></label>
        <label>Yedek değer [kg/m³] <input type="number" step="any" data-k="plots.${pid}.density.fallback_value"></label>
      </div>
      <p class="hint dm dm-ideal">İdeal gaz: ρ = P<sub>giriş</sub> / (R·T<sub>giriş</sub>). R, yukarıdaki dönüşüm bölümündeki gaz sabitidir. Giriş basıncı ve sıcaklığı sinyali gerekir.</p>
      <p class="hint dm dm-plc">PLC modunda "Yoğunluk sensörü" sinyali kullanılır; birim kanal tanımından alınır.</p>
      <p class="hint dm dm-lut">LUT: T (ve varsa P) sütunları ile ρ interpolasyonu. P olarak giriş basıncı kullanılır.</p>
      <h3>Surge / Choke alarmı</h3>
      <div class="grid2">
        <label class="check"><input type="checkbox" data-k="plots.${pid}.alarm.enabled"> Alarm etkin</label>
        <label>Surge toleransı [%] <input type="number" step="any" data-k="plots.${pid}.alarm.surge_tolerance"></label>
        <label>Choke toleransı [%] <input type="number" step="any" data-k="plots.${pid}.alarm.choke_tolerance"></label>
        <label>Histerezis [%] <input type="number" step="any" data-k="plots.${pid}.alarm.hysteresis"></label>
      </div>`;
    if (opt) {   // görünüm seçimleri: kayıtlı değer yoksa sunucunun çözümlediği varsayılanı göster
      ["x", "y", "group", "contour"].forEach((k) => {
        const cur = pc.map_view?.[k] ?? info.view?.[k] ?? "";
        setPath(S.config, `plots.${pid}.map_view.${k}`, cur === "" ? null : cur);
      });
    }
    bindInputs(root, S.config);
    $$(`select[data-k^="plots.${pid}.signals."],[data-k="plots.${pid}.density.lut_file"],[data-k="plots.${pid}.map"],[data-k="plots.${pid}.map_view.contour"]`, root)
      .forEach((s) => { const k = s.dataset.k; const old = s.onchange; s.onchange = () => { old(); if (s.value === "") setPath(S.config, k, null); }; });
    const radios = $$(`input[name="dm-${pid}"]`, root);
    const showMode = (m) => $$(".dm", root).forEach((el) => (el.hidden = !el.classList.contains(`dm-${m}`)));
    radios.forEach((r) => {
      r.checked = r.value === pc.density.mode;
      r.addEventListener("change", () => { setPath(S.config, `plots.${pid}.density.mode`, r.value); showMode(r.value); markDirty(); });
    });
    showMode(pc.density.mode);
  }

  async function saveConfig() {
    readChannels();
    try {
      const r = await api("PUT", "/api/config", S.config);
      S.state.config = r.config; S.config = structuredClone(r.config);
      PLOT_IDS.forEach((pid) => { S.plots[pid].geomVersion = null; S.plots[pid].tail = []; });
      await refreshState(false); syncPanelControls();
      $("#saveMsg").textContent = "Kaydedildi ✓"; toast("Yapılandırma uygulandı");
    } catch (e) { $("#saveMsg").textContent = ""; toast(`Kaydedilemedi: ${e.message}`, true); }
  }

  // ------------------------------------------------------------ dosyalar & preset
  const kb = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${(b / 1024).toFixed(1)} kB`);
  const when = (t) => new Date(t * 1000).toLocaleString("tr-TR");

  async function refreshFiles() {
    try {
      await refreshState(false);
      $("#mapList").innerHTML = S.state.maps.map((f) => `<li><span>${esc(f.name)} <span class="meta">${kb(f.size)} · ${when(f.modified)}</span></span>
        <span class="actions"><a class="btn btn-sm btn-ghost" href="/api/maps/${encodeURIComponent(f.name)}" target="_blank">Görüntüle</a>
        <button class="btn btn-sm btn-ghost btn-danger" data-del="maps" data-name="${esc(f.name)}">Sil</button></span></li>`).join("") || "<li class='muted'>Harita yok</li>";
      $("#lutList").innerHTML = S.state.luts.map((f) => `<li><span>${esc(f.name)} <span class="meta">${kb(f.size)}</span></span>
        <span class="actions"><button class="btn btn-sm btn-ghost btn-danger" data-del="luts" data-name="${esc(f.name)}">Sil</button></span></li>`).join("") || "<li class='muted'>LUT yok</li>";
      $("#presetList").innerHTML = S.state.presets.map((f) => `<li><span>${esc(f.name.replace(/\.json$/, ""))} <span class="meta">${when(f.modified)}</span></span>
        <span class="actions"><button class="btn btn-sm" data-load="${esc(f.name)}">Yükle</button>
        <button class="btn btn-sm btn-ghost btn-danger" data-del="presets" data-name="${esc(f.name)}">Sil</button></span></li>`).join("") || "<li class='muted'>Preset yok</li>";
      const ai = S.state.app || {};
      $("#appInfo").textContent = ai.version ? `Sürüm ${ai.version} · Veri klasörü: ${ai.data_dir}` : "";
      const rec = await api("GET", "/api/records");
      const u = rec.retention;
      $("#diskUsage").textContent = `Kayıt + log: ${u.total_mb} MB / ${u.max_total_mb} MB · ${u.files} dosya · saklama ${u.max_age_days} gün` +
        (u.last_run?.t ? ` · son temizlik ${when(u.last_run.t)} (${u.last_run.deleted_by_age + u.last_run.deleted_by_size} dosya silindi)` : "");
      $("#recordList").innerHTML = rec.records.slice(0, 50).map((f) => `<li><span>${esc(f.name)} <span class="meta">${kb(f.size)}</span></span>
        <a class="btn btn-sm btn-ghost" href="/api/records/${encodeURIComponent(f.name)}">İndir</a></li>`).join("") || "<li class='muted'>Kayıt yok</li>";
      const ev = await api("GET", "/api/alarms/events");
      $("#eventList").innerHTML = ev.events.slice(0, 30).map((e) => `<li><span>${when(e.t)} · ${esc(e.plot)} · <b style="color:${LEVEL_COLOR[e.level]}">${esc(e.type.toUpperCase())} ${esc(e.level)}</b></span>
        <span class="meta">marj %${e.margin ?? "—"}</span></li>`).join("") || "<li class='muted'>Olay yok</li>";
      const sig = JSON.stringify([S.state.maps.map((m) => m.name), S.state.luts.map((m) => m.name)]);
      if (!$("#settings").hidden && sig !== S.fileSig) { S.fileSig = sig; readChannels(); PLOT_IDS.forEach(renderPlotSettings); }
    } catch (e) { toast(e.message, true); }
  }

  document.addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) {
      if (!confirm(`${del.dataset.name} silinsin mi?`)) return;
      try { await api("DELETE", `/api/${del.dataset.del}/${encodeURIComponent(del.dataset.name)}`); toast("Silindi"); refreshFiles(); }
      catch (err) { toast(err.message, true); }
      return;
    }
    const load = e.target.closest("[data-load]");
    if (load) {
      try {
        const r = await api("POST", `/api/presets/${encodeURIComponent(load.dataset.load)}/load`);
        S.state.config = r.config; S.config = structuredClone(r.config);
        PLOT_IDS.forEach((pid) => { S.plots[pid].geomVersion = null; S.plots[pid].tail = []; });
        await refreshState(false); renderSettings(); syncPanelControls(); toast("Preset yüklendi");
      } catch (err) { toast(err.message, true); }
    }
  });

  $$("form.upload").forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(f);
    try {
      const r = await api("POST", `/api/${f.dataset.kind}`, fd, true);
      toast(`${r.name} yüklendi` + (r.summary ? ` · ${r.summary.speed_lines} hız çizgisi` : r.dim ? ` · ${r.dim}-D, ${r.rows} satır` : ""));
      f.reset(); await refreshFiles(); syncPanelControls();
      PLOT_IDS.forEach((pid) => (S.plots[pid].geomVersion = null));
    } catch (err) { toast(`Yüklenemedi: ${err.message}`, true); }
  }));

  $("#presetForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = new FormData(e.target).get("name");
    try { await api("POST", "/api/presets", { name }); toast("Preset kaydedildi"); e.target.reset(); refreshFiles(); }
    catch (err) { toast(err.message, true); }
  });
  $("#runRetention").addEventListener("click", async () => {
    try { const r = await api("POST", "/api/retention/run"); toast(`Temizlik: ${r.result.freed_mb} MB boşaltıldı`); refreshFiles(); }
    catch (err) { toast(err.message, true); }
  });

  // sekmeler & çekmece
  $$(".tabs button").forEach((b) => b.addEventListener("click", () => {
    $$(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === b.dataset.tab));
  }));
  $("#settingsBtn").addEventListener("click", openSettings);
  $$("[data-close]").forEach((b) => b.addEventListener("click", closeSettings));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#settings").hidden) closeSettings(); });
  $("#saveConfig").addEventListener("click", saveConfig);

  // ============================================================ BAŞLAT
  async function boot() {
    Sound.init();
    try { await refreshState(); }
    catch (e) { setLink(false, "Sunucu yok"); toast(`Sunucuya ulaşılamadı: ${e.message}`, true); setTimeout(boot, 3000); return; }
    buildPanels();
    if (!window.Plotly) PLOT_IDS.forEach((pid) => showPlotMsg(pid, "Plotly.js yüklenemedi (/vendor/plotly.min.js)."));
    if ("WebSocket" in window) connectWS(); else startPolling();
    // WS ilk saniyelerde mesaj getirmezse polling ile başla
    setTimeout(() => { if (!S.lastLive) startPolling(); }, 4000);
  }
  boot();
})();
