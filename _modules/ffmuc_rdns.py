"""
Reverse DNS helpers for the FFMUC public prefixes.
"""

import ipaddress


def _fqdn(name):
    name = str(name).strip()
    return name if name.endswith(".") else name + "."


def _zone_for(address, networks):
    matches = [(network, zone) for network, zone in networks if address in network]
    if not matches:
        return None
    return max(matches, key=lambda match: match[0].prefixlen)[1]


def _selected(candidates, custom):
    """address -> PTR target from A/AAAA candidates (lowest priority wins) and custom PTRs (win)."""
    selected = {}
    for candidate in sorted(
        candidates or [],
        key=lambda c: (c.get("priority", 100), _fqdn(c["target"])),
    ):
        try:
            address = ipaddress.ip_address(str(candidate["address"]).split("/")[0])
        except ValueError:
            continue
        selected.setdefault(address, _fqdn(candidate["target"]))

    for target, addresses in (custom or {}).items():
        if isinstance(addresses, str):
            addresses = [addresses]
        for address in addresses:
            selected[ipaddress.ip_address(str(address))] = _fqdn(target)
    return selected


def _generic(generic):
    """
    Yield ``(address, name, zone)`` for every IPv4 host address of the generic prefixes.

    ``generic`` maps a prefix to a domain, or to ``{'domain', 'zone'}`` when the
    domain is a label below the forward zone. IPv6 prefixes are skipped: SLAAC
    /64s cannot be enumerated. Overlapping prefixes: the first (sorted) wins.
    """
    seen = set()
    for prefix, conf in sorted((generic or {}).items()):
        network = ipaddress.ip_network(prefix)
        if network.version != 4:
            continue
        if isinstance(conf, str):
            conf = {"domain": conf}
        domain = str(conf["domain"]).strip().rstrip(".")
        zone = str(conf.get("zone", domain)).strip().rstrip(".")
        if domain != zone and not domain.endswith("." + zone):
            raise ValueError("generic domain %s is not inside zone %s" % (domain, zone))
        for address in network.hosts():
            if address in seen:
                continue
            seen.add(address)
            yield address, "ip-%s.%s." % (str(address).replace(".", "-"), domain), zone


def ptr_records(candidates, zones, custom=None, generic=None):
    """
    Build PTR records for addresses inside the configured reverse zones.

    ``candidates`` is a list of ``{'address', 'target', 'priority'}`` dicts,
    usually derived from A/AAAA records; for duplicate addresses the lowest
    priority wins. ``zones`` maps prefixes to reverse zone names. ``custom``
    maps a PTR target to one or more addresses and overrides candidates.
    ``generic`` (see ``_generic``) names every remaining address of a prefix
    ``ip-a-b-c-d.<domain>``.
    """
    networks = [
        (ipaddress.ip_network(prefix), zone.rstrip("."))
        for prefix, zone in (zones or {}).items()
    ]
    selected = _selected(candidates, custom)
    for address, name, _zone in _generic(generic):
        selected.setdefault(address, name)

    records = []
    for address, target in selected.items():
        zone = _zone_for(address, networks)
        if zone:
            records.append(
                {
                    "address": str(address),
                    "name": address.reverse_pointer + ".",
                    "zone": zone,
                    "target": target,
                }
            )
    return sorted(
        records,
        key=lambda r: (
            ipaddress.ip_address(r["address"]).version,
            ipaddress.ip_address(r["address"]),
        ),
    )


def generic_forward(candidates, generic, custom=None, zones=None):
    """
    A records matching the generic PTRs, so forward and reverse agree.

    Returns ``{'address', 'name', 'zone', 'present'}`` per host address of the
    generic prefixes inside ``zones`` (no A without PTR); ``present`` is False
    where a candidate or custom PTR wins, so a generic A record left from before
    is removed.
    """
    networks = [
        (ipaddress.ip_network(prefix), zone) for prefix, zone in (zones or {}).items()
    ]
    selected = _selected(candidates, custom)
    return [
        {
            "address": str(address),
            "name": name,
            "zone": zone,
            "present": address not in selected,
        }
        for address, name, zone in _generic(generic)
        if _zone_for(address, networks)
    ]
