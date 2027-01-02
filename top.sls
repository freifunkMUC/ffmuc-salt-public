{#- Web frontends: nginx and dnsdist are opt-in per host (grains highstate_nginx, highstate_dnsdist) and reach one
    node per site and day, only while the other node of the site answers HTTPS, DNS and DoT (03/04, 05/06 pairs).
    The grain highstate_hold: True keeps a node out. The probe cannot see a drain, so hold both nodes of a
    site while one is drained. None of this applies to a manual `state.apply <sls>`. #}
{%- set frontend_partner = {
  'webfrontend03.in.ffmuc.net': 'webfrontend04',
  'webfrontend04.in.ffmuc.net': 'webfrontend03',
  'webfrontend05.in.ffmuc.net': 'webfrontend06',
  'webfrontend06.in.ffmuc.net': 'webfrontend05',
} %}
{%- set frontend_apply = False %}
{#- 03 and 05 on even days of the year, 04 and 06 on odd ones #}
{%- if grains.id in frontend_partner and (grains.get('highstate_nginx') or grains.get('highstate_dnsdist'))
      and not grains.get('highstate_hold')
      and ((None|strftime('%j'))|int + grains.id[12]|int) % 2 == 1 %}
{%- set peer = frontend_partner[grains.id] ~ '.ext.ffmuc.net' %}
{%- set probe = 'curl -fsS -o /dev/null --max-time 10 --connect-to ffmuc.net:443:' ~ peer ~ ':443 https://ffmuc.net/'
      ~ ' && dig +short +time=3 +tries=2 @' ~ peer ~ ' ffmuc.net SOA | grep -q "^[^;]"'
      ~ ' && dig +tls +short +time=3 +tries=2 @' ~ peer ~ ' ffmuc.net SOA | grep -q "^[^;]"' %}
{%- set frontend_apply = salt['cmd.retcode'](probe, python_shell=True, ignore_retcode=True) == 0 %}
{%- endif %}
base:
  # Base config for all minions
  '*':
    - bash
    - ca-distrust
    # duplicity was replaced by rustic; drop once all hosts are cleaned up
    - duplicity.remove
    - fail2ban
    - ff_base
    - graylog-sidecar
    - journald
    - locales
    - logrotate
    - mosh
    - motd
    - nebula
    - needrestart
    - plymouth
    - resolv
    - salt-minion
    - screen
    - sudo
    - sysctl
    - systemd-networkd.foreign-routes
    - telegraf
    - timezone
    - tmux
    - unattended-upgrades
    - vim
    # opt-in per host: NetBox tag wazuh-agent
    - wazuh-agent
    - ssh
  '*.in.ffmuc.net':
    - apt
    - certs
    - docker
    - dphys-swapfile
    - rustic
    - grafana
    - icinga2
    - influxdb
    - komodo-periphery
    - kvm
    - ntp
    - snmpd
    - trivy
  'icinga-vie01.in.ffmuc.net,icinga-muc01.in.ffmuc.net,docker05.in.ffmuc.net,docker06.in.ffmuc.net,docker07.in.ffmuc.net,lighthouse01.in.ffmuc.net,metrics.in.ffmuc.net':
    - match: list
    - nebula-meet
  '*.meet.ffmuc.net':
    - nebula-meet
    - certs
    - icinga2
    - jitsi.base
    - jitsi.jibri
    - jitsi.videobridge
  'jicofo*.meet.ffmuc.net':
    - jitsi.prosody
    - jitsi.jicofo
    - jitsi.meet
    - jitsi.nginx
  'call*':
    - jitsi.asterisk
    - jitsi.jigasi
    - jitsi.vosk
  'gw*':
    - nginx.gateway
    - dhcp-server
    - iptables
    # counts only, opt-in per host with grain source_check_count
    - source-check
    - pdns-recursor
    - radvd
    - respondd
    - unified-respondd
    - systemd-networkd
    - wgkex
    # only does something on the gateway with the NetBox tag yanic
    - yanic
  'webfrontend0[3-6].in.ffmuc.net':
    - haproxy
    - dns-auth
    - pdns-recursor
    - github-downloader
    - firmware-signer
    - iptables
    # test=True report of nginx, dnsdist and bird2, applies none of them
    - highstate-drift
{%- if frontend_apply and grains.get('highstate_nginx') %}
    - nginx
{%- endif %}
{%- if frontend_apply and grains.get('highstate_dnsdist') %}
    - dnsdist
{%- endif %}
  'docker0[4-7].in.ffmuc.net':
    - docker-user-firewall
  'docker04.in.ffmuc.net':
    - openldap-group-member
    - dokuwiki-treffen-sync
    - pad-cleanup
  'docker05.in.ffmuc.net':
    - github-mirror
    - cryptpad
    - turn-relay-apply
    - dns-export
  'unifi-os.in.ffmuc.net':
    - unifi-os-server
  'docker07.in.ffmuc.net':
    - akvorado
    - backup-copy
    - bgpalerter
    - keycloak
    - login-fence
    - map-backend
    - tuwunel
    - wazuh-retention
  'gw04.in.ffmuc.net':
    - meshviewer-web
  # Parker gateways (states only with the NetBox role parker-gateway)
  'pgw*.in.ffmuc.net':
    - parker
  'mail01.in.ffmuc.net':
    - crowdsec-firewall-bouncer
    - mailqueue
  'guardian-*.in.ffmuc.net':
    - dhcp-server.guardian
    - dhcp-server.guardian_pxe
    - sflowtool
    - iptables
  'lighthouse01.in.ffmuc.net':
    - iptables
