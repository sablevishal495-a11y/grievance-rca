/** Shared UI state and language-bound helpers. */
import { pickLang, translate } from "./format.js";
import { $ } from "./dom.js";

export const state = { lang: "en", meta: null, currentCluster: null, lastFocus: null };

export const t = (key) => translate(state.lang, key);
export const pick = (obj, base) => pickLang(obj, base, state.lang);

/** Announce a message to screen readers via the polite live region. */
export function announce(message) {
  const status = $("#status");
  status.textContent = "";
  window.setTimeout(() => { status.textContent = message; }, 50);
}

export function currentFilters() {
  return { department: $("#f-department").value, district: $("#f-district").value };
}

/** Category label in the current language (falls back to the code). */
export function categoryLabel(code) {
  const category = state.meta?.categories.find((c) => c.code === code);
  return category ? pick(category, "label") : code;
}
