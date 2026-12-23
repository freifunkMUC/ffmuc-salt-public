#
# journald
#
# Persistent journal on every host, size limited. Without a limit, journald may use up to
# 10% of the filesystem (max 4G), which fills small root disks.
#

/etc/systemd/journald.conf.d/50-ffmuc.conf:
  file.managed:
    - source: salt://journald/50-ffmuc.conf
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"

systemd-journald-restart:
  cmd.run:
    - name: systemctl restart systemd-journald
    - onchanges:
      - file: /etc/systemd/journald.conf.d/50-ffmuc.conf

{% if grains.id.startswith('webfrontend') %}
# The web frontends write far more log lines than the other hosts (files are 128M each, so raise their number too)
/etc/systemd/journald.conf.d/60-ffmuc-webfrontend.conf:
  file.managed:
    - contents: |
        [Journal]
        SystemMaxUse=20G
        SystemMaxFiles=200
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"
    - onchanges_in:
      - cmd: systemd-journald-restart
{% endif %}
