# Changes

Base: Micah's `roar2026/competition_code` (= Mark's `ROAR_1_S25` + tuning, which is
Derek's `ROARCompetition` + Mark's changes). Everything below is measured against that
tree. 

## Modified files (3)

### `competition_code/submission.py` (+14 / −12 lines)
- Added `from tuning import env_get`.
- All 12 `os.environ.get(...)` calls (`ROAR_STEER_SECTION`, `ROAR_NOSNAP`, `ROAR_LOOKAHEAD`,
  `ROAR_AVG_SECTION`, `ROAR_SHIFT_SECTION`, `ROAR_WIDEN_PRIMARY`, `ROAR_LAUNCH_TICKS`,
  `ROAR_LAUNCH_THR`, `ROAR_GEAR_DIV`, `ROAR_S3_BRAKE_SPD`, `ROAR_S3_SLOW_SPD`,
  `ROAR_WP2381_SPD`) now go through `env_get(...)`. Defaults unchanged.
- s4 corner widening (the substantive change): WaypointLine is now constructed with 
  _widen_specs() + _widen_s4_specs() (submission.py:~358). Adds two 80-point   
  raised-cosine lobes over line indices 2758:2838:-0.5, 2838:2918:0.5 — widens the 
  section-4 apex (raw radius 38.9 → ~40.7 m) using the same late-apex shape as the   
  shipped s1/s2 lobes: wide entry, peak on the apex, exit untouched. It shifts only
  WaypointLine's static steering line — maneuverable waypoints, throttle radius windows,
  and the s3 steering path are untouched.
- Supporting: _widen_s4_specs() (parses the spec, env-overridable under ROAR_SWEEP_MODE=1
  for sweeps; baked default is the shipped value in competition) and the import of _widen_specs.

### `competition_code/ThrottleController.py` (+4 / −2 lines)
- Added `from tuning import env_get`; the two `os.environ.get` calls behind
  `ROAR_MU_SCALE`, `ROAR_MU_SECTION`, `ROAR_BRAKE_K`, `ROAR_LIGHT_BRAKE`, `ROAR_SPEED_CHG`,
  `ROAR_BRAKE_CAP`, `ROAR_BRAKE_DIV`, `ROAR_EARLY_THR` now use `env_get`. Mu table untouched.
- THR_HACK_4/9/DEF env knobs (lines ~49-57) replace three hardcoded throttle-re-throttle 
  step values (0.03/0.06/0.03) with the same baked defaults;

### `competition_code/WaypointLine.py` (+21 / −4 lines)
- `os.environ.get("ROAR_WIDEN", ...)` → `env_get(...)`.
- **New hook `ROAR_WIDEN_EXTRA`:** appended to the shipped four-corner line (or to
  `ROAR_WIDEN` if that is set). Micah's `ROAR_WIDEN` *replaces* the shipped line, so a
  sweep that forgot to restate all four tuned corners silently tested a different line.
- **`WaypointLine(widen_specs=None)`:** optional constructor argument so offline tools
  can build the stock line (`[]`) or any explicit line. `WaypointLine()` is unchanged.
- **Bug fix in `find_closest_index`:** the fall-through path returned `target_location`
  (a coordinate array) where every caller expects an index, which would raise on the next
  `line_locations[ind]`. It now returns the last index examined. Not reached in normal
  laps; it only matters in the situation where the old code would have crashed.

## New files

| File | What it is |
|---|---|
| `competition_code/tuning.py` | `env_get(name, default)`: returns the baked-in default unless `ROAR_SWEEP_MODE=1`. One switch instead of twenty variables; prints a warning banner when active. |
| `tools/propose_widen.py` | Offline line-shape proposer (Micah's method, automated). Validated: reproduces his four stock radii and four shipped windows. Emits `tools/sweep_plan.json`. |
| `tools/sweep.py` | Live-run harness: baseline first, worst-of-N, any collision = fail, noise margin, gentlest-first ladders, stacking, fail-fast, timeouts, resume, final re-validation. |
| `tools/sweep_plan.json` | Generated plan: sections 4 and 5 (line ladders, then grip ladders). 10 configs. |
| `tests/test_default_equivalence.py`, `tests/snapshot.py` | Proves default behaviour == Micah's. |
| `tests/test_sweep.py`, `tests/fake_runner.py` | Tests the harness end-to-end against a synthetic runner (no CARLA). |
| `README.md`, `CHANGES.md`, `NOTICE.md` | Docs. |

## Unchanged (byte-identical to Micah's)
`LateralController.py`, `SectionStats.py`, `SpeedData.py`, `competition_runner.py`,
`infrastructure.py`, `TUNING.md`, `waypoints/*`, and all of `analysis/`.

## Verification (run in this environment, no CARLA)
- `tests/test_default_equivalence.py`: 6/6 pass — default env == Micah's shipped config;
  junk `ROAR_*` variables are ignored outside sweep mode (and demonstrably *do* change
  Micah's tree); sweep mode honours overrides identically; `ROAR_WIDEN_EXTRA` is additive.
- `tests/test_sweep.py`: 19/19 pass, repeated 3×.
- `tools/propose_widen.py` validation block: stock radii 37.4 / 54.5 / 50.0 / 65.0 m and
  windows match Micah's shipped values to ≤1 line index.

## What was NOT verified
- **No lap time was measured.** This environment has no CARLA server. The merged tree's
  default behaviour is provably Micah's (319.60–319.75 s by his measurements on his
  machine); any improvement beyond that has to come from running `tools/sweep.py`.
- The sweep plan's gains are predictions from radius geometry, not results. Micah's own
  record shows radius gain does not translate 1:1 (section 2: +17% radius, +3% usable mu).
