from benchmark import benchmark
from fastapi import HTTPException
from time import perf_counter
from fastapi.staticfiles import StaticFiles
from pipeline import build, secret
from resilience import run_checks, fixture
from tempfile import TemporaryDirectory
from contextlib import nullcontext
from threading import Lock
from pathlib import Path
from fastapi import FastAPI, Body
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from research import Filters, Guard, cohorts, receipt, interpret
import hashlib
import numpy as np
import argparse, uvicorn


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


def create(
    db,
    stats,
    path=None,
    fingerprint="test",
    strict=False,
    build_seconds=None,
    demo=False,
):
    guard = Guard(strict)
    app = FastAPI(docs_url=None, redoc_url=None)
    app.mount(
        "/web", StaticFiles(directory=Path(__file__).with_name("web")), name="web"
    )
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

    @app.get("/health")
    def health():
        return {"status": "ready", "demo": demo}

    @app.get("/info")
    def info():
        return dict(
            demo=demo,
            build_seconds=build_seconds,
            stats=stats,
            catalog=catalog,
            semantic=bool(embed),
        )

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

    @app.get("/privacy")
    def privacy():
        return dict(released=guard.released, blocked=guard.blocked, policy=guard.policy)

    @app.post("/interpret")
    def parse(
        question: str = Body(embed=True, max_length=300),
        previous: Filters | None = Body(None),
    ):
        return interpret(question, catalog, previous, search)

    def evaluate(f):
        with db.cursor() as c:
            return guard.release(cohorts(c, f))

    @app.post("/research")
    def research(f: Filters):
        return receipt(f, evaluate(f), fingerprint, guard.policy)

    @app.post("/count")
    def run(f: Filters):
        return evaluate(f)

    lab_lock = Lock()
    benchmark_lock = Lock()

    @app.post("/benchmark")
    def performance():
        if not benchmark_lock.acquire(blocking=False):
            raise HTTPException(409, "Benchmark already running")
        try:
            return benchmark()
        finally:
            benchmark_lock.release()

    @app.post("/resilience")
    def resilience():
        with lab_lock:
            return run_checks(strict)

    return app


def input_folder(folder, required):
    root = Path(folder).resolve()
    missing = [name for name in required if not (root / name).is_file()]
    if not missing:
        return root
    if len(missing) == len(required) and root.is_dir():
        matches = [
            child
            for child in root.iterdir()
            if child.is_dir()
            and not child.is_symlink()
            and all((child / name).is_file() for name in required)
        ]
        if len(matches) == 1:
            print(f"Using nested folder {matches[0]}")
            return matches[0]
    raise ValueError(
        f"Missing in {root}: {', '.join(missing)}. "
        "Point to the extracted folder containing these files."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--data-dir")
    source.add_argument(
        "--demo", action="store_true", help="Generate a 40-patient example"
    )
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--model", type=Path)
    p.add_argument(
        "--strict-privacy",
        action="store_true",
        help="Protect all intersections of prior releases",
    )
    p.add_argument("--port", type=int, default=8000)
    opts = p.parse_args()
    if opts.model:
        try:
            opts.model = input_folder(
                opts.model, ("tokenizer.json", "model_quint8_avx2.onnx")
            )
        except ValueError as exc:
            p.error(f"--model: {exc} Omit --model for keyword search.")
    with TemporaryDirectory() if opts.demo else nullcontext() as folder:
        if opts.demo:
            opts.data_dir = Path(folder)
            fixture(opts.data_dir)
        else:
            try:
                opts.data_dir = input_folder(
                    opts.data_dir,
                    (
                        "patients.csv",
                        "conditions.csv",
                        "medications.csv",
                        "observations.csv",
                    ),
                )
            except ValueError as exc:
                p.error(f"--data-dir: {exc}")
        start = perf_counter()
        db, stats = build(opts.data_dir, secret())
        elapsed = perf_counter() - start
        digest = hashlib.sha256()
        for name in ("patients", "conditions", "medications", "observations"):
            with (opts.data_dir / (name + ".csv")).open("rb") as file:
                while block := file.read(1048576):
                    digest.update(block)
    uvicorn.run(
        create(
            db,
            stats,
            opts.model,
            digest.hexdigest(),
            opts.strict_privacy,
            elapsed,
            opts.demo,
        ),
        host=opts.host,
        port=opts.port,
        access_log=False,
    )
