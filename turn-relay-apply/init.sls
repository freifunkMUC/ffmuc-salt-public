#
# TURN relays (turn1/turn2): they run no minion, so the daily highstate does not reach them. A nightly root timer on the
# Salt master's host applies jitsi.turn through salt-ssh (roster in stacks/docker05/salt-master/salt-ssh), turn2 first,
# turn1 only if turn2 succeeded and its coturn is active: a changed config or image restarts coturn, never on both at once.
# Logs go to the journal (state IDs and counts only): journalctl -u ffmuc-turn-apply. Dry run: ffmuc-turn-apply --test
# Rollback: systemctl disable --now ffmuc-turn-apply.timer (the relays keep their current config).
#
/usr/local/sbin/ffmuc-turn-apply:
  file.managed:
    - source: salt://turn-relay-apply/files/ffmuc-turn-apply.py
    - mode: "0755"

/etc/systemd/system/ffmuc-turn-apply.service:
  file.managed:
    - source: salt://turn-relay-apply/files/ffmuc-turn-apply.service

/etc/systemd/system/ffmuc-turn-apply.timer:
  file.managed:
    - source: salt://turn-relay-apply/files/ffmuc-turn-apply.timer

systemd-reload-ffmuc-turn-apply:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-turn-apply.service
      - file: /etc/systemd/system/ffmuc-turn-apply.timer

ffmuc-turn-apply-timer:
  service.running:
    - name: ffmuc-turn-apply.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-turn-apply
      - file: /usr/local/sbin/ffmuc-turn-apply
    - watch:
      - file: /etc/systemd/system/ffmuc-turn-apply.timer
