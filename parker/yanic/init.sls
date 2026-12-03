{#- bump the file name and source_hash together #}
{% set yanic_deb = 'yanic_2.1.1+batmanv5-2_amd64.deb' %}
#
# yanic
#

{%- set role = salt['pillar.get']('netbox:role:name') %}

{%- if 'nextgen-gateway' in role or 'parker-gateway' in role %}

{%- set user = "yanic" %}

# Create Group
group-{{ user }}:
  group.present:
      - name: {{ user }}

# Create User
user-{{ user }}:
  user.present:
    - name: {{ user }}
    - shell: /bin/sh
    - home: /srv/yanic
    - createhome: True
    - groups:
      - {{ user }}
    - system: False
    - require:
      - group: group-{{ user }}

/srv/yanic:
  file.directory:
    - mode: "0755"
    - user: yanic
    - group: yanic
    - require:
      - user: user-{{ user }}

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
    - source: salt://parker/yanic/yanic.conf.tmpl
    - template: jinja
    - require:
      - file: /srv/yanic

{% endif %}{# yanic in tags #}
