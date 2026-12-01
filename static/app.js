/* Officer dashboard. Vanilla JS, no third-party code (strict CSP: 'self').
 * All server data is written with textContent / DOM APIs, never innerHTML. */
"use strict";

(() => {
  const I18N = {
    en: {
      skip: "Skip to main content", title: "Grievance Root-Cause Intelligence",
      subtitle: "CM Helpline 181 · Repeat-complaint prevention for department officers",
      shadowTitle: "Shadow mode.", shadowText: "Recommendations are shown for review only and are not routed automatically. No automated action is ever taken against complainants or officers.",
      navOverview: "Overview", navClusters: "Root-cause clusters", navAlerts: "Emerging alerts", navMap: "Map",
      navInterventions: "Interventions", navCheck: "Check a complaint", navQuality: "Model quality & audit",
      department: "Department", district: "District", all: "All", any: "Any", asOf: "Data as of",
      trendCaption: "Weekly complaints (bars) and repeat-complaint rate (line)",
      clustersHint: "Ranked by an explainable priority score built from repeat rate, closures without a lasting fix, reopenings, service-standard breaches, low satisfaction and volume. Select a cluster to review it.",
      score: "Score", location: "Location", rootCause: "Likely root cause", complaints: "Complaints", repeatRate: "Repeat rate",
      topDriver: "Top driver", actions: "Actions", review: "Review", alertsHint: "Weeks where a local issue is far above its own recent baseline.",
      mapHint: "Block-level aggregates only (no individual locations). Circle size = complaints; colour = repeat rate; ring = active alert.",
      mapTable: "Blocks by repeat rate", interventionsHint: "Preventive actions and their effect: weekly complaints and repeat rate in the 4 weeks before vs after the start date.",
      action: "Action", owner: "Owner (role)", due: "Due", start: "Start", impact: "Before → after (per week)", status: "Status",
      complaintText: "Complaint text (Hindi or English)", complaintHelp: "Personal details (phone, Aadhaar, names, e-mail) are redacted before analysis.",
      analyse: "Analyse", f1Caption: "Classification quality on labelled history", category: "Category", support: "Support",
      auditCaption: "Audit log (hash-chained)", event: "Event", subject: "Subject", source: "Source", close: "Close",
      explainTitle: "Explainable summary", generate: "Generate summary", reviewTitle: "Officer review of root cause",
      decision: "Decision", accept: "Accept", reject: "Reject / correct", needsData: "Needs more data", correctTo: "Correct root cause to",
      yourRole: "Your role", note: "Note", submitReview: "Submit review", planTitle: "Plan a preventive intervention",
      createIntervention: "Create intervention", dataNote: "Demo uses synthetic, de-identified data. Request current CM Helpline baseline figures from the department before the pilot.",
      kTotal: "Complaints", kRepeat: "Repeat-complaint rate", kNoFix: "Closed, then repeated", kReopen: "Reopen rate",
      kSla: "Beyond service standard", kAlerts: "Active alerts", kDetect: "Median days to detect", kF1: "Classification macro-F1",
      kAccept: "Root-cause acceptance", kClosure: "Action closure rate", none: "None yet",
      noAlerts: "No active alerts for this selection.", noInterventions: "No interventions yet. Open a cluster to plan one.",
      noClusters: "No clusters for this selection.", loading: "Loading…", loaded: "Dashboard updated.",
      evidence: "Evidence", recommended: "Recommended preventive action", caveats: "Caveats", drivers: "Why this score",
      samples: "Recent complaints (redacted)", weekly: "Weekly complaints in this cluster", repeatOf: "repeat",
      detected: "Detected", daysToDetect: "days after first complaint", openCluster: "Open cluster",
      predicted: "Predicted category", confidence: "Confidence", matched: "Matched terms", likelyRepeat: "Possible repeat of",
      noRepeat: "No similar earlier complaint found.", redacted: "Redacted text", saved: "Saved.",
      summarySource: "Source", markDone: "Mark done", markInProgress: "Start", sla: "Service standard", days: "days",
      complainants: "distinct complainants", fallbackNote: "",
      factor_repeat_rate: "Repeat complaints", factor_closure_without_fix_rate: "Closed without lasting fix",
      factor_reopen_rate: "Reopened after closure", factor_sla_breach_rate: "Service-standard breaches",
      factor_low_satisfaction_rate: "Low citizen satisfaction", factor_volume: "Volume",
      status_planned: "Planned", status_in_progress: "In progress", status_done: "Done", status_dropped: "Dropped",
    },
    hi: {
      skip: "मुख्य सामग्री पर जाएँ", title: "शिकायत मूल-कारण विश्लेषण",
      subtitle: "सीएम हेल्पलाइन 181 · विभागीय अधिकारियों हेतु दोहराई जाने वाली शिकायतों की रोकथाम",
      shadowTitle: "शैडो मोड।", shadowText: "सुझाव केवल समीक्षा हेतु दिखाए जाते हैं, स्वतः अग्रेषित नहीं होते। शिकायतकर्ता या अधिकारी के विरुद्ध कोई स्वचालित कार्रवाई नहीं होती।",
      navOverview: "सारांश", navClusters: "मूल-कारण समूह", navAlerts: "उभरती चेतावनियाँ", navMap: "मानचित्र",
      navInterventions: "हस्तक्षेप", navCheck: "शिकायत जाँचें", navQuality: "मॉडल गुणवत्ता व ऑडिट",
      department: "विभाग", district: "जिला", all: "सभी", any: "कोई भी", asOf: "डेटा दिनांक",
      trendCaption: "साप्ताहिक शिकायतें (बार) और दोहराई गई शिकायतों की दर (रेखा)",
      clustersHint: "दोहराव दर, बिना स्थायी समाधान के बंद, पुनः खुलना, सेवा मानक उल्लंघन, कम संतुष्टि और संख्या से बने स्पष्ट प्राथमिकता अंक के अनुसार क्रम। समीक्षा हेतु समूह चुनें।",
      score: "अंक", location: "स्थान", rootCause: "संभावित मूल कारण", complaints: "शिकायतें", repeatRate: "दोहराव दर",
      topDriver: "मुख्य कारक", actions: "कार्रवाई", review: "समीक्षा", alertsHint: "वे सप्ताह जब कोई स्थानीय समस्या अपने सामान्य स्तर से बहुत ऊपर है।",
      mapHint: "केवल ब्लॉक-स्तरीय आँकड़े (कोई व्यक्तिगत स्थान नहीं)। वृत्त का आकार = शिकायतें; रंग = दोहराव दर; घेरा = सक्रिय चेतावनी।",
      mapTable: "दोहराव दर अनुसार ब्लॉक", interventionsHint: "निवारक कदम और उनका प्रभाव: प्रारंभ तिथि से 4 सप्ताह पहले बनाम बाद की साप्ताहिक शिकायतें व दोहराव दर।",
      action: "कार्य", owner: "ज़िम्मेदार (पद)", due: "नियत तिथि", start: "प्रारंभ", impact: "पहले → बाद (प्रति सप्ताह)", status: "स्थिति",
      complaintText: "शिकायत का पाठ (हिंदी या अंग्रेज़ी)", complaintHelp: "व्यक्तिगत विवरण (फ़ोन, आधार, नाम, ई-मेल) विश्लेषण से पहले हटा दिए जाते हैं।",
      analyse: "विश्लेषण करें", f1Caption: "लेबल किए गए इतिहास पर वर्गीकरण गुणवत्ता", category: "श्रेणी", support: "संख्या",
      auditCaption: "ऑडिट लॉग (हैश-शृंखला)", event: "घटना", subject: "विषय", source: "स्रोत", close: "बंद करें",
      explainTitle: "स्पष्ट सारांश", generate: "सारांश बनाएँ", reviewTitle: "मूल कारण की अधिकारी समीक्षा",
      decision: "निर्णय", accept: "स्वीकार", reject: "अस्वीकार / सुधार", needsData: "और डेटा चाहिए", correctTo: "सही मूल कारण",
      yourRole: "आपका पद", note: "टिप्पणी", submitReview: "समीक्षा भेजें", planTitle: "निवारक हस्तक्षेप की योजना",
      createIntervention: "हस्तक्षेप बनाएँ", dataNote: "डेमो में कृत्रिम, पहचान-रहित डेटा है। पायलट से पहले विभाग से वर्तमान आधार आँकड़े लें।",
      kTotal: "शिकायतें", kRepeat: "दोहराई गई शिकायत दर", kNoFix: "बंद होकर फिर आईं", kReopen: "पुनः खुलने की दर",
      kSla: "सेवा मानक से अधिक समय", kAlerts: "सक्रिय चेतावनियाँ", kDetect: "पहचान में औसत दिन", kF1: "वर्गीकरण मैक्रो-F1",
      kAccept: "मूल-कारण स्वीकृति", kClosure: "कार्य पूर्णता दर", none: "अभी नहीं",
      noAlerts: "इस चयन के लिए कोई सक्रिय चेतावनी नहीं।", noInterventions: "अभी कोई हस्तक्षेप नहीं। योजना हेतु कोई समूह खोलें।",
      noClusters: "इस चयन के लिए कोई समूह नहीं।", loading: "लोड हो रहा है…", loaded: "डैशबोर्ड अपडेट हुआ।",
      evidence: "साक्ष्य", recommended: "अनुशंसित निवारक कदम", caveats: "सावधानियाँ", drivers: "यह अंक क्यों",
      samples: "हाल की शिकायतें (संपादित)", weekly: "इस समूह की साप्ताहिक शिकायतें", repeatOf: "दोहराव",
      detected: "पहचाना गया", daysToDetect: "दिन, पहली शिकायत के बाद", openCluster: "समूह खोलें",
      predicted: "अनुमानित श्रेणी", confidence: "विश्वास", matched: "मिलते शब्द", likelyRepeat: "संभावित दोहराव",
      noRepeat: "कोई मिलती-जुलती पुरानी शिकायत नहीं मिली।", redacted: "संपादित पाठ", saved: "सहेजा गया।",
      summarySource: "स्रोत", markDone: "पूर्ण करें", markInProgress: "शुरू करें", sla: "सेवा मानक", days: "दिन",
      complainants: "अलग-अलग शिकायतकर्ता", fallbackNote: "",
      factor_repeat_rate: "दोहराई गई शिकायतें", factor_closure_without_fix_rate: "बिना स्थायी समाधान बंद",
      factor_reopen_rate: "बंद होने के बाद पुनः खुली", factor_sla_breach_rate: "सेवा मानक उल्लंघन",
      factor_low_satisfaction_rate: "कम नागरिक संतुष्टि", factor_volume: "संख्या",
      status_planned: "नियोजित", status_in_progress: "प्रगति में", status_done: "पूर्ण", status_dropped: "रद्द",
    },
  };

  const state = { lang: "en", meta: null, currentCluster: null, lastFocus: null };
  const $ = (sel) => document.querySelector(sel);
  const t = (key) => (I18N[state.lang][key] ?? I18N.en[key] ?? key);
  const pick = (obj, base) => obj[`${base}_${state.lang}`] ?? obj[`${base}_en`] ?? "";
  const pct = (v) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

  /** Create an element with attributes and children (strings become text nodes). */
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  const SVG_NS = "http://www.w3.org/2000/svg";
  function svg(tag, attrs = {}, ...children) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value);
    }
    for (const child of children.flat()) {
      if (child !== null && child !== undefined) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function announce(message) {
    const status = $("#status");
    status.textContent = "";
    window.setTimeout(() => { status.textContent = message; }, 50);
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      credentials: "same-origin",
      ...options,
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
      throw new Error(detail || `Request failed (${response.status})`);
    }
    return body;
  }

  function filterQuery() {
    const params = new URLSearchParams();
    const dept = $("#f-department").value;
    const dist = $("#f-district").value;
    if (dept) params.set("department", dept);
    if (dist) params.set("district", dist);
    const q = params.toString();
    return q ? `?${q}` : "";
  }

  // ------------------------------------------------------------------ i18n
  function applyLanguage() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach((node) => { node.textContent = t(node.dataset.i18n); });
    const toggle = $("#lang-toggle");
    toggle.textContent = state.lang === "en" ? "हिंदी" : "English";
    toggle.lang = state.lang === "en" ? "hi" : "en";
    toggle.setAttribute("aria-pressed", String(state.lang === "hi"));
    document.title = t("title");
  }

  // ------------------------------------------------------------- renderers
  function renderKpis(o) {
    const items = [
      [t("kTotal"), o.total.toLocaleString("en-IN")],
      [t("kRepeat"), pct(o.repeat_rate)],
      [t("kNoFix"), pct(o.closure_without_fix_rate)],
      [t("kReopen"), pct(o.reopen_rate)],
      [t("kSla"), pct(o.sla_breach_rate)],
      [t("kAlerts"), String(o.active_alerts)],
      [t("kDetect"), o.median_days_to_detect ?? "—"],
      [t("kF1"), o.classification_macro_f1.toFixed(2)],
      [t("kAccept"), o.review_acceptance_rate === null ? t("none") : pct(o.review_acceptance_rate)],
      [t("kClosure"), o.action_closure_rate === null ? t("none") : pct(o.action_closure_rate)],
    ];
    $("#kpis").replaceChildren(...items.map(([label, value]) =>
      el("li", { class: "kpi" }, el("span", { class: "value" }, value), el("span", { class: "label" }, label))));
  }

  function barLineChart(container, labels, bars, line, { height = 220, ariaLabel = "" } = {}) {
    const width = 720, pad = { l: 36, r: 40, t: 12, b: 28 };
    const innerW = width - pad.l - pad.r, innerH = height - pad.t - pad.b;
    const maxBar = Math.max(1, ...bars);
    const step = innerW / Math.max(1, bars.length);
    const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": ariaLabel });
    root.append(svg("line", { class: "axis", x1: pad.l, y1: pad.t + innerH, x2: width - pad.r, y2: pad.t + innerH }));
    root.append(svg("text", { x: pad.l - 6, y: pad.t + 10, "text-anchor": "end" }, maxBar));
    root.append(svg("text", { x: pad.l - 6, y: pad.t + innerH, "text-anchor": "end" }, 0));
    bars.forEach((value, i) => {
      const h = (value / maxBar) * innerH;
      root.append(svg("rect", { class: "bar", x: pad.l + i * step + step * 0.15, y: pad.t + innerH - h,
        width: step * 0.7, height: Math.max(0, h) }, svg("title", {}, `${labels[i]}: ${value}`)));
      if (i % 2 === 0) root.append(svg("text", { x: pad.l + i * step + step / 2, y: height - 8, "text-anchor": "middle" }, labels[i].slice(5)));
    });
    if (line) {
      const pts = line.map((v, i) => [pad.l + i * step + step / 2, pad.t + innerH - v * innerH]);
      root.append(svg("polyline", { class: "line", points: pts.map((p) => p.join(",")).join(" ") }));
      pts.forEach(([x, y], i) => root.append(svg("circle", { class: "dot", cx: x, cy: y, r: 3 }, svg("title", {}, `${labels[i]}: ${pct(line[i])}`))));
      root.append(svg("text", { x: width - pad.r + 6, y: pad.t + 10 }, "100%"));
      root.append(svg("text", { x: width - pad.r + 6, y: pad.t + innerH }, "0%"));
    }
    container.replaceChildren(root);
  }

  function renderTrend(o) {
    barLineChart($("#trend-chart"), o.weeks, o.weekly_total, o.weekly_repeat_rate, { ariaLabel: t("trendCaption") });
    $("#trend-text").textContent = o.weeks.map((w, i) => `${w}: ${o.weekly_total[i]} (${pct(o.weekly_repeat_rate[i])})`).join("; ");
  }

  function scorePill(score) {
    const level = score >= 50 ? "high" : score >= 30 ? "mid" : "low";
    return el("span", { class: `pill pill-${level}` }, el("span", { class: "score" }, score));
  }

  function renderClusters(list) {
    const rows = list.map((c) => {
      const top = c.drivers[0];
      return el("tr", {},
        el("td", {}, scorePill(c.score)),
        el("td", {}, `${c.block}, ${c.district}`),
        el("td", {}, pick(c, "root_cause_label"), el("br"), el("span", { class: "muted" }, pick(c, "category_label"))),
        el("td", { class: "num" }, c.count),
        el("td", { class: "num" }, pct(c.rates.repeat_rate)),
        el("td", {}, top ? `${t(`factor_${top.factor}`)} (+${top.contribution})` : "—"),
        el("td", {}, el("button", { type: "button", class: "btn btn-small", onclick: () => openCluster(c.id),
          "aria-label": `${t("review")}: ${pick(c, "root_cause_label")}, ${c.block}` }, t("review"))));
    });
    $("#cluster-rows").replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colspan: 7 }, t("noClusters")))]));
  }

  function renderAlerts(list) {
    const items = list.map((a) => el("li", {},
      el("strong", {}, `${pick(a, "root_cause_label")} — ${a.block}, ${a.district}`),
      el("p", {}, pick(a, "explanation")),
      el("p", { class: "muted" }, `${t("detected")}: ${a.detected_on} · ${a.days_to_detect} ${t("daysToDetect")}`),
      el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => openCluster(a.cluster_id) }, t("openCluster"))));
    $("#alert-list").replaceChildren(...(items.length ? items : [el("li", {}, t("noAlerts"))]));
  }

  function renderMap(blocks) {
    const width = 560, height = 360, pad = 30;
    const lats = blocks.map((b) => b.lat), lons = blocks.map((b) => b.lon);
    const [minLat, maxLat, minLon, maxLon] = [Math.min(...lats) - 0.15, Math.max(...lats) + 0.15, Math.min(...lons) - 0.2, Math.max(...lons) + 0.2];
    const x = (lon) => pad + ((lon - minLon) / (maxLon - minLon)) * (width - 2 * pad);
    const y = (lat) => pad + ((maxLat - lat) / (maxLat - minLat)) * (height - 2 * pad);
    const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": t("navMap") });
    const district = $("#f-district").value;
    blocks.filter((b) => !district || b.district === district).forEach((b) => {
      const r = 5 + Math.sqrt(b.count) * 1.6;
      const level = b.repeat_rate >= 0.5 ? "high" : b.repeat_rate >= 0.3 ? "mid" : "low";
      const label = `${b.block}, ${b.district}: ${b.count} ${t("complaints")}, ${t("repeatRate")} ${pct(b.repeat_rate)}`;
      const open = () => b.top_cluster_id && openCluster(b.top_cluster_id);
      const group = svg("g", { tabindex: b.top_cluster_id ? "0" : "-1", role: "button", "aria-label": label,
        onclick: open, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } } });
      group.append(svg("circle", { class: `bubble fill-${level}`, cx: x(b.lon), cy: y(b.lat), r }, svg("title", {}, label)));
      if (b.alert) group.append(svg("circle", { class: "alert-ring", cx: x(b.lon), cy: y(b.lat), r: r + 5 }));
      group.append(svg("text", { x: x(b.lon), y: y(b.lat) + r + 12, "text-anchor": "middle" }, b.block));
      root.append(group);
    });
    $("#map-chart").replaceChildren(root);

    const sorted = [...blocks].filter((b) => !district || b.district === district).sort((a, b) => b.repeat_rate - a.repeat_rate);
    $("#map-rows").replaceChildren(...sorted.map((b) => el("tr", {},
      el("td", {}, `${b.block}, ${b.district}`, b.alert ? el("span", { class: "pill pill-high", title: t("kAlerts") },
        el("span", { "aria-hidden": "true" }, "⚠"), el("span", { class: "visually-hidden" }, t("kAlerts"))) : null),
      el("td", { class: "num" }, b.count),
      el("td", { class: "num" }, pct(b.repeat_rate)),
      el("td", {}, b.top_cluster_id
        ? el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => openCluster(b.top_cluster_id) }, pick(b, "top_root_cause"))
        : "—"))));
  }

  function renderInterventions(list) {
    const rows = list.map((i) => {
      const imp = i.impact;
      const fmt = (v) => (v === null ? "—" : v);
      const next = i.status === "planned" ? "in_progress" : i.status === "in_progress" ? "done" : null;
      return el("tr", {},
        el("td", {}, `${i.block}, ${i.district}`),
        el("td", {}, i.action),
        el("td", {}, i.owner_role),
        el("td", {}, i.due_date),
        el("td", { class: "num" }, `${fmt(imp.before_per_week)} → ${fmt(imp.after_per_week)} (${pct(imp.before_repeat_rate)} → ${pct(imp.after_repeat_rate)})`),
        el("td", {}, t(`status_${i.status}`), " ",
          next ? el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => updateIntervention(i.id, next) },
            next === "done" ? t("markDone") : t("markInProgress")) : null));
    });
    $("#intervention-rows").replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colspan: 6 }, t("noInterventions")))]));
  }

  function renderQuality(metrics, audit) {
    const label = (code) => {
      const c = state.meta.categories.find((x) => x.code === code);
      return c ? pick(c, "label") : code;
    };
    $("#f1-rows").replaceChildren(
      ...metrics.per_class.map((m) => el("tr", {}, el("td", {}, label(m.category)), el("td", { class: "num" }, m.precision.toFixed(2)),
        el("td", { class: "num" }, m.recall.toFixed(2)), el("td", { class: "num" }, m.f1.toFixed(2)), el("td", { class: "num" }, m.support))),
      el("tr", {}, el("th", { scope: "row" }, "Macro"), el("td", {}), el("td", {}), el("td", { class: "num" }, metrics.macro_f1.toFixed(2)), el("td", { class: "num" }, metrics.samples)));
    $("#audit-valid").textContent = audit.chain_valid ? "✓ valid" : "✗ broken";
    $("#audit-rows").replaceChildren(...audit.entries.slice(0, 12).map((e) => el("tr", {},
      el("td", { class: "num" }, e.seq), el("td", {}, e.event), el("td", {}, e.subject), el("td", {}, e.source),
      el("td", {}, el("code", { title: e.hash }, e.hash.slice(0, 10))))));
  }

  // ----------------------------------------------------------- data flows
  async function refresh() {
    announce(t("loading"));
    try {
      const q = filterQuery();
      const dept = $("#f-department").value;
      const [overview, clusters, alerts, map, interventions, metrics, audit] = await Promise.all([
        api(`/api/overview${q}`), api(`/api/clusters${q}`), api(`/api/alerts${q}`),
        api(`/api/map${dept ? `?department=${encodeURIComponent(dept)}` : ""}`),
        api("/api/interventions"), api("/api/metrics/classification"), api("/api/audit?limit=12"),
      ]);
      $("#as-of").textContent = overview.as_of;
      $("#as-of").setAttribute("datetime", overview.as_of);
      renderKpis(overview);
      renderTrend(overview);
      renderClusters(clusters);
      renderAlerts(alerts);
      renderMap(map);
      renderInterventions(interventions);
      renderQuality(metrics, audit);
      announce(t("loaded"));
    } catch (err) {
      announce(err.message);
    }
  }

  function fillSelect(select, values, keepFirst = true) {
    const first = keepFirst ? select.options[0] : null;
    select.replaceChildren(...(first ? [first] : []), ...values.map(([value, text]) => el("option", { value }, text)));
  }

  async function openCluster(id) {
    state.lastFocus = document.activeElement;
    const dialog = $("#cluster-dialog");
    try {
      const c = await api(`/api/clusters/${encodeURIComponent(id)}`);
      state.currentCluster = c;
      $("#d-title").textContent = `${pick(c, "root_cause_label")} — ${c.block}, ${c.district}`;
      const meterRow = (d) => {
        const bar = el("span");
        bar.style.width = `${Math.min(100, Number(d.value) * 100)}%`;
        return el("li", {}, el("span", {}, t(`factor_${d.factor}`)),
          el("span", { class: "meter", role: "img", "aria-label": pct(d.value) }, bar),
          el("span", { class: "num" }, `+${d.contribution}`));
      };
      const chart = el("div", { class: "chart" });
      $("#d-body").replaceChildren(
        el("p", {}, scorePill(c.score), " ", `${pick(c, "category_label")} · ${c.department} · ${t("sla")}: ${c.sla_days} ${t("days")}`),
        el("p", {}, `${c.count} ${t("complaints")} · ${c.unique_complainants} ${t("complainants")} · ${t("repeatRate")} ${pct(c.rates.repeat_rate)}`),
        el("h3", {}, t("drivers")),
        el("ul", { class: "drivers" }, c.drivers.map(meterRow)),
        el("h3", {}, t("weekly")), chart,
        el("h3", {}, t("recommended")),
        el("p", { class: "summary-box" }, pick(c, "recommended_intervention"), el("br"), el("span", { class: "muted" }, `${t("owner")}: ${c.owner_role}`)),
        el("h3", {}, t("samples")),
        el("ul", { class: "samples" }, c.samples.map((s) => el("li", { lang: s.language },
          el("span", { class: "muted" }, `${s.date} · `), s.text, s.repeat ? el("span", { class: "pill pill-mid" }, ` ${t("repeatOf")} `) : null))));
      barLineChart(chart, c.weeks, c.weekly, null, { height: 150, ariaLabel: t("weekly") });

      $("#d-summary").replaceChildren(el("button", { type: "button", class: "btn", id: "d-summarize", onclick: summarize }, t("generate")));
      const cat = state.meta.categories.find((x) => x.code === c.category);
      fillSelect($("#r-correct"), cat.root_causes.filter((r) => r.code !== "unclassified" && r.code !== c.root_cause)
        .map((r) => [r.code, pick(r, "label")]));
      $("#review-form").reset();
      $("#i-action").value = pick(c, "recommended_intervention");
      $("#i-owner").value = c.owner_role;
      $("#i-start").value = state.meta.as_of;
      const due = new Date(`${state.meta.as_of}T00:00:00`);
      due.setDate(due.getDate() + 30);
      $("#i-due").value = due.toISOString().slice(0, 10);
      if (!dialog.open) dialog.showModal();
      $("#d-close").focus();
    } catch (err) {
      announce(err.message);
    }
  }

  async function summarize(event) {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = t("loading");
    try {
      const s = await api(`/api/clusters/${encodeURIComponent(state.currentCluster.id)}/summary`, { method: "POST", body: "{}" });
      const main = state.lang === "hi" ? s.summary_hi : s.summary_en;
      $("#d-summary").replaceChildren(el("div", { class: "summary-box" },
        el("p", { lang: state.lang }, main),
        el("p", {}, el("strong", {}, `${t("evidence")}:`)),
        el("ul", {}, s.evidence.map((e) => el("li", {}, e))),
        el("p", {}, el("strong", {}, `${t("recommended")}: `), state.lang === "hi" && s.recommended_action_hi ? s.recommended_action_hi : s.recommended_action),
        el("p", { class: "muted" }, `${t("caveats")}: ${s.caveats}`),
        el("p", { class: "muted" }, `${t("summarySource")}: ${s.model} · ${s.disclaimer}`)));
    } catch (err) {
      $("#d-summary").replaceChildren(el("p", { class: "error", role: "alert" }, err.message));
    }
  }

  function formJson(form) {
    const data = Object.fromEntries(new FormData(form).entries());
    for (const [k, v] of Object.entries(data)) if (v === "") delete data[k];
    return data;
  }

  async function submitReview(event) {
    event.preventDefault();
    const body = { cluster_id: state.currentCluster.id, ...formJson(event.currentTarget) };
    if (body.decision !== "reject") delete body.corrected_root_cause;
    try {
      const result = await api("/api/reviews", { method: "POST", body: JSON.stringify(body) });
      announce(t("saved"));
      if (result.relabelled_records) $("#cluster-dialog").close();
      await refresh();
    } catch (err) {
      announce(err.message);
    }
  }

  async function submitIntervention(event) {
    event.preventDefault();
    const body = { cluster_id: state.currentCluster.id, ...formJson(event.currentTarget) };
    try {
      await api("/api/interventions", { method: "POST", body: JSON.stringify(body) });
      announce(t("saved"));
      $("#cluster-dialog").close();
      await refresh();
      $("#interventions").scrollIntoView();
    } catch (err) {
      announce(err.message);
    }
  }

  async function updateIntervention(id, status) {
    try {
      await api(`/api/interventions/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ status }) });
      announce(t("saved"));
      await refresh();
    } catch (err) {
      announce(err.message);
    }
  }

  async function classifyComplaint(event) {
    event.preventDefault();
    const out = $("#classify-result");
    const body = formJson(event.currentTarget);
    try {
      const r = await api("/api/classify", { method: "POST", body: JSON.stringify(body) });
      out.replaceChildren(
        el("p", {}, el("strong", {}, `${t("predicted")}: `), `${pick(r, "category_label")} → ${pick(r, "root_cause_label")} (${r.department})`),
        el("p", {}, el("strong", {}, `${t("confidence")}: `), pct(r.confidence), " · ",
          el("strong", {}, `${t("matched")}: `), [...new Set([...r.evidence_terms, ...r.root_cause_terms])].join(", ") || "—"),
        el("p", {}, el("strong", {}, `${t("redacted")}: `), el("span", { lang: r.language }, r.redacted_text)),
        el("p", {}, el("strong", {}, `${t("likelyRepeat")}: `)),
        r.likely_repeat_of.length
          ? el("ul", {}, r.likely_repeat_of.map((m) => el("li", { lang: "und" }, `${m.id} · ${m.date} · ${m.block}, ${m.district} · ${Math.round(m.similarity * 100)}% — `, m.text)))
          : el("p", { class: "muted" }, t("noRepeat")));
      out.hidden = false;
      out.focus();
    } catch (err) {
      out.replaceChildren(el("p", { class: "error", role: "alert" }, err.message));
      out.hidden = false;
    }
  }

  // ---------------------------------------------------------------- init
  async function init() {
    try {
      const saved = window.localStorage.getItem("lang");
      if (saved === "hi" || saved === "en") state.lang = saved;
    } catch { /* storage unavailable: keep default */ }
    applyLanguage();

    state.meta = await api("/api/meta");
    $("#shadow-banner").hidden = !state.meta.shadow_mode;
    $("#disclaimer").textContent = state.meta.disclaimer;
    fillSelect($("#f-department"), state.meta.departments.map((d) => [d, d]));
    const districts = Object.keys(state.meta.districts).map((d) => [d, d]);
    fillSelect($("#f-district"), districts);
    fillSelect($("#c-district"), districts);

    $("#filters").addEventListener("change", refresh);
    $("#filters").addEventListener("submit", (e) => e.preventDefault());
    $("#lang-toggle").addEventListener("click", () => {
      state.lang = state.lang === "en" ? "hi" : "en";
      try { window.localStorage.setItem("lang", state.lang); } catch { /* ignore */ }
      applyLanguage();
      refresh();
    });
    $("#d-close").addEventListener("click", () => $("#cluster-dialog").close());
    $("#cluster-dialog").addEventListener("close", () => state.lastFocus?.focus?.());
    $("#review-form").addEventListener("submit", submitReview);
    $("#intervention-form").addEventListener("submit", submitIntervention);
    $("#classify-form").addEventListener("submit", classifyComplaint);
    await refresh();
  }

  document.addEventListener("DOMContentLoaded", () => { init().catch((err) => announce(err.message)); });
})();
