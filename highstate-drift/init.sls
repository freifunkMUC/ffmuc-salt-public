#
# Daily test=True run of the states the highstate does not apply yet; icinga reports what would change.
#
/usr/local/sbin/highstate-drift:
  file.managed:
    - source: salt://highstate-drift/files/highstate-drift
    - mode: "0755"

/etc/systemd/system/highstate-drift.service:
  file.managed:
    - source: salt://highstate-drift/files/highstate-drift.service

/etc/systemd/system/highstate-drift.timer:
  file.managed:
    - source: salt://highstate-drift/files/highstate-drift.timer

highstate-drift-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/highstate-drift.service
      - file: /etc/systemd/system/highstate-drift.timer

highstate-drift.timer:
  service.running:
    - enable: True
    - require:
      - file: /usr/local/sbin/highstate-drift
      - file: /etc/systemd/system/highstate-drift.service
      - file: /etc/systemd/system/highstate-drift.timer
      - cmd: highstate-drift-daemon-reload
    - watch:
      - file: /etc/systemd/system/highstate-drift.timer
