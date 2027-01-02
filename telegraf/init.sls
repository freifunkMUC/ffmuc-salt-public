###
# Telegraf
###

{% set tags = salt['pillar.get']('netbox:tag_list', []) %}
{% if "telegraf" in tags %}

{# There is data available so we think telegraf should be installed #}
{% set role = salt['pillar.get']('netbox:role:name') %}
{% set behind_haproxy = 'haproxy' in salt['pillar.get']('netbox:tag_list', []) %}

influx-db-repo-key:
  cmd.run:
    - name: "curl -fsSL https://repos.influxdata.com/influxdata-archive.key | gpg --batch --yes --dearmor -o /usr/share/keyrings/influxdb-keyring.gpg.tmp && mv /usr/share/keyrings/influxdb-keyring.gpg.tmp /usr/share/keyrings/influxdb-keyring.gpg"

influx-db-repo:
  pkgrepo.managed:
    {#- /ubuntu has been inconsistent since 23.11. (Packages.gz hash mismatch); /debian serves the same .debs.
        Back to {{ grains.os | lower }} once InfluxData has fixed /ubuntu. #}
    - name: deb [signed-by=/usr/share/keyrings/influxdb-keyring.gpg] https://repos.influxdata.com/debian stable main
    - file: /etc/apt/sources.list.d/influxdb.list
    - clean_file: True
    - require:
      - cmd: influx-db-repo-key

telegraf:
  pkg.installed:
    - require:
        - pkgrepo: influx-db-repo
  service.running:
    - enable: True

systemd-reload-telegraf:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/telegraf.service.d/override.conf
    - watch_in:
      - service: telegraf

/etc/systemd/system/telegraf.service.d/override.conf:
{%- if 'vpngw' in role or 'nextgen-gateway' in role %}
  file.managed:
    - makedirs: True
    - contents: |
        [Service]
        # allow fetching metrics for wireguard
        CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW
        AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW
{%- elif 'parker-gateway' in role %}
  file.managed:
    - makedirs: True
    - contents: |
        [Service]
        # ping input of in-gateway-modules.conf; no bounding set, the exec inputs need sudo
        AmbientCapabilities=CAP_NET_RAW
{% else %}
  file.absent
{% endif %}

/etc/telegraf/telegraf.conf:
  file.managed:
    - source: salt://telegraf/files/telegraf.conf
    - template: jinja
    - watch_in:
          service: telegraf

{% if salt["pillar.get"]("netbox:config_context:jitsi:asterisk:enabled", False) %}
/usr/local/bin/get_asterisk_calls.sh:
  file.managed:
    - contents: |
        #!/bin/bash
        asterisk -x "core show channels" | awk '/active call/ {print $1}'
    - mode: "0750"
    - user: root

/etc/sudoers.d/telegraf_asterisk:
  file.managed:
    - contents: |
        telegraf    ALL=(ALL:ALL) NOPASSWD:/usr/local/bin/get_asterisk_calls.sh

/usr/local/bin/get_asterisk_registrations.sh:
  file.managed:
    - contents: |
        #!/bin/bash
        # Influx line protocol, one line per PJSIP registration (SIP trunk of the dial-in number).
        # No output when Asterisk does not answer; the Grafana rule treats missing data as an alarm.
        asterisk -rx 'pjsip show registrations' | awk '/\/sip:/ {
          split($1, name, "/")
          printf "asterisk_registration,registration=%s registered=%di,status=\"%s\"\n", name[1], ($3 == "Registered"), $3
        }'
    - mode: "0750"
    - user: root

/etc/sudoers.d/telegraf_asterisk_registrations:
  file.managed:
    - contents: |
        telegraf    ALL=(ALL:ALL) NOPASSWD:/usr/local/bin/get_asterisk_registrations.sh
    - mode: "0440"
    - user: root

/etc/telegraf/telegraf.d/in-asterisk.conf:
  file.managed:
    - source: salt://telegraf/files/in_asterisk.conf
    - watch_in:
          service: telegraf
{% else %}
remove_asterisk_monitoring:
  file.absent:
    - names:
      - /usr/local/bin/get_asterisk_calls.sh
      - /usr/local/bin/get_asterisk_registrations.sh
      - /etc/sudoers.d/telegraf_asterisk
      - /etc/sudoers.d/telegraf_asterisk_registrations
      - /etc/telegraf/telegraf.d/in-asterisk.conf
{% endif %}

{% if salt["service.enabled"]("coturn") %}
/usr/local/bin/coturn_sessions:
  file.managed:
    - contents: |
        #!/bin/sh
        # Count turn-sessions
        netstat -tn | awk '$4 ~ /:443$/{print $5}' | cut -d: -f1 | uniq | wc -l
    - mode: "0755"

/etc/telegraf/telegraf.d/in-coturn_sessions.conf:
  file.managed:
    - source: salt://telegraf/files/in_coturn_sessions.conf
    - watch_in:
          service: telegraf
{% else %}
/usr/local/bin/coturn_sessions:
  file.absent:
    - watch_in:
          service: telegraf
/etc/telegraf/telegraf.d/in-coturn_sessions.conf:
  file.absent:
    - watch_in:
          service: telegraf
{% endif %}

/etc/telegraf/telegraf.d/in-dhcpd-pool-stats.conf:
{#- the Parker gateways run no DHCP server #}
{% if ('gateway' in role or 'nextgen-gateway' in role) and 'parker-gateway' not in role %}
  file.managed:
    - source: salt://telegraf/files/in_dhcpd-pool.conf
    - template: jinja
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-dnsdist.conf:
{% if 'dnsdist' in tags %}
  file.managed:
    - source: salt://telegraf/files/in_dnsdist.conf
    - template: jinja
    - show_changes: False
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-jicofo.conf:
{% if salt['pillar.get']('netbox:config_context:jitsi:jicofo:enabled', False) %}
  file.managed:
    - source: salt://telegraf/files/in_jicofo.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-jigasi.conf:
{% if salt['pillar.get']('netbox:config_context:jitsi:jigasi:enabled', False) %}
  file.managed:
    - source: salt://telegraf/files/in_jigasi.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-jvb-stats.conf:
{% if salt['pillar.get']('netbox:config_context:jitsi:videobridge:enabled', False) %}
  file.managed:
    - source: salt://telegraf/files/in_jitsi-videobridge.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-nginx.conf:
{% if 'webserver-external' == role or 'jitsi meet' == role %}
  file.managed:
    - source: salt://telegraf/files/in_nginx.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-haproxy.conf:
{% if behind_haproxy %}
  file.managed:
    - source: salt://telegraf/files/in_haproxy.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

# reads the world-readable runtime API socket /run/haproxy/api.sock (level user)
/usr/local/bin/haproxy_peers_stats:
{% if behind_haproxy %}
  file.managed:
    - source: salt://telegraf/files/haproxy_peers_stats.py
    - mode: "0755"
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-haproxy_peers.conf:
{% if behind_haproxy %}
  file.managed:
    - source: salt://telegraf/files/in_haproxy_peers.conf
    - require:
      - file: /usr/local/bin/haproxy_peers_stats
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-powerdns_recursor.conf:
{% if salt["service.available"]("pdns-recursor") %}
  file.managed:
    - source: salt://telegraf/files/in_powerdns_recursor.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-packetyeeter.conf:
  file.absent:
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-packetyeeter-collector.conf:
{% if 'packetyeeter-collector' in tags %}
  file.managed:
    - source: salt://telegraf/files/in_packetyeeter-collector.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-packetyeeter-analyzer.conf:
{% if 'packetyeeter-analyzer' in tags %}
  file.managed:
    - source: salt://telegraf/files/in_packetyeeter-analyzer.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-gateway-modules.conf:
{% if 'gateway' in role or 'nextgen-gateway' in role or 'vpngw' in role %}
  file.managed:
    - source: salt://telegraf/files/in_gateway-modules.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-wireguard.conf:
{%- if 'vpngw' in role or 'nextgen-gateway' in role %}
  file.managed:
    - source: salt://telegraf/files/in_wireguard.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-wgkex-broker.conf:
{#- the broker runs from a hand-managed docker compose project #}
{%- if salt['file.file_exists']('/srv/docker/wgkex/config/broker/wgkex.yaml') %}
  file.managed:
    - source: salt://telegraf/files/in_wgkex-broker.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-hedgedoc.conf:
{#- hedgedoc runs from the docker compose stack stacks/docker04/hedgedoc #}
{%- if salt['file.file_exists']('/srv/docker/hedgedoc/data/config.json') %}
  file.managed:
    - source: salt://telegraf/files/in_hedgedoc.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-meet-reserve.conf:
{#- the config context reaches every host; the signer only runs where the compose stack is deployed #}
{%- if salt["pillar.get"]("netbox:config_context:meet_reserve:enabled", False) and salt['file.directory_exists']('/srv/docker/meet-reserve') %}
  file.managed:
    - source: salt://telegraf/files/in_meet-reserve.conf
    - template: jinja
    - context:
        port: {{ salt["pillar.get"]("netbox:config_context:meet_reserve:metrics_port", 9195) }}
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

{#- Parker gateway: BIRD, WireGuard and Jool NAT64 counts, read only (sudo allows only the exact commands) #}
/usr/local/bin/parker_gateway_stats:
{%- if 'parker-gateway' in role %}
  file.managed:
    - source: salt://telegraf/files/parker_gateway_stats.py
    - mode: "0755"
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/sudoers.d/telegraf_parker_gateway:
{%- if 'parker-gateway' in role %}
  file.managed:
    - contents: |
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/birdc -r show protocols all
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/birdc -r show bfd sessions
        telegraf    ALL=(root) NOPASSWD: /usr/bin/wg show wg-nodes latest-handshakes
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/nft -j list counters table inet parker_stats
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default stats display --all --csv
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default session display --tcp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default bib display --tcp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default pool4 display --tcp --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default session display --udp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default bib display --udp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default pool4 display --udp --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default session display --icmp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default bib display --icmp --numeric --csv --no-headers
        telegraf    ALL=(root) NOPASSWD: /usr/sbin/ip netns exec jool /usr/bin/jool -i default pool4 display --icmp --csv --no-headers
    - mode: "0440"
    - user: root
    - check_cmd: /usr/sbin/visudo -c -f
{% else %}
  file.absent
{% endif %}

/etc/telegraf/telegraf.d/in-parker-gateway.conf:
{%- if 'parker-gateway' in role %}
  file.managed:
    - source: salt://telegraf/files/in_parker_gateway.conf
    - require:
      - file: /usr/local/bin/parker_gateway_stats
      - file: /etc/sudoers.d/telegraf_parker_gateway
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

{#- UISP links on docker07: the Icinga plugin in metrics mode (one fixed command through sudo) #}
/etc/sudoers.d/telegraf_uisp_links:
{%- if grains['id'] == 'docker07.in.ffmuc.net' %}
  file.managed:
    - contents: |
        telegraf    ALL=(root) NOPASSWD: /usr/local/share/monitoring-plugins/check_uisp_links -m
    - mode: "0440"
    - user: root
    - check_cmd: /usr/sbin/visudo -c -f
{% else %}
  file.absent
{% endif %}

/etc/telegraf/telegraf.d/in-uisp-links.conf:
{%- if grains['id'] == 'docker07.in.ffmuc.net' %}
  file.managed:
    - source: salt://telegraf/files/in_uisp_links.conf
    - require:
      - file: /etc/sudoers.d/telegraf_uisp_links
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-wgkex-worker.conf:
{%- if 'nextgen-gateway' in role or 'parker-gateway' in role %}
  file.managed:
    - source: salt://telegraf/files/in_wgkex-worker.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-grafana.conf:
{%- if 'grafana_server' in tags %}
  file.managed:
    - source: salt://telegraf/files/in_grafana.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-x509_cert.conf:
{#- hosts with a certificate from the certs state #}
{%- if salt['file.file_exists']('/etc/ssl/certs/' ~ grains['id'] ~ '.cert.pem') %}
  file.managed:
    - source: salt://telegraf/files/in_x509_cert.conf
    - template: jinja
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-zfs.conf:
{% if 'zfs' in tags %}
  file.managed:
    - source: salt://telegraf/files/in_zfs.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

{% if grains.virtual == 'physical' %}
smartmontools:
  pkg.installed:
    - pkgs:
      - smartmontools
      - nvme-cli

/etc/sudoers.d/telegraf_smart:
  file.managed:
    - mode: "0440"
    - contents: |
        telegraf    ALL=(root) NOPASSWD:/usr/sbin/smartctl, /usr/sbin/nvme
    - check_cmd: /usr/sbin/visudo -c -f

/etc/telegraf/telegraf.d/in-smart.conf:
  file.managed:
    - source: salt://telegraf/files/in_smart.conf
    - require:
      - pkg: smartmontools
      - file: /etc/sudoers.d/telegraf_smart
    - watch_in:
          service: telegraf
{% else %}
remove_smart_monitoring:
  file.absent:
    - names:
      - /etc/sudoers.d/telegraf_smart
      - /etc/telegraf/telegraf.d/in-smart.conf
    - watch_in:
          service: telegraf
{% endif %}

/etc/telegraf/telegraf.d/out-influxdb.conf:
  file.managed:
    - source: salt://telegraf/files/out_influxdb.conf
    - template: jinja
    - show_changes: False
    - require_in:
        - service: telegraf
    - watch_in:
        service: telegraf

{#- copy from before Salt managed the file (gw04, 2022); would collect every metric twice #}
/etc/telegraf/telegraf.d/nodes-online.conf:
  file.absent:
    - watch_in:
          service: telegraf

/etc/telegraf/telegraf.d/in-nodes-online.conf:
{% if "yanic" in tags %}
  file.managed:
    - source: salt://telegraf/files/in_nodes-online.conf
{% else %}
  file.absent:
{% endif %}
    - watch_in:
          service: telegraf

{% endif %}{# if telegraf in tags #}
