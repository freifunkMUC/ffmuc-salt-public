### Logrotate rules
/etc/logrotate.d/rsyslog:
  file.managed:
    - source: salt://logrotate/rsyslog

{%- set role = salt['pillar.get']('netbox:role:name', '') or '' %}
{% if 'docker' in role %}
# Traefik access log: kept on the host (not under /var/log, which graylog-sidecar ships)
/srv/docker/traefik/logs:
  file.directory:
    - user: root
    - group: root
    - mode: "0700"
    - makedirs: True

/etc/logrotate.d/traefik-access:
  file.managed:
    - source: salt://logrotate/traefik-access
{% endif %}

{#- cloud-init 26.x moved its rule to cloud-init-base; the old conffile stays on upgraded hosts and logrotate
    then fails on the duplicate log entries #}
/etc/logrotate.d/cloud-init:
  file.absent:
    - onlyif:
      - test -f /etc/logrotate.d/cloud-init-base
