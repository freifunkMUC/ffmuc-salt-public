### github-downloader rules
/usr/local/bin/firmware-downloader:
  file.managed:
    - source: salt://github-downloader/firmware-downloader
    - mode: "0755"
/usr/local/bin/ffmeet-downloader:
  file.managed:
    - source: salt://github-downloader/ffmeet-downloader
    - mode: "0755"
/usr/local/bin/firmware-legacy-merger:
  file.managed:
    - source: salt://github-downloader/firmware-legacy-merger
    - mode: "0755"
/usr/local/bin/firmware-erx-stage1:
  file.managed:
    - source: salt://github-downloader/firmware-erx-stage1
    - mode: "0755"
/usr/local/bin/xrx500-downloader:
  file.managed:
    - source: salt://github-downloader/xrx500-downloader
    - mode: "0755"

# xrx500-downloader unpacks GitHub Actions artifacts, which are zip files; ffmeet-downloader reads the API with jq.
github-downloader-dependencies:
  pkg.installed:
    - pkgs:
      - unzip
      - jq

{%- for unit in ["service", "timer"] %}
/etc/systemd/system/ffmuc-ffmeet-downloader.{{ unit }}:
  file.managed:
    - source: salt://github-downloader/ffmuc-ffmeet-downloader.{{ unit }}
{%- endfor %}

systemd-reload-ffmuc-ffmeet-downloader:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-ffmeet-downloader.service
      - file: /etc/systemd/system/ffmuc-ffmeet-downloader.timer

ffmuc-ffmeet-downloader-timer:
  service.running:
    - name: ffmuc-ffmeet-downloader.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-ffmeet-downloader
      - file: /usr/local/bin/ffmeet-downloader
      - pkg: github-downloader-dependencies
    - watch:
      - file: /etc/systemd/system/ffmuc-ffmeet-downloader.timer

{# GitHub only serves workflow artifacts to authenticated clients, even for public repositories.
   xrx500-downloader reads its token from this file. #}
{% if salt['pillar.get']('netbox:config_context:github_downloader:token') %}
/etc/github-downloader/token:
  file.managed:
    - contents_pillar: netbox:config_context:github_downloader:token
    - user: root
    - group: root
    - mode: "0600"
    - makedirs: True
    - dir_mode: "0700"
    - show_changes: False

{#- Without a token every run would fail, so the timer depends on it as well. #}
{%- for unit in ["service", "timer"] %}
/etc/systemd/system/ffmuc-xrx500-downloader.{{ unit }}:
  file.managed:
    - source: salt://github-downloader/ffmuc-xrx500-downloader.{{ unit }}
{%- endfor %}

systemd-reload-ffmuc-xrx500-downloader:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-xrx500-downloader.service
      - file: /etc/systemd/system/ffmuc-xrx500-downloader.timer

ffmuc-xrx500-downloader-timer:
  service.running:
    - name: ffmuc-xrx500-downloader.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-xrx500-downloader
      - file: /etc/github-downloader/token
      - file: /usr/local/bin/xrx500-downloader
      - pkg: github-downloader-dependencies
    - watch:
      - file: /etc/systemd/system/ffmuc-xrx500-downloader.timer
{% endif %}

# Keeps the newest releases per kind and everything a link passes through; removes nothing while a link is broken.
/etc/systemd/system/ffmuc-firmware-prune.service:
  file.managed:
    - source: salt://github-downloader/ffmuc-firmware-prune.service

{#- One mirror a day, by the number in the host name: the others still hold what a run should not have removed. #}
/etc/systemd/system/ffmuc-firmware-prune.timer:
  file.managed:
    - source: salt://github-downloader/ffmuc-firmware-prune.timer.jinja
    - template: jinja
    - context:
        day: {{ ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][(grains.id[12:13] | int + 4) % 7] }}

systemd-reload-ffmuc-firmware-prune:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-firmware-prune.service
      - file: /etc/systemd/system/ffmuc-firmware-prune.timer

ffmuc-firmware-prune-timer:
  service.running:
    - name: ffmuc-firmware-prune.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-firmware-prune
      - file: /usr/local/bin/firmware-downloader
    - watch:
      - file: /etc/systemd/system/ffmuc-firmware-prune.timer

# Maps and website: the CI of each repository publishes its build in the release "web-build", the web frontends
# fetch it. Only builds attested for this workflow on main are installed, repo_id is GitHub's number of the repository.
# The trees are the top-level directories of the archive; the users own the web roots.
{%- set web_builds = {
  'meshviewer': {
    'repo': 'freifunkMUC/meshviewer',
    'repo_id': 363908426,
    'workflow': 'deploy.yaml',
    'user': 'deploy-map',
    'trees': {
      'map.ffmuc.net': '/srv/www/map.ffmuc.net',
      'map.ffdon.net': '/srv/www/map.ffdon.net',
      'map-parker.ffmuc.net': '/srv/www/map-parker.ffmuc.net',
    },
  },
  'website': {
    'repo': 'freifunkMUC/freifunkmuc.github.io',
    'repo_id': 23541288,
    'workflow': 'deploy.yml',
    'user': 'deploy-ffmuc',
    'trees': {'ffmuc.net': '/srv/www/ffmuc.net/_site'},
  },
} %}

/usr/local/bin/web-fetch:
  file.managed:
    - source: salt://github-downloader/web-fetch
    - mode: "0755"

web-fetch-dependencies:
  pkg.installed:
    - pkgs:
      - cosign
      - curl
      - openssl
      - rsync
      - zstd

# The service can only start if its web root exists; those of the maps come from nginx.
/srv/www/ffmuc.net/_site:
  file.directory:
    - user: deploy-ffmuc
    - mode: "0755"
    - makedirs: True

{%- for name, build in web_builds.items() %}
{%- for unit in ["service", "timer"] %}
/etc/systemd/system/ffmuc-web-fetch-{{ name }}.{{ unit }}:
  file.managed:
    - source: salt://github-downloader/ffmuc-web-fetch.{{ unit }}.jinja
    - template: jinja
    - context:
        name: {{ name }}
        repo: {{ build.repo }}
        repo_id: {{ build.repo_id }}
        workflow: {{ build.workflow }}
        user: {{ build.user }}
        trees: {{ build.trees | json }}
{%- endfor %}

systemd-reload-ffmuc-web-fetch-{{ name }}:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/ffmuc-web-fetch-{{ name }}.service
      - file: /etc/systemd/system/ffmuc-web-fetch-{{ name }}.timer

ffmuc-web-fetch-{{ name }}-timer:
  service.running:
    - name: ffmuc-web-fetch-{{ name }}.timer
    - enable: True
    - require:
      - cmd: systemd-reload-ffmuc-web-fetch-{{ name }}
      - file: /usr/local/bin/web-fetch
      - pkg: github-downloader-dependencies
      - pkg: web-fetch-dependencies
    - watch:
      - file: /etc/systemd/system/ffmuc-web-fetch-{{ name }}.timer
{%- endfor %}
