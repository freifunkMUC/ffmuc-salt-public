###
# nginx
###
{#- Default to '' rather than to the same lookup again: an unset role made
    this None, and `'... ' in None` aborts the render with a TypeError. #}
{%- set role = salt['pillar.get']('netbox:role:name', '') or '' %}
{% set tags = salt['pillar.get']('netbox:tag_list', []) %}
{% if not "jitsi meet" in role and ("webserver" in role or "webserver" in tags) %}

{% set behind_haproxy = 'haproxy' in salt['pillar.get']('netbox:tag_list', []) %}
{% set sslPort = 443 %}
{% if behind_haproxy %}
{% set sslPort = 8843 %}{# not enabled during testing #}
{% endif %}
{# behind HAProxy nginx only answers on loopback, so nothing bypasses HAProxy's filters #}
{% set sslListen = ('127.0.0.1:' ~ sslPort) if behind_haproxy else (sslPort | string) %}
{% set sslListen6 = ('[::1]:' ~ sslPort) if behind_haproxy else ('[::]:' ~ sslPort) %}

include:
  - nginx.pkg

nginx:
  service.running:
    - enable: TRUE
    - reload: TRUE
    - require:
      - pkg: nginx-pkg
    - watch:
      - cmd: nginx-configtest

# Test the configuration before the reload; only runs (and so only reloads nginx)
# when a file listed in onchanges_in changed, and a failed test blocks the reload.
nginx-configtest:
  cmd.run:
    - name: /usr/sbin/nginx -t
    # a new package must be tested against the config too
    - onchanges:
      - pkg: nginx-pkg

# A failed test would only block the reload and leave the refused files on disk, where the next restart or boot
# finds them. Snapshot before anything is written, restore when the test fails.
/usr/local/sbin/nginx-guard:
  file.managed:
    - source: salt://nginx/files/nginx-guard
    - mode: "0755"
    - order: 1

nginx-config-snapshot:
  cmd.run:
    - name: /usr/local/sbin/nginx-guard snapshot
    - stateful: True
    - onlyif: test -x /usr/sbin/nginx
    - order: 2
    - require:
      - file: /usr/local/sbin/nginx-guard

nginx-config-restore:
  cmd.run:
    - name: /usr/local/sbin/nginx-guard restore
    - onfail:
      - cmd: nginx-configtest

{# On the webfrontends /etc/resolv.conf points at the anycast resolvers, which are answered by the local dnsdist.
   At boot nginx started before dnsdist, could not resolve its proxy_pass upstreams (e.g. docker04.ov.ffmuc.net)
   and failed for good (Restart=no), so haproxy's "servers" backend answered 503 until nginx was started by hand. #}
nginx-systemd-ordering:
  file.managed:
    - name: /etc/systemd/system/nginx.service.d/ffmuc-ordering.conf
    - makedirs: True
    - contents: |
        # Managed by Salt (nginx/init.sls)
        [Unit]
        After=dnsdist.service pdns-recursor.service nebula.service
        StartLimitIntervalSec=300
        StartLimitBurst=30

        [Service]
        Restart=on-failure
        RestartSec=5s

nginx-systemd-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: nginx-systemd-ordering

# Disable default configuration
/etc/nginx/sites-enabled/default:
  file.absent:
    - onchanges_in:
      - cmd: nginx-configtest

# Remove nginx package's default.conf (it listens on port 80, HAProxy handles that)
# firmware.ffmuc.net.conf serves as our default_server
/etc/nginx/conf.d/default.conf:
  file.absent:
    - onchanges_in:
      - cmd: nginx-configtest



/etc/nginx/nginx.conf:
  file.managed:
    - source: salt://nginx/files/nginx.conf.jinja
    - template: jinja
    - require:
      - pkg: nginx-pkg
    - onchanges_in:
      - cmd: nginx-configtest


{% set domains = ['vpn.ffmuc.net', 'vms.ffmuc.net', 'mitglieder.ffmuc.net', 'spende.ffmuc.net', 'dns-setup.ffmuc.net'] %}
{% for domain in domains %}
/srv/www/{{ domain }}:
  file.directory:
    - user: www-data
    - group: www-data
    - mode: '0755'
    - makedirs: True

/srv/www/{{ domain }}/index.html:
  file.managed:
    - source: salt://nginx/websites/{{ domain }}.html
    - user: www-data
    - group: www-data
    - mode: '0755'
{% endfor %}

/srv/www/firmware.ffmuc.net:
  file.directory

/srv/www/firmware.ffmuc.net/.gluon-firmware-selector:
  git.latest:
    - name: https://github.com/freifunkMUC/gluon-firmware-selector.git
    - rev: main-ffmuc
    - target: /srv/www/firmware.ffmuc.net/.gluon-firmware-selector
    - force_reset: True
    # force fetching is required as the repo is force-pushed
    - force_fetch: True
    - require:
      - file: /srv/www/firmware.ffmuc.net

/srv/www/firmware.ffmuc.net/.gluon-firmware-selector/config.js:
  file.managed:
    - source: salt://nginx/files/config.js
    - user: www-data
    - group: www-data
    - mode: '0644'
    - require:
      - git: /srv/www/firmware.ffmuc.net/.gluon-firmware-selector

/srv/www/firmware.ffmuc.net/device-pictures:
  git.latest:
    - name: https://github.com/freifunk/device-pictures.git
    - rev: main
    - target: /srv/www/firmware.ffmuc.net/device-pictures
    - force_reset: True
    - require:
      - file: /srv/www/firmware.ffmuc.net

{% if behind_haproxy %}
{#- renovate: datasource=github-releases depName=freifunkMUC/Speed-Test extractVersion=^v(?<version>.+)$ #}
{% set speed_test_version = '2027.1.0' %}
# Speed test: served here, so the test data does not cross the overlay network
/srv/www/speed.ffmuc.net:
  git.latest:
    - name: https://github.com/freifunkMUC/Speed-Test.git
    - rev: v{{ speed_test_version }}
    - target: /srv/www/speed.ffmuc.net
    - force_reset: True

/etc/nginx/sites-enabled/speed.ffmuc.net.conf:
  file.managed:
    - source: salt://nginx/files/speed.conf
    - require:
      - pkg: nginx-pkg
      - git: /srv/www/speed.ffmuc.net
    - onchanges_in:
      - cmd: nginx-configtest
{% endif %}{# behind_haproxy #}

{% for domain in salt['pillar.get']('netbox:config_context:webserver:domains') %}
/etc/nginx/sites-enabled/{{ domain }}.conf:
  file.managed:
    - source:
        - salt://nginx/domains/{{ domain }}.conf
        - salt://nginx/files/nginx_vhost.jinja2
    - makedirs: True
    - defaults:
        domain: {{ domain }}
        behind_haproxy: {{ behind_haproxy }}
        sslPort: {{ sslPort }}
        sslListen: "{{ sslListen }}"
        sslListen6: "{{ sslListen6 }}"
    - template: jinja
    - require:
      - pkg: nginx-pkg
    - onchanges_in:
      - cmd: nginx-configtest

{% if domain == "recorder.ffmuc.net" %}
/srv/www/recorder.ffmuc.net:
  file.recurse:
    - source: salt://nginx/files/recorder.ffmuc.net
    - clean: True
{% endif %}{# if domain == "recorder.ffmuc.net" #}

{% if domain in ["map.ffdon.net", "map-parker.ffmuc.net"] %}
/srv/www/{{ domain }}:
  file.directory:
    - user: deploy-map
    - group: nogroup  # as /srv/www/map.ffmuc.net; deploy-map is created by hand, not by Salt
    - mode: '0755'
    - makedirs: True
{% endif %}{# if domain in ["map.ffdon.net", "map-parker.ffmuc.net"] #}

{% if domain == "apt.ffmuc.net" %}
{% for old in ["nebula", "systemd-packages", "ifupdown2_1.2.8-1_all.deb",
               "jitsi-videobridge2_2.1-394-g36698039-1_all.deb", "yanic_1.2.1-1_amd64.deb", "yanic_1.5.2-2_amd64.deb",
               "yanic_1.8.3-2_amd64.deb",
               "yanic_1.9.0+batmanv1-2_amd64.deb", "yanic_1.9.1+batmanv2-2_amd64.deb",
               "yanic_1.9.3+batmanv2-2_amd64.deb", "yanic_2.1.1+batmanv3-2_amd64.deb",
               "yanic_2.1.1+batmanv4-2_amd64.deb",
               "filebeat-oss-9.5.5-ffmuc1-armhf.deb", "filebeat-oss-9.5.6-ffmuc1-armhf.deb"] %}
/srv/www/apt.ffmuc.net/{{ old }}:
  file.absent
{% endfor %}
{% for n in range(17, 29) %}
/srv/www/apt.ffmuc.net/yanic-0.0.2-{{ n }}.deb:
  file.absent
{% endfor %}

/var/cache/nginx-apt:
  file.absent:
    - require:
      - file: /etc/nginx/sites-enabled/apt.ffmuc.net.conf
{% endif %}{# if domain == "apt.ffmuc.net" #}

{% endfor %}{# domain #}

{#- uisp is the retired NetFlow forward; the filter and its file.absent below go once NetBox no longer lists it #}
{% for stream in salt['pillar.get']('netbox:config_context:webserver:streams') if stream != 'uisp' %}
/etc/nginx/streams-enabled/{{ stream }}.conf:
  file.managed:
    - source: salt://nginx/files/{{ stream }}_stream.conf
    - makedirs: True
    - require:
      - pkg: nginx-pkg
    - onchanges_in:
      - cmd: nginx-configtest
{% endfor %}{# stream #}

/etc/nginx/streams-enabled/uisp.conf:
  file.absent:
    - onchanges_in:
      - cmd: nginx-configtest

# tv.ffmuc.net is retired; remove this block once applied everywhere
{% for old in ["/etc/nginx/sites-enabled/tv.ffmuc.net.conf", "/etc/nginx/streams-enabled/tv.conf"] %}
{{ old }}:
  file.absent:
    - onchanges_in:
      - cmd: nginx-configtest
{% endfor %}{# old #}

/var/cache/nginx-tv:
  file.absent:
    - require:
      - file: /etc/nginx/sites-enabled/tv.ffmuc.net.conf

{% for config in ["cloudflare-realips", "log_json"] %}
/etc/nginx/conf.d/{{ config }}.conf:
  file.managed:
    - source: salt://nginx/files/{{ config }}.conf.jinja
    - makedirs: True
    - template: jinja
    - require:
      - pkg: nginx-pkg
    - require_in:
      - service: nginx
    - onchanges_in:
      - cmd: nginx-configtest
{% endfor %}{# config #}

/etc/nginx/sites-enabled/ffmuc.net.include:
  file.managed:
    - source: salt://nginx/domains/ffmuc.net.include
    - makedirs: True
    - template: jinja
    - require:
      - pkg: nginx-pkg
    - require_in:
      - service: nginx
    - onchanges_in:
      - cmd: nginx-configtest

{% if "ffmuc.net" in salt['pillar.get']('netbox:config_context:webserver:domains') %}
/srv/www/ffmuc.net:
    file.directory:
      - user: deploy-ffmuc
      - group: deploy-ffmuc
      - mode: '0755'

# The website is fetched by web-fetch now; the key pair of the former rsync deploy is removed.
{% for key in ['id_ed25519', 'id_ed25519.pub'] %}
/srv/www/ffmuc.net/.ssh/{{ key }}:
    file.absent
{% endfor %}

{% endif %}{# "ffmuc.net" in salt['pillar.get']('netbox:config_context:webserver:domains') #}

/etc/logrotate.d/nginx:
  file.managed:
    - source: salt://nginx/files/logrotate.conf

{% endif %}{# webserver in role #}
