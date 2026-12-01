/** Pure formatting helpers (no DOM access), unit-tested in tests/js. */
import { STRINGS } from "./i18n.js";

/** Translate a UI key, falling back to English, then to the key itself. */
export function translate(lang, key) {
  return STRINGS[lang]?.[key] ?? STRINGS.en[key] ?? key;
}

/** Pick a bilingual field such as `label_en` / `label_hi` from an API object. */
export function pickLang(obj, base, lang) {
  return obj[`${base}_${lang}`] ?? obj[`${base}_en`] ?? "";
}

/** Format a 0–1 ratio as a whole percentage; null/undefined become an em dash. */
export function pct(value) {
  return value === null || value === undefined ? "—" : `${Math.round(value * 100)}%`;
}

/** Priority band for a 0–100 cluster score. */
export function scoreLevel(score) {
  if (score >= 50) return "high";
  if (score >= 30) return "mid";
  return "low";
}

/** Colour band for a block's repeat-complaint rate on the map. */
export function repeatLevel(rate) {
  if (rate >= 0.5) return "high";
  if (rate >= 0.3) return "mid";
  return "low";
}

/** Next status in the intervention lifecycle, or null when it is finished. */
export function nextStatus(status) {
  return { planned: "in_progress", in_progress: "done" }[status] ?? null;
}

/** Query string for the department/district filters ("" when none are set). */
export function filterQuery(filters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
  const query = params.toString();
  return query ? `?${query}` : "";
}

/** Drop empty strings so optional fields are omitted from JSON bodies. */
export function compact(data) {
  return Object.fromEntries(Object.entries(data).filter(([, value]) => value !== ""));
}

/** ISO date `days` after an ISO date (UTC-safe). */
export function addDays(isoDate, days) {
  const date = new Date(`${isoDate}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** Unique matched terms, in first-seen order. */
export function uniqueTerms(...lists) {
  return [...new Set(lists.flat())];
}
