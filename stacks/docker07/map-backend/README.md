# Map backend (docker07)

Sink for the map data that now exists only on gw04: `yanic` writes the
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

Salt state `map-backend` (docker07; apply it before the first deploy) creates `/srv/docker/map-backend/{state,www,internal}`
(owner 65532) and renders `yanic.conf` (`map-backend/files/yanic.conf.jinja`) and `unified-respondd.yaml` (0600, owner 65532).
Pillar `map_backend:unified_respondd` is the whole unified-respondd config (`interface: lo`, `unicast_address: "::1"`,
`unicast_port: 11002`; example without values: `unified-respondd.yaml.example`), `map_backend:influxdb` the InfluxDB
connection used from the cutover on. Nothing secret is in Git.

## Cutover

1. Salt: state `map-backend`, Nebula rule udp 11001 (+ `fragment`) from gw04 and the pgws, NetBox name `map-data.ov` (DNS).
2. Deploy the stack (`deploy = true` in `stacks.toml`, after the state ran). gw04's yanic has a second forwarder to the
   sink (`yanic/yanic.conf.tmpl`) and keeps its outputs. Compare `meshviewer.json` and node counts with gw04 for some days.
3. Readers: the `gw04.ext.ffmuc.net` vhost proxies to `map-data.ov.ffmuc.net`.
4. Writer: InfluxDB output off on gw04 and on here in one change (`influxdb_enabled` in the state, pillar
   `map_backend:influxdb`); `parker_receiver` default of the pgws to the sink.
5. unified-respondd: running here since step 2; remove the instance from gw04's pillar (the state stops the unit).

Rollback of each step: revert the forwarder or proxy line; gw04 keeps its own outputs until step 4.

## Notes

- Images: `yanic` is `ghcr.io/freifunkmuc/yanic:main`, pinned by digest and built by `freifunkMUC/yanic`;
  `unified-respondd` is `ghcr.io/freifunkmuc/unified-respondd:0.2.0`, pinned by digest and built by
  `freifunkMUC/unified_respondd`. Both run unprivileged, read-only, no capabilities (`NET_RAW` for the latter).
- yanic and `web` have no useful health check (distroless, no shell); watch the age of `meshviewer.json`.
- `/internal/meshviewer.json` (with owner contacts) is written as on gw04; no reader is known.
