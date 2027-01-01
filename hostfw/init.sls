{#- Host firewall for the VPN, Docker, UniFi OS and mail hosts: an own chain HOST-INPUT, loaded with --noflush.
    Docker, wg-access-server and CrowdSec build their own chains, and a full iptables-restore would drop them mid-run,
    so this state never touches /etc/iptables/rules.v4. Applied by hand, one host at a time (not in top.sls):
      salt <host> state.apply hostfw
    `enforce` rejects what no rule allows, `log` only logs it (kernel log prefix `hostfw-reject`). The default is
    `enforce` on the VPN hosts, so a plain run does not undo them, and `log` everywhere else; NetBox context
    `hostfw:mode` keeps a host on `enforce`. Before that, log for a while: conntrack sees connections that already
    existed as NEW until the host sends once. The policy stays ACCEPT, so a failed load locks nobody out. #}
{% set profile = {'rw-vpn': 'vpn', 'docker': 'docker', 'unifi-os': 'unifi', 'mail': 'mail'}.get(grains.id.split('.')[0].rstrip('0123456789'))
     if grains.id.endswith('.in.ffmuc.net') else None %}
{% set mode = salt['pillar.get']('hostfw_mode',
     salt['pillar.get']('netbox:config_context:hostfw:mode', 'enforce' if profile == 'vpn' else 'log')) %}
{#- VPN clients towards the management network (FORWARD): `log` only logs (`hostfw-fwd-reject`), `enforce` rejects #}
{% set forward_mode = salt['pillar.get']('hostfw_forward_mode', 'log') %}
{% set mgmt_v4 = '10.80.248.0/24' %}
{% set uplink_iface = salt['pillar.get']('netbox:config_context:network:uplink_vlan:interface') %}
{#- The uplink router is the only BGP neighbour, one per site (AS 212567); the gateways do not peer here. #}
{% set uplinks = {
     'vlan101': {'v4': '172.31.0.0/16', 'v6': '2001:678:e68:fff0::/64'},
     'vlan102': {'v4': '172.31.0.0/16', 'v6': '2001:678:ed0:fff0::/64'},
   } %}
{% set uplink = uplinks.get(uplink_iface) %}
{#- Komodo Periphery is polled from docker06 only #}
{% set komodo_v4 = '10.8.0.15' %}
{#- The Icinga master that polls these two; the second master sits on an overlay they do not have. #}
{% set icinga_master_v4 = '10.8.0.43' %}
{#- The same master on the management network, from where it polls some agents #}
{% set icinga_mgmt_v4 = '10.80.248.43' %}

{% if profile and mode in ('log', 'enforce') and (profile != 'vpn' or (uplink and forward_mode in ('log', 'enforce'))) %}

hostfw_pkgs:
  pkg.installed:
    - name: iptables

{% for family in ('v4', 'v6') %}
/etc/iptables/hostfw.{{ family }}:
  file.managed:
    - source: salt://hostfw/files/{{ 'rw-vpn_hostfw.' ~ family if profile == 'vpn' else 'host_hostfw' }}.jinja
    - template: jinja
    - user: root
    - group: root
    - mode: '0644'
    - makedirs: True
    - backup: '.bak'
    - check_cmd: /usr/sbin/ip{{ '6' if family == 'v6' else '' }}tables-restore --test --noflush
    - context:
        mode: {{ mode }}
{%- if profile != 'vpn' %}
        family: {{ family }}
        profile: {{ profile }}
        mgmt_v4: {{ mgmt_v4 }}
        icinga_mgmt_v4: {{ icinga_mgmt_v4 }}
{%- else %}
        uplink_iface: {{ uplink_iface }}
        uplink_v4: {{ uplink['v4'] }}
        uplink_v6: {{ uplink['v6'] }}
        komodo_v4: {{ komodo_v4 }}
        forward_mode: {{ forward_mode }}
        mgmt_v4: {{ mgmt_v4 }}
        icinga_master_v4: {{ icinga_master_v4 }}
{%- endif %}
    - require:
      - pkg: hostfw_pkgs
{% endfor %}

{#- Loads the chain and hangs it into INPUT. After netfilter-persistent and Docker, because both write the
    table at boot; --noflush keeps their chains. ExecStop takes the jump out again, never the other chains. #}
/etc/systemd/system/hostfw.service:
  file.managed:
    - contents: |
        # Managed with Salt
        [Unit]
        Description=Host firewall (chain HOST-INPUT)
        After=netfilter-persistent.service docker.service
        Wants=network-online.target

        [Service]
        Type=oneshot
        RemainAfterExit=yes
        ExecStart=/bin/sh -c '/usr/sbin/iptables-restore --noflush /etc/iptables/hostfw.v4 && /usr/sbin/ip6tables-restore --noflush /etc/iptables/hostfw.v6'
        ExecStart=/bin/sh -c '/usr/sbin/iptables -C INPUT -j HOST-INPUT 2>/dev/null || /usr/sbin/iptables -I INPUT 1 -j HOST-INPUT'
        ExecStart=/bin/sh -c '/usr/sbin/ip6tables -C INPUT -j HOST-INPUT 2>/dev/null || /usr/sbin/ip6tables -I INPUT 1 -j HOST-INPUT'
{%- if profile == 'vpn' %}
        ExecStart=/bin/sh -c '/usr/sbin/iptables -C FORWARD -j HOST-FORWARD 2>/dev/null || /usr/sbin/iptables -I FORWARD 1 -j HOST-FORWARD'
{%- endif %}
        ExecStop=-/bin/sh -c '/usr/sbin/iptables -D INPUT -j HOST-INPUT; /usr/sbin/ip6tables -D INPUT -j HOST-INPUT'
{%- if profile == 'vpn' %}
        ExecStop=-/usr/sbin/iptables -D FORWARD -j HOST-FORWARD
{%- endif %}

        [Install]
        WantedBy=multi-user.target

hostfw_service:
  service.running:
    - name: hostfw
    - enable: True
    - require:
      - file: /etc/systemd/system/hostfw.service
      - file: /etc/iptables/hostfw.v4
      - file: /etc/iptables/hostfw.v6

{#- A changed rule set is flushed into the same chain; the jump and every other chain stay as they are. #}
hostfw_reload:
  cmd.run:
    - name: |
        /usr/sbin/iptables -F HOST-INPUT
        /usr/sbin/ip6tables -F HOST-INPUT
        /usr/sbin/iptables-restore --noflush /etc/iptables/hostfw.v4
{%- if profile == 'vpn' %}
        /usr/sbin/iptables -C FORWARD -j HOST-FORWARD 2>/dev/null || /usr/sbin/iptables -I FORWARD 1 -j HOST-FORWARD
{%- endif %}
        /usr/sbin/ip6tables-restore --noflush /etc/iptables/hostfw.v6
    - onchanges:
      - file: /etc/iptables/hostfw.v4
      - file: /etc/iptables/hostfw.v6
    - require:
      - service: hostfw_service

{% if profile == 'vpn' %}
{#- rw-vpn01 still loads a rules.v4/.v6 pair from 2024 at every boot, which would flush this chain.
    The files hold only chains that dockerd and wg-access-server create themselves; they are kept, not deleted. #}
{% for family in ('v4', 'v6') %}
{% if salt['file.file_exists']('/etc/iptables/rules.' ~ family) %}
hostfw_stale_rules_{{ family }}:
  file.rename:
    - name: /root/iptables-rules.{{ family }}.2024
    - source: /etc/iptables/rules.{{ family }}
    - require_in:
      - service: hostfw_service
{% endif %}
{% endfor %}

netfilter_persistent_off:
  service.dead:
    - name: netfilter-persistent
    - enable: False
    - onlyif: systemctl list-unit-files netfilter-persistent.service --no-legend | grep -q netfilter-persistent
{% endif %}

{% else %}

hostfw_not_for_this_host:
  test.fail_without_changes:
    - name: "hostfw: no rule set for this host, no uplink VLAN in the NetBox context (VPN hosts), or a mode that is neither log nor enforce"

{% endif %}
