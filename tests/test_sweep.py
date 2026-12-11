"""Tests for tools/sweep.py using tests/fake_runner.py (no CARLA needed)."""
import argparse, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sweep as S                                     # noqa: E402

FAKE = f'"{sys.executable}" "{os.path.join(HERE, "fake_runner.py")}"'
fails = 0
def check(name, ok, detail=""):
    global fails
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"\n        {detail}" if not ok and detail else ""))
    fails += (not ok)

def ns(out, **kw):
    d = dict(plan=os.path.join(ROOT, "tools", "sweep_plan.json"), attempts=2, margin=None,
             timeout=30, validate=2, runner=FAKE, cwd=HERE, out=out, poll=0.2,
             fail_fast=True, resume=False, dry_run=False)
    d.update(kw)
    return argparse.Namespace(**d)

# --- parsing -----------------------------------------------------------------
r = S.parse_log("junk\nRACE  FINAL: 319.70 s  top\nSolution finished in 319.65 seconds\n")
check("parse: finished time preferred from runner line", r == {"finished": True, "time": 319.65, "collisions": 0}, r)
r = S.parse_log("major collision of tensity 12\nmajor collision of tensity 99\nSolution finished in 420.1 seconds\n")
check("parse: counts collisions", r["collisions"] == 2 and r["finished"])
r = S.parse_log("Solution failed to finish in time\n")
check("parse: failure message", not r["finished"] and r["time"] is None)
r = S.parse_log("RACE  FINAL: 319.70 s   top speed 257.3 km/h\n")
check("parse: falls back to RACE FINAL", r["time"] == 319.70)

# --- stacking ----------------------------------------------------------------
m = S.merge_env({"ROAR_WIDEN_EXTRA": "a:b:1", "ROAR_X": "1"}, {"ROAR_WIDEN_EXTRA": "c:d:2", "ROAR_X": "2"})
check("merge: list vars append, scalars replace", m == {"ROAR_WIDEN_EXTRA": "a:b:1,c:d:2", "ROAR_X": "2"}, m)

# --- isolation: shell ROAR_* must not leak into a race ------------------------
with tempfile.TemporaryDirectory() as d:
    os.environ["ROAR_MU_SECTION"] = "4:9.9"
    res = S.run_once({}, ns(d), "leak")
    os.environ.pop("ROAR_MU_SECTION")
    log = open(res["log"]).read()
    check("isolation: ambient ROAR_MU_SECTION stripped from the race env",
          "ROAR_MU_SECTION" not in log and "ROAR_SWEEP_MODE" in log, log[:200])
    check("isolation: clean baseline run finishes", res["finished"] and res["collisions"] == 0 and 319.6 < res["time"] < 319.8, res)

# --- timeout -----------------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    res = S.run_once({}, ns(d, runner=FAKE + " --hang", timeout=2), "hang")
    check("timeout: hung race is killed and marked unfinished", res["ended"] == "timeout" and not res["finished"], res)

# --- fail-fast ---------------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    res = S.run_once({"ROAR_WIDEN_EXTRA": "2750:2830:-0.50,2830:2910:+0.50"}, ns(d), "ff")
    check("fail-fast: first collision aborts the race early", res["ended"] == "collision" and res["wall_s"] < 3.0, res)

# --- full sweep end to end -----------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    rc = S.sweep(ns(d))
    out = json.load(open(os.path.join(d, "sweep_result.json")))
    env = out["best_env"]
    check("sweep: exit code 0", rc == 0)
    check("sweep: sec4 line committed at the 0.3 rung (0.2 passes, 0.3 adds more than the margin, 0.5 crashes)",
          "2830:2910:+0.30" in env.get("ROAR_WIDEN_EXTRA", ""), env)
    check("sweep: sec4 grip rung 3.17 stacked on top (then 3.20 crashed)",
          env.get("ROAR_MU_SECTION", "").split(",")[0] == "4:3.17" and "3.20" not in env.get("ROAR_MU_SECTION", ""), env)
    check("sweep: sec5 line stacked as a second window; 0.3 rung is inside noise so 0.2 kept",
          "2947:3027:-0.20" in env.get("ROAR_WIDEN_EXTRA", ""), env)
    check("sweep: sec5 grip (no effect in model) not committed",
          "5:" not in env.get("ROAR_MU_SECTION", ""), env)
    expected = 319.70 - 0.9 - 0.5 - 0.30
    check("sweep: stacked result matches model within noise",
          abs(out["best_worst_in_sweep"] - expected) < 0.06, (out["best_worst_in_sweep"], expected))
    check("sweep: validation ran clean", out["validated"] and out["validated"]["clean"], out["validated"])
    check("sweep: baseline recorded", 319.6 < out["baseline_worst"] < 319.8)

    # resume: second invocation measures nothing new
    n_before = sum(1 for _ in open(os.path.join(d, "results.jsonl")))
    S.sweep(ns(d, resume=True, validate=0))
    n_after = sum(1 for _ in open(os.path.join(d, "results.jsonl")))
    check("resume: cached configs are not re-run", n_after == n_before, (n_before, n_after))

# --- a bad baseline must stop the sweep ----------------------------------------
with tempfile.TemporaryDirectory() as d:
    rc = S.sweep(ns(d, runner=FAKE + " --hang", timeout=1))
    check("baseline that cannot finish aborts with exit code 2", rc == 2, rc)

print("\n" + ("ALL PASSED" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
