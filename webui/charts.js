"use strict";

// Small SVG charts. A missing value is null and is drawn as a gap, never as zero.

const SVG_NS = "http://www.w3.org/2000/svg";

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  // Strings become text nodes, so data is never read as HTML.
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

const parseDay = (day) => new Date(`${day}T12:00:00`);
const shortDay = (day) => parseDay(day).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const show = (value, digits = 1) =>
  value === null || value === undefined ? "–" : Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
const known = (values) => values.filter((v) => v !== null && v !== undefined);

function announce(text) {
  document.getElementById("status").textContent = text;
}

// steps: the only tick sizes allowed, for units such as minutes where 1-2-5 reads badly.
function niceTicks(low, high, steps) {
  if (low === high) { low -= 1; high += 1; }
  const rough = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = (steps && steps.find((s) => s >= rough)) || power * [1, 2, 5, 10].find((m) => m * power >= rough);
  const ticks = [];
  for (let t = Math.floor(low / step) * step; t < high + step - 1e-9; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return ticks;
}

// Widen a flat range, so a trivial change does not fill the whole chart.
function spread(low, high, minSpan = 0) {
  const extra = Math.max(0, minSpan - (high - low)) / 2;
  return [low - extra, high + extra];
}

// Charts are drawn at their real width, and redrawn when it changes.
const resizer = new ResizeObserver((entries) => {
  requestAnimationFrame(() => {
    for (const entry of entries) {
      const width = Math.round(entry.contentRect.width);
      if (width && width !== entry.target.drawnWidth) {
        entry.target.drawnWidth = width;
        entry.target.draw(width);
      }
    }
  });
});

// The height is reserved before drawing, so links to a card below land on it.
function responsive(height, draw) {
  const box = el("div", { class: "chart" });
  box.style.minHeight = `${height}px`;
  box.draw = (width) => draw(box, width);
  resizer.observe(box);
  return box;
}

// Pointer and arrow keys move a cursor over the days and show the value for that day.
// Charts that share a `sync` list move their cursors together.
function hover(box, root, count, xOf, textOf, width, top, bottom, sync = []) {
  const tip = el("div", { class: "tooltip", hidden: true });
  const cursor = svg("line", { class: "cursor", y1: top, y2: bottom, visibility: "hidden" });
  root.append(cursor);
  root.setAttribute("tabindex", "0");
  let at = count - 1;
  const peer = {
    box,
    show(index) {
      at = index;
      const x = xOf(at);
      cursor.setAttribute("x1", x);
      cursor.setAttribute("x2", x);
      cursor.setAttribute("visibility", "visible");
      tip.textContent = textOf(at);
      tip.hidden = false;
      tip.style.left = `${Math.max(0, Math.min(width - tip.offsetWidth, x - tip.offsetWidth / 2))}px`;
      tip.style.top = `${-tip.offsetHeight + top}px`;
    },
    hide() { tip.hidden = true; cursor.setAttribute("visibility", "hidden"); },
  };
  const old = sync.findIndex((p) => p.box === box);
  if (old >= 0) sync.splice(old, 1, peer);
  else sync.push(peer);
  const point = (index) => {
    const next = Math.max(0, Math.min(count - 1, index));
    for (const p of sync) p.show(next);
  };
  const clear = () => { for (const p of sync) p.hide(); };
  root.addEventListener("pointermove", (event) => {
    const x = event.clientX - root.getBoundingClientRect().left;
    let best = 0;
    for (let i = 1; i < count; i++) if (Math.abs(xOf(i) - x) < Math.abs(xOf(best) - x)) best = i;
    point(best);
  });
  root.addEventListener("pointerleave", clear);
  root.addEventListener("blur", clear);
  root.addEventListener("focus", () => point(at));
  root.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    point(at + (event.key === "ArrowLeft" ? -1 : 1));
    announce(textOf(at));
  });
  box.append(tip);
}

const chartLabel = (label, dates) =>
  `${label}, ${shortDay(dates[0])} to ${shortDay(dates[dates.length - 1])}. Left and right arrow keys read each day.`;

function frame(box, width, height, ticks, format, margin) {
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, height, role: "group" });
  const low = ticks[0];
  const high = ticks[ticks.length - 1];
  const yOf = (v) => margin.top + (1 - (v - low) / (high - low)) * (height - margin.top - margin.bottom);
  for (const tick of ticks) {
    root.append(svg("line", { class: tick === low ? "baseline" : "gridline", x1: margin.left, x2: width - margin.right, y1: yOf(tick), y2: yOf(tick) }));
    const label = svg("text", { x: margin.left - 6, y: yOf(tick) + 4, "text-anchor": "end" });
    label.textContent = format(tick);
    root.append(label);
  }
  box.replaceChildren(root);
  return { root, yOf };
}

const MARGIN = { top: 10, right: 8, bottom: 20, left: 40 };

function dayLabels(root, dates, xOf, width, height) {
  const every = Math.max(1, Math.ceil(dates.length / Math.max(2, Math.floor(width / 90))));
  for (let i = dates.length - 1; i >= 0; i -= every) {
    const anchor = i === dates.length - 1 ? "end" : "middle";
    const label = svg("text", { x: xOf(i), y: height - 4, "text-anchor": anchor });
    label.textContent = shortDay(dates[i]);
    root.append(label);
  }
}

// Consecutive days with a value, so a line breaks where data is missing.
function runs(values) {
  const found = [];
  let run = [];
  values.forEach((value, i) => {
    if (value === null || value === undefined) {
      if (run.length) found.push(run);
      run = [];
    } else run.push(i);
  });
  if (run.length) found.push(run);
  return found;
}

const LONG = 45; // days, past which daily points stop showing a trend

// Average of the 7 days up to each day. Missing days stay gaps, and 4 of the 7 are needed.
const weekly = (values) => values.map((v, i) => {
  const found = known(values.slice(Math.max(0, i - 6), i + 1));
  return v === null || v === undefined || found.length < 4 ? null : found.reduce((a, b) => a + b, 0) / found.length;
});

// partial: the last day is today and still filling up, so it is drawn hollow.
function lineChart({ dates, values, color, label, band, minSpan, partial, sync, steps, height = 180, format = (v) => show(v), axisFormat = format }) {
  const long = dates.length > LONG;
  const average = long ? weekly(values) : null;
  const chart = responsive(height, (box, width) => {
    const all = known([...values, ...(band ? [...band.low, ...band.high] : [])]);
    const [low, high] = spread(Math.min(...all), Math.max(...all), minSpan);
    const { root, yOf } = frame(box, width, height, niceTicks(low, high, steps), axisFormat, MARGIN);
    root.setAttribute("aria-label", chartLabel(label, dates));
    const inner = width - MARGIN.left - MARGIN.right;
    // The same centres as the bar charts, so stacked charts line up day by day.
    const xOf = (i) => MARGIN.left + (inner / dates.length) * (i + 0.5);
    if (band) {
      for (const run of runs(band.low)) {
        const points = [...run.map((i) => `${xOf(i)},${yOf(band.high[i])}`), ...[...run].reverse().map((i) => `${xOf(i)},${yOf(band.low[i])}`)];
        root.append(svg("polygon", { class: `band c-${color}`, points: points.join(" ") }));
      }
    }
    const last = dates.length - 1;
    for (const run of runs(values)) {
      root.append(svg("polyline", { class: `series c-${color}${long ? " faint" : ""}`, points: run.map((i) => `${xOf(i)},${yOf(values[i])}`).join(" ") }));
      // Dots for short ranges, and for lone days that a line cannot show.
      for (const i of run) {
        const hollow = partial && i === last;
        if (dates.length <= 31 || run.length === 1 || hollow) {
          root.append(svg("circle", { class: `dot c-${color}${hollow ? " partial" : ""}`, cx: xOf(i), cy: yOf(values[i]), r: 4 }));
        }
      }
    }
    if (long) {
      for (const run of runs(average)) {
        root.append(svg("polyline", { class: `series c-${color}`, points: run.map((i) => `${xOf(i)},${yOf(average[i])}`).join(" ") }));
      }
    }
    dayLabels(root, dates, xOf, width, height);
    const text = (i) => {
      const trend = long && average[i] != null ? `, 7-day average ${format(Math.round(average[i] * 10) / 10)}` : "";
      const range = band && band.low[i] != null ? `, baseline ${format(band.low[i])}–${format(band.high[i])}` : "";
      const note = partial && i === last && values[i] != null ? " so far today" : "";
      return `${shortDay(dates[i])}: ${values[i] == null ? "no data" : format(values[i])}${note}${trend}${range}`;
    };
    hover(box, root, dates.length, xOf, text, width, MARGIN.top, height - MARGIN.bottom, sync);
  });
  return long ? el("div", {}, chart, el("div", { class: "note" }, "Faint: each day. Solid: average of the 7 days up to it.")) : chart;
}

// Bars from zero: one or several stacked series, with an optional dashed reference line.
// floor: where each bar starts, for low-to-high range bars.
function barChart({ dates, series, label, reference, floor, partial, sync, textOf, steps, unvalued, trends, height = 200, format = (v) => show(v), axisFormat = format }) {
  return responsive(height, (box, width) => {
    const totals = dates.map((_, i) => series.reduce((sum, s) => sum + (s.values[i] || 0), floor?.[i] || 0));
    const top = Math.max(...totals, ...(reference ? known(reference.values) : []), 1);
    const { root, yOf } = frame(box, width, height, niceTicks(0, top, steps), axisFormat, MARGIN);
    root.setAttribute("aria-label", chartLabel(label, dates));
    const slot = (width - MARGIN.left - MARGIN.right) / dates.length;
    const thick = Math.max(1, Math.min(24, slot - 2));
    const xOf = (i) => MARGIN.left + slot * (i + 0.5);
    dates.forEach((_, i) => {
      let base = floor?.[i] || 0;
      const last = series.reduce((found, s, n) => (s.values[i] ? n : found), -1);
      series.forEach((s, n) => {
        const value = s.values[i];
        // A true zero is a short tick, so it cannot be mistaken for a missing day.
        if (value === 0 && series.length === 1) {
          root.append(svg("rect", { class: `bar c-${s.color}`, x: xOf(i) - thick / 2, y: yOf(base) - 1, width: thick, height: 2 }));
        }
        if (!value) return;
        const x = xOf(i) - thick / 2;
        const y = yOf(base + value);
        const gap = n && base ? 2 : 0;
        const h = Math.max(0.5, yOf(base) - y - gap);
        const r = n === last ? Math.min(4, thick / 2, h) : 0;
        root.append(svg("path", {
          class: `bar c-${s.color}${partial && i === dates.length - 1 ? " partial" : ""}`,
          d: `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + thick - r}Q${x + thick},${y} ${x + thick},${y + r}V${y + h}Z`,
        }));
        base += value;
      });
    });
    dates.forEach((_, i) => {
      if (unvalued?.(i)) root.append(svg("circle", { class: `dot c-${series[0].color} partial`, cx: xOf(i), cy: yOf(0) - 4, r: Math.max(2, Math.min(3.5, thick / 2)) }));
    });
    // F13: over long ranges, a 7-day average carries the trend.
    if (trends && dates.length > LONG) {
      for (const values of trends) {
        for (const run of runs(weekly(values))) {
          root.append(svg("polyline", { class: `series trend c-${series[0].color}`, points: run.map((i) => `${xOf(i)},${yOf(weekly(values)[i])}`).join(" ") }));
        }
      }
      box.classList.add("long");
    }
    if (reference) {
      for (const run of runs(reference.values)) {
        const d = run.map((i) => `M${xOf(i) - slot / 2},${yOf(reference.values[i])}h${slot}`).join("");
        root.append(svg("path", { class: "refline", d }));
      }
    }
    dayLabels(root, dates, xOf, width, height);
    const text = (i) => {
      if (textOf) return `${shortDay(dates[i])}: ${textOf(i)}`;
      const parts = series.filter((s) => s.values[i] != null).map((s) => `${series.length > 1 ? `${s.name} ` : ""}${format(s.values[i])}`);
      if (parts.length && reference?.values[i] != null) parts.push(`${reference.name} ${format(reference.values[i])}`);
      return `${shortDay(dates[i])}: ${parts.join(", ") || "no data"}`;
    };
    hover(box, root, dates.length, xOf, text, width, MARGIN.top, height - MARGIN.bottom, sync);
  });
}

// The overview trace: one tick per day, the last 7 highlighted, dashed line at the prior average.
function traceChart({ dates, values, color, label, priorAverage, minSpan, format = (v) => show(v), recentDays = 7, bars = false, empty, unvalued }) {
  const height = 52;
  return responsive(height, (box, width) => {
    const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, height, role: "group", "aria-label": chartLabel(label, dates) });
    const present = known(values);
    const extent = [...present, ...(priorAverage != null ? [priorAverage] : [])];
    const [low, high] = bars ? [0, Math.max(...extent, 1)] : spread(Math.min(...extent), Math.max(...extent), minSpan);
    const slot = width / dates.length;
    const xOf = (i) => slot * (i + 0.5);
    const yOf = (v) => (high === low ? height / 2 : height - 6 - ((v - low) / (high - low)) * (height - 12));
    root.append(svg("rect", { class: "recent-window", x: slot * (dates.length - recentDays), y: 0, width: slot * recentDays, height }));
    if (bars) {
      values.forEach((v, i) => {
        const wide = Math.max(1, slot - 2);
        if (v !== null) root.append(svg("rect", { class: `bar c-${color}`, x: xOf(i) - wide / 2, width: wide, y: v ? yOf(v) : height - 7, height: v ? height - 6 - yOf(v) : 2, rx: v ? 1.5 : 0 }));
        else if (unvalued?.(i)) root.append(svg("circle", { class: `dot c-${color} partial`, cx: xOf(i), cy: height - 8, r: 2.5 }));
      });
    } else {
      for (const run of runs(values)) {
        if (run.length === 1) root.append(svg("circle", { class: `dot c-${color}`, cx: xOf(run[0]), cy: yOf(values[run[0]]), r: 3 }));
        else root.append(svg("polyline", { class: `series c-${color}`, points: run.map((i) => `${xOf(i)},${yOf(values[i])}`).join(" ") }));
      }
    }
    if (priorAverage != null) {
      root.append(svg("line", { class: "refline", x1: 0, x2: slot * (dates.length - recentDays), y1: yOf(priorAverage), y2: yOf(priorAverage) }));
    }
    box.replaceChildren(root);
    const text = (i) => `${shortDay(dates[i])}: ${values[i] == null ? (empty?.(i) || (bars ? "no activity" : "no data")) : format(values[i])}`;
    hover(box, root, dates.length, xOf, text, width, 0, height);
  });
}
