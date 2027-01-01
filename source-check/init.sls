#
# Count packets from mesh clients with a source address outside our own ranges (BCP 38). Counts only, drops nothing.
# Opt-in per gateway: grain source_check_count: True
#
{% if salt['grains.get']('source_check_count') %}
nftables_source_check_pkg:
  pkg.installed:
    - name: nftables

/etc/nftables-source-check.nft:
  file.managed:
    - source: salt://source-check/source-check.nft.jinja
    - template: jinja
    - user: root
    - group: root
    - mode: "0644"
    - check_cmd: /usr/sbin/nft -c -f
    - require:
      - pkg: nftables_source_check_pkg

/etc/systemd/system/source-check-nft.service:
  file.managed:
    - contents: |
        # Managed with Salt
        [Unit]
        Description=Count foreign source addresses (nftables table inet source_check)

        [Service]
        Type=oneshot
        RemainAfterExit=yes
        ExecStart=/usr/sbin/nft -f /etc/nftables-source-check.nft
        ExecStop=-/usr/sbin/nft delete table inet source_check

        [Install]
        WantedBy=multi-user.target

source-check-nft:
  service.running:
    - enable: True
    - require:
      - file: /etc/nftables-source-check.nft
      - file: /etc/systemd/system/source-check-nft.service

source_check_reload:
  cmd.run:
    - name: /usr/sbin/nft -f /etc/nftables-source-check.nft
    - onchanges:
      - file: /etc/nftables-source-check.nft
    - require:
      - service: source-check-nft
{% endif %}
