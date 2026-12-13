# Grafana dashboards (not provisioned)

Grafana on `metrics` keeps its dashboards in its own database. Files here are import sources only
(Dashboards, New, Import, upload JSON; datasource uid `000000001`, InfluxDB `ffmuc_other`).

- `uisp-links.json`: the 60 GHz links in UISP, from the Telegraf input `in_uisp_links.conf` on docker07 (measurement `uisp_link`). Alerting stays in Icinga (`uisp-links`).
- `dns-encrypted.json`: dnsdist DoH, DoT, DoQ, DNSCrypt and DNS64 (uid `tlvoghcZk`, replaces the old "DoH / DoT" on import). From the Telegraf input `in_dnsdist.conf` (measurements `dnsdist_*`).
