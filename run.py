from pipeline import build, secret
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, FiniteFloat, ConfigDict
from typing import Literal
import numpy as np
import argparse, uvicorn


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diagnosis: str = ""
    drug: str = ""
    age: int = Field(default=0, ge=0, le=120)
    lab: str = ""
    op: Literal[">", "<", ">=", "<="] = ">"
    value: FiniteFloat = 5.7
    after: bool = False


def count(db, f):
    if (f.age and not f.drug) or (f.after and not (f.lab and f.drug)):
        raise HTTPException(
            400, "Select a drug for age and both a drug and lab for timing."
        )
    steps = ["true"]
    args = []
    if f.diagnosis:
        steps.append("pid in(select pid from conditions where code=?)")
        args.append(f.diagnosis)
    if f.drug:
        steps.append("rx_date is not null")
    if f.age:
        steps.append("rx_date>=birth+?*interval '1 year'")
        args.append(f.age)
    if f.lab:
        steps.append("last_match>rx_date" if f.after else "last_match is not null")
    sql = f"""with r as (select pid,min(dt) rx_date from rx where drug=? group by pid),
    l as (select pid,max(dt) last_match from observations where code=? and reading {f.op} ? group by pid)
    """
    cols = steps
    prefix = sql
    counts = db.execute(
        prefix
        + "select "
        + ",".join(
            "count(*) filter(where "
            + " and ".join("s" + str(j) for j in range(i + 1))
            + ")"
            for i in range(len(cols))
        )
        + " from (select "
        + ",".join(c + " as s" + str(i) for i, c in enumerate(cols))
        + " from patients left join r using(pid) left join l using(pid))",
        [f.drug, f.lab, f.value, *args],
    ).fetchone()
    if counts[-1] < 10:
        raise HTTPException(403, "Count withheld under the minimum cohort rule.")
    return counts


def encoder(path):
    from tokenizers import Tokenizer
    import onnxruntime as ort

    tok = Tokenizer.from_file(str(path / "tokenizer.json"))
    tok.enable_padding()
    tok.enable_truncation(max_length=128)
    model = ort.InferenceSession(
        str(path / "model_quint8_avx2.onnx"), providers=["CPUExecutionProvider"]
    )

    def embed(texts):
        batch = tok.encode_batch(texts)
        data = {
            k: np.array([getattr(x, v) for x in batch], dtype=np.int64)
            for k, v in [
                ("input_ids", "ids"),
                ("attention_mask", "attention_mask"),
                ("token_type_ids", "type_ids"),
            ]
        }
        vectors = (model.run(None, data)[0] * data["attention_mask"][:, :, None]).sum(
            axis=1
        )
        return vectors / np.maximum(
            np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9
        )

    return embed


def create(db, stats, path=None):
    app = FastAPI(docs_url=None, redoc_url=None)
    aliases = {
        "4548-4": "HbA1c A1c glycated hemoglobin long term blood sugar",
        "44054006": "type 2 diabetes T2DM",
    }
    catalog = db.execute("""select distinct 'diagnosis',code,label,code from conditions union
    select 'drug',drug,drug,code from drugs union
    select 'lab',code,label||' · '||unit,code from observations where kind='numeric' order by 3""").fetchall()
    texts = [
        " ".join([label, code, aliases.get(code, "")]).lower()
        for _, _, label, code in catalog
    ]
    embed = encoder(path) if path else None
    if embed and texts:
        vectors = np.vstack(
            [embed(texts[i : i + 32]) for i in range(0, len(texts), 32)]
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid filters"}, 422)

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).with_name("index.html"))

    @app.get("/info")
    def info():
        return dict(stats=stats, catalog=catalog, semantic=bool(embed))

    @app.get("/search")
    def search(q: str):
        query = q.strip().lower()[:120]
        if not query or not texts:
            return []
        similarity = vectors @ embed([query])[0] if embed else np.zeros(len(texts))
        scores = [
            float(similarity[i]) + 2 * (query in t) + 4 * (query == catalog[i][3])
            for i, t in enumerate(texts)
        ]
        return [
            catalog[i]
            for i in sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
            if scores[i] > (1.0 if max(scores) > 1 else 0.36)
        ][:8]

    @app.post("/count")
    def run(f: Filters):
        with db.cursor() as c:
            return count(c, f)

    return app


def input_folder(folder, required):
    root = Path(folder).resolve()
    missing = [name for name in required if not (root / name).is_file()]
    if not missing:
        return root
    if len(missing) == len(required) and root.is_dir():
        matches = [child for child in root.iterdir()
                   if child.is_dir() and not child.is_symlink()
                   and all((child / name).is_file() for name in required)]
        if len(matches) == 1:
            print(f"Using nested folder {matches[0]}")
            return matches[0]
    raise ValueError(f"Missing in {root}: {', '.join(missing)}. "
                     "Point to the extracted folder containing these files.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--port", type=int, default=8000)
    opts = p.parse_args()
    try:
        opts.data_dir = input_folder(opts.data_dir, (
            "patients.csv", "conditions.csv", "medications.csv", "observations.csv"))
    except ValueError as exc:
        p.error(f"--data-dir: {exc}")
    if opts.model:
        try:
            opts.model = input_folder(opts.model, ("tokenizer.json", "model_quint8_avx2.onnx"))
        except ValueError as exc:
            p.error(f"--model: {exc} Omit --model for keyword search.")
    db, stats = build(opts.data_dir, secret())
    uvicorn.run(create(db, stats, opts.model), port=opts.port, access_log=False)
