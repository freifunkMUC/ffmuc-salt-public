#!/usr/bin/env python3
"""All DNS zones at Gcore (rrsets with filters and meta) and Cloudflare (zone files) as one JSON on stdout.

Any error or an empty answer exits non-zero without output, so rustic keeps the last good dump.
Tokens: GCORE_API_TOKEN and CLOUDFLARE_API_TOKEN in the env file. Only GET requests are made.
"""

import json
import os
import sys
import urllib.request

ENV_FILE = os.environ.get("ENV_FILE", "/etc/ffmuc-dns-export.env")
GCORE = "https://api.gcore.com/dns/v2"
CLOUDFLARE = "https://api.cloudflare.com/client/v4"


def tokens():
    with open(ENV_FILE, encoding="utf-8") as f:
        return dict(line.rstrip("\n").split("=", 1) for line in f if "=" in line)


def get(url, authorization):
    request = urllib.request.Request(
        url, headers={"Authorization": authorization, "User-Agent": "dns-export"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def gcore(token):
    auth = f"APIKey {token}"
    listing = json.loads(get(f"{GCORE}/zones?limit=1000", auth))
    names = [z["name"] for z in listing.get("zones", [])]
    if not names or listing.get("total_amount", len(names)) != len(names):
        raise RuntimeError("gcore: zone list empty or incomplete")
    zones = {}
    for name in names:
        zone = json.loads(get(f"{GCORE}/zones/{name}", auth))
        answer = json.loads(
            get(f"{GCORE}/zones/{name}/rrsets?all=true&limit=1000", auth)
        )
        rrsets = answer.get("rrsets", [])
        if not rrsets or len(rrsets) != answer.get("total_amount"):
            raise RuntimeError(f"gcore: {name}: rrsets empty or incomplete")
        zones[name] = {"zone": zone, "rrsets": rrsets}
    return zones


def cloudflare(token):
    auth = f"Bearer {token}"
    found, page, pages = [], 1, 1
    while page <= pages:
        answer = json.loads(get(f"{CLOUDFLARE}/zones?per_page=50&page={page}", auth))
        found += answer["result"]
        pages = answer["result_info"]["total_pages"]
        page += 1
    if not found:
        raise RuntimeError("cloudflare: no zones")
    zones = {}
    for zone in found:
        text = get(f"{CLOUDFLARE}/zones/{zone['id']}/dns_records/export", auth)
        if "SOA" not in text:
            raise RuntimeError(f"cloudflare: {zone['name']}: export without SOA")
        zones[zone["name"]] = {"status": zone["status"], "zonefile": text}
    return zones


def main():
    try:
        env = tokens()
        result = {
            "gcore": gcore(env["GCORE_API_TOKEN"]),
            "cloudflare": cloudflare(env["CLOUDFLARE_API_TOKEN"]),
        }
    except Exception as err:  # every failure means: no dump
        print(f"dns-export: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    json.dump(result, sys.stdout, indent=1, sort_keys=True)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
