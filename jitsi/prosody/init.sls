##
# Prosody for jitsi (WIP)
##
{%- from "jitsi/map.jinja" import jitsi with context %}

{% if jitsi.prosody.enabled %}
{%- set lua_version = jitsi.prosody.lua_version | string %}

prosody-repo-key:
  cmd.run:
    - name: "curl -fsSL https://prosody.im/files/prosody-debian-packages.key | gpg --batch --yes --dearmor -o /usr/share/keyrings/prosody-keyring.gpg.tmp && mv /usr/share/keyrings/prosody-keyring.gpg.tmp /usr/share/keyrings/prosody-keyring.gpg"
    - creates: /usr/share/keyrings/prosody-keyring.gpg

prosody-repo:
  file.managed:
    - name: /etc/apt/sources.list.d/prosody.list
    - contents: "deb [signed-by=/usr/share/keyrings/prosody-keyring.gpg] http://packages.prosody.im/debian {{ grains.oscodename }} main"
    - require:
      - cmd: prosody-repo-key

prosody-repo-update:
  cmd.run:
    - name: apt-get update -o Dir::Etc::sourcelist=sources.list.d/prosody.list -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0
    - onchanges:
      - file: prosody-repo

prosody-dependencies:
  pkg.installed:
    - pkgs:
      #- libssl-dev
      #- gcc
      - lua-basexx
      - lua-cjson
      #- lua-event
      - lua-cyrussasl
      - lua-inspect
      - lua-luaossl
      - lua-sec
      - lua-unbound
      - luarocks
      - lua{{ lua_version }}
      - liblua{{ lua_version }}-dev

old-prosody:
  pkg.removed:
    - name: prosody-0.11
    - required_in:
      pkg: prosody

{#- /usr/bin/prosody runs `env lua`; without this pin the interpreter depends on install order.
    The restart (watch on prosody and prosody-v@N) is intended: running processes keep the old Lua. #}
prosody-lua-interpreter:
  cmd.run:
    - name: update-alternatives --set lua-interpreter /usr/bin/lua{{ lua_version }}
    - unless: test "$(readlink -f /etc/alternatives/lua-interpreter)" = /usr/bin/lua{{ lua_version }}
    - require:
      - pkg: prosody-dependencies

{% for luapkg in [
  "net-url 0.9-1"
] %}
luarocks-{{ luapkg }}:
  cmd.run:
    - name: "luarocks --lua-version={{ lua_version }} install {{ luapkg }}"
    - unless: "luarocks --lua-version={{ lua_version }} list --porcelain {{ luapkg.split(' ')[0] }} | grep -q '{{ luapkg.split(' ')[1] }}'"
    - require:
      - pkg: prosody-dependencies
{% endfor %}{# luapkg #}
{#- accept full package versions (13.0.7-1~jammy2) as well as the legacy short form (13.0.2-1);
    the codename in a full version is replaced by the minion's so one pin works across releases #}
{%- set prosody_pin = jitsi.prosody.version | string %}
{%- if '~' in prosody_pin %}
{%-   set prosody_base, prosody_suffix = prosody_pin.split('~', 1) %}
{%-   set prosody_version = prosody_base ~ '~' ~ grains.oscodename ~ (prosody_suffix | regex_replace('^[a-z]+', '')) %}
{%- else %}
{%-   set prosody_version = prosody_pin ~ '~' ~ grains.oscodename ~ '1' %}
{%- endif %}
prosody:
  pkg.installed:
    - name: prosody
    - version: "{{ prosody_version }}"
    - hold: True
    - update_holds: True
    - require:
      - file: prosody-repo
      - cmd: prosody-repo-update
  service.running:
    - enable: True
    #- reload: True
    - watch:
      - cmd: prosody-lua-interpreter
      - cmd: luarocks-net-url 0.9-1
      - file: /etc/prosody/prosody.cfg.lua
      - file: /etc/prosody/conf.d/{{ jitsi.public_domain }}.cfg.lua
      - file: /usr/local/share/ffmuc-prosody-plugins/mod_ffmuc_signed_rooms.lua
      {%- if jitsi.lobby_enabled and jitsi.default_lobby.enabled %}
      - file: /usr/local/share/ffmuc-prosody-plugins/mod_ffmuc_default_lobby.lua
      {%- endif %}

{#- Download and extract the Prosody plugins of Jitsi. A version without a checksum in jitsi/defaults.yaml fails here
    and leaves the installed plugins alone. #}
{%- set plugins = jitsi.jitsi_meet_prosody %}
{%- set plugins_sha256 = plugins.sha256.get(plugins.version) %}
download-jitsi-meet-prosody:
{%- if plugins_sha256 %}
  file.managed:
    - source: https://download.jitsi.org/stable/jitsi-meet-prosody_{{ plugins.version }}_all.deb
    - source_hash: sha256={{ plugins_sha256 }}
    - name: /var/cache/apt/archives/jitsi-meet-prosody.deb
{%- else %}
  test.fail_without_changes:
    - name: "jitsi/defaults.yaml has no sha256 for jitsi-meet-prosody {{ plugins.version }}"
{%- endif %}

extract_prosody_modules:
  cmd.run:
    - name: rm -rf /var/cache/jitsi-prosody-modules && dpkg -x /var/cache/apt/archives/jitsi-meet-prosody.deb /var/cache/jitsi-prosody-modules
    - require:
      - {{ 'file' if plugins_sha256 else 'test' }}: download-jitsi-meet-prosody

copy-prosody-plugins:
  file.rename:
    - name: /usr/share/jitsi-meet/prosody-plugins
    - source: /var/cache/jitsi-prosody-modules/usr/share/jitsi-meet/prosody-plugins
    - makedirs: True
    - force: True
    - require:
      - cmd: extract_prosody_modules

remove-temporary-files:
  file.absent:
    - names:
      - /var/cache/apt/archives/jitsi-meet-prosody.deb
      - /var/cache/jitsi-prosody-modules
    - require:
      - file: copy-prosody-plugins
    - require_in:
      - service: prosody

/usr/local/share/ffmuc-prosody-plugins/mod_ffmuc_signed_rooms.lua:
  file.managed:
    - source: salt://jitsi/prosody/files/mod_ffmuc_signed_rooms.lua
    - makedirs: True
    - mode: "0644"

{%- if jitsi.lobby_enabled and jitsi.default_lobby.enabled %}
/usr/local/share/ffmuc-prosody-plugins/mod_ffmuc_default_lobby.lua:
  file.managed:
    - source: salt://jitsi/prosody/files/mod_ffmuc_default_lobby.lua
    - makedirs: True
    - mode: "0644"
{%- endif %}

/etc/prosody/prosody.cfg.lua:
  file.managed:
    - source: salt://jitsi/prosody/prosody.cfg.lua.jinja
    - template: jinja
    - show_changes: False

/etc/prosody/conf.d/{{ jitsi.public_domain }}.cfg.lua:
  file.managed:
    - source: salt://jitsi/prosody/domain.cfg.lua.jinja
    - makedirs: True
    - template: jinja
    - show_changes: False  # held the jicofo component secret; its removal would land in the job cache

/etc/systemd/system/prosody.service.d/override.conf:
  file.managed:
    - makedirs: True
    - contents: |
        [Unit]
        Wants=nebula.service
        After=nebula.service
        [Service]
        LimitNOFILE=65000:65000
        MemoryHigh=3G
        MemoryMax=4G

{#- cgroup limits take effect on daemon-reload, no restart of the running Prosody #}
prosody-override-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/prosody.service.d/override.conf

{#- adduser under internal_plain writes the account and then fails on enable (that provider has none) with exit 1;
    the account file decides (internal_plain ignores the disabled flag it leaves) #}
jicofo-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.jicofo.username }}@{{ jitsi.xmpp.auth_domain }} || test -e /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jicofo.username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.jicofo.password ~ "\n" ~ jitsi.jicofo.password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jicofo.username | replace('-', '%2d') | replace('_', '%5f') }}.dat

jicofo-mod_roster:
  cmd.run:
    - name: "prosodyctl mod_roster_command subscribe focus.{{ jitsi.public_domain }} {{ jitsi.jicofo.username }}@{{ jitsi.xmpp.auth_domain }}"

jvb-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.videobridge.username }}@{{ jitsi.xmpp.auth_domain }} || test -e /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.videobridge.username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.videobridge.password ~ "\n" ~ jitsi.videobridge.password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.videobridge.username | replace('-', '%2d') | replace('_', '%5f') }}.dat

{%- if jitsi.jibri_enabled %}
jibri-control-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.jibri.xmpp.control_login.username }}@{{ jitsi.jibri.xmpp.control_login.domain }} || test -e /var/lib/prosody/{{ jitsi.jibri.xmpp.control_login.domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jibri.xmpp.control_login.username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.jibri.xmpp.control_login.password ~ "\n" ~ jitsi.jibri.xmpp.control_login.password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ jitsi.jibri.xmpp.control_login.domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jibri.xmpp.control_login.username | replace('-', '%2d') | replace('_', '%5f') }}.dat

jibri-recorder-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.jibri.xmpp.call_login.username }}@{{ jitsi.jibri.xmpp.call_login.domain }} || test -e /var/lib/prosody/{{ jitsi.jibri.xmpp.call_login.domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jibri.xmpp.call_login.username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.jibri.xmpp.call_login.password ~ "\n" ~ jitsi.jibri.xmpp.call_login.password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ jitsi.jibri.xmpp.call_login.domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jibri.xmpp.call_login.username | replace('-', '%2d') | replace('_', '%5f') }}.dat
{% endif %}

{%- if jitsi.transcription.enabled %}
{%- set recorder_domain = "recorder." ~ jitsi.public_domain %}
transcriber-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.transcription.transcriber_username }}@{{ recorder_domain }} || test -e /var/lib/prosody/{{ recorder_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.transcription.transcriber_username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.transcription.transcriber_password ~ "\n" ~ jitsi.transcription.transcriber_password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ recorder_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.transcription.transcriber_username | replace('-', '%2d') | replace('_', '%5f') }}.dat

jigasi-auth:
  cmd.run:
    - name: "prosodyctl adduser {{ jitsi.transcription.jigasi_username }}@{{ jitsi.xmpp.auth_domain }} || test -e /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.transcription.jigasi_username | replace('-', '%2d') | replace('_', '%5f') }}.dat"
    - stdin: {{ (jitsi.transcription.jigasi_password ~ "\n" ~ jitsi.transcription.jigasi_password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody/{{ jitsi.xmpp.auth_domain.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.transcription.jigasi_username | replace('-', '%2d') | replace('_', '%5f') }}.dat
{% endif %}

{%- if jitsi.visitors.enabled %}
{#- visitor prosodies (vnodes), see jitsi-meet resources/extra-large-conference #}
/etc/systemd/system/prosody-v@.service:
  file.managed:
    - source: salt://jitsi/prosody/files/prosody-v@.service

prosody-v-daemon-reload:
  cmd.run:
    - name: systemctl daemon-reload
    - onchanges:
      - file: /etc/systemd/system/prosody-v@.service

{%- set vauth = "auth." ~ jitsi.visitors.domain %}
{%- for i in range(1, jitsi.visitors.vnodes | int + 1) %}

/etc/prosody-v{{ i }}/prosody.cfg.lua:
  file.managed:
    - source: salt://jitsi/prosody/prosody-v.cfg.lua.jinja
    - template: jinja
    - makedirs: True
    - user: root
    - group: prosody
    - mode: "0640"
    - show_changes: False
    - context:
        vnode: {{ i }}
    - require:
      - pkg: prosody

/etc/prosody-v{{ i }}/certs:
  file.symlink:
    - target: /etc/prosody/certs
    - makedirs: True

prosody-v@{{ i }}:
  service.running:
    - enable: True
    - require:
      - cmd: prosody-v-daemon-reload
      - file: /etc/prosody-v{{ i }}/certs
      - file: copy-prosody-plugins
    - watch:
      - cmd: prosody-lua-interpreter
      - cmd: luarocks-net-url 0.9-1
      - file: /etc/prosody-v{{ i }}/prosody.cfg.lua
      - file: /etc/systemd/system/prosody-v@.service

jicofo-auth-v{{ i }}:
  cmd.run:
    - name: "prosodyctl --config /etc/prosody-v{{ i }}/prosody.cfg.lua adduser {{ jitsi.jicofo.username }}@{{ vauth }}"
    - stdin: {{ (jitsi.jicofo.password ~ "\n" ~ jitsi.jicofo.password ~ "\n") | tojson }}
    - output_loglevel: quiet
    - creates: /var/lib/prosody-v{{ i }}/{{ vauth.replace('.', '%2e').replace('-', '%2d') }}/accounts/{{ jitsi.jicofo.username | replace('-', '%2d') | replace('_', '%5f') }}.dat
    - require:
      - service: prosody-v@{{ i }}
{% endfor %}{# vnode #}
{% endif %}{# visitors enabled #}

{% for domain in [ jitsi.public_domain , jitsi.xmpp.auth_domain ] %}
prosody-{{ domain }}-cert:
  cmd.run:
    - name: "yes '' | /usr/bin/prosodyctl cert generate {{ domain }}"
    - creates: /var/lib/prosody/{{ domain }}.crt

{% for ext in ["crt", "key"] %}
/etc/prosody/certs/{{ domain }}.{{ ext }}:
  file.symlink:
    - target: /var/lib/prosody/{{ domain }}.{{ ext }}

{% endfor %}{# ext #}
{% endfor %}{# domain #}

/usr/local/share/ca-certificates/{{ jitsi.xmpp.auth_domain }}.crt:
  file.symlink:
    - target: /var/lib/prosody/{{ jitsi.xmpp.auth_domain }}.crt

update-certificates:
  cmd.run:
    - name: "/usr/sbin/update-ca-certificates --fresh"

{# community modules which are neither in prosody core nor in jitsi-meet-prosody #}
{%- set modules_rev = "4fad131d34c5d8637a29e5b6cd52cfaa89acfa21" %}
{% for component, sha256 in {
  "mod_reload_components": "61c44e00b79112135eb736060b5ec8d2fd2378bbdab544a16a5d2fba01d9290b",
  "mod_reload_modules": "9114bbc16377ed25a1577aebe870bb2551afe5d371010d6ba25c6bb930023b80",
}.items() %}
/usr/lib/prosody/modules/{{ component }}.lua:
  file.managed:
    - source: https://hg.prosody.im/prosody-modules/raw-file/{{ modules_rev }}/{{ component }}/{{ component }}.lua
    - source_hash: sha256={{ sha256 }}
    - watch_in:
      - service: prosody

{% endfor %}{# for component #}

{#- These used to be fetched from jitsi-meet master / prosody-modules tip into the core module dir.
    jitsi-meet-prosody (plugin_paths) ships matching versions; stale copies would otherwise be picked up
    for modules upstream removed. mod_smacks is a prosody core module again and comes with the package. #}
stale-prosody-modules:
  file.absent:
    - names:
{%- for component in [
  "ext_events.lib",
  "mod_auth_token",
  "mod_av_moderation",
  "mod_av_moderation_component",
  "mod_client_proxy",
  "mod_conference_duration",
  "mod_conference_duration_component",
  "mod_end_conference",
  "mod_jitsi_session",
  "mod_muc_breakout_rooms",
  "mod_muc_domain_mapper",
  "mod_muc_lobby_rooms",
  "mod_muc_meeting_id",
  "mod_room_metadata",
  "mod_room_metadata_component",
  "mod_roster_command",
  "mod_speakerstats",
  "mod_speakerstats_component",
  "token_auth_utils.lib",
  "util.lib",
] %}
      - /usr/lib/prosody/modules/{{ component }}.lua
{%- endfor %}
    - watch_in:
      - service: prosody


{#- mod_smacks keeps one smacks_h file per user and prunes it only on that user's next login;
    random guest usernames never return (jicofo03 ran out of inodes, 18.11.2026). #}
{%- for unit in ["service", "timer"] %}
/etc/systemd/system/prosody-smacks-h-cleanup.{{ unit }}:
  file.managed:
    - source: salt://jitsi/prosody/files/prosody-smacks-h-cleanup.{{ unit }}
{%- endfor %}

systemd-reload-prosody-smacks-h-cleanup:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/prosody-smacks-h-cleanup.service
      - file: /etc/systemd/system/prosody-smacks-h-cleanup.timer

prosody-smacks-h-cleanup-timer:
  service.running:
    - name: prosody-smacks-h-cleanup.timer
    - enable: True
    - require:
      - cmd: systemd-reload-prosody-smacks-h-cleanup

{#- Temporary: mod_bosh (13.0.8) keeps an already finished request in session.requests when a deferred
    (out-of-order) request dies before it is processed; such sessions never expire. Remove once fixed upstream. #}
/usr/local/sbin/prosody-bosh-cleanup:
  file.managed:
    - source: salt://jitsi/prosody/files/prosody-bosh-cleanup.sh
    - mode: '0755'

{%- for unit in ["service", "timer"] %}
/etc/systemd/system/prosody-bosh-cleanup.{{ unit }}:
  file.managed:
    - source: salt://jitsi/prosody/files/prosody-bosh-cleanup.{{ unit }}
{%- endfor %}

systemd-reload-prosody-bosh-cleanup:
  cmd.run:
    - name: systemctl --system daemon-reload
    - onchanges:
      - file: /etc/systemd/system/prosody-bosh-cleanup.service
      - file: /etc/systemd/system/prosody-bosh-cleanup.timer

prosody-bosh-cleanup-timer:
  service.running:
    - name: prosody-bosh-cleanup.timer
    - enable: True
    - require:
      - file: /usr/local/sbin/prosody-bosh-cleanup
      - cmd: systemd-reload-prosody-bosh-cleanup

{% endif %}{# if jitsi.prosody.enabled #}
