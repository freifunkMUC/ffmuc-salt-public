###
# Map backend files (docker07), for the Komodo stack docker07/map-backend (stacks/docker07/map-backend).
# Directories for the data (uid 65532 = the containers' user), the yanic config and the unified-respondd config.
# Pillar (master: /srv/docker/salt/pillar/komodo-secrets/docker07.sls, never in Git):
#   map_backend:unified_respondd   the whole unified-respondd config (controller credentials; interface lo, ::1, port 11002)
#   map_backend:influxdb           address, database, username, password, [insecure_skip_verify]; used from the cutover on
# Apply this state BEFORE the stack is deployed (a missing file mount would become a directory).
###

{%- set uid = 65532 %}
{%- set base = '/srv/docker/map-backend' %}
{#- The sink is the only InfluxDB writer; the collector's output was removed in the same change (yanic/yanic.conf.tmpl). #}
{%- set influxdb_enabled = True %}

{%- if not salt['pillar.get']('map_backend:unified_respondd', {}) %}
map-backend-config-missing:
  test.fail_without_changes:
    - name: "pillar map_backend:unified_respondd is missing"
{%- elif influxdb_enabled and not salt['pillar.get']('map_backend:influxdb:password', '') %}
map-backend-influxdb-missing:
  test.fail_without_changes:
    - name: "pillar map_backend:influxdb is missing"
{%- else %}
{{ base }}:
  file.directory:
    - user: root
    - group: root
    - mode: "0755"
    - makedirs: True

{%- for d in ['state', 'www', 'internal'] %}
{{ base }}/{{ d }}:
  file.directory:
    - user: {{ uid }}
    - group: {{ uid }}
    - mode: "0755"
    - require:
      - file: {{ base }}
{%- endfor %}

# from the pillar directly, so the credentials are neither in the rendered state nor in its diff
{{ base }}/unified-respondd.yaml:
  file.serialize:
    - serializer: yaml
    - dataset_pillar: map_backend:unified_respondd
    - user: {{ uid }}
    - group: {{ uid }}
    - mode: "0600"
    - show_changes: False
    - require:
      - file: {{ base }}

# holds the InfluxDB password from the cutover on
{{ base }}/yanic.conf:
  file.managed:
    - source: salt://map-backend/files/yanic.conf.jinja
    - template: jinja
    - context:
        influxdb_enabled: {{ influxdb_enabled }}
    - user: {{ uid }}
    - group: {{ uid }}
    - mode: "0600"
    - show_changes: False
    - require:
      - file: {{ base }}
{%- endif %}
