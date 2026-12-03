{%- from "jitsi/map.jinja" import jitsi with context %}

{% if jitsi.jicofo.enabled %}

include:
  - jitsi.base

jicofo:
  pkg.installed:
    - version: {{ jitsi.jicofo.version }}
    - hold: True
    - update_holds: True
    - require:
      - pkgrepo: jitsi-repo
      - cmd: jitsi-java17
  service.running:
    - enable: True
    #- reload: True
    - watch:
      - file: /etc/jitsi/jicofo/config
      - file: /etc/jitsi/jicofo/jicofo.conf
      - file: /etc/jitsi/jicofo/sip-communicator.properties

/etc/jitsi/jicofo/config:
  file.managed:
    - user: jicofo
    - group: jitsi
    - mode: "0640"
    - source: salt://jitsi/jicofo/config.jinja
    - template: jinja
    - show_changes: False

/etc/jitsi/jicofo/jicofo.conf:
  file.managed:
    - user: jicofo
    - group: jitsi
    - mode: "0640"
    - source: salt://jitsi/jicofo/jicofo.conf.jinja
    - template: jinja
    - show_changes: False

/etc/jitsi/jicofo/sip-communicator.properties:
  file.managed:
    - source: salt://jitsi/jicofo/sip-communicator.properties.jinja
    - template: jinja

/var/log/jitsi:
  file.directory:
    - user: jicofo
    - group: jitsi
    - mode: "0755"

{% endif %}
