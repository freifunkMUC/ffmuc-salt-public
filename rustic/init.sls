{#- Official rustic release on amd64 and arm64 #}
{%- if 'backup' in salt['pillar.get']('netbox:tag_list', []) and grains.osarch in ['amd64', 'arm64'] -%}

{#- renovate: datasource=github-releases depName=rustic-rs/rustic #}
{%- set rustic_release = "v0.12.1" %}
{%- if grains.osarch == 'arm64' %}
{%- set rustic_asset = "aarch64-unknown-linux-musl" %}
{%- set rustic_hash = "4bf9b5286ca9c43b8659e29fac864f63890ef04326b0e0ae4b0674e4fa466784" %}
{%- else %}
{%- set rustic_asset = "x86_64-unknown-linux-musl" %}
{%- set rustic_hash = "b1b9adaa4f41b4ebf52d4e1309e1715495bf5759afe6740d203dadbd400ee346" %}
{%- endif %}
rustic-release:
  archive.extracted:
    - name: /usr/local/lib/rustic-{{ rustic_release }}
    - source: https://github.com/rustic-rs/rustic/releases/download/{{ rustic_release }}/rustic-{{ rustic_release }}-{{ rustic_asset }}.tar.gz
    - source_hash: sha256={{ rustic_hash }}
    - enforce_toplevel: False
    - user: root
    - group: root

install_rustic:
  file.symlink:
    - name: /usr/local/bin/rustic
    - target: /usr/local/lib/rustic-{{ rustic_release }}/rustic
    - force: True
    - require:
      - archive: rustic-release
{%- if grains.osarch == 'arm64' %}

# 1.8 GB RAM and bird on the same Pi: an OOM kill takes rustic
/etc/systemd/system/ffmuc-rustic-backup.service.d/memory.conf:
  file.managed:
    - makedirs: True
    - contents: |
        [Service]
        MemoryMax=1500M
        OOMScoreAdjust=1000
    - onchanges_in:
      - cmd: systemd-reload-ffmuc-backup
{%- endif %}

backup-config:
  file.managed:
    - name: /root/.config/rustic/rustic.toml
    - source: salt://rustic/files/rustic.toml.j2
    - makedirs: True
    - mode: "0600"
    - show_changes: False
    - template: jinja
    - require:
      #- archive: install_rustic
      #- cmd: install_rustic
      - file: install_rustic

{#- backup.peer: a second, read-only profile (`rustic -P peer`) for the repository of another host #}
{%- if salt['config.get']('netbox:config_context:backup:peer', {}) %}
backup-peer-config:
  file.managed:
    - name: /root/.config/rustic/peer.toml
    - source: salt://rustic/files/rustic-peer.toml.j2
    - mode: "0600"
    - show_changes: False
    - template: jinja
    - require:
      - file: backup-config
{%- else %}
backup-peer-config:
  file.absent:
    - name: /root/.config/rustic/peer.toml
{%- endif %}

{% if salt['config.get']('netbox:config_context:backup:no_cache', False) %}
# the cache holds the index of the whole shared repository (several GB)
rustic-cache-absent:
  file.absent:
    - name: /var/cache/rustic
{% endif %}

backup-script:
  file.absent:
    - name: /usr/local/sbin/rustic-backup.sh

{#- backup.dump_commands: {name: command} writes each command's output to /var/lib/ffmuc-dumps/<name> as rustic
    run-before hook with on-failure = "warn" (a local file instead of stdin_commands: rustic reads stdin on one core,
    which was too slow for Mastodon). backup.dump_dirs: {name: command} for directory dumps, the command writes into $OUT. Icinga service ffmuc_dumps checks their age. #}
/usr/local/sbin/ffmuc-rustic-dumps.sh:
{%- if salt['config.get']('netbox:config_context:backup:dump_commands', {}) or salt['config.get']('netbox:config_context:backup:dump_dirs', {}) %}
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-dumps.sh.jinja
    - template: jinja
    - mode: "0700"
{%- else %}
  file.absent
{%- endif %}

/etc/systemd/system/ffmuc-rustic-backup.service:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-backup.service
    - template: jinja
    - require:
      - file: backup-config
      - file: /usr/local/sbin/ffmuc-rustic-dumps.sh

# Icinga check_ffmuc_rustic reads the mtime; seeded once so a fresh host does not alert before its first run
ffmuc-rustic-last-success-seed:
  cmd.run:
    - name: touch /var/lib/ffmuc-rustic-last-success
    - creates: /var/lib/ffmuc-rustic-last-success

{% if salt['config.get']('netbox:config_context:backup:own:enabled', False) %}
# Icinga check_ffmuc_rustic reads the age of the weekly prune and check; seeded a week old: the first run prunes and checks too
ffmuc-rustic-last-maintenance-seed:
  cmd.run:
    - name: touch -d '7 days ago' /var/lib/ffmuc-rustic-last-maintenance
    - creates: /var/lib/ffmuc-rustic-last-maintenance
{% else %}
# back on the shared repository nobody refreshes the marker: without this Icinga would alert on its age
/var/lib/ffmuc-rustic-last-maintenance:
  file.absent
{% endif %}

/etc/systemd/system/ffmuc-rustic-backup.timer:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-backup.timer
    - require:
      - file: backup-config

systemd-reload-ffmuc-backup:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-rustic-backup.service
      - file: /etc/systemd/system/ffmuc-rustic-backup.timer
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-backup.service
      - file: /etc/systemd/system/ffmuc-rustic-backup.timer

ffmuc-backup-timer-enable:
  service.running:
    - name: ffmuc-rustic-backup.timer
    - enable: true
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-backup.timer
    - full_restart: True

{% if 'backup-cleaner' in salt['pillar.get']('netbox:tag_list', []) -%}

/etc/systemd/system/ffmuc-rustic-backup-cleaner.service:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-backup-cleaner.service
    - template: jinja
    - require:
      - file: backup-config
    - require_in:
      - cmd: systemd-reload-ffmuc-backup
    - onchanges_in:
      - cmd: systemd-reload-ffmuc-backup

/etc/systemd/system/ffmuc-rustic-backup-cleaner.timer:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-backup-cleaner.timer
    - require:
      - file: backup-config
    - require_in:
      - cmd: systemd-reload-ffmuc-backup
    - onchanges_in:
      - cmd: systemd-reload-ffmuc-backup

# Off unless NetBox config context backup.prune_enabled is true (paused since the 2026-11 incident).
# Enable after measuring the scan time with `rustic prune --dry-run`.
{% if salt['config.get']('netbox:config_context:backup:prune_enabled', False) %}
ffmuc-backup-cleaner-timer-enable:
  service.running:
    - name: ffmuc-rustic-backup-cleaner.timer
    - enable: true
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-backup-cleaner.timer
{% else %}
ffmuc-backup-cleaner-timer-enable:
  service.dead:
    - name: ffmuc-rustic-backup-cleaner.timer
    - enable: false
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-backup-cleaner.timer
{% endif %}

# Weekly read of a random 1 % of the pack data (the full structure check runs after each prune).
# Off unless NetBox config context backup.check_enabled is true.
/etc/systemd/system/ffmuc-rustic-check.service:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-check.service
    - template: jinja
    - require:
      - file: backup-config
    - require_in:
      - cmd: systemd-reload-ffmuc-backup
    - onchanges_in:
      - cmd: systemd-reload-ffmuc-backup

/etc/systemd/system/ffmuc-rustic-check.timer:
  file.managed:
    - source: salt://rustic/files/ffmuc-rustic-check.timer
    - require:
      - file: backup-config
    - require_in:
      - cmd: systemd-reload-ffmuc-backup
    - onchanges_in:
      - cmd: systemd-reload-ffmuc-backup

{% if salt['config.get']('netbox:config_context:backup:check_enabled', False) %}
# seeded once so enabling the check does not alert before its first run
ffmuc-rustic-check-last-success-seed:
  cmd.run:
    - name: touch /var/lib/ffmuc-rustic-check-last-success
    - creates: /var/lib/ffmuc-rustic-check-last-success

ffmuc-rustic-check-timer-enable:
  service.running:
    - name: ffmuc-rustic-check.timer
    - enable: true
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-check.timer
{% else %}
ffmuc-rustic-check-timer-enable:
  service.dead:
    - name: ffmuc-rustic-check.timer
    - enable: false
    - require:
      - file: /etc/systemd/system/ffmuc-rustic-check.timer
{% endif %}

{% endif %}{# if backup_cleaner in tags #}
{% endif %}{# if backup in tags #}
