###
# coturn (upstream container) on turn1/turn2; the Ubuntu package stays installed but masked for rollback.
# Opt-in: nothing happens until the NetBox context jitsi.turn has managed: true; only turn?.meet hosts may run it.
# Firewall: /etc/nftables.conf (turn.firewall); a guarded load (pillar turn_fw_guard) needs a cancel from a new session.
###
{%- from "jitsi/turn/map.jinja" import turn with context %}
{%- if turn.managed %}
{%- if not grains.id.split('.')[0].startswith('turn') %}
{{ salt['test.exception']('jitsi/turn: only for the TURN relays, never for call or jicofo hosts') }}
{%- endif %}
{%- if not turn.secret %}
{{ salt['test.exception']("jitsi/turn: jitsi.turn.secret is empty") }}
{%- endif %}
{%- set tu = salt['user.info']('turnserver') %}
{%- if not tu %}
{{ salt['test.exception']("jitsi/turn: user turnserver missing (the Ubuntu coturn package must stay installed)") }}
{%- endif %}
{%- set image = 'docker.io/coturn/coturn:' ~ turn.version %}
{#- Everything the config template needs is computed here and handed over as context: salt-ssh ships only the
    files a state names, so imports inside the template would be missing on the host. #}
{%- from "jitsi/turn/ranges.jinja" import cidr_range with context %}
{#- the map reads jitsi_role from its caller's context; Salt renders with strict undefined #}
{%- set jitsi_role = 'turn' %}
{%- from "iptables/jitsi_map.jinja" import own_v4, own_v6 with context %}
{%- if (turn.deny_own_prefixes or turn.deny_all_peers) and not turn.allowed_peers %}
{{ salt['test.exception']('jitsi/turn: allowed_peers (the bridges) must be set while own prefixes or all peers are denied') }}
{%- endif %}
{%- set denied_peers = turn.denied_peers_v4 + turn.denied_peers_v6 %}
{%- if turn.deny_all_peers %}
{%- do denied_peers.extend(['0.0.0.0-255.255.255.255', '::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff']) %}
{%- endif %}
{%- if turn.deny_own_prefixes %}
{#- own prefixes as ranges (coturn has no CIDR); the private ones are in the lists above #}
{%- for c in own_v4 + own_v6 if not c.startswith(('10.', '172.', '192.168.')) %}
{%- do denied_peers.append(cidr_range(c) | trim) %}
{%- endfor %}
{%- endif %}
{%- do denied_peers.extend(turn.extra_denied_peers) %}

coturn-ubuntu-pkg:
  pkg.installed:
    - name: coturn

# --- Docker engine from Docker's apt repository; no iptables handling (host networking, nftables below)
/etc/docker/daemon.json:
  file.managed:
    - makedirs: True
    - mode: "0644"
    - contents: |
        {"iptables": false, "ip6tables": false, "bridge": "none", "log-driver": "local", "live-restore": true}
    - watch_in:
      - service: docker

docker-repo-key:
  cmd.run:
    - name: >-
        curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /tmp/docker.asc &&
        gpg --show-keys --with-colons /tmp/docker.asc | grep -q '^fpr:::::::::9DC858229FC7DD38854AE2D88D81803C0EBFCD88:' &&
        install -D -m 0644 /tmp/docker.asc /etc/apt/keyrings/docker.asc; rc=$?; rm -f /tmp/docker.asc; exit $rc
    - creates: /etc/apt/keyrings/docker.asc

docker-repo:
  file.managed:
    - name: /etc/apt/sources.list.d/docker.sources
    - mode: "0644"
    - contents: |
        Types: deb
        URIs: https://download.docker.com/linux/ubuntu
        Suites: {{ grains.oscodename }}
        Components: stable
        Architectures: amd64
        Signed-By: /etc/apt/keyrings/docker.asc
    - require:
      - cmd: docker-repo-key

docker-pkgs:
  pkg.installed:
    - pkgs:
      - docker-ce
      - docker-ce-cli
      - containerd.io
    - refresh: True
    - require:
      - file: docker-repo
      - file: /etc/docker/daemon.json

docker:
  service.running:
    - enable: True
    - require:
      - pkg: docker-pkgs

coturn-image:
  cmd.run:
    - name: docker pull {{ image }}
    - unless: docker image inspect {{ image }}
    - require:
      - service: docker

# --- configuration (secret inside: no diffs in the job output)
/etc/turnserver.conf:
  file.managed:
    - source: salt://jitsi/turn/turnserver.conf.jinja
    - template: jinja
    - context:
        turn: {{ turn | json }}
        denied_peers: {{ denied_peers | json }}
    - user: root
    - group: turnserver
    - mode: "0640"
    - show_changes: False
    - require:
      - pkg: coturn-ubuntu-pkg
    - watch_in:
      - service: coturn-upstream

/etc/coturn/tls:
  file.directory:
    - makedirs: True
    - user: root
    - group: turnserver
    - mode: "0750"
    - require:
      - pkg: coturn-ubuntu-pkg

# turnserver cannot read /etc/letsencrypt/live (0700): copy after every renewal
/etc/letsencrypt/renewal-hooks/deploy/50-coturn.sh:
  file.managed:
    - makedirs: True
    - mode: "0755"
    - contents: |
        #!/bin/sh
        # Managed by Salt (jitsi/turn). coturn runs as turnserver and cannot read
        # /etc/letsencrypt/live (0700): copy fullchain and key into /etc/coturn/tls.
        set -eu
        d=${RENEWED_LINEAGE:-}
        if [ -z "$d" ]; then for d in /etc/letsencrypt/live/*/; do [ -f "$d/fullchain.pem" ] && break; done; fi
        install -o root -g turnserver -m 0640 "$d/fullchain.pem" /etc/coturn/tls/fullchain.pem
        install -o root -g turnserver -m 0640 "$d/privkey.pem" /etc/coturn/tls/privkey.pem
        if [ -n "${RENEWED_LINEAGE:-}" ]; then systemctl restart coturn-upstream; fi

coturn-tls-first-copy:
  cmd.run:
    - name: /etc/letsencrypt/renewal-hooks/deploy/50-coturn.sh
    - creates: /etc/coturn/tls/privkey.pem
    - require:
      - file: /etc/letsencrypt/renewal-hooks/deploy/50-coturn.sh
      - file: /etc/coturn/tls

/etc/sysctl.d/60-turn-udp.conf:
  file.managed:
    - mode: "0644"
    - contents: |
        # managed by Salt (jitsi/turn)
{%- for k, v in turn.sysctl.items() %}
        {{ k }} = {{ v }}
{%- endfor %}

coturn-sysctl:
  cmd.run:
    - name: sysctl -q -p /etc/sysctl.d/60-turn-udp.conf
    - onchanges:
      - file: /etc/sysctl.d/60-turn-udp.conf

# --- unit
/etc/systemd/system/coturn-upstream.service:
  file.managed:
    - mode: "0644"
    - contents: |
        # Managed by Salt (jitsi/turn). Upstream coturn container; the Ubuntu coturn.service is masked.
        [Unit]
        Description=coturn (upstream container)
        After=docker.service network-online.target
        Wants=docker.service
        StartLimitIntervalSec=0
        [Service]
        Restart=always
        RestartSec=3
        ExecStartPre=-/usr/bin/docker rm -f coturn
        ExecStart=/usr/bin/docker run --rm --name coturn --network host \
          --user {{ tu.uid }}:{{ tu.gid }} --read-only --cap-drop ALL --cap-add NET_BIND_SERVICE \
          --log-driver local --log-opt max-size=10m --log-opt max-file=2 \
          -v /etc/turnserver.conf:/etc/turnserver.conf:ro -v /etc/coturn/tls:/etc/coturn/tls:ro -v /run/systemd/journal/dev-log:/dev/log \
          {{ image }} -c /etc/turnserver.conf --log-file=stdout
        ExecStop=-/usr/bin/docker stop -t 10 coturn
        [Install]
        WantedBy=multi-user.target

coturn-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/coturn-upstream.service

# Ubuntu unit stopped and masked; the container takes over its ports
coturn-ubuntu-masked:
  cmd.run:
    - name: systemctl stop coturn; systemctl mask coturn
    - unless: test "$(systemctl is-enabled coturn 2>/dev/null)" = masked
    - require:
      - pkg: coturn-ubuntu-pkg

coturn-upstream:
  service.running:
    - enable: True
    - require:
      - cmd: coturn-image
      - cmd: coturn-ubuntu-masked
      - cmd: coturn-daemon-reload
      - cmd: coturn-tls-first-copy
      - file: /etc/turnserver.conf
    - watch:
      - file: /etc/systemd/system/coturn-upstream.service
      - cmd: coturn-image
{%- set fw = turn.firewall %}
{%- if fw.managed %}
{%- set bgp = fw.bgp_peers.get(grains.id) %}
{%- if not bgp or not bgp.v4 or not bgp.v6 or not fw.ssh_allow_v4 or not fw.ssh_allow_v6 %}
{{ salt['test.exception']('jitsi/turn: firewall needs bgp_peers for ' ~ grains.id ~ ' and SSH sources (lock-out protection)') }}
{%- endif %}
# --- firewall
nftables:
  pkg.installed: []
  service.enabled:
    - require:
      - pkg: nftables

/etc/nftables.conf:
  file.managed:
    - source: salt://jitsi/turn/nftables.conf.jinja
    - template: jinja
    - context:
        turn: {{ turn | json }}
        fw: {{ fw | json }}
        bgp: {{ bgp | json }}
    - mode: "0644"
    - check_cmd: /usr/sbin/nft -c -f
    - require:
      - pkg: nftables

# dead-man switch on a guarded run: the caller cancels turn-fw-revert.timer from a new SSH session
{%- set nft_load %}
set -e
{%- if salt['pillar.get']('turn_fw_guard', False) %}
systemctl stop turn-fw-revert.timer turn-fw-revert.service 2>/dev/null || true
systemctl reset-failed turn-fw-revert.service 2>/dev/null || true
systemd-run --unit=turn-fw-revert --on-active={{ fw.revert_seconds }}s /usr/sbin/nft flush ruleset
{%- endif %}
/usr/sbin/nft -f /etc/nftables.conf
{%- endset %}
turn-nftables-load:
  cmd.run:
    - name: {{ nft_load | json }}
    - shell: /bin/bash
    - onchanges:
      - file: /etc/nftables.conf

# a load that failed after the file changed is retried on the next run
turn-nftables-loaded:
  cmd.run:
    - name: {{ nft_load | json }}
    - shell: /bin/bash
    - unless: /usr/sbin/nft list table inet turnfw
    - require:
      - file: /etc/nftables.conf
      - cmd: turn-nftables-load
{%- endif %}
{%- endif %}
