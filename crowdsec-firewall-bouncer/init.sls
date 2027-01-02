###
# CrowdSec firewall bouncer: drops banned addresses in INPUT. CrowdSec itself runs in the stack mail01-crowdsec.
# Published container ports that Docker forwards (DNAT) do not pass INPUT, so bans do not reach them.
# /etc/crowdsec/bouncers/crowdsec-firewall-bouncer.yaml stays by hand on the host, it holds the API key.
###

{#- renovate: datasource=deb depName=crowdsec-firewall-bouncer-iptables registryUrl=https://packagecloud.io/crowdsec/crowdsec/any?suite=any&components=main&binaryArch=amd64 versioning=deb #}
{%- set bouncer_version = '0.0.38' %}

crowdsec-repo-key:
  file.managed:
    - name: /etc/apt/keyrings/crowdsec.asc
    - source: salt://crowdsec-firewall-bouncer/GPG-KEY-CROWDSEC.asc
    - mode: "0644"
    - require:
      - file: /etc/apt/keyrings

# the suite `any` serves every release, an OS upgrade needs no change here
crowdsec-repo:
  pkgrepo.managed:
    - humanname: CrowdSec
    - name: deb [arch={{ grains.osarch }} signed-by=/etc/apt/keyrings/crowdsec.asc] https://packagecloud.io/crowdsec/crowdsec/any/ any main
    - file: /etc/apt/sources.list.d/crowdsec_crowdsec.list
    - clean_file: True
    - require:
      - file: crowdsec-repo-key

crowdsec-firewall-bouncer-pkg:
  pkg.installed:
    - name: crowdsec-firewall-bouncer-iptables
    - version: '{{ bouncer_version }}'
    - require:
      - pkgrepo: crowdsec-repo

crowdsec-firewall-bouncer:
  service.running:
    - enable: True
    - watch:
      - pkg: crowdsec-firewall-bouncer-pkg
