# Tuning notes — ROAR Monza

## Provenance

This submission is built on the public `ROAR_1_S25` codebase
(github.com/MightyMark3/ROAR_1_S25), which was measured at **321.25 s** on this
machine. Fallbacks: `../solution_v2_320s/` (the grip-tuned 320.3 s config,
deterministic across 4 runs) and `../solution_v1_358s/` (our own clean-sheet
solution, 358.20 s).

## Where it stands

| | 3-lap time | collisions |
|---|---|---|
| `advay_ref` (recorded) | 321.70 s | 0 |
| `ROAR_1_S25` as given | 321.25 s | 0 |
| grip-tuned (`solution_v2_320s`) | 320.30 s | 0 |
| **this submission** | **319.60–319.75 s** | **0** |

Eight consecutive clean runs — four in candidate verification, four in final
validation with every `ROAR_*` variable explicitly cleared (so the tune is
provably in the source, not leaking in from a sweep). Worst run 319.75.

The stock line alone spans 320.20–320.55 across runs, so treat any single-run
"gain" under ~0.3 s as noise until it repeats.

## Two things were changed

**1. Per-section grip** in `ThrottleController.get_target_speed`:

| section | was | now | note |
|---|---|---|---|
| 0 | 2.75 | 3.05 | |
| 1 | 2.75 | 2.97 | DNFs at 3.03 |
| 2 | 3.35 | 3.35 | at its limit *on the old line* |
| 3 | 3.30 | 3.36 | |
| 4 | 2.85 | **3.14** | biggest single gain, −0.50 s; DNFs at 3.17 |
| 5 | 2.75 | 2.98 | |
| 6 | 3.30 | 3.30 | **at its limit** |
| 7 | 2.75 | 2.85 | |
| 8 | 2.75 | 2.98 | |
| 9 | 2.10 | 2.10 | low on purpose; hurts either way |

A global grip increase does not work — +2 % is already a DNF, because sections
2 and 6 sit exactly on their limit. Each section had to be probed alone.

**2. The racing line through section 2's corner** — see below. This is what
took it from 320.30 to 320.15.

## The line: late-apex widening

`ROAR_WIDEN` in `WaypointLine.py` shifts a window of the line sideways along the
local left-normal, with a raised-cosine profile that is zero at both ends of the
window so the line stays continuous and pure-pursuit never sees a step.

The shipped value opens section 2's corner from **54.5 m to 63.6 m** radius:

    entry 1313-1393  +0.9 m      apex 1393-1473  -0.9 m      exit untouched

That is a late-apex line: wide entry, tight apex, exit left exactly where it
already worked. Section 2 went 167 → 165 ticks.

Rules learned the expensive way:

* **Only the apex may move.** The first attempt added an exit lobe and crashed
  at line index 1527, 3.06 m off-line — the car runs wide at corner *exit*.
  Pushing the exit in *either* direction DNFs, so it is pinned on both sides.
* **Dropping the exit lobe costs no radius**, because the apex sets the
  minimum. Entry displacement alone gives +0.0 %.
* Collisions scale cleanly with magnitude — 0.9 m → 1, 1.2 m → 22, 1.5 m → 60.
  That dose-response is how you tell a genuine limit from a bug in the hook.
* **Only section 2 responds.** Sections 3, 6, 1 and 5 all DNF at 0.9 m.
  Sections 0 and 9 never consult the line (`NOSNAP`), so widening does nothing
  there. Section 8 measures *negative* — it is already a 131 m sweeper.
* Lowering mu to compensate for the wider line makes it **worse** (135
  collisions): a slower entry reshapes the whole trajectory rather than just
  trimming speed.

**Settle direction offline.** Computing the resulting Menger radius per
candidate is free and found both the correct sign and the entry-alone null
result, saving several 7-minute runs. `analysis/line_room.py` and
`analysis/section_radius.py` do this.

## Dead ends

Every parametric family is exhausted — 41 measured configs, all null or DNF:

* **Braking shape.** `ROAR_LIGHT_BRAKE` 0.6 → 0.30 produced *identical section
  ticks*; that branch effectively never fires. The controller is already
  saturated bang-bang. `ROAR_SPEED_CHG`, `ROAR_BRAKE_CAP`, `ROAR_BRAKE_DIV`,
  `ROAR_EARLY_THR` likewise neutral or DNF.
* **Braking later.** `ROAR_BRAKE_K` 835/860/900 all DNF. The default 825 already
  implies ~32 m/s² against a *measured* 16–19.
* **Steering authority.** Sections 0, 1, 8 were the only ones with no trim;
  adding it is neutral (sec 1, sec 8) or DNF (sec 0).
* **Line snapping.** Turning it on for sections 0/9 changes nothing — section 9
  holds at 202 ticks regardless, and moves one tick for a 10 % grip swing.
* **Corner averaging and lookahead.** Section 9 averages zero points and that is
  load-bearing: smoothing the hairpin at all crashes the car. Scaling lookahead
  ±15 % DNFs in *both* directions — it is co-tuned with the steering ladder.
* **The hand-placed brake events.** Waypoint 2381 (fires above 257 km/h against
  a 257.3 limiter) is a measurable **no-op** — disabling it gives identical
  ticks. Waypoint 800 DNFs if moved later.

## Testing

```powershell
cd analysis
.\sweep_widen3.ps1 -Timeout 400   # battery; edit $configs for what to try
.\race.ps1 -Tag check -Attempts 2 # one validated race of the shipped config
```

Environment overrides let a tune be swept without editing files between runs —
`ROAR_MU_SCALE`, `ROAR_MU_SECTION`, `ROAR_BRAKE_K`, `ROAR_WIDEN`,
`ROAR_STEER_SECTION`, `ROAR_NOSNAP`, `ROAR_AVG_SECTION`, `ROAR_SHIFT_SECTION`,
`ROAR_LOOKAHEAD`, `ROAR_LIGHT_BRAKE`, `ROAR_SPEED_CHG`, `ROAR_BRAKE_CAP`,
`ROAR_BRAKE_DIV`, `ROAR_EARLY_THR`, `ROAR_S3_BRAKE_SPD`, `ROAR_WP2381_SPD`.
All are unset in competition and are no-ops there — **except `ROAR_WIDEN`,
whose default IS the shipped line**, so setting it replaces rather than adds.

**Repeat anything before believing it.** One config ran 320.35 s clean twice
then crash-looped from the start on the third attempt. Judge a candidate on its
worst run: a major collision respawns to the lap start and costs a whole lap.

## Two findings worth carrying forward

**Magnitude was the whole game.** Sections 1, 3 and 6 were each written off as
"rejects widening" after a single probe at 0.9 m. Every one of them came good
at 0.5 m or 0.3 m. Section 2 works at 0.9 and collides at 1.2, so the working
window is narrow and *differs per corner* — one failed magnitude says nothing
about the corner, only about that magnitude.

**Fewer moving parts was NOT safer, and the prediction that it would be was
wrong.** `s2+s1+s6` alone looks simpler and turned a 319.80, but finished only
2 of 4 runs. Adding section 3's widening and the section-2 grip bump made it
*repeatable*, not merely faster: 8 for 8 clean. Judge a candidate on its worst
run — a major collision respawns to the lap start and costs a whole lap, so a
config that is quick when lucky is worth less than a slower one that always
finishes.

## The search is finished — what the last round ruled out

**An empirical track boundary from our own crashes.** 95 sweep logs held 3226
major collisions, each stamped with the waypoint the car had reached. That is
the boundary information everyone said was unavailable, sitting in files nobody
read — `analysis/crash_atlas.py` mines it. **Filter respawn loops first**: a
crash-looping config respawns and re-crashes at the spawn point, so 90 % of the
raw count is repeats of one failure clustered at waypoints 0–59. Unfiltered it
says "section 0 is 87 % of all crashes", which is pure artifact. Filtered to
hits the car drove ≥250 waypoints to reach, 312 remain:

    sec 1  132    sec 5    6
    sec 2  115    sec 6    6
    sec 0   28    sec 4    1
    sec 3   23    sec 8    1
                  sec 7    0
                  sec 9    0

**Sections 7 and 8 have never crashed** and carry the lowest grip on the track.
Pushed hard — section 8 to mu 4.4, a 48 % increase — every run was clean and
every run was the same speed, with section ticks identical to baseline. They
are not the constraint in *either* direction: their targets already exceed what
the car reaches, since section 8 spends its fast half on the 257 km/h limiter.
**"Never crashes" means never binding, not free speed.**

**Grip does not come unpinned again.** Section 2's mu moved because its radius
grew 17 %; sections 1, 3 and 6 grew ~9 % and stayed pinned (s1 3.05 → 4
collisions, s6 3.50 → DNF, s2 3.50 → 7 collisions). The effect scales with the
radius change.

**Sections 0 and 9 are reachable but not worth it.** They ignore `WaypointLine`,
so `ROAR_WIDEN_PRIMARY` shifts the raw waypoints instead. The hairpin measured
+1.3 % speed for 1.2 m of shift — at R 20.8 m the *track* is the limit, not the
line. Section 0's corner gave one tick, inside noise, and DNFs at 0.9 m.

**The standing start is already optimal.** Lap 1 spends 437 ticks in section 0
against 322 flying — 5.75 s of pure launch — so it looked like the largest
untouched block on the card. Capping throttle off the line (real cars launch on
traction control, and a spinning tyre puts down less force than a gripping one)
made lap 1 monotonically *worse*: 110.35 stock, 110.60 at 0.40×10 ticks, 110.65
at 0.70×20, 110.85 at 0.70×45. A clean dose-response in the wrong direction —
there is no recoverable wheelspin in this vehicle model. The `gear` comment
("gears do not appear to have an impact") is also correct: `ROAR_GEAR_DIV=30`
gives a byte-identical lap 1.

**The finish line offers no shortcut.** `lap_finished` fires when the runner's
`furthest_waypoints_index` comes within 5 of the end of its 3-lap list, and
that list is rotated to begin at the spawn — so the line sits about 23 m past
section 0's last corner. There is no stretch where the car brakes for a corner
it will never take.

## What is left

Nothing cheap. Grip, braking, steering and the hand-placed hacks are mined out
across 60+ measured configs, and the four corners that respond to widening are
all at their working limit. Further gain needs corners the line cannot reach:
sections 0 and 9 never consult `WaypointLine` at all (`NOSNAP`), and section 9
holds the hairpin — radius 20 m, 72 km/h, 83 ticks a lap, the slowest point on
the track. Making it use the racing line is a one-flag change that measured
neutral; making it *faster* would mean reshaping `waypointsPrimary` itself,
with section 9's steering ladder re-tuned alongside, since the two are
co-tuned and every attempt to move one alone has DNF'd.
