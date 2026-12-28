# Grafana dashboards (not provisioned)

Grafana on `metrics` keeps its dashboards in its own database. Files here are import sources only
(Dashboards, New, Import, upload JSON; datasource uid `000000001`, InfluxDB `ffmuc_other`).

- `uisp-links.json`: the 60 GHz links in UISP, from the Telegraf input `in_uisp_links.conf` on docker07 (measurement `uisp_link`). Alerting stays in Icinga (`uisp-links`).
- `dns-encrypted.json`: dnsdist DoH, DoT, DoQ, DNSCrypt and DNS64 (uid `tlvoghcZk`, replaces the old "DoH / DoT" on import). From the Telegraf input `in_dnsdist.conf` (measurements `dnsdist_*`).

## Public organisation (`grafana/public`)

Visitors without a login see the organisation "FFMUC Public". It has its own InfluxDB databases (`public_*`), its own
reader and only the dashboards listed in `grafana/public/series.yaml`; admins work in the main organisation as before.

- `series.yaml` lists the released series, fields and tags. InfluxDB subscriptions hand every write to the relay `telegraf-public` on `metrics`, which passes these only.
- Dashboards are provisioned and read-only there: change them in the main organisation, then export them again.
- `names.yaml` (private) gives internal values a public name, in the databases as well as in the dashboards. A point with a name of an internal zone or a private address that is not listed there stays internal.
- Short host names without a zone pass the relay. The dashboard check and the phase `scan` of the database script report those of the form `name01` or `name01-site01`, and any other value of the tags `host` and `worker`, that neither `hosts` in `series.yaml` nor `names.yaml` lists. Run `scan` after adding a host.
- The dashboard files and `names.yaml` are not in this repository. They lie in `grafana/public/dashboards/` of the Salt master's checkout (ignored by git) and must be there before `enabled: true`.
- Switching off: drop the InfluxDB subscriptions named `public` first (stops the copy), then set `enabled: false`. This removes the relay and the provisioning and shows the main organisation again.
- Config context `grafana_public` of `metrics`: `enabled`, `org_id` (the organisation must exist first, Grafana does not start with an unknown id), `writer_password`, `reader_password` (letters and digits), `flow_host` (host name of the flow console, optional; Grafana reaches it through the loopback relay `flow-public`, so errors shown to visitors name `localhost` only), `anonymous_org` (set last, this is the switch).
