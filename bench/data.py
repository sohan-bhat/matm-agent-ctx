import hashlib
import json
import os
import urllib.request
from pathlib import Path

DATASET = "SWE-bench/SWE-bench_Verified"
REVISION = "78f471bf655a3137b2e8a75af1501690ec009ec3"
SHA256 = "030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25"
VERIFIED = ("verified", DATASET, REVISION, SHA256)
FULL = ("full", "SWE-bench/SWE-bench", "c6fe717fd7a4c3ac1daa4055a4fd082c6a1d28a2", "d4f5a245c75319fa8240c540674958c4d491e82edf274b144d43836bdcbc4567")
SETS = {1: VERIFIED, 2: VERIFIED, 3: FULL, 4: FULL, 5: FULL}
CACHE = Path(os.environ.get("BENCH_CACHE", Path.home() / ".cache" / "matm-bench"))
HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks.json"
FOLDERS = {1: HERE, 2: HERE / "round2", 3: HERE / "round3", 4: HERE / "round4", 5: HERE / "round5"}
MAKERS = {4: "draw", 5: "same"}
FILES = {(2, "screen"): "screen.json", (3, "screen"): "screen.json", (3, "memory"): "fill.json", (4, "screen"): "screen.json", (5, "memory"): "fill.json"}


def parquet(round=1):
    name, dataset, revision, sha256 = SETS[round]
    path = CACHE / f"{name}-{revision[:8]}.parquet"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.tmp")
        urllib.request.urlretrieve(f"https://huggingface.co/datasets/{dataset}/resolve/{revision}/data/test-00000-of-00001.parquet", part)
        part.rename(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        raise SystemExit(f"{path} does not match the pinned data. Delete the file and run again.")
    return path


def rows(round=1):
    import pyarrow.parquet as pq

    return pq.read_table(parquet(round)).to_pylist()


def instance(issue, round=1):
    return next(r for r in rows(round) if r["instance_id"] == issue)


def dates():
    return json.loads((FOLDERS[3] / "dates.json").read_text())


def bugs(part, round=1):
    path = FOLDERS[round] / FILES.get((round, part), "tasks.json")
    if not path.exists():
        raise SystemExit(f"{path} does not exist. Make the list with bench.{MAKERS.get(round, 'pick')} first.")
    return json.loads(path.read_text())


def issues(part, round=1):
    return [x["issue"] for x in bugs(part, round)[part]]
