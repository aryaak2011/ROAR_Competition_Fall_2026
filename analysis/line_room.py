"""How much proven room is left beside the racing line, corner by corner?

Corner speed is at the tyre limit, so the only way left to go faster through a
corner is to open its radius - which means using more width.  The blocker has
always been that we have no trustworthy track boundary (lane_width is fiction,
the OpenDRIVE map rejects most drivable points).

This sidesteps that.  Two paths are *known* safe because both were driven clean
for three laps: the shipped racing line (WaypointLine) and advay_ref's recorded
telemetry.  Wherever the reference went wider than we do, that width is proven
- no boundary model required.

    ..\.venv\Scripts\python.exe line_room.py
"""
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CODE = os.path.join(ROOT, "competition_code")

SECTION_START = [2611, 322, 557, 739, 1158, 1317, 1516, 1881, 1944, 2359]
MU = [3.05, 2.97, 3.35, 3.36, 3.14, 2.98, 3.30, 2.85, 2.98, 2.10]
# lap-2 ticks per section from the 320.30 s run, for costing a change
TICKS = [322, 204, 166, 330, 112, 164, 247, 61, 285, 202]


def signed_offsets(pts, centre, heading):
    """Signed lateral offset of each pt from the nearest centreline point."""
    d = np.linalg.norm(pts[:, None, :2] - centre[None, :, :2], axis=2)
    idx = np.argmin(d, axis=1)
    rel = pts[:, :2] - centre[idx, :2]
    h = heading[idx]
    # left-positive: cross(heading, rel)
    off = h[:, 0] * rel[:, 1] - h[:, 1] * rel[:, 0]
    return idx, off


def menger(p1, p2, p3):
    a, b, c = math.dist(p1, p2), math.dist(p2, p3), math.dist(p1, p3)
    if min(a, b, c) < 2:
        return 10000.0
    sp = (a + b + c) / 2
    q = sp * (sp - a) * (sp - b) * (sp - c)
    if q < 2:
        return 10000.0
    return (a * b * c) / (4 * math.sqrt(q))


def main():
    centre = np.load(os.path.join(CODE, "waypoints", "Monza Original Waypoints.npz"))["locations"]
    nc = len(centre)
    heading = np.roll(centre[:, :2], -1, axis=0) - centre[:, :2]
    heading /= np.linalg.norm(heading, axis=1, keepdims=True)

    ours = np.load(os.path.join(HERE, "refLine.npz"))["raw"]          # (5865, 2)
    ours = np.column_stack([ours, np.zeros(len(ours))])

    tel = json.load(open(os.path.join(ROOT, "advay_ref", "competition_code",
                                      "debugData", "debugData.json")))
    ref = np.array([[t["loc"][0], t["loc"][1], 0.0] for t in tel.values()])

    prim = np.load(os.path.join(CODE, "waypoints", "waypointsPrimary.npz"))
    prim = prim[prim.files[0]][35:, :3]

    oi, oo = signed_offsets(ours, centre, heading)
    ri, ro = signed_offsets(ref, centre, heading)

    # centreline index of each section boundary, so corners can be located
    _, = (None,)
    pi, _ = signed_offsets(prim, centre, heading)

    # radius and step length along the primary waypoints, for locating and
    # costing each corner
    np_ = len(prim)
    step_len = np.linalg.norm(np.diff(prim[:, :2], axis=0, append=prim[:1, :2]), axis=1)
    rad = np.empty(np_)
    for i in range(np_):
        rad[i] = menger(prim[(i - 12) % np_, :2], prim[i, :2], prim[(i + 12) % np_, :2])

    def radius_at(i):
        return rad[i]

    print("Signed lateral offset from centreline, left-positive (metres),")
    print("as right/left extremes over a 50-point window around each corner.")
    print("'room' is how much further out the REFERENCE reached ON THE SAME SIDE")
    print("- surface the car has already been driven over, so no track-boundary")
    print("model is needed. It proves the tarmac exists, not that our (higher)")
    print("corner speed survives it.\n")
    print(" sec  corner idx   R(m)  v_now     ours R/L    ref R/L   room  c.ticks  gain")
    print(" " + "-" * 78)

    total_gain = 0.0
    for k in range(10):
        start, nxt = SECTION_START[k], SECTION_START[(k + 1) % 10]
        idxs = []
        i = start
        while True:
            idxs.append(i)
            i = (i + 1) % len(prim)
            if i == nxt:
                break

        # tightest point of this section, on our own line
        best_r, best_i = 1e9, idxs[0]
        for i in idxs:
            c = pi[i]
            sel = np.where((oi >= c - 6) & (oi <= c + 6))[0]
            if len(sel) < 3:
                continue
            r = menger(ours[sel[0], :2], ours[sel[len(sel) // 2], :2], ours[sel[-1], :2])
            if r < best_r:
                best_r, best_i = r, i
        cc = pi[best_i]

        # window of +/- 25 centreline points around the corner
        win = [(cc + j) % nc for j in range(-25, 26)]
        wset = set(win)
        om = np.array([oo[n] for n in range(len(oo)) if oi[n] in wset])
        rm = np.array([ro[n] for n in range(len(ro)) if ri[n] in wset])
        if len(om) == 0 or len(rm) == 0:
            continue

        # Compare per side - a path reaching 3 m left and one reaching 3 m
        # right share no width at all, so a single max(|offset|) would invent
        # room that is not there.
        room_l = rm.max() - om.max()          # extra width proven to the left
        room_r = om.min() - rm.min()          # extra width proven to the right
        room = max(room_l, room_r)

        v_now = math.sqrt(MU[k] * 9.81 * best_r) * 3.6

        # Opening a corner: entry and exit move out, the apex moves in, which
        # REDUCES the sagitta of the driven arc against its chord. For a
        # circular arc of radius R subtending 90 deg, half-chord L = R.sin45
        # and sagitta h = R(1-cos45); take h down by `room` at fixed L and
        # R' = (L^2 + h'^2) / (2h').  Corner speed goes as sqrt(R).
        #
        # Only the corner itself gets faster, not the whole section, so cost it
        # over the arc where radius is within 3x of the minimum.
        arc = sum(step_len[i] for i in idxs
                  if radius_at(i) < 3 * best_r)
        corner_ticks = (arc / (v_now / 3.6)) / 0.05 if v_now > 0 else 0.0

        gain = 0.0
        if room > 0.05:
            L = best_r * math.sin(math.radians(45))
            h = best_r * (1 - math.cos(math.radians(45)))
            h2 = max(h - room, 0.5)
            r2 = (L ** 2 + h2 ** 2) / (2 * h2)
            gain = max(corner_ticks * (1 - math.sqrt(best_r / r2)), 0.0)
        total_gain += gain
        print(f" {k:2d}   {best_i:5d}      {best_r:6.0f} {v_now:6.1f}"
              f"  {om.min():5.2f}/{om.max():5.2f} {rm.min():5.2f}/{rm.max():5.2f}"
              f" {room:6.2f}  {corner_ticks:5.0f}   {gain:6.1f}")

    print(" " + "-" * 72)
    print(f" a flying lap is 2093 ticks; sub-320 needs 3/lap, 319.x needs 9/lap")
    print(f" total if every 'room' figure were usable: {total_gain:.1f} ticks/lap")


if __name__ == "__main__":
    main()
