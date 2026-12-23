"use strict";

// The page only draws patches and reports which side was picked.
const token = document.querySelector('meta[name="tuner-token"]').content;
const byId = (id) => document.getElementById(id);
const KEYS = { ArrowUp: "up", ArrowRight: "right", ArrowDown: "down", ArrowLeft: "left", " ": null };
const system = document.documentElement.dataset.system;
for (const part of document.querySelectorAll("[data-only]")) {
  if (part.dataset.only !== system) part.remove();
}
const HEARTBEAT_MS = 10000;
// A second press this soon after a new field was meant for the old one.
const SETTLE_MS = 400;

let current = null;
let acceptAt = Infinity;
let timer = null;

async function call(action, body) {
  const reply = await fetch(`/api/${action}`, {
    method: "POST",
    headers: { "X-Tuner-Token": token, "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error);
  return data;
}

function fail(error) {
  byId("error").textContent = error instanceof TypeError
    ? "Colorblind Tuner is not answering. Start it again, then reload this page."
    : error.message;
  byId("error").hidden = false;
}

function screenIs(name) {
  for (const id of ["setup", "trial", "name", "pause", "result"]) byId(id).hidden = id !== name;
  const testing = name !== "setup" && name !== "result";
  byId("stop").hidden = byId("status").hidden = !testing;
}

function fill(list, lines) {
  list.replaceChildren(...lines.map((line) => {
    const item = document.createElement("li");
    item.textContent = line;
    return item;
  }));
}

function draw(patches) {
  const canvas = byId("field");
  const size = Math.round(canvas.clientWidth * window.devicePixelRatio);
  canvas.width = canvas.height = size;
  const paint = canvas.getContext("2d");
  const half = size / 2;
  for (const [x, y, r, [red, green, blue]] of patches) {
    paint.fillStyle = `rgb(${red}, ${green}, ${blue})`;
    paint.beginPath();
    paint.arc(half + x * half, half + y * half, r * half, 0, 2 * Math.PI);
    paint.fill();
  }
}

function showPace(pace) {
  const percent = Math.round(pace.share * 100);
  byId("bar-fill").style.width = `${percent}%`;
  byId("bar").setAttribute("aria-valuenow", percent);
  byId("time").textContent = `${percent} percent done. ${pace.left}.`;
}

function paintSwatch([red, green, blue]) {
  const canvas = byId("swatch");
  canvas.width = canvas.height = 10;
  const paint = canvas.getContext("2d");
  paint.fillStyle = `rgb(${red}, ${green}, ${blue})`;
  paint.fillRect(0, 0, 10, 10);
}

function showName(step) {
  byId("name-progress").textContent = `${step.progress}.`;
  paintSwatch(step.swatch);
  byId("names").replaceChildren(...step.names.map((name, index) => {
    const button = document.createElement("button");
    button.textContent = `${index + 1}. ${name}`;
    button.addEventListener("click", () => pick(name));
    return button;
  }));
}

function countdown(seconds, done) {
  const end = Date.now() + seconds * 1000;
  clearInterval(timer);
  const tick = () => {
    const left = Math.ceil((end - Date.now()) / 1000);
    byId("countdown").textContent = left > 0 ? `${left} ${left === 1 ? "second" : "seconds"} left.` : "";
    if (left <= 0) {
      clearInterval(timer);
      done();
    }
  };
  timer = setInterval(tick, 250);
  tick();
}

function showSettingsLink(wanted) {
  if (byId("pause-link")) byId("pause-link").hidden = !wanted;
}

function showSwitch(step) {
  byId("pause-title").textContent = "Let your eyes adjust";
  byId("pause-text").textContent = step.manual
    ? "Change the setting as listed, then press Continue."
    : byId("demo").hidden
      ? "The screen filter was set. Look at the screen while you wait."
      : "The screen filter would change now. Look at the screen while you wait.";
  fill(byId("pause-steps"), step.instructions);
  byId("countdown").textContent = "";
  byId("continue").hidden = !step.manual;
  showSettingsLink(step.manual);
  const wait = () => countdown(step.wait_seconds, () => send(step.id, null));
  byId("continue").onclick = () => {
    byId("continue").hidden = true;
    wait();
  };
  if (!step.manual) wait();
}

function showBreak(step) {
  byId("pause-title").textContent = step.title || "Break";
  byId("pause-text").textContent = step.title
    ? step.progress
    : `Rest if you like. Next: ${step.progress}.`;
  fill(byId("pause-steps"), []);
  showSettingsLink(false);
  byId("countdown").textContent = "";
  byId("continue").hidden = false;
  byId("continue").onclick = () => send(step.id, null);
}

function showResult(result) {
  byId("result-title").textContent = result.summary ? result.summary.headline : result.title;
  byId("result-warning").textContent = result.warning;
  byId("result-warning").hidden = !result.summary || !result.warning;
  drawSummary(byId("result-top"), byId("result-charts"), result.summary);
  byId("result-details").open = !result.summary;
  byId("result-use").hidden = result.steps.length === 0;
  byId("result-reminder").textContent = result.summary ? result.reminder : "";
  const natural = result.summary && result.summary.natural;
  byId("result-natural").hidden = !natural;
  byId("natural-text").textContent = natural ? natural.text : "";
  fill(byId("natural-steps"), natural && !natural.same ? result.natural_steps : []);
  byId("apply-natural").hidden = !result.can_apply || !natural || natural.same;
  byId("result-history").replaceChildren();
  if (result.summary) showHistory(byId("result-history"), 2);
  fill(byId("result-lines"), result.lines);
  fill(byId("result-steps"), result.steps);
  byId("applied").textContent = "";
  byId("apply").hidden = !result.can_apply;
  byId("restore").hidden = true;
}

function show(step) {
  clearInterval(timer);
  current = step;
  acceptAt = Infinity;
  byId("error").hidden = true;
  showPace(step.pace);
  if (step.kind === "trial") {
    screenIs("trial");
    byId("feedback").textContent = step.feedback;
    byId("progress").textContent = step.progress;
    draw(step.patches);
    acceptAt = Date.now() + SETTLE_MS;
  } else if (step.kind === "name") {
    screenIs("name");
    showName(step);
    acceptAt = Date.now() + SETTLE_MS;
  } else if (step.kind === "result") {
    screenIs("result");
    showResult(step.result);
  } else {
    screenIs("pause");
    (step.kind === "break" ? showBreak : showSwitch)(step);
  }
}

async function send(id, side) {
  try {
    show(await call("answer", { id, side }));
  } catch (error) {
    acceptAt = Date.now();
    fail(error);
  }
}

function asking() {
  return current !== null && (current.kind === "trial" || current.kind === "name");
}

function pick(side) {
  if (!asking() || Date.now() < acceptAt) return;
  acceptAt = Infinity;
  send(current.id, side);
}

async function run(action, body) {
  try {
    show(await call(action, body));
  } catch (error) {
    fail(error);
  }
}

// The server remembers earlier settings, unfinished tests and past runs across restarts.
async function readStatus() {
  try {
    const status = await call("status");
    byId("setup-restore").hidden = !status.can_restore;
    byId("past").hidden = status.runs === 0;
    byId("last").hidden = !status.result;
    byId("demo").hidden = !status.demo;
    byId("resume").hidden = byId("unfinished").hidden = !status.unfinished;
    if (status.unfinished) {
      const when = new Date(status.unfinished.started).toLocaleString();
      byId("unfinished").textContent = "You have an unfinished test, started "
        + `${when}. Continuing keeps your answers. Starting a new one replaces it.`;
    }
  } catch (error) {
    fail(error);
  }
}

async function restoreFromSetup() {
  try {
    byId("setup-applied").textContent = (await call("restore")).message;
    byId("error").hidden = true;
  } catch (error) {
    fail(error);
  }
  await readStatus();
}

// Draws saved runs once there are enough of them to be worth showing here.
async function showHistory(box, least) {
  try {
    const history = await call("history");
    if (history.count >= least) drawHistory(box, history);
  } catch (error) {
    fail(error);
  }
}

async function change(action, body) {
  try {
    const reply = await call(action, body);
    byId("applied").textContent = reply.message;
    byId("restore").hidden = !reply.applied;
  } catch (error) {
    fail(error);
  }
}

// Tells the server the page is still here. Asking again changes nothing there.
setInterval(async () => {
  if (!current || current.kind === "result") return;
  try {
    const step = await call("next", { id: current.id });
    if (step.kind === "result" && current.kind !== "result") show(step);
  } catch (error) {
    fail(error);
  }
}, HEARTBEAT_MS);

document.addEventListener("keydown", (event) => {
  if (!asking() || event.metaKey || event.ctrlKey || event.altKey) return;
  const naming = current.kind === "name";
  const name = naming ? current.names[Number(event.key) - 1] : undefined;
  if (!name && !(event.key in KEYS)) return;
  if (naming && !name && event.key !== " ") return;
  event.preventDefault();
  if (!event.repeat) pick(name || KEYS[event.key]);
});

for (const button of document.querySelectorAll("[data-side]")) {
  button.addEventListener("click", () => {
    button.blur();
    pick(button.dataset.side || null);
  });
}

const checks = [...document.querySelectorAll(".check")];
const sliders = [...document.querySelectorAll("[name=sliders]")];
const sliderAnswer = () => sliders.find((choice) => choice.checked);
for (const input of [...checks, ...sliders]) {
  input.addEventListener("change", () => {
    const ready = checks.every((box) => box.checked);
    byId("resume").disabled = !ready;
    byId("start").disabled = !ready || (sliders.length > 0 && !sliderAnswer());
  });
}
byId("start").addEventListener("click", () => {
  run("start", { sliders: !sliders.length || sliderAnswer().value === "yes" });
});
byId("stop").addEventListener("click", () => run("cancel"));
byId("again").addEventListener("click", () => {
  byId("setup-applied").textContent = "";
  screenIs("setup");
  byId("setup-history").replaceChildren();
  current = null;
  readStatus();
});
byId("setup-restore").addEventListener("click", restoreFromSetup);
byId("apply").addEventListener("click", () => change("apply", { which: "tell" }));
byId("apply-natural").addEventListener("click", () => change("apply", { which: "natural" }));
byId("restore").addEventListener("click", () => change("restore"));
byId("resume").addEventListener("click", () => run("resume"));
byId("last").addEventListener("click", async () => {
  await run("next");
  byId("restore").hidden = byId("setup-restore").hidden;
});
byId("past").addEventListener("click", () => showHistory(byId("setup-history"), 1));
byId("unsure").addEventListener("click", (event) => {
  event.target.blur();
  pick(null);
});
readStatus();
