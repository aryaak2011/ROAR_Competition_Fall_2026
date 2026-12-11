"""Run a tuning plan against a live CARLA server and keep only what is proven.

Encodes the discipline from Micah's notes so it is not left to memory:

  * judge every configuration on its WORST of N runs, never its best;
  * any major collision is a failure (a respawn costs a whole lap);
  * a gain smaller than the run-to-run noise is not a gain (--margin);
  * the baseline is re-measured on THIS machine first - times from another
    machine (Derek's 325.6, Micah's 321.25) are not comparable;
  * ladders go from gentlest to most aggressive and stop at the first failure
    ("a failed magnitude says nothing about the corner" - so the rungs are
    small ones, not one big one);
  * rungs that pass are STACKED, so later groups are tested on top of earlier
    wins, and the final stacked config is re-validated from scratch.

Plan format (see sweep_plan.json, produced by propose_widen.py):

  {"margin_s": 0.2,
   "groups": [{"group": "sec4_line",
               "rungs": [{"name": "...", "env": {"ROAR_WIDEN_EXTRA": "..."}}, ...]},
              {"group": "sec4_grip", "requires": "sec4_line", "rungs": [...]}]}

Usage (CARLA 0.9.12 on the Monza map must already be running):

    python tools/sweep.py --dry-run                     # show what would run
    python tools/sweep.py --attempts 2 --timeout 900    # the real thing
    python tools/sweep.py --resume                      # skip configs already measured

Close other applications first: CPU contention from a background game caused
six consecutive DNFs in Micah's testing.  Results go to sweep_out/.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = os.path.join(ROOT, "competition_code")

# Variables whose values are comma-separated lists: stacking appends rather than replaces.
LIST_VARS = {"ROAR_WIDEN", "ROAR_WIDEN_EXTRA", "ROAR_MU_SECTION", "ROAR_STEER_SECTION",
             "ROAR_AVG_SECTION", "ROAR_SHIFT_SECTION", "ROAR_WIDEN_PRIMARY"}

RE_FINISHED = re.compile(r"Solution finished in ([0-9.]+) seconds")
RE_FINAL = re.compile(r"RACE\s+FINAL:\s+([0-9.]+)\s*s")
RE_COLLISION = re.compile(r"major collision")
RE_FAILED = re.compile(r"Solution failed to finish in time")


# ---------------------------------------------------------------- parsing
def parse_log(text):
    """Result of one run from its console output."""
    collisions = len(RE_COLLISION.findall(text))
    m = RE_FINISHED.search(text) or RE_FINAL.search(text)
    return {
        "finished": bool(m) and not RE_FAILED.search(text),
        "time": float(m.group(1)) if m else None,
        "collisions": collisions,
    }


def merge_env(base, extra):
    """Stack `extra` on top of `base`: list-valued variables append, others replace."""
    out = dict(base)
    for k, v in extra.items():
        if k in LIST_VARS and out.get(k):
            out[k] = out[k] + "," + v
        else:
            out[k] = v
    return out


def env_key(env):
    return json.dumps(env, sort_keys=True)


# ---------------------------------------------------------------- running
def run_once(env_overrides, args, tag):
    """One race.  Returns the parsed result plus how it ended."""
    env = dict(os.environ)
    for k in [k for k in env if k.startswith("ROAR_")]:
        del env[k]                       # nothing leaks in from the shell
    env.update(env_overrides)
    env["ROAR_SWEEP_MODE"] = "1"
    os.makedirs(args.out, exist_ok=True)
    log_path = os.path.join(args.out, f"{tag}.log")
    if args.runner:
        cmd = [t.strip('"') for t in shlex.split(args.runner, posix=(os.name != "nt"))]
    else:
        cmd = [sys.executable, "competition_runner.py"]
    t0 = time.time()
    ended = "exit"
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(cmd, cwd=args.cwd, env=env, stdout=log,
                                stderr=subprocess.STDOUT)
        seen = 0
        while proc.poll() is None:
            time.sleep(args.poll)
            if time.time() - t0 > args.timeout:
                ended = "timeout"
                break
            if args.fail_fast:           # first major collision already fails the config
                with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(seen)
                    chunk = f.read()
                    seen = f.tell()
                if RE_COLLISION.search(chunk):
                    ended = "collision"
                    break
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        res = parse_log(f.read())
    if ended != "exit":
        res["finished"] = False
    res["ended"] = ended
    res["wall_s"] = round(time.time() - t0, 1)
    res["log"] = log_path
    return res


def measure(name, env_overrides, args, cache, results_file):
    """N attempts of a config; judged on the worst."""
    key = env_key(env_overrides)
    if args.resume and key in cache:
        print(f"  (cached) {name}")
        return cache[key]
    runs = []
    for a in range(args.attempts):
        tag = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:60] + f"_{len(cache)}_{a}"
        r = run_once(env_overrides, args, tag)
        runs.append(r)
        t = f"{r['time']:.2f}s" if r["time"] else "--"
        print(f"    attempt {a + 1}/{args.attempts}: {t}  collisions={r['collisions']}  "
              f"ended={r['ended']}  ({r['wall_s']:.0f}s wall)")
        if not (r["finished"] and r["collisions"] == 0):
            break                        # one failure is enough; do not burn more runs
    clean = len(runs) == args.attempts and all(r["finished"] and r["collisions"] == 0 for r in runs)
    times = [r["time"] for r in runs if r["time"]]
    out = {"name": name, "env": env_overrides, "clean": clean,
           "worst": max(times) if clean else None,
           "best": min(times) if clean else None, "runs": runs}
    cache[key] = out
    with open(results_file, "a") as f:
        f.write(json.dumps(out) + "\n")
    return out


# ---------------------------------------------------------------- the sweep
def sweep(args):
    with open(args.plan) as f:
        plan = json.load(f)
    margin = args.margin if args.margin is not None else plan.get("margin_s", 0.2)
    groups = plan["groups"]

    if args.dry_run:
        best = {}
        print(f"DRY RUN  baseline x{args.attempts}, margin {margin}s, {len(groups)} groups\n")
        print("  baseline: (shipped config, no overrides)")
        for g in groups:
            req = f"  [requires {g['requires']}]" if g.get("requires") else ""
            print(f"\n  group {g['group']}{req}")
            for r in g["rungs"]:
                print(f"    {r['name']}\n        {merge_env(best, r['env'])}")
        n = 1 + sum(len(g["rungs"]) for g in groups)
        print(f"\n  at most {n} configs x {args.attempts} attempts = {n * args.attempts} races "
              f"(~{n * args.attempts * 7} min at 7 min each; failures cost less - they stop early)")
        return 0

    os.makedirs(args.out, exist_ok=True)
    results_file = os.path.join(args.out, "results.jsonl")
    cache = {}
    if args.resume and os.path.exists(results_file):
        for line in open(results_file):
            line = line.strip()
            if line:
                d = json.loads(line)
                cache[env_key(d["env"])] = d

    print(f"BASELINE (shipped config, {args.attempts} attempts)")
    base = measure("baseline", {}, args, cache, results_file)
    if not base["clean"]:
        print("\nBaseline is not clean - fix the environment (server running? Monza map? "
              "background load?) before sweeping.  Nothing to compare against.")
        return 2
    print(f"  baseline worst {base['worst']:.2f}s  best {base['best']:.2f}s\n")

    best_env, best_worst = {}, base["worst"]
    committed, log = set(), []
    for g in groups:
        if g.get("requires") and g["requires"] not in committed:
            print(f"GROUP {g['group']}: skipped (needs {g['requires']}, which found no gain)")
            continue
        print(f"GROUP {g['group']}")
        g_best = None
        for rung in g["rungs"]:
            env = merge_env(best_env, rung["env"])
            print(f"  {rung['name']}")
            res = measure(rung["name"], env, args, cache, results_file)
            if not res["clean"]:
                print("    -> FAIL, stop this ladder")
                log.append((rung["name"], "fail", None))
                break
            gain = best_worst - res["worst"]
            if gain >= margin:
                print(f"    -> PASS  worst {res['worst']:.2f}s  ({gain:+.2f}s vs current best)")
                g_best, best_worst = (rung, env, res), res["worst"]
                log.append((rung["name"], "pass", res["worst"]))
            else:
                print(f"    -> clean but gain {gain:+.2f}s is inside the {margin}s noise margin")
                log.append((rung["name"], "noise", res["worst"]))
        if g_best:
            best_env = g_best[1]
            committed.add(g["group"])
            print(f"  committed: {g_best[0]['name']}\n")

    final = {"baseline_worst": base["worst"], "best_env": best_env,
             "best_worst_in_sweep": best_worst, "validated": None, "log": log}
    if best_env and args.validate:
        print(f"VALIDATION of the stacked config ({args.validate} fresh attempts)")
        vargs = argparse.Namespace(**{**vars(args), "attempts": args.validate, "resume": False})
        val = measure("VALIDATE stacked", best_env, vargs, {}, results_file)
        final["validated"] = {"clean": val["clean"], "worst": val["worst"], "best": val["best"]}
        if val["clean"]:
            print(f"  clean: worst {val['worst']:.2f}s best {val['best']:.2f}s "
                  f"(baseline worst {base['worst']:.2f}s)")
        else:
            print("  NOT clean - the stack interacts badly; commit the groups one at a time instead.")
    with open(os.path.join(args.out, "sweep_result.json"), "w") as f:
        json.dump(final, f, indent=2)

    print("\n" + "=" * 70)
    if not best_env:
        print("No configuration beat the baseline by more than the noise margin.")
    else:
        print("Winning overrides (bake into the source, then clear the environment):")
        for k, v in best_env.items():
            print(f"  {k} = {v}")
        print("\nBake-in: ROAR_MU_SECTION -> the mu table in ThrottleController.get_target_speed;")
        print("         ROAR_WIDEN_EXTRA -> append to `default` in WaypointLine._widen_specs.")
        print("Then run once with every ROAR_* variable unset and ROAR_SWEEP_MODE unset.")
    print(f"Full log: {results_file}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", default=os.path.join(ROOT, "tools", "sweep_plan.json"))
    ap.add_argument("--attempts", type=int, default=2, help="races per config (judged on the worst)")
    ap.add_argument("--margin", type=float, default=None, help="seconds a config must beat the best by")
    ap.add_argument("--timeout", type=float, default=900, help="wall-clock seconds per race")
    ap.add_argument("--validate", type=int, default=4, help="fresh races of the final stack (0 = skip)")
    ap.add_argument("--runner", default=None,
                    help='command to run one race (default: this python + competition_runner.py)')
    ap.add_argument("--cwd", default=CODE)
    ap.add_argument("--out", default=os.path.join(ROOT, "sweep_out"))
    ap.add_argument("--poll", type=float, default=2.0)
    ap.add_argument("--no-fail-fast", dest="fail_fast", action="store_false",
                    help="let a run continue after its first collision")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    return sweep(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
