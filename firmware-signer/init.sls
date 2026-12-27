{#- Receiver for the signatures of firmware manifests (https://github.com/freifunkMUC/firmware-signer).
    It only appends valid signatures of the keys in files/site.conf to manifests that exist.
    HAProxy serves it as firmware-signer.ffmuc.net, signers send to each web frontend on its own. #}
{#- renovate: datasource=github-releases depName=freifunkMUC/firmware-signer #}
{%- set signer_version = "v0.1.1" %}
{#- from SHA256SUMS, after "gh attestation verify" of the file; a new version needs a new hash #}
{%- set hash = "6ac2e1f76ba9ef57885dd28f527f6b412a8a49d0ddc39ecffc76dc95313d73fe" %}
{%- set root = "/srv/www/firmware.ffmuc.net" %}
{%- set manifests = root ~ "/*/sysupgrade/*.manifest " ~ root ~ "/*/*/sysupgrade/*.manifest" %}

firmware-signer-user:
  user.present:
    - name: firmware-signer
    - system: True
    - usergroup: True
    - home: /nonexistent
    - createhome: False
    - shell: /usr/sbin/nologin

/usr/local/bin/firmware-signer:
  file.managed:
    - source: https://github.com/freifunkMUC/firmware-signer/releases/download/{{ signer_version }}/firmware-signer_linux_amd64
    - source_hash: sha256={{ hash }}
    - user: root
    - group: root
    - mode: "0755"

{%- for name in ["site.conf", "receive.env"] %}

/etc/firmware-signer/{{ name }}:
  file.managed:
    - source: salt://firmware-signer/files/{{ name }}
    - user: root
    - group: root
    - mode: "0644"
    - makedirs: True
    - dir_mode: "0755"
{%- endfor %}

# The service may write to the manifests and to no directory, otherwise it could replace images.
firmware-signer-root:
  file.directory:
    - name: {{ root }}
    - user: root
    - group: root
    - mode: "0755"

# New releases get this from firmware-downloader and firmware-legacy-merger, this is for the rest.
firmware-signer-manifests:
  cmd.run:
    - name: find {{ manifests }} -maxdepth 0 -type f -exec chgrp firmware-signer {} + -exec chmod 0664 {} +
    - onlyif: find {{ manifests }} -maxdepth 0 -type f ! \( -group firmware-signer -perm 0664 \) | grep -q .
    - require:
      - user: firmware-signer-user

/etc/systemd/system/firmware-signer-receive.service:
  file.managed:
    - source: salt://firmware-signer/files/firmware-signer-receive.service
    - user: root
    - group: root
    - mode: "0644"

firmware-signer-daemon-reload:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/firmware-signer-receive.service

firmware-signer-receive:
  service.running:
    - enable: True
    - require:
      - user: firmware-signer-user
      - file: firmware-signer-root
      - cmd: firmware-signer-daemon-reload
    - watch:
      - file: /usr/local/bin/firmware-signer
      - file: /etc/firmware-signer/site.conf
      - file: /etc/firmware-signer/receive.env
      - file: /etc/systemd/system/firmware-signer-receive.service
