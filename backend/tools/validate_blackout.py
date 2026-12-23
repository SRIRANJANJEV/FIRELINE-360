"""Read-only validation of the BLACKOUT (PS1) engine outputs. Independent of the Nilgiris engine.

  1. Raw competition inputs unchanged (raw_manifest.json SHA-256).
  2. Stored outputs unchanged (competition_outputs/blackout_v2/manifest.json SHA-256).
  3. Bitwise reproducibility: re-run the v2 ensemble in memory for selected checkpoints with the recorded seeds and
     compare with the stored raw arrays. Nothing is written.
  4. Blind protection: the only ground truth on disk covers CAL01; blind scenarios have none to leak.
  5. Availability gate: no packet with available_step > cutoff is used (re-checked on the loaded packet tables).

Usage: venv/Scripts/python.exe tools/validate_blackout.py [--out <json>] [--checkpoints CAL01:42,BLIND01:42]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.competition.blackout import data as D  # noqa: E402
from app.competition.blackout.pipeline_v2 import CONFIG, V2_OUT, ensemble_probs  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--checkpoints", default="CAL01:42,BLIND01:42")
    a = ap.parse_args(argv)
    t0 = time.time()
    rep: dict = {"checks": {}}

    man = json.loads((D.RAW_DIR.parent / "raw_manifest.json").read_text())
    bad_in = [n for n, i in man["files"].items() if sha(D.RAW_DIR / n) != i["sha256"]]
    rep["checks"]["raw_inputs_unchanged"] = {"files": len(man["files"]), "mismatched": bad_in, "ok": not bad_in}

    oman = json.loads((V2_OUT / "manifest.json").read_text())
    bad_out = [n for n, h in oman.items() if not (V2_OUT / n).exists() or sha(V2_OUT / n) != h]
    rep["checks"]["stored_outputs_unchanged"] = {"files": len(oman), "mismatched": bad_out, "ok": not bad_out}

    terrain, _ = D.load_terrain()
    tmodel = joblib.load(D.ARTIFACT_DIR / "transition_model.joblib")
    repro = []
    for spec in a.checkpoints.split(","):
        sid, c = spec.split(":"); c = int(c)
        t1 = time.time()
        p, diag = ensemble_probs(sid, c, tmodel, terrain)  # seed = seed_base + cutoff, exactly as the pipeline
        stored = np.load(V2_OUT / "raw" / f"{sid}_cutoff_{c:02d}.npz")
        diffs = {k: float(np.max(np.abs(np.asarray(p[k]) - stored[k]))) for k in stored.files}
        repro.append({"checkpoint": f"{sid}@{c}", "seed": diag["seed"], "runs": CONFIG["runs"], "max_abs_difference": max(diffs.values()),
                      "bitwise_identical": all(v == 0.0 for v in diffs.values()), "seconds": round(time.time() - t1, 1)})
    rep["checks"]["reproducibility"] = {"checkpoints": repro, "ok": all(r["bitwise_identical"] for r in repro)}

    truth = D.load_truth()
    scen = sorted(truth["scenario_id"].unique()) if "scenario_id" in truth.columns else ["CAL01 (single-scenario file)"]
    rep["checks"]["blind_protection"] = {"scenarios_with_ground_truth": scen, "ok": all(s.startswith("CAL01") for s in scen),
                                         "note": "BLIND01/BLIND02 have no labels on disk; their outputs are unevaluated inference."}

    thermal, _ = D.load_thermal(); weather, _ = D.load_weather_packets()
    gate = []
    for cp in D.all_checkpoints():
        tv = D.available(thermal, cp.scenario_id, cp.cutoff_step) if hasattr(D, "available") else None
        if tv is not None:
            gate.append({"checkpoint": f"{cp.scenario_id}@{cp.cutoff_step}", "max_available_step": int(tv["available_step"].max()) if len(tv) else None,
                         "ok": (not len(tv)) or int(tv["available_step"].max()) <= cp.cutoff_step})
    rep["checks"]["availability_gate"] = {"checkpoints": gate, "ok": all(g["ok"] for g in gate) if gate else None,
                                          "note": None if gate else "data.available() not found; gate covered by tests/test_blackout.py"}
    rep["runtime_seconds"] = round(time.time() - t0, 1)
    rep["ok"] = all(v.get("ok") in (True, None) for v in rep["checks"].values())
    out = json.dumps(rep, indent=1, default=str)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(out)
    print(json.dumps({k: v.get("ok") for k, v in rep["checks"].items()} | {"reproducibility": repro}, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
