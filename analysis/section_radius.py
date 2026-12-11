"""Where is each section's *binding* corner?

The grip table in ThrottleController is per-section, so a single tight corner
sets the ceiling for a whole section: sections 2 and 6 DNF at +6 % grip even
though most of their length is fast.  This prints the radius profile along each
section so a section can be split - keep the low grip only where the tight
corner is, and raise it everywhere else.

Radius is the Menger radius over a +/-30 m window, which is what the
controller's mid-range probe (`intended_target_distance` 30/60) sees.

    ..\.venv\Scripts\python.exe section_radius.py
"""
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = os.path.join(ROOT, "competition_code")

SECTION_START = [2611, 322, 557, 739, 1158, 1317, 1516, 1881, 1944, 2359]
MU = [3.05, 2.97, 3.35, 3.36, 3.14, 2.98, 3.30, 2.85, 2.98, 2.10]


def menger(p1, p2, p3):
    a = math.dist(p1, p2)
    b = math.dist(p2, p3)
    c = math.dist(p1, p3)
    if min(a, b, c) < 2:
        return 10000.0
    sp = (a + b + c) / 2
    area_sq = sp * (sp - a) * (sp - b) * (sp - c)
    if area_sq < 2:
        return 10000.0
    return (a * b * c) / (4 * math.sqrt(area_sq))


def main():
    data = np.load(os.path.join(CODE, "waypoints", "waypointsPrimary.npz"))
    pts = data[data.files[0]][35:, :2]
    n = len(pts)

    # cumulative arc length, so the +/-30 m window is in metres not indices
    step = np.linalg.norm(np.diff(pts, axis=0, append=pts[:1]), axis=1)
    s = np.concatenate([[0.0], np.cumsum(step)[:-1]])
    total = s[-1] + step[-1]

    def idx_at(i, ahead):
        """index roughly `ahead` metres along the path from i (signed)."""
        target = s[i] + ahead
        j = i
        d = 0.0
        sgn = 1 if ahead >= 0 else -1
        while d < abs(ahead):
            d += step[j % n] if sgn > 0 else step[(j - 1) % n]
            j += sgn
        return j % n

    radius = np.empty(n)
    for i in range(n):
        radius[i] = menger(pts[idx_at(i, -30)], pts[i], pts[idx_at(i, 30)])

    print(f"{n} waypoints, {total:.0f} m lap\n")
    order = sorted(range(10), key=lambda k: SECTION_START[k])
    print("sec  idx range      len(m)   mu    radius: min   p25    med   corner idx")
    for k in range(10):
        start = SECTION_START[k]
        nxt = SECTION_START[(k + 1) % 10]
        idxs = []
        i = start
        while True:
            idxs.append(i)
            i = (i + 1) % n
            if i == nxt:
                break
        r = radius[idxs]
        length = sum(step[i] for i in idxs)
        tight = idxs[int(np.argmin(r))]
        print(f"{k:2d}   {start:4d}-{nxt:<4d}  {length:7.1f}  {MU[k]:.2f}   "
              f"{r.min():6.0f} {np.percentile(r, 25):6.0f} {np.median(r):6.0f}"
              f"   {tight}")

    # Detail for the two sections that reject any extra grip.
    for k in (2, 6, 1, 4):
        start, nxt = SECTION_START[k], SECTION_START[(k + 1) % 10]
        idxs = []
        i = start
        while True:
            idxs.append(i)
            i = (i + 1) % n
            if i == nxt:
                break
        print(f"\n--- section {k} radius profile (mu {MU[k]:.2f}) ---")
        # bucket into ~20 m chunks for readability
        run = 0.0
        chunk = []
        for i in idxs:
            chunk.append(i)
            run += step[i]
            if run >= 25:
                r = radius[chunk]
                v_kmh = math.sqrt(MU[k] * 9.81 * min(r.min(), 10000)) * 3.6
                bar = "#" * int(min(v_kmh, 300) / 8)
                print(f"  idx {chunk[0]:4d}  rmin {r.min():6.0f}  "
                      f"v_target {min(v_kmh, 300):6.1f}  {bar}")
                run = 0.0
                chunk = []


if __name__ == "__main__":
    main()
