{% set gateway = 'nextgen-gateway' in (salt['pillar.get']('netbox:role:name') or '') %}
{% if 'vlan3' in grains['hwaddr_interfaces'] or 'guardian' in grains.id or grains.id.endswith('.meet.ffmuc.net') or gateway %}
fail2ban-pkg:
  pkg.latest:
    - name: fail2ban

{% if 'guardian' in grains.id %}
# Debian 13 defaults to banaction=nftables, the guardians have iptables only
fail2ban-banaction:
  file.managed:
    - name: /etc/fail2ban/jail.d/zz-banaction.local
    - contents: |
        [DEFAULT]
        banaction = iptables-multiport
        banaction_allports = iptables-allports
        # never ban the management paths (Nebula, guardian LANs)
        ignoreip = 127.0.0.1/8 ::1 10.8.0.0/23 10.80.248.0/24
    - mode: '0644'
    - require:
      - pkg: fail2ban-pkg
    - watch_in:
      - service: fail2ban-service
{% elif gateway %}
# Gateway rules come from iptables-restore; the iptables state stops/starts fail2ban around the reload
{% set interfaces = salt['pillar.get']('netbox:interfaces', {}) %}
{% set internal_nets = [] %}
{% for iface in salt['pillar.get']('netbox:config_context:network:gateway', []) %}
{% for ip in interfaces.get(iface, {}).get('ipaddresses', []) %}
{% do internal_nets.append(ip['address']) %}
{% endfor %}
{% endfor %}
fail2ban-banaction:
  file.managed:
    - name: /etc/fail2ban/jail.d/zz-banaction.local
    - contents: |
        [DEFAULT]
        banaction = iptables-multiport
        banaction_allports = iptables-allports
        # never ban the management paths (Nebula, internal gateway VLANs)
        ignoreip = 127.0.0.1/8 ::1 10.8.0.0/23{% for net in internal_nets %} {{ net }}{% endfor %}

    - mode: '0644'
    - require:
      - pkg: fail2ban-pkg
    - watch_in:
      - service: fail2ban-service
{% endif %}

fail2ban-service:
  service.running:
    - name: fail2ban
    - enable: true
    # restart, not reload: a reload with a changed banaction drops the jail's actions
    - require:
      - pkg: fail2ban-pkg
{% endif %}
