# CohortIQ

Local research demo for Dumroo problem 3. Use synthetic data only. The full study uses the designated MITRE Coherent CSVs (CC BY 4.0). No clinical files, model weights or local keys are bundled.

## Quick start for judges

From the project directory, choose **one** launch method. The first install requires internet. The demo creates 40 fictional patients and deliberately flawed observations in temporary files. It uses keyword and alias search.

**Python 3.12** on Windows, macOS or Linux

```sh
python start.py
```

On Windows use `py -3.12 start.py` if needed. On macOS or Linux try `python3.12 start.py`. The launcher creates a separate .demo-venv, installs requirements.lock and reuses it until that file changes. No activation required.

**Docker Desktop or Docker Compose v2** with Linux containers

```sh
docker compose up --build
```

Open http://127.0.0.1:8000 after startup. In the cohort builder select **Metformin preset**. The demo should show 40 patients initially and **10 eligible patients**. Inspect Data lineage for rejection reasons. GET /health reports readiness and demo mode. Stop with Ctrl+C. If port 8000 is busy, use `python start.py --demo --port 8080` or set COHORTIQ_PORT to 8080 before starting Compose.

## Full dataset

Extract the supplied ZIP to coherent-clinical-data-csv in the project directory. Stop the demo first. Choose one command.

```sh
python start.py --data-dir coherent-clinical-data-csv
```

```sh
docker compose -f compose.yaml -f compose.data.yaml up --build
```

Compose mounts the CSV directory read-only. Set COHORTIQ_DATA for another absolute directory readable by the container user. The state volume retains the local key across restarts. The server rebuilds the database in memory and resets query history on restart. The host port binds to loopback. Keep this unauthenticated application local. The Docker setup uses keyword search. For semantic search use the native setup below.

## Manual setup with optional semantic search
Use Python 3.12 in a writable project directory. Extract the ZIP first. Supply the folder directly containing patients.csv, conditions.csv, medications.csv and observations.csv.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python fetch_model.py
python run.py --data-dir /path/to/coherent-clinical-data-csv --model model
```

Open http://127.0.0.1:8000. On Windows activate with .venv\Scripts\activate. To skip the model download, omit the fetch command and --model model. Keyword and alias search remain available. The optional model is sentence-transformers/all-MiniLM-L6-v2 (Apache 2.0) from Hugging Face. Only the model fetch needs internet after installation. Search uses locally pooled normalized token vectors and cosine similarity with exact code and substring priority. Suggestions require user selection. No patient vectors are created.

## Demo and checks
Run `python -m unittest -v` for synthetic boundary and rejection checks. Inspect Data lineage, search for long term blood sugar, select HbA1c and run the preset. Try a very high threshold to demonstrate suppression. Clear filters with Any to count by one concept alone. Age is evaluated at first prescription. The lab condition uses the last matching date, equivalent to existence after the earliest prescription. Dates use the written day. Diagnosis can be from any date.

POST /count accepts JSON such as
```json
{"diagnosis":"44054006","drug":"metformin","age":18,"lab":"4548-4","op":">","value":5.7,"after":true}
```
The result is cumulative counts starting with all patients, then active filters in diagnosis, medication, age and lab order. A final count below ten returns HTTP 403 without a funnel.

## Design and limits
DuckDB rebuilds in memory each run. Source identifiers are joined to HMAC tokens using a local .cohortiq-key. Keep this file private and in place for stable tokens. The internal audit records a logical row number, file and first rejection reason. No row export. Empty optional end dates are ignored. One valid birth row per ID is retained. Clinical duplicates use complete input rows. Invalid required dates, orphan references, missing codes or labels, nonfinite numeric results and incompatible units are excluded. Malformed CSV structure can stop ingestion.

Albumin code 10834-0 uses g/dL, converting g/L by division by ten. Three enzyme codes treat U/L and [iU]/L as equivalent. Unindexed filtration rates cannot be compared safely to body-surface-normalized rates. HbA1c requires %. Other numeric codes use their most common unit, which assumes clean majority data. Medication parsing uses rules for the supplied labels and selected brand mappings. It is not a complete RxNorm service. Combination products are separate. The catalog assumes trusted clinical terminology fields. Never use real data or arbitrary free text. Dates in all four cleaned tables move forward by a stable 1–365 days per keyed patient token under the pinned DuckDB version. The offset is private to the backend. Age and calendar month calculations subtract the offset internally to preserve birthday and leap-day semantics. The source CSVs stay unchanged. This is reversible pseudonymization.

## Research workspace
Use Overview to inspect live ingestion totals and run the featured study. Cohort builder supports conversational questions and a separate Find a concept tab. Open Analysis to test thresholds or pin a result and return to the builder for a second query. Data quality shows per-file outcomes. Privacy shows server-session decisions. The five views share one browser tab. Navigating preserves filters and results, while reloading clears browser-only selections. The web/ directory holds the local styles and scripts and must stay alongside run.py.
Start with the Metformin preset or type “How many adults with diabetes had an HbA1c above 7% within six months of starting metformin?” Select Review filters and inspect the preview before running. The local interpreter matches catalog terms and aliases, then extracts comparisons, age at first prescription, repeated test days and time windows. Try “How many people have asthma?”, “How many diabetic patients took metformin?” or “How many with diabetes had HbA1c above 1%?”. Review filters creates a draft. Run cohort query executes it.

Explicit follow-ups such as “What about above 7%?” or “How about within 90 days?” edit the current form. Full questions start fresh. POST /interpret accepts an optional previous filter object for follow-ups. Ambiguous terms require clarification. Unresolved phrases can trigger local catalog suggestions using the configured search engine. Suggested matches never execute automatically. This supports one diagnosis, medication and numeric lab per question. Exclusions, alternatives, unrestricted English and unanchored ages are unsupported. Review every interpretation, especially timing and units.

Without medication, adults means age 18 or older on each qualifying lab date. With medication, age is checked at the first prescription. Lab-only age and measurement criteria form a single funnel step.

For timing choose a direction and optional window. The prescription day is excluded, the outer boundary included. Multiple measurements on one day count once for the minimum days filter. Diagnosis can occur at any time. Pin a released cohort as A, edit and run B. For sensitivity enter up to five alternative thresholds. Only the threshold changes. Groups may overlap and comparisons describe associations only.

POST /interpret accepts a JSON question field. POST /research accepts the same filters as /count plus before, window (zero means unbounded), unit (days or months), and readings (minimum distinct days). A receipt includes the source file fingerprint, normalized filters, cumulative counts, policy, timestamp and a content ID. Replay by posting its filters to /research on the same dataset. The hash identifies the result and is not a digital signature. GET /privacy shows aggregate decisions.

Local single-process demo for trusted synthetic data. By default, each query is checked against prior releases individually. We withhold counts below 10, nonempty complements below 10 and groups differing from a released group or its complement by 1–9 members (symmetric difference). This includes subtraction of nested counts. This narrower safeguard does not protect all combinations of three or more totals or every small intersection. For the earlier policy, add `--strict-privacy` at startup. It checks every nonempty partition formed by previous releases and can withhold unrelated large totals. Both policies check the final result first. Intermediate steps are then checked in order. Unsafe steps are returned as JSON null in both APIs and receipts. Only released groups update the session history. This conservative rule can suppress large totals too. Sensitivity rows run sequentially through this same guard. The ledger is shared by tabs, resets on server restart and does not protect against external knowledge, suppression inference or collusion across deployments. This is not differential privacy. Shared use would require persistent controls, authentication, rate limits and review of auxiliary catalog and quality data.

## AI log draft
Codex assisted with profiling, SQL, UI, model integration and tests. A first tokenizer version lacked the padding API, so the working version was pinned. A first search returned unrelated suggestions alongside literal hits, so literal matches now take priority. The public source matched all four published file totals. Recheck the organizer archive before submission and add your own review notes.


## Reviewing follow-ups
The review panel compares each draft to the active form. “Remove the time window” drops the duration while retaining the before or after condition. Withheld results can offer a broader draft based only on the active criteria. Review it before running. History holds up to 20 drafts and executions in browser memory, including question text. Restoring a draft does not rerun it. Clearing this list or reloading the tab does not reset server disclosure checks.

## Resilience Lab
Open **Resilience Lab** and choose **Run all checks**. Expand any result to compare the injected condition, expected outcome and observed behavior. Filter by category or failed checks. **Export report** downloads all checks from the latest run as JSON.

Each POST to `/resilience` creates temporary synthetic CSVs based on the Coherent schema, an ephemeral key, a fresh DuckDB connection and a separate guard using the active policy. No uploads, live database access or shared release history are needed. The lab tests seven malformed or duplicate records, row reconciliation, same-day timing, the exact threshold, the age boundary and three disclosure decisions. It checks the production pipeline and guard against controlled examples. It does not certify the full dataset or guarantee privacy. Run `python -m unittest -v test_resilience` to verify isolation, strict policy and detection of a deliberately missing audit entry.

### Data lineage

Open Data lineage to inspect the four CSV inputs, first rejection reasons, a fictional date-shift example, and the DuckDB tables. Build time measures pipeline.build only, excluding file fingerprinting and model startup. Throughput divides all source rows by that duration. Converted units are included in accepted rows.

Run a cohort and select Trace query to see the current filter sequence. Round-trip time includes the network and JSON parsing. This view reuses the released counts without another query. Editing filters clears the trace.

### Performance benchmark

Choose **Performance → Run benchmark** to compare 1,000, 5,000 and 10,000 fictional adults. Each has a diabetes diagnosis, a metformin prescription and seven daily HbA1c results. Half exceed 5.7% on at least two days within 30 days after starting treatment. Each run verifies that expected count. Download JSON for filters, DuckDB version, start time and raw samples.

POST /benchmark allows one benchmark at a time per server process. Each size uses a fresh temporary CSV set and in-memory database. Build throughput includes CSV ingestion and transformations, excluding fixture creation. One warm-up precedes 20 sequential cohort evaluations per size. P95 uses nearest rank. Timings exclude HTTP, search and privacy checks. No patient data or privacy history from the live workspace is used.

Compare repeated runs on the same machine under similar load. Fixed startup costs affect smaller builds. These measurements cover a uniform synthetic workload and do not predict production capacity or concurrent-user performance.
