{% set role = salt['pillar.get']('netbox:role:name') %}

{%- if 'nextgen-gateway' in role or 'parker-gateway' in role %}

{% set user = "wgkex" %}
{#- Worker release; keep it equal to wgkex/init.sls and the broker image (stacks/docker0[4-7]/wgkex). #}
{# renovate: datasource=github-releases depName=freifunkMUC/wgkex #}
{% set wgkex_version = 'v0.6.13' %}

# Create Groups
group-{{ user }}:
  group.present:
      - name: {{ user }}

# Create User
user-{{ user }}:
  user.present:
    - name: {{ user }}
    - shell: /bin/sh
    - home: /srv/wgkex
    - createhome: True
    - groups:
      - {{ user }}
    - system: False
    - require:
      - group: group-{{ user }}

{#- python3-venv gives ensurepip (Ubuntu 26.04 does not install it) #}
python3-virtualenv:
  pkg.installed:
    - pkgs:
      - python3-virtualenv
      - python3-venv

/srv/wgkex:
  file.directory:
    - mode: "0755"
    - user: wgkex
    - group: wgkex
    - require:
      - user: user-{{ user }}

/srv/wgkex/wgkex-git:
  git.latest:
    - name: https://github.com/freifunkMUC/wgkex.git
    - rev: {{ salt['pillar.get']('wgkex:rev', wgkex_version) }}
    - target: /srv/wgkex/wgkex-git
    - user: wgkex
    - force_reset: True
    - force_fetch: True
    - require:
      - file: /srv/wgkex

{#- A venv without pip (ensurepip failed) blocks virtualenv.managed: remove it #}
/srv/wgkex/wgkex-git/venv-without-pip:
  file.absent:
    - name: /srv/wgkex/wgkex-git/venv
    - unless: test -x /srv/wgkex/wgkex-git/venv/bin/pip && test -d "/srv/wgkex/wgkex-git/venv/lib/python$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"

/srv/wgkex/wgkex-git/venv:
  virtualenv.managed:
    - name: /srv/wgkex/wgkex-git/venv
    - requirements: /srv/wgkex/wgkex-git/requirements_lock.txt  {# exact pins with hashes, as tested upstream #}
    - user: wgkex
    - runas: wgkex  {# workaround for https://github.com/saltstack/salt/issues/59088 #}
    - require:
      - pkg: python3-virtualenv
      - file: /srv/wgkex/wgkex-git/venv-without-pip
      - git: /srv/wgkex/wgkex-git

{#- The Parker broker is the classic wgkex broker (stacks/docker0*/wgkex on main), not on the pgw #}
/etc/systemd/system/wgkex-worker.service:
  file.managed:
    - source: salt://parker/wgkex/wgkex-worker.service


/etc/wgkex.yaml:
  file.managed:
    - source: salt://parker/wgkex/wgkex.yaml.jinja
    - template: jinja
    - user: root
    - group: wgkex
    - mode: "0640"
    - show_changes: False
    - require:
      - group: group-wgkex

wgkex-service-worker:
  service.running:
    - name: wgkex-worker
    - enable: True
    - require:
        - file: /etc/wgkex.yaml
        - git: /srv/wgkex/wgkex-git
    - watch:
        - file: /etc/wgkex.yaml
        - git: /srv/wgkex/wgkex-git
        - virtualenv: /srv/wgkex/wgkex-git/venv

{% endif %}
