#!/usr/bin/env python3
"""Count, and for HedgeDoc delete, empty and junk notes of the two open pad services.

ffmuc-pad-cleanup.py [--delete]

Without --delete nothing is changed. Patterns are in /etc/ffmuc-pad-cleanup.json (root only, kept on the host).
Prints counts, never contents. Ids that a person should look at go to /var/lib/ffmuc-pad-cleanup/review.json (0600).
"""

import collections
import json
import os
import re
import subprocess
import sys
import time

CONFIG = "/etc/ffmuc-pad-cleanup.json"
STATE = "/var/lib/ffmuc-pad-cleanup"
MAX_DELETE = 500
MAX_TEXT = 300000
UNESCAPE = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\"}
URL = re.compile(r"https?://([^/\s)\"'<>\]:]+)", re.I)


def query(container, sql):
    """Yield the rows of SQL, run with the service's own account inside its database container."""
    shell = (
        "MYSQL_PWD=$MYSQL_PASSWORD exec mariadb --batch --skip-column-names --quick "
    )
    shell += "--default-character-set=utf8mb4 -u$MYSQL_USER $MYSQL_DATABASE"
    with subprocess.Popen(
        ["docker", "exec", "-i", container, "sh", "-c", shell],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as run:
        run.stdin.write(b"SET time_zone = '+00:00'; " + sql.encode())
        run.stdin.close()
        for line in run.stdout:
            yield line.rstrip(b"\n").decode("utf-8", "replace")
    if run.returncode:
        raise RuntimeError(f"{container}: query failed ({run.returncode})")


def unescape(text):
    """Undo the escaping of mariadb --batch."""
    return re.sub(r"\\(.)", lambda m: UNESCAPE.get(m[1], m[1]), text)


def classify(text, rules, age, typed, revisions):
    """Name of the class a note belongs to; age and typed (first to last change) in seconds."""
    if text is None or len(text) > MAX_TEXT:
        return "keep"
    body = text
    for line in rules["welcome"]:
        body = re.sub(line, "", body)
    if rules["review"].search(body):
        return "review"
    if not body.strip():
        return "empty" if revisions <= 1 and age > 30 * 86400 else "keep"
    plain = re.sub(r"https?://\S+", " ", body)
    if rules["keep"].search(plain):
        return "keep"
    hosts = {h.lower() for h in URL.findall(body)}
    links = len(URL.findall(body))
    if not links or typed > 3600 or age < 86400:
        return "keep"
    if sum(bool(rules["padhost"].match(h)) for h in hosts) >= 5:
        return "linkfarm"
    if rules["spam"].search(body):
        return "spam"
    if links >= 10 and len(plain.split()) < links * 15:
        return "linklist"
    return "advert?" if age < 7 * 86400 else "keep"


def hedgedoc(rules, now):
    """Classes of the anonymous, freely editable notes."""
    rows = query(
        "hedgedoc-db-1",
        "SELECT n.id, UNIX_TIMESTAMP(n.createdAt), UNIX_TIMESTAMP(COALESCE(n.lastchangeAt, n.createdAt)), "
        "(SELECT COUNT(*) FROM Revisions r WHERE r.noteId = n.id), COALESCE(n.content, '') FROM Notes n "
        "WHERE n.ownerId IS NULL AND n.alias IS NULL AND n.permission = 'freely';",
    )
    found = collections.defaultdict(list)
    for row in rows:
        note, created, changed, revisions, text = row.split("\t", 4)
        created, changed = float(created), float(changed)
        found[
            classify(
                unescape(text), rules, now - changed, changed - created, int(revisions)
            )
        ].append((note, changed))
    return found


def etherpad(rules, now):
    """Classes of the pads; a pad row has no time, its head revision has."""
    pads = {}
    unread = []
    for row in query(
        "etherpad-mariadb-1",
        "SELECT SUBSTRING(`key`, 5), value FROM store WHERE `key` LIKE 'pad:%' AND `key` NOT LIKE 'pad:%:revs:%' "
        "AND `key` NOT LIKE 'pad:%:chat:%' AND `key` NOT LIKE 'pad:%:deletionToken';",
    ):
        name, _, value = row.partition("\t")
        try:
            pad = json.loads(unescape(value))
            text = pad["atext"]["text"]
            pads[unescape(name)] = (
                text if len(text) <= MAX_TEXT else None,
                pad["head"],
            )
        except (ValueError, KeyError, TypeError):
            unread.append((unescape(name), now))
    wanted = {}
    for name, (_, head) in pads.items():
        for rev in (0, head):
            wanted[f"pad:{name}:revs:{rev}".encode().hex().upper()] = (name, rev == 0)
    times = collections.defaultdict(list)
    keys = list(wanted)
    for start in range(0, len(keys), 2000):
        part = ",".join(f"X'{k}'" for k in keys[start : start + 2000])
        for row in query(
            "etherpad-mariadb-1",
            f"SELECT HEX(`key`), REGEXP_SUBSTR(value, '\"timestamp\":[0-9]+') FROM store WHERE `key` IN ({part});",
        ):
            key, _, stamp = row.partition("\t")
            digits = re.search(r"\d+", stamp)
            if digits and key in wanted:
                times[wanted[key][0]].append(int(digits[0]) / 1000)
    found = collections.defaultdict(list)
    for name, (text, head) in pads.items():
        seen = times.get(name, [now])
        kind = (
            "keep"
            if rules["keep"].search(name)
            else classify(text, rules, now - max(seen), max(seen) - min(seen), head)
        )
        found[kind].append((name, max(seen)))
    if unread:
        found["unread"] = unread
    return found


def delete_notes(notes):
    """Delete HedgeDoc notes that have not changed since they were read."""
    done = 0
    for note, changed in notes[:MAX_DELETE]:
        if not re.fullmatch(r"[0-9a-f-]{36}", note):
            continue
        same = (
            f"n.id = '{note}' AND n.ownerId IS NULL AND n.alias IS NULL AND n.permission = 'freely' "
            f"AND UNIX_TIMESTAMP(COALESCE(n.lastchangeAt, n.createdAt)) <= {changed}"
        )
        rows = query(
            "hedgedoc-db-1",
            f"START TRANSACTION; DELETE r FROM Revisions r JOIN Notes n ON n.id = r.noteId WHERE {same}; "
            f"DELETE n FROM Notes n WHERE {same}; SELECT ROW_COUNT(); COMMIT;",
        )
        done += int(list(rows)[-1])
    return done


def main():
    """Entry point."""
    with open(CONFIG, encoding="utf-8") as handle:
        raw = json.load(handle)
    rules = {
        k: re.compile(raw[k], re.I | re.S)
        for k in ("review", "keep", "padhost", "spam")
    }
    rules["welcome"] = raw["welcome"]
    now = time.time()
    review = {}
    failed = False
    for service, scan in (("hedgedoc", hedgedoc), ("etherpad", etherpad)):
        try:
            found = scan(rules, now)
        except RuntimeError as error:
            print(error, file=sys.stderr)
            failed = True
            continue
        line = {"service": service, **{k: len(v) for k, v in sorted(found.items())}}
        review[service] = [name for name, _ in found["review"]]
        if "--delete" in sys.argv[1:] and service == "hedgedoc":
            line["deleted"] = delete_notes(
                found["empty"] + found["linkfarm"] + found["spam"]
            )
        print(json.dumps(line), flush=True)
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    with open(
        os.open(f"{STATE}/review.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
        "w",
        encoding="utf-8",
    ) as handle:
        json.dump(review, handle)
    sys.exit(failed)


if __name__ == "__main__":
    main()
