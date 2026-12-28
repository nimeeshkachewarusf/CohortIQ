# CohortIQ

**Dumroo AI Hackathon · Problem 3 · Clinical Data Platform**

Ask a research question, review the filters and see how many patients qualify. CohortIQ runs locally and shows how each filter changes the count.

## Try the demo

From the project folder, run **one** command. The first setup needs internet. The demo generates 40 fictional patients locally.

| Setup | Command |
| --- | --- |
| Windows with Python 3.12 | `py -3.12 start.py` |
| macOS or Linux with Python 3.12 | `python3.12 start.py` |
| Docker Compose v2 | `docker compose up --build` |

Open [CohortIQ](http://127.0.0.1:8000) and choose **Cohort builder → Metformin preset**. Expect **10 eligible patients**. Select **Trace query** to follow the count through each step.

## Who qualified?

> How many adults with diabetes had HbA1c above 5.7% after their first metformin prescription?

The demo counts each patient once. Age is measured at the first prescription, and the lab must be on a later day.

```text
All patients              ████████████████  40
With diabetes             ████████████████  40
Prescribed metformin      ████████████████  40
Age 18+ at prescription   ████████████      30
Later HbA1c above 5.7%    ████              10
```

## How it works

```mermaid
flowchart TD
    A[Four clinical CSV files] --> B[Validate rows and normalize units]
    B -->|Rejected| C[Record the first rejection reason]
    B -->|Accepted| D[Replace IDs with tokens and shift dates]
    D --> E[(DuckDB in memory)]
    F[Research question] --> G[Review filters]
    G --> H[Count distinct patients]
    E --> H
    H --> I{Privacy checks}
    I -->|Pass| J[Show eligible count]
    I -->|Fail| K[Withhold result]
```

**Use synthetic data only.** CohortIQ withholds counts below 10 and checks for revealing overlaps with earlier results. Restarting the server clears that history. Keep the app local.

## Explore the workspace

| Open | What to try |
| --- | --- |
| Analysis | Compare two cohorts or vary a lab threshold. |
| Data lineage | Inspect rejected rows and date shifts. |
| Resilience Lab | Run 14 checks on deliberately flawed examples. |
| Performance | Compare query times across 10,000 to 100,000 rows. |

## Run the full study

Stop the demo with **Ctrl+C**. Extract the supplied MITRE Coherent dataset (CC BY 4.0) into `coherent-clinical-data-csv` in the project folder. With Python 3.12, run

```sh
python start.py --data-dir coherent-clinical-data-csv
```

The same preset returned **66 of 3,539 patients** on the full dataset we tested.

[Setup and semantic search](docs/guide.md#manual-setup-with-optional-semantic-search) · [Privacy controls](docs/guide.md#privacy-controls) · [API](docs/guide.md#research-api) · [Technical guide](docs/guide.md)
