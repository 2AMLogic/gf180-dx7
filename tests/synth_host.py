"""Shared heavy-host probe for the H07 / H08 stale-evidence checks.

The suites use it to decide whether stale synthesis evidence is a FAIL (the
host that can regenerate it answers) or a guarded NOT_RUN skip.
"""
import subprocess

REMOTE_ALIAS = "repo-remote-gf180-dx7"


def remote_reachable():
    """True when the heavy-execution host answers ssh (2 s budget)."""
    try:
        proc = subprocess.run(["ssh", "-o", "ConnectTimeout=2",
                               "-o", "BatchMode=yes", REMOTE_ALIAS,
                               "true"], capture_output=True, timeout=10)
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
