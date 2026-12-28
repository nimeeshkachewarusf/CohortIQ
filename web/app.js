const el = (id) => document.getElementById(id),
  fmt = (n) => n.toLocaleString("en-US");
let currentEntry = null;
const entries = [];
let version = 0,
  lookupVersion = 0;
function clearResult(msg = "Run again to update the results.") {
  version++;
  el("refine").hidden = true;
  el("broaden").hidden = true;
  el("review").hidden = true;
  show(null);
  el("status").className = "";
  el("total").textContent = "—";
  el("status").textContent = msg;
  el("bars").replaceChildren();
  el("trace").replaceChildren();
  el("traceText").textContent = "Run a cohort query to see its steps.";
}

function dismiss() {
  lookupVersion++;
  el("results").replaceChildren();
}
function empty() {
  for (const k of ["diagnosis", "drug", "lab", "value"]) el(k).value = "";
  el("age").value = 0;
  el("when").value = "";
  el("window").value = "";
  el("readings").value = 1;
  el("unit").value = "days";
  el("op").value = ">";
}
function update(event) {
  el("review").hidden = true;
  currentEntry = null;
  el("answer").textContent =
    "Ask a full question to start fresh or use “What about…” to refine these filters.";
  el("filters").querySelector(".primary").disabled = false;
  const drug = el("drug").value,
    lab = el("lab").value,
    dx = el("diagnosis").value;
  if (event?.target === el("lab") || !lab) el("value").value = "";
  el("age").disabled = !drug && !lab;
  document.querySelector('label[for="age"]').textContent = drug
    ? "Minimum age at first prescription"
    : lab
      ? "Minimum age at qualifying test"
      : "Minimum age (select a lab or medication)";
  if (!drug && !lab) el("age").value = 0;
  el("when").disabled = !drug || !lab;
  if (!drug || !lab) el("when").value = "";
  el("unit").disabled = el("window").disabled = !el("when").value;
  if (!el("when").value) el("window").value = "";
  el("readings").disabled = !lab;
  if (!lab || event?.target === el("lab")) el("readings").value = 1;
  el("op").disabled = el("value").disabled = !lab;
  let age = Number(el("age").value),
    when = el("when").value;
  const label = (k) => el(k).selectedOptions[0]?.text.split(" · ")[0];
  const units = el("lab").selectedOptions[0]?.text.split(" · ")[1] || "";
  const chips = el("chips");
  chips.replaceChildren();
  function chip(k, text) {
    let b = document.createElement("button");
    b.textContent = text + "  ×";
    b.setAttribute("aria-label", "Remove " + text);
    b.onclick = () => {
      el(k).value = k === "age" ? 0 : "";
      update();
    };
    chips.append(b);
  }
  let sentence = "Count all patients";
  if (dx) {
    sentence += " diagnosed with " + label("diagnosis");
    chip("diagnosis", label("diagnosis"));
  }
  if (drug) {
    sentence += " who received a prescription for " + drug;
    chip("drug", drug);
  }
  if (age) {
    if (drug)
      sentence +=
        " and were at least " + age + " years old at their first prescription";
    chip("age", "Age ≥ " + age);
  }
  if (lab) {
    const test =
      label("lab") +
      " " +
      el("op").value +
      " " +
      (el("value").value || "[enter threshold]") +
      " " +
      units;
    sentence +=
      (drug ? " and had" : " who had") +
      " " +
      test +
      " on at least " +
      el("readings").value +
      (el("readings").value === "1" ? " day" : " distinct days");
    chip("lab", test);
  }
  if (age && !drug && lab) sentence += " at age " + age + " or older";
  if (when) {
    const limit = el("window").value;
    const timing =
      (limit ? "within " + limit + " " + el("unit").value + " " : "") +
      "strictly " +
      when;
    sentence += " " + timing + " the first prescription";
    chip("when", timing);
  }
  el("active").textContent = "Active filters (" + chips.childElementCount + ")";
  el("preview").textContent = sentence + ".";
  clearResult(
    lab && !el("value").value
      ? "Enter a lab threshold to run this query."
      : "Run the query to see the eligible population.",
  );
}
el("filters").oninput = update;
el("clear").onclick = () => {
  empty();
  update();
};
el("new").onclick = () => {
  el("clear").click();
  el("search").value = "";
  el("scope").value = "fresh";
  scopeChanged();
  el("question").value = "";
  tab(false);
  el("question").focus();
};
function scopeChanged() {
  dismiss();
  el("hint").textContent =
    el("scope").value === "fresh"
      ? "Selecting a result replaces all filters."
      : "Selecting a result keeps filters from other categories.";
}
el("scope").onchange = scopeChanged;
el("search").oninput = dismiss;
scopeChanged();
function currentFilters() {
  const f = Object.fromEntries(
    ["diagnosis", "drug", "lab", "op", "age", "value"].map((k) => [
      k,
      el(k).value,
    ]),
  );
  f.after = el("when").value === "after";
  f.before = el("when").value === "before";
  f.window = Number(el("window").value);
  f.unit = el("unit").value;
  f.readings = Number(el("readings").value);
  f.age = Number(f.age);
  f.value = Number(f.value);
  return f;
}
async function run() {
  clearResult("Calculating…");
  const id = version;
  const f = currentFilters();
  const started = performance.now();
  try {
    let r = await fetch("/research", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(f),
      }),
      data = await r.json();
    privacy();
    if (id !== version) return;
    if (r.status === 403) {
      clearResult(
        "This result could reveal a group of fewer than 10 people, either alone or when compared with earlier counts. Even a broader query can be withheld.",
      );
      el("total").textContent = "Withheld";
      el("status").className = "blocked";
      el("traceText").textContent = "The privacy check covers both this query and earlier results. Withheld does not mean fewer than 10 people matched.";
      logRun("Withheld");
      suggest(f);
      revealResult();
      compare();
      return;
    }
    if (!r.ok) return clearResult(data.detail);
    const latency = Math.round(performance.now() - started);
    show(data);
    el("traceText").textContent = data.description + " · " + latency + " ms round trip · Distinct patients";
    data = data.counts;
    el("total").textContent = fmt(data.at(-1));
    logRun(fmt(data.at(-1)) + " patients");
    revealResult();
    el("status").textContent = data.includes(null)
      ? "The final count is available. Some intermediate counts are hidden to protect small groups."
      : "Distinct patients at each step";
    let names = [
      "All patients",
      f.diagnosis && "Diagnosis",
      f.drug && "Medication",
      f.age && f.drug && "Age at first prescription",
      f.lab &&
        (f.age && !f.drug
          ? "Qualifying lab at selected age"
          : f.after
            ? "Later qualifying lab"
            : "Qualifying lab"),
    ].filter(Boolean);
    data.forEach((n, i) => {
      if (n === null) {
        el("bars").insertAdjacentHTML(
          "beforeend",
          '<div class="row">' + names[i] + "<b>Withheld</b></div>",
        );
        return;
      }
      el("bars").insertAdjacentHTML(
        "beforeend",
        '<div class="row">' +
          names[i] +
          "<b>" +
          fmt(n) +
          '</b></div><div class="track"><div class="bar" style="width:' +
          (100 * n) / data[0] +
          '%"></div></div>',
      );
    });
    el("trace").replaceChildren(...el("bars").cloneNode(true).childNodes);
  } catch {
    if (id === version) clearResult("Unable to load results.");
  }
}
function preset() {
  dismiss();
  el("search").value = "";
  el("question").value = "";
  for (let [k, v] of Object.entries({
    drug: "metformin",
    lab: "4548-4",
    diagnosis: "44054006",
    op: ">",
    value: 5.7,
    age: 18,
  }))
    el(k).value = v;
  el("when").value = "after";
  el("window").value = "";
  el("readings").value = 1;
  update();
  if (["drug", "lab", "diagnosis"].some((k) => !el(k).value))
    return clearResult("Preset unavailable on this dataset.");
  run();
}
el("filters").onsubmit = (e) => {
  e.preventDefault();
  run();
};
el("reset").onclick = preset;

el("lookup").onsubmit = async (e) => {
  e.preventDefault();
  dismiss();
  const id = lookupVersion,
    results = el("results");
  results.textContent = "Searching…";
  try {
    const response = await fetch(
      "/search?q=" + encodeURIComponent(el("search").value),
    );
    if (!response.ok) throw Error();
    const hits = await response.json();
    if (id !== lookupVersion) return;
    results.textContent = hits.length
      ? "Choose a clinical concept"
      : "No matching concepts";
    for (const [k, v, label, code] of hits) {
      const b = document.createElement("button");
      b.textContent = k + " · " + label + " · " + code;
      b.onclick = () => {
        if (el("scope").value === "fresh") empty();
        el(k).value = v;
        dismiss();
        update({ target: el(k) });
        if (k === "lab") el("value").focus();
        else el("filters").querySelector(".primary").focus();
      };
      results.append(b);
    }
  } catch {
    if (id === lookupVersion)
      results.textContent = "Search unavailable. Try again.";
  }
};
fetch("/info")
  .then((r) => r.json())
  .then((d) => {
    el("demoNotice").hidden = !d.demo;
    el("sourceName").textContent = d.demo ? "Generated demo" : "MITRE Coherent";
    el("mode").textContent = d.semantic
      ? "Local MiniLM + keyword search"
      : "Keyword and alias search";
    for (let k of ["drug", "lab", "diagnosis"])
      el(k).add(new Option("Any", ""));
    for (let [k, v, label, code] of d.catalog)
      el(k).add(new Option(label + " · " + code, v));
    renderData(d.stats, d.build_seconds);
    empty();
    update();
    privacy();
    el("error").hidden = true;
  })
  .catch(() => {
    el("error").textContent =
      "Unable to load data. Check the server and reload.";
  });
let receipt = null,
  pin = null;
function compare() {
  el("pair").replaceChildren();
  el("unpin").disabled = !pin;
  el("baseline").textContent = receipt
    ? "Current query · " + receipt.description
    : "Run a query in the cohort builder to begin.";
  if (!pin) {
    el("pair").textContent = "No cohort pinned yet.";
    return;
  }
  for (const [name, item] of [
    ["A", pin],
    ["B", receipt === pin ? null : receipt],
  ]) {
    const card = document.createElement("div"),
      n = document.createElement("b");
    n.textContent =
      name +
      " · " +
      (item
        ? fmt(item.counts.at(-1))
        : el("total").textContent === "Withheld"
          ? "Withheld"
          : "Awaiting query");
    card.append(n, item?.description || "");
    el("pair").append(card);
  }
}
function show(item) {
  receipt = item;
  if (item) item.description = el("preview").textContent;
  el("pin").disabled = el("receipt").disabled = !item;
  el("probe").disabled = !item?.filters.lab;
  el("stamp").textContent = item
    ? "Receipt " +
      item.id.slice(0, 10) +
      " · Dataset " +
      item.dataset.slice(0, 10)
    : "";
  el("sweep").replaceChildren();
  el("notice").textContent = "";
  compare();
}
async function privacy() {
  const d = await (await fetch("/privacy")).json();
  el("policy").textContent = "Active policy · " + d.policy;
  el("policyDescription").textContent =
    d.policy === "full partition"
      ? "Each release must leave at least 10 people in every nonempty intersection of prior groups and their complements."
      : "Counts below 10 and small nonempty complements are withheld. Each new group is compared with earlier groups and their complements. Differences of 1–9 members are blocked. Combining three or more totals may still reveal small groups.";
  el("decisions").innerHTML =
    metric("Released queries", fmt(d.released)) +
    metric("Withheld queries", fmt(d.blocked)) +
    metric("Minimum group", "10");
  el("privacy").textContent =
    d.released + " released · " + d.blocked + " withheld this session";
}
el("receipt").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(receipt, null, 2)], { type: "application/json" }),
  );
  link.download = "cohort-" + receipt.id.slice(0, 10) + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
el("pin").onclick = () => {
  pin = receipt;
  compare();
  location.hash = "analysis";
};
el("unpin").onclick = () => {
  pin = null;
  compare();
};
el("question").oninput = () => {
  currentEntry = null;
  el("answer").textContent =
    "Review to update the filters. Start with “What about…” to refine them.";
  el("filters").querySelector(".primary").disabled = true;
  clearResult("Question edited. Review filters before running.");
};
document.querySelectorAll("#examples button").forEach((button) => {
  button.onclick = () => {
    el("question").value = button.dataset.question;
    el("ask").requestSubmit();
  };
});
el("ask").onsubmit = async (e) => {
  e.preventDefault();
  const a = el("answer");
  el("filters").querySelector(".primary").disabled = true;
  clearResult("Reviewing the question…");
  const request = version;
  a.textContent = "Checking the question…";
  try {
    const r = await fetch("/interpret", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: el("question").value,
        previous: el("filters").checkValidity() ? currentFilters() : null,
      }),
    });
    const f = await r.json();
    if (request !== version) return;
    if (!r.ok) {
      clearResult(
        "No query ran. Edit the question or check the manual filters.",
      );
      a.textContent = f.detail + " Current filters unchanged.";
      return;
    }
    applyDraft(f, el("question").value);
    a.textContent =
      "Filters ready. Click “Run cohort query” below to calculate the count.";
  } catch {
    if (request !== version) return;
    clearResult("No query ran. Please try again.");
    a.textContent = "Could not interpret this question.";
  }
};
el("probe").onclick = async () => {
  const id = version,
    note = el("notice"),
    list = el("levels")
      .value.split(",")
      .map((x) => x.trim());
  if (list.length > 5 || list.some((x) => !x || !Number.isFinite(Number(x)))) {
    note.textContent = "Provide one to five numbers.";
    return;
  }
  const base = receipt.filters;
  el("probe").disabled = true;
  el("sweep").replaceChildren();
  note.textContent = "Checking each definition against prior releases…";
  try {
    for (const value of [...new Set([...list.map(Number), base.value])].sort(
      (a, b) => a - b,
    )) {
      const r = await fetch("/research", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...base, value }),
      });
      const d = await r.json();
      if (id !== version) return;
      const card = document.createElement("div"),
        n = document.createElement("b");
      n.textContent = r.ok
        ? fmt(d.counts.at(-1))
        : r.status === 403
          ? "Withheld"
          : "Error";
      card.append(
        base.op + " " + value + (value === base.value ? " · Base" : ""),
        n,
      );
      el("sweep").append(card);
    }
    note.textContent = "Distinct patients · Only the threshold changes.";
  } catch {
    note.textContent = "Could not finish the comparison.";
  } finally {
    privacy();
    if (id === version) el("probe").disabled = false;
  }
};
function route() {
  const target =
    Array.from(document.querySelectorAll("nav a")).find(
      (a) => a.hash === location.hash,
    ) || document.querySelector("nav a");
  document
    .querySelectorAll("section")
    .forEach((s) => (s.hidden = "#" + s.id !== target.hash));
  document
    .querySelectorAll("nav a")
    .forEach((a) =>
      a.setAttribute("aria-current", a === target ? "page" : "false"),
    );
  el("crumb").textContent = target.textContent;
  document.title = target.textContent + " · CohortIQ";
  if (target.hash === "#safety") privacy();
  window.scrollTo(0, 0);
  draw();
}
function tab(search) {
  el("find").hidden = !search;
  el("ask").hidden = search;
  el("catalog").setAttribute("aria-pressed", search);
  el("english").setAttribute("aria-pressed", !search);
}
el("english").onclick = () => tab(false);
el("catalog").onclick = () => tab(true);
el("study").onclick = () => {
  location.hash = "research";
  preset();
};
el("refresh").onclick = privacy;
function metric(title, value) {
  return (
    "<article><span>" +
    title +
    "</span><strong>" +
    value +
    "</strong></article>"
  );
}
function selectStage(index) {
  Array.from(el("flow").children).forEach((button, i) => {
    button.setAttribute("aria-pressed", String(i === index));
    el("stage").children[i].hidden = i !== index;
  });
}
Array.from(el("flow").children).forEach((button, i) => {
  button.onclick = () => selectStage(i);
});
el("viewTrace").onclick = () => selectStage(4);
el("traceText").textContent = "Run a cohort query to see its steps.";

function renderData(stats, seconds) {
  const reasons = new Map();
  let total = 0,
    accepted = 0,
    changed = 0,
    rows = [];
  for (const [name, counts] of Object.entries(stats)) {
    const ok = counts.accepted || 0,
      converted = counts["units changed"] || 0;
    const n = Object.values(counts).reduce((a, b) => a + b, 0) - converted;
    rows.push([name, n]);
    total += n;
    accepted += ok;
    changed += converted;
    const box = document.createElement("article");
    const heading = document.createElement("h2");
    heading.textContent = name + ".csv";
    box.append(heading);
    for (const [key, value] of Object.entries({
      "Source rows": n,
      ...counts,
    })) {
      const line = document.createElement("div");
      line.className = "stat row";
      const label = document.createElement("span");
      label.textContent = key;
      line.append(label, fmt(value));
      box.append(line);
    }
    el("sources").append(box);
    for (const [reason, count] of Object.entries(counts)) {
      if (reason !== "accepted" && reason !== "units changed")
        reasons.set(reason, (reasons.get(reason) || 0) + count);
    }
  }
  el("timings").innerHTML =
    metric("Build time", seconds ? seconds.toFixed(2) + " s" : "—") +
    metric("Source rows / sec", seconds ? fmt(Math.round(total / seconds)) : "—") +
    metric("Accepted", fmt(accepted)) +
    metric("Rejected incl. duplicates", fmt(total - accepted));
  el("stored").textContent = fmt(accepted) + " accepted source rows · " +
    fmt(changed) + " unit conversions";
  if (!reasons.size) el("reasons").textContent = "No rejected rows.";
  for (const [reason, count] of [...reasons].sort((a,b) => b[1] - a[1])) {
    const line = document.createElement("div");
    line.className = "row stat";
    const label = document.createElement("span");
    label.textContent = reason;
    line.append(label, fmt(count));
    const track = document.createElement("div");
    track.className = "track";
    const bar = document.createElement("div");
    bar.className = "bar";
    bar.style.width = (100 * count / (total - accepted)) + "%";
    track.append(bar);
    el("reasons").append(line, track);
  }
  el("kpis").innerHTML =
    metric("Patients", fmt(stats.patients.accepted || 0)) +
    metric("Source rows", fmt(total)) +
    metric("Units normalized", fmt(changed)) +
    metric("Rows excluded", fmt(total - accepted));
  for (const [name, n] of rows) {
    const line = document.createElement("div");
    line.className = "row stat";
    const label = document.createElement("span");
    label.textContent = name;
    line.append(label, fmt(n));
    const track = document.createElement("div");
    track.className = "track";
    track.innerHTML =
      '<div class="bar" style="width:' + (100 * n) / (total || 1) + '%"></div>';
    el("distribution").append(line, track);
  }
  const rate = (100 * accepted) / (total || 1);
  el("ring").style.setProperty("--rate", rate + "%");
  el("rate").textContent = rate.toFixed(2) + "%";
  el("legend").innerHTML =
    '<div class="row"><span>Accepted</span>' +
    fmt(accepted) +
    '</div><div class="row"><span>Excluded</span>' +
    fmt(total - accepted) +
    "</div>";
}
function draw() {
  const c = el("helix"),
    w = c.clientWidth,
    h = c.clientHeight;
  if (!w) return;
  c.width = w * 2;
  c.height = h * 2;
  const ctx = c.getContext("2d");
  ctx.scale(2, 2);
  for (let i = -6; i < 65; i++) {
    const x = (i * w) / 57,
      t = i * 0.15 - 0.9,
      y = h * (0.74 - (0.52 * x) / w),
      r = h * 0.31 * Math.sin(t);
    ctx.strokeStyle = "#91fbd45c";
    ctx.beginPath();
    ctx.moveTo(x, y - r);
    ctx.lineTo(x + 20, y + r);
    ctx.stroke();
    for (let sign of [-1, 1]) {
      ctx.fillStyle = sign > 0 ? "#98f1bf" : "#70d5ec";
      ctx.beginPath();
      ctx.arc(
        x + (sign > 0 ? 20 : 0),
        y + r * sign,
        3 + sign * 1.6 * Math.cos(t),
        0,
        Math.PI * 2,
      );
      ctx.fill();
    }
  }
}
window.addEventListener("hashchange", route);
window.addEventListener("resize", draw);
route();

function summarize(f) {
  const selected = (k) =>
    Array.from(el(k).options)
      .find((o) => o.value === f[k])
      ?.text.split(" · ")[0] || f[k];
  const parts = {};
  if (f.diagnosis) parts.Diagnosis = selected("diagnosis");
  if (f.drug) parts.Medication = f.drug;
  if (f.age)
    parts.Age = "≥ " + f.age + (f.drug ? " at first prescription" : " at test");
  if (f.lab) {
    parts.Lab = f.lab === "4548-4" ? "HbA1c" : selected("lab");
    const unit =
      Array.from(el("lab").options)
        .find((o) => o.value === f.lab)
        ?.text.split(" · ")[1] || "";
    parts.Threshold = f.op + " " + f.value + " " + unit;
    if (f.readings > 1) parts.Frequency = f.readings + " distinct days";
  }
  if (f.after || f.before) {
    parts.Timing = (f.after ? "After" : "Before") + " first prescription";
    parts.Window = f.window ? f.window + " " + f.unit : "No limit";
  }
  return parts;
}
function changes(old, next) {
  const diff = el("diff");
  diff.replaceChildren();
  let changed = [],
    kept = [];
  for (const key of new Set([...Object.keys(next), ...Object.keys(old)])) {
    const a = old[key],
      b = next[key];
    if (a === b) kept.push(key + " · " + b);
    else changed.push(key + " · " + (a ? a + " → " : "") + (b || "Removed"));
  }
  el("reviewTitle").textContent = Object.keys(old).length
    ? "Review changes"
    : "Review filters";
  for (const [label, items] of [
    [Object.keys(old).length ? "Changed" : "Added", changed],
    ["Kept", kept],
  ]) {
    if (!items.length) continue;
    let row = document.createElement("div"),
      title = document.createElement("b");
    title.textContent = label;
    row.append(title);
    row.className = label === "Kept" ? "kept" : "changed";
    for (const text of items) {
      let tag = document.createElement("span");
      tag.textContent = text;
      row.append(tag);
    }
    diff.append(row);
  }
}
function applyDraft(f, question) {
  const previous = summarize(currentFilters());
  el("question").value = question;
  empty();
  dismiss();
  for (let k of [
    "drug",
    "diagnosis",
    "lab",
    "op",
    "value",
    "age",
    "unit",
    "readings",
    "window",
  ])
    el(k).value =
      (k === "window" && !f[k]) || (k === "value" && !f.lab) ? "" : f[k];
  el("when").value = f.after ? "after" : f.before ? "before" : "";
  update();

  changes(previous, summarize(f));
  el("review").hidden = false;
  el("unlimit").hidden = !f.window;
  logRun("Draft", question);
}
function logRun(state, title = "Manual criteria") {
  if (!currentEntry || currentEntry.state !== "Draft") {
    currentEntry = {
      title: currentEntry?.title || title,
      filters: currentFilters(),
      preview: el("preview").textContent,
    };
    entries.unshift(currentEntry);
    entries.splice(20);
  }
  currentEntry.state = state;
  el("historyOpen").textContent = "History (" + entries.length + ")";
}
el("historyOpen").onclick = () => {
  const past = el("past");
  past.replaceChildren();
  if (!entries.length)
    past.textContent =
      "Your questions will appear here after you review filters.";
  for (const item of entries) {
    const record = document.createElement("div"),
      label = document.createElement("b"),
      summary = document.createElement("p"),
      restore = document.createElement("button"),
      badge = document.createElement("strong");
    label.textContent = item.title;
    badge.textContent = item.state;
    summary.textContent = item.preview;
    restore.textContent = "Restore filters";
    restore.onclick = () => {
      el("historyPanel").close();
      tab(false);
      applyDraft(
        item.filters,
        item.title === "Manual criteria" ? "" : item.title,
      );
      el("answer").textContent =
        "Restored as a draft. Review before running again.";
      el("review").scrollIntoView({ block: "center" });
    };
    record.append(badge, label, summary, restore);
    past.append(record);
  }
  el("forget").disabled = !entries.length;
  el("historyPanel").showModal();
};
el("closeHistory").onclick = () => el("historyPanel").close();
el("forget").onclick = () => {
  entries.length = 0;
  currentEntry = null;
  el("historyOpen").textContent = "History (0)";
  el("historyPanel").close();
};
el("refine").onclick = () => {
  tab(false);
  el("question").value = "What about ";
  el("question").focus();
  el("answer").textContent =
    "Continue the question to change one filter. Your last result stays visible until you edit.";
};
function revealResult() {
  el("refine").hidden = !(
    el("lab").value ||
    el("drug").value ||
    el("diagnosis").value
  );
  el("answer").textContent =
    "Query complete. Ask a follow-up or review a new question.";

  if (location.hash === "#research")
    requestAnimationFrame(() =>
      el("output").scrollIntoView({ block: "nearest" }),
    );
}
function removeLimit() {
  const f = currentFilters();
  applyDraft({ ...f, window: 0, unit: "days" }, "Remove the time window");
  el("answer").textContent =
    "Time limit removed. The before or after rule still applies.";
  el("review").scrollIntoView({ block: "center" });
}
el("unlimit").onclick = removeLimit;
function suggest(f) {
  const box = el("broaden"),
    action = el("adjust");
  const option = f.window
    ? [
        "Remove time window",
        "Keep the prescription timing and include all matching dates.",
        removeLimit,
      ]
    : f.readings > 1
      ? [
          "Use one qualifying day",
          "Include people with a single qualifying result.",
          () => applyDraft({ ...f, readings: 1 }, "Require one qualifying day"),
        ]
      : f.age
        ? [
            "Remove age filter",
            "Include patients of all ages.",
            () => applyDraft({ ...f, age: 0 }, "Remove age filter"),
          ]
        : f.after || f.before
          ? [
              "Allow any test date",
              "Keep the medication and lab criteria.",
              () =>
                applyDraft(
                  { ...f, after: false, before: false },
                  "Allow any test date",
                ),
            ]
          : null;
  if (!option) return;
  box.hidden = false;
  el("tip").textContent = option[1] + " Review before running.";
  action.textContent = option[0];
  action.onclick = () => {
    option[2]();
    el("review").scrollIntoView({ block: "center" });
  };
}
