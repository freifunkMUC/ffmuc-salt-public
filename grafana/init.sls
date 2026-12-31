#
# grafana
#
include:
  - grafana.public

{% if 'grafana_server' in salt['pillar.get']('netbox:tag_list', []) %}
{#- renovate: datasource=deb depName=grafana registryUrl=https://apt.grafana.com?suite=stable&components=main&binaryArch=amd64 #}
{%- set grafana_base_version = '13.4.1' %}
{%- set grafana_version = salt['config.get']('netbox:config_context:grafana:version', grafana_base_version) %}

grafana-repo-key:
  cmd.run:
    - name: "curl -fsSL https://apt.grafana.com/gpg.key | gpg --batch --yes --dearmor -o /usr/share/keyrings/grafana-keyring.gpg.tmp && mv /usr/share/keyrings/grafana-keyring.gpg.tmp /usr/share/keyrings/grafana-keyring.gpg"
    # check the fingerprint instead of 'creates': Grafana rotated the key in
    # 2023 and an existing file would otherwise keep the old one forever
    - unless: gpg --show-keys --with-colons /usr/share/keyrings/grafana-keyring.gpg 2>/dev/null | grep -q '^fpr:.*:B53AE77BADB630A683046005963FA27710458545:'

grafana:
# add Grafana Repo
  pkgrepo.managed:
    - humanname: Grafana Repo
    - name: deb [arch={{ grains.osarch }} signed-by=/usr/share/keyrings/grafana-keyring.gpg] https://apt.grafana.com stable main
    - file: /etc/apt/sources.list.d/grafana.list
    - clean_file: True
    - require:
      - cmd: grafana-repo-key
# install grafana, pinned and held (bump by PR; per host override: NetBox context grafana.version)
  pkg.installed:
    - name: grafana
    - version: '{{ grafana_version }}'
    - hold: True
    - require:
      - pkgrepo: grafana
  service.running:
    - name: grafana-server
    - enable: True
    - require:
      - pkg: grafana
      - file: /etc/grafana/grafana.ini
      - file: /etc/grafana/ldap.toml
      - user: grafana
    - watch:
      - file: /etc/grafana/grafana.ini
      - file: /etc/grafana/ldap.toml
# add user 'grafana' to group 'ssl-cert' to access ssl-key file
  user.present:
    - name: grafana
    - system: True
    - groups:
      - ssl-cert
    - require:
      - pkg: grafana

# copy custom config
/etc/grafana/grafana.ini:
  file.managed:
    - source: salt://grafana/grafana.ini.tmpl
    - template: jinja
    - show_changes: False
    - require:
      - pkg: grafana
      - archive: grafana-akvorado-datasource-plugin

# copy LDAP config
/etc/grafana/ldap.toml:
  file.managed:
    - source: salt://grafana/ldap.toml.tmpl
    - template: jinja
    - user: root
    - group: grafana
    - mode: '0640'
    - show_changes: False
    - require:
      - pkg: grafana

# restart grafana when the host cert gets renewed (the config only names the path)
grafana-hostcert-fingerprint:
  cmd.run:
    - name: openssl x509 -noout -fingerprint -sha256 -in /etc/ssl/certs/{{ grains['id'] }}.cert.pem > /var/lib/grafana/hostcert.fingerprint
    - onlyif: test -f /etc/ssl/certs/{{ grains['id'] }}.cert.pem
    - unless: openssl x509 -noout -fingerprint -sha256 -in /etc/ssl/certs/{{ grains['id'] }}.cert.pem | cmp -s - /var/lib/grafana/hostcert.fingerprint
    - require:
      - pkg: grafana
    - watch_in:
      - service: grafana

#
# Plugins

# unzip is needed by archive.extracted below
grafana-plugin-dependencies:
  pkg.installed:
    - name: unzip

# Unsigned plugin from G-Core (CDN/DNS/FastEdge/WAAP stats), version 2.0.1,
# from https://github.com/G-Core/gcore-stats-datasource-plugin/tree/main/release
grafana-gcore-stats-datasource-plugin:
  archive.extracted:
    - name: /var/lib/grafana/plugins
    - source: https://raw.githubusercontent.com/G-Core/gcore-stats-datasource-plugin/cd0a52227a/release/gcore-stats-datasource-plugin.zip
    - source_hash: sha256=d2c5d22e20563363435833afe9da26715c8319c3d507fe318cfcf37987a4eff0
    - archive_format: zip
    - user: grafana
    - group: grafana
    - trim_output: True
    - require:
      - pkg: grafana
      - pkg: grafana-plugin-dependencies
    - watch_in:
      - service: grafana

# Akvorado data source, signed release from the Grafana catalog (also replaces an older unsigned build);
# bump version and sha256 together
grafana-akvorado-datasource-plugin:
  archive.extracted:
    - name: /var/lib/grafana/plugins
    - source: https://grafana.com/api/plugins/ovhcloud-akvorado-datasource/versions/2.0.2/download
    - source_hash: sha256=83851473c3fd142655d16fc91d3841b0358bbccd190daa9365326df84d5a2f67
    - source_hash_update: True
    - archive_format: zip
    - enforce_toplevel: True
    - clean: True
    - user: grafana
    - group: grafana
    - trim_output: True
    - require:
      - pkg: grafana
      - pkg: grafana-plugin-dependencies
    - watch_in:
      - service: grafana
{% endif %}
