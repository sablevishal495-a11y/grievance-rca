import assert from "node:assert/strict";
import { describe, test } from "node:test";

import {
  addDays, compact, filterQuery, nextStatus, pct, pickLang, repeatLevel, scoreLevel, translate, uniqueTerms,
} from "../../static/js/format.js";

describe("pct", () => {
  test("formats ratios as whole percentages", () => {
    assert.equal(pct(0), "0%");
    assert.equal(pct(0.384), "38%");
    assert.equal(pct(1), "100%");
  });
  test("shows an em dash for missing values", () => {
    assert.equal(pct(null), "—");
    assert.equal(pct(undefined), "—");
  });
});

describe("priority bands", () => {
  test("score bands switch at 30 and 50", () => {
    assert.deepEqual([29.9, 30, 49.9, 50, 100].map(scoreLevel), ["low", "mid", "mid", "high", "high"]);
  });
  test("repeat-rate bands switch at 0.3 and 0.5", () => {
    assert.deepEqual([0, 0.3, 0.49, 0.5].map(repeatLevel), ["low", "mid", "mid", "high"]);
  });
});

test("intervention lifecycle advances planned → in_progress → done", () => {
  assert.equal(nextStatus("planned"), "in_progress");
  assert.equal(nextStatus("in_progress"), "done");
  assert.equal(nextStatus("done"), null);
  assert.equal(nextStatus("dropped"), null);
});

describe("filterQuery", () => {
  test("omits empty filters", () => {
    assert.equal(filterQuery({ department: "", district: "" }), "");
    assert.equal(filterQuery({ department: "", district: "Sehore" }), "?district=Sehore");
  });
  test("URL-encodes values", () => {
    assert.equal(filterQuery({ department: "Energy (DISCOM)" }), "?department=Energy+%28DISCOM%29");
  });
});

test("compact drops empty strings but keeps other falsy values", () => {
  assert.deepEqual(compact({ a: "", b: "x", c: 0, d: false }), { b: "x", c: 0, d: false });
});

test("addDays handles month and year boundaries", () => {
  assert.equal(addDays("2026-11-29", 30), "2026-12-29");
  assert.equal(addDays("2026-12-31", 1), "2027-01-01");
});

test("uniqueTerms de-duplicates while keeping order", () => {
  assert.deepEqual(uniqueTerms(["water", "handpump"], ["handpump"]), ["water", "handpump"]);
});

describe("language helpers", () => {
  test("translate falls back to English, then to the key", () => {
    assert.equal(translate("hi", "navMap"), "मानचित्र");
    assert.equal(translate("xx", "navMap"), "Map");
    assert.equal(translate("en", "no_such_key"), "no_such_key");
  });
  test("pickLang reads the bilingual field and falls back to English", () => {
    const obj = { label_en: "Water", label_hi: "पानी", only_en: "x" };
    assert.equal(pickLang(obj, "label", "hi"), "पानी");
    assert.equal(pickLang({ only_en: "x" }, "only", "hi"), "x");
    assert.equal(pickLang({}, "missing", "en"), "");
  });
});
