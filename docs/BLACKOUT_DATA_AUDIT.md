# PS1 "THE BLACKOUT: Wind Shift" — Data Audit

Source: `E:\downloads\PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip` (SHA-256 `ecc1ed79…3e08`, unmodified).
Extracted read-only copy: `backend/data/competition/blackout/raw/` (git-ignored). Per-file SHA-256 values are in `raw_manifest.json`.
All figures below come from profiling scripts run on 2026-12-22.

## Entities and relationships

```
scenario_catalog (3)  ──< checkpoints (5 per scenario, cutoff 18/30/42/54/66, horizons 3 & 6)
        │                         │
        ├──< thermal_packets ─────┤ (scenario, cell, event_step, available_step)  >── sensor_sources (4)
        ├──< weather_packets      │ (scenario, station, event_step, available_step, x/y)
        └──< calibration_truth (CAL01 only: scenario, cutoff_step, cell)
terrain (cell grid) ── cell_id joins thermal_packets / calibration_truth
reference weather (stations × hour 0–23, climatological) ; historical_transitions (120 other scenarios) ; resources (6 units)
```

- **Grid:** 64 × 64 cells of 100 m. `cell_id = C{row*64+col:04d}`, with `x_m = col*100` and `y_m = row*100` (verified for 100 % of terrain rows).
- **Time:** step = 10 min (`cutoff_minute = 10 × cutoff_step`). The truth window is steps 0–72 for all scenarios, and every scenario has its initial ignition cell at C2015.

## Files

| File | Rows | Key columns / units | Issues found → handling |
|---|---|---|---|
| scenario_catalog | 3 | CAL01 (calibration), BLIND01, BLIND02 (blind) | none |
| checkpoints | 15 | cutoff_step, horizons 3/6 | none |
| sensor_sources | 4 | DRONE_A, DRONE_B (mobile IR), SAT_A (remote IR), GROUND_A (fixed nodes) | units "fraction or pct" |
| thermal_packets | 60,533 | thermal_value + thermal_unit (`fraction` 32,755 / `pct` 27,778), quality_hint 0–1, event_step 0–72, available_step 0–84 | 1,354 exact duplicate rows (same packet_id) → dropped. 2,102 `-999` sentinels and 1,977 NaN → missing. After pct→fraction: 684 values > 1 (up to 1.9) and 356 values < 0 → clipped to [0, 1] and flagged as artifacts. Latency 0–12 steps (mean 2.6, similar for all sources). |
| weather_packets | 4,087 | 64 stations on an 8 × 8 lattice; event_step every 3 steps; wind_speed (`m/s` 2,024 / `km/h` 2,063); wind_from_deg; temp_c; humidity_pct | 171 duplicates → dropped. `-999` sentinels in all 4 measures. NaN 164–202 per measure. Invalid codes: wind_from 400 / 721 / −45, humidity 145, wind 95 m/s (= 342 km/h), negative speeds → missing. km/h ÷ 3.6 → m/s. Latency 0–12 steps. |
| core_reference/terrain | 4,186 | elevation (`m` 4,000 / `ft` 186), fuel_density 0–1, fuel_moisture 0.08–0.40, land_cover | 90 duplicate cells (identical) → dropped. ft × 0.3048 → m. 71 fuel_density `-999` and 134 fuel_moisture NaN → imputed with the land-cover median (+ missing flags). |
| core_reference/weather | 1,571 | 64 stations × hour 0–23; mixed units | 35 duplicates; 75 NaN wind_speed. No sentinels. The mapping of hour to scenario steps is not documented, so it is used only as a background prior (station median), never as a scenario observation. |
| core_reference/historical_transitions | 12,120 | 120 scenario_ids; fuel_density, moisture, slope_deg (−30…30), wind_toward_target_ms (−12…12), distance_m (100 or 141.42 = orthogonal/diagonal neighbour), ignited_next_step (19.7 % positive) | 120 duplicates → dropped; 303 NaN moisture → imputed with a missing flag. These are different scenarios from CAL01/BLIND, which makes this the only multi-scenario labelled data. |
| core_reference/resources | 6 | start_cell, speed_m_per_min, capacity_cells, cooldown_min | none |
| calibration_truth | 20,480 | CAL01 × 5 checkpoints × 4,096 cells; burning_now, affected_now, new_affected_3, new_affected_6, burnable | No NaN or duplicates. Consistent: burning ⊂ affected, new_3 ⊂ new_6, new cells never already affected, unburnable never affected. |

## Labels (CAL01)

| cutoff | burning_now | affected_now | new_affected_3 | new_affected_6 |
|---|---|---|---|---|
| 18 | 94 | 170 | 73 | 172 |
| 30 | 209 | 569 | 127 | 275 |
| 42 | 338 | 1,211 | 229 | 415 |
| 54 | 404 | 2,060 | 226 | 422 |
| 66 | 398 | 2,920 | 242 | 409 |

- **Burnable:** 3,890 cells. `burnable == (land_cover != "rock")` holds exactly (206 rock cells), so blind scenarios derive it from terrain.
- **Burn-out:** cells burn and then burn out. The ignition cell C2015 is affected but no longer burning at step 18.

## Wind shift (circular mean of valid packets, by event_step)

| Scenario | Early (0–18) | Mid (27–36) | Late (54–72) |
|---|---|---|---|
| CAL01 | ~70–74° | ~189–199° | ~27–31° (after ~146° at step 45) |
| BLIND01 | ~74–79° | ~239–245° | ~145–150° |
| BLIND02 | ~69–80° | ~316–319° | ~169–173° (from step 45) |

Wind speed medians are 6–11 m/s, peaking around steps 27–45. Each scenario has a different shift sequence, so the shift pattern seen in CAL01 does not transfer directly to the blind scenarios.

## Temporal constraint

- At checkpoint `c`, only packets with `available_step <= c` may be used. Packets can arrive up to 12 steps after their event.
- **Coverage:** only about 21 % of cells have any thermal packet in the last 6 steps at a checkpoint.
- **Signal:** single readings are weak evidence. At cutoff 42, the median recent max is 0.37 for burning cells and 0.23 for non-burning cells.

## Key limitation

There is exactly one labelled scenario (CAL01). Validation inside CAL01 can only be spatial and temporal. It cannot measure generalisation to new scenarios. BLIND01 and BLIND02 have no labels, and their predictions are not evaluated.
