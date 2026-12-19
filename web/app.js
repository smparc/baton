// Draws the server's snapshot. Every clinical decision is made on the server, none here.
const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const soloRole = params.get("role");

let snap = null;
let caseId = params.get("case");
let role = soloRole || "all";
let rail = "call";              // which source is open: call, family or activity
let focus = null;               // the fact whose words are highlighted in the rail
let busy = false, playing = false, run = 0;
let phase = null;               // what is playing now: call or family
let fresh = new Set();          // fields that changed in the last update
const seen = {};                // role -> number of updates already looked at

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------ talking to the server
async function api(path, body) {
  const response = await fetch(`/api/cases${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

async function act(path, body = {}, source = null) {
  if (busy) return false;
  const id = caseId;
  busy = true;
  if (source) {                 // follow the story, but don't pull anyone away from a tab they opened
    if (source !== phase) rail = phase = source;
    if (rail === source) focus = null;
  }
  render();
  try {
    const next = await api(`/${id}${path}`, body);
    if (id !== caseId) return false;        // another scenario was opened meanwhile
    update(next);
    return true;
  } catch (e) {
    playing = false;
    toast(e.message);
    return false;
  } finally {
    busy = false;
    render();
  }
}

function update(next) {
  const look = (s) => Object.fromEntries((s ? allFields(s) : []).map((f) => [f.key, f.status + f.display]));
  const before = look(snap), after = look(next);
  fresh = new Set(Object.keys(after).filter((k) => snap && before[k] !== after[k]));
  snap = next;
}

function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}

// ------------------------------------------------------------ small helpers
const allFields = (s) => s.groups.flatMap((g) => g.fields);
const field = (key) => allFields(snap).find((f) => f.key === key);
const visible = (item) => role === "all" || item.roles.includes(role);      // events and warnings
const view = () => snap.views[role];                                       // how this team's screen is arranged
const shown = (v) => role === "all" || [...view().first, ...view().then].includes(v.key);
const known = (v) => v.facts.length && !["missing", "unknown"].includes(v.status);

const lower = (label) => label.replace(/^[A-Z](?![A-Z])/, (c) => c.toLowerCase());     // keeps "IV line"

function duration(minutes, approx = false) {
  if (approx && minutes >= 180) return `about ${Math.round(minutes / 60)} h`;
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return (approx ? "about " : "") + [h && `${h} h`, (m || !h) && `${m} min`].filter(Boolean).join(" ");
}

function chip(v, text) {
  if (v.status === "confirmed") return `<span class="chip good">${icon("check")}Confirmed by ${esc(v.facts[0].confirmed_by)}</span>`;
  if (v.status === "conflict") return `<span class="chip warn">${icon("warn")}${esc(text || "Sources disagree")}</span>`;
  if (v.status === "unknown") return `<span class="chip warn">${icon("warn")}Family doesn't know</span>`;
  if (v.status === "missing") return snap.ems.turns.length ? `<span class="chip warn">${icon("warn")}Needed</span>` : "";
  return v.warnings.length ? `<span class="chip warn">${icon("warn")}Check this</span>` : `<span class="chip">Unconfirmed</span>`;
}

// The words behind a fact. Clicking opens the transcript at that line.
function source(f, words = true) {
  const name = f.source === "EMS" ? "EMS" : "Family";
  const said = words ? ` <q>${esc(f.translation || f.quote)}</q>` : "";
  const note = f.translation && words ? ` <span class="translated">(machine translated)</span>` : "";
  return `<button class="source" data-fact="${esc(f.id)}" title="Show in the transcript">${icon(f.source === "EMS" ? "ems" : "family")}<span class="open">${name}, ${esc(f.at)}</span>${said}${note}</button>`;
}

const confirmButton = (f, label) => f.confirmed_by ? "" :
  `<button class="confirm" data-confirm="${esc(f.id)}">${esc(label)}</button>`;
const caution = (text) => `<p class="caution">${icon("warn")}<span>${esc(text)}</span></p>`;
const tile = (keys, html, extra = "") =>
  `<article class="tile ${extra} ${keys.some((k) => fresh.has(k)) ? "fresh" : ""}">${html}</article>`;
const head = (title, right = "") => `<div class="tile-head"><h2>${esc(title)}</h2>${right}</div>`;

// ------------------------------------------------------------ banner and views
function renderBanner() {
  const [name, card, age, sex] = ["patient_name", "health_card", "age", "sex"].map(field);
  // Name, age and sex stay on every role's view, so nobody acts on the wrong patient.
  const who = [known(age) && `${age.facts[0].value}-year-old`, known(sex) && sex.display].filter(Boolean).join(" ");
  const status = { verified: `<span class="ok">${icon("check")}Readback matched</span>`,
                   mismatch: `<span class="not-ok">${icon("warn")}Not verified</span>` }[card.readback] || "";
  $("banner").innerHTML = `
    <div><span class="label">Code stroke</span>
      <h1>${known(name) ? esc(name.display) : snap.ems.turns.length ? "Patient on the way" : "Waiting for the call"}</h1>
      <span class="meta">${[who, snap.ems.unit].filter(Boolean).map(esc).join(", ")}</span></div>
    ${known(card) && visible(card) ? `<div class="id"><span class="label">Health card</span><b>${esc(card.display)}</b>${status}</div>` : ""}
    <div class="arrive">${snap.arrival ? `
      <span class="meta">Arrives about ${esc(snap.arrival)}<br>Time now ${esc(snap.now)}</span>
      <span class="big">${snap.minutes_out} min</span>` : `<span class="meta">Time now ${esc(snap.now)}</span>`}</div>`;
  document.title = `${soloRole ? `${snap.roles[soloRole]}: ` : ""}Baton`;
}

function renderViews() {
  $("views").innerHTML = [["all", "Whole team"], ...Object.entries(snap.roles)].map(([key, label]) => {
    const total = snap.events.filter((e) => key === "all" || e.roles.includes(key)).length;
    if (key === role || key === "all") seen[key] = total;
    const unseen = total - (seen[key] || 0);
    return `<button role="tab" aria-selected="${key === role}" data-role="${key}">${esc(label)}${
      unseen ? `<span class="dot" title="${unseen} updates"></span><span class="sr-only">, ${unseen} updates</span>` : ""}</button>`;
  }).join("");
}

// ------------------------------------------------------------ board
const TILED = ["last_known_well", "blood_thinner", "last_dose"];     // these show their own warnings
const DETAILS = ["iv_access", "allergies_kidneys", "recent_bleeding_surgery", "weight", "other_medicines", "wake_up",
                 "heart_rhythm", "alertness", "baseline_function", "date_of_birth", "language", "decision_maker",
                 "family_contact", "family_eta"];

function alerts() {
  const tiled = role === "all" ? TILED : TILED.filter((k) => view().first.includes(k));
  const items = [];         // one box per fact, even when it has two warnings
  for (const a of snap.attention.filter((a) => visible(a) && !tiled.includes(a.field))) {
    const same = a.field && items.find((x) => x.field === a.field);
    if (same) same.text += ` ${a.text}`; else items.push({ ...a });
  }
  return items.map((a, i) => {
    const wide = items.length % 2 && i === items.length - 1 ? "wide" : "";
    const ids = a.text.match(/^Said ([\d ]+), read back ([\d ]+)(?:, and the paramedic answered (“.*?”))?/);
    if (a.field !== "health_card" || !ids) {
      return `<div class="alert ${a.severity === "bad" ? "bad" : ""} ${wide}">${icon("warn")}<div><b>${esc(a.label)}</b><br>${esc(a.text)}</div></div>`;
    }
    const [, said, read, reply] = ids;
    const marked = [...read].map((c, i) => c === said[i] ? c : `<i>${c}</i>`).join("");
    return `<div class="alert bad ${wide}">${icon("warn")}<div><b>Health card not verified. Don't match to a chart.</b>
      <div class="digits"><span>Paramedic said</span><span>${said}</span><span>Read back as</span><span>${marked}</span></div>
      ${reply ? `The paramedic still answered ${esc(reply)}. Ask them to repeat the number.` : ""}</div></div>`;
  }).join("");
}

function timeline(v) {
  const claims = v.facts.filter((f) => f.iso);
  if (!claims.length || !snap.arrival_iso) return "";
  const at = (iso) => Date.parse(iso);
  const found = field("symptom_discovery").facts.filter((f) => f.iso).slice(-1);
  const end = at(snap.arrival_iso), first = Math.min(...[...claims, ...found].map((f) => at(f.iso)));
  const x = (t) => (6 + 94 * (Math.min(t, end) - first) / Math.max(end - first, 1)).toFixed(2);
  const times = claims.map((f) => at(f.iso)).sort((a, b) => a - b);
  const [from, to] = [times[0], times.at(-1)];
  const gap = v.status === "conflict" && to > from
    ? `<div class="gap" style="left:${x(from)}%;width:${x(to) - x(from)}%">${x(to) - x(from) > 22 ? `${duration((to - from) / 60000)} in dispute` : ""}</div>` : "";
  const marks = claims.map((f) => `<div class="mark claim ${at(f.iso) === first ? "first" : ""}" style="left:${x(at(f.iso))}%"><span>${esc(f.value)} ${esc(f.source)}</span></div>`);
  marks.push(...found.map((f) => `<div class="mark found ${times.includes(at(f.iso)) ? "same" : ""} ${at(f.iso) === first ? "first" : ""}" style="left:${x(at(f.iso))}%"><span>${esc(f.value)} symptoms noticed</span></div>`));
  return `<div class="timeline" aria-hidden="true"><div class="line"></div>
    <div class="past" style="width:${x(at(snap.now_iso))}%"></div>${gap}${marks.join("")}
    <div class="van" style="left:${x(at(snap.now_iso))}%"><svg class="icon" style="width:22px;height:22px"><use href="#i-ems"/></svg></div>
    <div class="mark arrival" style="left:100%"><span>Arrives<br><b>${esc(snap.arrival)}</b></span></div></div>`;
}

function lastKnownWell() {
  const v = field("last_known_well");
  if (!known(v)) {
    return tile([v.key], head("Last known well", chip(v)) + `<p class="empty-value">${snap.ems.turns.length ? "Not known yet" : "Nothing reported yet"}</p>`, "wide");
  }
  const facts = [...v.facts].sort((a, b) => (a.iso || "").localeCompare(b.iso || ""));
  const times = facts.filter((f) => f.iso).map((f) => Date.parse(f.iso));
  const apart = v.status === "conflict" && times.length === 2 ? `Sources disagree by ${duration((times[1] - times[0]) / 60000)}` : "";
  const about = (f) => v.warnings.filter((w) => w.toLowerCase().startsWith(`${f.source.toLowerCase()}’s`));
  const general = v.warnings.filter((w) => !facts.some((f) => about(f).includes(w)) && !w.startsWith("Sources disagree"));
  const claims = facts.map((f) => {
    const [time, day] = f.iso ? f.value.split(" ") : [f.value, ""];
    return `<div class="claim"><div class="time">${esc(time)}${day ? ` <small>${esc(day)}</small>` : ""}</div>
      <div class="since">${f.minutes_before_arrival == null ? "" : `<b>${duration(f.minutes_before_arrival, f.certainty !== "certain")}</b> before arrival`}</div>
      <div class="rest">${source(f)}${about(f).map(caution).join("")}</div>
      ${confirmButton(f, f.iso ? `Confirm ${time}` : "Confirm")}</div>`;
  }).join("");
  const others = v.status === "confirmed" ? v.earlier.filter((f) => f.value !== facts[0].value) : [];
  return tile([v.key, "symptom_discovery"], head("Last known well", chip(v, apart)) + timeline(v)
    + `<div class="claims ${facts.length === 1 ? "one" : ""}">${claims}</div>${general.map(caution).join("")}`
    + (others.length ? `<div class="earlier">Not used: ${others.map((f) => `${esc(f.value)}, ${source(f)}`).join("<br>")}</div>` : ""), "wide");
}

function bloodThinner(extra = "") {
  const v = field("blood_thinner"), dose = field("last_dose");
  let body;
  if (!known(v)) body = `<p class="empty-value">${snap.ems.turns.length ? "Not known yet" : "Nothing reported yet"}</p>`;
  else {
    const drugs = new Map(v.facts.flatMap((f) => f.drugs.filter((d) => d.name).map((d) => [d.name, d])));
    const names = [...drugs.values()].map((d) => `<div class="drug">${d.how === "possible" ? "Possibly " : ""}${esc(d.name)}${d.brand ? ` <small>${esc(d.brand)}</small>` : ""}</div>
      <span class="class ${d.class === "anticoagulant" ? "" : "other"}">${esc(d.class[0].toUpperCase() + d.class.slice(1))}</span>`);
    const plain = v.display === "Name not given" ? "Takes one, name unknown" : v.display;
    body = (names.join("") || `<p class="empty-value">${esc(plain)}</p>`)
      + `<div class="row"><div>${v.facts.map((f) => source(f)).join("<br>")}</div>${v.status === "confirmed" || !drugs.size && v.display === "Name not given" ? "" : confirmButton(v.facts[0], "Confirm")}</div>`
      + v.warnings.filter((w) => !w.startsWith("Sources disagree")).map(caution).join("");
  }
  if (shown(dose) && (known(dose) || dose.critical)) {
    const f = dose.facts[0];
    body += `<div class="split row"><div><span class="quiet">Last dose</span> ${known(dose)
      ? `<span class="mid">${esc(dose.display)}</span> ${f.minutes_before_arrival == null ? "" : `<span class="quiet">${duration(f.minutes_before_arrival, true)} before arrival</span>`}<br>${source(f)}`
      : `<span class="mid quiet">${dose.status === "unknown" ? "Family doesn't know" : "Not known yet"}</span>`}</div>
      ${known(dose) ? dose.status === "confirmed" ? `<span class="chip good">${icon("check")}Confirmed</span>` : confirmButton(f, "Confirm") : chip(dose)}</div>`;
  }
  return tile([v.key, dose.key], head("Blood thinner", chip(v)) + body, extra);
}

function exam() {
  const [deficits, lams, glucose, bp] = ["deficits", "lams", "glucose", "blood_pressure"].map(field);
  const numbers = [lams, glucose, bp];
  const pips = (n) => `<span class="pips" aria-hidden="true">${[1, 2, 3, 4, 5].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
  const reported = [deficits, ...numbers].filter(known);
  return tile([deficits, lams, glucose, bp].map((v) => v.key), head("What the paramedics see")
    + `<p class="deficits">${known(deficits) ? esc(deficits.facts[0].quote) : `<span class="empty-value">Nothing reported yet</span>`}</p>
        ${known(deficits) ? source(deficits.facts[0], false) : ""}`
    + (reported.length ? `<dl class="vitals split">${numbers.map((v) => `<div><dt>${esc(v.label)}</dt>
        <dd class="mid">${known(v) ? `<button class="value" data-fact="${esc(v.facts[0].id)}" title="Show in the transcript">${esc(v.display)}</button>${v.key === "lams" ? pips(parseInt(v.display)) : ""}` : "–"}</dd></div>`).join("")}</dl>` : ""));
}

function details(keys, title) {
  const rows = keys.map(field);
  const told = rows.filter(known), missing = rows.filter((v) => !known(v));
  if (!told.length && (role === "all" || !missing.length || !snap.ems.turns.length)) return "";
  return tile(rows.map((v) => v.key), head(title)
    + `<dl class="facts">${told.map((v) => {
      const f = v.facts[0], words = v.display.startsWith("“");
      return `<div><dt>${esc(v.label)}</dt><dd class="${words ? "words" : ""}">${esc(words ? f.translation || f.quote : v.display)}</dd>${v.facts.map((x) => source(x, false)).join(" ")}${f.translation && words ? ` <span class="translated">machine translated</span>` : ""}</div>`;
    }).join("")}</dl>${missing.length ? `<p class="not-reported split">Not known yet: ${missing.map((v) => esc(lower(v.label))).join(", ")}</p>` : ""}`, "wide");
}

function drafted(title, text) {
  const [, ...lines] = text.split("\n").filter((l) => l.trim());
  const rows = lines.map((line) => {
    const [, label, value] = line.match(/^(.+?): (.*)$/) || [null, "", line];
    return label === "OPEN" ? `<dt class="open">${icon("warn")} Open question</dt><dd class="open">${esc(value)}</dd>`
      : `<dt>${esc(label)}</dt><dd>${esc(value).replace(/\[(.*)\]$/, "<span>$1</span>")}</dd>`;
  });
  return `<article class="tile doc wide">${head(title, `<button data-copy="${esc(text)}">Copy as text</button>`)}<dl>${rows.join("")}</dl></article>`;
}

// ------------------------------------------------------------ one team's own view
function steps() {
  const list = view().steps;
  return list.length ? `<article class="steps wide"><h2>Do now</h2><ol>${list.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></article>` : "";
}

// One of the facts this team needs first, big enough to read from across the room.
function bigFact(v, extra) {
  if (!known(v)) return tile([v.key], head(v.label, chip(v)) + `<p class="empty-value">Not known yet</p>`, extra);
  const f = v.facts[0], words = v.display.startsWith("“");
  const status = v.status === "confirmed" || v.warnings.length ? chip(v) : "";
  return tile([v.key], head(v.label, status)
    + `<p class="${words ? "deficits" : "figure"}">${esc(words ? f.translation || f.quote : v.display)}</p>`
    + (f.translation && words ? `<p class="translated">Machine translated from “${esc(f.quote)}”</p>` : "")
    + v.facts.map((x) => source(x, !words)).join("<br>"), extra);
}

function teamBoard(doc) {
  const v = view(), name = snap.roles[role];
  const label = v.arranged ? `<span class="chip ai">Arranged by AI for this patient, checked by code</span>`
    : `<span class="chip">Standard view${snap.ems.turns.length && !snap.ems.done ? " until the call ends" : ""}</span>`;
  const intro = `<div class="team wide"><div><h2>${esc(name)}</h2><p>${esc(v.job)}</p></div>${label}</div>`;
  // The blood thinner's tile already shows the last dose.
  const first = v.first.filter((k) => !(k === "last_dose" && v.first.includes("blood_thinner")));
  const full = (k) => !k || k === "last_known_well";      // full-width, so its neighbours can't pair with it
  let column = 0;
  const tiles = first.map((k, i) => {
    const extra = !full(k) && column === 0 && full(first[i + 1]) ? "wide" : "";
    column = full(k) || extra ? 0 : 1 - column;
    return k === "last_known_well" ? lastKnownWell() : k === "blood_thinner" ? bloodThinner(extra) : bigFact(field(k), extra);
  }).join("");
  const more = v.then.filter((k) => !(k === "last_dose" && v.first.includes("blood_thinner")));
  const left = allFields(snap).filter((f) => known(f) && !shown(f) && !["age", "sex", "patient_name", "eta"].includes(f.key));
  const back = v.put_back.map((k) => lower(field(k).label));
  const footer = snap.ems.turns.length ? `<p class="left-out wide">${back.length ? `Kept on by the safety check: ${esc(back.join(", "))}. ` : ""}${
    left.length ? `${left.length} other ${left.length === 1 ? "fact is" : "facts are"} left out of this view. ` : ""}${
    soloRole ? "" : `<button class="link" data-goto="all">See everything</button>`}</p>` : "";
  return intro + steps() + alerts() + tiles + details(more, "Also useful") + doc + footer;
}

function renderBoard() {
  const documents = { ct: ["Reason for exam, drafted for you to check", snap.documents.ct],
                      telestroke: ["Consult packet, drafted for you to check", snap.documents.telestroke] };
  const doc = documents[role] && snap.ems.turns.length ? drafted(...documents[role]) : "";
  const note = role === "registration" ? `<p class="quiet wide">Baton never searches for or opens a chart. Registration matches the patient once the number is verified.</p>` : "";
  const top = $("board").scrollTop;
  $("board").innerHTML = role === "all"
    ? alerts() + lastKnownWell() + bloodThinner() + exam() + details(DETAILS, "Also known") : teamBoard(doc) + note;
  $("board").scrollTop = top;
}

// ------------------------------------------------------------ sources rail
function marked(text, turn, from) {
  const quotes = turn.marks.map((m) => m.quote);
  const target = focus && focus.turn === turn.index && focus.source === from ? focus.quote : null;
  const spans = (target ? [target] : quotes).map((q) => [text.toLowerCase().indexOf(q.toLowerCase()), q.length])
    .filter(([i]) => i >= 0).sort((a, b) => a[0] - b[0]);
  let html = "", at = 0;
  for (const [i, length] of spans) {
    if (i + length <= at) continue;
    const start = Math.max(i, at), words = esc(text.slice(start, i + length));
    html += esc(text.slice(at, start)) + (target ? `<mark>${words}</mark>` : `<span class="used">${words}</span>`);
    at = i + length;
  }
  return html + esc(text.slice(at));
}

function callView() {
  if (!snap.ems.turns.length && !busy) return `<div class="hint"><b>No call yet</b><p>The paramedic's call to the hospital appears here word by word. Underlined words are the ones on the board.</p></div>`;
  const on = snap.ems.done ? "" : `<p class="on-call"><i></i>On the line with ${esc(snap.ems.unit)}</p>`;
  return `${on}<ol class="call">${snap.ems.turns.map((t) => `<li class="${esc(t.speaker)}" data-turn="${t.index}">
    <span class="who">${t.speaker === "clerk" ? "Hospital clerk" : "Paramedic"}, ${esc(t.at)}</span>
    <p>${marked(t.text, t, "EMS")}</p></li>`).join("")}</ol>${snap.ems.done ? `<p class="waiting">Call ended.</p>` : busy ? `<p class="waiting">Listening…</p>` : ""}`;
}

function familyView() {
  const w = snap.witness;
  if (!w.started) {
    return `<div class="hint"><b>${esc(w.name)}, ${esc(w.relation)}</b><p>${esc(w.phone)}</p>
      <p>When the call ends, Baton texts ${esc(w.name)} by itself. It says it's automated, checks they aren't driving, and asks only what the call left out.</p>
      ${snap.ems.done && playing ? `<p class="waiting">Baton is writing to ${esc(w.name)}…</p>` : ""}</div>`;
  }
  const items = w.turns.map((t) => `<li class="${esc(t.speaker)}" data-turn="${t.index}"><div class="bubble">${
    t.speaker === "agent" ? esc(t.text) : marked(t.text, t, "family")}</div>${
    t.english ? `<p class="english">${esc(t.english)}</p>` : ""}</li>`);
  const end = !w.ended && (busy || playing) ? `<p class="waiting ${playing ? "typing" : ""}">${playing ? `${esc(w.name)} is typing…` : "Reading the reply…"}</p>`
    : w.ended ? `<p class="waiting">${w.ended === "complete" ? "Finished. Nothing left to ask." : `Stopped: ${esc(w.ended)}.`}</p>` : "";
  const blocked = w.blocked.length ? caution("A message failed the safety check, so the approved English was sent instead.") : "";
  return `<ol class="chat">${items.join("")}</ol>${blocked}${end}`;
}

function activityView() {
  const events = snap.events.filter(visible);
  const rejected = role === "all" ? snap.rejected.map((r) => `<li class="alerting"><time></time><span>Rejected by the checks: “${esc(r.quote)}” (${esc(r.reason.replaceAll("_", " "))})</span></li>`).join("") : "";
  return events.length ? `<ul class="activity">${rejected}${events.map((e) => `<li class="${e.warn ? "alerting" : ""}"><time>${esc(e.at)}</time><span>${esc(e.text)}</span></li>`).join("")}</ul>`
    : `<div class="hint"><b>No updates yet</b><p>Every change to the board, and who was told, is listed here.</p></div>`;
}

function renderRail(jump = true) {
  const tabs = { call: "EMS call", family: "Family texts", activity: "Updates" };
  $("rail-tabs").innerHTML = Object.entries(tabs).map(([key, label]) =>
    `<button role="tab" aria-selected="${key === rail}" data-rail="${key}">${label}</button>`).join("");
  $("rail").innerHTML = { call: callView, family: familyView, activity: activityView }[rail]();
  const target = focus && $("rail").querySelector(`[data-turn="${focus.turn}"]`);
  if (target) target.scrollIntoView({ block: "center" });
  else if (jump) $("rail").scrollTop = rail === "activity" ? 0 : $("rail").scrollHeight;
  $("composer").hidden = !snap.live || rail !== "family" || !snap.witness.started || !!snap.witness.ended;
  $("text").placeholder = `Reply as ${snap.witness.name}`;
}

// ------------------------------------------------------------ simulator
// Long lines take longer to say, so the call plays at a natural rhythm (about double speed).
const speaking = (text = "") => 500 + 130 * text.split(" ").length;

const reading = (text = "") => Math.min(1300 + 80 * text.split(" ").length, 4000);

// The whole scenario, in order: the call, then Baton texts the family, then each reply.
// `pause` is how long to wait before the step.
function nextStep() {
  const { ems, witness } = snap;
  if (!ems.done) return { go: () => act("/ems", {}, "call"), pause: speaking(ems.turns.at(-1)?.text) };
  if (!witness.started) return { go: () => act("/witness/start", {}, "family"), pause: 2000 };
  if (!witness.ended) return { go: () => act("/witness/reply", { text: witness.scripted_reply }, "family"), pause: reading(witness.turns.at(-1).text) };
  return null;
}

function renderSimulator() {
  const begun = snap.ems.turns.length > 0, finished = !nextStep();
  document.querySelectorAll("#cases .case").forEach((box) => {
    const mine = box.dataset.box === caseId, title = box.querySelector("[data-case]").textContent;
    const label = !mine ? "Play" : playing ? "Pause" : finished ? "Play again" : begun ? "Resume" : "Play";
    box.classList.toggle("current", mine);
    box.querySelector("[data-case]").setAttribute("aria-pressed", mine);
    const button = box.querySelector("[data-play]");
    button.textContent = label;
    button.setAttribute("aria-label", `${label}: ${title}`);
  });
  $("reset").hidden = playing || !begun || finished;
  $("mode").innerHTML = snap.live ? `Demo with made-up patients. Not for clinical use. <br>AI: ${esc(snap.llm)}.`
    : "Demo with made-up patients. Not for clinical use. <br>The AI's answers are scripted.";
}

// One button per scenario: play, pause, resume, or play again from the start.
async function play(id) {
  if (id === caseId && playing) { playing = false; run += 1; return render(); }
  if (id !== caseId || !nextStep()) await open(id, true);
  if (id !== caseId || !snap) return;
  const mine = run += 1;                          // a newer click ends this loop
  const on = () => playing && mine === run;
  playing = true;
  render();
  while (on()) {
    while (busy) await wait(40);                  // someone pressed Confirm; let it finish
    if (!on() || !nextStep() || !await nextStep().go()) break;
    if (!on() || !nextStep()) break;
    await wait(nextStep().pause);
  }
  if (mine === run) { playing = false; render(); }
}

// ------------------------------------------------------------ wiring
function render() {
  if (!snap) return;
  const [attribute] = document.activeElement.getAttributeNames().filter((n) => n.startsWith("data-"));
  const focused = attribute && `[${attribute}="${CSS.escape(document.activeElement.getAttribute(attribute))}"]`;
  renderBanner(); renderViews(); renderBoard(); renderRail(); renderSimulator();
  if (focused) document.querySelector(focused)?.focus({ preventScroll: true });
}

async function open(id, restart = false) {
  caseId = id; run += 1; playing = false; rail = "call"; phase = null; focus = null; fresh.clear(); snap = null;
  Object.keys(seen).forEach((k) => delete seen[k]);
  try {
    const next = restart ? await api(`/${id}/reset`, {}) : await api(`/${id}`);
    if (id !== caseId) return;
    snap = next;
    if (snap.witness.started) rail = phase = "family";
    render();
  } catch (e) { toast(e.message); }
}

$("reset").onclick = () => open(caseId, true);
$("cases").onclick = (e) => {
  const name = e.target.closest("[data-case]"), button = e.target.closest("[data-play]");
  if (button) play(button.dataset.play);
  if (name && name.dataset.case !== caseId) open(name.dataset.case);       // look without playing
};
function show(team) {
  role = team; fresh.clear(); $("board").scrollTop = 0;
  renderBanner(); renderViews(); renderBoard(); renderRail(false);
}
$("views").onclick = (e) => { const b = e.target.closest("[data-role]"); if (b) show(b.dataset.role); };
$("rail-tabs").onclick = (e) => { const b = e.target.closest("[data-rail]"); if (b) { rail = b.dataset.rail; focus = null; renderRail(); } };
$("board").onclick = async (e) => {
  const words = e.target.closest("[data-fact]"), confirm = e.target.closest("[data-confirm]"), copy = e.target.closest("[data-copy]"), goto = e.target.closest("[data-goto]");
  if (goto) show(goto.dataset.goto);
  if (words) {
    const f = allFields(snap).flatMap((v) => [...v.facts, ...v.earlier]).find((x) => x.id === words.dataset.fact);
    focus = { source: f.source, turn: f.turn, quote: f.quote };
    rail = f.source === "EMS" ? "call" : "family";
    renderRail();
  }
  if (confirm) act("/confirm", { fact_id: confirm.dataset.confirm, role: role === "all" ? "stroke_md" : role });
  if (copy) { await navigator.clipboard.writeText(copy.dataset.copy); copy.textContent = "Copied"; }
};
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("text").value.trim();
  if (text && await act("/witness/reply", { text }, "family")) $("text").value = "";
};
$("text").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } };

(async () => {
  const cases = await api("");
  $("cases").innerHTML = cases.map((c, i) => `<div class="case" data-box="${esc(c.id)}">
    <button data-case="${esc(c.id)}" title="${esc(c.title)}">${i + 1}. ${esc(c.short)}</button><button class="primary" data-play="${esc(c.id)}">Play</button></div>`).join("");
  if (soloRole) document.body.classList.add("solo");
  await open(cases.some((c) => c.id === caseId) ? caseId : cases[0].id);
  if (soloRole) setInterval(async () => {
    const next = await api(`/${caseId}`).catch(() => snap);
    if (JSON.stringify(next) !== JSON.stringify(snap)) { update(next); render(); }
  }, 1000);
})().catch((e) => toast(e.message));
