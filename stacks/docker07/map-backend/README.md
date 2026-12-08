# Map backend (docker07)

Draft, not deployed. Sink for the map data that now exists only on gw04: `yanic` writes the
meshviewer JSON, `unified-respondd` answers for the APs behind the UniFi/Omada/UISP controllers, `web`
(nginx) serves the files. The batman collector stays on the gateway with the NetBox tag `yanic`.

## Data flow

```
batman mesh --multicast--> gw04 yanic (collector) --UDP 11001, Nebula--> yanic (sink) --> /www --> web
pgw01-04 yanic (Parker)  ------------UDP 11001, Nebula--------------------^
controllers --API--> unified-respondd --[::1]:11002 (same netns)-----------^
```

- The collector keeps its outputs off and gets one forwarder, as the pgws have
  (`parker/yanic/yanic.conf.tmpl`): `[[database.connection.respondd]]`, `type = "udp"`,
  `address = "docker07.ov.ffmuc.net:11001"`. Large datagrams need the Nebula rule `udp 11001` plus
  `fragment` from the forwarders to docker07 (as for gw04, `nebula/files/config.yml.jinja`).
- The sink publishes 11001/udp on the Nebula address only. `unified-respondd` shares the sink's network
  namespace and sends to `[::1]:11002`; on gw04 it sends to a link-local address of a bridge.
- `web` is `map-data.ov.ffmuc.net` through Traefik (Nebula only, no login: the JSON is public data).
  The public URLs stay: `gw04.ext.ffmuc.net` proxies to it, later `map.ffmuc.net` can point here directly.

## Files on the host

`/srv/docker/map-backend/{state,www,internal}` (owner 65532) and `unified-respondd.yaml` (0600, owner
65532, from pillar `unified_respondd:instances`, with `interface: lo`, `unicast_address: "::1"`,
`unicast_port: 11002`; example without values: `unified-respondd.yaml.example`). Nothing secret is in Git.

## Cutover

1. Salt: directories, config file, Nebula rule, NetBox name `map-data.ov` (DNS).
2. Deploy the stack; add the second forwarder on gw04's yanic (and the pgws already forward to gw04:
   point `parker_receiver` here later). Compare node counts with gw04 for some days.
3. Readers: `gw04.ext.ffmuc.net` vhost proxies to `map-data.ov.ffmuc.net`.
4. Writer: InfluxDB output off on gw04 and on here in one step (a `[[database.connection.influxdb]]`
   block; its password is not in Git: mount a Salt-rendered config from `/srv/docker/map-backend` instead
   of `./yanic.conf`). Then `parker_receiver` here.
5. unified-respondd: start here, stop `unified-respondd@gw04`.

Rollback of each step: revert the forwarder or proxy line; gw04 keeps its own outputs until step 4.

## Notes

- Images: `yanic` is built from the pinned commit of `freifunkMUC/yanic` (tag `v2.1.1+batmanv5`, the
  source of the deb), `unified-respondd` from PyPI `0.2.0`; both run unprivileged, read-only, no
  capabilities (`NET_RAW` for the latter). No upstream images exist for either.
- yanic and `web` have no useful health check (distroless, no shell); watch the age of `meshviewer.json`.
- `/internal/meshviewer.json` (with owner contacts) is written as on gw04; no reader is known.
