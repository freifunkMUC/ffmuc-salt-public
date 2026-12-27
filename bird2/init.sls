{#- bird.conf.jinja2 indexes the NetBox interfaces and uplink_vlan without defaults; render nothing on hosts without them. #}
{#- freifunk-transit keeps its hand-written bird.conf until the partner sessions are templated. #}
{%- if salt['pillar.get']('netbox:interfaces') and salt['pillar.get']('netbox:config_context:network:uplink_vlan')
      and salt['pillar.get']('netbox:role:name') != 'freifunk-transit' %}
include:
    - systemd-networkd

install_bird2:
    pkg.installed:
        - name: bird2

bird:
    service.running:
        - enable: True

# only when bird.conf changed, so an unchanged host reports nothing pending
bird2_configure:
  cmd.run:
    - name: /usr/sbin/birdc configure

/etc/bird:
  file.directory:
    - mode: "0750"
    - user: bird
    - group: bird
    - require:
      - pkg: install_bird2

{%- set dns_health = salt['pillar.get']('netbox:config_context:bird2:dns_health', {}) %}
{%- set dns_health_on = dns_health.get('enabled', False) and 'dnsdist' in salt['pillar.get']('netbox:tag_list', []) %}
{%- if dns_health_on %}
# Include file of bird.conf; replace: False so a highstate never undoes a withdrawal made by the timer.
/etc/bird/dns-anycast-withdrawn.conf:
    file.managed:
        - contents: "define DNS_ANYCAST_WITHDRAWN = false;"
        - replace: False
        - mode: "0644"
        - user: root
        - group: bird
        - require:
            - file: /etc/bird
        - require_in:
            - file: bird2_config
{%- endif %}

bird2_config:
    file.managed:
        - name: /etc/bird/bird.conf
        - source: salt://bird2/files/bird.conf.jinja2
        - template: jinja
        # a config bird cannot parse never replaces the running one
        - check_cmd: /usr/sbin/bird -p -c
        - require:
            - file: /etc/bird
            - service: systemd-networkd
        - require_in:
            - service: bird
        - onchanges_in:
            - cmd: bird2_configure
        - mode: "0644"
        - user: root
        - group: bird


{%- if dns_health_on %}
dns-anycast-health-dig:
    pkg.installed:
        - name: bind9-dnsutils

/usr/local/sbin/dns-anycast-health:
    file.managed:
        - source: salt://bird2/files/dns-anycast-health
        - mode: "0755"

/etc/systemd/system/dns-anycast-health.service:
    file.managed:
        - source: salt://bird2/files/dns-anycast-health.service.jinja
        - template: jinja
        - context:
            cfg: {{ dns_health | json }}

/etc/systemd/system/dns-anycast-health.timer:
    file.managed:
        - source: salt://bird2/files/dns-anycast-health.timer

dns-anycast-health-daemon-reload:
    cmd.run:
        - name: systemctl --system daemon-reload
        - onchanges:
            - file: /etc/systemd/system/dns-anycast-health.service
            - file: /etc/systemd/system/dns-anycast-health.timer

dns-anycast-health.timer:
    service.running:
        - enable: True
        - require:
            - cmd: dns-anycast-health-daemon-reload
            - file: /usr/local/sbin/dns-anycast-health
            - pkg: dns-anycast-health-dig
            - file: bird2_config
        - watch:
            - file: /etc/systemd/system/dns-anycast-health.timer
{%- else %}
# Switched off (or never on): stop the timer and let bird.conf announce again (no include, no reject).
dns-anycast-health-off:
    service.dead:
        - name: dns-anycast-health.timer
        - enable: False
        - onlyif: test -f /etc/systemd/system/dns-anycast-health.timer
{%- endif %}{# dns_health_on #}
{%- endif %}{# interfaces and uplink_vlan #}
