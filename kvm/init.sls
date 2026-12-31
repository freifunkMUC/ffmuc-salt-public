#
# KVM host
#
{%- set role = salt['pillar.get']('netbox:role:name') %}


{% if 'vmhost' in role %}
virt-pkgs:
  pkg.installed:
    - pkgs:
      - xmlstarlet
      - netcat-openbsd
      - ipmitool
      - lm-sensors

/etc/libvirt/hooks/qemu:
  file.managed:
    - source: salt://kvm/qemu-hook
    - mode: "0755"
    - require:
      - pkg: virt-pkgs

{#- A failed test leaves nvme-selftest@<kind>.service failed, which icinga reports (failed-units) #}
/usr/local/sbin/nvme-selftest:
  file.managed:
    - source: salt://kvm/files/nvme_selftest.py
    - mode: "0755"

{% for unit in ['nvme-selftest@.service', 'nvme-selftest-short.timer', 'nvme-selftest-long.timer'] %}
/etc/systemd/system/{{ unit }}:
  file.managed:
    - source: salt://kvm/files/{{ unit }}
{% endfor %}

nvme-selftest-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/nvme-selftest@.service
      - file: /etc/systemd/system/nvme-selftest-short.timer
      - file: /etc/systemd/system/nvme-selftest-long.timer

{% for kind in ['short', 'long'] %}
nvme-selftest-{{ kind }}.timer:
  service.running:
    - enable: True
    - require:
      - file: /usr/local/sbin/nvme-selftest
      - file: /etc/systemd/system/nvme-selftest@.service
      - file: /etc/systemd/system/nvme-selftest-{{ kind }}.timer
      - cmd: nvme-selftest-daemon-reload
    - watch:
      - file: /etc/systemd/system/nvme-selftest-{{ kind }}.timer
{% endfor %}
{% endif %}
