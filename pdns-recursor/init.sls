#
# pdns-recursor
#
# systemd-resolved is disabled by 'resolv' state
#
{% if 'recursor' in salt['pillar.get']('netbox:tag_list', []) %}

pdns-repo-key:
  cmd.run:
    - name: "mkdir -p /etc/apt/keyrings && /usr/lib/apt/apt-helper download-file https://repo.powerdns.com/FD380FBB-pub.asc /tmp/FD380FBB-pub.asc && mv /tmp/FD380FBB-pub.asc /etc/apt/keyrings/powerdns.asc"
    # NOTE: no 'creates' guard: PowerDNS periodically re-signs the FD380FBB key to
    # extend its expiry. Always re-fetch so an expired key (EXPKEYSIG) is refreshed.

pdns-repo:
  pkgrepo.managed:
    - name: deb [arch=amd64 signed-by=/etc/apt/keyrings/powerdns.asc] https://repo.powerdns.com/{{ grains.lsb_distrib_id | lower }} {{ grains.oscodename }}-rec-54 main
    - file: /etc/apt/sources.list.d/pdns.list
    - clean_file: True
    - require:
      - cmd: pdns-repo-key

{#- Old global trust of the key (apt-key era); the repo uses signed-by now #}
pdns-repo-legacy-key:
  file.absent:
    - name: /etc/apt/trusted.gpg.d/FD380FBB.asc
    - require:
      - pkgrepo: pdns-repo

{#- repo.powerdns.com only serves the latest build: Renovate bumps on each release #}
{#- renovate: datasource=deb depName=pdns-recursor registryUrl=https://repo.powerdns.com/ubuntu?suite=noble-rec-54&components=main&binaryArch=amd64 extractVersion=^(?<version>\d+\.\d+\.\d+)-1pdns #}
{%- set pdns_recursor_base_version = '5.4.9' %}
{%- set pdns_suffix = '1pdns.' ~ (grains.os | lower) ~ (grains.osrelease if grains.os == 'Ubuntu' else grains.osmajorrelease | string) %}
{%- set pdns_recursor_version = salt['config.get']('netbox:config_context:pdns-recursor:version', pdns_recursor_base_version ~ '-' ~ pdns_suffix) %}
{#- Parker gateways: the main instance synthesizes AAAA (dns64_prefix), so it also needs dns64.lua (recursor.conf) #}
{%- set parker_gw = 'parker-gateway' in salt['pillar.get']('netbox:role:name', '') %}
{%- from "certs/ddr_cert.jinja" import ddr_dns64_prepared with context %}
{%- set dnsdist = 'dnsdist' in salt['pillar.get']('netbox:tag_list', []) %}
pdns-recursor:
  pkg.installed:
    - version: '{{ pdns_recursor_version }}'
    - refresh: True
    - require:
      - pkgrepo: pdns-repo
  service.running:
    - enable: True
    - require:
      - file: /etc/powerdns/recursor.conf
    - watch:
      - file: /etc/powerdns/recursor.conf
{%- if parker_gw %}
      - file: /etc/powerdns/dns64.lua
{%- endif %}

/etc/powerdns/recursor.conf:
  file.managed:
    - source: salt://pdns-recursor/recursor.conf
    - template: jinja

{#- DNS64 policy (no synthesis for non-global IPv4, RFC 6052 3.1) for every instance with dns64_prefix #}
{%- if parker_gw or (dnsdist and ddr_dns64_prepared) %}
/etc/powerdns/dns64.lua:
  file.managed:
    - source: salt://pdns-recursor/dns64.lua
    - require:
      - pkg: pdns-recursor
{%- endif %}

{#-
  OpenNIC names (pool "opennic" in dnsdist/dnsdist.conf.j2): pdns-recursor@opennic on localhost:1655 resolves from the
  OpenNIC root and validates with its own trust anchor; the other instances stay on the ICANN root.
  rec_control needs --config-name=opennic --socket-dir=/run/pdns-recursor-opennic.
#}
{%- if dnsdist %}
/etc/powerdns/opennic.hints:
  file.managed:
    - source: salt://pdns-recursor/opennic.hints
    - mode: "0644"
    - require:
      - pkg: pdns-recursor

/etc/powerdns/recursor-opennic.yml:
  file.managed:
    - source: salt://pdns-recursor/recursor-opennic.yml
    # check_opennic reads the trust anchor as nagios
    - mode: "0644"
    - require:
      - pkg: pdns-recursor

/etc/systemd/system/pdns-recursor@opennic.service.d/limits.conf:
  file.managed:
    - source: salt://pdns-recursor/opennic-limits.conf
    - makedirs: True

pdns-recursor-opennic:
  service.running:
    - name: pdns-recursor@opennic
    - enable: True
    - require:
      - file: /etc/powerdns/recursor-opennic.yml
      - file: /etc/powerdns/opennic.hints
      - file: /etc/systemd/system/pdns-recursor@opennic.service.d/limits.conf
    - watch:
      - pkg: pdns-recursor
      - file: /etc/powerdns/recursor-opennic.yml
      - file: /etc/powerdns/opennic.hints
      - file: /etc/systemd/system/pdns-recursor@opennic.service.d/limits.conf
{%- endif %}

{#-
  Separate public DNS64 endpoint (pool "dns64" in dnsdist/dnsdist.conf.j2): the packaged pdns-recursor@dns64 with its
  own cache on port 1654, dns64_prefix 64:ff9b::/96 plus dns64.lua (no synthesis for non-global IPv4, RFC 6052).
  Runs with dnsdist:dns64:prepare or :enabled (certs/ddr_cert.jinja); rec_control needs --config-name=dns64 --socket-dir=/run/pdns-recursor-dns64.
#}
{%- if dnsdist %}
{%- if ddr_dns64_prepared %}
/etc/powerdns/recursor-dns64.yml:
  file.managed:
    - source: salt://pdns-recursor/recursor.conf
    - template: jinja
    - context:
        dns64_instance: True
    - require:
      - pkg: pdns-recursor

pdns-recursor-dns64:
  service.running:
    - name: pdns-recursor@dns64
    - enable: True
    - require:
      - file: /etc/powerdns/recursor-dns64.yml
      - file: /etc/powerdns/dns64.lua
    - watch:
      - pkg: pdns-recursor
      - file: /etc/powerdns/recursor-dns64.yml
      - file: /etc/powerdns/dns64.lua
{%- else %}
pdns-recursor-dns64:
  service.dead:
    - name: pdns-recursor@dns64
    - enable: False

/etc/powerdns/recursor-dns64.yml:
  file.absent:
    - require:
      - service: pdns-recursor-dns64

{%- if not parker_gw %}
/etc/powerdns/dns64.lua:
  file.absent:
    - require:
      - service: pdns-recursor-dns64
{%- endif %}
{%- endif %}
{%- endif %}

{% endif %}
