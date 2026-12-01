import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { describe, test } from "node:test";

import { errorMessage } from "../../static/js/api.js";
import { barLineGeometry, projectBlocks } from "../../static/js/charts.js";
import { LANGUAGES, STRINGS } from "../../static/js/i18n.js";

const STATIC = new URL("../../static/", import.meta.url);

describe("i18n", () => {
  test("English and Hindi define exactly the same keys, none empty", () => {
    const en = Object.keys(STRINGS.en).sort();
    assert.deepEqual(Object.keys(STRINGS.hi).sort(), en);
    for (const lang of LANGUAGES) {
      for (const [key, value] of Object.entries(STRINGS[lang])) {
        if (key !== "fallbackNote") assert.ok(value.trim(), `${lang}.${key} is empty`);
      }
    }
  });

  test("every data-i18n key used in index.html exists", () => {
    const html = readFileSync(new URL("index.html", STATIC), "utf8");
    const keys = [...html.matchAll(/data-i18n="([^"]+)"/g)].map((m) => m[1]);
    assert.ok(keys.length > 30);
    for (const key of keys) assert.ok(key in STRINGS.en, `missing translation key: ${key}`);
  });

  test("every score factor and intervention status has a label", () => {
    const factors = ["repeat_rate", "closure_without_fix_rate", "reopen_rate", "sla_breach_rate",
      "low_satisfaction_rate", "volume"];
    for (const f of factors) assert.ok(STRINGS.hi[`factor_${f}`]);
    for (const s of ["planned", "in_progress", "done", "dropped"]) assert.ok(STRINGS.hi[`status_${s}`]);
  });
});

describe("chart geometry", () => {
  test("bars scale to the largest value and stay inside the plot", () => {
    const g = barLineGeometry([0, 5, 10], [0, 0.5, 1], { width: 720, height: 220 });
    assert.equal(g.bars[0].height, 0);
    assert.equal(g.bars[2].height, g.innerH);
    assert.ok(Math.abs(g.bars[1].height - g.innerH / 2) < 1e-9);
    for (const [, y] of g.points) assert.ok(y >= g.pad.t && y <= g.baseY);
  });

  test("an all-zero series does not divide by zero", () => {
    const g = barLineGeometry([0, 0], null);
    assert.deepEqual(g.bars.map((b) => b.height), [0, 0]);
    assert.deepEqual(g.points, []);
  });

  test("map projection keeps blocks in bounds with north up and east right", () => {
    const blocks = [
      { lat: 23.0, lon: 76.0, count: 4 },
      { lat: 24.0, lon: 78.0, count: 100 },
    ];
    const [west, east] = projectBlocks(blocks, { width: 560, height: 360, pad: 30 });
    assert.ok(east.x > west.x && east.y < west.y);
    for (const b of [west, east]) assert.ok(b.x >= 30 && b.x <= 530 && b.y >= 30 && b.y <= 330);
    assert.ok(east.r > west.r);
    assert.deepEqual(projectBlocks([]), []);
  });
});

test("API error messages read FastAPI string and validation details", () => {
  assert.equal(errorMessage({ detail: "Not found" }, 404), "Not found");
  assert.equal(errorMessage({ detail: [{ msg: "too long" }, { msg: "bad id" }] }, 422), "too long; bad id");
  assert.equal(errorMessage({}, 500), "Request failed (500)");
});

test("frontend never parses strings as HTML or code (XSS guard)", () => {
  const dir = new URL("js/", STATIC);
  for (const file of readdirSync(dir).filter((f) => f.endsWith(".js"))) {
    const source = readFileSync(new URL(file, dir), "utf8");
    assert.doesNotMatch(source, /\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function\(/,
      `${file} uses an unsafe HTML/code sink`);
  }
});
