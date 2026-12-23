"""Fit the published W/D/L layers and calibrate each on disjoint games."""
import os

for variable in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                 "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "1"

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

import numpy as np
import scipy
from scipy.special import log_softmax, softmax
import sklearn
from sklearn.linear_model import LogisticRegression

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("inputs", type=Path, help="JSONL from prepare.py")
parser.add_argument("output", type=Path, help="New directory for weights and metrics")
args = parser.parse_args()
if args.output.exists():
    parser.error("Choose a new output directory. Existing runs are preserved.")
root = Path(__file__).resolve().parents[1]
with args.inputs.open("rb") as stream:
    digest = file_digest(stream, "sha256").hexdigest()
    stream.seek(0)
    rows = [json.loads(line) for line in stream]
seen = set()
for i in range(0, len(rows), 3):
    block = rows[i:i + 3]
    first = block[0]
    if [r["depth"] for r in block] != [20, 40, 60]:
        raise ValueError(f"Invalid depth block at line {i + 1}")
    if any(r[k] != first[k] for r in block for k in ("id", "counts", "part")):
        raise ValueError(f"Inconsistent source at line {i + 1}")
    if first["id"] in seen:
        raise ValueError("A source game can occur in one block only")
    seen.add(first["id"])
    counts = first["counts"]
    if len(counts) != 3 or not all(type(v) is int and v >= 0 for v in counts) or sum(counts) != 16:
        raise ValueError("Expected integer win, draw and loss counts totalling 16")

part = np.array([r["part"] for r in rows])
if set(part) != {"fit", "cal", "dev"}:
    raise ValueError("Provide fit, cal and dev splits")
depth = np.array([r["depth"] for r in rows])
end = np.array([r["end"] for r in rows], dtype=bool)
truth = np.array([r["counts"] for r in rows]) / 16
rules = np.array([r["rule"] or [0., 0., 0.] for r in rows])
immediate = np.array([r["n"] == 0 for r in rows])
models = dict(version="WDL1", labels=["W", "D", "L"],
              features=sha256((root / "features.py").read_bytes()).hexdigest(),
              training=digest)
stats = {}
print(f"[DATA] {len(seen):,} sources, {len(rows):,} snapshots")
for model, key in (("baseline", "base_features"), ("wdl", "features")):
    forced = immediate if model == "baseline" else rules.sum(1) == 1
    ix = (part == "fit") & ~forced
    cal = (part == "cal") & ~forced
    if not cal.any() or not (truth[ix].sum(0) > 0).all():
        raise ValueError("Need non-forced calibration data and all three outcomes in fitting")
    names = sorted(rows[np.flatnonzero(ix)[0]][key])
    if any(sorted(r[key]) != names for r, skip in zip(rows, forced, strict=True) if not skip):
        raise ValueError("Inconsistent feature schema")
    X = np.array([[r[key].get(n, 0) for n in names] for r in rows], dtype=float)

    # Each source has three snapshots. Expand each soft label into weighted classes.
    a, b = np.nonzero(truth[ix])
    clf = LogisticRegression(C=4., solver="lbfgs", max_iter=800, tol=1e-8)
    clf.fit(X[ix][a], b, sample_weight=truth[ix][a, b] / 3)
    if clf.classes_.tolist() != [0, 1, 2] or clf.n_iter_[0] >= 800:
        raise RuntimeError("Model did not converge for all three outcomes")
    scores = clf.decision_function(X)
    costs = []
    for tick in range(70, 141):
        t = tick / 100
        costs.append((-np.sum(truth[cal] * log_softmax(scores[cal] / t, axis=1)), t))
    temp = min(costs)[1]
    models[model] = dict(names=names, w=(clf.coef_ / temp).tolist(),
                         b=(clf.intercept_ / temp).tolist(), temperature=temp)
    print(f"[TRAIN] {model} features={len(names)} iterations={clf.n_iter_[0]} T={temp:.2f}")

    for phase in ("raw", "calibrated"):
        p = softmax(scores / (1 if phase == "raw" else temp), axis=1)
        p[forced] = rules[forced]
        if np.max(abs(p.sum(1) - 1)) >= 1e-12:
            raise ValueError("Invalid probability vector")
        guess = p.argmax(1)
        top = p.max(1)
        correct = truth[np.arange(len(rows)), guess]
        bins = np.minimum((10 * top).astype(int), 9)
        brier = 1 + np.sum(p * p - 2 * p * truth, axis=1)
        logloss = -np.sum(truth * np.log(np.clip(p, 1e-15, 1)), axis=1)
        for split in ("cal", "dev"):
            for h in (20, 40, 60):
                for group, select in (("all", np.ones(len(rows), bool)), ("end", end), ("nonend", ~end)):
                    mask = (part == split) & (depth == h) & select
                    if not mask.any():
                        continue
                    ece = sum(abs((top[mask & (bins == j)] - correct[mask & (bins == j)]).sum())
                              for j in range(10)) / mask.sum()
                    win_error = p[mask, 0] - truth[mask, 0]
                    loss_error = p[mask, 2] - truth[mask, 2]
                    stats[f"{model}/{phase}/{split}/{h}/{group}"] = dict(
                        n=int(mask.sum()), exact=int((forced & mask).sum()),
                        brier=brier[mask].mean(), logloss=logloss[mask].mean(), ece=ece,
                        win_bias=win_error.mean(), loss_bias=loss_error.mean(),
                        win_mae=abs(win_error).mean(), loss_mae=abs(loss_error).mean())

raw = (json.dumps(models, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
metrics = dict(versions=dict(python=sys.version.split()[0], sklearn=sklearn.__version__,
                             numpy=np.__version__, scipy=scipy.__version__),
               model_sha256=sha256(raw).hexdigest(), metrics=stats)
report = json.dumps(metrics, indent=2, sort_keys=True, allow_nan=False) + "\n"
args.output.mkdir(parents=True, exist_ok=False)
(args.output / "model.json").write_bytes(raw)
(args.output / "metrics.json").write_text(report, encoding="utf-8")
print(f"[SAVED] {args.output} model_sha256={metrics['model_sha256']}")
