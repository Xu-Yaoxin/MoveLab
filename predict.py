"""Evaluate one visible original-player trajectory. Input globals are board, move and steps."""

import json, math, sys
from hashlib import sha256
from pathlib import Path
from types import ModuleType

if not __debug__:
    raise RuntimeError("Assertions required")
here = Path(__file__).resolve().parent
pin = "3470a646c9dd91ddc09fedec14fe20b316d7b6d431a6f303c291dd7cef39be55"
name = "_movelab_wdl_" + pin
if name not in sys.modules:
    raw = (here / "model.json").read_bytes()
    src = (here / "features.py").read_bytes()
    assert sha256(raw).hexdigest() == pin
    model = json.loads(raw)
    assert sha256(src).hexdigest() == model["features"]
    cache = ModuleType(name)
    cache.weights = model
    cache.code = compile(src, str(here / "features.py"), "exec")
    sys.modules.setdefault(name, cache)
cache = sys.modules[name]
ctx = dict(board=board, move=move, steps=steps)
exec(cache.code, ctx)
result = {}
terms = []
for key, feature_key in (("baseline", "base_features"), ("wdl", "features")):
    if ctx["exact"] and (key == "wdl" or not steps):
        result[key] = list(ctx["rule"])
        continue
    layer = cache.weights[key]
    vec = [ctx[feature_key][k] for k in layer["names"]]
    logits = [
        a + sum(c * x for c, x in zip(row, vec, strict=True))
        for a, row in zip(layer["b"], layer["w"], strict=True)
    ]
    values = [math.exp(z - max(logits)) for z in logits]
    result[key] = [v / sum(values) for v in values]
    if key == "wdl":
        w, d, l = layer["w"]
        for i, f in enumerate(layer["names"]):
            terms.append(
                dict(
                    feature=f,
                    value=vec[i],
                    win_vs_loss=(w[i] - l[i]) * vec[i],
                    draw_vs_loss=(d[i] - l[i]) * vec[i],
                )
            )
        terms.sort(key=lambda r: max(abs(r["win_vs_loss"]), abs(r["draw_vs_loss"])), reverse=True)
        rest = terms[6:]
        terms = terms[:6] + [
            dict(
                feature="remaining_and_intercept",
                value=1,
                win_vs_loss=layer["b"][0] - layer["b"][2] + sum(t["win_vs_loss"] for t in rest),
                draw_vs_loss=layer["b"][1] - layer["b"][2] + sum(t["draw_vs_loss"] for t in rest),
            )
        ]
result["explain"] = dict(
    exact=ctx["exact"],
    terminal=ctx["terminal"],
    plies=len(steps),
    endgame=ctx["end"],
    risk=dict(
        deviation=1.0 - ctx["stay"],
        own_first=ctx["exposed"][1],
        opponent_first=ctx["exposed"][0],
        loss=result["wdl"][2],
        nonwin=1 - result["wdl"][0],
    ),
    contributions=terms,
    units="natural log odds versus loss",
    model_sha256=pin,
)
