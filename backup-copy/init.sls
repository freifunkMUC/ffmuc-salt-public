#
# Second copy of the backup repositories on another system: rclone pulls with a read-only key, once a day at 19:00
# (after the backups and the weekly prune). Off unless NetBox config context backup_copy.enabled is true on the host.
# Context: backup_copy.source.{keyid,application_key} (B2 key with listBuckets, listFiles, readFiles only) and either
# backup_copy.dest.path (local directory) or backup_copy.dest.sftp.{host,port,user,host_key,path}. For SFTP the key pair
# is made on the host (/root/.config/ffmuc-backup-copy/id_ed25519.pub goes to the target account).
# backup_copy.skip: list of buckets to leave alone, e.g. one whose repository was retired on purpose.
# Rollback: backup_copy.enabled false and state.apply backup-copy (timer off, key file removed; the copy stays).
#
{%- set copy = salt['config.get']('netbox:config_context:backup_copy', {}) %}
{%- set dir = '/root/.config/ffmuc-backup-copy' %}
{%- if copy.get('enabled', False) and grains.osarch == 'amd64' %}
{#- Renovate raises only the version: set the hash from the release's SHA256SUMS in the same PR. #}
{#- renovate: datasource=github-releases depName=rclone/rclone #}
{%- set rclone_release = "v1.76.1" %}
{%- set rclone_hash = "76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31" %}
{%- set source = copy.get('source') or {} %}
{%- set dest = copy.get('dest') or {} %}
{%- set sftp = dest.get('sftp') or {} %}
{%- if not (source.get('keyid') and source.get('application_key')) %}
{{ raise('backup_copy is enabled but the source key is missing') }}
{%- elif not (dest.get('path') or (sftp.get('host') and sftp.get('user') and sftp.get('host_key') and sftp.get('path'))) %}
{{ raise('backup_copy is enabled but dest has neither path nor a complete sftp block') }}
{%- endif %}

ffmuc-backup-copy-packages:
  pkg.installed:
    - pkgs:
      - unzip
      - openssh-client

ffmuc-backup-copy-rclone:
  archive.extracted:
    - name: /usr/local/lib/rclone-{{ rclone_release }}
    - source: https://github.com/rclone/rclone/releases/download/{{ rclone_release }}/rclone-{{ rclone_release }}-linux-amd64.zip
    - source_hash: sha256={{ rclone_hash }}
    - enforce_toplevel: False
    - require:
      - pkg: ffmuc-backup-copy-packages

/usr/local/lib/ffmuc-backup-copy/rclone:
  file.symlink:
    - target: /usr/local/lib/rclone-{{ rclone_release }}/rclone-{{ rclone_release }}-linux-amd64/rclone
    - makedirs: True
    - force: True

{{ dir }}:
  file.directory:
    - mode: "0700"
    - makedirs: True

{{ dir }}/rclone.conf:
  file.managed:
    - source: salt://backup-copy/files/rclone.conf.j2
    - template: jinja
    - mode: "0600"
    - show_changes: False
    - require:
      - file: {{ dir }}

{%- if sftp %}

ffmuc-backup-copy-ssh-key:
  cmd.run:
    - name: ssh-keygen -q -t ed25519 -N '' -C ffmuc-backup-copy -f {{ dir }}/id_ed25519
    - creates: {{ dir }}/id_ed25519
    - require:
      - file: {{ dir }}
      - pkg: ffmuc-backup-copy-packages

{{ dir }}/known_hosts:
  file.managed:
    - contents: "{{ '[' ~ sftp['host'] ~ ']:' ~ sftp['port'] if sftp.get('port', 22) != 22 else sftp['host'] }} {{ sftp['host_key'] }}"
    - mode: "0600"
    - require:
      - file: {{ dir }}
{%- endif %}

/usr/local/sbin/ffmuc-backup-copy.sh:
  file.managed:
    - source: salt://backup-copy/files/ffmuc-backup-copy.sh
    - mode: "0700"

/etc/systemd/system/ffmuc-backup-copy.service:
  file.managed:
    - source: salt://backup-copy/files/ffmuc-backup-copy.service
    - template: jinja
    - context:
        dest: "{{ 'dest:' ~ sftp['path'] if sftp else dest['path'] }}"
        skip: "{{ copy.get('skip', []) | join(' ') }}"

/etc/systemd/system/ffmuc-backup-copy.timer:
  file.managed:
    - source: salt://backup-copy/files/ffmuc-backup-copy.timer

# seeded once so Icinga does not alert before the first run
ffmuc-backup-copy-last-success-seed:
  cmd.run:
    - name: touch /var/lib/ffmuc-backup-copy-last-success
    - creates: /var/lib/ffmuc-backup-copy-last-success

ffmuc-backup-copy-reload:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-backup-copy.service
      - file: /etc/systemd/system/ffmuc-backup-copy.timer

ffmuc-backup-copy.timer:
  service.running:
    - enable: true
    - require:
      - file: /etc/systemd/system/ffmuc-backup-copy.timer
      - file: {{ dir }}/rclone.conf
{%- else %}

ffmuc-backup-copy.timer:
  service.dead:
    - enable: false
    - onlyif: test -e /etc/systemd/system/ffmuc-backup-copy.timer

{{ dir }}/rclone.conf:
  file.absent

/var/lib/ffmuc-backup-copy-last-success:
  file.absent
{%- endif %}
