/* Acuity app. Plain JS, no build step. Hash routes:
   #/  #/new  #/live[/<job>]  #/runs  #/compare/<a>,<b>  #/run/<name>[/tasks|/frontier|/report]  #/explore  #/models */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const view = $("#view");
const REPO = "https://github.com/RudranshPuthanwork/Acuity";
let META = null, POLL = null;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`);
  return data;
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 3800); }
const colorOf = (i) => `var(--m${i % 6})`;
const capTitle = (n) => (META.capabilities.find((c) => c.name === n) || { title: n }).title;
const shortCap = (n) => capTitle(n).split(":").pop().trim().replace(/^./, (c) => c.toUpperCase());
const knobDef = (c, k) => ((META.capabilities.find((x) => x.name === c) || { knobs: [] }).knobs.find((x) => x.name === k) || { description: k, label: k, values: [] });
const when = (ts) => new Date(ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const GATE = { rederive: "Independent solver agrees", legibility: "Legible to a person", unambiguous: "Exactly one right answer", needs_image: "Needs the image", look_invariant: "Same answer in every theme", not_duplicate: "Not a duplicate" };
const kindBadge = (mock) => mock ? '<span class="badge mock">Mock</span>' : '<span class="badge info">Real models</span>';
const phead = (title, desc, actions = "") => `<div class="phead"><div><h1>${title}</h1>${desc ? `<p>${desc}</p>` : ""}</div>${actions ? `<div class="actions">${actions}</div>` : ""}</div>`;

// Models picked from a provider's list, kept in this browser for the New evaluation form.
const PICK_KEY = "acuity.picked";
function picked() { try { return JSON.parse(localStorage.getItem(PICK_KEY) || "[]"); } catch { return []; } }
function setPicked(list) { try { localStorage.setItem(PICK_KEY, JSON.stringify(list)); } catch { /* private mode: picks last for this page only */ } }

// ------------------------------------------------------------------------------------------- router
const routes = { "": home, new: newRun, live, runs, compare, run, explore, models: modelsRoute, settings: modelsRoute };
function modelsRoute(section) { return META.public ? publicModels() : modelsPage(section); }
async function route() {
  clearInterval(POLL); POLL = null;
  if ($("#zoom").open) $("#zoom").close();
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const nav = name === "run" || name === "compare" ? "runs" : name === "settings" ? "models" : (name || "home");
  $$(".tabsnav a").forEach((a) => a.toggleAttribute("aria-current", a.dataset.nav === nav));
  $("#crumb").innerHTML = "";
  if (route.ready) view.focus({ preventScroll: true });
  route.ready = true;
  window.scrollTo(0, 0);
  try {
    if (!META) { META = await api("/api/meta"); if (META.public) publicMode(); }
    await (routes[name] || home)(...rest);
  } catch (e) { view.innerHTML = phead("Something went wrong", "") + `<div class="card cbody err">${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);

// `acuity ui --public`: the server refuses anything that would run a visitor's code or store a key, so hide those controls.
function publicMode() {
  $('.tabsnav [data-nav="models"]').remove();
  $("#demobar").innerHTML = `<b>Live demo.</b> New evaluations here use offline mock models. To test your own model, <a href="${REPO}#setup" target="_blank" rel="noopener">install Acuity</a>.`;
  $("#demobar").hidden = false;
}
const publicModels = () => { view.innerHTML = phead("Models and keys", "") + `<div class="card empty"><b>Not part of the live demo</b>Plugging in a model runs code or stores a key, so it works only on your own machine.<br><a class="btn primary" href="${REPO}#setup" target="_blank" rel="noopener">Install Acuity</a></div>`; };

// ------------------------------------------------------------------------------------------- overview
async function home() {
  const [rs, provs] = await Promise.all([api("/api/runs"), api("/api/providers")]);
  const ref = rs.find((r) => r.name === "real") || rs.find((r) => !r.mock);
  const d = ref ? await api(`/api/runs/${ref.name}`) : null;
  const connected = provs.filter((p) => p.key || (p.name === "openai" && p.url));
  const own = rs.filter((r) => !META.protected.includes(r.name));
  const steps = META.public ? [
    { done: false, t: "Watch a staircase find the limit", p: "Two simulated models with hidden thresholds. Each knob gets harder after a right answer and easier after a wrong one.", a: '<button class="btn sm" id="go-quick2">Run demo</button>' },
    { done: false, t: "Turn a knob yourself", p: "See the exact image and question a model gets at each level.", a: '<a class="btn sm" href="#/explore">Explore</a>' },
    { done: false, t: "Test your own model", p: "Install Acuity, then plug in a Python file, local weights, an HTTP endpoint or a hosted API.", a: `<a class="btn sm" href="${REPO}#setup" target="_blank" rel="noopener">Install</a>` },
  ] : [
    { done: connected.length > 0 || picked().length > 0, t: "Plug in your model", p: "A Python file with predict(image, question), local weights, an HTTP endpoint, Ollama or LM Studio, or a hosted API. Test it on one sample task first.", a: '<a class="btn sm" href="#/models/own">Plug in</a>' },
    { done: picked().length > 0 || connected.length > 0, t: "Choose models and difficulty knobs", p: "Pick from the provider's model list, then choose which capabilities and knobs to sweep.", a: '<a class="btn sm" href="#/new">Set up</a>' },
    { done: own.length > 0, t: "Watch the staircases and read the results", p: "Each knob gets harder after a right answer and easier after a wrong one, until it settles at the 50% point.", a: '<button class="btn sm" id="go-quick2">Try with mock models</button>' },
  ];
  view.innerHTML = phead("Overview", "Acuity measures the difficulty at which a vision model stops answering correctly, on tasks whose answers are computed by code and checked by six validation gates.",
    `<button class="btn" id="go-quick">Run offline demo</button><a class="btn primary" href="#/new">New evaluation</a>`) +
  (d ? `<div class="grid g4">
    ${stat("Validated tasks", d.run.accepted_tasks, `passed all six gates, run ${esc(d.name)}`)}
    ${stat("Model answers", d.thresholds.reduce((a, t) => a + t.trials, 0), "every one cached and re-checkable")}
    ${stat("Knobs measured", new Set(d.thresholds.map((t) => t.capability + t.knob)).size, `across ${d.run.capabilities.length} capabilities`)}
    ${stat("Frontier tasks", d.run.frontier_tasks, "valid tasks every model got wrong")}
  </div>` : "") +
  `<div class="split wide" style="margin-top:16px">
    <div class="stack">
      ${d ? `<section class="card"><div class="chead"><div><h2>Where ${esc(d.thresholds[0]?.model || "the model")} stops seeing</h2><p>From run <a href="#/run/${esc(d.name)}">${esc(d.name)}</a>. The dot is the 50% point on each knob's range, easiest on the left.</p></div><a class="btn sm" href="#/run/${esc(d.name)}">Open run</a></div>
        ${prescriptionRows(d)}</section>` : ""}
      <section class="card"><div class="chead"><div><h2>Recent runs</h2><p>Every run saved under <code>results/</code> on this machine.</p></div><a class="btn sm" href="#/runs">All runs</a></div>${runTable(rs.slice(0, 5))}</section>
    </div>
    <div class="stack">
      <section class="card"><div class="chead"><div><h2>${META.public ? "Try it" : "Evaluate your own model"}</h2><p>${META.public ? "Everything here runs live on the demo server." : "Built or fine-tuned a vision model? Find the exact difficulty at which it stops seeing, on your own machine, before you deploy it."}</p></div></div>
        <ol class="steps">${steps.map((s, i) => `<li class="${s.done ? "done" : ""}"><span class="num">${s.done ? "&#10003;" : i + 1}</span><div><b>${s.t}</b><p>${s.p}</p></div>${s.a}</li>`).join("")}</ol></section>
      ${ref ? `<section class="card"><div class="chead"><div><h2>Check these results yourself</h2><p>Recompute every answer key, image hash, cached reply, score and fit of run ${esc(ref.name)}. No key needed.</p></div></div>
        <div class="cbody row"><button class="btn" id="go-rescore">Rescore ${esc(ref.name)}</button>${d.rescore ? (d.rescore.ok ? '<span class="badge ok">Last rescore passed</span>' : '<span class="badge bad">Last rescore failed</span>') : '<span class="badge plain">Not rescored on this machine yet</span>'}</div></section>` : ""}
      <section class="card"><div class="chead"><div><h2>How a task is made</h2></div></div>
        <ol class="steps">
          <li><span class="num">1</span><div><b>Answer first</b><p>Code computes the answer from a seeded scene description before any image exists.</p></div></li>
          <li><span class="num">2</span><div><b>Render and read back</b><p>Chromium draws the scene; an independent solver re-reads the answer from the page.</p></div></li>
          <li><span class="num">3</span><div><b>Six gates</b><p>Solver agreement, legibility floors, one right answer, needs the image, same answer in every theme, not a duplicate.</p></div></li>
        </ol><div class="cfoot"><span>See it level by level.</span><a class="btn sm" href="#/explore">Open the explorer</a></div></section>
    </div>
  </div>`;
  $("#go-quick").onclick = $("#go-quick2").onclick = () => startJob({ kind: "quick" });
  if (ref) $("#go-rescore").onclick = () => startJob({ kind: "rescore", run: ref.name });
  bindRunRows();
}
const stat = (k, v, s) => `<div class="card stat"><div class="k">${k}</div><div class="v">${esc(v)}</div><div class="s">${s}</div></div>`;
function prescriptionRows(d) {
  const m = d.thresholds[0]?.model;
  return d.thresholds.filter((t) => t.model === m).map((t) => {
    const kd = knobDef(t.capability, t.knob);
    return `<div class="rx"><div><div class="t">${esc(kd.label)} <span class="small">${esc(shortCap(t.capability))}</span></div><div class="d">${t.kind === "break" ? `Breaks at ${esc(t.phrase)}` : esc(t.phrase)}</div></div>${rulerSvg([{ ...t, color: "var(--m0)" }], kd.values.length, 150)}</div>`;
  }).join("");
}
function runTable(rs, selectable = false) {
  if (!rs.length) return `<div class="empty"><b>No runs yet</b>Run the offline demo to see one in about a minute.</div>`;
  return `<div class="tablewrap"><table><thead><tr>${selectable ? '<th scope="col" style="width:40px"><span class="sr">Compare</span></th>' : ""}<th scope="col">Run</th><th scope="col">Models</th><th scope="col" class="hide-s">Capabilities</th><th scope="col" class="n">Answers</th><th scope="col" class="n hide-s">Frontier</th><th scope="col" class="hide-s">Updated</th></tr></thead><tbody>
  ${rs.map((r) => `<tr class="click" data-run="${esc(r.name)}">${selectable ? `<td><input type="checkbox" class="cmp" value="${esc(r.name)}" aria-label="Compare ${esc(r.name)}"></td>` : ""}
    <td><div class="row" style="gap:8px"><a class="runname" href="#/run/${esc(r.name)}">${esc(r.name)}</a>${r.mock ? '<span class="badge mock">Mock</span>' : ""}${r.rescore === true ? '<span class="badge ok">Rescored</span>' : r.rescore === false ? '<span class="badge bad">Rescore failed</span>' : ""}</div></td>
    <td>${r.models.filter((m) => !(m in r.dropped)).map(esc).join(", ") || '<span class="muted">none finished</span>'}${Object.keys(r.dropped).length ? `<div class="small">Dropped: ${Object.keys(r.dropped).map(esc).join(", ")}</div>` : ""}</td>
    <td class="hide-s">${r.capabilities.length}${r.knobs ? `<span class="small"> (${r.knobs.map(esc).join(", ")})</span>` : ""}</td>
    <td class="n">${r.answers}</td><td class="n hide-s">${r.frontier}</td><td class="small hide-s">${when(r.modified)}</td></tr>`).join("")}
  </tbody></table></div>`;
}
function bindRunRows() { $$("tr.click").forEach((tr) => tr.addEventListener("click", (e) => { if (e.target.closest("input,a")) return; location.hash = `#/run/${tr.dataset.run}`; })); }

// ------------------------------------------------------------------------------------------- new evaluation
async function newRun() {
  const provs = await api("/api/providers");
  const builtins = META.models;
  const picks = META.public ? [] : picked();
  const anyReal = builtins.some((m) => m.ready && !m.mock) || picks.length;
  const modelRow = (val, name, sub, ready, extra = "", checked = false) => `<label class="opt ${ready ? "" : "off"}"><input type="checkbox" name="model" value="${esc(val)}" ${ready ? "" : "disabled"} ${checked ? "checked" : ""}>
    <span class="main"><b>${esc(name)}</b><span class="small">${sub}</span></span><span class="side">${extra}</span></label>`;
  view.innerHTML = phead("New evaluation", "Each knob is swept on its own with an adaptive staircase. Every reply is cached, so a stopped run resumes where it left off.") +
  `<form id="f" novalidate>
  <section class="card"><div class="chead"><div><h2>Models</h2><p>${META.public ? "" : "Models need a connected provider. "}Mock models are offline simulators with hidden thresholds, for trying the app.</p></div>${META.public ? "" : '<div class="row"><a class="btn sm" href="#/models/own">Add your own model</a><a class="btn sm" href="#/models/local">Use a local model</a><a class="btn sm" href="#/models">Load models from a provider</a></div>'}</div>
    ${picks.length ? `<div class="sectionlabel" style="margin:12px 16px 4px">Your models</div>${picks.map((p) => { const pv = provs.find((x) => x.name === p.provider); const ok = OWN[p.provider] || (pv && (pv.key || pv.local || (p.provider === "openai" && pv.url)));
      return modelRow(`${p.provider}:${p.id}`, p.label || p.id, `${esc(pv ? pv.title : p.provider)} <span class="mono">${esc(p.id)}</span>${ok ? "" : ", key missing"}`, ok, `<button type="button" class="link small" data-unpick="${esc(p.provider + ":" + p.id)}">Remove</button>`, ok); }).join("")}` : ""}
    <div class="sectionlabel" style="margin:12px 16px 4px">Built in</div>
    ${builtins.map((m) => modelRow(m.name, m.name, `${esc(m.provider)} <span class="mono">${esc(m.id)}</span>${m.ready ? "" : `, needs ${esc(m.needs)}`}`, m.ready, m.mock ? '<span class="badge mock">Mock</span>' : m.ready ? '<span class="badge ok">Ready</span>' : '<span class="badge plain">Not connected</span>', m.mock && !anyReal)).join("")}
    <div class="cbody" style="border-top:1px solid var(--border)" ${META.public ? "hidden" : ""}><div class="field" style="max-width:560px"><label for="extra">Any other model</label><input type="text" id="extra" placeholder="openai:gpt-5-mini, ollama:llava:13b" autocomplete="off"><p class="help">As provider:model id, comma-separated. Providers: ${META.providers.map((p) => `<code>${p}</code>`).join(" ")}</p></div></div>
  </section>
  <section class="card"><div class="chead"><div><h2>Capabilities and difficulty knobs</h2><p>Untick a knob to skip it. Each knob is one staircase per model.</p></div><div class="row"><button type="button" class="btn sm" id="all">Select all</button><button type="button" class="btn sm" id="none">Clear</button></div></div>
    <div class="capgrid">${META.capabilities.map((c, i) => `<div class="cap"><label class="capt"><input type="checkbox" name="cap" value="${c.name}" ${!META.public || i === 0 ? "checked" : ""}><span>${esc(c.title)}<span class="small">${esc(c.real_world)}</span></span></label>
      <div class="chips">${c.knobs.map((k) => `<label class="chip" title="${esc(k.values[0])} to ${esc(k.values[k.values.length - 1])} ${esc(k.unit || "")}"><input type="checkbox" name="knob" data-cap="${c.name}" value="${k.name}" checked>${esc(k.label)}</label>`).join("")}</div></div>`).join("")}</div>
  </section>
  <section class="card"><div class="chead"><div><h2>Run settings</h2></div></div><div class="cbody grid g3">
    <div class="field"><label for="trials">Trials per knob</label><input type="number" id="trials" min="6" max="${META.public ? 20 : 60}" value="${META.public ? 10 : 20}"><p class="help">Up to this many answers per staircase. 20 is enough for a fit.</p></div>
    <div class="field"><label for="seed">Seed</label><input type="number" id="seed" value="2026"><p class="help">Same seed, same tasks: models compared on one seed see identical images.</p></div>
    <div class="field" ${META.public ? "hidden" : ""}><label for="name">Run name</label><input type="text" id="name" value="run-${new Date().toISOString().slice(5, 16).replace(/[-:T]/g, "")}" autocomplete="off"><p class="help">Saved to <code>results/&lt;name&gt;</code>.</p></div>
  </div></section>
  <div class="submitbar"><p id="est"></p><div class="row"><span class="err" id="ferr" role="alert"></span><button class="btn primary" type="submit">Start evaluation</button></div></div></form>`;
  const f = $("#f");
  const sel = () => {
    const ms = $$("input[name=model]:checked", f).map((i) => i.value).concat($("#extra").value.split(",").map((s) => s.trim()).filter(Boolean));
    const caps = $$("input[name=cap]:checked", f).map((i) => i.value);
    const knobs = $$("input[name=knob]:checked", f).filter((i) => caps.includes(i.dataset.cap));
    return { ms, caps, knobs };
  };
  const upd = () => {
    $$("input[name=cap]", f).forEach((c) => $$(`input[data-cap=${c.value}]`, f).forEach((k) => (k.disabled = !c.checked)));
    const { ms, knobs } = sel(); const t = +$("#trials").value || 20;
    const real = ms.filter((m) => !(META.models.find((x) => x.name === m) || {}).mock).length;
    $("#est").innerHTML = `<b>${plural(ms.length, "model")} &times; ${plural(knobs.length, "knob")}</b> = ${plural(ms.length * knobs.length, "staircase")} of up to ${t} trials. ` +
      (real ? `Up to <b>${real * knobs.length * t}</b> API calls, fewer when replies are cached.` : "Offline, no API calls.");
  };
  f.addEventListener("change", upd); f.addEventListener("input", upd); upd();
  $("#all").onclick = () => { $$("input[name=cap],input[name=knob]", f).forEach((i) => (i.checked = true)); upd(); };
  $("#none").onclick = () => { $$("input[name=cap],input[name=knob]", f).forEach((i) => (i.checked = false)); upd(); };
  $$("[data-unpick]").forEach((b) => (b.onclick = () => { setPicked(picked().filter((p) => `${p.provider}:${p.id}` !== b.dataset.unpick)); newRun(); }));
  f.onsubmit = async (e) => {
    e.preventDefault(); $("#ferr").textContent = "";
    const { ms, caps, knobs } = sel();
    const all = caps.every((c) => $$(`input[data-cap=${c}]`, f).every((k) => k.checked));
    try {
      await startJob({ kind: "run", name: $("#name").value, models: ms, capabilities: caps, knobs: all ? [] : knobs.map((k) => k.value), trials: +$("#trials").value, seed: +$("#seed").value }, true);
    } catch (err) { $("#ferr").textContent = err.message; }
  };
}
async function startJob(body, rethrow = false) {
  try { const j = await api("/api/jobs", body); location.hash = `#/live/${j.id}`; }
  catch (e) { if (rethrow) throw e; toast(e.message); }
}

// ------------------------------------------------------------------------------------------- live
async function live(id) {
  if (!id) {
    const js = await api("/api/jobs");
    const cur = js.find((j) => j.status === "running" || j.status === "stopping") || js[0];
    if (!cur) { view.innerHTML = phead("Live", "Progress of the run in progress.") + `<div class="card empty"><b>Nothing is running</b>Start an evaluation, or try the app with the offline demo.<br><a class="btn primary" href="#/new">New evaluation</a> <button class="btn" id="go-quick">Run offline demo</button></div>`; $("#go-quick").onclick = () => startJob({ kind: "quick" }); return; }
    location.replace(`#/live/${cur.id}`); return;
  }
  const st = { lanes: new Map(), trials: 0, correct: 0, tasks: {}, last: null };
  view.innerHTML = `<div class="phead"><div><h1 id="lt">Starting</h1><p id="ls"></p></div><div class="actions" id="lact"></div></div>
  <div class="progress" role="progressbar" aria-label="Staircases finished" aria-valuemin="0" aria-valuemax="100" id="lbar"><span style="width:0"></span></div>
  <div class="split" style="margin-top:16px"><div class="stack">
    <section class="card" id="lanecard"><div class="chead"><div><h2>Staircases</h2><p>One line per model and knob. Up is harder.</p></div><div class="legend"><span><i class="f"></i>right</span><span><i></i>wrong</span></div></div><div id="lanes"></div></section>
    <details class="card"><summary>Command output</summary><pre class="log" id="llog"></pre></details></div>
  <aside class="card now" aria-live="polite"><div class="chead"><h2>Last task shown</h2><span id="nst"></span></div><figure><img id="nimg" alt="The task the model answered last"></figure><p class="small" id="ncap" style="padding:10px 16px">Waiting for the first task</p>
    <div class="counts"><div><b id="cT">0</b><span>answers</span></div><div><b id="cC">0%</b><span>correct</span></div><div><b id="cK">0</b><span>tasks shipped</span></div></div></aside></div>`;
  let since = 0;
  const tick = async () => {
    let j; try { j = await api(`/api/jobs/${id}?since=${since}`); } catch (e) { view.innerHTML = phead("Live", "") + `<div class="card cbody err">${esc(e.message)}</div>`; clearInterval(POLL); return null; }
    since += j.events.length; j.events.forEach((ev) => apply(st, ev));
    drawLive(st, j);
    if (j.status !== "running" && j.status !== "stopping") { clearInterval(POLL); POLL = null; runPill(null); }
    return j;
  };
  const j = await tick();
  if (j && (j.status === "running" || j.status === "stopping")) POLL = setInterval(tick, 700);
}
function apply(st, ev) {
  const key = `${ev.model}|${ev.capability}|${ev.knob}`;
  if (ev.ev === "plan") { st.max = ev.max_trials; ev.staircases.forEach((s) => st.lanes.set(`${s.model}|${s.capability}|${s.knob}`, { ...s, trace: [], done: null })); }
  else if (ev.ev === "trial") { const l = st.lanes.get(key); if (l) l.trace.push([ev.level, ev.correct]); st.trials++; st.correct += ev.correct ? 1 : 0; st.last = ev; }
  else if (ev.ev === "staircase") { const l = st.lanes.get(key); if (l) l.done = ev; }
  else if (ev.ev === "dropped") { st.lanes.forEach((x) => { if (x.model === ev.model && !x.done) x.done = { status: "dropped", reason: ev.reason }; }); }
  else if (ev.ev === "tasks") { st.tasks[ev.capability] = ev.accepted; }
}
function traceSvg(trace, n, color, maxT) {
  const W = 300, H = 40, P = 5, N = Math.max(maxT || 20, trace.length);
  const x = (i) => P + (W - 2 * P) * i / Math.max(1, N - 1), y = (lv) => H - P - (H - 2 * P) * lv / Math.max(1, n - 1);
  const pts = trace.map((t, i) => `${x(i).toFixed(1)},${y(t[0]).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><rect x="${P}" y="${y(n - 1)}" width="${W - 2 * P}" height="${y(0) - y(n - 1)}" fill="var(--sunken)"/>
    <polyline points="${pts}" fill="none" stroke="${color}" stroke-opacity=".55" vector-effect="non-scaling-stroke"/>
    ${trace.map((t, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(t[0]).toFixed(1)}" r="3.2" fill="${t[1] ? color : "#fff"}" stroke="${color}" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`).join("")}</svg>`;
}
function laneResult(l) {
  if (!l.done) return l.trace.length ? `Trial ${l.trace.length}` : "Waiting";
  if (l.done.status === "dropped") return '<span class="badge bad">Dropped</span>';
  const kd = knobDef(l.capability, l.knob);
  if (l.done.threshold == null) return ({ never_failed: "<b>No break</b>", never_passed: "<b>Fails at easiest</b>" })[l.done.status] || "No clear break";
  const t = l.done.threshold, lo = Math.floor(t), f = t - lo, v = kd.values;
  const val = lo >= v.length - 1 ? v[v.length - 1] : (+v[lo] + f * (v[lo + 1] - v[lo]));
  return `Breaks at <b>${typeof val === "number" && !isNaN(val) ? +val.toPrecision(3) : esc(v[Math.round(t)])}</b> ${esc(kd.unit || "")}`;
}
function drawLive(st, j) {
  runPill(j.status === "running" ? j : null);
  $("#lt").textContent = j.label;
  const lanes = [...st.lanes.values()];
  const done = lanes.filter((l) => l.done).length, total = lanes.length || 1;
  const pct = j.status === "done" ? 100 : Math.round(100 * done / total);
  $("#lbar span").style.width = pct + "%"; $("#lbar").setAttribute("aria-valuenow", pct);
  const dur = Math.round(((j.ended || Date.now() / 1000) - j.started));
  const badge = { running: '<span class="badge ok">Running</span>', stopping: '<span class="badge warn">Stopping</span>', done: '<span class="badge info">Finished</span>', failed: '<span class="badge bad">Stopped with an error</span>', stopped: '<span class="badge plain">Stopped</span>' }[j.status];
  $("#ls").innerHTML = `${badge} <span class="muted">&nbsp;${Math.floor(dur / 60)} min ${dur % 60} s${j.kind === "run" ? `, ${done} of ${lanes.length} staircases finished` : ""}</span>`;
  const acts = $("#lact");
  const want = j.status === "running" ? "stop" : j.status === "done" && j.out ? "open" : "none";
  if (acts.dataset.mode !== want) {
    acts.dataset.mode = want;
    acts.innerHTML = want === "stop" ? '<button class="btn danger" id="stop">Stop run</button>' : want === "open" ? `<a class="btn primary" href="#/run/${esc(j.out)}">Open results</a>` : "";
    if (want === "stop") $("#stop").onclick = () => api(`/api/jobs/${j.id}/stop`, {}).then(() => toast("Stopping. Replies so far stay cached."));
  }
  if (j.kind === "run") {
    const models = [...new Set(lanes.map((l) => l.model))];
    $("#lanes").innerHTML = lanes.length ? lanes.map((l) => `<div class="lane ${l.trace.length || l.done ? "" : "wait"}"><div class="who"><span class="sw" style="background:${colorOf(models.indexOf(l.model))}"></span><span class="lw"><b>${esc(knobDef(l.capability, l.knob).label)}</b><span class="small">${esc(shortCap(l.capability))}, ${esc(l.model)}</span></span></div>${traceSvg(l.trace, l.n_levels, colorOf(models.indexOf(l.model)), st.max)}<div class="res">${laneResult(l)}</div></div>`).join("")
      : '<div class="empty">Generating and validating tasks</div>';
  } else {
    $("#lanecard").innerHTML = `<div class="chead"><h2>Output</h2></div><pre class="log">${esc(j.log.join("\n"))}</pre>`;
    $(".now").hidden = true; $("#llog").closest("details").hidden = true;
  }
  if (st.last) {
    const img = $("#nimg"); const src = "/files/" + st.last.image.replace(/\\/g, "/").replace(/^.*?results\//, "results/");
    if (img.dataset.src !== src) { img.dataset.src = src; img.src = src; }
    $("#nst").innerHTML = st.last.correct ? '<span class="badge ok">Right</span>' : '<span class="badge bad">Wrong</span>';
    $("#ncap").textContent = `${st.last.model}, ${shortCap(st.last.capability)}: ${knobDef(st.last.capability, st.last.knob).label}, level ${st.last.level + 1}`;
  }
  $("#cT").textContent = st.trials; $("#cC").textContent = st.trials ? Math.round(100 * st.correct / st.trials) + "%" : "0%";
  $("#cK").textContent = Object.values(st.tasks).reduce((a, b) => a + b, 0);
  $("#llog").textContent = j.log.join("\n");
}
function runPill(j) { $("#runpill").hidden = !j; if (j) { $("#runpill").href = `#/live/${j.id}`; $("#runpilltext").textContent = j.label; } }

// ------------------------------------------------------------------------------------------- runs + compare
async function runs() {
  const rs = await api("/api/runs");
  view.innerHTML = phead("Runs", "Every folder under <code>results/</code> that holds a run. Tick two or more to compare them knob by knob.", '<button class="btn" id="cmpgo" disabled>Compare selected</button><a class="btn primary" href="#/new">New evaluation</a>') +
    `<section class="card">${runTable(rs, true)}</section>`;
  bindRunRows();
  const upd = () => { $("#cmpgo").disabled = $$(".cmp:checked").length < 2; };
  $$(".cmp").forEach((c) => c.addEventListener("change", upd));
  $("#cmpgo").onclick = () => { location.hash = `#/compare/${$$(".cmp:checked").map((c) => c.value).join(",")}`; };
}
function rulerSvg(rows, n, W = 240) {
  const L = 4, R = 4, lane = 10, H = 6 + lane * rows.length;
  const x = (lv) => L + (W - L - R) * (Math.max(-0.5, Math.min(n - 0.5, lv)) + 0.5) / n;
  return `<svg class="ruler" viewBox="0 0 ${W} ${H}" style="height:${H}px;max-width:${W}px" aria-hidden="true"><rect class="track" x="${L}" y="1" width="${W - L - R}" height="${H - 2}" rx="3"/>
  ${rows.map((r, i) => { const y = 3 + lane * i + lane / 2; const c = r.color;
    if (r.kind === "break") return `${r.ci_level ? `<line x1="${x(r.ci_level[0])}" x2="${x(r.ci_level[1])}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="3" opacity=".3" stroke-linecap="round"/>` : ""}<circle cx="${x(r.threshold_level)}" cy="${y}" r="3.8" fill="${c}"/>`;
    if (r.kind === "nobreak") return `<path d="M${x(n - .5) - 8},${y - 3.5}L${x(n - .5) - 3},${y}L${x(n - .5) - 8},${y + 3.5}" fill="none" stroke="${c}" stroke-width="1.8"/>`;
    if (r.kind === "easiest") return `<path d="M${x(-.5) + 8},${y - 3.5}L${x(-.5) + 3},${y}L${x(-.5) + 8},${y + 3.5}" fill="none" stroke="${c}" stroke-width="1.8"/>`;
    return ""; }).join("")}</svg>`;
}
async function compare(list) {
  const names = (list || "").split(",").filter(Boolean);
  const ds = await Promise.all(names.map((n) => api(`/api/runs/${n}`)));
  $("#crumb").innerHTML = ` / <a href="#/runs">Runs</a> / <b>Compare</b>`;
  const series = []; ds.forEach((d) => [...new Set(d.thresholds.map((t) => t.model))].forEach((m) => series.push({ run: d.name, model: m, mock: d.run.mock })));
  const keys = []; ds.forEach((d) => d.thresholds.forEach((t) => { const k = `${t.capability}|${t.knob}`; if (!keys.includes(k)) keys.push(k); }));
  const find = (s, k) => ds.find((d) => d.name === s.run).thresholds.find((t) => t.model === s.model && `${t.capability}|${t.knob}` === k);
  let lastCap = "";
  view.innerHTML = phead("Compare", "With the same seed every model sees the same task at each level, so the difference comes from the models. The dot is the 50% point, easiest on the left.") +
  `<section class="card"><div class="chead"><div class="models">${series.map((s, i) => `<span><span class="sw" style="background:${colorOf(i)}"></span>${esc(s.model)} <span class="small">in ${esc(s.run)}</span>${s.mock ? ' <span class="badge mock">Mock</span>' : ""}</span>`).join("")}</div></div>
  <div class="tablewrap"><table><thead><tr><th scope="col">Knob</th><th scope="col">Breaking point</th>${series.map((s) => `<th scope="col">${esc(s.model)}</th>`).join("")}</tr></thead><tbody>
  ${keys.map((k) => { const [c, kn] = k.split("|"); const kd = knobDef(c, kn); const rows = series.map((s, i) => ({ ...(find(s, k) || {}), color: colorOf(i) }));
    const g = c !== lastCap ? `<tr class="group"><th colspan="${2 + series.length}">${esc(capTitle(c))}</th></tr>` : ""; lastCap = c;
    return `${g}<tr><th scope="row">${esc(kd.label)}</th><td>${rulerSvg(rows, kd.values.length)}</td>${rows.map((r) => `<td>${r.kind ? (r.kind === "break" ? `Breaks at <b>${esc(r.phrase)}</b>` : esc(r.phrase)) : '<span class="small">Not run</span>'}</td>`).join("")}</tr>`; }).join("")}
  </tbody></table></div></section>`;
}

// ------------------------------------------------------------------------------------------- one run
async function run(name, tab = "summary") {
  const d = await api(`/api/runs/${name}`);
  const r = d.run; const models = r.models.filter((m) => d.thresholds.some((t) => t.model === m));
  $("#crumb").innerHTML = ` / <a href="#/runs">Runs</a> / <b>${esc(name)}</b>`;
  const tabs = [["summary", "Summary"], ["tasks", "Tasks"], ["frontier", "Frontier set"], ["report", "Full report"]];
  view.innerHTML = `<div class="phead"><div><h1>${esc(name)} ${kindBadge(r.mock)}</h1>
    <div class="models">${models.map((m, i) => `<span><span class="sw" style="background:${colorOf(i)}"></span>${esc(m)}</span>`).join("")}${Object.keys(r.dropped_models || {}).length ? `<span class="small">Dropped: ${Object.keys(r.dropped_models).map(esc).join(", ")}</span>` : ""}<span class="small">Seed ${esc(r.seed)}</span></div></div>
    <div class="actions"><button class="btn" id="rs">Rescore with no key</button>${d.report ? `<a class="btn" href="${d.report}" target="_blank" rel="noopener">Open report</a>` : ""}</div></div>
  <nav class="subtabs" aria-label="Run sections">${tabs.map(([k, l]) => `<a href="#/run/${esc(name)}/${k}" ${k === tab ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav><div id="tab"></div>`;
  $("#rs").onclick = () => startJob({ kind: "rescore", run: name });
  $("#rs").hidden = META.public && !META.protected.includes(name);
  const el = $("#tab");
  if (tab === "summary") runSummary(el, d, models);
  else if (tab === "tasks" || tab === "frontier") await runTasks(el, name, tab === "frontier");
  else el.innerHTML = d.report ? `<iframe class="report" src="${d.report}" title="Acuity report for ${esc(name)}"></iframe>` : '<div class="card empty">No report yet.</div>';
}
function runSummary(el, d, models) {
  const r = d.run; const rs = d.rescore;
  let lastCap = "";
  const rows = [];
  r.capabilities.forEach((c) => [...new Set(d.thresholds.filter((t) => t.capability === c).map((t) => t.knob))].forEach((k) => rows.push([c, k])));
  el.innerHTML = `<div class="grid g4">
    ${stat("Validated tasks", r.accepted_tasks, "passed all six gates")}
    ${stat("Model answers", d.thresholds.reduce((a, t) => a + t.trials, 0), `${plural(d.thresholds.length, "staircase")}`)}
    ${stat("Frontier tasks", r.frontier_tasks, "valid, and every model got them wrong")}
    ${stat("Rescore", rs ? (rs.ok ? "Passed" : "Failed") : "Not run", rs ? `${esc(rs.responses_in_cache)} cached replies found` : "Re-checks this run with no key")}
  </div>
  <section class="card" style="margin-top:16px"><div class="chead"><div><h2>Prescriptions</h2><p>The level of each knob at which the model drops to 50% correct, with a 90% interval.</p></div></div>
  <div class="tablewrap"><table><thead><tr><th scope="col">Knob</th><th scope="col" class="hide-s">Range</th><th scope="col">Breaking point</th><th scope="col">Result</th></tr></thead><tbody>
  ${rows.map(([c, k]) => { const kd = knobDef(c, k);
    const xs = models.map((m, i) => ({ ...(d.thresholds.find((t) => t.model === m && t.capability === c && t.knob === k) || {}), color: colorOf(i), model: m }));
    const g = c !== lastCap ? `<tr class="group"><th colspan="4">${esc(capTitle(c))}</th></tr>` : ""; lastCap = c;
    return `${g}<tr><th scope="row">${esc(kd.label)}</th><td class="small hide-s">${esc(kd.values[0])} to ${esc(kd.values[kd.values.length - 1])} ${esc(kd.unit || "")}</td><td>${rulerSvg(xs, kd.values.length)}</td>
      <td>${xs.map((x) => `<div>${models.length > 1 ? `<span class="sw" style="background:${x.color}"></span> ` : ""}${x.kind ? (x.kind === "break" ? `Breaks at <b>${esc(x.phrase)}</b>` : esc(x.phrase)) : "Not run"} <span class="small">${x.trials ? `${x.correct} of ${x.trials} right` : ""}</span></div>`).join("")}</td></tr>`; }).join("")}
  </tbody></table></div></section>
  ${d.findings ? `<section class="card" style="margin-top:16px"><div class="chead"><div><h2>Findings</h2><p>Written from this run's own numbers. Also saved as <code>report/findings.md</code>.</p></div></div><div class="md">${md(d.findings.replace(/^# .*\n/, ""))}</div></section>` : ""}`;
}
function md(src) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>").replace(/\*(.+?)\*/g, "<i>$1</i>");
  const out = []; let list = false, table = [];
  const flush = () => { if (list) { out.push("</ul>"); list = false; } if (table.length) { const rows = table.filter((r) => !/^\|[-| :]+\|$/.test(r)).map((r) => r.slice(1, -1).split("|").map((c) => c.trim()));
    out.push(`<div class="tablewrap"><table><thead><tr>${rows[0].map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.slice(1).map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`); table = []; } };
  src.split("\n").forEach((l) => {
    if (l.startsWith("|")) { if (list) { out.push("</ul>"); list = false; } table.push(l.trim()); return; }
    if (table.length) flush();
    if (l.startsWith("## ")) { flush(); out.push(`<h2>${inline(l.slice(3))}</h2>`); }
    else if (l.startsWith("- ")) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${inline(l.slice(2))}</li>`); }
    else if (l.trim()) { flush(); out.push(`<p>${inline(l)}</p>`); }
  });
  flush(); return out.join("");
}
async function runTasks(el, name, frontierOnly) {
  const caps = META.capabilities;
  el.innerHTML = `${frontierOnly ? `<p class="muted" style="margin-bottom:16px">Validated tasks that every model that saw them got wrong. Their answers are computed by code, so they are ready for evaluation or training. Exported to <code>results/${esc(name)}/frontier/</code>.</p>` : ""}
    <div class="toolbar"><div class="field"><label for="fc">Capability</label><select id="fc"><option value="">All capabilities</option>${caps.map((c) => `<option value="${c.name}">${esc(c.title)}</option>`).join("")}</select></div>
    ${frontierOnly ? "" : '<div class="field"><label for="fs">Show</label><select id="fs"><option value="all">All tasks</option><option value="wrong">Answered wrongly</option><option value="frontier">Frontier set</option></select></div>'}
    <span class="small" id="fcount"></span></div><div class="tasks" id="tl"></div>`;
  let cur = [];
  const load = async () => {
    const show = frontierOnly ? "frontier" : $("#fs").value;
    const d = await api(`/api/runs/${name}/tasks?capability=${$("#fc").value}&show=${show}`);
    cur = d.tasks;
    $("#fcount").textContent = `${plural(d.total, "task")}${d.total > d.tasks.length ? `, showing the first ${d.tasks.length}` : ""}`;
    $("#tl").innerHTML = cur.length ? cur.map((t, i) => `<button class="task" data-i="${i}"><img loading="lazy" src="${t.image}" alt="${esc(shortCap(t.capability))} task"><span class="meta"><span>${t.sweep ? `${esc(knobDef(t.capability, t.sweep.knob).label)}, level ${t.sweep.level + 1}` : esc(shortCap(t.capability))}</span><span class="marks">${t.answers.map((a) => `<i class="dot ${a.correct ? "ok" : "no"}" title="${esc(a.model)}: ${a.correct ? "right" : "wrong"}"></i>`).join("")}</span></span></button>`).join("") : '<div class="card empty" style="grid-column:1/-1">No tasks match.</div>';
  };
  el.addEventListener("change", load);
  el.addEventListener("click", (e) => { const b = e.target.closest(".task"); if (b) openTask(cur[+b.dataset.i]); });
  await load();
}
function openTask(t) {
  const fmt = (v) => (v === null || v === undefined ? "no usable answer" : esc(v));
  $("#zoomtitle").textContent = `${shortCap(t.capability)}${t.sweep ? `, ${knobDef(t.capability, t.sweep.knob).label} level ${t.sweep.level + 1}` : ""}`;
  $("#zoombody").innerHTML = `<div class="detail"><img src="${t.image}" alt="${esc(t.question)}"><div class="side">
    <p><b>${esc(t.question)}</b></p>
    <h3>Answer, computed by code</h3><p><b class="pass">${esc(t.answer)}</b>${t.tolerance ? ` <span class="small">within ${esc(+(+t.tolerance).toPrecision(3))}</span>` : ""}</p>
    <h3>Model answers</h3><ul class="kv">${t.answers.map((a) => `<li><span class="badge ${a.correct ? "ok" : "bad"}">${a.correct ? "Right" : "Wrong"}</span><span><b>${esc(a.model)}</b> said ${fmt(a.parsed)}${a.mistake ? `<span class="small">${esc(a.mistake)}</span>` : ""}</span></li>`).join("") || "<li>None</li>"}</ul>
    <h3>Validation gates</h3><ul class="kv">${t.gates.map((g) => `<li><span class="badge ${g.passed ? "ok" : "bad"}">${g.passed ? "Pass" : "Fail"}</span><span>${esc(GATE[g.gate] || g.gate)}${g.detail ? `<span class="small">${esc(g.detail.slice(0, 140))}</span>` : ""}</span></li>`).join("")}</ul>
    <p class="small" style="margin-top:12px">Task <span class="mono">${esc(t.task_id)}</span>, theme ${esc(t.theme)}${t.frontier ? ", in the frontier set" : ""}.</p></div></div>`;
  $("#zoom").showModal();
}

// ------------------------------------------------------------------------------------------- explorer
function explore() {
  const caps = META.capabilities;
  view.innerHTML = phead("Explorer", "Turn one knob and see exactly what a model is shown at each level. Each image is rendered now, its answer computed first and confirmed by the independent solver.") +
  `<div class="split" style="grid-template-columns:320px minmax(0,1fr)"><section class="card"><form id="xf" class="cbody stack" onsubmit="return false">
    <div class="field"><label for="xc">Capability</label><select id="xc">${caps.map((c) => `<option value="${c.name}">${esc(c.title)}</option>`).join("")}</select></div>
    <div class="field"><label for="xk">Knob</label><select id="xk"></select></div>
    <div class="field"><label for="xl">Level</label><input type="range" id="xl" min="0" value="0"><div class="ticks"><span>Easiest</span><span>Hardest</span></div><p class="levelname" id="xv"></p><p class="small" id="xr"></p></div>
    <div class="grid g2" style="gap:10px"><div class="field"><label for="xt">Theme</label><select id="xt">${["light", "dark", "blueprint", "sepia", "industrial"].map((t) => `<option>${t}</option>`).join("")}</select></div>
    <div class="field"><label for="xs">Seed</label><input type="number" id="xs" value="1"></div></div>
    <button class="btn" id="xn" type="button">New scene</button></form></section>
    <section class="card"><div class="stage" id="xstage"><img id="ximg" alt=""></div><div class="cbody"><p id="xq"></p><ul class="kv" id="xchk" style="margin-top:12px"></ul></div></section></div>`;
  const fillKnobs = () => { const c = caps.find((x) => x.name === $("#xc").value); $("#xk").innerHTML = c.knobs.map((k) => `<option value="${k.name}">${esc(k.label)}</option>`).join(""); setKnob(); };
  const setKnob = () => { const kd = knobDef($("#xc").value, $("#xk").value); $("#xl").max = kd.values.length - 1; $("#xl").value = 0; render(); };
  let seq = 0, timer;
  const render = () => {
    const kd = knobDef($("#xc").value, $("#xk").value), lv = +$("#xl").value;
    $("#xv").textContent = `${kd.values[lv]} ${kd.unit || ""}`; $("#xr").textContent = `Level ${lv + 1} of ${kd.values.length}. Range ${kd.values[0]} to ${kd.values[kd.values.length - 1]}.`;
    clearTimeout(timer); timer = setTimeout(async () => {
      const my = ++seq; $("#xstage").classList.add("busy");
      try {
        const r = await api("/api/sample", { capability: $("#xc").value, knob: $("#xk").value, level: lv, theme: $("#xt").value, seed: +$("#xs").value });
        if (my !== seq) return;
        $("#ximg").src = r.png; $("#ximg").alt = r.question;
        $("#xq").innerHTML = `<b>${esc(r.question)}</b><br><span class="muted">Answer computed from the scene description:</span> <b class="pass">${esc(r.answer)}</b>`;
        const agree = String(r.rederived) === String(r.answer) || Math.abs(+r.rederived - +r.answer) <= (+r.tolerance || 0) + 1e-9;
        $("#xchk").innerHTML = `<li><span class="badge ${agree ? "ok" : "bad"}">${agree ? "Agrees" : "Disagrees"}</span><span>The independent solver read <b>${esc(r.rederived)}</b> from the rendered page</span></li>` +
          (r.legibility.length ? r.legibility.map((x) => `<li><span class="badge bad">Too hard to read</span><span>${esc(x)}</span></li>`).join("") : '<li><span class="badge ok">Legible</span><span>Every floor passed: size, contrast, visibility</span></li>');
      } catch (e) { $("#xq").innerHTML = `<span class="err">${esc(e.message)}</span>`; }
      finally { if (my === seq) $("#xstage").classList.remove("busy"); }
    }, 180);
  };
  $("#xc").onchange = fillKnobs; $("#xk").onchange = setKnob; $("#xl").oninput = render; $("#xt").onchange = render; $("#xs").onchange = render;
  $("#xn").onclick = () => { $("#xs").value = +$("#xs").value + 1; render(); };
  fillKnobs();
}

// ------------------------------------------------------------------------------------------- models and keys
const LOADED = {};  // provider -> model list from the last successful connect, for this page session
const MONO = { google: "G", openai: "OA", openrouter: "OR", ollama: "OL", local: "LM" };
async function modelsPage(section) {
  const provs = await api("/api/providers");
  view.innerHTML = phead("Models and keys", `Plug in the vision model you built, a model running on this computer, or a hosted API. It lists the models it finds and you pick the ones to evaluate. Keys are tested before they are saved to <code>.env</code> in <code>${esc(META.root)}</code>, which git ignores, and are only ever sent to that provider.`) +
  ownModelCard() +
  `<section class="card" id="local"><div class="chead"><div><h2>Local models</h2><p>Test the model you will actually deploy, on your own machine. No key, and no image leaves this computer.</p></div></div>${provs.filter((p) => p.local).map(providerBlock).join("")}</section>
  <section class="card"><div class="chead"><div><h2>Hosted APIs</h2><p>Models behind an API key.</p></div></div>${provs.filter((p) => !p.local).map(providerBlock).join("")}</section>
  <section class="card"><div class="chead"><div><h2>Picked for evaluation</h2><p>These appear first on the New evaluation page.</p></div><a class="btn sm primary" href="#/new">New evaluation</a></div><div id="pickedlist"></div></section>
  <section class="card"><div class="chead"><div><h2>Built-in models</h2><p>Short names used in the committed runs. Any other model works as <code>provider:model id</code>.</p></div></div>
  <div class="tablewrap"><table><thead><tr><th scope="col">Name</th><th scope="col">Provider</th><th scope="col">Model id</th><th scope="col">Status</th></tr></thead><tbody>
  ${META.models.map((m) => `<tr><td><b>${esc(m.name)}</b></td><td>${esc(m.provider)}</td><td><span class="mono">${esc(m.id)}</span></td><td>${m.mock ? '<span class="badge mock">Mock, always ready</span>' : m.ready ? '<span class="badge ok">Ready</span>' : `<span class="badge plain">Needs ${esc(m.needs)}</span>`}</td></tr>`).join("")}
  </tbody></table></div></section>`;
  provs.forEach(bindProvider);
  bindOwnModel();
  drawPicked();
  if (section === "local" || section === "own") $("#" + section).scrollIntoView();
}
function providerBlock(p) {
  const on = p.key || (p.name === "openai" && p.url);
  const status = p.local ? '<span class="badge plain">No key needed</span>' : on ? '<span class="badge ok">Key saved</span>' : '<span class="badge plain">Not connected</span>';
  const dockerHint = p.local && p.in_docker ? " The app is running in Docker: use http://host.docker.internal instead of localhost." : "";
  return `<div class="prov" id="prov-${p.name}"><div class="logo" aria-hidden="true">${MONO[p.name]}</div><div><div class="row" style="gap:8px"><h3>${esc(p.title)}</h3>${status}</div><p class="desc">${esc(p.blurb)}</p>
    <form data-p="${p.name}" autocomplete="off">
      ${p.key_env ? `<div class="field"><label for="key-${p.name}">API key</label><div class="formrow"><input type="password" id="key-${p.name}" name="key" placeholder="${p.key ? `Saved (${esc(p.key)}). Paste a new key to replace it.` : "Paste your key"}" spellcheck="false"><button type="button" class="btn" data-show>Show</button></div></div>` : ""}
      ${p.url_env ? `<div class="field"><label for="url-${p.name}">Server address</label><input type="url" id="url-${p.name}" name="url" placeholder="${esc(p.url || p.default_url)}" spellcheck="false"><p class="help">Leave empty for ${esc(p.url || p.default_url)}.${dockerHint}</p></div>` : ""}
      <div class="row"><button class="btn primary" type="submit">${p.local ? "Test connection" : on ? "Test and load models" : "Connect and load models"}</button>${p.key ? '<button class="btn danger" type="button" data-forget>Remove key</button>' : ""}<span class="result" data-result></span></div>
    </form><div data-models>${LOADED[p.name] ? "" : ""}</div></div><div></div></div>`;
}
function bindProvider(p) {
  const box = $(`#prov-${p.name}`), f = $("form", box);
  const show = $("[data-show]", box); if (show) show.onclick = () => { const i = $("input[name=key]", f); i.type = i.type === "password" ? "text" : "password"; show.textContent = i.type === "password" ? "Show" : "Hide"; };
  const forget = $("[data-forget]", box); if (forget) forget.onclick = async () => { await api("/api/providers/forget", { provider: p.name }); delete LOADED[p.name]; META = await api("/api/meta"); toast(`Removed the ${p.title} key from .env.`); modelsPage(); };
  if (LOADED[p.name]) drawModelList(p, LOADED[p.name]);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const res = $("[data-result]", box); res.innerHTML = '<span class="muted">Checking with the provider</span>';
    const body = { provider: p.name, key: f.key ? f.key.value.trim() : "", url: f.url ? f.url.value.trim() : "" };
    try {
      const r = await api("/api/providers/connect", body);
      if (!r.ok) { res.innerHTML = `<span class="err">${esc(r.error)}</span>`; return; }
      LOADED[p.name] = r.models; META = await api("/api/meta");
      const vis = r.models.filter((m) => m.vision === true).length;
      toast(`${p.title} connected. ${plural(r.models.length, "model")} available.`);
      await modelsPage(p.local ? "local" : undefined);
      $(`#prov-${p.name} [data-result]`).innerHTML = `<span class="pass">Connected.</span> <span class="muted">${plural(r.models.length, "model")}, ${vis} with image input.</span>`;
    } catch (err) { res.innerHTML = `<span class="err">${esc(err.message)}</span>`; }
  };
}
function drawModelList(p, list) {
  const box = $(`#prov-${p.name} [data-models]`);
  box.innerHTML = `<div class="modellist"><div class="bar"><input type="search" placeholder="Filter ${plural(list.length, "model")}" aria-label="Filter models"><label class="row small" style="gap:6px;white-space:nowrap;flex-wrap:nowrap"><input type="checkbox" data-vis checked>Image input only</label></div><div data-rows></div></div>`;
  const rowsEl = $("[data-rows]", box), q = $("input[type=search]", box), vis = $("[data-vis]", box);
  const draw = () => {
    const pk = new Set(picked().map((x) => `${x.provider}:${x.id}`));
    const term = q.value.toLowerCase();
    const shown = list.filter((m) => (!vis.checked || m.vision === true || (m.vision !== false && p.name !== "google" && p.name !== "openrouter" && !list.some((x) => x.vision === true))) && (m.id + " " + m.label).toLowerCase().includes(term)).slice(0, 300);
    rowsEl.innerHTML = shown.length ? shown.map((m) => `<label class="mrow"><input type="checkbox" value="${esc(m.id)}" ${pk.has(`${p.name}:${m.id}`) ? "checked" : ""}><span class="id" title="${esc(m.id)}">${esc(m.id)}</span>${m.free ? '<span class="badge ok">Free</span>' : ""}${m.vision === true ? '<span class="badge plain">Image input</span>' : ""}</label>`).join("") : '<div class="empty">No models match.</div>';
  };
  q.oninput = draw; vis.onchange = draw;
  rowsEl.onchange = (e) => {
    const id = e.target.value, m = list.find((x) => x.id === id);
    const cur = picked().filter((x) => !(x.provider === p.name && x.id === id));
    if (e.target.checked) cur.push({ provider: p.name, id, label: m ? m.label : id });
    setPicked(cur); drawPicked();
  };
  draw();
}
function drawPicked() {
  const el = $("#pickedlist"); if (!el) return;
  const ps = picked();
  el.innerHTML = ps.length ? `<div class="tablewrap"><table><tbody>${ps.map((x) => `<tr><td><b>${esc(x.label || x.id)}</b><div class="small mono">${esc(x.provider)}:${esc(x.id)}</div></td><td class="n"><button class="btn sm" data-un="${esc(x.provider + ":" + x.id)}">Remove</button></td></tr>`).join("")}</tbody></table></div>`
    : '<div class="empty"><b>No models picked yet</b>Connect a provider above, then tick models in its list.</div>';
  $$("[data-un]", el).forEach((b) => (b.onclick = () => { setPicked(picked().filter((x) => `${x.provider}:${x.id}` !== b.dataset.un)); drawPicked(); $$(".mrow input").forEach((i) => { const box = i.closest(".prov"); if (box && `${box.id.slice(5)}:${i.value}` === b.dataset.un) i.checked = false; }); }));
}

// ------------------------------------------------------------------------------------------- your own model
const OWN = {
  python: { tab: "Python file", label: "Path to a .py file or a module name", ph: "examples/my_model.py", def: "examples/my_model.py",
    help: "The file defines <code>predict(image, question)</code>: <code>image</code> is a PIL image, return the answer as text. Replies are cached by the file's hash, so editing the file asks again.",
    code: `from PIL import Image\n\ndef predict(image: Image.Image, question: str) -> str:\n    # call your model here\n    return my_model.generate(image, question)` },
  hf: { tab: "Model weights", label: "Hugging Face model id or local folder", ph: "Qwen/Qwen2.5-VL-3B-Instruct or ./checkpoints/my-vlm", def: "",
    help: 'Loaded on this computer with the transformers image-text-to-text pipeline. Install once: <code>pip install "acuity[hf]"</code>. Set <code>ACUITY_MODEL_VERSION</code> in <code>.env</code> when you retrain, so cached replies are not reused.',
    code: `acuity run --models hf:./checkpoints/my-vlm --out results/mine` },
  http: { tab: "HTTP endpoint", label: "Endpoint URL", ph: "http://127.0.0.1:9000/predict", def: "",
    help: "Acuity sends one POST per task. Any language or server works. A working example: <code>python examples/http_model_server.py</code>.",
    code: `POST {"image": "<base64 PNG>", "question": "...", "prompt": "..."}\n200  {"answer": 42}            (plain text also works)` },
};
function ownModelCard() {
  return `<section class="card" id="own"><div class="chead"><div><h2>Your own model</h2><p>Test a vision model you built or fine-tuned, on your own machine, against tasks whose answers are proven by code.</p></div></div>
    <div class="cbody"><div class="seg" role="tablist">${Object.entries(OWN).map(([k, o], i) => `<button type="button" role="tab" data-own="${k}" aria-selected="${i === 0}">${o.tab}</button>`).join("")}</div>
    <form id="ownf" class="stack" style="margin-top:16px;max-width:760px" autocomplete="off">
      <div class="field"><label for="ownid" id="ownlbl"></label><input type="text" id="ownid" spellcheck="false"><p class="help" id="ownhelp"></p></div>
      <pre class="snippet" id="owncode"></pre>
      <div class="row"><select id="owncap" aria-label="Sample task" style="width:auto">${META.capabilities.map((c) => `<option value="${c.name}">${esc(c.title)}</option>`).join("")}</select>
        <button class="btn primary" type="submit">Test with a sample task</button><button class="btn" type="button" id="ownadd">Add to evaluation</button></div>
      <div id="ownres"></div></form></div></section>`;
}
function bindOwnModel() {
  let kind = "python";
  const setKind = (k) => { kind = k; const o = OWN[k];
    $$("[data-own]").forEach((b) => b.setAttribute("aria-selected", b.dataset.own === k));
    $("#ownlbl").textContent = o.label; $("#ownid").placeholder = o.ph; $("#ownid").value = o.def; $("#ownhelp").innerHTML = o.help; $("#owncode").textContent = o.code; $("#ownres").innerHTML = ""; };
  $$("[data-own]").forEach((b) => (b.onclick = () => setKind(b.dataset.own)));
  setKind("python");
  const name = () => { const v = $("#ownid").value.trim(); return v ? `${kind}:${v}` : ""; };
  $("#ownf").onsubmit = async (e) => {
    e.preventDefault(); const m = name(); const res = $("#ownres");
    if (!m) { res.innerHTML = '<p class="err">Fill in the field above first.</p>'; return; }
    res.innerHTML = '<p class="muted">Rendering a task and asking the model</p>';
    try {
      const r = await api("/api/try", { model: m, capability: $("#owncap").value });
      if (!r.ok) { res.innerHTML = `<div class="result err">${esc(r.error)}</div>`; return; }
      res.innerHTML = `<div class="tryres"><img src="${r.image}" alt="${esc(r.question)}"><div><div class="row" style="gap:8px"><span class="badge ok">Connected</span><span class="badge ${r.correct ? "ok" : "bad"}">${r.correct ? "Right" : "Wrong"}</span><span class="small">${r.seconds} s${r.cached ? ", from cache" : ""}</span></div>
        <ul class="kv" style="margin-top:10px"><li><span class="small" style="width:90px;display:inline-block">Question</span><span>${esc(r.question)}</span></li><li><span class="small" style="width:90px;display:inline-block">Model said</span><span class="mono">${esc(r.reply)}</span></li><li><span class="small" style="width:90px;display:inline-block">Read as</span><span>${esc(r.parsed ?? "no usable answer")}</span></li><li><span class="small" style="width:90px;display:inline-block">Answer</span><span class="pass">${esc(r.answer)}</span></li></ul>
        <p class="small" style="margin-top:8px">One right or wrong answer says little; the evaluation finds where it breaks. Add it and start an evaluation.</p></div></div>`;
    } catch (err) { res.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
  };
  $("#ownadd").onclick = () => { const v = $("#ownid").value.trim(); if (!v) { toast("Fill in the field first."); return; }
    const cur = picked().filter((x) => !(x.provider === kind && x.id === v)); cur.unshift({ provider: kind, id: v, label: v.split(/[\\/]/).pop() });
    setPicked(cur); drawPicked(); toast("Added. It is ticked on the New evaluation page."); };
}

// ------------------------------------------------------------------------------------------- boot
document.addEventListener("click", (e) => { if (e.target.matches("[data-close]") || e.target.id === "zoom") $("#zoom").close(); });
api("/api/jobs").then((js) => runPill(js.find((j) => j.status === "running") || null)).catch(() => {});
route();
