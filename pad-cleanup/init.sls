#
# Empty and junk notes in the open pad services (HedgeDoc, Etherpad) on docker04: an hourly root timer counts them.
# The patterns are in /etc/ffmuc-pad-cleanup.json on the host (root only, not in this repository); without it nothing runs.
# Logs go to the journal (counts only): journalctl -u ffmuc-pad-cleanup. Deleting needs --delete, the unit does not set it.
# Rollback: systemctl disable --now ffmuc-pad-cleanup.timer
#
/usr/local/sbin/ffmuc-pad-cleanup:
  file.managed:
    - source: salt://pad-cleanup/files/ffmuc-pad-cleanup.py
    - mode: "0755"

/etc/systemd/system/ffmuc-pad-cleanup.service:
  file.managed:
    - source: salt://pad-cleanup/files/ffmuc-pad-cleanup.service

/etc/systemd/system/ffmuc-pad-cleanup.timer:
  file.managed:
    - source: salt://pad-cleanup/files/ffmuc-pad-cleanup.timer

systemd-reload-ffmuc-pad-cleanup:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-pad-cleanup.service
      - file: /etc/systemd/system/ffmuc-pad-cleanup.timer

ffmuc-pad-cleanup-timer:
  service.running:
    - name: ffmuc-pad-cleanup.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-pad-cleanup
      - file: /usr/local/sbin/ffmuc-pad-cleanup
