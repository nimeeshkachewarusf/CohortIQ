from pathlib import Path
import hashlib, urllib.request

folder = Path("model")
folder.mkdir(exist_ok=True)
for file, digest in [
    (
        "tokenizer.json",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    ),
    (
        "onnx/model_quint8_avx2.onnx",
        "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
    ),
]:
    data = urllib.request.urlopen(
        "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/"
        + file,
        timeout=90,
    ).read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected model version")
    (folder / Path(file).name).write_bytes(data)
