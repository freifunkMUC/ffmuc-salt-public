#!/usr/bin/env python3
"""Apply the Salt state jitsi.turn to the TURN relays through salt-ssh, one at a time.

Salt state turn-relay-apply on the Salt master's host, nightly systemd timer
ffmuc-turn-apply.timer. The relays run no minion, so the daily highstate of the
minions does not reach them.

A changed config or image restarts coturn, which drops the calls relayed by that
host. So the relays are done in order, and the run stops at the first one that fails
or whose coturn is not active afterwards: the other relay is then left untouched.

Prints per relay the result counts and the IDs of changed or failed states, never
diffs or comments (the config holds the shared secret). With --test nothing is
changed. Exit code 1 on any failure, so the unit shows as failed.
"""

import json
import subprocess
import sys
import time

MASTER = "salt-salt-master-1"
RELAYS = ("turn2.meet.ffmuc.net", "turn1.meet.ffmuc.net")
SERVICE = "coturn-upstream"
SETTLE = 30  # seconds between a restart and the check that coturn stayed up
TIMEOUT = 600


def salt_ssh(relay, *args):
    """Run salt-ssh in the master container; the relay's return value or None."""
    cmd = ["docker", "exec", "-u", "salt", MASTER, "salt-ssh", relay, *args]
    try:
        proc = subprocess.run(
            cmd + ["--out=json"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
        return json.loads(proc.stdout)[relay]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def summarize(result):
    """(ok, restarted, lines) for a state run; lines carry IDs and counts only."""
    if isinstance(result, list):
        # render error: first line only, the snippet below it can hold values
        first = str(result[0]).split("\n")[0].split(' in "')[0][:110] if result else ""
        return False, False, ["render error: " + first]
    if not isinstance(result, dict) or not result:
        return False, False, ["no state result"]
    if not all(isinstance(r, dict) and "_|-" in k for k, r in result.items()):
        return False, False, ["unexpected state result (%d entries)" % len(result)]
    lines = []
    count = {True: 0, None: 0, False: 0}
    restarted = False
    for key, ret in sorted(result.items(), key=lambda kv: kv[1].get("__run_num__", 0)):
        res = ret.get("result")
        res = res if res in (True, None) else False
        count[res] += 1
        mod, state_id = key.split("_|-")[:2]
        changed = bool(ret.get("changes"))
        if mod == "service" and state_id == SERVICE and (changed or res is None):
            restarted = True
        if res is not True or changed:
            word = {True: "changed", None: "pending", False: "FAILED"}[res]
            lines.append("%s %s %s" % (word, mod, state_id[:80]))
    lines.append(
        "states %d, ok %d, pending %d, failed %d"
        % (len(result), count[True], count[None], count[False])
    )
    return count[False] == 0, restarted, lines


def main(argv):
    test = "--test" in argv[1:]
    for relay in RELAYS:
        args = ["state.apply", "jitsi.turn"] + (["test=True"] if test else [])
        ok, restarted, lines = summarize(salt_ssh(relay, *args))
        for line in lines:
            print("%s: %s" % (relay, line))
        if ok and not test:
            if restarted:
                time.sleep(SETTLE)
            ok = salt_ssh(relay, "service.status", SERVICE) is True
            print("%s: %s %s" % (relay, SERVICE, "active" if ok else "NOT active"))
        if not ok:
            print("%s: stopping, the remaining relays are left untouched" % relay)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
