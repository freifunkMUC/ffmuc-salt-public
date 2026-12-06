{%- if 'nextgen-gateway' in salt['pillar.get']('netbox:role:name') %}
{#- Worker release; Renovate bumps it together with the broker image (stacks/docker0[4-7]/wgkex). #}
{# renovate: datasource=github-releases depName=freifunkMUC/wgkex #}
{% set wgkex_version = 'v0.6.11' %}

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

{% endif %}
