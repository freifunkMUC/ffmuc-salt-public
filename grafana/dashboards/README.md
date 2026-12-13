# Grafana dashboards (not provisioned)

Grafana on `metrics` keeps its dashboards in its own database. Files here are import sources only
(Dashboards, New, Import, upload JSON; datasource uid `000000001`, InfluxDB `ffmuc_other`).

- `uisp-links.json`: the 60 GHz links in UISP, from the Telegraf input `in_uisp_links.conf` on docker07 (measurement `uisp_link`). Alerting stays in Icinga (`uisp-links`).
- `pixelpings.json`: Pixelpings (pixelpings.ffmuc.net), public totals only. Datasource uid `000000007`, InfluxDB
  `ffmuc_external_monitoring` (database `external_monitoring`), measurement `pixelpings`. Telegraf on the VM demigod reads the public `/api/metrics`
  and writes it through `influx.ffmuc.net`.
