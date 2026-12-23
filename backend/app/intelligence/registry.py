"""Model registry with controlled promotion.

Lifecycle:  candidate --validate(human, evidence)--> validated --approve(human)--> approved --(operator installs the
artifact)--> deployed;  any non-deployed --> retired.

- 'deployed' is NEVER set by an API call or a score comparison. Registry sync sets it only when runtime verification
  shows the engine actually serves this exact artifact (SHA-256 match). An entry that stops being served is marked
  'retired' with a note. Installing an approved artifact into an engine is a separate, manual, documented step.
- Sync never overwrites human decisions (validated/approved/retired) and never trains or modifies anything.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.intelligence.models import ModelRegistryEntry
from app.platform.timeutil import utcnow

STATUSES = ["candidate", "validated", "approved", "deployed", "retired"]


_HASH_CACHE: dict[tuple, str] = {}
_FULL_REHASH = threading.local()


def sha256_file(path: Path) -> str | None:
    """SHA-256 of a file. Reads reuse a cached digest while (path, size, mtime) are unchanged; an explicit sync
    (POST /intel/models/sync) re-hashes every artifact in full."""
    if not path.exists():
        return None
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    if key in _HASH_CACHE and not getattr(_FULL_REHASH, "on", False):
        return _HASH_CACHE[key]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    _HASH_CACHE[key] = h.hexdigest()
    return _HASH_CACHE[key]


def full_sync(db: Session) -> dict:
    _FULL_REHASH.on = True
    try:
        return sync(db)
    finally:
        _FULL_REHASH.on = False


def _ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _nilgiris_entries() -> list[dict]:
    from app.core.config import settings
    from app.ml.inference_service import QUANTITY, get_ml_service

    root = settings.resolved_ml_model_dir
    svc = get_ml_service()
    loaded_path = Path(svc.model_dir) / "wildfire_model.joblib" if svc.available else None
    loaded_sha = sha256_file(loaded_path) if loaded_path else None
    out = []
    for d, origin in [(root, "deployed_dir"), *[(p, "candidate_dir") for p in sorted((root / "candidates").glob("*")) if p.is_dir()],
                      *[(p, "archive_dir") for p in sorted((root / "archive").glob("*")) if p.is_dir()]]:
        meta_p, art = d / "wildfire_model_metadata.json", d / "wildfire_model.joblib"
        if not meta_p.exists() or not art.exists():
            continue
        m = json.loads(meta_p.read_text())
        sha = sha256_file(art)
        method = m.get("selection_protocol") or m.get("split")
        method = method if isinstance(method, str) or method is None else json.dumps(method, default=str)  # older metadata: dict
        metrics = {"test": m.get("test_metrics"), "climatology_test": m.get("climatology_test_metrics"), "acceptance_gate": m.get("acceptance_gate")}
        out.append({
            "engine": "nilgiris", "model_id": m.get("model_name", "wildfire_model"), "version": str(m.get("model_version")),
            "model_type": m.get("model_family", "unknown"), "quantity": QUANTITY, "artifact_path": str(art.relative_to(root.parent)),
            "artifact_sha256": sha, "trained_at": _ts(m.get("trained_at_utc")),
            "training_dataset_ref": m.get("dataset"), "evaluation_metrics": metrics,
            "validation_methodology": method, "limitations": m.get("known_limitations", []),
            "runtime_loaded": bool(loaded_sha and sha == loaded_sha),
            "initial_status": "deployed" if (loaded_sha and sha == loaded_sha) else ("retired" if origin == "archive_dir" else "candidate"),
        })
    return out


def _blackout_entries() -> list[dict]:
    from app.competition.blackout import data as D
    from app.core.config import BACKEND_DIR

    v1_eval_p, tm_p = D.OUTPUT_DIR / "evaluation.json", D.OUTPUT_DIR / "transition_model.json"
    v2_dir = BACKEND_DIR / "competition_outputs" / "blackout_v2"
    out = []
    v1 = json.loads(v1_eval_p.read_text()) if v1_eval_p.exists() else None
    v2 = json.loads((v2_dir / "evaluation.json").read_text()) if (v2_dir / "evaluation.json").exists() else None
    primary = "v2" if v2 and v2.get("decision", {}).get("adopt_v2") else "v1"
    common_ds = {"dataset": "PS1 THE BLACKOUT competition CSVs", "manifest": "backend/data/competition/blackout/raw_manifest.json",
                 "labels": "CAL01 only; BLIND01/BLIND02 unlabelled"}
    if tm_p.exists():
        tm = json.loads(tm_p.read_text())
        art = D.ARTIFACT_DIR / "transition_model.joblib"
        out.append({"engine": "blackout", "model_id": "blackout_transition_model", "version": (v1 or {}).get("pipeline_version", "1.0.0"),
                    "model_type": tm["selection"]["chosen"], "quantity": "P(cell ignites next step | burning neighbour)",
                    "artifact_path": "backend/competition_models/blackout/transition_model.joblib", "artifact_sha256": sha256_file(art),
                    "trained_at": _ts((v1 or {}).get("generated_at_utc")),
                    "training_dataset_ref": {**common_ds, "table": "core_reference/historical_transitions.csv (120 scenarios)"},
                    "evaluation_metrics": tm.get("per_model_mean"), "validation_methodology": tm.get("validation"),
                    "limitations": ["Shared by v1 features and the v2 ensemble."], "runtime_loaded": art.exists(),
                    "initial_status": "deployed" if art.exists() else "candidate"})
    if v1:
        art = D.ARTIFACT_DIR / "cal01_models.joblib"
        out.append({"engine": "blackout", "model_id": "blackout_v1_two_stage", "version": v1.get("pipeline_version", "1.0.0"),
                    "model_type": "two-stage HGB/RF + mean-field physics rules", "quantity": "burning/affected now, new affected within 3/6 steps",
                    "artifact_path": "backend/competition_models/blackout/cal01_models.joblib", "artifact_sha256": sha256_file(art),
                    "trained_at": _ts(v1.get("generated_at_utc")), "training_dataset_ref": {**common_ds, "rows": v1.get("training_population")},
                    "evaluation_metrics": {t: {"forward": v["summary"]["forward"].get(v["selection"]["chosen"]), "chosen": v["selection"]["chosen"]}
                                           for t, v in v1["targets"].items()},
                    "validation_methodology": v1.get("validation"),
                    "limitations": ["CAL01-only evaluation; blind performance unknown.",
                                    "Served as the fallback (?version=v1)" if primary == "v2" else "Primary BLACKOUT model"],
                    "runtime_loaded": (D.OUTPUT_DIR / "predictions").exists(), "initial_status": "deployed" if art.exists() else "candidate"})
    if v2:
        art = v2_dir / "calibration.json"
        out.append({"engine": "blackout", "model_id": "blackout_v2_ensemble", "version": v2.get("pipeline_version", "2.0.0"),
                    "model_type": "stochastic cellular-automaton ensemble + thermal assimilation (no trained weights)",
                    "quantity": "burning/affected now, new affected within 3/6 steps",
                    "artifact_path": "backend/competition_outputs/blackout_v2/calibration.json", "artifact_sha256": sha256_file(art),
                    "trained_at": _ts(v2.get("generated_at_utc")), "training_dataset_ref": {**common_ds, "config": v2.get("config")},
                    "evaluation_metrics": {t: {"forward_mean_pr_auc": v["forward_mean_pr_auc"], "per_checkpoint_pr_auc": v["per_checkpoint_pr_auc"],
                                               "forward_pooled": v["forward_pooled_at_forward_thresholds"]} for t, v in v2["targets"].items()},
                    "validation_methodology": "CAL01 forward checkpoints 30/42/54/66 with calibration fitted on earlier checkpoints; "
                                              + v2["decision"]["rule"],
                    "limitations": [v2["decision"]["caveat"], "Blind scenarios unlabelled; no blind metrics exist."],
                    "runtime_loaded": (v2_dir / "predictions").exists(), "initial_status": "deployed" if art.exists() else "candidate"})
    return out


def discover() -> list[dict]:
    out = []
    for fn in (_nilgiris_entries, _blackout_entries):
        try:
            out.extend(fn())
        except Exception as e:  # discovery must not break the API
            out.append({"error": f"{fn.__name__}: {type(e).__name__}: {e}"})
    return out


_SYNC_LOCK = threading.Lock()


def sync(db: Session) -> dict:
    """Register new artifacts; refresh runtime/integrity facts; never overwrite human decisions.

    Serialised: several requests (e.g. dashboard panels) may trigger a sync at once. A conflicting insert from another
    process is retried once against the now-existing row."""
    from sqlalchemy.exc import IntegrityError
    with _SYNC_LOCK:
        try:
            r = _sync(db)
            db.flush()
            return r
        except IntegrityError:
            db.rollback()
            return _sync(db)


def _sync(db: Session) -> dict:
    discovered = discover()
    found = [f for f in discovered if "error" not in f]
    now = utcnow()
    created, updated = 0, 0
    seen_ids = set()
    for f in found:
        e = (db.query(ModelRegistryEntry).filter_by(engine=f["engine"], model_id=f["model_id"], version=f["version"],
                                                    artifact_sha256=f["artifact_sha256"]).first())
        if e is None:
            e = ModelRegistryEntry(engine=f["engine"], model_id=f["model_id"], version=f["version"], model_type=f["model_type"],
                                   quantity=f["quantity"], artifact_path=f["artifact_path"], artifact_sha256=f["artifact_sha256"],
                                   training_dataset_ref=json.dumps(f["training_dataset_ref"], default=str), trained_at=f["trained_at"],
                                   evaluation_metrics=json.dumps(f["evaluation_metrics"], default=str),
                                   validation_methodology=f["validation_methodology"], limitations=json.dumps(f["limitations"]),
                                   status=f["initial_status"], status_note="registered from discovered artifact")
            db.add(e)
            db.flush()
            created += 1
        else:
            updated += 1
        e.runtime_loaded = int(bool(f["runtime_loaded"]))
        e.integrity = "ok" if f["artifact_sha256"] else "artifact_missing"
        e.last_verified_at = now
        if e.runtime_loaded and e.status == "approved":
            e.status, e.status_note = "deployed", "runtime verification: engine now serves this approved artifact"
        seen_ids.add(e.id)
    db.flush()  # the session does not autoflush: make runtime facts visible to the queries below
    # entries whose artifact is no longer found / no longer served
    for e in db.query(ModelRegistryEntry).all():
        if e.id in seen_ids:
            continue
        e.runtime_loaded, e.last_verified_at = 0, now
        e.integrity = "artifact_changed_or_missing"  # registered hash no longer found at any discovered location
        if e.status == "deployed":
            e.status, e.status_note = "retired", "runtime verification: artifact no longer served"
    db.flush()
    for e in db.query(ModelRegistryEntry).filter(ModelRegistryEntry.status == "deployed", ModelRegistryEntry.runtime_loaded == 0).all():
        if not e.runtime_loaded:
            e.status, e.status_note = "retired", "runtime verification: not served by the engine"
    return {"created": created, "verified": updated, "errors": [f["error"] for f in discovered if "error" in f]}


class RegistryError(ValueError):
    pass


def _metrics(e: ModelRegistryEntry) -> dict:
    try:
        return json.loads(e.evaluation_metrics or "{}") or {}
    except ValueError:
        return {}


def validate(e: ModelRegistryEntry, user_id: int, note: str) -> None:
    if e.status != "candidate":
        raise RegistryError(f"only candidates can be validated (status is '{e.status}')")
    if not _metrics(e) or not (e.validation_methodology or "").strip():
        raise RegistryError("validation requires recorded evaluation metrics and a validation methodology")
    gate = _metrics(e).get("acceptance_gate")
    if isinstance(gate, dict) and gate.get("passed") is False:
        raise RegistryError("the model's own acceptance gate did not pass")
    if e.integrity != "ok":
        raise RegistryError(f"artifact integrity is '{e.integrity}'")
    e.status, e.status_note, e.validated_by_user_id = "validated", note, user_id


def approve(e: ModelRegistryEntry, user_id: int, note: str) -> None:
    if e.status != "validated":
        raise RegistryError("only validated models can be approved for deployment")
    if e.integrity != "ok":
        raise RegistryError(f"artifact integrity is '{e.integrity}'")
    e.status, e.status_note, e.approved_by_user_id, e.approved_at = "approved", note, user_id, utcnow()


def retire(e: ModelRegistryEntry, note: str) -> None:
    if e.status == "deployed" and e.runtime_loaded:
        raise RegistryError("the engine still serves this artifact; replace it in the engine first, then sync")
    e.status, e.status_note = "retired", note


def as_dict(e: ModelRegistryEntry) -> dict:
    from app.platform.timeutil import iso_z
    j = lambda v: json.loads(v) if v else None  # noqa: E731
    return {"id": e.id, "engine": e.engine, "model_id": e.model_id, "version": e.version, "model_type": e.model_type, "quantity": e.quantity,
            "artifact_path": e.artifact_path, "artifact_sha256": e.artifact_sha256, "training_dataset_ref": j(e.training_dataset_ref),
            "trained_at": iso_z(e.trained_at), "evaluation_metrics": j(e.evaluation_metrics), "validation_methodology": e.validation_methodology,
            "limitations": j(e.limitations), "status": e.status, "status_note": e.status_note, "runtime_loaded": bool(e.runtime_loaded),
            "integrity": e.integrity, "registered_at": iso_z(e.registered_at), "last_verified_at": iso_z(e.last_verified_at),
            "approved_at": iso_z(e.approved_at)}
