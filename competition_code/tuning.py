"""Gate for every ROAR_* tuning override.

Micah's tree read ~20 ROAR_* environment variables straight from os.environ, so
a stray variable on the scoring machine could silently change the car's
behaviour (and ROAR_WIDEN *replaces* the shipped racing line when set).

All of those reads now go through env_get().  Unless ROAR_SWEEP_MODE=1 is set,
env_get() ignores the environment completely and returns the baked-in default,
so a competition run is immune to leftover variables.  tools/sweep.py sets
ROAR_SWEEP_MODE=1 for the runs it launches.
"""
import os

SWEEP_MODE = os.environ.get("ROAR_SWEEP_MODE") == "1"

if SWEEP_MODE:
    print("TUNING  *** ROAR_SWEEP_MODE=1: ROAR_* overrides are ACTIVE ***")


def env_get(name, default):
    """os.environ.get(name, default), but only in sweep mode."""
    if SWEEP_MODE:
        return os.environ.get(name, default)
    return default
