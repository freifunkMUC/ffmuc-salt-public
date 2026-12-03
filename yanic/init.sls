{#- bump the file name and source_hash together #}
{% set yanic_deb = 'yanic_2.1.1+batmanv5-2_amd64.deb' %}
#
# yanic
#

{% set tags = salt['pillar.get']('netbox:tag_list', []) %}
{% if "yanic" in tags %}

# add yanic directory
/srv/yanic:
  file.directory:
    - makedirs: True

# internal output with owner contacts: not linked into any web root
/srv/yanic-internal:
  file.directory:
    - user: yanic
    - group: yanic
    - mode: "0750"
    - makedirs: True
    - require:
      - pkg: yanic

# Fetch the package with an integrity check, then install it from the local file
/var/cache/salt-pkgs/{{ yanic_deb }}:
  file.managed:
    - source: https://apt.ffmuc.net/{{ yanic_deb | replace('+', '%2B') }}
    - source_hash: sha256=f28ddef1adc212415a24bf7c2b6ecc21fcbb06cd56e050471f10101dd9b156fd
    - makedirs: True
    - user: root
    - group: root
    - mode: "0644"

# copy yanic binary to destination
# the binary needs to be provided by the salt-master
yanic:
  pkg.installed:
    - sources:
      - yanic: /var/cache/salt-pkgs/{{ yanic_deb }}
    - require:
      - file: /var/cache/salt-pkgs/{{ yanic_deb }}
  service.running:
    - enable: True
    - require:
      - file: /etc/yanic.conf
      - file: /etc/systemd/system/yanic.service
    - watch:
      - file: /etc/yanic.conf
      - file: /etc/systemd/system/yanic.service
      - pkg: yanic

# copy systemd yanic.service
/etc/systemd/system/yanic.service:
  file.managed:
    - source: salt://yanic/yanic.service
    - require:
      - pkg: yanic

# add configuration file
/etc/yanic.conf:
  file.managed:
    - source: salt://yanic/yanic.conf.tmpl
    - template: jinja
    - show_changes: False
    - require:
      - file: /srv/yanic
      - file: /srv/yanic-internal

{% endif %}{# yanic in tags #}
