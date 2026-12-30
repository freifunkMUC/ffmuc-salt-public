#!/bin/bash
# Managed by Salt (login-fence/init.sls). Closes Keycloak and Vaultwarden on this host while the NetBox key
# login_standby.active names another host. Override (never fence): touch /var/lib/ffmuc-login-fence/override
set -u
STATE=${STATE:-/var/lib/ffmuc-login-fence}
HOME_HOST=${HOME_HOST:-docker07}
PORTS=${PORTS:-8081,11001}
CONTAINERS=${CONTAINERS:-keycloak-keycloak-1 vaultwarden}
MAX_SILENCE=${MAX_SILENCE:-900}  # seconds without this script seeing itself as active host, after which "unknown" fences
mkdir -p "$STATE"

rule() { iptables -w -t raw "$1" PREROUTING -i nebula0 -p tcp -m multiport --dports "$PORTS" -j DROP; }

active=$(timeout 45 salt-call --out=json config.get netbox:config_context:login_standby:active 2>/dev/null |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["local"])' 2>/dev/null)
case $active in
  docker04 | docker07) echo "$active" > "$STATE/active" ;;
  *)  # master or NetBox unreachable: keep the last answer only if this host was up and active recently
    if [ -f "$STATE/alive" ] && [ $(($(date +%s) - $(stat -c %Y "$STATE/alive"))) -lt "$MAX_SILENCE" ]; then
      active=$(cat "$STATE/active" 2>/dev/null || echo "$HOME_HOST")
    else
      active=unknown
    fi ;;
esac
[ -e "$STATE/override" ] && active=$HOME_HOST

if [ "$active" = "$HOME_HOST" ]; then
  while rule -C 2>/dev/null; do rule -D; done
  if [ -s "$STATE/stopped" ] && docker info >/dev/null 2>&1; then
    # shellcheck disable=SC2046  # container names without spaces
    docker start $(cat "$STATE/stopped") >/dev/null && rm -f "$STATE/stopped"
  fi
  touch "$STATE/alive"
else
  rule -C 2>/dev/null || { rule -I && echo "fenced: active host is $active"; }
  if docker info >/dev/null 2>&1; then
    for c in $CONTAINERS; do
      [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] || continue
      docker stop "$c" >/dev/null && echo "$c" >> "$STATE/stopped" && echo "stopped $c"
    done
  fi
fi
