#!/usr/bin/python3
#
# Self-test of every NVMe drive, one after another (so never both halves of a
# mirror at once). Argument: short or long. Skipped while a RAID check or resync
# runs or waits to be continued. Exits 1 on a failed test, which leaves the unit
# failed; `smartctl -l selftest /dev/nvmeX` shows the drive's log.
#

import json
import pathlib
import subprocess
import sys
import time

# seconds between two polls and until a drive is given up
TIMING = {"short": (15, 900), "long": (60, 3 * 3600)}


def raid_busy(sys_dir, state_dir):
    if any(state_dir.glob("MD_UUID_*")):
        return True
    actions = sys_dir.glob("block/md*/md/sync_action")
    return any(path.read_text().strip() != "idle" for path in actions)


def controllers(sys_dir):
    names = (path.name for path in sys_dir.glob("class/nvme/nvme*"))
    return [f"/dev/{name}" for name in sorted(names, key=lambda n: int(n[4:]))]


def smartctl(*args):
    return subprocess.run(
        ["smartctl", *args], capture_output=True, text=True, timeout=60, check=False
    )


def read_log(device):
    output = smartctl("--json", "--log=selftest", device).stdout
    return json.loads(output)["nvme_self_test_log"]


def test(device, kind, run=read_log, start=smartctl, sleep=time.sleep):
    """Run one self-test; return None if it passed, else what went wrong."""
    interval, limit = TIMING[kind]
    # the controller device: smartctl 7.4 cannot read the log through a namespace
    started = start(f"--test={kind}", device)
    # bits 0-2: command line, open or command failed
    if started.returncode & 7:
        return f"could not start: {started.stdout.strip().splitlines()[-1:]}"
    for _ in range(limit // interval):
        sleep(interval)
        log = run(device)
        if log["current_self_test_operation"]["value"] == 0:
            result = log["table"][0]["self_test_result"]
            return None if result["value"] == 0 else result["string"]
    return f"still running after {limit} s"


def main(argv):
    if len(argv) != 2 or argv[1] not in TIMING:
        print("usage: nvme-selftest short|long", file=sys.stderr)
        return 2
    sys_dir = pathlib.Path("/sys")
    if raid_busy(sys_dir, pathlib.Path("/var/lib/mdcheck")):
        print("RAID check or resync in progress, skipped")
        return 0
    failed = 0
    for device in controllers(sys_dir):
        try:
            problem = test(device, argv[1])
        except (subprocess.TimeoutExpired, ValueError, LookupError) as error:
            problem = f"{type(error).__name__}: {error}"
        print(f"{device}: {argv[1]} self-test {problem or 'passed'}", flush=True)
        failed += problem is not None
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
