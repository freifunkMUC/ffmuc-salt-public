{#- Public Grafana organisation: own databases, own reader, provisioned dashboards (grafana/dashboards/README.md).
    Off until the config context grafana_public has enabled, org_id, writer_password and reader_password;
    switched off again it removes the relay and the provisioning, the databases stay. #}
{%- set public = salt['pillar.get']('netbox:config_context:grafana_public', {}) %}
{%- if 'grafana_server' in salt['pillar.get']('netbox:tag_list', []) %}
{%- if public.get('enabled') %}

/etc/telegraf-public/release.star:
  file.managed:
    - source: salt://grafana/public/release.star.jinja
    - template: jinja
    - makedirs: True
    - user: root
    - group: telegraf
    - mode: '0640'
    - show_changes: False

/etc/telegraf-public/telegraf.conf:
  file.managed:
    - source: salt://grafana/public/telegraf-public.conf.jinja
    - template: jinja
    - user: root
    - group: telegraf
    - mode: '0640'
    - show_changes: False
    - require:
      - file: /etc/telegraf-public/release.star

/etc/systemd/system/telegraf-public.service:
  file.managed:
    - source: salt://grafana/public/telegraf-public.service
    - require:
      - file: /etc/telegraf-public/release.star

telegraf-public:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/telegraf-public.service
  service.running:
    - enable: True
    - require:
      - cmd: telegraf-public
    - watch:
      - file: /etc/telegraf-public/release.star
      - file: /etc/telegraf-public/telegraf.conf
      - file: /etc/systemd/system/telegraf-public.service

{%- if public.get('flow_host') %}

flow-public:
  pkg.installed:
    - name: socat
  file.managed:
    - name: /etc/systemd/system/flow-public.service
    - source: salt://grafana/public/flow-public.service.jinja
    - template: jinja
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: flow-public
  service.running:
    - enable: True
    - require:
      - pkg: flow-public
      - cmd: flow-public
    - watch:
      - file: flow-public
{%- endif %}

{#- without the private files neither relay nor data sources change, so Grafana is not restarted either #}
/etc/grafana/provisioning/datasources/public.yaml:
  file.managed:
    - source: salt://grafana/public/datasources.yaml.jinja
    - template: jinja
    - user: root
    - group: grafana
    - mode: '0640'
    - show_changes: False
    - require:
      - pkg: grafana
      - file: /etc/telegraf-public/release.star
      - file: /var/lib/grafana-public/dashboards
    - watch_in:
      - service: grafana

/etc/grafana/provisioning/dashboards/public.yaml:
  file.managed:
    - source: salt://grafana/public/dashboards.yaml.jinja
    - template: jinja
    - user: root
    - group: grafana
    - mode: '0640'
    - require:
      - pkg: grafana
      - file: /var/lib/grafana-public/dashboards
    - watch_in:
      - service: grafana

{#- not in this repository (grafana/dashboards/README.md); without the files on the master this fails and changes nothing.
    Grafana reads them again every minute, no restart #}
/var/lib/grafana-public/dashboards:
  file.recurse:
    - source: salt://grafana/public/dashboards
    - include_pat: '*.json'
    - clean: True
    - makedirs: True
    - dir_mode: '0755'
    - file_mode: '0644'
{%- endif %}
{%- if not public.get('enabled') or not public.get('flow_host') %}

flow-public:
  service.dead:
    - enable: False
  file.absent:
    - name: /etc/systemd/system/flow-public.service
    - require:
      - service: flow-public
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: flow-public
{%- endif %}
{%- if not public.get('enabled') %}

telegraf-public:
  service.dead:
    - enable: False
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/telegraf-public.service

/etc/systemd/system/telegraf-public.service:
  file.absent:
    - require:
      - service: telegraf-public

/etc/telegraf-public:
  file.absent:
    - require:
      - service: telegraf-public

{%- for path in ['/etc/grafana/provisioning/datasources/public.yaml', '/etc/grafana/provisioning/dashboards/public.yaml'] %}

{{ path }}:
  file.absent:
    - watch_in:
      - service: grafana
{%- endfor %}

/var/lib/grafana-public:
  file.absent:
    - require:
      - file: /etc/grafana/provisioning/dashboards/public.yaml
{%- endif %}
{%- endif %}
