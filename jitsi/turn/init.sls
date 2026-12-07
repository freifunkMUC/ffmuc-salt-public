###
# coturn (upstream container) on turn1/turn2; the Ubuntu package stays installed but masked for rollback.
# Opt-in: nothing happens until the NetBox context jitsi.turn has managed: true; only turn?.meet hosts may run it.
# The nftables ruleset is not managed here (the existing Ansible role owns /etc/nftables.conf until a later change).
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
{%- if turn.deny_own_prefixes and not turn.allowed_peers %}
{{ salt['test.exception']('jitsi/turn: allowed_peers (the bridges) must be set while own prefixes are denied') }}
{%- endif %}
{%- set denied_peers = turn.denied_peers_v4 + turn.denied_peers_v6 %}
{%- if turn.deny_own_prefixes %}
{#- own prefixes as ranges (coturn has no CIDR); the private ones are in the lists above #}
{%- for c in own_v4 + own_v6 if not c.startswith(('10.', '172.', '192.168.')) %}
{%- do denied_peers.append(cidr_range(c) | trim) %}
{%- endfor %}
{%- endif %}
{%- do denied_peers.extend(turn.extra_denied_peers) %}
{#- the config template gets the settings without the ACME token #}
{%- set conf = {} %}
{%- for k, v in turn.items() if k != 'acme' %}
{%- do conf.update({k: v}) %}
{%- endfor %}

coturn-ubuntu-pkg:
  pkg.installed:
    - name: coturn

# --- Docker engine from Docker's apt repository; no iptables handling (host networking, nftables is Ansible's)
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
        turn: {{ conf | json }}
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

{%- if turn.acme.gcore_token %}
{%- set fqdn = grains.id %}
{%- set venv = '/opt/certbot-venv' %}
{%- set hour = 1 + (fqdn.split('.')[0][-1] | int) %}

# --- certificate by DNS-01: certbot with the Gcore plugin in a venv; the Ubuntu certbot (HTTP-01) is switched off.
# Rollback: remove acme.gcore_token, systemctl disable --now certbot-renew.timer, systemctl enable --now certbot.timer
coturn-certbot-venv-pkg:
  pkg.installed:
    - name: python3-venv

# Recreate the venv when certbot no longer imports (e.g. Python changed by a release upgrade)
coturn-certbot-venv:
  cmd.run:
    - name: python3 -m venv --clear {{ venv }}
    - unless: {{ venv }}/bin/python3 -c 'import certbot'
    - require:
      - pkg: coturn-certbot-venv-pkg

coturn-certbot-venv-packages:
  cmd.run:
    - name: >-
        {{ venv }}/bin/pip install --quiet --disable-pip-version-check
        certbot=={{ turn.acme.certbot_version }} certbot-dns-gcore=={{ turn.acme.plugin_version }}
    - unless: >-
        {{ venv }}/bin/python3 -c "from importlib.metadata import version as v; import sys;
        sys.exit(0 if (v('certbot'), v('certbot-dns-gcore')) ==
        ('{{ turn.acme.certbot_version }}', '{{ turn.acme.plugin_version }}') else 1)"
    - require:
      - cmd: coturn-certbot-venv

/etc/letsencrypt/gcore.ini:
  file.managed:
    - user: root
    - group: root
    - mode: "0600"
    - show_changes: False
    - contents: |
        # Managed by Salt (jitsi/turn)
        dns_gcore_apitoken = {{ turn.acme.gcore_token }}

# Once: moves the lineage from HTTP-01 to DNS-01 (a new certificate). Afterwards the timer renews; no expiry
# check here, or a short-lived certificate would be forced anew on every run.
coturn-cert-dns01:
  cmd.run:
    - name: >-
        {{ venv }}/bin/certbot certonly -n --agree-tos -m {{ turn.acme.email }}
        --cert-name {{ fqdn }} -d {{ fqdn }}
        --authenticator dns-gcore --dns-gcore-credentials /etc/letsencrypt/gcore.ini
        --dns-gcore-propagation-seconds={{ turn.acme.propagation_seconds }}
        --preferred-challenges dns --key-type rsa --force-renewal --no-directory-hooks
    - unless: >-
        grep -q '^authenticator = dns-gcore' /etc/letsencrypt/renewal/{{ fqdn }}.conf &&
        test -s /etc/letsencrypt/live/{{ fqdn }}/fullchain.pem
    - require:
      - cmd: coturn-certbot-venv-packages
      - file: /etc/letsencrypt/gcore.ini

# The copy for coturn whenever it differs from the lineage (also after a run that broke off between issuing and
# copying); the restart comes from the watch, once, at the end of the run
coturn-cert-dns01-copy:
  cmd.run:
    - name: /etc/letsencrypt/renewal-hooks/deploy/50-coturn.sh
    - env:
      - RENEWED_LINEAGE: ""
    - unless: >-
        cmp -s /etc/letsencrypt/live/{{ fqdn }}/fullchain.pem /etc/coturn/tls/fullchain.pem &&
        cmp -s /etc/letsencrypt/live/{{ fqdn }}/privkey.pem /etc/coturn/tls/privkey.pem
    - require:
      - cmd: coturn-cert-dns01
      - file: /etc/letsencrypt/renewal-hooks/deploy/50-coturn.sh
      - file: /etc/coturn/tls
    - watch_in:
      - service: coturn-upstream

/etc/systemd/system/certbot-renew.service:
  file.managed:
    - mode: "0644"
    - contents: |
        # Managed by Salt (jitsi/turn)
        [Unit]
        Description=Renew Let's Encrypt certificates

        [Service]
        Type=oneshot
        ExecStart={{ venv }}/bin/certbot renew --quiet

# One relay per hour, at night: the deploy hook restarts coturn after a renewal
/etc/systemd/system/certbot-renew.timer:
  file.managed:
    - mode: "0644"
    - contents: |
        # Managed by Salt (jitsi/turn)
        [Unit]
        Description=Run certbot nightly

        [Timer]
        OnCalendar=*-*-* {{ '%02d' | format(hour) }}:10:00
        RandomizedDelaySec=20m
        Persistent=true

        [Install]
        WantedBy=timers.target

coturn-certbot-renew-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/certbot-renew.service
      - file: /etc/systemd/system/certbot-renew.timer

certbot-renew.timer:
  service.running:
    - enable: True
    - require:
      - cmd: coturn-certbot-renew-reload
      - cmd: coturn-cert-dns01

# The Ubuntu certbot would retry HTTP-01 with its older version on the same lineage
certbot.timer:
  service.dead:
    - enable: False
    - require:
      - cmd: coturn-cert-dns01

coturn-certbot-ubuntu-reset-failed:
  cmd.run:
    - name: systemctl reset-failed certbot.service
    - onlyif: systemctl is-failed -q certbot.service
    - require:
      - service: certbot.timer
{%- endif %}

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
{%- endif %}
