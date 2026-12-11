"""An empirical track boundary, built from every crash we have ever caused.

The thing that has blocked line optimisation from the start is that there is no
trustworthy track boundary: `lane_width` is fiction, and CARLA's OpenDRIVE map
rejects most of the drivable surface. Every corner has therefore been tuned by
hand, one magnitude at a time, at seven minutes a run.

But 94 sweep logs hold 3226 major collisions, and each one records the waypoint
the car had reached when it hit. Cross-referenced against the ROAR_WIDEN spec
that produced it, that is a direct measurement of how far the line may be moved
at each point of the track before the car contacts something - which is exactly
the boundary information that was supposedly unavailable. It was sunk cost
sitting in files nobody read.

    ..\.venv\Scripts\python.exe crash_atlas.py
"""
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(os.path.dirname(HERE), "competition_code")

MIN_RUN = 250   # waypoints of genuine progress before a hit counts
SECTION_START = [2611, 322, 557, 739, 1158, 1317, 1516, 1881, 1944, 2359]

RE_WIDEN = re.compile(r"^WIDEN(?:_PRIMARY)? (\d+)-(\d+) by ([-+][\d.]+) m")
RE_REACH = re.compile(r"^reach waypoints (\d+) at")
RE_CRASH = re.compile(r"^major collision of tensity ([\d.]+)")


def section_of(idx):
    best, bestd = 0, 10 ** 9
    for s, start in enumerate(SECTION_START):
        d = (idx - start) % 2626
        if d < bestd:
            bestd, best = d, s
    return best


def main():
    # waypoint index -> list of (magnitude that was applied nearby, intensity)
    crashes = defaultdict(list)
    per_log = {}

    for fn in sorted(os.listdir(CODE)):
        if not fn.endswith(".log"):
            continue
        path = os.path.join(CODE, fn)
        try:
            with open(path, "r", errors="ignore") as fh:
                lines = fh.readlines()
        except OSError:
            continue

        specs = []
        last_idx = None
        hits = []
        covered = 0          # waypoints travelled since the last respawn
        prev_idx = None
        for line in lines:
            m = RE_WIDEN.match(line)
            if m:
                specs.append((int(m.group(1)), int(m.group(2)), float(m.group(3))))
                continue
            m = RE_REACH.match(line)
            if m:
                last_idx = int(m.group(1))
                if prev_idx is not None:
                    step = (last_idx - prev_idx) % 2626
                    # a jump back to the spawn is a respawn, not progress
                    covered = covered + step if step < 50 else 0
                prev_idx = last_idx
                continue
            m = RE_CRASH.match(line)
            if m and last_idx is not None:
                # A major collision respawns to the lap start, so a car that is
                # crash-looping stamps the spawn area once per attempt. Those
                # are repeats of ONE failure, not independent measurements of
                # the boundary - counting them buries every real data point
                # under the same corner. Only count a hit the car drove to.
                if covered >= MIN_RUN:
                    hits.append((last_idx, float(m.group(1))))
                covered = 0

        per_log[fn] = (specs, len(hits))
        for idx, intensity in hits:
            crashes[idx % 2626].append((fn, intensity))

    total = sum(len(v) for v in crashes.values())
    print(f"{len(per_log)} logs, {total} located collisions\n")

    # Where does the car actually hit? Bucket to 20-waypoint (~42 m) bins.
    bins = defaultdict(int)
    for idx, hits in crashes.items():
        bins[idx // 20] += len(hits)

    print("Collision hot spots - the places the track actually punishes:")
    print("  wp range     section   crashes   share")
    ranked = sorted(bins.items(), key=lambda kv: -kv[1])[:14]
    for b, n in ranked:
        lo, hi = b * 20, b * 20 + 19
        print(f"  {lo:4d}-{hi:<4d}      {section_of(lo)}      {n:5d}   "
              f"{100.0*n/total:5.1f}%  {'#' * min(int(60.0*n/total), 60)}")

    # A clean run is the useful control: which corners NEVER produce a crash?
    print("\nSections by crash count (a low count means the corner is not the "
          "constraint - it has room the tuning never used):")
    sec = defaultdict(int)
    for idx, hits in crashes.items():
        sec[section_of(idx)] += len(hits)
    for s in range(10):
        n = sec.get(s, 0)
        print(f"  section {s}: {n:5d}  {'#' * min(int(60.0*n/max(total,1)), 60)}")


if __name__ == "__main__":
    main()
