"""Propose NEW late-apex line windows, offline, the way Micah's notes describe.

Micah's tuning log says the remaining lever is the shape of the racing line,
that direction and magnitude must be settled offline by computing the resulting
Menger radius, and that "a failed magnitude says nothing about the corner,
only about that magnitude".  Sections 1, 2, 3 and 6 have been opened; section 5
was probed once at 0.9 m (DNF) and never retried smaller, and section 4 - whose
grip gave the biggest single gain on the card - has never had its line touched.

This tool automates the offline half of that loop:

  1. builds the unmodified line (WaypointLine(widen_specs=[]));
  2. measures radius exactly as Micah did - Menger radius over +/-14 line
     points (this reproduces his stock radii 54.5 / 37.4 / 65.0 / 50.0 m);
  3. finds each section's tightest point c and lays his window shape around it:
         apex  lobe  [c-40, c+40]    (sign -s * m)
         entry lobe  [c-120, c-40]   (sign +s * m)
     (this reproduces his four shipped windows to within one index);
  4. for both signs and several magnitudes, applies the shape with the real
     WaypointLine.apply_widen and reports the new minimum radius;
  5. optionally writes a plan for tools/sweep.py.

It cannot tell you whether the car survives - only a live run can.  It tells
you which sign opens the corner and how much radius each magnitude buys, so
live runs are not spent on shapes that do nothing.

    python tools/propose_widen.py
    python tools/propose_widen.py --write-plan tools/sweep_plan.json
"""
import argparse
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = os.path.join(ROOT, "competition_code")
sys.path.insert(0, CODE)

from WaypointLine import WaypointLine  # noqa: E402

HALF = 14                      # chord half-width in line points (Micah's metric)
APEX_HALF, ENTRY_LEN = 40, 80  # window geometry measured from his shipped specs
MAGNITUDES = [0.2, 0.3, 0.5, 0.7, 0.9]

# Section start locations, copied from submission.py (x, y in metres)
SECTION_START_XY = [(-278, 372), (64, 890), (511, 1037), (762, 908), (198, 307),
                    (-11, 60), (-85, -339), (-210, -1060), (-318, -991), (-352, -119)]
# Current grip table (ThrottleController.get_target_speed) - informational
MU = [3.05, 2.97, 3.45, 3.36, 3.14, 2.98, 3.30, 2.85, 2.98, 2.10]

# Corners already opened in the shipped line: section -> (entry lobe start, apex lobe end)
SHIPPED = {1: (883, 1043), 2: (1313, 1473), 3: (1688, 1848), 6: (4036, 4196)}

# What Micah's notes say about each section, so the report separates
# "already done" from "never tried" from "tried and not worth it".
STATUS = {
    0: "skip: line not used here (NOSNAP) - would need WIDEN_PRIMARY",
    9: "skip: line not used here; hairpin is geometry-bound (notes)",
    1: "shipped", 2: "shipped", 3: "shipped", 6: "shipped",
    4: "NEVER TRIED - biggest mu gain on the card (3.14, DNF at 3.17)",
    5: "probed once at 0.9 m (DNF); never retried at <=0.5 m",
    7: "low value: never crashes, never binding (mu +48% changed nothing)",
    8: "low value: already a 131 m sweeper; measured negative",
}


def menger(p1, p2, p3):
    a, b, c = math.dist(p1, p2), math.dist(p2, p3), math.dist(p1, p3)
    if min(a, b, c) < 1e-6:
        return 1e5
    sp = (a + b + c) / 2
    area2 = sp * (sp - a) * (sp - b) * (sp - c)
    if area2 < 1e-9:
        return 1e5
    return a * b * c / (4 * math.sqrt(area2))


def radius_profile(pts, half=HALF):
    n = len(pts)
    return np.array([menger(pts[(i - half) % n], pts[i], pts[(i + half) % n])
                     for i in range(n)])


def xy(line):
    return np.array([p[:2] for p in line.line_locations])


def section_ranges(pts):
    """Line-index range [start, end) of each section, wrapping allowed."""
    starts = []
    for sx, sy in SECTION_START_XY:
        starts.append(int(np.argmin(np.hypot(pts[:, 0] - sx, pts[:, 1] - sy))))
    return [(starts[k], starts[(k + 1) % 10]) for k in range(10)]


def indices(a, b, n):
    return [i % n for i in range(a, b + (n if b <= a else 0))]


def shape(c, sign, mag, entry=True):
    """Micah's late-apex shape.  entry=False drops the entry lobe: it adds no
    radius by itself (his notes: entry-only gives +0.0%) - the apex lobe sets
    the minimum - so it is only kept where it does not collide with a
    neighbouring corner's window."""
    apex = (c - APEX_HALF, c + APEX_HALF, -sign * mag)
    if not entry:
        return [apex]
    return [(c - APEX_HALF - ENTRY_LEN, c - APEX_HALF, sign * mag), apex]


def overlaps(spec_a, spec_b):
    return min(spec_a[-1][1], spec_b[-1][1]) > max(spec_a[0][0], spec_b[0][0])


def corner_region(c):
    """The corner's own neighbourhood: the apex lobe plus the chord half-width.

    (An earlier, wider region let neighbouring corners leak into the minimum -
    sections 4 and 5 both reported the same 47.7 m.)
    """
    return range(c - APEX_HALF - HALF, c + APEX_HALF + HALF + 1)


def min_radius(specs, region, n):
    pts = xy(WaypointLine(widen_specs=specs))
    r = radius_profile(pts)
    return float(r[[i % n for i in region]].min())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write-plan", metavar="PATH")
    args = ap.parse_args()

    stock = xy(WaypointLine(widen_specs=[]))
    n = len(stock)
    rad = radius_profile(stock)
    ranges = section_ranges(stock)

    # --- validate the method against the four corners Micah already shipped ---
    print("VALIDATION against Micah's shipped corners (stock-line radius, m)")
    print("  sec   claimed  measured   window (mine)        window (shipped)")
    claimed = {2: 54.5, 1: 37.4, 6: 65.0, 3: 50.0}
    ok = True
    for sec, (lo, hi) in sorted(SHIPPED.items()):
        idx = indices(lo, hi + 1, n)
        c = idx[int(np.argmin(rad[idx]))]
        mine = (c - APEX_HALF - ENTRY_LEN, c + APEX_HALF)
        close = abs(mine[0] - lo) <= 2 and abs(mine[1] - hi) <= 2
        ok &= close and abs(rad[c] - claimed[sec]) < 0.2
        print(f"  {sec}     {claimed[sec]:5.1f}   {rad[c]:6.1f}     {mine[0]:5d}-{mine[1]:<5d}       "
              f"{lo:5d}-{hi:<5d}  {'ok' if close else 'MISMATCH'}")
    print("  -> method reproduces Micah's windows and stock radii" if ok
          else "  -> WARNING: method does not reproduce his windows; treat output with care")

    # --- proposals ---
    print("\nPROPOSALS (min radius within the corner after the shape is applied)")
    print("  sec  tightest  R_stock  sign  " + "  ".join(f"{m:>4.1f}m" for m in MAGNITUDES)
          + "   status")
    plan_groups = []
    planned = []   # full-shape windows already planned, to detect overlaps
    for sec in range(10):
        lo, hi = ranges[sec]
        idx = indices(lo, hi, n)
        c = idx[int(np.argmin(rad[idx]))]
        region = corner_region(c)
        r0 = min_radius([], region, n)
        best = None
        gains = {}
        for sign in (+1, -1):
            g = {m: min_radius(shape(c, sign, m), region, n) / r0 - 1 for m in MAGNITUDES}
            gains[sign] = g
            if best is None or g[0.5] > gains[best][0.5]:
                best = sign
        g = gains[best]
        print(f"  {sec:2d}   {c:6d}   {r0:6.1f}   {'+' if best > 0 else '-'}    "
              + "  ".join(f"{100 * g[m]:+5.1f}%" for m in MAGNITUDES) + f"   {STATUS[sec]}")

        if STATUS[sec].startswith(("NEVER", "probed")):
            rungs = []
            full = shape(c, best, 0.5)
            entry_ok = not any(overlaps(full, w) for w in planned)
            planned.append(full)
            for m in (0.2, 0.3, 0.5):
                spec = shape(c, best, m, entry=entry_ok)
                gm = min_radius(spec, region, n) / r0 - 1
                tag = "" if entry_ok else ", apex-only"
                rungs.append({
                    "name": f"sec{sec} widen {m:.1f}m{tag} (R {100 * gm:+.1f}%)",
                    "env": {"ROAR_WIDEN_EXTRA": ",".join(f"{a}:{b}:{v:+.2f}" for a, b, v in spec)},
                })
            plan_groups.append({"group": f"sec{sec}_line", "rungs": rungs})
            # grip ladder, only meaningful once the line has opened the corner
            mu = MU[sec]
            plan_groups.append({
                "group": f"sec{sec}_grip",
                "requires": f"sec{sec}_line",   # grip only helps once the line has opened the corner
                "rungs": [{"name": f"sec{sec} mu {mu + d:.2f}",
                           "env": {"ROAR_MU_SECTION": f"{sec}:{mu + d:.2f}"}}
                          for d in (0.03, 0.06)],
            })

    # --- do any two proposed shapes overlap each other (or a shipped corner)? ---
    print("\nINTERACTIONS between proposed windows (stacked in one run)")
    cs = {}
    for sec in range(10):
        lo, hi = ranges[sec]
        idx = indices(lo, hi, n)
        cs[sec] = idx[int(np.argmin(rad[idx]))]
    cand = [k for k in range(10) if STATUS[k].startswith(("NEVER", "probed"))]
    found = False
    for i, a in enumerate(cand):
        for b in cand[i + 1:]:
            wa, wb = shape(cs[a], -1, 0.5), shape(cs[b], -1, 0.5)
            lo_a, hi_a = wa[0][0], wa[1][1]
            lo_b, hi_b = wb[0][0], wb[1][1]
            if lo_a < hi_b and lo_b < hi_a:
                found = True
                print(f"  sections {a} and {b}: windows overlap by {min(hi_a, hi_b) - max(lo_a, lo_b)} "
                      f"line points (corners {abs(cs[a] - cs[b])} points apart)")
                for m in (0.3, 0.5):
                    for sa in (+1, -1):
                        for sb in (+1, -1):
                            both = shape(cs[a], sa, m) + shape(cs[b], sb, m)
                            ra = min_radius(both, corner_region(cs[a]), n)
                            rb = min_radius(both, corner_region(cs[b]), n)
                            r0a = min_radius([], corner_region(cs[a]), n)
                            r0b = min_radius([], corner_region(cs[b]), n)
                            print(f"     {m:.1f} m  sec{a} sign {sa:+d}, sec{b} sign {sb:+d}:  "
                                  f"sec{a} {100 * (ra / r0a - 1):+5.1f}%   sec{b} {100 * (rb / r0b - 1):+5.1f}%")
    if not found:
        print("  none")
    else:
        print("  remedy - second section apex-only (no entry lobe), first section full shape:")
        for a, b in [(x, y) for i, x in enumerate(cand) for y in cand[i + 1:]]:
            if not overlaps(shape(cs[a], -1, 0.5), shape(cs[b], -1, 0.5)):
                continue
            ra0 = min_radius([], corner_region(cs[a]), n)
            rb0 = min_radius([], corner_region(cs[b]), n)
            sa = max((+1, -1), key=lambda sg: min_radius(shape(cs[a], sg, 0.5), corner_region(cs[a]), n))
            sb = max((+1, -1), key=lambda sg: min_radius(shape(cs[b], sg, 0.5, entry=False), corner_region(cs[b]), n))
            for m in (0.2, 0.3, 0.5):
                both = shape(cs[a], sa, m) + shape(cs[b], sb, m, entry=False)
                ra = min_radius(both, corner_region(cs[a]), n)
                rb = min_radius(both, corner_region(cs[b]), n)
                print(f"     {m:.1f} m  sec{a} sign {sa:+d} full, sec{b} sign {sb:+d} apex-only:  "
                      f"sec{a} {100 * (ra / ra0 - 1):+5.1f}%   sec{b} {100 * (rb / rb0 - 1):+5.1f}%")

    print("\nNotes")
    print("  * Radius gain sets only the *ceiling*; Micah's section 2 gained +17% radius")
    print("    but only +3% mu, so expect a fraction of sqrt(1+gain) on corner speed.")
    print("  * A DNF at one magnitude says nothing about the corner - try smaller.")
    print("  * Corner speed is not the only constraint: only a live run settles it.")

    if args.write_plan:
        plan = {
            "comment": "Generated by tools/propose_widen.py. Ladders run smallest to "
                       "largest; a group stops at its first failure; passing rungs stack.",
            "margin_s": 0.20,
            "groups": plan_groups,
        }
        with open(args.write_plan, "w") as f:
            json.dump(plan, f, indent=2)
        print(f"\nwrote {args.write_plan}  ({sum(len(g['rungs']) for g in plan_groups)} trials "
              f"in {len(plan_groups)} groups)")


if __name__ == "__main__":
    main()
