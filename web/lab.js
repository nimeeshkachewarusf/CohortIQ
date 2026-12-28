(() => {
  const get = (id) => document.getElementById(id);
  const tabs = [...get("labTabs").querySelectorAll("button")];
  const run = get("testAll"),
    download = get("labExport"),
    rows = get("labRows");
  let report,
    filter = "All";
  function node(tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  }
  function display() {
    tabs.forEach((t) =>
      t.setAttribute("aria-pressed", t.textContent === filter),
    );
    rows.replaceChildren();
    const visible = report.results.filter(
      (r) =>
        filter === "All" ||
        filter === r.category ||
        (filter === "Failed" && !r.passed),
    );
    if (!visible.length)
      rows.append(node("p", "No failed checks in this run."));
    for (const r of visible) {
      const item = document.createElement("details"),
        title = document.createElement("summary");
      item.open = !r.passed;
      const badge = node("span", r.passed ? "Passed" : "Failed");
      badge.className = r.passed ? "pass" : "fail";
      title.append(node("b", r.name), node("small", r.category), badge);
      const grid = document.createElement("dl");
      for (const [label, value] of [
        ["Test input", r.challenge],
        ["Expected", r.expected],
        ["Observed", r.actual],
      ]) {
        grid.append(node("dt", label), node("dd", value));
      }
      item.append(title, grid);
      rows.append(item);
    }
  }
  get("labTabs").hidden = true;
  tabs.forEach(
    (t) =>
      (t.onclick = () => {
        filter = t.textContent;
        display();
      }),
  );
  run.onclick = async () => {
    run.disabled = download.disabled = true;
    get("labTabs").hidden = true;
    rows.replaceChildren(
      node("p", "Checking validation, study logic and privacy…"),
    );
    get("labSummary").textContent = "Running checks…";
    get("labMeta").textContent =
      "Building a temporary database with a separate privacy history.";
    get("labProgress").style.width = "0%";
    try {
      const response = await fetch("/resilience", { method: "POST" });
      if (!response.ok) throw Error();
      report = await response.json();
      const total = report.results.length,
        passed = report.results.filter((r) => r.passed).length;
      get("labSummary").textContent =
        passed + " of " + total + " checks passed";
      get("labMeta").textContent =
        report.elapsed_ms +
        " ms · " +
        report.policy +
        " · Synthetic fixtures only. Expand a check to see the evidence.";
      get("labProgress").style.width = (100 * passed) / total + "%";
      filter = "All";
      display();
      get("labTabs").hidden = false;
      download.disabled = false;
    } catch {
      get("labSummary").textContent = "Run incomplete";
      get("labMeta").textContent = "No report available.";
      rows.replaceChildren(node("p", "Check the server log and try again."));
    } finally {
      run.disabled = false;
      run.textContent = "Run again ↻";
    }
  };
  download.onclick = () => {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    const a = node("a", "");
    a.href = url;
    a.download = "cohortiq-resilience.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
})();
