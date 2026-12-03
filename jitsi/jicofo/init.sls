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

# Conference, MUC and Jingle classes log room and participant JIDs at INFO. Read at the next jicofo start;
# no watch, so a highstate does not restart it.
{%- for logger in ["org.jitsi.jicofo.conference", "org.jitsi.jicofo.xmpp.ConferenceIqHandler", "org.jitsi.jicofo.xmpp.XmppProvider", "org.jitsi.jicofo.xmpp.muc", "org.jitsi.jicofo.xmpp.jingle", "org.jitsi.jicofo.bridge.colibri"] %}

jicofo-logging-{{ logger }}:
  file.append:
    - name: /etc/jitsi/jicofo/logging.properties
    - text: {{ logger }}.level=WARNING
    - require:
      - pkg: jicofo
{%- endfor %}

# Log lines carry room JIDs: keep three days.
/etc/logrotate.d/jicofo:
  file.managed:
    - contents: |
        /var/log/jitsi/jicofo.log {
          daily
          rotate 3
          compress
          delaycompress
          copytruncate
          missingok
        }
    - require:
      - pkg: jicofo

/var/log/jitsi:
  file.directory:
    - user: jicofo
    - group: jitsi
    - mode: "0755"

{% endif %}
