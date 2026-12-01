/** Accessible inline-SVG charts. Geometry helpers are pure and unit-tested. */
import { svg } from "./dom.js";
import { pct } from "./format.js";

/** Bar heights and line points for a bar+line chart (pure). */
export function barLineGeometry(bars, line, { width = 720, height = 220 } = {}) {
  const pad = { l: 36, r: 40, t: 12, b: 28 };
  const innerW = width - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const maxBar = Math.max(1, ...bars);
  const step = innerW / Math.max(1, bars.length);
  const baseY = pad.t + innerH;
  return {
    pad, innerH, maxBar, step, baseY,
    bars: bars.map((value, i) => {
      const h = (value / maxBar) * innerH;
      return { x: pad.l + i * step + step * 0.15, y: baseY - h, width: step * 0.7, height: Math.max(0, h) };
    }),
    points: (line ?? []).map((v, i) => [pad.l + i * step + step / 2, baseY - v * innerH]),
  };
}

/** Render weekly bars (counts) with an optional 0–1 rate line. */
export function barLineChart(container, labels, bars, line, { height = 220, ariaLabel = "" } = {}) {
  const width = 720;
  const g = barLineGeometry(bars, line, { width, height });
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": ariaLabel });
  root.append(svg("line", { class: "axis", x1: g.pad.l, y1: g.baseY, x2: width - g.pad.r, y2: g.baseY }));
  root.append(svg("text", { x: g.pad.l - 6, y: g.pad.t + 10, "text-anchor": "end" }, g.maxBar));
  root.append(svg("text", { x: g.pad.l - 6, y: g.baseY, "text-anchor": "end" }, 0));
  g.bars.forEach((bar, i) => {
    root.append(svg("rect", { class: "bar", ...bar }, svg("title", {}, `${labels[i]}: ${bars[i]}`)));
    if (i % 2 === 0) {
      root.append(svg("text", { x: bar.x + bar.width / 2, y: height - 8, "text-anchor": "middle" }, labels[i].slice(5)));
    }
  });
  if (line) {
    root.append(svg("polyline", { class: "line", points: g.points.map((p) => p.join(",")).join(" ") }));
    g.points.forEach(([x, y], i) =>
      root.append(svg("circle", { class: "dot", cx: x, cy: y, r: 3 }, svg("title", {}, `${labels[i]}: ${pct(line[i])}`))));
    root.append(svg("text", { x: width - g.pad.r + 6, y: g.pad.t + 10 }, "100%"));
    root.append(svg("text", { x: width - g.pad.r + 6, y: g.baseY }, "0%"));
  }
  container.replaceChildren(root);
}

/** Project block lat/lon into SVG coordinates with a small margin (pure). */
export function projectBlocks(blocks, { width = 560, height = 360, pad = 30 } = {}) {
  if (!blocks.length) return [];
  const lats = blocks.map((b) => b.lat);
  const lons = blocks.map((b) => b.lon);
  const [minLat, maxLat] = [Math.min(...lats) - 0.15, Math.max(...lats) + 0.15];
  const [minLon, maxLon] = [Math.min(...lons) - 0.2, Math.max(...lons) + 0.2];
  return blocks.map((b) => ({
    ...b,
    x: pad + ((b.lon - minLon) / (maxLon - minLon)) * (width - 2 * pad),
    y: pad + ((maxLat - b.lat) / (maxLat - minLat)) * (height - 2 * pad),
    r: 5 + Math.sqrt(b.count) * 1.6,
  }));
}
