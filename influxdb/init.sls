#
# influxdb
#
{%- if 'influxdb_server' in salt['pillar.get']('netbox:tag_list', []) %}
influx-db-repo-key2:
  cmd.run:
    - name: "curl -fsSL https://repos.influxdata.com/influxdata-archive.key | gpg --batch --yes --dearmor -o /usr/share/keyrings/influxdb-keyring.gpg.tmp && mv /usr/share/keyrings/influxdb-keyring.gpg.tmp /usr/share/keyrings/influxdb-keyring.gpg"

influx-db-repo2:
  pkgrepo.managed:
    {#- /ubuntu has been inconsistent since 23.11. (Packages.gz hash mismatch); /debian serves the same .debs.
        Back to {{ grains.os | lower }} once InfluxData has fixed /ubuntu. #}
    - name: deb [signed-by=/usr/share/keyrings/influxdb-keyring.gpg] https://repos.influxdata.com/debian stable main
    - file: /etc/apt/sources.list.d/influxdb.list
    - clean_file: True
    - require:
      - cmd: influx-db-repo-key2

{#- package `influxdb` is the 1.x line (2.x is `influxdb2`); pinned so a release is a reviewed PR #}
{#- renovate: datasource=deb depName=influxdb registryUrl=https://repos.influxdata.com/debian?suite=stable&components=main&binaryArch=amd64 versioning=deb #}
{%- set influxdb_version = '1.13.2-1' %}
influxdb-pkg:
  pkg.installed:
    - name: influxdb
    - version: '{{ influxdb_version }}'
    - require:
      - pkgrepo: influx-db-repo2

influxdb:
  service.running:
    - name: influxdb
    - enable: True
    - require:
      - pkg: influxdb-pkg
      - file: /etc/influxdb/influxdb.conf
    - watch:
      - file: /etc/influxdb/influxdb.conf

influxdb-user:
  user.present:
    - name: influxdb
    - system: True
    - groups:
      - ssl-cert
    - require:
      - pkg: influxdb-pkg

/etc/influxdb/influxdb.conf:
  file.managed:
    - source: salt://influxdb/influxdb.conf.tmpl
    - template: jinja
    - require:
      - pkg: influxdb-pkg

# restart influxdb when the host cert gets renewed (the config only names the path)
influxdb-hostcert-fingerprint:
  cmd.run:
    - name: openssl x509 -noout -fingerprint -sha256 -in /etc/ssl/certs/{{ grains['id'] }}.cert.pem > /var/lib/influxdb/hostcert.fingerprint
    - onlyif: test -f /etc/ssl/certs/{{ grains['id'] }}.cert.pem
    - unless: openssl x509 -noout -fingerprint -sha256 -in /etc/ssl/certs/{{ grains['id'] }}.cert.pem | cmp -s - /var/lib/influxdb/hostcert.fingerprint
    - require:
      - pkg: influxdb-pkg
    - watch_in:
      - service: influxdb

# avoid influxdb
/etc/rsyslog.d/influxd.conf:
  file.managed:
    - contents: |
        # Managed by Salt
        # avoid influxdb logs to fill syslog AND daemon.log
        :programname,isequal,"influxd"         /var/log/influxd.log
        & stop

/etc/logrotate.d/influxd.conf:
  file.managed:
    - source: salt://influxdb/logrotate.conf

{% endif %}
