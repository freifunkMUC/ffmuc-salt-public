{#- NAT64 per pgw. Each pgw needs its own pool4: the NAT64 state is on one pgw only.
    Default: private pool4, the uplink SNAT (iptables) gives the public address.
    4 addresses give 4x the ports for the BIB. The netns keeps the first host address. #}
{%- set nat64_pool4 = salt['pillar.get']('netbox:config_context:network:nat64_ipv4', '10.80.64.0/30') %}
{%- if '/' not in nat64_pool4 %}{% set nat64_pool4 = nat64_pool4 ~ '/32' %}{% endif %}
{%- if nat64_pool4.endswith('/32') %}
{%- set nat64_pool4_address = nat64_pool4.split('/')[0] %}
{%- else %}
{%- set nat64_pool4_address = (nat64_pool4 | network_hosts)[0] %}
{%- endif %}
{%- set nat64_ipv6 = salt['pillar.get']('netbox:config_context:network:nat64_ipv6', 'fd00::64:64') %}
{#- The broker gives the nodes a tunnel MTU of 1375 (wgkex). The node CLAT drops
    IPv6 fragments, so Jool must fragment only above the tunnel MTU (default 1280). #}
{%- set lowest_ipv6_mtu = salt['pillar.get']('netbox:config_context:parker:tunnel_mtu', 1375) %}
{#- jool-dkms with a fix for UDP checksum 0 when Jool fragments (freifunkMUC/site-ffm#1070).
    Built from the Ubuntu source package with one patch. Hold it, so apt does not replace it.
    Remove this when the fix is in a released Jool package. Bump the file name and source_hash together.
    The new module is used only after a module reload or a reboot: Salt does not reload it. #}
{%- set jool_dkms_deb = 'jool-dkms_4.1.15-1+ffmuc1_all.deb' %}
/var/cache/salt-pkgs/{{ jool_dkms_deb }}:
  file.managed:
    - source: https://apt.ffmuc.net/{{ jool_dkms_deb | replace('+', '%2B') }}
    - source_hash: sha256=064d1a22fd4e099384534529b482de46113359b1a70f7f91dd622a1bbac7973d
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"

jool-dkms:
  pkg.installed:
    - sources:
      - jool-dkms: /var/cache/salt-pkgs/{{ jool_dkms_deb }}
    - hold: True
    - require:
      - file: /var/cache/salt-pkgs/{{ jool_dkms_deb }}

jool-packages:
  pkg.installed:
    - names:
      - jool-tools
    - require:
      - pkg: jool-dkms

jool-config:
  file.managed:
    - source: salt://parker/plat/jool.conf.j2
    - name: /etc/jool/jool.conf
    - mode: "0644"
    - makedirs: True
    - template: jinja
    - context:
        nat64_pool4: {{ nat64_pool4 }}
        lowest_ipv6_mtu: {{ lowest_ipv6_mtu }}
    - require:
      - pkg: jool-packages

jool-script:
  file.managed:
    - source: salt://parker/plat/setup-jool.sh.j2
    - name: /usr/local/sbin/setup-jool.sh
    - mode: "0755"
    - template: jinja
    - context:
        nat64_ipv6: {{ nat64_ipv6 }}
        nat64_pool4: {{ nat64_pool4 }}
        nat64_pool4_address: {{ nat64_pool4_address }}

{#- jool-tools ships its own jool.service (Jool in the init namespace, without setup-jool.sh).
    Load our unit before the start, or systemd starts the packaged one. #}
jool-unit:
  file.managed:
    - source: salt://parker/plat/jool.service
    - name: /etc/systemd/system/jool.service
    - mode: "0644"

jool-daemon-reload:
  module.run:
    - service.systemctl_reload: []
    - onchanges:
      - file: jool-unit

{#- No reload: the oneshot unit has no ExecReload. A restart rebuilds the namespace. #}
jool-service:
  service.running:
    - name: jool
    - enable: True
    - watch:
      - file: jool-config
      - file: jool-script
      - file: jool-unit
    - require:
      - pkg: jool-packages
      - file: jool-config
      - file: jool-script
      - file: jool-unit
      - module: jool-daemon-reload
