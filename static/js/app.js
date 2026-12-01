/* Officer dashboard entry point. Vanilla ES modules, no third-party code (strict CSP: 'self').
 * All server data is written with textContent / DOM APIs, never innerHTML. */
import { api, patch, post } from "./api.js";
import { bindDialog, openCluster } from "./dialog.js";
import { $, el } from "./dom.js";
import { compact, filterQuery, pct, uniqueTerms } from "./format.js";
import { LANGUAGES } from "./i18n.js";
import { announce, currentFilters, pick, state, t } from "./store.js";
import {
  renderAlerts, renderClusters, renderInterventions, renderKpis, renderMap, renderQuality, renderTrend,
} from "./views.js";

const LANG_KEY = "lang";

function applyLanguage() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll("[data-i18n]").forEach((node) => { node.textContent = t(node.dataset.i18n); });
  const toggle = $("#lang-toggle");
  toggle.textContent = state.lang === "en" ? "हिंदी" : "English";
  toggle.lang = state.lang === "en" ? "hi" : "en";
  toggle.setAttribute("aria-pressed", String(state.lang === "hi"));
  document.title = t("title");
}

async function refresh() {
  announce(t("loading"));
  try {
    const filters = currentFilters();
    const query = filterQuery(filters);
    const [overview, clusters, alerts, map, interventions, metrics, audit] = await Promise.all([
      api(`/api/overview${query}`), api(`/api/clusters${query}`), api(`/api/alerts${query}`),
      api(`/api/map${filterQuery({ department: filters.department })}`),
      api("/api/interventions"), api("/api/metrics/classification"), api("/api/audit?limit=12"),
    ]);
    $("#as-of").textContent = overview.as_of;
    $("#as-of").setAttribute("datetime", overview.as_of);
    renderKpis(overview);
    renderTrend(overview);
    renderClusters(clusters, openCluster);
    renderAlerts(alerts, openCluster);
    renderMap(map, openCluster);
    renderInterventions(interventions, updateIntervention);
    renderQuality(metrics, audit);
    announce(t("loaded"));
  } catch (err) {
    announce(err.message);
  }
}

async function updateIntervention(id, status) {
  try {
    await patch(`/api/interventions/${encodeURIComponent(id)}`, { status });
    announce(t("saved"));
    await refresh();
  } catch (err) {
    announce(err.message);
  }
}

function classifyResult(r) {
  const repeats = r.likely_repeat_of.length
    ? el("ul", {}, r.likely_repeat_of.map((m) => el("li", { lang: "und" },
      `${m.id} · ${m.date} · ${m.block}, ${m.district} · ${Math.round(m.similarity * 100)}% — `, m.text)))
    : el("p", { class: "muted" }, t("noRepeat"));
  return [
    el("p", {}, el("strong", {}, `${t("predicted")}: `),
      `${pick(r, "category_label")} → ${pick(r, "root_cause_label")} (${r.department})`),
    el("p", {}, el("strong", {}, `${t("confidence")}: `), pct(r.confidence), " · ",
      el("strong", {}, `${t("matched")}: `), uniqueTerms(r.evidence_terms, r.root_cause_terms).join(", ") || "—"),
    el("p", {}, el("strong", {}, `${t("redacted")}: `), el("span", { lang: r.language }, r.redacted_text)),
    el("p", {}, el("strong", {}, `${t("likelyRepeat")}: `)),
    repeats,
  ];
}

async function classifyComplaint(event) {
  event.preventDefault();
  const out = $("#classify-result");
  try {
    const result = await post("/api/classify", compact(Object.fromEntries(new FormData(event.currentTarget))));
    out.replaceChildren(...classifyResult(result));
    out.hidden = false;
    out.focus();
  } catch (err) {
    out.replaceChildren(el("p", { class: "error", role: "alert" }, err.message));
    out.hidden = false;
  }
}

function fillSelect(select, values) {
  select.replaceChildren(select.options[0], ...values.map((v) => el("option", { value: v }, v)));
}

function loadSavedLanguage() {
  try {
    const saved = window.localStorage.getItem(LANG_KEY);
    if (LANGUAGES.includes(saved)) state.lang = saved;
  } catch { /* storage unavailable (private mode): keep default */ }
}

function toggleLanguage() {
  state.lang = state.lang === "en" ? "hi" : "en";
  try { window.localStorage.setItem(LANG_KEY, state.lang); } catch { /* ignore */ }
  applyLanguage();
  refresh();
}

async function init() {
  loadSavedLanguage();
  applyLanguage();
  state.meta = await api("/api/meta");
  $("#shadow-banner").hidden = !state.meta.shadow_mode;
  $("#disclaimer").textContent = state.meta.disclaimer;
  fillSelect($("#f-department"), state.meta.departments);
  fillSelect($("#f-district"), Object.keys(state.meta.districts));
  fillSelect($("#c-district"), Object.keys(state.meta.districts));

  $("#filters").addEventListener("change", refresh);
  $("#filters").addEventListener("submit", (e) => e.preventDefault());
  $("#lang-toggle").addEventListener("click", toggleLanguage);
  $("#classify-form").addEventListener("submit", classifyComplaint);
  bindDialog(refresh);
  await refresh();
}

init().catch((err) => announce(err.message));
