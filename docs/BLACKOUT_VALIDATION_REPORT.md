# BLACKOUT engine validation report (2026-12-23)

- **Script:** `backend/tools/validate_blackout.py` (read-only).
- **Raw output:** [ml-validation/blackout_validation_2026-12-23.json](ml-validation/blackout_validation_2026-12-23.json).
- **Background:** [BLACKOUT_FINAL_SUBMISSION.md](BLACKOUT_FINAL_SUBMISSION.md), [BLACKOUT_DATA_LINEAGE.md](BLACKOUT_DATA_LINEAGE.md).

BLACKOUT is a PS1 competition engine running on simulated data, on a 64×64 grid of 100 m cells that is **not georeferenced**. It is independent of the Nilgiris engine: no shared code path, model or data. It is never drawn on the operational map, and it is never presented as real fires.

## Results

| Check | Result |
|---|---|
| Raw inputs unchanged | 10/10 files match the SHA-256 manifest |
| Stored outputs unchanged | Every file in `competition_outputs/blackout_v2/manifest.json` matches (predictions, raw arrays, evaluation, calibration) |
| Reproducibility | v2 ensemble re-run in memory with the recorded seeds (seed_base + cutoff; 400 runs): **CAL01@42 and BLIND01@42 bitwise identical** to the stored arrays (max difference 0.0); about 7 s each |
| Blind protection | Ground truth on disk covers **CAL01 only**; BLIND01/BLIND02 have no labels to leak |
| Availability gate | At every checkpoint, the packets used have `available_step ≤ cutoff` |
| Input handling | Invalid scenario or checkpoint → 404; invalid version → 400; non-integer cutoff → 422; no 500s (probed on a scratch database) |
| Existing test suites | `test_blackout.py`, `test_blackout_v2.py`: passing (within 256) |

## Assumptions and limitations (unchanged; validated as documented, not removed)

1. **Unknown blind performance.** Only CAL01 is labelled. v1 and v2 were compared on the same CAL01 checkpoints, with no untouched holdout.
2. **Spread model.** 8-neighbour spread with historical transition probabilities; no spotting; wind persisted after the cutoff.
3. **Monte-Carlo variation.** About ±0.03 PR-AUC with a different seed (a fixed seed makes reruns identical, as shown above).
4. **Resource policies are hypothetical.** They are scored by *predicted* risk covered; the what-if tables depend on an **assumed** effectiveness.

**Never claimed:** burned area, containment time, or real-world containment performance. The UI labels these sections *Measured* (CAL01 only), *Prediction*, *Unvalidated inference* (blind scenarios) and *Hypothetical* (resource policies).
