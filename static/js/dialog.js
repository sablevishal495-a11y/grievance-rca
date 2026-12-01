/** Cluster review dialog: evidence, explainable summary, officer review and intervention planning. */
import { api, post } from "./api.js";
import { barLineChart } from "./charts.js";
import { $, el } from "./dom.js";
import { addDays, compact, pct } from "./format.js";
import { announce, pick, state, t } from "./store.js";
import { scorePill } from "./views.js";

const INTERVENTION_DAYS = 30;

function driverRow(driver) {
  const bar = el("span");
  bar.style.width = `${Math.min(100, Number(driver.value) * 100)}%`;
  return el("li", {}, el("span", {}, t(`factor_${driver.factor}`)),
    el("span", { class: "meter", role: "img", "aria-label": pct(driver.value) }, bar),
    el("span", { class: "num" }, `+${driver.contribution}`));
}

function sampleItem(sample) {
  return el("li", { lang: sample.language },
    el("span", { class: "muted" }, `${sample.date} · `), sample.text,
    sample.repeat ? el("span", { class: "pill pill-mid" }, ` ${t("repeatOf")} `) : null);
}

function renderBody(c) {
  const chart = el("div", { class: "chart" });
  $("#d-title").textContent = `${pick(c, "root_cause_label")} — ${c.block}, ${c.district}`;
  $("#d-body").replaceChildren(
    el("p", {}, scorePill(c.score), " ", `${pick(c, "category_label")} · ${c.department} · ${t("sla")}: ${c.sla_days} ${t("days")}`),
    el("p", {}, `${c.count} ${t("complaints")} · ${c.unique_complainants} ${t("complainants")} · ${t("repeatRate")} ${pct(c.rates.repeat_rate)}`),
    el("h3", {}, t("drivers")),
    el("ul", { class: "drivers" }, c.drivers.map(driverRow)),
    el("h3", {}, t("weekly")), chart,
    el("h3", {}, t("recommended")),
    el("p", { class: "summary-box" }, pick(c, "recommended_intervention"), el("br"),
      el("span", { class: "muted" }, `${t("owner")}: ${c.owner_role}`)),
    el("h3", {}, t("samples")),
    el("ul", { class: "samples" }, c.samples.map(sampleItem)));
  barLineChart(chart, c.weeks, c.weekly, null, { height: 150, ariaLabel: t("weekly") });
}

function resetForms(c) {
  $("#d-summary").replaceChildren(
    el("button", { type: "button", class: "btn", id: "d-summarize", onclick: summarize }, t("generate")));
  const category = state.meta.categories.find((x) => x.code === c.category);
  const select = $("#r-correct");
  select.replaceChildren(select.options[0], ...category.root_causes
    .filter((r) => r.code !== "unclassified" && r.code !== c.root_cause)
    .map((r) => el("option", { value: r.code }, pick(r, "label"))));
  $("#review-form").reset();
  $("#i-action").value = pick(c, "recommended_intervention");
  $("#i-owner").value = c.owner_role;
  $("#i-start").value = state.meta.as_of;
  $("#i-due").value = addDays(state.meta.as_of, INTERVENTION_DAYS);
}

export async function openCluster(id) {
  state.lastFocus = document.activeElement;
  try {
    const cluster = await api(`/api/clusters/${encodeURIComponent(id)}`);
    state.currentCluster = cluster;
    renderBody(cluster);
    resetForms(cluster);
    const dialog = $("#cluster-dialog");
    if (!dialog.open) dialog.showModal();
    $("#d-close").focus();
  } catch (err) {
    announce(err.message);
  }
}

function summaryBox(s) {
  const action = state.lang === "hi" && s.recommended_action_hi ? s.recommended_action_hi : s.recommended_action;
  return el("div", { class: "summary-box" },
    el("p", { lang: state.lang }, state.lang === "hi" ? s.summary_hi : s.summary_en),
    el("p", {}, el("strong", {}, `${t("evidence")}:`)),
    el("ul", {}, s.evidence.map((e) => el("li", {}, e))),
    el("p", {}, el("strong", {}, `${t("recommended")}: `), action),
    el("p", { class: "muted" }, `${t("caveats")}: ${s.caveats}`),
    el("p", { class: "muted" }, `${t("summarySource")}: ${s.model} · ${s.disclaimer}`));
}

async function summarize(event) {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = t("loading");
  try {
    const summary = await post(`/api/clusters/${encodeURIComponent(state.currentCluster.id)}/summary`, {});
    $("#d-summary").replaceChildren(summaryBox(summary));
  } catch (err) {
    $("#d-summary").replaceChildren(el("p", { class: "error", role: "alert" }, err.message));
  }
}

function formBody(form) {
  return { cluster_id: state.currentCluster.id, ...compact(Object.fromEntries(new FormData(form).entries())) };
}

/** Wire the review and intervention forms; `onSaved` refreshes the dashboard. */
export function bindDialog(onSaved) {
  const dialog = $("#cluster-dialog");
  $("#d-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => state.lastFocus?.focus?.());

  $("#review-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = formBody(event.currentTarget);
    if (body.decision !== "reject") delete body.corrected_root_cause;
    try {
      const result = await post("/api/reviews", body);
      announce(t("saved"));
      if (result.relabelled_records) dialog.close();
      await onSaved();
    } catch (err) {
      announce(err.message);
    }
  });

  $("#intervention-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await post("/api/interventions", formBody(event.currentTarget));
      announce(t("saved"));
      dialog.close();
      await onSaved();
      $("#interventions").scrollIntoView();
    } catch (err) {
      announce(err.message);
    }
  });
}
