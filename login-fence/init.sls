{#- On the home host of Keycloak and Vaultwarden: close both while login_standby.active names another host, so a host
    that returns after an outage does not take writes. Only an explicit `enabled: False` removes it again. #}
{%- set enabled = salt['config.get']('netbox:config_context:login_standby:enabled', None) %}
{% if enabled == True %}
/usr/local/sbin/ffmuc-login-fence:
  file.managed:
    - source: salt://login-fence/files/ffmuc-login-fence.sh
    - mode: "0755"

{% for unit in ['ffmuc-login-fence.service', 'ffmuc-login-fence.timer'] %}
/etc/systemd/system/{{ unit }}:
  file.managed:
    - source: salt://login-fence/files/{{ unit }}
    - require:
      - file: /usr/local/sbin/ffmuc-login-fence
    - onchanges_in:
      - cmd: login-fence-daemon-reload
{% endfor %}

login-fence-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload

{# enabled only: the service is a oneshot that runs before docker at boot #}
login-fence-boot:
  service.enabled:
    - name: ffmuc-login-fence.service
    - require:
      - cmd: login-fence-daemon-reload

login-fence-timer:
  service.running:
    - name: ffmuc-login-fence.timer
    - enable: True
    - require:
      - cmd: login-fence-daemon-reload
{% elif enabled == False %}
ffmuc-login-fence.timer:
  service.dead:
    - enable: False

ffmuc-login-fence.service:
  service.disabled: []

{% for path in ['/etc/systemd/system/ffmuc-login-fence.timer', '/etc/systemd/system/ffmuc-login-fence.service', '/usr/local/sbin/ffmuc-login-fence'] %}
{{ path }}:
  file.absent:
    - require:
      - service: ffmuc-login-fence.timer
{% endfor %}
{% endif %}
