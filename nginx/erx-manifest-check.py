#!/usr/bin/env python3
"""Check a stage 1 manifest (gluon-v2023.2.x_erx/<branch>/sysupgrade/<branch>.manifest).

Nginx cannot see the model before the manifest, so every node sent to that directory gets this manifest.
It must hold the ER-X lines (old image names, the stage 1 build) and nothing else; other models then see no
update. With --regular the ER-X lines must differ from the regular manifest.
Run: erx-manifest-check.py [--regular <regular.manifest>] <stage1.manifest>
"""

import argparse
import sys

ERX = ("ubiquiti-edgerouter-x", "ubiquiti-edgerouter-x-sfp")  # required
ALIASES = ("ubnt-erx", "ubnt-erx-sfp")  # allowed


def lines(path):
    """model -> remaining fields of the signed part: version sha256 size file (legacy: without size).

    Raises ValueError for a second line of the same model or a missing "---" separator.
    """
    out = {}
    with open(path) as f:
        for line in f:
            if line.startswith("---"):
                return out
            parts = line.split()
            if len(parts) in (4, 5):
                if parts[0] in out:
                    raise ValueError("%s: more than one line in %s" % (parts[0], path))
                out[parts[0]] = tuple(parts[1:])
    raise ValueError("%s: no --- separator" % path)


def check(stage1, regular=None):
    problems = [
        "%s: not an ER-X model" % m for m in sorted(stage1) if m not in ERX + ALIASES
    ]
    for model in ERX:
        if model not in stage1:
            problems.append("%s: stage 1 line missing" % model)
        elif regular is not None and stage1[model] == regular.get(model):
            problems.append(
                "%s: same line as the regular manifest, not the stage 1 build" % model
            )
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--regular", help="manifest of gluon-v2025.1.x_v2023.1.x")
    ap.add_argument("stage1")
    args = ap.parse_args()
    try:
        problems = check(
            lines(args.stage1), lines(args.regular) if args.regular else None
        )
    except (OSError, ValueError) as e:
        problems = [str(e)]
    for problem in problems:
        print(problem)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
