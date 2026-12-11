"""Print a JSON snapshot of every tuning constant and the racing line of a
competition_code tree.  Used by test_default_equivalence.py; run in a fresh
process so module-level os.environ reads happen once, exactly as in a race."""
import hashlib, json, os, sys
from unittest import mock

code_dir = os.path.abspath(sys.argv[1])
sys.path.insert(0, code_dir)
os.chdir(code_dir)
sys.modules["roar_py_interface"] = mock.MagicMock()

import numpy as np                      # noqa: E402
import ThrottleController as TC         # noqa: E402
import WaypointLine as WL               # noqa: E402
import submission as SUB                # noqa: E402


def consts(mod):
    out = {}
    for k, v in vars(mod).items():
        bare = k.lstrip("_")
        if bare and bare.upper() == bare and any(c.isalpha() for c in bare):
            if isinstance(v, (int, float, str, bool, list, tuple, dict, set)):
                out[k] = sorted(v) if isinstance(v, set) else v
    return out


line = np.array([l[:2] for l in WL.WaypointLine().line_locations])
snap = {
    "TC": consts(TC), "SUB": consts(SUB), "WL": consts(WL),
    "line_points": len(line),
    "line_sha": hashlib.sha256(np.round(line, 9).tobytes()).hexdigest(),
    "widen_specs": WL._widen_specs(),
}
print("SNAPSHOT:" + json.dumps(snap, sort_keys=True, default=str))
sys.stdout.flush()
os._exit(0)   # skip submission.py's atexit handlers (they write files)
