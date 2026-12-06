/* Acuity app. Plain JS, no build step, no external scripts. Hash routes:
   #/  #/new  #/live[/<job>]  #/runs  #/compare/<a>,<b>  #/run/<name>[/tasks|/report]  #/explore  #/settings */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const view = $("#view");
let META = null, POLL = null, ACTIVE_JOB = null;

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

// ------------------------------------------------------------------------------------------- router
const routes = { "": home, new: newRun, live, runs, compare, run, explore, settings };
async function route() {
  clearInterval(POLL); POLL = null;
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  $$(".rail nav a").forEach((a) => a.toggleAttribute("aria-current", a.dataset.nav === (name || "home") || (name === "run" || name === "compare") && a.dataset.nav === "runs"));
  if (a11yFocus.pending) view.focus();
  a11yFocus.pending = true;
  if (!META) META = await api("/api/meta");
  try { await (routes[name] || home)(...rest); } catch (e) { view.innerHTML = `<h1>Something went wrong</h1><p class="err">${esc(e.message)}</p>`; }
}
const a11yFocus = { pending: false };
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------------------------------- overview
async function home() {
  const rs = await api("/api/runs");
  const real = rs.find((r) => r.name === "real");
  view.innerHTML = `
  <div class="hero"><div><h1>Find where your model stops seeing</h1>
    <p class="lede">Acuity turns one difficulty knob up at a time, on tasks whose answers are proven by code, until a vision model drops to 50% correct. That point is its prescription.</p></div>
    <div class="chartmini" aria-hidden="true"><div>E</div><div>FP</div><div>TOZ</div><div>LPED</div><div>PECFD</div><div>EDFCZP</div></div></div>
  <div class="actions">
    <div class="action"><b>Try it with no key</b><p>Two capabilities on two simulated models, about a minute. You watch every staircase live.</p><button class="btn" id="go-quick">Run the offline demo</button></div>
    <div class="action"><b>Test a model</b><p>Pick models, capabilities and knobs. Gemini, any OpenAI-compatible server, OpenRouter or Ollama.</p><a class="btn ghost" href="#/new">Set up a run</a></div>
    <div class="action"><b>Check our results</b><p>Re-check every answer key, image, cached reply, score and threshold of the real run, with no key.</p><button class="btn ghost" id="go-rescore" ${real ? "" : "disabled"}>Rescore the real run</button></div>
  </div>
  <ol class="steps">
    <li><b>Answer first.</b> Code computes the answer from a seeded scene spec before any image exists.</li>
    <li><b>Six gates.</b> An independent solver, legibility floors and four more checks must all pass.</li>
    <li><b>Staircase.</b> Right answer, harder task. Wrong answer, easier task. It settles at the break.</li>
    <li><b>Prescription.</b> A 50% point per knob with a confidence interval, and the mistake behind it.</li>
  </ol>
  <h2>Runs on this machine</h2>${runTable(rs.slice(0, 6))}
  <p><a href="#/runs">All runs and comparisons</a></p>`;
  $("#go-quick").onclick = () => startJob({ kind: "quick" });
  if (real) $("#go-rescore").onclick = () => startJob({ kind: "rescore", run: "real" });
  bindRunRows();
}
function runTable(rs, selectable = false) {
  if (!rs.length) return `<p class="empty">No runs yet. Start with the offline demo above.</p>`;
  return `<div class="tablewrap"><table><thead><tr>${selectable ? '<th scope="col"><span class="sr">Compare</span></th>' : ""}<th scope="col">Run</th><th scope="col">Models</th><th scope="col">Capabilities</th><th scope="col" class="n">Tasks</th><th scope="col" class="n">Answers</th><th scope="col" class="n opt">Frontier</th><th scope="col" class="opt">Updated</th></tr></thead><tbody>
  ${rs.map((r) => `<tr class="link" data-run="${esc(r.name)}">${selectable ? `<td><input type="checkbox" class="cmp" value="${esc(r.name)}" aria-label="Compare ${esc(r.name)}"></td>` : ""}
    <td><a href="#/run/${esc(r.name)}"><b>${esc(r.name)}</b></a> <span class="tag ${r.mock ? "mock" : "real"}">${r.mock ? "MOCK" : "real"}</span>${r.rescore === true ? ' <span class="tag real">rescored</span>' : r.rescore === false ? ' <span class="tag bad">rescore failed</span>' : ""}</td>
    <td>${r.models.map(esc).join(", ")}${Object.keys(r.dropped).length ? `<br><span class="small">dropped: ${Object.keys(r.dropped).map(esc).join(", ")}</span>` : ""}</td>
    <td>${r.capabilities.length}${r.knobs ? `<span class="small">, knobs: ${r.knobs.map(esc).join(", ")}</span>` : ""}</td>
    <td class="n">${r.tasks}</td><td class="n">${r.answers}</td><td class="n opt">${r.frontier}</td><td class="small opt">${when(r.modified)}</td></tr>`).join("")}
  </tbody></table></div>`;
}
function bindRunRows() { $$("tr.link").forEach((tr) => tr.addEventListener("click", (e) => { if (e.target.closest("input,a")) return; location.hash = `#/run/${tr.dataset.run}`; })); }

// ------------------------------------------------------------------------------------------- new run
function newRun() {
  const ready = META.models.filter((m) => m.ready);
  view.innerHTML = `<h1>New run</h1><p class="lede">Each knob is swept on its own with a staircase. Every reply is cached, so a stopped run resumes where it left off.</p>
  <form id="f" novalidate>
  <fieldset><legend>Models</legend><p class="hint">Models without a key are greyed out; add keys in <a href="#/settings">Settings</a>. Mock models are offline simulators with hidden thresholds.</p>
    <div class="choices">${META.models.map((m) => `<label class="choice ${m.ready ? "" : "off"}"><input type="checkbox" name="model" value="${esc(m.name)}" ${m.ready ? "" : "disabled"} ${m.mock && !ready.some((r) => !r.mock) ? "checked" : ""}>
      <span><b>${esc(m.name)}</b>${m.mock ? ' <span class="tag mock">MOCK</span>' : ""}<small>${esc(m.provider)} · ${esc(m.id)}${m.ready ? "" : ` · needs ${esc(m.needs)}`}</small></span></label>`).join("")}</div>
    <div class="field" style="max-width:520px;margin-top:14px"><label for="extra">Any other model, as provider:model id (comma-separated)</label><input type="text" id="extra" placeholder="openai:gpt-5-mini, ollama:llava:13b" autocomplete="off"></div>
  </fieldset>
  <fieldset><legend>Capabilities and knobs</legend><p class="hint">Untick a knob to skip it. Fewer knobs means fewer model calls.</p>
    ${META.capabilities.map((c) => `<div class="capblock"><label><input type="checkbox" name="cap" value="${c.name}" checked> ${esc(c.title)}</label><p>${esc(c.real_world)}</p>
      <div class="knobs">${c.knobs.map((k) => `<label class="knob" title="${esc(k.values.join(" → "))}"><input type="checkbox" name="knob" data-cap="${c.name}" value="${k.name}" checked>${esc(k.label)}</label>`).join("")}</div></div>`).join("")}
  </fieldset>
  <fieldset><legend>Settings</legend><div class="grid2">
    <div class="field"><label for="trials">Trials per knob (up to)</label><input type="number" id="trials" min="6" max="60" value="20"></div>
    <div class="field"><label for="seed">Seed (same seed, same tasks)</label><input type="number" id="seed" value="2026"></div>
    <div class="field"><label for="name">Run name</label><input type="text" id="name" value="run-${new Date().toISOString().slice(5, 16).replace(/[-:T]/g, "")}" autocomplete="off"></div>
  </div></fieldset>
  <p class="estimate" id="est"></p>
  <div class="row"><button class="btn" type="submit">Start run</button><span class="err" id="ferr" role="alert"></span></div></form>`;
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
    $("#est").innerHTML = `<b>${ms.length} model${ms.length === 1 ? "" : "s"} × ${knobs.length} knob${knobs.length === 1 ? "" : "s"}</b> = ${ms.length * knobs.length} staircases of up to ${t} trials. ` +
      (real ? `That is up to <b>${real * knobs.length * t}</b> API calls (fewer when replies are already cached).` : "All offline: no API calls.");
  };
  f.addEventListener("change", upd); f.addEventListener("input", upd); upd();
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
    if (!cur) { view.innerHTML = `<h1>Live</h1><p class="empty">Nothing is running. <a href="#/new">Start a run</a> or <a href="#/">try the offline demo</a>.</p>`; return; }
    location.replace(`#/live/${cur.id}`); return;
  }
  const st = { events: [], lanes: new Map(), plan: [], trials: 0, correct: 0, tasks: {}, last: null };
  view.innerHTML = `<div class="livehead"><div><h1 id="lt">Starting</h1><p class="status" id="ls"></p></div><div class="row" id="lact"></div></div>
  <div class="bar" role="progressbar" aria-label="Staircases finished" aria-valuemin="0" aria-valuemax="100" id="lbar"><span style="width:0"></span></div>
  <p class="small" id="lprog"></p>
  <div class="live"><div><div class="lanes" id="lanes"></div><details class="log"><summary>Command output</summary><pre id="llog"></pre></details></div>
  <aside class="now" aria-live="polite"><figure><img id="nimg" alt="The task the model is answering now"><span class="stamp" id="nst" hidden></span><figcaption id="ncap">Waiting for the first task</figcaption></figure>
  <div class="counts"><div><b id="cT">0</b>answers</div><div><b id="cC">0%</b>correct</div><div><b id="cK">0</b>tasks shipped</div></div></aside></div>`;
  let since = 0;
  const tick = async () => {
    let j; try { j = await api(`/api/jobs/${id}?since=${since}`); } catch (e) { view.innerHTML = `<h1>Live</h1><p class="err">${esc(e.message)}</p>`; clearInterval(POLL); return null; }
    since += j.events.length; j.events.forEach((ev) => apply(st, ev));
    drawLive(st, j);
    if (j.status !== "running" && j.status !== "stopping") { clearInterval(POLL); POLL = null; liveDot(false); }
    return j;
  };
  const j = await tick();
  if (j && (j.status === "running" || j.status === "stopping")) POLL = setInterval(tick, 700);
}
function apply(st, ev) {
  if (ev.ev === "plan") { st.plan = ev.staircases; st.max = ev.max_trials; ev.staircases.forEach((s) => st.lanes.set(`${s.model}|${s.capability}|${s.knob}`, { ...s, trace: [], done: null })); }
  else if (ev.ev === "trial") { const l = st.lanes.get(`${ev.model}|${ev.capability}|${ev.knob}`); if (l) l.trace.push([ev.level, ev.correct]); st.trials++; st.correct += ev.correct ? 1 : 0; st.last = ev; }
  else if (ev.ev === "staircase") { const l = st.lanes.get(`${ev.model}|${ev.capability}|${ev.knob}`); if (l) l.done = ev; }
  else if (ev.ev === "dropped") { const l = st.lanes.get(`${ev.model}|${ev.capability}|${ev.knob}`); if (l) l.done = { status: "dropped", reason: ev.reason }; st.lanes.forEach((x) => { if (x.model === ev.model && !x.done) x.done = { status: "dropped" }; }); }
  else if (ev.ev === "tasks") { st.tasks[ev.capability] = ev.accepted; }
}
function traceSvg(trace, n, color, maxT) {
  const W = 300, H = 42, P = 5, N = Math.max(maxT || 20, trace.length);
  const x = (i) => P + (W - 2 * P) * i / Math.max(1, N - 1), y = (lv) => H - P - (H - 2 * P) * lv / Math.max(1, n - 1);
  const pts = trace.map((t, i) => `${x(i).toFixed(1)},${y(t[0]).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><line x1="${P}" x2="${W - P}" y1="${y(0)}" y2="${y(0)}" stroke="var(--faint)"/>
    <line x1="${P}" x2="${W - P}" y1="${y(n - 1)}" y2="${y(n - 1)}" stroke="var(--faint)"/><polyline points="${pts}" fill="none" stroke="${color}" stroke-opacity=".5" vector-effect="non-scaling-stroke"/>
    ${trace.map((t, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(t[0]).toFixed(1)}" r="3" fill="${t[1] ? color : "var(--paper)"}" stroke="${color}" vector-effect="non-scaling-stroke"/>`).join("")}</svg>`;
}
function laneResult(l) {
  if (!l.done) return l.trace.length ? `trial ${l.trace.length}` : "waiting";
  if (l.done.status === "dropped") return `<span class="err">dropped</span>`;
  const kd = knobDef(l.capability, l.knob);
  if (l.done.threshold == null) return ({ never_failed: "<b>no break</b>", never_passed: "<b>fails at easiest</b>" })[l.done.status] || "no clear break";
  const t = l.done.threshold, lo = Math.floor(t), f = t - lo, v = kd.values;
  const val = lo >= v.length - 1 ? v[v.length - 1] : (+v[lo] + f * (v[lo + 1] - v[lo]));
  return `breaks at <b>${typeof val === "number" ? +val.toPrecision(3) : esc(val)}</b> ${esc(kd.unit || "")}`;
}
function drawLive(st, j) {
  liveDot(j.status === "running");
  $("#lt").textContent = j.label;
  const done = [...st.lanes.values()].filter((l) => l.done).length, total = st.lanes.size || 1;
  const pct = Math.round(100 * done / total);
  $("#lbar span").style.width = (j.status === "done" ? 100 : pct) + "%"; $("#lbar").setAttribute("aria-valuenow", pct);
  const dur = Math.round(((j.ended || Date.now() / 1000) - j.started));
  const word = { running: "Running", stopping: "Stopping", done: "Finished", failed: "Stopped with an error", stopped: "Stopped" }[j.status];
  $("#ls").innerHTML = `<b>${word}</b> after ${Math.floor(dur / 60)} min ${dur % 60} s.` + (j.kind === "run" ? ` ${done} of ${st.lanes.size} staircases finished.` : "");
  $("#lprog").textContent = j.kind === "run" ? "Each line is one staircase. Filled dots are right answers, hollow ones wrong; up is harder." : "";
  const acts = $("#lact");
  const want = j.status === "running" ? "stop" : j.status === "done" && j.out ? "open" : "none";
  if (acts.dataset.mode !== want) {
    acts.dataset.mode = want;
    acts.innerHTML = want === "stop" ? `<button class="btn stop" id="stop">Stop</button>` : want === "open" ? `<a class="btn" href="#/run/${esc(j.out)}">Open results</a>` : "";
    if (want === "stop") $("#stop").onclick = () => api(`/api/jobs/${j.id}/stop`, {}).then(() => toast("Stopping. Finished replies stay cached."));
  }
  if (j.kind === "run") {
    const lanes = [...st.lanes.values()]; const models = [...new Set(lanes.map((l) => l.model))];
    $("#lanes").innerHTML = lanes.map((l) => `<div class="lane ${l.trace.length || l.done ? "" : "wait"}"><div class="who"><span class="sw" style="background:${colorOf(models.indexOf(l.model))}"></span><span class="lw"><b>${esc(knobDef(l.capability, l.knob).label)}</b><span class="small">${esc(shortCap(l.capability))}${models.length > 1 ? `, ${esc(l.model)}` : ""}</span></span></div>${traceSvg(l.trace, l.n_levels, colorOf(models.indexOf(l.model)), st.max)}<div class="res">${laneResult(l)}</div></div>`).join("");
  } else {
    $("#lanes").innerHTML = `<pre class="md">${esc(j.log.join("\n"))}</pre>` + (j.status === "done" && j.kind === "rescore" ? `<p><a class="btn" href="#/run/${esc(j.out)}">Open ${esc(j.out)}</a></p>` : "");
    $(".now").hidden = true;
  }
  if (st.last) {
    const img = $("#nimg"); const src = "/files/" + st.last.image.replace(/^.*?results\//, "results/");
    if (img.dataset.src !== src) { img.dataset.src = src; img.src = src; }
    const s = $("#nst"); s.hidden = false; s.className = "stamp " + (st.last.correct ? "ok" : "no"); s.textContent = st.last.correct ? "Right" : "Wrong";
    $("#ncap").textContent = `${st.last.model} on ${shortCap(st.last.capability)}, ${knobDef(st.last.capability, st.last.knob).label}, level ${st.last.level + 1}`;
  }
  $("#cT").textContent = st.trials; $("#cC").textContent = st.trials ? Math.round(100 * st.correct / st.trials) + "%" : "0%";
  $("#cK").textContent = Object.values(st.tasks).reduce((a, b) => a + b, 0);
  $("#llog").textContent = j.log.join("\n");
}
function liveDot(on) { $("#livedot").hidden = !on; }

// ------------------------------------------------------------------------------------------- runs + compare
async function runs() {
  const rs = await api("/api/runs");
  view.innerHTML = `<h1>Runs</h1><p class="lede">Every folder under <code>results/</code> with a run in it. Tick two or more to compare their prescriptions knob by knob.</p>
  <div class="row" style="margin-bottom:12px"><button class="btn ghost" id="cmpgo" disabled>Compare selected</button></div>${runTable(rs, true)}`;
  bindRunRows();
  const upd = () => { $("#cmpgo").disabled = $$(".cmp:checked").length < 2; };
  $$(".cmp").forEach((c) => c.addEventListener("change", upd));
  $("#cmpgo").onclick = () => { location.hash = `#/compare/${$$(".cmp:checked").map((c) => c.value).join(",")}`; };
}
function rulerSvg(rows, n) {
  const W = 260, L = 6, R = 6, lane = 9, H = 8 + lane * rows.length;
  const x = (lv) => L + (W - L - R) * (Math.max(-0.5, Math.min(n - 0.5, lv)) + 0.5) / n;
  return `<svg class="ruler" viewBox="0 0 ${W} ${H}" style="height:${H}px" aria-hidden="true"><rect class="track" x="${L}" y="2" width="${W - L - R}" height="${H - 4}" rx="3"/>
  ${rows.map((r, i) => { const y = 6 + lane * i + 1; const c = r.color;
    if (r.kind === "break") return `${r.ci_level ? `<line x1="${x(r.ci_level[0])}" x2="${x(r.ci_level[1])}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="3" opacity=".4" stroke-linecap="round"/>` : ""}<circle cx="${x(r.threshold_level)}" cy="${y}" r="4" fill="${c}"/>`;
    if (r.kind === "nobreak") return `<path d="M${x(n - .5) - 7},${y - 4}L${x(n - .5) - 1},${y}L${x(n - .5) - 7},${y + 4}" fill="none" stroke="${c}" stroke-width="2"/>`;
    if (r.kind === "easiest") return `<path d="M${x(-.5) + 7},${y - 4}L${x(-.5) + 1},${y}L${x(-.5) + 7},${y + 4}" fill="none" stroke="${c}" stroke-width="2"/>`;
    return ""; }).join("")}</svg>`;
}
async function compare(list) {
  const names = (list || "").split(",").filter(Boolean);
  const ds = await Promise.all(names.map((n) => api(`/api/runs/${n}`)));
  const series = []; ds.forEach((d) => [...new Set(d.thresholds.map((t) => t.model))].forEach((m) => series.push({ run: d.name, model: m, mock: d.run.mock })));
  const keys = []; ds.forEach((d) => d.thresholds.forEach((t) => { const k = `${t.capability}|${t.knob}`; if (!keys.includes(k)) keys.push(k); }));
  const find = (s, k) => ds.find((d) => d.name === s.run).thresholds.find((t) => t.model === s.model && `${t.capability}|${t.knob}` === k);
  view.innerHTML = `<h1>Compare</h1><p class="lede">Same seed means the same tasks at each level, so differences come from the models. A dot is the 50% point on the knob's range, easiest on the left.</p>
  <div class="row" style="gap:18px;margin-bottom:10px">${series.map((s, i) => `<span><span class="sw" style="background:${colorOf(i)}"></span> ${esc(s.model)} <span class="small">in ${esc(s.run)}</span>${s.mock ? ' <span class="tag mock">MOCK</span>' : ""}</span>`).join("")}</div>
  <div class="tablewrap"><table><thead><tr><th scope="col">Knob</th><th scope="col">Range</th>${series.map((s) => `<th scope="col">${esc(s.model)}</th>`).join("")}</tr></thead><tbody>
  ${keys.map((k) => { const [c, kn] = k.split("|"); const kd = knobDef(c, kn); const rows = series.map((s, i) => ({ ...(find(s, k) || {}), color: colorOf(i) }));
    return `<tr><th scope="row">${esc(shortCap(c))}<br><span class="small">${esc(kd.label)}</span></th><td>${rulerSvg(rows, kd.values.length)}</td>${rows.map((r) => `<td>${r.kind ? (r.kind === "break" ? `breaks at <b>${esc(r.phrase)}</b>` : esc(r.phrase)) : '<span class="small">not run</span>'}</td>`).join("")}</tr>`; }).join("")}
  </tbody></table></div>`;
}

// ------------------------------------------------------------------------------------------- one run
async function run(name, tab = "summary") {
  const d = await api(`/api/runs/${name}`);
  const r = d.run; const models = r.models.filter((m) => d.thresholds.some((t) => t.model === m));
  const tabs = [["summary", "Summary"], ["tasks", "Tasks"], ["frontier", "Frontier set"], ["report", "Full report"]];
  view.innerHTML = `<div class="livehead"><div><h1>${esc(name)} <span class="tag ${r.mock ? "mock" : "real"}" style="vertical-align:middle">${r.mock ? "MOCK" : "real models"}</span></h1>
    <p class="status">${models.map((m, i) => `<span class="sw" style="background:${colorOf(i)}"></span> ${esc(m)}`).join(" &nbsp; ")}${Object.keys(r.dropped_models || {}).length ? ` <span class="small">(dropped: ${Object.keys(r.dropped_models).map(esc).join(", ")})</span>` : ""}</p></div>
    <div class="row"><button class="btn ghost" id="rs">Rescore with no key</button>${d.report ? `<a class="btn ghost" href="${d.report}" target="_blank" rel="noopener">Open report in a new tab</a>` : ""}</div></div>
  <nav class="tabs" aria-label="Run sections">${tabs.map(([k, l]) => `<a href="#/run/${esc(name)}/${k}" ${k === tab ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav><div id="tab"></div>`;
  $("#rs").onclick = () => startJob({ kind: "rescore", run: name });
  const el = $("#tab");
  if (tab === "summary") runSummary(el, d, models);
  else if (tab === "tasks" || tab === "frontier") await runTasks(el, name, tab === "frontier");
  else el.innerHTML = d.report ? `<iframe class="report" src="${d.report}" title="Acuity report for ${esc(name)}"></iframe>` : `<p class="empty">No report yet.</p>`;
}
function runSummary(el, d, models) {
  const r = d.run; const rs = d.rescore;
  const caps = r.capabilities;
  el.innerHTML = `<div class="rescore" aria-label="Run numbers"><div><b>${r.accepted_tasks}</b>validated tasks</div><div><b>${d.thresholds.reduce((a, t) => a + t.trials, 0)}</b>model answers</div><div><b>${d.thresholds.length}</b>staircases</div><div><b>${r.frontier_tasks}</b>frontier tasks</div><div><b>${rs ? (rs.ok ? "passed" : "failed") : "not yet"}</b>rescore check</div></div>
  ${rs ? `<p class="small">Rescore: answer keys ${esc(rs.answer_keys_recomputed)}, images ${esc(rs.images_match_hash)}, cached replies ${esc(rs.responses_in_cache)}, scores ${esc(rs.scores_match)}, thresholds ${esc(rs.thresholds_match)}.</p>` : ""}
  <h2>Prescriptions</h2>
  ${caps.map((c) => { const ks = [...new Set(d.thresholds.filter((t) => t.capability === c).map((t) => t.knob))]; if (!ks.length) return "";
    return `<h3>${esc(capTitle(c))}</h3><div class="tablewrap"><table><tbody>${ks.map((k) => { const kd = knobDef(c, k);
      const rows = models.map((m, i) => ({ ...(d.thresholds.find((t) => t.model === m && t.capability === c && t.knob === k) || {}), color: colorOf(i), model: m }));
      return `<tr><th scope="row" style="width:30%">${esc(kd.label)}<br><span class="small">${esc(kd.values[0])} to ${esc(kd.values[kd.values.length - 1])} ${esc(kd.unit || "")}</span></th><td style="width:270px">${rulerSvg(rows, kd.values.length)}</td>
      <td>${rows.map((x) => `<div><span class="sw" style="background:${x.color}"></span> ${x.kind ? (x.kind === "break" ? `breaks at <b>${esc(x.phrase)}</b>` : esc(x.phrase)) : "not run"} <span class="small">${x.trials ? `${x.correct}/${x.trials} right` : ""}</span></div>`).join("")}</td></tr>`; }).join("")}</tbody></table></div>`; }).join("")}
  ${d.findings ? `<h2>Findings</h2><div class="md">${md(d.findings.replace(/^# .*\n/, ""))}</div>` : ""}`;
}
function md(src) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>").replace(/\*(.+?)\*/g, "<i>$1</i>");
  const out = []; let list = false, table = [];
  const flush = () => { if (list) { out.push("</ul>"); list = false; } if (table.length) { const rows = table.filter((r) => !/^\|[-| ]+\|$/.test(r)).map((r) => r.slice(1, -1).split("|").map((c) => c.trim()));
    out.push(`<table><thead><tr>${rows[0].map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.slice(1).map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`); table = []; } };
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
  el.innerHTML = `<div class="filters"><div class="field"><label for="fc">Capability</label><select id="fc"><option value="">All</option>${caps.map((c) => `<option value="${c.name}">${esc(c.title)}</option>`).join("")}</select></div>
    ${frontierOnly ? "" : `<div class="field"><label for="fs">Show</label><select id="fs"><option value="all">All tasks</option><option value="wrong">Answered wrongly by a model</option><option value="frontier">Frontier set only</option></select></div>`}
    <p class="small" id="fcount" style="margin:0 0 10px"></p></div>
    ${frontierOnly ? `<p class="hint">Validated tasks that every model that saw them got wrong, with code-proven answers. Exported in <code>results/${esc(name)}/frontier/</code> for evaluation or RLVR training.</p>` : ""}
    <div class="tasks" id="tl"></div>`;
  let cur = [];
  const load = async () => {
    const show = frontierOnly ? "frontier" : $("#fs").value;
    const d = await api(`/api/runs/${name}/tasks?capability=${$("#fc").value}&show=${show}`);
    cur = d.tasks;
    $("#fcount").textContent = `${d.total} task${d.total === 1 ? "" : "s"}${d.total > d.tasks.length ? `, showing the first ${d.tasks.length}` : ""}`;
    $("#tl").innerHTML = cur.length ? cur.map((t, i) => `<button class="task" data-i="${i}"><img loading="lazy" src="${t.image}" alt="${esc(shortCap(t.capability))} task"><span>${esc(shortCap(t.capability))}${t.sweep ? `, ${esc(knobDef(t.capability, t.sweep.knob).label)} level ${t.sweep.level + 1}` : ""}</span><span class="marks">${t.answers.map((a) => `<i class="dot ${a.correct ? "ok" : "no"}" title="${esc(a.model)}: ${a.correct ? "right" : "wrong"}"></i>`).join("")}</span></button>`).join("") : `<p class="empty">No tasks match.</p>`;
  };
  el.addEventListener("change", load);
  el.addEventListener("click", (e) => { const b = e.target.closest(".task"); if (b) openTask(cur[+b.dataset.i]); });
  await load();
}
function openTask(t) {
  const fmt = (v) => (v === null || v === undefined ? "no usable answer" : esc(v));
  $("#zoombody").innerHTML = `<div class="detail"><img src="${t.image}" alt="${esc(t.question)}"><div class="side">
    <p><b>${esc(t.question)}</b></p><p>Answer, computed by code: <b class="pass">${esc(t.answer)}</b>${t.tolerance ? ` <span class="small">(within ${esc(+(+t.tolerance).toPrecision(3))})</span>` : ""}</p>
    <h3>Model answers</h3><ul>${t.answers.map((a) => `<li><b>${esc(a.model)}</b> said <b class="${a.correct ? "pass" : "fail"}">${fmt(a.parsed)}</b>${a.mistake ? `<br><span class="small">${esc(a.mistake)}</span>` : ""}</li>`).join("") || "<li>None</li>"}</ul>
    <h3>Validation gates</h3><ul>${t.gates.map((g) => `<li><span class="${g.passed ? "pass" : "fail"}">${g.passed ? "Passed" : "Failed"}</span> ${esc(g.gate)}${g.detail ? `<br><span class="small">${esc(g.detail.slice(0, 140))}</span>` : ""}</li>`).join("")}</ul>
    <p class="small">Task ${esc(t.task_id)}, theme ${esc(t.theme)}${t.frontier ? ", in the frontier set" : ""}.</p></div></div>`;
  $("#zoom").showModal();
}

// ------------------------------------------------------------------------------------------- explorer
function explore() {
  const caps = META.capabilities;
  view.innerHTML = `<h1>Difficulty explorer</h1><p class="lede">Turn one knob and see exactly what a model is asked at each level. Each image is rendered fresh in Chromium, with its answer computed first and checked by the independent solver.</p>
  <div class="explore"><form id="xf" class="side" onsubmit="return false">
    <div class="field"><label for="xc">Capability</label><select id="xc">${caps.map((c) => `<option value="${c.name}">${esc(c.title)}</option>`).join("")}</select></div><br>
    <div class="field"><label for="xk">Knob</label><select id="xk"></select></div><br>
    <div class="field"><label for="xl">Level</label><input type="range" id="xl" min="0" value="0"><p class="levelname" id="xv"></p><p class="small" id="xr"></p></div><br>
    <div class="grid2" style="grid-template-columns:1fr 1fr"><div class="field"><label for="xt">Theme</label><select id="xt">${["light", "dark", "blueprint", "sepia", "industrial"].map((t) => `<option>${t}</option>`).join("")}</select></div>
    <div class="field"><label for="xs">Seed</label><input type="number" id="xs" value="1"></div></div><br>
    <button class="btn ghost" id="xn" type="button">New scene</button></form>
    <div><div class="stage" id="xstage"><img id="ximg" alt=""></div><p id="xq"><b></b></p><ul class="checks" id="xchk"></ul></div></div>`;
  const fillKnobs = () => { const c = caps.find((x) => x.name === $("#xc").value); $("#xk").innerHTML = c.knobs.map((k) => `<option value="${k.name}">${esc(k.label)}</option>`).join(""); setKnob(); };
  const setKnob = () => { const kd = knobDef($("#xc").value, $("#xk").value); $("#xl").max = kd.values.length - 1; $("#xl").value = 0; render(); };
  let seq = 0, timer;
  const render = () => {
    const kd = knobDef($("#xc").value, $("#xk").value), lv = +$("#xl").value;
    $("#xv").textContent = `${kd.values[lv]} ${kd.unit || ""}`; $("#xr").textContent = `Level ${lv + 1} of ${kd.values.length}: ${lv === 0 ? "easiest" : lv === kd.values.length - 1 ? "hardest" : "in between"}. Range ${kd.values[0]} to ${kd.values[kd.values.length - 1]}.`;
    clearTimeout(timer); timer = setTimeout(async () => {
      const my = ++seq; $("#xstage").classList.add("busy");
      try {
        const r = await api("/api/sample", { capability: $("#xc").value, knob: $("#xk").value, level: lv, theme: $("#xt").value, seed: +$("#xs").value });
        if (my !== seq) return;
        $("#ximg").src = r.png; $("#ximg").alt = r.question;
        $("#xq").innerHTML = `<b>${esc(r.question)}</b><br>Answer computed from the spec: <b class="pass">${esc(r.answer)}</b>`;
        const agree = String(r.rederived) === String(r.answer) || Math.abs(+r.rederived - +r.answer) <= (+r.tolerance || 0) + 1e-9;
        $("#xchk").innerHTML = `<li><span class="${agree ? "pass" : "fail"}">${agree ? "Agrees" : "Disagrees"}</span>: the independent solver read <b>${esc(r.rederived)}</b> from the rendered page</li>` +
          (r.legibility.length ? r.legibility.map((x) => `<li><span class="fail">Too hard to read</span>: ${esc(x)}</li>`).join("") : `<li><span class="pass">Legible</span>: every floor passed (size, contrast, visibility)</li>`);
      } catch (e) { $("#xq").innerHTML = `<span class="err">${esc(e.message)}</span>`; }
      finally { if (my === seq) $("#xstage").classList.remove("busy"); }
    }, 180);
  };
  $("#xc").onchange = fillKnobs; $("#xk").onchange = setKnob; $("#xl").oninput = render; $("#xt").onchange = render; $("#xs").onchange = render;
  $("#xn").onclick = () => { $("#xs").value = +$("#xs").value + 1; render(); };
  fillKnobs();
}

// ------------------------------------------------------------------------------------------- settings
function settings() {
  const k = META.keys;
  const row = (name, label, help, type = "password") => `<div class="field"><label for="k-${name}">${label} ${k[name] ? '<span class="tag real">saved</span>' : ""}</label><input type="${type}" id="k-${name}" data-key="${name}" placeholder="${k[name] ? "saved; type to replace" : help}" autocomplete="off"></div>`;
  view.innerHTML = `<h1>Settings</h1><p class="lede">Keys are written to <code>.env</code> in <code>${esc(META.root)}</code>, which git ignores. They never leave this machine except in calls to the provider you choose.</p>
  <form id="kf"><div class="grid2" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr))">
    ${row("GEMINI_API_KEY", "Google AI Studio key", "free at aistudio.google.com/apikey")}
    ${row("OPENROUTER_API_KEY", "OpenRouter key", "for :free models")}
    ${row("OPENAI_API_KEY", "OpenAI-compatible key", "OpenAI or a hosted server")}
    ${row("ACUITY_OPENAI_BASE_URL", "OpenAI-compatible server URL", "https://api.openai.com/v1 or http://localhost:8000/v1", "text")}
    ${row("OLLAMA_HOST", "Ollama address", "http://localhost:11434", "text")}
  </div><p class="row" style="margin-top:18px"><button class="btn" type="submit">Save keys</button><span class="small">Leave a field empty to keep what is saved.</span></p></form>
  <h2>Models</h2><div class="tablewrap"><table><thead><tr><th scope="col">Name</th><th scope="col">Provider</th><th scope="col">Model id</th><th scope="col">Status</th></tr></thead><tbody>
  ${META.models.map((m) => `<tr><td><b>${esc(m.name)}</b>${m.mock ? ' <span class="tag mock">MOCK</span>' : ""}</td><td>${esc(m.provider)}</td><td><code>${esc(m.id)}</code></td><td>${m.ready ? '<span class="pass">Ready</span>' : `<span class="small">Needs ${esc(m.needs)}</span>`}</td></tr>`).join("")}
  </tbody></table></div><p class="small">Any other model works as <code>provider:model id</code> on the New run page, with provider ${META.providers.map((p) => `<code>${p}</code>`).join(", ")}.</p>`;
  $("#kf").onsubmit = async (e) => {
    e.preventDefault();
    const body = {}; $$("[data-key]").forEach((i) => { if (i.value.trim()) body[i.dataset.key] = i.value.trim(); });
    if (!Object.keys(body).length) { toast("Nothing to save."); return; }
    try { META = await api("/api/keys", body); toast("Saved to .env."); settings(); } catch (err) { toast(err.message); }
  };
}

// ------------------------------------------------------------------------------------------- boot
document.addEventListener("click", (e) => { if (e.target.matches("[data-close]") || e.target.id === "zoom") $("#zoom").close(); });
api("/api/jobs").then((js) => liveDot(js.some((j) => j.status === "running"))).catch(() => {});
route();
