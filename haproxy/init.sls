{# NOTE: use config.get, not pillar.get, for netbox reads. Salt wraps netbox sub-dicts
   containing a sensitive key as a MaskedDict whose redacted repr ('**********') leaks
   through, masking sibling values (e.g. tag_list entries). config.get returns a plain copy. #}
{% set tags = salt['config.get']('netbox:tag_list', []) %}
{% if "haproxy" in tags %}

haproxy-ppa:
  # using ppa for setup uses more time then just copying that file...
  #pkgrepo.managed:
    #- ppa: vbernat/haproxy-3.2
    #- file: /etc/apt/sources.list.d/haproxy-3.2.list
  file.managed:
    - name: /etc/apt/sources.list.d/vbernat-ubuntu-haproxy-3_2-noble.sources
    - source: salt://haproxy/ppa-haproxy.sources
    - template: jinja
    - require_in:
      - pkg: haproxy

update-repo:
  cmd.run:
    - name: apt update
    - onchanges:
      - file: haproxy-ppa

{#- renovate: datasource=deb depName=haproxy-awslc registryUrl=https://www.haproxy.com/download/haproxy/performance/ubuntu/ha34?suite=noble&components=main&binaryArch=amd64 versioning=deb #}
{%- set haproxy_version = '3.4.11-0+ha34+ubuntu24.04u2' %}
{#- The repo builds each version per Ubuntu release (suffix ubuntu<release>u<n>): pin the upstream part, match the host's release #}
haproxy:
  pkg.installed:
    - name: haproxy-awslc
    - version: "{{ haproxy_version.split('+ubuntu')[0] }}+ubuntu{{ grains['osrelease'] }}*"

{# haproxy runs chrooted and logs to /dev/log; haproxy.service bind-mounts the journal socket to
   /var/lib/haproxy/dev/log (BindReadOnlyPaths). The package's rsyslog snippet additionally creates its own
   socket at that path ($AddUnixListenSocket): every rsyslog restart (e.g. an unattended upgrade) recreates
   it, which silently detaches the bind mount, so haproxy's logs no longer reach the journal. #}
haproxy-rsyslog-conf:
  file.managed:
    - name: /etc/rsyslog.d/49-haproxy.conf
    - contents: |
        # Managed by Salt - haproxy logs via the journal; no socket in the chroot (see haproxy/init.sls)
        :programname, startswith, "haproxy" {
          /var/log/haproxy.log
          stop
        }

haproxy-rsyslog:
  service.running:
    - name: rsyslog
    - watch:
      - file: haproxy-rsyslog-conf
    - require_in:
      - pkg: haproxy

haproxy-keyring-dir:
  file.directory:
    - name: /usr/share/keyrings
    - user: root
    - group: root
    - mode: "0755"
    - makedirs: True

haproxy-gpg-key:
  cmd.run:
    - name: wget -qO /usr/share/keyrings/HAPROXY-key-community.asc https://www.haproxy.com/download/haproxy/HAPROXY-key-community.asc
    - creates: /usr/share/keyrings/HAPROXY-key-community.asc
    - require:
      - file: haproxy-keyring-dir
    - require_in:
      - pkg: haproxy

haproxy-service:
  service.running:
    - name: haproxy
    - enable: True
    - reload: True
    - require:
      - pkg: haproxy
    - watch:
      - cmd: haproxy-configtest

haproxy-configtest:
  cmd.run:
    - name: /usr/sbin/haproxy -c -f /etc/haproxy/haproxy.cfg
    - onchanges:
      - file: /etc/haproxy/haproxy.cfg
      - file: /etc/haproxy/speed_crt_list.txt
      - file: /etc/haproxy/maps/abuse_ips.map
      - file: /etc/haproxy/maps/abuse_rooms.map
      - file: /etc/haproxy/maps/abuse_uas.map
      - file: /etc/haproxy/maps/abuse_ja4.map
      - file: /etc/haproxy/maps/abuse_ja4h.map
      - file: /etc/haproxy/errors/403.http
      - file: /etc/haproxy/errors/503.http
      - file: /etc/haproxy/responses/ip_response.json
      - file: /etc/haproxy/responses/ip_lookup_response.json
      - file: /etc/haproxy/responses/ip_response.html
      - file: /etc/haproxy/responses/ip_response.txt
      - file: /etc/haproxy/responses/security.txt
{% if "packetyeeter-collector" in tags %}
      - file: /etc/haproxy/lua/ja4.lua
      - file: /etc/haproxy/lua/ja4h.lua
      - file: packetyeeter-spoe-conf
{% endif %}

{% if "packetyeeter-collector" in tags %}
{# JA4/JA4H fingerprinting (Lua) + the SPOE config that exports signals to the
   local packetyeeter collector (127.0.0.1:9876). Fetched directly from the
   upstream repo (same pattern as other third-party assets in this repo, e.g.
   GeoLite mmdb) rather than vendoring a copy, to avoid transcription risk in
   security-sensitive fingerprinting code and stay in sync with upstream. #}
/etc/haproxy/lua:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - pkg: haproxy

{#- Take the Lua/SPOE files from the tag of the collector version running
    next to haproxy (not main), so they only change with a deliberate bump. #}
{%- from "packetyeeter/defaults.jinja" import default_version %}
{%- set packetyeeter_ref = 'v' ~ salt['config.get']('netbox:config_context:packetyeeter:collector:version', default_version) %}
/etc/haproxy/lua/ja4.lua:
  file.managed:
    - source: https://raw.githubusercontent.com/awlx/packetyeeter/{{ packetyeeter_ref }}/examples/ja4.lua
    - skip_verify: True
    - mode: "0644"
    - require:
      - file: /etc/haproxy/lua

/etc/haproxy/lua/ja4h.lua:
  file.managed:
    - source: https://raw.githubusercontent.com/awlx/packetyeeter/{{ packetyeeter_ref }}/examples/ja4h.lua
    - skip_verify: True
    - mode: "0644"
    - require:
      - file: /etc/haproxy/lua

/etc/haproxy/spoe:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - pkg: haproxy

{# Tighten upstream timeouts (avg ~14us/message; on-timeout ignore keeps requests safe) and log only
   failed SPOE messages, not one line per response. Patched at render time, so file.managed stays idempotent. #}
{%- set spoe_conf = salt['http.query']('https://raw.githubusercontent.com/awlx/packetyeeter/' ~ packetyeeter_ref ~ '/examples/packetyeeter.spoe.conf')['body']
      | regex_replace('^(\\s*timeout hello\\s+).*$', '\\g<1>100ms', multiline=True)
      | regex_replace('^(\\s*timeout processing\\s+).*$', '\\g<1>50ms', multiline=True)
      | regex_replace('^([ \\t]*)(log global)[ \\t]*$', '\\1\\2\\n\\1option dontlog-normal', multiline=True) %}
packetyeeter-spoe-conf:
  file.managed:
    - name: /etc/haproxy/spoe/packetyeeter.conf
    - contents: {{ spoe_conf | yaml_encode }}
    - mode: "0644"
    - require:
      - file: /etc/haproxy/spoe
{% endif %}

/etc/haproxy/haproxy.cfg:
  file.managed:
    - source: salt://haproxy/haproxy.cfg
    - template: jinja
    # Holds the QUIC cluster-secret: not world-readable, and no diff in the job output.
    - user: root
    - group: haproxy
    - mode: "0640"
    - show_changes: False
    # a config haproxy refuses never replaces the running one; the files it loads have to be there first
    - check_cmd: /usr/sbin/haproxy -c -f
    - require:
      - pkg: haproxy
      - file: /etc/haproxy/speed_crt_list.txt
      - file: /etc/haproxy/maps/abuse_ips.map
      - file: /etc/haproxy/maps/abuse_rooms.map
      - file: /etc/haproxy/maps/abuse_uas.map
      - file: /etc/haproxy/maps/abuse_ja4.map
      - file: /etc/haproxy/maps/abuse_ja4h.map
      - file: /etc/haproxy/errors/403.http
      - file: /etc/haproxy/errors/503.http
      - file: /etc/haproxy/responses/ip_response.json
      - file: /etc/haproxy/responses/ip_lookup_response.json
      - file: /etc/haproxy/responses/ip_response.html
      - file: /etc/haproxy/responses/ip_response.txt
      - file: /etc/haproxy/responses/security.txt
{% if "packetyeeter-collector" in tags %}
      - file: /etc/haproxy/lua/ja4.lua
      - file: /etc/haproxy/lua/ja4h.lua
      - file: packetyeeter-spoe-conf
{% endif %}

{#- Read by the Icinga check check_haproxy_limits #}
{%- from "haproxy/limits.jinja" import limits, exempt, own_sources with context %}
/etc/haproxy/limits.json:
  file.managed:
    - contents: '{{ {'exempt': own_sources.split() + exempt, 'limits': limits} | tojson }}'
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - pkg: haproxy

/etc/haproxy/responses:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - pkg: haproxy

/etc/haproxy/maps:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - pkg: haproxy

/etc/haproxy/responses/ip_response.json:
  file.managed:
    - source: salt://haproxy/files/ip_response.json
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/responses

/etc/haproxy/responses/ip_lookup_response.json:
  file.managed:
    - source: salt://haproxy/files/ip_lookup_response.json
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/responses

/etc/haproxy/responses/ip_response.html:
  file.managed:
    - source: salt://haproxy/files/ip_response.html
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/responses

/etc/haproxy/responses/ip_response.txt:
  file.managed:
    - source: salt://haproxy/files/ip_response.txt
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/responses

/etc/haproxy/responses/security.txt:
  file.managed:
    - source: salt://haproxy/files/security.txt
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/responses

/etc/haproxy/speed_crt_list.txt:
  file.managed:
    - source: salt://haproxy/files/speed_crt_list.txt
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - pkg: haproxy

/etc/haproxy/maps/abuse_ips.map:
  file.managed:
    - source: salt://haproxy/files/abuse_ips.map
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/maps

/etc/haproxy/maps/abuse_rooms.map:
  file.managed:
    - source: salt://haproxy/files/abuse_rooms.map
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/maps

/etc/haproxy/maps/abuse_uas.map:
  file.managed:
    - source: salt://haproxy/files/abuse_uas.map
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/maps

/etc/haproxy/maps/abuse_ja4.map:
  file.managed:
    - source: salt://haproxy/files/abuse_ja4.map
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/maps

/etc/haproxy/maps/abuse_ja4h.map:
  file.managed:
    - source: salt://haproxy/files/abuse_ja4h.map
    - user: root
    - group: root
    - mode: "0644"
    - require:
      - file: /etc/haproxy/maps

/etc/haproxy/errors/403.http:
  file.managed:
    - source: salt://haproxy/files/403.http
    - user: root
    - group: root
    - mode: "0644"
    - makedirs: True
    - require:
      - pkg: haproxy

{# Neutral maintenance page; replaces the package's 503.http, which a haproxy upgrade would otherwise restore. #}
/etc/haproxy/errors/503.http:
  file.managed:
    - source: salt://haproxy/files/503.http
    - user: root
    - group: root
    - mode: "0644"
    - makedirs: True
    - require:
      - pkg: haproxy

/etc/logrotate.d/haproxy:
  file.managed:
    - source: salt://haproxy/logrotate-haproxy
    - user: root
    - group: root
    - mode: "0644"

/etc/cron.d/haproxy-logrotate:
  file.managed:
    - source: salt://haproxy/haproxy-logrotate.cron
    - user: root
    - group: root
    - mode: "0644"

# GeoIP support for ip.ffmuc.net
haproxy-geoip-deps:
  pkg.installed:
    - pkgs:
      - python3-maxminddb

/etc/haproxy/geoip:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - pkg: haproxy

/etc/haproxy/geoip/generate_geoip_maps.py:
  file.managed:
    - source: salt://haproxy/files/generate_geoip_maps.py
    - user: root
    - group: root
    - mode: "0755"
    - require:
      - file: /etc/haproxy/geoip

/etc/haproxy/geoip/GeoLite2-City.mmdb:
  cmd.run:
    - name: wget -qO /etc/haproxy/geoip/GeoLite2-City.mmdb https://github.com/P3TERX/GeoLite.mmdb/raw/download/GeoLite2-City.mmdb
    - creates: /etc/haproxy/geoip/GeoLite2-City.mmdb
    - require:
      - file: /etc/haproxy/geoip

/etc/haproxy/geoip/GeoLite2-ASN.mmdb:
  cmd.run:
    - name: wget -qO /etc/haproxy/geoip/GeoLite2-ASN.mmdb https://github.com/P3TERX/GeoLite.mmdb/raw/download/GeoLite2-ASN.mmdb
    - creates: /etc/haproxy/geoip/GeoLite2-ASN.mmdb
    - require:
      - file: /etc/haproxy/geoip

# Generate HAProxy map files from mmdb databases
haproxy-generate-geoip-maps:
  cmd.run:
    - name: python3 /etc/haproxy/geoip/generate_geoip_maps.py
    - creates: /etc/haproxy/maps/geoip_country.map
    - require:
      - pkg: haproxy-geoip-deps
      - file: /etc/haproxy/geoip/generate_geoip_maps.py
      - cmd: /etc/haproxy/geoip/GeoLite2-City.mmdb
      - cmd: /etc/haproxy/geoip/GeoLite2-ASN.mmdb
      - file: /etc/haproxy/maps
    - require_in:
      - file: /etc/haproxy/haproxy.cfg
      - cmd: haproxy-configtest

# Update GeoIP databases and regenerate maps weekly
/etc/cron.d/haproxy-geoip-update:
  file.managed:
    - contents: |
        # Update GeoLite2 databases weekly (Sunday 3am) and regenerate maps
        0 3 * * 0 root wget -qO /etc/haproxy/geoip/GeoLite2-City.mmdb https://github.com/P3TERX/GeoLite.mmdb/raw/download/GeoLite2-City.mmdb && wget -qO /etc/haproxy/geoip/GeoLite2-ASN.mmdb https://github.com/P3TERX/GeoLite.mmdb/raw/download/GeoLite2-ASN.mmdb && python3 /etc/haproxy/geoip/generate_geoip_maps.py && systemctl reload haproxy
    - user: root
    - group: root
    - mode: "0644"

{% endif %}
