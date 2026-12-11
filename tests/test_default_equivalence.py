"""Safety net: the merged tree must reproduce Micah's shipped configuration.

  A. no ROAR_* variables        -> identical to Micah's tree
  B. junk ROAR_* variables set  -> merged ignores them (identical to A);
                                   Micah's tree would have been changed by them
  C. ROAR_SWEEP_MODE=1 + vars   -> merged honours them exactly as Micah's does

Run:  python tests/test_default_equivalence.py <path to Micah's competition_code>
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MERGED = os.path.join(os.path.dirname(HERE), "competition_code")
ORIG = os.path.abspath(sys.argv[1])

JUNK = {
    "ROAR_MU_SCALE": "1.5", "ROAR_MU_SECTION": "2:9.9", "ROAR_BRAKE_K": "1",
    "ROAR_WIDEN": "10:20:5.0", "ROAR_NOSNAP": "1,2,3", "ROAR_LOOKAHEAD": "3",
    "ROAR_LAUNCH_TICKS": "50", "ROAR_S3_BRAKE_SPD": "1", "ROAR_WP2381_SPD": "1",
    "ROAR_AVG_SECTION": "9:30", "ROAR_STEER_SECTION": "2:5",
    "ROAR_WIDEN_PRIMARY": "2521:2557:0.5",
}


def snap(code_dir, env_extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ROAR_")}
    env.update(env_extra)
    r = subprocess.run([sys.executable, os.path.join(HERE, "snapshot.py"), code_dir],
                       env=env, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("SNAPSHOT:"):
            return json.loads(line[len("SNAPSHOT:"):])
    raise SystemExit(f"snapshot failed for {code_dir}:\n{r.stderr[-2000:]}")


def diff(a, b):
    out = []
    for sec in sorted(set(a) | set(b)):
        if isinstance(a.get(sec), dict) and isinstance(b.get(sec), dict):
            for k in sorted(set(a[sec]) | set(b[sec])):
                if a[sec].get(k) != b[sec].get(k):
                    out.append(f"{sec}.{k}: {a[sec].get(k)!r} != {b[sec].get(k)!r}")
        elif a.get(sec) != b.get(sec):
            out.append(f"{sec}: {a.get(sec)!r} != {b.get(sec)!r}")
    return out


fails = 0
def check(name, ok, detail=""):
    global fails
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"\n        {detail}" if detail and not ok else ""))
    fails += (not ok)

orig_clean = snap(ORIG, {})
merged_clean = snap(MERGED, {})
d = diff(orig_clean, merged_clean)
check("A  no env: merged == Micah's shipped config", not d, "\n        ".join(d[:12]))

merged_junk = snap(MERGED, JUNK)
d = diff(merged_clean, merged_junk)
check("B  junk env, no sweep mode: merged ignores every ROAR_* variable", not d, "\n        ".join(d[:12]))

orig_junk = snap(ORIG, JUNK)
check("B' (control) Micah's tree IS changed by the same junk env",
      bool(diff(orig_clean, orig_junk)))

SWEEP = {"ROAR_SWEEP_MODE": "1", "ROAR_MU_SECTION": "4:3.0", "ROAR_NOSNAP": "0",
         "ROAR_LOOKAHEAD": "1.1", "ROAR_WIDEN": "1313:1393:0.5"}
orig_sw = snap(ORIG, {k: v for k, v in SWEEP.items() if k != "ROAR_SWEEP_MODE"})
merged_sw = snap(MERGED, SWEEP)
d = [x for x in diff(orig_sw, merged_sw)]
check("C  sweep mode: merged honours overrides exactly like Micah's", not d, "\n        ".join(d[:12]))

# ROAR_WIDEN_EXTRA is additive to the shipped line (new hook; no Micah equivalent)
extra = snap(MERGED, {"ROAR_SWEEP_MODE": "1", "ROAR_WIDEN_EXTRA": "100:180:0.3"})
n_ship = len(merged_clean["widen_specs"])
check("D  ROAR_WIDEN_EXTRA appends one window to the shipped four corners",
      len(extra["widen_specs"]) == n_ship + 1 and extra["line_sha"] != merged_clean["line_sha"])

# without sweep mode, ROAR_WIDEN_EXTRA must also be ignored
extra_off = snap(MERGED, {"ROAR_WIDEN_EXTRA": "100:180:0.3"})
check("D' ROAR_WIDEN_EXTRA ignored outside sweep mode", extra_off["line_sha"] == merged_clean["line_sha"])

print("\n" + ("ALL PASSED" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
