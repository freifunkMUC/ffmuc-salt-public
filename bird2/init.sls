{#- bird.conf.jinja2 indexes the NetBox interfaces and uplink_vlan without defaults; render nothing on hosts without them. #}
{%- if salt['pillar.get']('netbox:interfaces') and salt['pillar.get']('netbox:config_context:network:uplink_vlan') %}
include:
    - systemd-networkd

install_bird2:
    pkg.installed:
        - name: bird2

bird:
    service.running:
        - enable: True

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
        - watch_in:
            - cmd: bird2_configure
        - mode: "0644"
        - user: root
        - group: bird

{%- endif %}{# interfaces and uplink_vlan #}
