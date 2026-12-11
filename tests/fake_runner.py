"""Stand-in for competition_runner.py with a synthetic lap-time model, so the
sweep harness can be tested without CARLA.  Prints the same lines the real
runner/submission print (RACE ..., 'major collision ...', 'Solution finished in').

Model (made up, only to exercise the harness):
  base 319.70 s
  sec-4 line lobe m4 (apex window 2830:2910):  gain 3.0*m4 for m4<=0.3; collision at >=0.5
  sec-4 mu >= 3.17: +0.5 s gain if the sec-4 line is present, else collision; mu >= 3.20 collision
  sec-5 apex-only lobe m5 (2947:3027):         gain 1.5*m5 for m5<=0.3; collision at >=0.5
"""
import hashlib, os, sys, time


def parse_specs(text):
    out = []
    for part in text.split(","):
        b = part.split(":")
        if len(b) == 3:
            out.append((int(b[0]), int(b[1]), float(b[2])))
    return out


def parse_map(text):
    out = {}
    for part in text.split(","):
        if ":" in part:
            k, _, v = part.partition(":")
            out[int(k)] = float(v)
    return out


if "--hang" in sys.argv:
    print("RACE  lap 1   0.05s | total    0.05s")
    sys.stdout.flush()
    time.sleep(60)
    sys.exit(0)

env = {k: v for k, v in os.environ.items() if k.startswith("ROAR_")}
print("ENVDUMP " + repr(sorted(env.items())))
sweep = env.get("ROAR_SWEEP_MODE") == "1"
specs = parse_specs(env.get("ROAR_WIDEN_EXTRA", "")) if sweep else []
mu = parse_map(env.get("ROAR_MU_SECTION", "")) if sweep else {}

m4 = max([abs(v) for a, b, v in specs if (a, b) == (2830, 2910)] or [0.0])
m5 = max([abs(v) for a, b, v in specs if (a, b) == (2947, 3027)] or [0.0])
t = 319.70
crash = False
if m4:
    crash |= m4 >= 0.5
    t -= 3.0 * m4
if m5:
    crash |= m5 >= 0.5
    t -= 1.5 * m5
if mu.get(4, 0) >= 3.17:
    if not m4 or mu[4] >= 3.20:
        crash = True
    else:
        t -= 0.5
t += (int(hashlib.md5(repr(sorted(env.items())).encode()).hexdigest(), 16) % 11 - 5) / 200.0  # +/-0.025

for i in range(3):
    print(f"RACE  lap {i + 1}  {10.0 * i:6.2f}s | total {10.0 * i:7.2f}s | sec 5 |  238.4 km/h ####")
sys.stdout.flush()
if crash:
    print("major collision of tensity 250.3")
    sys.stdout.flush()
    time.sleep(3)
    t += 100
print("end of the loop")
print(f"RACE  FINAL: {t:.2f} s   top speed 257.3 km/h")
print(f"Solution finished in {t:.2f} seconds")
