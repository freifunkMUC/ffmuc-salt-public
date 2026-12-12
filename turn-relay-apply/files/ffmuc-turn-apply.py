#!/usr/bin/env python3
"""Apply the Salt state jitsi.turn to the TURN relays through salt-ssh, one at a time.

Salt state turn-relay-apply on the Salt master's host, nightly systemd timer
ffmuc-turn-apply.timer. The relays run no minion, so the daily highstate of the
minions does not reach them.

A changed config or image restarts coturn, which drops the calls relayed by that
host. So the relays are done in order, and the run stops at the first one that fails
or whose coturn is not active afterwards: the other relay is then left untouched.

Prints per relay the result counts and the IDs of changed or failed states, never
diffs, comments or salt-ssh's stderr (the config holds the shared secret). With
--test nothing is changed.

A real run passes the pillar turn_fw_guard: a changed nftables ruleset is loaded behind
a timer that flushes it again. A second salt-ssh session (proof that SSH still works)
cancels the timer; if it fails, the relay is open again after the timer and the run stops. Exit code 1 on any failure, so the unit shows as failed.
Only one run at a time (lock file); salt-ssh is killed inside the master container
when it takes too long.
"""

import fcntl
import json
import subprocess
import sys
import time

MASTER = "salt-salt-master-1"
RELAYS = ("turn2.meet.ffmuc.net", "turn1.meet.ffmuc.net")
SERVICE = "coturn-upstream"
SETTLE = 30  # seconds between a restart and the check that coturn stayed up
APPLY_TIMEOUT = 900  # state.apply; the first run pulls the image and packages
STATUS_TIMEOUT = 60
LOCK = "/run/ffmuc-turn-apply.lock"
GUARD = 'pillar={"turn_fw_guard": true}'
CANCEL = (
    "cmd.retcode",
    "systemctl stop turn-fw-revert.timer 2>/dev/null; true",
    "python_shell=True",
)


def salt_ssh(relay, timeout, *args):
    """Run salt-ssh in the master container: (value, None) or (None, error label)."""
    cmd = ["docker", "exec", "-u", "salt", MASTER, "timeout", "-k", "10", str(timeout)]
    cmd += ["salt-ssh", relay, *args, "--out=json"]
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout + 30,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "docker exec hung"
    except OSError as exc:
        return None, "docker not runnable (%s)" % type(exc).__name__
    if proc.returncode in (124, 137):
        return None, "salt-ssh timed out after %d s" % timeout
    try:
        return json.loads(proc.stdout)[relay], None
    except (ValueError, KeyError, TypeError):
        return None, "no JSON result (exit code %d)" % proc.returncode


def summarize(result, test=False):
    """(ok, restarted, lines) for a state run; lines carry IDs and counts only."""
    if isinstance(result, list):
        # render error: first line only, the snippet below it can hold values
        first = str(result[0]).split("\n")[0].split(' in "')[0][:110] if result else ""
        return False, False, ["render error: " + first]
    if not isinstance(result, dict) or not result:
        return False, False, ["no state result"]
    if not all(isinstance(r, dict) and "_|-" in k for k, r in result.items()):
        if "retcode" in result:
            return False, False, ["salt-ssh error, retcode %s" % result.get("retcode")]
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
    # outside a dry run a state without a result did not do its job
    ok = count[False] == 0 and (test or count[None] == 0)
    return ok, restarted, lines


def coturn_active(relay):
    value, err = salt_ssh(relay, STATUS_TIMEOUT, "service.status", SERVICE)
    return value is True, err


def cancel_fw_guard(relay):
    """New salt-ssh session after the apply: stops the firewall dead-man timer."""
    value, err = salt_ssh(relay, STATUS_TIMEOUT, *CANCEL)
    return type(value) is int and value == 0, err


def run(test):
    for relay in RELAYS:
        args = ["state.apply", "jitsi.turn"] + (["test=True"] if test else [GUARD])
        value, err = salt_ssh(relay, APPLY_TIMEOUT, *args)
        if err:
            ok, restarted, lines = False, False, [err]
        else:
            ok, restarted, lines = summarize(value, test)
        if not test:
            # also after a failed apply: the ruleset may have been loaded before the failure
            cancelled, cerr = cancel_fw_guard(relay)
            if not cancelled:
                lines.append(
                    "firewall guard NOT cancelled%s, the ruleset is flushed by the timer"
                    % (" (%s)" % cerr if cerr else "")
                )
            ok = ok and cancelled
        for line in lines:
            print("%s: %s" % (relay, line))
        if ok and not test:
            if restarted:
                time.sleep(SETTLE)
            ok, err = coturn_active(relay)
            state = "active" if ok else "NOT active" + (" (%s)" % err if err else "")
            print("%s: %s %s" % (relay, SERVICE, state))
        if not ok:
            print("%s: stopping, the remaining relays are left untouched" % relay)
            return 1
    return 0


def main(argv):
    with open(LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("another run holds %s, not starting" % LOCK)
            return 1
        return run("--test" in argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
