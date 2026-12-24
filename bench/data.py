import hashlib
import json
import os
import urllib.request
from pathlib import Path

DATASET = "SWE-bench/SWE-bench_Verified"
REVISION = "78f471bf655a3137b2e8a75af1501690ec009ec3"
SHA256 = "030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25"
URL = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/data/test-00000-of-00001.parquet"
CACHE = Path(os.environ.get("BENCH_CACHE", Path.home() / ".cache" / "matm-bench"))
TASKS = Path(__file__).with_name("tasks.json")


def parquet():
    path = CACHE / f"verified-{REVISION[:8]}.parquet"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.tmp")
        urllib.request.urlretrieve(URL, part)
        part.rename(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{path} does not match the pinned data. Delete the file and run again.")
    return path


def rows():
    import pyarrow.parquet as pq

    return pq.read_table(parquet()).to_pylist()


def instance(issue):
    return next(r for r in rows() if r["instance_id"] == issue)


def tasks():
    return json.loads(TASKS.read_text())


def issues(part):
    return [x["issue"] for x in tasks()[part]]
