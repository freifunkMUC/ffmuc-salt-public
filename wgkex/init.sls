{%- if 'nextgen-gateway' in salt['pillar.get']('netbox:role:name') %}
{#- Worker release; Renovate bumps it together with the broker image (stacks/docker0[4-7]/wgkex). #}
{# renovate: datasource=github-releases depName=freifunkMUC/wgkex #}
{% set wgkex_version = 'v0.6.13' %}

{#- NetBox tag wgkex_disabled: keep the worker running but disabled at boot, and
    soft-drain it (no new nodes, but no active eviction). It won't be started by Salt anymore, so it
    stays stopped after a reboot. #}
{%- set wgkex_disabled = 'wgkex_disabled' in salt['pillar.get']('netbox:tag_list', []) %}

python3-virtualenv:
  pkg.installed

/srv/wgkex:
  file.directory:
    - mode: "0755"
    - user: wgkex
    - group: wgkex

/srv/wgkex/wgkex:
  git.latest:
    - name: https://github.com/freifunkMUC/wgkex.git
    - rev: {{ salt['pillar.get']('wgkex:rev', wgkex_version) }}
    - target: /srv/wgkex/wgkex
    - user: wgkex
    - force_reset: True
    - force_fetch: True

/srv/wgkex/wgkex/venv:
  virtualenv.managed:
    - name: /srv/wgkex/wgkex/venv
    - requirements: /srv/wgkex/wgkex/requirements.txt
    - user: wgkex
    - runas: wgkex  {# workaround for https://github.com/saltstack/salt/issues/59088 #}

/etc/systemd/system/wgkex.service:
  file.managed:
    - source: salt://wgkex/wgkex.service

/etc/wgkex.yaml:
  file.managed:
    - source: salt://wgkex/wgkex.yaml.jinja
    - template: jinja
    - user: root
    - group: wgkex
    - mode: "0640"
    - show_changes: False

{%- if wgkex_disabled %}

# While this file exists the broker assigns no new nodes.
# Put a marker in to distinguish it from a manual drain.
/run/wgkex/drain:
  file.managed:
    - contents: "managed by salt: NetBox tag wgkex_disabled\n"
    - makedirs: True

# Restart a running worker so config changes apply; don't start it when already stopped.
wgkex-service-restart:
  cmd.run:
    - name: systemctl restart wgkex
    - onlyif: systemctl is-active --quiet wgkex
    - onchanges:
        - file: /etc/wgkex.yaml
        - file: /etc/systemd/system/wgkex.service
        - file: /run/wgkex/drain
        - git: /srv/wgkex/wgkex

# Disable at boot without touching the running process.
wgkex-service-disabled:
  service.disabled:
    - name: wgkex
    - require:
        - file: /etc/systemd/system/wgkex.service

{%- else %}

# Drop the marked drain file; leave a manual drain intact.
wgkex-drain-file-cleanup:
  cmd.run:
    - name: rm -f /run/wgkex/drain
    - onlyif: "grep -qxF 'managed by salt: NetBox tag wgkex_disabled' /run/wgkex/drain"

wgkex-service:
  service.running:
    - name: wgkex
    - enable: True
    - require:
        - file: /etc/wgkex.yaml
        - git: /srv/wgkex/wgkex
    - watch:
        - file: /etc/wgkex.yaml
        - file: /etc/systemd/system/wgkex.service
        - git: /srv/wgkex/wgkex

{%- endif %}

{% endif %}
