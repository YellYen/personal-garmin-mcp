"use strict";

const LB_PER_KG = 1 / 0.45359237;
const STALE_MS = 15 * 60 * 1000;
const view = document.getElementById("view");

function stored(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function store(key, value) {
  try { localStorage.setItem(key, value); } catch { /* the choice lasts until reload */ }
}

const state = {
  days: [7, 28, 90].includes(Number(stored("days", 28))) ? Number(stored("days", 28)) : 28,
  unit: stored("unit", "kg") === "lb" ? "lb" : "kg",
  exercise: stored("exercise", null),
  openActivities: new Set(),
  openWorkouts: new Map(),
};
const cache = new Map();
let loadedAt = null;
let target = null; // a card to scroll to once it has loaded

async function request(path) {
  const response = await fetch(path).catch(() => {
    throw new Error("The dashboard server is not running. Start it with .venv/bin/python web.py, then try again.");
  });
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) throw new Error(body?.error || "The server sent an unreadable reply. Try again.");
  return body;
}

const clock = (time) => time.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

function loaded(time) {
  loadedAt = time;
  document.getElementById("loaded").textContent = time ? `Loaded ${clock(time)}` : "";
}

function api(path) {
  if (!cache.has(path)) {
    const pending = request(path).then((body) => {
      if (!loadedAt) loaded(new Date());
      return body;
    });
    pending.catch(() => cache.delete(path)); // try again next time
    cache.set(path, pending);
  }
  return cache.get(path);
}

// Fetch everything again first, and only replace what is on screen if it all arrived.
async function refresh() {
  const problem = document.getElementById("problem");
  const paths = [...cache.keys()];
  announce("Refreshing");
  try {
    const bodies = await Promise.all(paths.map(request));
    cache.clear();
    paths.forEach((path, i) => cache.set(path, Promise.resolve(bodies[i])));
    problem.hidden = true;
    loaded(paths.length ? new Date() : null);
    await redraw();
    announce("Data refreshed");
  } catch (error) {
    problem.textContent = `Could not refresh. ${error.message}${loadedAt ? ` Still showing what was loaded at ${clock(loadedAt)}.` : ""}`;
    problem.hidden = false;
  }
}

// Parts

const slug = (title) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const card = (title, ...children) => el("section", { id: title && slug(title) }, title && el("h2", {}, title), ...children);
const note = (text) => el("p", { class: "note" }, text);
const muted = (text) => el("p", { class: "muted" }, text);
const legend = (...items) =>
  el("div", { class: "legend" }, items.map(([color, name]) => el("span", {}, el("i", { class: color === "dashed" ? "dashed" : `c-${color}` }), name)));

// With `stack`, each row becomes a labelled block on a narrow screen. The roles keep it
// a table for screen readers once CSS changes how it is displayed.
function table(headers, rows, label = "Table", stack = "") {
  const role = (name) => (stack ? name : undefined);
  const cell = (value, i) => el("td", { role: role("cell"), class: value === "–" ? "blank" : undefined, "data-label": stack && i ? headers[i] : undefined }, value ?? "–");
  return el("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": label }, el("table", { class: stack ? `stack ${stack}` : undefined, role: role("table") },
    el("thead", { role: role("rowgroup") }, el("tr", { role: role("row") }, headers.map((h) => el("th", { scope: "col", role: role("columnheader") }, h)))),
    el("tbody", { role: role("rowgroup") }, rows.map((row) => (row instanceof Node ? row : el("tr", { role: role("row") }, row.map(cell)))))));
}

const asTable = (headers, rows) => el("details", {}, el("summary", {}, "Show as table"), table(headers, rows));

function scrollToTarget() {
  const found = target && document.getElementById(target);
  if (found) found.scrollIntoView();
}

// A part of a page that loads on its own, so one failure does not blank the rest.
function part(paths, title, render) {
  const holder = el("div", {}, card(title, muted("Loading…")));
  Promise.all([paths].flat().map(api))
    .then((data) => {
      holder.replaceChildren(...[render(...data)].flat(2).filter(Boolean));
      // Again once the charts above the card have their height.
      requestAnimationFrame(() => requestAnimationFrame(scrollToTarget));
    })
    .catch((error) => holder.replaceChildren(el("section", { class: "error" }, el("h2", {}, title), el("p", {}, error.message),
      el("button", { class: "link", type: "button", onclick: () => redraw() }, "Try again"))));
  return holder;
}

// The days of the range ending today, as the server counts them.
function lastDays(count) {
  const days = [];
  const today = new Date();
  for (let back = count - 1; back >= 0; back--) {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - back);
    days.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`);
  }
  return days;
}

const column = (records, dates, key) => dates.map((d) => records?.[d]?.[key] ?? null);
const has = (values) => values.some((v) => v !== null);
const words = (name) => (name || "unknown").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
// Notes from the server carry ISO dates; show them like every other date.
const plain = (text) => (text || "").replace(/\d{4}-\d\d-\d\d/g, shortDay);
const mean = (values) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);

function duration(minutes) {
  if (minutes === null || minutes === undefined) return "–";
  const m = Math.round(minutes);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
}
const HOUR_STEPS = [30, 60, 120, 180, 240, 360];
const hourTick = (minutes) => `${show(minutes / 60)} h`;

const inUnit = (kg) => (kg === null || kg === undefined ? null : state.unit === "lb" ? kg * LB_PER_KG : kg);

function weight(set) {
  if (state.unit === "lb" && set.lb) return `${show(set.lb)} lb`;
  if (set.kg) return `${show(inUnit(set.kg))} ${state.unit}`;
  return set.weight || "–";
}

// Per day totals from the activity list. A day with nothing recorded is null, not zero.
function byDate(activities, dates, key) {
  return dates.map((day) => {
    const rows = activities.filter((a) => a.date === day);
    if (!rows.length) return null;
    if (!key) return rows.length;
    const found = rows.map((a) => a[key]).filter((v) => v !== undefined);
    return found.length ? found.reduce((a, b) => a + b, 0) : null;
  });
}

// Overview

const hoursText = (hours) => duration(hours === null || hours === undefined ? null : hours * 60);
const HOURS = { minSpan: 2, steps: [1, 2, 3], format: hoursText, axisFormat: (v) => `${show(v)} h` };
const MEASURES = [
  { key: "sleep_score", name: "Sleep score", detail: "Garmin, 0–100", color: "violet", minSpan: 20, card: "Sleep score" },
  { key: "sleep_hours", name: "Sleep", detail: "time asleep", color: "violet", minSpan: 2, card: "Hours asleep", format: hoursText },
  { key: "hrv", name: "HRV", detail: "ms, overnight", color: "aqua", minSpan: 15, card: "HRV" },
  { key: "resting_hr", name: "Resting heart rate", detail: "bpm", color: "blue", minSpan: 8, card: "Resting heart rate" },
  { key: "stress", name: "Stress", detail: "daily average, 0–100", color: "orange", minSpan: 15, card: "Stress" },
  { key: "body_battery_high", name: "Body Battery high", detail: "energy reserve, 0–100", color: "green", minSpan: 30, card: "Body Battery" },
  { key: "body_battery_low", name: "Body Battery low", detail: "", color: "green", minSpan: 30, card: "Body Battery" },
];

function changeText(change, percent, format = (v) => show(v)) {
  if (change === null || change === undefined) return "–";
  if (change === 0) return "no change";
  return `${change > 0 ? "▲" : "▼"} ${format(Math.abs(change))}${percent ? ` (${Math.abs(percent)}%)` : ""}`;
}

// How far the week sits from the earlier average, in units of how much a week's average
// normally moves. That is estimated from single days: their spread over the root of the count.
function distance(metric, earlier, recent) {
  if (!metric || metric === "not available" || metric.low_coverage || metric.change === undefined) return null;
  const values = earlier.filter((v) => v !== null);
  const count = recent.filter((v) => v !== null).length;
  if (values.length < 2 || !count) return null;
  const average = mean(values);
  const deviation = Math.sqrt(values.reduce((sum, v) => sum + (v - average) ** 2, 0) / (values.length - 1));
  return deviation ? metric.change / (deviation / Math.sqrt(count)) : null;
}

const MOVED = 2;
const usual = (z) => (z === null ? "" : Math.abs(z) < MOVED ? "Within your usual range" : z > 0 ? "Higher than usual" : "Lower than usual");

// A real table, so each number is announced with its row and column.
function ledger(columns, dates, rows, className = "") {
  const range = `${shortDay(dates[0])} to ${shortDay(dates[dates.length - 1])}`;
  return el("table", { class: `ledger ${className}`, role: "table" },
    el("thead", { role: "rowgroup" }, el("tr", { role: "row" },
      ["Measure", ...columns, "Change"].map((c, i) => el("th", { scope: "col", role: "columnheader", class: i === 0 ? "name" : undefined }, c)),
      el("th", { scope: "col", role: "columnheader", class: "trace" }, el("i", { class: "swatch-recent" }), `Last 7 days within ${range}`))),
    el("tbody", { role: "rowgroup" }, rows));
}

function ledgerRow({ name, href, detail, columns, latest, now, before, change, trace, verdict, flag }) {
  const cell = (label, className, value) => el("td", { role: "cell", class: className, "data-label": label }, value);
  return el("tr", { role: "row" },
    el("th", { scope: "row", role: "rowheader", class: "name" },
      href ? el("a", { href }, name) : name, detail && el("small", {}, detail),
      verdict && el("small", { class: verdict.startsWith("Within") ? undefined : "moved" }, verdict),
      flag && el("small", {}, el("span", { class: "flag" }, flag))),
    latest !== undefined && cell("Latest", "big", latest),
    cell(columns.at(-2), "big", now), cell(columns.at(-1), "big prior", before), cell("Change", "prior", change),
    cell("", "trace", trace));
}

function overview() {
  return [part(["/api/trends", "/api/activities?days=36"], "Last 7 days", (data, recorded) => {
    const at = Object.fromEntries(data.daily.columns.map((name, i) => [name, i]));
    const rows = data.daily.rows;
    const dates = rows.map((r) => r[0]);
    const columns = ["Latest", "Last 7", "Prior 28"];
    const moved = [];

    const health = MEASURES.map((measure) => {
      const { key, name, detail, color, minSpan, format = (v) => show(v) } = measure;
      const href = `#recovery:${slug(measure.card)}`;
      const m = data.metrics[key];
      if (!m || m === "not available") return ledgerRow({ name, href, detail: "Not available", columns, latest: "–", now: "–", before: "–", change: "–" });
      // Sleep and HRV are complete for today; the rest end yesterday.
      const nightly = ["sleep_score", "sleep_hours", "hrv"].includes(key);
      const end = nightly ? dates.length : dates.length - 1;
      const window = rows.slice(Math.max(0, end - 35), end);
      const values = window.map((r) => r[at[key]]);
      const z = distance(m, values.slice(0, -7), values.slice(-7));
      if (z !== null && Math.abs(z) >= MOVED) moved.push({ z, text: `${name} ${z > 0 ? "higher" : "lower"}`, href });
      const last = values.findLastIndex((v) => v !== null);
      const day = last < 0 ? null : window[last][0];
      return ledgerRow({
        name, href, detail, columns,
        latest: day ? [format(values[last]), el("small", {}, day === lastDays(1)[0] ? "Today" : shortDay(day))] : "–",
        now: format(m.last_7d), before: format(m.prior_28d),
        change: changeText(m.change, m.change_pct, format),
        verdict: usual(z),
        flag: m.low_coverage && `Low coverage: ${m.days_with_data} days`,
        trace: traceChart({ dates: window.map((r) => r[0]), values, color, label: name, priorAverage: m.prior_28d, minSpan, format }),
      });
    });

    moved.sort((a, b) => Math.abs(b.z) - Math.abs(a.z));
    const summary = el("p", { class: "summary" }, moved.length
      ? ["Furthest from your usual this week: ", ...moved.slice(0, 3).flatMap((m, i) => [i ? ", " : "", el("a", { href: m.href }, m.text)]), "."]
      : "Nothing with enough data is far from your usual this week.");

    const base = data.hrv_baseline;
    const healthDates = lastDays(35);
    const sections = [card("Last 7 days",
      summary,
      muted("Against the 4 weeks before. Dashed lines are the earlier average."),
      ledger(columns, healthDates, health, "with-latest"),
      note("Higher or lower than usual means the 7-day average moved about twice as far as a week's average normally does, judged from how much your single days vary. It is a rough guide."),
      base && note(`Garmin's HRV status: ${(base.status || "not available").toLowerCase().replace(/_/g, " ")}. Garmin's own weekly average is ${show(base.weekly_avg)} ms, worked out its own way, so it can differ from Last 7 above. Your Garmin baseline is ${show(base.baseline_low)}–${show(base.baseline_high)} ms.`),
      note(`Sleep and HRV: ${plain(data.windows.sleep_and_hrv)}. Everything else: ${plain(data.windows.everything_else)}.`))];

    const training = data.training;
    const workDates = lastDays(36).slice(0, -1);
    const totals = [
      { key: "sessions", name: "Sessions", field: null },
      { key: "minutes", name: "Time", field: "minutes", format: duration },
      { key: "load", name: "Training load", field: "load", detail: "Garmin's measure of effort" },
      { key: "active_sets", name: "Sets", field: "active_sets" },
      { key: "reps", name: "Reps", field: "reps" },
    ];
    const worked = byDate(recorded.activities, workDates);
    const weekly = ["Last 7", "Weekly avg"];
    const thin = training.prior_weekly_avg.sessions < 1 && "Few earlier sessions";
    sections.push(card("Training",
      muted("This week's totals against an average week of the 4 before."),
      ledger(weekly, workDates, totals.map(({ key, name, field, detail, format = (v) => show(v) }) => {
        const now = training.last_7d[key];
        const before = training.prior_weekly_avg[key];
        const percent = before ? Math.round(((now - before) / before) * 100) : null;
        return ledgerRow({
          name, detail, columns: weekly, now: format(now), before: format(before),
          change: changeText(Math.round((now - before) * 10) / 10, percent, format),
          flag: key === "sessions" && thin,
          trace: traceChart({ dates: workDates, values: byDate(recorded.activities, workDates, field), color: "blue", label: `${name} per day`, bars: true, format,
            empty: (i) => worked[i] && `activity, no ${name.toLowerCase()} recorded`, unvalued: field === "load" ? (i) => Boolean(worked[i]) : undefined }),
        });
      })),
      note("A day without an activity may be rest or an unrecorded session.")));

    const source = data.strength_exercises;
    if (source.source === "garmin") sections.push(card("Strength data", el("p", {}, `Source: Garmin. ${source.source_reason || ""}`)));
    else if (source.garmin_strength_without_everfit_log?.length) {
      sections.push(note(`Strength sessions with no Everfit log (Garmin data used): ${source.garmin_strength_without_everfit_log.map(shortDay).join(", ")}.`));
    }
    return sections;
  })];
}

// Sleep and recovery

function measureCard(title, help, dates, values, chart, extra, headers, rows) {
  if (!has(values)) return card(title, muted("No data in this range. Try a longer one."));
  return card(title, help && note(help), chart, extra,
    asTable(headers || ["Date", title], rows || dates.map((d, i) => [shortDay(d), show(values[i])]).reverse()));
}

function missingNote(report) {
  if (report.available === false) return note(plain(report.note));
  const missing = report.missing_dates?.length;
  return missing && note(missing === 1 ? "1 day without data is left blank." : `${missing} days without data are left blank.`);
}

function recovery() {
  const dates = lastDays(state.days);
  return [
    part(`/api/sleep?days=${state.days}`, "Sleep", (data) => {
      const get = (key) => column(data.days, dates, key);
      // Awake time is not sleep, so it stays out of the bar that is compared with need.
      const stages = [["Deep", "deep_min", "blue"], ["Light", "light_min", "aqua"], ["REM", "rem_min", "violet"]]
        .map(([name, key, color]) => ({ name, color, values: get(key) }));
      const awake = get("awake_min");
      const need = get("need_hours").map((h) => (h === null ? null : h * 60));
      const hours = get("hours");
      const minutes = hours.map((h) => (h === null ? null : h * 60));
      const score = get("score");
      return [
        card("Sleep stages",
          has(hours)
            ? [barChart({ dates, series: stages, label: "Sleep stages", reference: { name: "Need", values: need }, height: 240, format: duration, axisFormat: hourTick, steps: HOUR_STEPS }),
              legend(...stages.map((s) => [s.color, s.name]), ["dashed", "Sleep need"]),
              asTable(["Date", "Asleep", "Need", "Deep", "Light", "REM", "Awake", "Score"], dates.map((d, i) => [shortDay(d),
                duration(minutes[i]), duration(need[i]), ...stages.map((s) => duration(s.values[i])), duration(awake[i]), show(score[i])]).reverse())]
            : muted("No data in this range. Try a longer one."),
          missingNote(data)),
        el("div", { class: "grid" },
          measureCard("Sleep score", "Garmin's 0–100 rating of the night.", dates, score,
            lineChart({ dates, values: score, color: "violet", label: "Sleep score", minSpan: 20 })),
          measureCard("Hours asleep", null, dates, hours,
            lineChart({ dates, values: hours, color: "violet", label: "Hours asleep", ...HOURS }), null,
            ["Date", "Asleep"], dates.map((d, i) => [shortDay(d), hoursText(hours[i])]).reverse()),
          measureCard("Awake during the night", null, dates, awake,
            barChart({ dates, series: [{ name: "Awake", color: "orange", values: awake }], label: "Minutes awake", height: 180, trends: [awake] }), dates.length > 45 && note("Line: average of the 7 nights up to each day."),
            ["Date", "Awake"], dates.map((d, i) => [shortDay(d), duration(awake[i])]).reverse())),
      ];
    }),
    part(`/api/recovery?days=${state.days}`, "Recovery", (data) => {
      const hrvDays = data.hrv.days;
      const daily = data.daily.days;
      const hrv = column(hrvDays, dates, "hrv");
      const band = { low: column(hrvDays, dates, "baseline_low"), high: column(hrvDays, dates, "baseline_high") };
      const today = "The last point is today, still filling up.";
      const simple = (title, key, color, minSpan, help, partial) => {
        const values = column(daily, dates, key);
        return measureCard(title, help, dates, values,
          lineChart({ dates, values, color, label: title, minSpan, partial }), partial && values.at(-1) !== null && note(today));
      };
      const high = column(daily, dates, "body_battery_high");
      const low = column(daily, dates, "body_battery_low");
      const range = dates.map((_, i) => (high[i] === null || low[i] === null ? null : high[i] - low[i]));
      return [el("div", { class: "grid" },
        measureCard("HRV", "Variation between heartbeats overnight, in milliseconds.", dates, hrv,
          lineChart({ dates, values: hrv, color: "aqua", label: "HRV", band, minSpan: 15 }),
          [has(band.low) && legend(["aqua", "Overnight HRV (shaded: your Garmin baseline)"]), missingNote(data.hrv)],
          ["Date", "HRV", "Baseline low", "Baseline high"],
          dates.map((d, i) => [shortDay(d), show(hrv[i]), show(band.low[i]), show(band.high[i])]).reverse()),
        simple("Resting heart rate", "resting_hr", "blue", 8, "Beats per minute."),
        simple("Stress", "stress", "orange", 15, "Garmin's 0–100 daily average, worked out from heart rate variability.", true),
        measureCard("Body Battery", "Garmin's 0–100 estimate of your energy reserve. Each bar runs from the day's low to its high.", dates, high,
          barChart({ dates, series: [{ name: "Range", color: "green", values: range }], floor: low, partial: true, label: "Body Battery low to high", trends: [high, low],
            textOf: (i) => (range[i] === null ? "no data" : `${show(low[i])} to ${show(high[i])}`) }),
          [high.at(-1) !== null && note("The faded bar is today, still filling up."), dates.length > 45 && note("Lines: 7-day averages of the high and the low.")],
          ["Date", "High", "Low", "Charged", "Drained"],
          dates.map((d, i) => [shortDay(d), show(high[i]), show(low[i]), show(daily?.[d]?.body_battery_charged), show(daily?.[d]?.body_battery_drained)]).reverse())),
        missingNote(data.daily)];
    }),
  ];
}

// Load and recovery: training on a day, beside the night that followed it.

function load() {
  const dates = lastDays(state.days);
  const paths = [`/api/activities?days=${state.days}`, `/api/sleep?days=${state.days}`, `/api/recovery?days=${state.days}`];
  return [part(paths, "Training and the night after", (activities, sleep, recovered) => {
    const effort = byDate(activities.activities, dates, "load");
    const trained = byDate(activities.activities, dates);
    // Garmin dates a night by the morning it ends, so the night after day i is dated i + 1.
    const after = (records, key) => dates.map((_, i) => (i + 1 < dates.length ? records?.[dates[i + 1]]?.[key] ?? null : null));
    const hrv = after(recovered.hrv.days, "hrv");
    const score = after(sleep.days, "score");
    const hours = after(sleep.days, "hours");

    const sync = [];
    const row = (title, values, chart) => el("div", { class: "stacked" }, el("h3", {}, title),
      has(values) ? chart : muted("No data in this range."));
    const charts = card("Training and the night after",
      muted("Each column is one day: the training done, then the night that followed. Today has no night yet."),
      row("Training load", effort, barChart({ dates, series: [{ name: "Load", color: "blue", values: effort }], label: "Training load", height: 130, sync,
        unvalued: (i) => effort[i] === null && Boolean(trained[i]),
        textOf: (i) => (effort[i] === null ? (trained[i] ? "activity without a load value" : "no recorded activity") : `load ${show(effort[i], 0)}`) })),
      row("HRV that night (ms)", hrv, lineChart({ dates, values: hrv, color: "aqua", label: "HRV the following night", minSpan: 15, height: 130, sync })),
      row("Sleep score that night", score, lineChart({ dates, values: score, color: "violet", label: "Sleep score the following night", minSpan: 20, height: 130, sync })),
      row("Hours asleep that night", hours, lineChart({ dates, values: hours, color: "violet", label: "Sleep the following night", height: 130, sync, ...HOURS })),
      asTable(["Date", "Load", "HRV after", "Sleep score after", "Asleep after"],
        dates.map((d, i) => [shortDay(d), show(effort[i], 0), show(hrv[i]), show(score[i]), hoursText(hours[i])]).reverse()));

    const nights = (values, didTrain) => values.filter((v, i) => v !== null && Boolean(trained[i]) === didTrain);
    const compare = (values, didTrain, format) => {
      const found = nights(values, didTrain);
      return found.length < 4 ? `Too few (${found.length})` : `${format(mean(found))} (${found.length} nights)`;
    };
    const summary = card("After training days and other days",
      table(["Next night", "After a recorded activity", "After no recorded activity"], [
        ["HRV (ms)", hrv, (v) => show(v)], ["Sleep score", score, (v) => show(v)], ["Time asleep", hours, hoursText],
      ].map(([name, values, format]) => [name, compare(values, true, format), compare(values, false, format)]), "Averages by kind of day", "compare"),
      note("This shows what happened together, not what caused it. A day without an activity may be rest or an unrecorded session."));
    return [summary, charts];
  })];
}

// Sets, shared by workouts and activities

function setsTable(sets) {
  const rest = sets.some((s) => s.rest_sec);
  const time = sets.some((s) => s.sec);
  const name = (s) => `${words(s.exercise)}${s.section ? ` (${words(s.section).toLowerCase()})` : ""}`;
  const found = table(["Exercise", "Set", "Reps", "Weight", ...(time ? ["Seconds"] : []), ...(rest ? ["Rest (s)"] : [])],
    sets.map((s) => [
      name(s), s.set,
      s.reps === undefined ? "–" : `${s.reps}${s.each_side ? " each side" : ""}`, weight(s),
      ...(time ? [s.sec ?? "–"] : []), ...(rest ? [s.rest_sec ?? "–"] : []),
    ]), "Sets", "sets");
  // Narrow screens show each exercise name once, above its sets.
  found.querySelectorAll("tbody tr").forEach((row, i) => { if (i && name(sets[i]) === name(sets[i - 1])) row.classList.add("same"); });
  return found;
}

// Strength

const weekday = (day) => parseDay(day).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

// Weight times reps over the session, in the chosen unit. Reps logged per side count for both sides.
function sessionTotal(sets) {
  return sets.reduce((total, s) => {
    if (!s.kg || typeof s.reps !== "number") return total;
    const load = state.unit === "lb" && s.lb ? s.lb : inUnit(s.kg);
    return total + load * s.reps * (s.each_side ? 2 : 1);
  }, 0);
}

function exerciseHistory(workouts) {
  const found = new Map();
  for (const workout of workouts) {
    for (const set of workout.sets) {
      if (!found.has(set.exercise)) found.set(set.exercise, { days: new Map(), working: false });
      const exercise = found.get(set.exercise);
      if (set.section !== "warm_up") exercise.working = true;
      const day = exercise.days.get(workout.date) || { sets: 0, reps: 0, maxKg: null, volumeKg: 0, eachSide: false };
      day.sets += 1;
      day.eachSide ||= !!set.each_side;
      if (typeof set.reps === "number") day.reps += set.reps;
      if (set.kg) {
        day.maxKg = Math.max(day.maxKg || 0, set.kg);
        if (typeof set.reps === "number") day.volumeKg += set.kg * set.reps;
      }
      exercise.days.set(workout.date, day);
    }
  }
  return found;
}

function progress(history) {
  const total = (n) => [...history.get(n).days.values()].reduce((sum, d) => sum + d.volumeKg, 0);
  const lifted = (n) => [...history.get(n).days.values()].some((d) => d.maxKg);
  const names = [...history.keys()];
  // Working lifts by total volume come first; warm-up drills last.
  const groups = [
    ["Lifts with weight", names.filter((n) => history.get(n).working && lifted(n))],
    ["Without weight", names.filter((n) => history.get(n).working && !lifted(n))],
    ["Warm-up only", names.filter((n) => !history.get(n).working)],
  ].map(([title, list]) => [title, list.sort((a, b) => total(b) - total(a) || a.localeCompare(b))]).filter(([, list]) => list.length);
  if (!history.has(state.exercise)) state.exercise = groups[0][1][0];

  const body = el("div");
  const draw = () => {
    const byDay = history.get(state.exercise).days;
    // Points are training days, not calendar days.
    const dates = [...byDay.keys()].sort();
    const days = dates.map((d) => byDay.get(d));
    const weighted = days.some((d) => d.maxKg);
    const chart = (title, values, draw_) => el("div", {}, el("h3", {}, title), has(values) ? draw_(values) : muted("Not recorded."));
    const bars = (title, values, digits = 1) => chart(title, values, (v) =>
      barChart({ dates, series: [{ name: title, color: "blue", values: v }], label: title, height: 180, format: (x) => show(x, digits) }));
    body.replaceChildren(
      el("div", { class: "grid" },
        weighted
          ? chart(`Top weight (${state.unit})`, days.map((d) => inUnit(d.maxKg)), (values) =>
            lineChart({ dates, values, color: "blue", label: "Top weight", minSpan: state.unit === "lb" ? 20 : 10 }))
          : bars("Sets", days.map((d) => d.sets)),
        weighted ? bars(`Volume (${state.unit} × reps)`, days.map((d) => (d.volumeKg ? inUnit(d.volumeKg) : null)), 0)
          : bars("Reps", days.map((d) => d.reps || null))),
      note(`One point or bar per session.${days.some((d) => d.eachSide) ? " Reps and volume are per side." : ""}`),
      asTable(["Date", "Sets", "Reps", `Top weight (${state.unit})`, `Volume (${state.unit})`],
        dates.map((d, i) => [shortDay(d), days[i].sets, days[i].reps || "–", show(inUnit(days[i].maxKg)), days[i].volumeKg ? show(inUnit(days[i].volumeKg), 0) : "–"]).reverse()));
  };
  const picker = el("select", { "aria-label": "Exercise", onchange: (e) => { state.exercise = e.target.value; store("exercise", state.exercise); draw(); } },
    groups.map(([title, list]) => el("optgroup", { label: title },
      list.map((n) => el("option", { value: n, selected: n === state.exercise }, `${words(n)} (${history.get(n).days.size})`)))));
  draw();
  return card("Progress by exercise", picker, body);
}

function strength() {
  return [part(`/api/strength?days=${state.days}`, "Strength", (data) => {
    if (data.available === false) return card("Strength", el("p", {}, plain(data.note)), note("Try a longer range."));
    const workouts = [...data.workouts].reverse();
    return [
      progress(exerciseHistory(data.workouts)),
      card("Workouts", note("From Everfit. Only sets ticked as done are counted. Total lifted is weight × reps, counting both sides for each-side sets; sets without a weight add nothing."), workouts.map((w, i) => {
        const key = `${w.date} ${w.time} ${w.title}`;
        const total = sessionTotal(w.sets);
        const details = el("details", { class: "workout", open: state.openWorkouts.get(key) ?? i === 0 },
          el("summary", {}, el("strong", {}, weekday(w.date)),
            total ? `  ${show(total, 0)} ${state.unit} lifted` : "  No weight recorded",
            el("span", { class: "muted" }, `  ${w.sets.length} sets${w.minutes ? `, ${duration(w.minutes)}` : ""}${w.status === "in_progress" ? ", in progress" : ""}`)),
          setsTable(w.sets),
          w.sets_not_ticked && note(`${w.sets_not_ticked} sets were not ticked and are left out.`));
        details.addEventListener("toggle", () => state.openWorkouts.set(key, details.open));
        return details;
      })),
    ];
  })];
}

// Activities and fitness

const FACTORS = { rhr: "Resting heart rate", bmi: "BMI", vigorousDaysAvg: "Hard days per week", vigorousMinutesAvg: "Hard minutes per week" };
const factor = (name) => FACTORS[name] || words(name.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase());
const stat = (name, value) => el("div", {}, el("div", { class: "note" }, name), el("div", { class: "big" }, value));

function activityDetail(data) {
  if (data.available === false) return note(data.note);
  const facts = [["Max heart rate", data.max_hr], ["Calories", data.calories], ["Aerobic effect (0–5)", data.aerobic_te],
    ["Anaerobic effect (0–5)", data.anaerobic_te], ["Body Battery change", data.body_battery_change], ["Sets", data.active_sets], ["Reps", data.reps]]
    .filter(([, v]) => v !== undefined);
  return el("div", {},
    el("div", { class: "stats" }, facts.map(([name, v]) => stat(name, show(v)))),
    (data.aerobic_te !== undefined || data.anaerobic_te !== undefined) && note("Effect is Garmin's rating of how much the session trained your endurance (aerobic) and short hard efforts (anaerobic)."),
    data.source && note(data.source === "everfit" ? `Sets from Everfit: ${data.workout || "workout"}.` : `Source: Garmin. ${data.source_reason || ""}`),
    data.sets_note && note(data.sets_note),
    data.mismatch && note(`${data.mismatch_note} ${data.mismatch.join("; ")}`),
    data.sets?.length ? setsTable(data.sets) : null);
}

function activityRows(activities) {
  return [...activities].sort((a, b) => `${b.date}${b.time}`.localeCompare(`${a.date}${a.time}`)).flatMap((a) => {
    const holder = el("div", { class: "detail-body" });
    const detail = el("tr", { class: "detail", role: "row", hidden: true }, el("td", { role: "cell", colspan: "7" }, holder));
    const button = el("button", { class: "link", type: "button", "aria-expanded": "false" }, words(a.type));
    const setOpen = (open) => {
      detail.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      if (open) state.openActivities.add(a.id);
      else state.openActivities.delete(a.id);
      if (!open || holder.dataset.loaded) return;
      holder.textContent = "Loading…";
      api(`/api/activity?id=${encodeURIComponent(a.id)}`)
        .then((data) => { holder.dataset.loaded = "1"; holder.replaceChildren(activityDetail(data)); })
        .catch((error) => { holder.textContent = error.message; });
    };
    button.addEventListener("click", () => setOpen(detail.hidden));
    if (state.openActivities.has(a.id)) setOpen(true);
    const cell = (label, value, className) => el("td", { role: "cell", class: className, "data-label": label }, value);
    const row = el("tr", { role: "row" },
      cell(undefined, `${a.date ? shortDay(a.date) : "–"} ${a.time || ""}`), cell(undefined, button, "left"),
      cell("Time", duration(a.minutes)), cell("Distance", a.km ? `${show(a.km, 2)} km` : "–"),
      cell("Avg HR", show(a.avg_hr)), cell("Load", show(a.load, 0)), cell("Sets", show(a.active_sets)));
    return [row, detail];
  });
}

function fitnessCards(data) {
  const sports = typeof data.vo2_max === "object" ? Object.entries(data.vo2_max) : [];
  const vo2 = sports.length
    ? sports.map(([sport, v]) => el("div", {},
      stat(sport === "running_or_general" ? "Running or general" : words(sport), show(v.latest)),
      note(`Updated ${shortDay(v.last_updated)}`),
      v.changes.length > 1 && asTable(["Changed on", "VO2 max"], [...v.changes].reverse().map(([d, x]) => [shortDay(d), show(x)]))))
    : muted("Not available. VO2 max appears after a qualifying activity.");
  const now = data.fitness_age.now;
  const before = data.fitness_age["28_days_ago"];
  const age = typeof now === "object"
    ? [el("div", { class: "stats" }, [["Now", now.fitness_age], ["28 days ago", before?.fitness_age], ["Your age", now.actual_age], ["Achievable", now.achievable]]
      .map(([name, v]) => stat(name, show(v)))),
    now.components && table(["Factor", "Value", "Target"], Object.entries(now.components).map(([name, c]) =>
      [`${factor(name)}${c.stale ? " (outdated)" : ""}`, show(c.value), show(c.target)]), "Fitness age factors")]
    : muted("Not available for your device yet.");
  return el("div", { class: "grid" },
    card("VO2 max", note("Oxygen your body can use, in ml per kg per minute. Changes over the last 90 days; it only updates after qualifying activities. The range above does not change it."),
      el("div", { class: "stats" }, vo2)),
    card("Fitness age", note("Garmin's latest estimate from your activity and body measures. The range above does not change it."), age));
}

function activities() {
  return [
    part("/api/fitness?days=90", "Fitness", fitnessCards),
    part(`/api/activities?days=${state.days}`, "Activities", (data) => card(`Activities (${data.count})`,
      data.count
        ? [note("Select an activity type to see its details and sets. Load is Garmin's measure of effort."),
          el("div", { class: "activities" }, table(["Date", "Type", "Time", "Distance", "Avg HR", "Load", "Sets"], activityRows(data.activities), "Activities", "activity-list"))]
        : muted("No activities in this range. Try a longer one."))),
  ];
}

// Pages

const PAGES = { overview, recovery, load, strength, activities };

function showPage({ arriving = true } = {}) {
  const [hash, anchor] = location.hash.slice(1).split(":");
  const name = Object.hasOwn(PAGES, hash) ? hash : "overview";
  target = (arriving && anchor) || null;
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${name}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.getElementById("range").hidden = name === "overview";
  document.getElementById("unit").hidden = name !== "strength" && name !== "activities";
  for (const b of document.querySelectorAll("#range button")) b.setAttribute("aria-pressed", String(Number(b.dataset.days) === state.days));
  for (const b of document.querySelectorAll("#unit button")) b.setAttribute("aria-pressed", String(b.dataset.unit === state.unit));
  resizer.disconnect();
  view.replaceChildren(...PAGES[name]());
}

// Redraw the same page without jumping back to the top.
async function redraw() {
  const y = window.scrollY;
  view.style.minHeight = `${view.offsetHeight}px`;
  showPage({ arriving: false });
  await Promise.allSettled([...cache.values()]);
  requestAnimationFrame(() => {
    window.scrollTo(0, y);
    view.style.minHeight = "";
  });
}

document.getElementById("range").addEventListener("click", (event) => {
  const days = Number(event.target.dataset.days);
  if (days) { state.days = days; store("days", days); redraw(); }
});
document.getElementById("unit").addEventListener("click", (event) => {
  const unit = event.target.dataset.unit;
  if (unit) { state.unit = unit; store("unit", unit); redraw(); }
});
document.getElementById("refresh").addEventListener("click", refresh);
// A tab left open overnight must not show yesterday's data under today's dates.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || !loadedAt) return;
  if (Date.now() - loadedAt > STALE_MS || loadedAt.toDateString() !== new Date().toDateString()) refresh();
});
const bar = document.querySelector(".bar-top");
new ResizeObserver(() => document.documentElement.style.setProperty("--bar", `${bar.offsetHeight}px`)).observe(bar);
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  showPage();
});
showPage();
