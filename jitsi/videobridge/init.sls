###
# install videobridge
###
{%- from "jitsi/map.jinja" import jitsi with context %}

{% if jitsi.videobridge.enabled %}

include:
  - jitsi.base

jitsi-videobridge2:
  pkg.installed:
    - version: {{ jitsi.videobridge.version }}
    - hold: True
    - update_holds: True
    - require:
      - pkgrepo: jitsi-repo
      - cmd: jitsi-java17
  service.running:
    - enable: True

systemd-reload-jvb:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/jitsi-videobridge2.service.d/override.conf
    - watch_in:
      - service: jitsi-videobridge2

### set static hostname and the like
stats.in.ffmuc.net:
  host.absent:
    - ip: 10.111.0.254

/etc/jitsi/videobridge/config:
  file.managed:
    - user: jvb
    - group: jitsi
    - mode: "0640"
    - source: salt://jitsi/videobridge/config.jinja
    - template: jinja
    - require:
      - pkg: jitsi-videobridge2 # only start if this version got installed
    - watch_in:
      - service: jitsi-videobridge2

/etc/jitsi/videobridge/jvb.conf:
  file.managed:
    - user: jvb
    - group: jitsi
    - mode: "0640"
    - source: salt://jitsi/videobridge/jvb.conf.jinja
    - template: jinja
    - show_changes: False
    - require:
      - pkg: jitsi-videobridge2 # only start if this version got installed
    - watch_in:
      - service: jitsi-videobridge2

/etc/jitsi/videobridge/sip-communicator.properties:
  file.managed:
    - source: salt://jitsi/videobridge/sip-communicator.properties.jinja
    - template: jinja
    - require:
      - pkg: jitsi-videobridge2 # only start if this version got installed
    - watch_in:
      - service: jitsi-videobridge2

/usr/share/jitsi-videobridge/lib/videobridge.rc:
  file.managed:
    - source: salt://jitsi/videobridge/videobridge.rc
    - template: jinja
    - require:
      - pkg: jitsi-videobridge2 # only start if this version got installed
    - watch_in:
      - service: jitsi-videobridge2

# BandwidthAllocator logs every allocation for receivers with low bandwidth at INFO;
# a large meeting with poor connections produced ~70k lines/min and stress 1.0.
jvb-logging-bandwidthallocator:
  file.append:
    - name: /etc/jitsi/videobridge/logging.properties
    - text: org.jitsi.videobridge.cc.allocation.BandwidthAllocator.level=WARNING
    - require:
      - pkg: jitsi-videobridge2 # only start if this version got installed
    - watch_in:
      - service: jitsi-videobridge2

/etc/systemd/system/jitsi-videobridge2.service.d/override.conf:
  file.managed:
    - source: salt://jitsi/videobridge/systemd-override.conf
    - makedirs: True
{%- if grains.virtual != 'container' %}
{%- for name, value in jitsi.videobridge.sysctl.items() %}

{{ name }}:
  sysctl.present:
    - value: {{ value }}
    - config: /etc/sysctl.d/25-jvb-udp.conf
{%- endfor %}
{%- endif %}

{% else %}
jitsi-videobridge2:
  pkg.removed

/etc/systemd/system/jitsi-videobridge2.service.d:
  file.absent
/etc/jitsi/videobridge:
  file.absent

{% endif %}