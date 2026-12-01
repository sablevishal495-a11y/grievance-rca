/** Dashboard section renderers. Each takes API data and replaces its section's content. */
import { barLineChart, projectBlocks } from "./charts.js";
import { $, el, svg } from "./dom.js";
import { nextStatus, pct, repeatLevel, scoreLevel } from "./format.js";
import { categoryLabel, currentFilters, pick, t } from "./store.js";

export function scorePill(score) {
  return el("span", { class: `pill pill-${scoreLevel(score)}` }, el("span", { class: "score" }, score));
}

function emptyRow(colspan, message) {
  return el("tr", {}, el("td", { colspan }, message));
}

export function renderKpis(o) {
  const optional = (v) => (v === null ? t("none") : pct(v));
  const items = [
    [t("kTotal"), o.total.toLocaleString("en-IN")],
    [t("kRepeat"), pct(o.repeat_rate)],
    [t("kNoFix"), pct(o.closure_without_fix_rate)],
    [t("kReopen"), pct(o.reopen_rate)],
    [t("kSla"), pct(o.sla_breach_rate)],
    [t("kAlerts"), String(o.active_alerts)],
    [t("kDetect"), o.median_days_to_detect ?? "—"],
    [t("kF1"), o.classification_macro_f1.toFixed(2)],
    [t("kAccept"), optional(o.review_acceptance_rate)],
    [t("kClosure"), optional(o.action_closure_rate)],
  ];
  $("#kpis").replaceChildren(...items.map(([label, value]) =>
    el("li", { class: "kpi" }, el("span", { class: "value" }, value), el("span", { class: "label" }, label))));
}

export function renderTrend(o) {
  barLineChart($("#trend-chart"), o.weeks, o.weekly_total, o.weekly_repeat_rate, { ariaLabel: t("trendCaption") });
  $("#trend-text").textContent = o.weeks
    .map((w, i) => `${w}: ${o.weekly_total[i]} (${pct(o.weekly_repeat_rate[i])})`).join("; ");
}

export function renderClusters(list, openCluster) {
  const rows = list.map((c) => {
    const top = c.drivers[0];
    return el("tr", {},
      el("td", {}, scorePill(c.score)),
      el("td", {}, `${c.block}, ${c.district}`),
      el("td", {}, pick(c, "root_cause_label"), el("br"), el("span", { class: "muted" }, pick(c, "category_label"))),
      el("td", { class: "num" }, c.count),
      el("td", { class: "num" }, pct(c.rates.repeat_rate)),
      el("td", {}, top ? `${t(`factor_${top.factor}`)} (+${top.contribution})` : "—"),
      el("td", {}, el("button", {
        type: "button", class: "btn btn-small", onclick: () => openCluster(c.id),
        "aria-label": `${t("review")}: ${pick(c, "root_cause_label")}, ${c.block}`,
      }, t("review"))));
  });
  $("#cluster-rows").replaceChildren(...(rows.length ? rows : [emptyRow(7, t("noClusters"))]));
}

export function renderAlerts(list, openCluster) {
  const items = list.map((a) => el("li", {},
    el("strong", {}, `${pick(a, "root_cause_label")} — ${a.block}, ${a.district}`),
    el("p", {}, pick(a, "explanation")),
    el("p", { class: "muted" }, `${t("detected")}: ${a.detected_on} · ${a.days_to_detect} ${t("daysToDetect")}`),
    el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => openCluster(a.cluster_id) },
      t("openCluster"))));
  $("#alert-list").replaceChildren(...(items.length ? items : [el("li", {}, t("noAlerts"))]));
}

function mapBubble(b, openCluster) {
  const label = `${b.block}, ${b.district}: ${b.count} ${t("complaints")}, ${t("repeatRate")} ${pct(b.repeat_rate)}`;
  const open = () => b.top_cluster_id && openCluster(b.top_cluster_id);
  const onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
  };
  const group = svg("g", { tabindex: b.top_cluster_id ? "0" : "-1", role: "button", "aria-label": label,
    onclick: open, onkeydown });
  group.append(svg("circle", { class: `bubble fill-${repeatLevel(b.repeat_rate)}`, cx: b.x, cy: b.y, r: b.r },
    svg("title", {}, label)));
  if (b.alert) group.append(svg("circle", { class: "alert-ring", cx: b.x, cy: b.y, r: b.r + 5 }));
  group.append(svg("text", { x: b.x, y: b.y + b.r + 12, "text-anchor": "middle" }, b.block));
  return group;
}

function mapRow(b, openCluster) {
  const alertBadge = b.alert
    ? el("span", { class: "pill pill-high", title: t("kAlerts") },
      el("span", { "aria-hidden": "true" }, "⚠"), el("span", { class: "visually-hidden" }, t("kAlerts")))
    : null;
  const cause = b.top_cluster_id
    ? el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => openCluster(b.top_cluster_id) },
      pick(b, "top_root_cause"))
    : "—";
  return el("tr", {},
    el("td", {}, `${b.block}, ${b.district}`, alertBadge),
    el("td", { class: "num" }, b.count),
    el("td", { class: "num" }, pct(b.repeat_rate)),
    el("td", {}, cause));
}

export function renderMap(blocks, openCluster) {
  const { district } = currentFilters();
  const visible = blocks.filter((b) => !district || b.district === district);
  const root = svg("svg", { viewBox: "0 0 560 360", role: "group", "aria-label": t("navMap") });
  // Project all blocks so the layout stays stable when a district filter is applied.
  for (const b of projectBlocks(blocks)) {
    if (!district || b.district === district) root.append(mapBubble(b, openCluster));
  }
  $("#map-chart").replaceChildren(root);
  const sorted = [...visible].sort((a, b) => b.repeat_rate - a.repeat_rate);
  $("#map-rows").replaceChildren(...sorted.map((b) => mapRow(b, openCluster)));
}

export function renderInterventions(list, updateIntervention) {
  const value = (v) => (v === null ? "—" : v);
  const rows = list.map((i) => {
    const { impact } = i;
    const next = nextStatus(i.status);
    return el("tr", {},
      el("td", {}, `${i.block}, ${i.district}`),
      el("td", {}, i.action),
      el("td", {}, i.owner_role),
      el("td", {}, i.due_date),
      el("td", { class: "num" }, `${value(impact.before_per_week)} → ${value(impact.after_per_week)} `
        + `(${pct(impact.before_repeat_rate)} → ${pct(impact.after_repeat_rate)})`),
      el("td", {}, t(`status_${i.status}`), " ",
        next ? el("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => updateIntervention(i.id, next) },
          next === "done" ? t("markDone") : t("markInProgress")) : null));
  });
  $("#intervention-rows").replaceChildren(...(rows.length ? rows : [emptyRow(6, t("noInterventions"))]));
}

export function renderQuality(metrics, audit) {
  const num = (v) => el("td", { class: "num" }, v);
  $("#f1-rows").replaceChildren(
    ...metrics.per_class.map((m) => el("tr", {}, el("td", {}, categoryLabel(m.category)),
      num(m.precision.toFixed(2)), num(m.recall.toFixed(2)), num(m.f1.toFixed(2)), num(m.support))),
    el("tr", {}, el("th", { scope: "row" }, "Macro"), el("td", {}), el("td", {}),
      num(metrics.macro_f1.toFixed(2)), num(metrics.samples)));
  $("#audit-valid").textContent = audit.chain_valid ? "✓ valid" : "✗ broken";
  $("#audit-rows").replaceChildren(...audit.entries.slice(0, 12).map((e) => el("tr", {},
    num(e.seq), el("td", {}, e.event), el("td", {}, e.subject), el("td", {}, e.source),
    el("td", {}, el("code", { title: e.hash }, e.hash.slice(0, 10))))));
}
