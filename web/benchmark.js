(() => {
  const run = el("benchRun"), save = el("benchSave"),
    status = el("benchStatus"), metric = el("benchMetric"),
    report = el("benchReport"), graph = el("benchGraph");
  let data;

  function drawResults() {
    const key = metric.value;
    const max = Math.max(...data.runs.map(row => row[key]));
    graph.replaceChildren();
    for (const row of data.runs) {
      const line = document.createElement("div");
      line.className = "row stat";
      const value = document.createElement("b");
      value.textContent = key === "rows_per_second"
        ? fmt(row[key]) + " rows/s"
        : row[key].toFixed(2) + (key === "build_seconds" ? " s" : " ms");
      line.append(fmt(row.rows) + " rows", value);
      const track = document.createElement("div");
      track.className = "track";
      const bar = document.createElement("div");
      bar.className = "bar";
      bar.style.width = (100 * row[key] / max) + "%";
      track.append(bar);
      graph.append(line, track);
    }
  }

  metric.onchange = drawResults;
  run.onclick = async () => {
    run.disabled = save.disabled = report.hidden = true;
    status.textContent = "Building three datasets and timing 60 queries…";
    try {
      const response = await fetch("/benchmark", {method: "POST"});
      if (response.status === 409) {
        status.textContent = "Another benchmark is running. Try again shortly.";
        return;
      }
      if (!response.ok) throw Error();
      data = await response.json();
      const first = data.runs[0], last = data.runs.at(-1);
      el("benchSummary").textContent =
        "With 10× as many rows, median query time was " +
        (last.median_ms / first.median_ms).toFixed(2) + "× the initial time.";
      drawResults();
      report.hidden = save.disabled = false;
      status.textContent = "All cohort counts verified · DuckDB " + data.duckdb +
        " · " + new Date(data.started).toLocaleString();
      run.textContent = "Run again";
    } catch {
      status.textContent = "Benchmark failed. Check the server log and retry.";
    } finally {
      run.disabled = false;
    }
  };
  save.onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)],
      {type: "application/json"}));
    link.download = "cohortiq-benchmark.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
})();
