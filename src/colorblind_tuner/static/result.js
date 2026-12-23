"use strict";

// Draws the result page. Marks differ by shape and position, never by color alone.
function make(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function tile(item) {
  const box = make("div", "tile", make("div", "tile-label", item.label),
    make("div", "tile-value", item.value));
  if (item.levels) {
    box.append(make("div", "levels", ...item.levels.map((name) =>
      make("div", name === item.level ? "level here" : "level", name))));
  }
  if (item.note) box.append(make("div", "tile-note", item.note));
  return box;
}

function placed(className, share) {
  const node = make("div", className);
  node.style.left = `${share * 100}%`;
  return node;
}

function track(top, marks) {
  return make("div", "track", placed("limit", 1 / top), ...marks);
}

function scale(top) {
  const step = Math.max(1, Math.ceil(top / 6));
  const axis = make("div", "axis");
  for (let value = 0; value <= top; value += step) {
    const tick = placed("tick", value / top);
    tick.textContent = value;
    axis.append(tick);
  }
  return make("div", "", axis, make("div", "axis-name", "Times the normal limit"));
}

function row(item, plot) {
  return make("div", "row",
    make("div", "row-head", make("strong", "", item.name), make("span", "", item.note)),
    plot,
    make("div", "row-text", item.text));
}

function legend(...entries) {
  return make("div", "legend", ...entries.map(([key, text]) =>
    make("span", "", make("i", `key ${key}`), text)));
}

function card(title, explanation, ...content) {
  return make("section", "card", make("h3", "", title), make("p", "", explanation), ...content);
}

function beforeAfter(item, top) {
  const off = placed("dot off", item.off / top);
  if (item.on === null) return track(top, [off]);
  const link = placed("link", Math.min(item.off, item.on) / top);
  link.style.width = `${Math.abs(item.off - item.on) / top * 100}%`;
  return track(top, [link, off, placed("dot on", item.on / top)]);
}

function comparisonCard(rows, top) {
  const plots = rows.map((item) => {
    return row(item, beforeAfter(item, top));
  });
  return card("Before and after the filter",
    "The smallest color difference you could see. Further left is better, and 1 is the "
      + "edge of normal.",
    legend(["off", "Without filter"], ["on", "With filter"], ["edge", "Normal limit"]),
    ...plots, scale(top));
}

function baselineCard(rows, top) {
  const plots = rows.map((item) => {
    const bar = make("div", "bar");
    bar.style.width = `${item.value / top * 100}%`;
    return row(item, track(top, [bar]));
  });
  return card("Your starting point",
    "Your first scores, with no filter. A shorter bar is better. Past the dashed line is "
      + "outside the normal range.",
    legend(["edge", "Normal limit"]), ...plots, scale(top));
}

function pairRow(name, count, total) {
  const marks = Array.from({ length: total }, (_, index) =>
    make("i", index < count ? "key on" : "key off"));
  return make("div", "pair", make("strong", "", name), make("span", "marks", ...marks),
    make("span", "", `${count} of ${total}`));
}

function pairCard(pair) {
  const rows = [pairRow("Without filter", pair.off, pair.total)];
  if (pair.on !== null) rows.push(pairRow("With filter", pair.on, pair.total));
  return card("Telling two close shades apart",
    `Shades just closer than you could tell apart without a filter, ${pair.total} tries each. `
      + `Guessing gets about ${pair.guess} right. This is a short check, so a gap of two or three `
      + "can be luck.",
    legend(["on", "Right"], ["off", "Missed"]), ...rows);
}

// No change sits in the middle: better goes right, worse goes left.
function triedCard(tried) {
  const reach = Math.max(1, ...tried.rows.map((item) => Math.abs(item.gain)));
  const plots = tried.rows.map((item) => {
    const middle = placed("limit", 0.5);
    const dot = placed(item.harmed ? "dot off" : "dot on", 0.5 + item.gain / reach / 2);
    return row(item, make("div", "track", middle, dot));
  });
  return card("Every setting you tried",
    `How each one changed your ${tried.line} in its quick test. Further right is better. These `
      + "are short tests, so close scores are a tie.",
    legend(["on", "Allowed"], ["off", "Turned down"], ["edge", "Same as no filter"]), ...plots,
    make("div", "ends", make("span", "", "Worse"), make("span", "", "Better")));
}

function namesCard(natural) {
  const rows = natural.rows.map((item) => make("div", "row",
    pairRow(item.name, item.right, natural.total), make("div", "row-text", item.missed)));
  return card("Do colors keep their usual names?",
    "The same colors, named with different settings. More filled dots means closer to what "
      + "other people would say. A gap of one can be luck.",
    legend(["on", "Usual name"], ["off", "Different name"]), ...rows);
}

function drawSummary(top, charts, summary) {
  top.replaceChildren();
  charts.replaceChildren();
  if (!summary) return;
  top.append(...summary.paragraphs.map((text) => make("p", "", text)));
  if (summary.tiles.length) top.append(make("div", "tiles", ...summary.tiles.map(tile)));
  const values = [
    ...summary.baseline.map((item) => item.value),
    ...summary.comparison.flatMap((item) => [item.off, item.on]),
  ];
  if (summary.changes.length) {
    charts.append(make("section", "card", make("h3", "", "Why colors look different with it on"),
      ...summary.changes.map((text) => make("p", "", text))));
  }
  // Both charts share one scale, so they can be compared with each other.
  const end = Math.max(2, Math.ceil(Math.max(...values)));
  if (summary.comparison.length) charts.append(comparisonCard(summary.comparison, end));
  charts.append(baselineCard(summary.baseline, end));
  if (summary.pair) charts.append(pairCard(summary.pair));
  if (summary.natural) charts.append(namesCard(summary.natural));
  if (summary.tried) charts.append(triedCard(summary.tried));
  const notes = make("ul", "", ...summary.trust.map((text) => make("li", "", text)));
  charts.append(make("section", "card", make("h3", "", "How far to trust this"), notes));
}
