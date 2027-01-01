#
# DNS zone export (Gcore, Cloudflare) for the backup. Runs as a rustic dump: NetBox config context
# backup.dump_commands {"dns-zones.json": "/usr/local/sbin/ffmuc-dns-export"}; Icinga ffmuc_dumps alerts
# when the file is missing or older than 26 h. Tokens dns_export.gcore_token and dns_export.cloudflare_token in
# the same context; without both everything is removed.
# Way back: remove the context, highstate.
#
{%- set gcore = salt['pillar.get']('netbox:config_context:dns_export:gcore_token') %}
{%- set cloudflare = salt['pillar.get']('netbox:config_context:dns_export:cloudflare_token') %}

{%- if gcore and cloudflare %}
/etc/ffmuc-dns-export.env:
  file.managed:
    - mode: "0600"
    - show_changes: False
    - contents: |
        GCORE_API_TOKEN={{ gcore }}
        CLOUDFLARE_API_TOKEN={{ cloudflare }}

/usr/local/sbin/ffmuc-dns-export:
  file.managed:
    - source: salt://dns-export/files/ffmuc-dns-export.py
    - mode: "0755"
    - require:
      - file: /etc/ffmuc-dns-export.env
{%- else %}
/etc/ffmuc-dns-export.env:
  file.absent

/usr/local/sbin/ffmuc-dns-export:
  file.absent
{%- endif %}
