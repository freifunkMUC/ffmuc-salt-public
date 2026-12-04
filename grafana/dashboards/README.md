# Grafana dashboards

Salt does not provision these dashboards. The files are kept here for version control.
To install or update a dashboard in Grafana, go to **Dashboards > Import** and upload the JSON file.

## classic-batman-mgmt.json

The title of this dashboard is "Classic gateways: batman mgmt traffic". It shows how much batman-adv
management traffic reaches gw04 to gw07 and how that changes while nodes move to Parker
firmware.

- Data source: the yanic InfluxDB (uid `000000005`), measurement `node`.
- Metric: `traffic.mgmt_rx.*` and `traffic.mgmt_tx.*` from the gateways' own respondd
  data (`is_gateway = 'true'`). These are the batman-adv `mgmt_rx`/`mgmt_tx` counters, the
  same ones that `batctl meshif <bat> statistics` shows. They include OGM, ELP and other management
  packets. The node data does not store TT, DAT and BLA counters.
- Node counts: Parker nodes have a `firmware_release` that matches `-parker`. Classic nodes are all
  other Gluon nodes.
- The dashboard does not use telegraf interface counters (`vx-*` minus `bat-*`) as an estimate. On gw04 that
  difference is about 7 times the real management rate, because it also counts forwarded
  traffic and fragments.
