###
# nebula
###

{%- from "nebula-meet/map.jinja" import nebula with context %}
{% if nebula.enabled %}
{%- set local_pki = nebula.pki.get('mode', 'legacy') == 'local' %}
{%- set cert_name = 'host' if local_pki else grains['id'] %}
{%- set ca_files = [] %}
{%- for ca in nebula.pki.cas %}
{%- do ca_files.append("nebula-meet/cert/" ~ ca) %}
{%- endfor %}
{%- set crt_files = [] %}
{%- for v in nebula.pki.cert_versions %}
{%- do crt_files.append("nebula-meet/cert/" ~ ("new/" if local_pki else "") ~ ("" if v == 1 else "v" ~ v ~ "/") ~ grains["id"] ~ ".crt") %}
{%- endfor %}

include:
  - nebula.install
  - nebula-meet.key

/etc/nebula-meet/ca.crt:
  file.managed:
    - source: salt://nebula/files/bundle.pem.jinja
    - template: jinja
    - context:
        files: {{ ca_files | tojson }}
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"

/etc/nebula-meet/{{ cert_name }}.crt:
  file.managed:
    - source: salt://nebula/files/bundle.pem.jinja
    - template: jinja
    - context:
        files: {{ crt_files | tojson }}
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"

{% if not local_pki %}
/etc/nebula-meet/{{ grains['id'] }}.key:
  file.managed:
    - source: salt://nebula-meet/cert/{{ grains['id'] }}.key
    - makedirs: True
    - user: root
    - group: root
    - mode: "0640"
    - show_changes: False  # never print the private key
{% endif %}

{% if nebula.loophole.enabled %}
generate_ssh_host_ed25519_key:
  cmd.run:
    - name: ssh-keygen -t ed25519 -q -N "" -f /etc/nebula-meet/ssh_host_ed25519_key
    - unless: test -f /etc/nebula-meet/ssh_host_ed25519_key
    - require_in:
        - file: /etc/nebula-meet/config.yml
{% endif %}

/etc/nebula-meet/config.yml:
  file.managed:
    - source:
      - salt://nebula-meet/files/{{ grains['id'] }}-config.yml.jinja
      - salt://nebula-meet/files/config.yml.jinja
    - makedirs: True
    - template: jinja
    - user: root
    - group: root
    - mode: "0644"
    - require:
        - file: /etc/nebula-meet/ca.crt
        - file: /etc/nebula-meet/{{ cert_name }}.crt
        - file: /etc/nebula-meet/{{ cert_name }}.key

systemd-reload-nebula-meet:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: nebula-meet-service-file

nebula-meet-service-file:
  file.managed:
    - source: salt://nebula-meet/files/nebula.service
    - name: /etc/systemd/system/nebula-meet.service
    - require:
        - file: /etc/nebula-meet/config.yml

# validate config before service start/restart (package upgrade or unit change) or SIGHUP reload (config.yml or PKI changes)
nebula-meet-config-test:
  cmd.run:
    - name: /usr/bin/nebula -test -config /etc/nebula-meet/config.yml
    - onchanges:
        - file: /etc/nebula-meet/config.yml
        - file: /etc/nebula-meet/ca.crt
        - file: /etc/nebula-meet/{{ cert_name }}.crt
        - file: /etc/nebula-meet/{{ cert_name }}.key
        - pkg: nebula-pkg

nebula-meet-service:
  service.running:
    - enable: True
    - name: nebula-meet
    - require:
        - file: nebula-meet-service-file
        - file: /etc/nebula-meet/config.yml
        - file: /etc/nebula-meet/ca.crt
        - file: /etc/nebula-meet/{{ cert_name }}.crt
        - file: /etc/nebula-meet/{{ cert_name }}.key
        - pkg: nebula-pkg
        - cmd: nebula-meet-config-test
    - watch:
        - cmd: systemd-reload-nebula-meet
        - pkg: nebula-pkg

{#- config.yml, CA bundle, cert and key are re-read on SIGHUP without dropping tunnels; package upgrades and unit changes still restart #}
nebula-meet-reload:
  cmd.run:
    - name: /usr/bin/nebula -test -config /etc/nebula-meet/config.yml && systemctl reload nebula-meet
    - onchanges:
        - file: /etc/nebula-meet/config.yml
        - file: /etc/nebula-meet/ca.crt
        - file: /etc/nebula-meet/{{ cert_name }}.crt
        - file: /etc/nebula-meet/{{ cert_name }}.key
    # skip right after a restart in the same run: the fresh process has read the files, and a SIGHUP during startup leaves nebula1 down
    - unless: test $(( $(date +%s) - $(date -d "$(systemctl show nebula-meet -p ActiveEnterTimestamp --value)" +%s) )) -lt 60
    - require:
        - service: nebula-meet-service

{#- a SIGHUP or restart can leave the tun down (lighthouse01 11.12.2026); bring it up if it is down #}
nebula-meet-tun-up:
  cmd.run:
    - name: ip link set {{ nebula.interface }} up
    - unless: ip -br link show {{ nebula.interface }} | grep -qw UP
    - require:
        - service: nebula-meet-service
        - cmd: nebula-meet-reload

{#- the nebula package ships a default nebula.service without config; keep it off unless the main nebula state is used #}
{%- from "nebula/map.jinja" import nebula as nebula_main with context %}
{% if not nebula_main.enabled %}
nebula-default-unit-dead:
  service.dead:
    - name: nebula
    - enable: False
    - require:
      - pkg: nebula-pkg

nebula-default-unit-masked:
  service.masked:
    - name: nebula
    - require:
      - service: nebula-default-unit-dead
{% endif %}

{% else %}
{# remove old config to allow migration to new file destination #}
/etc/nebula-meet/ca.crt:
  file.absent
/etc/nebula-meet/{{ grains['id'] }}.crt:
  file.absent
/etc/nebula-meet/{{ grains['id'] }}.key:
  file.absent
/etc/nebula-meet/config.yml:
  file.absent
/etc/systemd/system/nebula-meet.service:
  file.absent

{% endif %}