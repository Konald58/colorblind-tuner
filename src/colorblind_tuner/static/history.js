"use strict";

// Draws saved runs with the same marks as the result page.
function historyCard(chart) {
  const values = chart.rows.flatMap((item) => [item.off, item.on || 0]);
  const top = Math.max(2, Math.ceil(Math.max(...values)));
  return card(`${chart.name} over time`, "Newest at the bottom. Further left is better.",
    legend(["off", "Without filter"], ["on", "With filter"], ["edge", "Normal limit"]),
    ...chart.rows.map((item) => row(item, beforeAfter(item, top))), scale(top));
}

function historyTable(rows) {
  const line = (tag, cells) => make("tr", "", ...cells.map((text) => make(tag, "", text)));
  return make("div", "wide", make("table", "",
    make("thead", "", line("th", ["When", "Type", "Best for telling apart", "Truest colors"])),
    make("tbody", "", ...rows.map((item) =>
      line("td", [item.date, item.type, item.setting, item.natural])))));
}

function drawHistory(box, history) {
  const older = history.hidden ? [make("p", "", `${history.hidden} older runs are not shown.`)] : [];
  box.replaceChildren(
    make("section", "card", make("h3", "", "All your runs"),
      ...history.together.map((text) => make("p", "", text)), historyTable(history.table), ...older),
    ...history.charts.map(historyCard));
}
