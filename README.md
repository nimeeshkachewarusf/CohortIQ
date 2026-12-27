# CohortIQ
A local research demo for Dumroo problem 3. Use only the designated synthetic MITRE Coherent CSVs (CC BY 4.0). No data is bundled.

## Run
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
Run `python -m unittest -v` for synthetic boundary and rejection checks. Inspect Data quality, search for long term blood sugar, select HbA1c and run the preset. Try a very high threshold to demonstrate suppression. Clear filters with Any to count by one concept alone. Age is evaluated at first prescription. The lab condition uses the last matching date, equivalent to existence after the earliest prescription. Dates use the written day. Diagnosis can be from any date.

POST /count accepts JSON such as
```json
{"diagnosis":"44054006","drug":"metformin","age":18,"lab":"4548-4","op":">","value":5.7,"after":true}
```
The result is cumulative counts starting with all patients, then active filters in diagnosis, medication, age and lab order. A final count below ten returns HTTP 403 without a funnel.

## Design and limits
DuckDB rebuilds in memory each run. Source identifiers are joined to HMAC tokens using a local .cohortiq-key. Keep this file private and in place for stable tokens. The internal audit records a logical row number, file and first rejection reason. No row export. Empty optional end dates are ignored. One valid birth row per ID is retained. Clinical duplicates use complete input rows. Invalid required dates, orphan references, missing codes or labels, nonfinite numeric results and incompatible units are excluded. Malformed CSV structure can stop ingestion.

Albumin code 10834-0 uses g/dL, converting g/L by division by ten. Three enzyme codes treat U/L and [iU]/L as equivalent. Unindexed filtration rates cannot be compared safely to body-surface-normalized rates. HbA1c requires %. Other numeric codes use their most common unit, which assumes clean majority data. Medication parsing uses rules for the supplied labels and selected brand mappings. It is not a complete RxNorm service. Combination products are separate. The catalog assumes trusted clinical terminology fields. Never use real data or arbitrary free text. No date shifting.

Local single-user prototype. Catalog and ingestion totals are available to the operator. Small-count suppression alone cannot prevent differencing across queries or adjacent funnel stages. Before shared access, authenticate researchers, track all released sets including intermediate counts across sessions, suppress complementary groups and near-identical sets, restrict repeated queries and apply a reviewed privacy budget for repeated releases. These protections are design proposals only.

## AI log draft
Codex assisted with profiling, SQL, UI, model integration and tests. A first tokenizer version lacked the padding API, so the working version was pinned. A first search returned unrelated suggestions alongside literal hits, so literal matches now take priority. The public source matched all four published file totals. Recheck the organizer archive before submission and add your own review notes.
