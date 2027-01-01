# icinga2 Salt formula

Icinga 2 master (`icinga-vie01`, NetBox tag `icinga2_server`) and agents. Notifications go to Mattermost
(`mattermost-notifications.py`, user `mattermost` in `users.conf.tmpl`).

## Which hosts Icinga knows

The master renders one file per host into `/etc/icinga2/zones.d/master/ffmuc-conf.d/hosts/generated/` (the
directory is cleaned, so a host that drops out disappears from Icinga):

| Source | Template | Checks |
|---|---|---|
| Minions with the NetBox tag `icinga2_client` (Salt mine `minion_tags`) | `host.conf.jinja` | Agent: everything in `services/`, run on the host (`command_endpoint`) |
| Minions with the NetBox tag `icinga2_agentless` | `host_agentless.conf.jinja` | From the master: hostalive, ping4, ssh |
| `static_hosts.yaml` (no minion, or the minion does not answer) | `host_agentless.conf.jinja` | From the master: hostalive, ping4, ssh |
| `static_hosts.yaml` with `role: turn` (turn1, turn2) | `services/turn.conf` | From the master: 3478/tcp, TLS on 443 with certificate expiry |
| `FfmucWebChecks` in `services/web.conf`, `services/infra.conf`, `services/mail.conf` | public vhosts, NetBox/Komodo UIs, LDAPS, Salt master ports, mail01 | From the master: `https-<name>` (answer) and `cert-<name>` (14/7 days) |
| every agent | `services/certificates.conf` | On the host: days left on the certificate served on 5665 (`host-certificate`, 21/10 days) and on the CA files (`ca-certificates`, 365/180 days) |

- The agent needs the `icinga2` state, which `top.sls` only assigns to `*.in.ffmuc.net`, a host certificate from the
  state `certs`, and a route to the master's overlay address `icinga-vie01.ov.ffmuc.net` (nebula `nebula-nodes`).
  Hosts without that (the Jitsi hosts in `nebula-meet`) get `icinga2_agentless` until they are switched (below).
- Agentless hosts have `vars.agentless = true`; every rule that runs a check on the agent has
  `ignore where host.vars.agentless`. Add that line to new rules with `command_endpoint`.
- `static_hosts.yaml` may set `tags` and `zpool_by_ssh: true`: the master then runs `check_zpool` over SSH
  (`ffmuc_zpool_ssh`, key `/etc/icinga2/ssh/zpool` and `known_hosts` next to it, both outside Salt). On the host the
  key is restricted in `authorized_keys` to that one plugin, so no agent, certificate or extra port is needed.
- A host in `static_hosts.yaml` is skipped once a minion of the same name has one of the two tags.
- A minion only appears after it has answered the mine (`salt-run manage.down` lists those that do not).

## Second master

`icinga-muc01` is a second master in the zone `master` (high availability): both check half of the hosts each, one
takes all if the other is gone. `icinga-vie01` stays the only one that writes `zones.d`.

- NetBox config context `icinga2.second_master: true` per host (agents first, `icinga-vie01` last); Jitsi hosts also
  `icinga2.second_master_address`. Without it the rendered config is unchanged.
- A host with the tag `icinga2_server` that is not `icinga-vie01` is the second master: no `zones.d`.
- `icinga2.site_parents: true` on `icinga-vie01`: parent hosts `site-*` from `sites.yaml`, one notification per site.
- Separated masters both notify. Before switching `icinga2.second_master` off again, restore
  `/etc/icinga2/conf.d/hosts.conf` from `hosts.conf.single-master`.

## Icinga Web

`https://icinga.ov.ffmuc.net` (Nebula only) is Icinga Web 2 with Icinga DB, a Komodo stack on docker07
(`stacks/docker07/icingaweb`). The master only gets the feature `icingadb` (it writes to the Redis on docker07,
6380/tcp, Nebula rule for `icinga-vie01` only) and the ApiUser `icingaweb` for commands (acknowledge, downtime,
reschedule, comments; no restart). Both are rendered when the pillar keys `icinga2:icingadb:redis_password` and
`icinga2:icingaweb:api_password` are set on the master; without them the feature and the user are removed again.

- Before the first deploy create `/srv/docker/icingaweb/db` (owner 999) and `web`, `dashboards`, `navigation`, `preferences` (owner 33) on docker07.
- An Icinga DB update with a schema change: stop `icingadb`, run the release's `schema/pgsql/upgrades/<version>.sql` as role `icingadb`, start it (the image only imports into an empty database). A PostgreSQL major needs a dump and a restore into a new data directory.
- A command the UI offers but the ApiUser may not run answers 404: add the action to `icingaweb-apiuser.conf.tmpl`.

## Jitsi hosts (`*.meet.ffmuc.net`) as agents

The Jitsi hosts are only in `nebula-meet`. They get the `icinga2` and `certs` states from `top.sls`; `icinga2` renders
nothing until the host has the NetBox tag `icinga2_client`.

- **Direction:** the agent connects to the master (as everywhere else, the master cannot reach the agents).
  The master's Endpoint for a `*.meet.ffmuc.net` host has no `host`, the agent's API listener binds to `127.0.0.1`
  (no host firewall on these hosts), the agent's Endpoint for the master points to the NetBox config context
  `icinga2.master_address` (the `nebula-meet` address of `icinga-vie01`, default is the `nebula-nodes` name).
  Only `icinga-vie01` allows 5665/tcp in `nebula-meet`, and only from the groups `jvb`, `jicofo`, `jibri`, `jigasi`.
- **Host check:** the master pings the public address (mine `minion_external_ip`), as for agentless hosts.
- **Certificate:** the cfssl CA is not reachable from `nebula-meet`. Issue it once per host (CN = minion id, same
  request as `cfssl_certs.request_cert`) and write `/etc/ssl/certs/<id>.cert.pem` (0644 root) and
  `/etc/ssl/private/<id>.key.pem` (0440 root:ssl-cert) before the first `icinga2` run. The `certs` state then skips
  the CA while the certificate is valid for more than 30 days; renewal needs a new manual issue.
  Copy `/etc/ssl/dhparam.pem` from a host that has it before the first `certs` run (otherwise `openssl dhparam 4096`
  runs on the bridge).
- **Switch per host:** set the NetBox tag `icinga2_client` instead of `icinga2_agentless`, refresh the mine
  (`salt <id> mine.update`, on the master `salt icinga-vie01.in.ffmuc.net mine.update`), then
  `state.apply icinga2` on the host and on `icinga-vie01.in.ffmuc.net`. Order: `call01`, then one host at a time;
  `jvb16` and `jvb18` stay agentless while they are in maintenance.

## BGP and WireGuard

- `bgp_sessions` (`plugins/check_bird_bgp_sessions`): CRITICAL when a BGP protocol in bird is not Established,
  hard after about 10 minutes. Every role with BGP sessions: `webserver-external`, `nextgen-gateway`,
  `freifunk-transit`, `parker-gateway`, `guardian`, `roadwarrior` and the three Jitsi roles.
- `wireguard_handshakes` (`plugins/check_wireguard_handshakes`): CRITICAL when a peer had no handshake for 600 s,
  including peers that never had one. Role `freifunk-transit` only; the gateways' peers are wgkex nodes.
- `dns-recursor-canary` (`plugins/check_dns_recursor_canary`): asks every recursor backend of the local dnsdist (port 1653 `newServer` lines of `/etc/dnsdist/dnsdist.conf`) for five canary names (`--name`, `--backend` override). CRITICAL when a backend gives SERVFAIL/timeout where another answers (chashed sends one name to one backend), WARNING when a name fails on all backends. At most 40 first-try queries, 2 s timeout. Runs through sudo (the conf is root only; sudoers allows no arguments). Hosts tagged `dnsdist` and `recursor`.
- `opennic` (`plugins/check_opennic`): the validating resolver `pdns-recursor@opennic` (127.0.0.1:1655). CRITICAL
  when it does not answer, no signed OpenNIC name validates or the root no longer publishes the trust anchor of
  `/etc/powerdns/recursor-opennic.yml`; WARNING when OpenNIC is unreachable or publishes a further key: add its DS
  (digest type 2) to `pdns-recursor/recursor-opennic.yml`, remove the old one once it is gone. Hosts tagged `dnsdist`
  and `recursor`.
- `dnssec` (`plugins/check_dnssec`, master only): asks validating resolvers for every signed zone. CRITICAL when a
  resolver rejects a zone (SERVFAIL, but an answer with checking disabled), WARNING when none confirms it. Add a zone to
  `dnssec_zones` in `services/dns.conf` once its DS is set, and remove it before the DS is taken away.
- `firmware-trust` (`plugins/check_firmware_trust`, master only): compares the signers, the number of signatures, the
  update servers and the default branch in the firmware repository (release branches and newest releases, with domain
  and make files) with the wanted state in `services/firmware.conf`. CRITICAL on any difference, on a `site.conf` that is
  more than plain tables and on a repository that is gone or replaced. For a wanted change confirm it with the other
  signers first, then update the state. It checks settings, not code: a patch can still do anything.
- `parker-dns64` (`plugins/check_parker_dns64`): CRITICAL when the dummy interface `dns64` has no global IPv6
  address, or when the recursor on that address gives no `64:ff9b::/96` AAAA answer for `ipv4only.arpa`.
  Role `parker-gateway`.
- Parker gateways (`services/parker.conf`, role `parker-gateway`): `bgp_sessions` (as above), `gateway-ospf` (`check_gateway_ospf`, bird OSPF neighbours in state Full; CRITICAL on none, WARNING below 2), `parker-daemons` (bird,
  wgkex-worker, polld, yanic, parker-respondd, nginx, jool, parker-xpgw-counters active), `parker-nat64` (ping to
  `64:ff9b::1.1.1.1`/`8.8.8.8` through jool), `parker-wireguard` (peers on `wg-nodes` with a handshake < 180 s; WARNING
  below 150, CRITICAL below 30), `parker-wgkex` (metrics on 127.0.0.1:9101, established MQTT session, queue depth),
  `parker-yanic-state` (`/srv/yanic/state.json` age; polld has no status endpoint, its unit is in `parker-daemons`).
- Both run `birdc show protocols` / `wg show all latest-handshakes` through sudo (`icinga2.sudoers`).
- Sessions or tunnels that are down on purpose go into `known_down.yaml` (per host, fnmatch patterns); they are
  still listed in the check output but keep the service OK.

## Regular gateways (gw04 and gw06, role `nextgen-gateway`)

Beyond `gateway-interfaces`/`gateway-daemons` (`services/gateway-extra.conf`, `commands.d/gateway-extra.conf`):

- `gateway-drain` (`check_gateway_drain`): `/run/wgkex/drain` older than 3 h WARNING, 12 h CRITICAL (forgotten drain). A flag written by Salt for the NetBox tag `wgkex_disabled` is a wanted drain and stays OK.
- `gateway-batman` (`check_gateway_batman`, through sudo): every `bat-<domain>` in gw_mode `server` and with neighbours; CRITICAL on none (with two gateways a domain without nodes only sees the other one; header line of `batctl n` not counted).
- `gateway-wg-peers` (`check_gateway_wg_peers`): share of `wg-*` peers with a handshake in 300 s; WARNING below 80 %, CRITICAL below 50 % (judged from 50 peers up).

## Hardware and units

- `ipmi` (`plugins/check_ffmuc_ipmi`, through sudo): power supplies and fans of the vm-hosts from the BMC. CRITICAL when a
  supply has no mains, is missing or reports a failure, when a fan is out of its limits, or when fewer than two supplies or
  seven fans report.
- `hardware` (`plugins/check_ffmuc_hardware`): CRITICAL when a software RAID misses a disk or an ext4 file system has
  recorded errors; on the guardians the CPU temperature (75/80 °C). Every host with an agent.
- `failed-units` (`check_systemd_units --failed`): any failed systemd unit. `systemctl reset-failed <unit>` clears one that no
  longer matters.
- `disk` also looks at free inodes (WARNING below 15 %, CRITICAL below 5 %).

## Backups and heartbeat

- `ffmuc_rustic` (`plugins/check_ffmuc_rustic`): CRITICAL when `ffmuc-rustic-backup.service` is failed or the last
  successful run (`/var/lib/ffmuc-rustic-last-success`, touched by the unit after `backup` and `forget`) is older than
  54 h, WARNING after 30 h; WARNING when the last run logged "not found in index" (`/var/lib/ffmuc-rustic-index-errors`, written by the unit); on hosts with their own repository also WARNING/CRITICAL when the weekly prune and check
  (`/var/lib/ffmuc-rustic-last-maintenance`) last succeeded 9/16 days ago. Hosts with the NetBox tag `backup`. `ffmuc_dumps` stays as it is.
  Also CRITICAL when `ffmuc-rustic-check.service` or `ffmuc-rustic-backup-cleaner.service` is failed, and WARNING when the
  enabled data check last succeeded 8 days ago or more (`/var/lib/ffmuc-rustic-check-last-success`).
- `tuwunel_backup` (`plugins/check_tuwunel_backup`): age of the newest backup in `/srv/docker/tuwunel/backups`
  (nightly `ffmuc-tuwunel-backup.timer`); WARNING after 26 h, CRITICAL after 50 h. Runs on docker07 through sudo; `docker07.in.ffmuc.net` only.
- `wazuh` (`plugins/check_wazuh`): manager container and core daemons (CRITICAL when down), agents not active (WARNING from 1, CRITICAL from 5). Runs on docker07 through sudo; `docker07.in.ffmuc.net` only.
- `uisp-links` (`plugins/check_uisp_links`): UISP devices (the 60 GHz links) from `unms.device` and `statistics_history_device` through `psql` in the container; non-maintenance devices disconnected over 5 min WARNING, over 10 min CRITICAL; a connected device on its 5 GHz backup radio (`wireless_active_interface_ids`; AF60-XR, AF60XG) and the signal (worse of local/remote) are shown and in perfdata, never alerted; maintenance never alarms, devices offline over 14 days are only counted, a disconnected device without a known start time is a WARNING; statistics older than 10 min are not used. `-m` prints Influx lines for Telegraf (`telegraf/files/in_uisp_links.conf`, measurement `uisp_link`). Runs on docker07 through sudo; `docker07.in.ffmuc.net` only.
- `mattermost-signups` (`plugins/check_mattermost_signups`): accounts created in the last 24 h, through `psql` in the container; WARNING from 8,
  CRITICAL from 20. Shows counts only. Runs through sudo; `docker06.in.ffmuc.net` only.
- `ffmuc_trivy` (`plugins/check_ffmuc_trivy`): result of the weekly Trivy image scan (`trivy` state, NetBox config context
  `trivy.enabled`, off by default). WARNING on new fixable CRITICAL (image, CVE) pairs in the last scan, more than half of the scans failing or a report older than 9 days. Docker hosts.
- `zammad_index` (`plugins/check_zammad_index`): tickets, users and organizations in the Zammad database minus the
  Elasticsearch document count (rows changed in the last 15 minutes ignored); WARNING from 5, CRITICAL from 20
  missing rows of any type. Runs on docker05 through sudo (`icinga2.sudoers`); `docker05.in.ffmuc.net` only.
- `map-data` (`plugins/check_ffmuc_map`, master only): reads the public `meshviewer.json`. CRITICAL when it cannot be
  read, is older than 15 min (WARNING 5 min), has too few nodes online in total or in one data source (gw04 mesh,
  Parker, controller APs), or lost 25 % (WARNING 10 %) against the peak of the last 6 h.
- `dane-smtp-25` (`plugins/check_dane_smtp`, master only): CRITICAL when no signed TLSA record of the MX host matches the
  certificate chain on port 25, or the records fail validation at two resolvers; WARNING when only the key or only the CA
  record still matches, when resolvers disagree (up to an hour after a change), when no records are published, or when the
  signature has less than 6 h left.
- `heartbeat` (`plugins/check_heartbeat`, master only): every 5 minutes a request to the URL in
  `/etc/icinga2/heartbeat.url`, written by Salt from the NetBox config context `icinga2.heartbeat_url` of the master
  (`icinga2_server`). The external service (Statuscake heartbeat or healthchecks.io) alerts when the pings stop, on a
  channel other than Mattermost. Without the context value the file is removed and the service is WARNING.
