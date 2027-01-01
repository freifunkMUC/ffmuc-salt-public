#
# Weekly mirror of the GitHub organisation (git, wikis, issues, comments) into /var/lib/ffmuc-github-mirror,
# which the nightly rustic backup takes. NetBox config context github_mirror.token: fine-grained token, read only.
# Without the token unit and env file are removed. Icinga: ffmuc_github_mirror. Way back: remove the token,
# highstate, then delete /var/lib/ffmuc-github-mirror by hand.
#
{%- set token = salt['pillar.get']('netbox:config_context:github_mirror:token') %}

{%- if token %}
github-mirror-pkgs:
  pkg.installed:
    - pkgs:
      - git
      - git-lfs

# 0711: Icinga reads the age of .last-success, the repositories below stay root only (UMask)
/var/lib/ffmuc-github-mirror:
  file.directory:
    - mode: "0711"

/etc/ffmuc-github-mirror.env:
  file.managed:
    - mode: "0600"
    - show_changes: False
    - contents: |
        OWNERS=freifunkMUC
        TOKEN_FREIFUNKMUC={{ token }}
        MIRROR_DIR=/var/lib/ffmuc-github-mirror

/usr/local/sbin/ffmuc-github-mirror:
  file.managed:
    - source: salt://github-mirror/files/ffmuc-github-mirror.py
    - mode: "0755"

/etc/systemd/system/ffmuc-github-mirror.service:
  file.managed:
    - source: salt://github-mirror/files/ffmuc-github-mirror.service

/etc/systemd/system/ffmuc-github-mirror.timer:
  file.managed:
    - source: salt://github-mirror/files/ffmuc-github-mirror.timer

systemd-reload-ffmuc-github-mirror:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-github-mirror.service
      - file: /etc/systemd/system/ffmuc-github-mirror.timer

ffmuc-github-mirror-timer:
  service.running:
    - name: ffmuc-github-mirror.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-github-mirror
      - file: /usr/local/sbin/ffmuc-github-mirror
      - file: /etc/ffmuc-github-mirror.env
{%- else %}
ffmuc-github-mirror-timer:
  service.dead:
    - name: ffmuc-github-mirror.timer
    - enable: False

/etc/systemd/system/ffmuc-github-mirror.service:
  file.absent

/etc/systemd/system/ffmuc-github-mirror.timer:
  file.absent

/etc/ffmuc-github-mirror.env:
  file.absent
{%- endif %}
