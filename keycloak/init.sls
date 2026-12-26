###
# Keycloak ALTCHA registration provider (docker07)
# The Komodo stack docker07/keycloak mounts /srv/docker/keycloak/providers read-only at /opt/keycloak/providers; `kc.sh start`
# (not --optimized) picks the JAR up at the next boot. Apply this state BEFORE the stack is deployed and the flow is bound;
# after a version bump restart the stack (Komodo) so Keycloak loads the new JAR.
# Upstream: https://git.lacontrevoie.fr/lacontrevoie/keycloak-altcha (MIT, built against Keycloak 26.6.3). Version bump by hand:
# new sha256 (Renovate bumps the version, the PR must add the hash), then test registration on the new Keycloak before it goes live.
###

{#- renovate: datasource=gitea-releases depName=lacontrevoie/keycloak-altcha registryUrl=https://git.lacontrevoie.fr #}
{%- set altcha_version = '2.1.0' %}
{%- set altcha_sha256 = 'bc6b413820a6aa26640a86e34beed9b92f2ac4ad64b20d80ee472434606e45b5' %}

keycloak-providers-dir:
  file.directory:
    - name: /srv/docker/keycloak/providers
    - user: root
    - group: root
    - mode: "0755"
    - makedirs: True
    # an old JAR is removed after a version bump (files of other states in this directory are kept)
    - clean: True

keycloak-altcha-jar:
  file.managed:
    - name: /srv/docker/keycloak/providers/keycloak-altcha-{{ altcha_version }}.jar
    - source: https://git.lacontrevoie.fr/lacontrevoie/keycloak-altcha/releases/download/{{ altcha_version }}/keycloak-altcha-jar-with-dependencies.jar
    - source_hash: sha256={{ altcha_sha256 }}
    - user: root
    - group: root
    - mode: "0644"
    - makedirs: True
    # require_in: clean on the directory keeps only files of states it requires
    - require_in:
      - file: keycloak-providers-dir
