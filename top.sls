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
  'icinga-vie01.in.ffmuc.net,docker05.in.ffmuc.net,docker06.in.ffmuc.net,docker07.in.ffmuc.net,lighthouse01.in.ffmuc.net,metrics.in.ffmuc.net':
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
    - iptables
    # test=True report of nginx, dnsdist and bird2, applies none of them
    - highstate-drift
  'docker0[4-7].in.ffmuc.net':
    - docker-user-firewall
  'docker04.in.ffmuc.net':
    - openldap-group-member
    - dokuwiki-treffen-sync
  'docker05.in.ffmuc.net':
    - cryptpad
    - turn-relay-apply
  'unifi-os.in.ffmuc.net':
    - unifi-os-server
  'docker07.in.ffmuc.net':
    - akvorado
    - bgpalerter
    - keycloak
    - map-backend
    - tuwunel
    - wazuh-retention
  'gw04.in.ffmuc.net':
    - meshviewer-web
  # Parker gateways (states only with the NetBox role parker-gateway)
  'pgw*.in.ffmuc.net':
    - parker
  'mail01.in.ffmuc.net':
    - mailqueue
  'guardian-*.in.ffmuc.net':
    - dhcp-server.guardian
    - dhcp-server.guardian_pxe
    - sflowtool
    - iptables
  'vpn0*.in.ffmuc.net':
    - wireguard
  'lighthouse01.in.ffmuc.net':
    - iptables
