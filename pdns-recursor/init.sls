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

{#- repo.powerdns.com only serves the latest build: bump on each release #}
{%- set pdns_suffix = '1pdns.' ~ (grains.os | lower) ~ (grains.osrelease if grains.os == 'Ubuntu' else grains.osmajorrelease | string) %}
{%- set pdns_recursor_version = salt['config.get']('netbox:config_context:pdns-recursor:version', '5.4.9-' ~ pdns_suffix) %}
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

/etc/powerdns/recursor.conf:
  file.managed:
    - source: salt://pdns-recursor/recursor.conf
    - template: jinja

{#-
  Separate public DNS64 endpoint (pool "dns64" in dnsdist/dnsdist.conf.j2): a second recursor with its own
  cache on port 1654, dns64_prefix 64:ff9b::/96, otherwise the settings of the main one. Opt in with the
  NetBox config context dnsdist:dns64:enabled on every dnsdist node before dnsdist uses the pool.
  The main recursor never synthesizes (except on the Parker gateways).
#}
{%- if 'dnsdist' in salt['pillar.get']('netbox:tag_list', []) and salt['config.get']('netbox:config_context:dnsdist:dns64:enabled', False) is sameas true %}
/etc/systemd/system/pdns-recursor-dns64.service:
  file.managed:
    - source: salt://pdns-recursor/pdns-recursor-dns64.service
    - require:
      - pkg: pdns-recursor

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
    - enable: True
    - require:
      - file: /etc/systemd/system/pdns-recursor-dns64.service
      - file: /etc/powerdns/recursor-dns64.yml
    - watch:
      - file: /etc/systemd/system/pdns-recursor-dns64.service
      - file: /etc/powerdns/recursor-dns64.yml
{%- endif %}

{% endif %}
