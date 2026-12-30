#!/bin/sh
# shellcheck disable=SC2012,SC2016 # ls sorts by age; the PHP code is meant literally
# Updates the enabled Nextcloud apps from the app store. Runs inside a Nextcloud container as www-data.
# A new version is installed once it has been offered for DELAY_DAYS days (kept in appconfig app_autoupdate/<app>),
# at the latest MAX_WAIT_DAYS after the first offer, so that frequent releases cannot postpone it for ever.
# EXCLUDE: space-separated app ids that stay at their version (pin). DRY_RUN=1 only reports.
# Before an update the app folder goes to <datadirectory>/app-update-backup/ (three per app kept).
# Way back: occ app:disable <app>; replace the app folder with the archive's; occ app:enable <app>; add <app> to EXCLUDE.
# Database changes of an app are not undone: for that, restore the nightly database dump. Exit 1 = something to look at.
set -eu

DELAY_DAYS=${DELAY_DAYS:-5}
MAX_WAIT_DAYS=${MAX_WAIT_DAYS:-14}
EXCLUDE=${EXCLUDE:-}
HEALTH_URL=${HEALTH_URL:-http://web:8080}
DRY_RUN=${DRY_RUN:-0}

cd /var/www/html
occ() { php occ "$@"; }
die() { echo "FAIL: $*"; exit 1; }
ready() {
  s=$(occ status --output=json) || return 1
  case $s in *'"maintenance":false'*) ;; *) return 1 ;; esac
  case $s in *'"needsDbUpgrade":false'*) ;; *) return 1 ;; esac
}
enabled() {
  occ app:list --enabled --output=json |
    php -r 'foreach (json_decode(stream_get_contents(STDIN), true)["enabled"] as $a => $v) echo "$a $v\n";'
}
# request URL: the web server answers 2xx/3xx for the first trusted domain
answers() { curl -fsS -m 60 -o /dev/null -H "Host: $host" -H 'OCS-APIRequest: true' "$HEALTH_URL$1"; }

ready || die "Nextcloud is in maintenance mode, needs an upgrade or does not answer occ"
data=$(occ config:system:get datadirectory)
host=$(occ config:system:get trusted_domains | head -n 1)
offered=$(occ app:update --showonly --all) || die "app store query failed"
before=$(enabled)
now=$(date +%s)
updated=0
rc=0

for app in $(printf '%s\n' "$offered" | sed -n 's/^\([a-z0-9_]*\) new version available: .*/\1/p'); do
  new=$(printf '%s\n' "$offered" | sed -n "s/^$app new version available: //p")
  old=$(printf '%s\n' "$before" | sed -n "s/^$app //p")
  [ -n "$old" ] || continue # disabled apps stay as they are
  case " $EXCLUDE " in *" $app "*) echo "$app $old: $new offered, excluded"; continue ;; esac
  if [ "$DELAY_DAYS" -gt 0 ]; then
    # record: offered version, offered since, first offer, installed version
    seen=$(occ config:app:get app_autoupdate "$app" 2>/dev/null || true)
    read -r version since first from <<EOT || true
$seen
EOT
    # a record of an installed or since replaced version does not count
    if [ "$version" = "$old" ] || [ "${from:-$old}" != "$old" ]; then version='' since='' first=''; fi
    first=${first:-${since:-$now}}
    [ "$version" = "$new" ] || since=$now
    [ "$DRY_RUN" = 1 ] || occ config:app:set app_autoupdate "$app" --value="$new $since $first $old" >/dev/null
    # one hour of slack for the start time of the job
    if [ $((now - since)) -lt $((DELAY_DAYS * 86400 - 3600)) ] && [ $((now - first)) -lt $((MAX_WAIT_DAYS * 86400 - 3600)) ]; then
      echo "$app $old: $new offered, waiting ($(((now - since + 3600) / 86400)) of $DELAY_DAYS days)"
      continue
    fi
  fi
  if [ "$DRY_RUN" = 1 ]; then echo "$app $old: would update to $new"; continue; fi

  dir=$(occ app:getpath "$app")
  mkdir -p "$data/app-update-backup"
  tar -czf "$data/app-update-backup/$app-$old-$(date +%Y%m%d-%H%M%S).tar.gz" -C "$(dirname "$dir")" "$(basename "$dir")" ||
    die "$app: could not archive the old version, nothing further updated"
  ls -1t "$data/app-update-backup/$app-"*.tar.gz | tail -n +4 | xargs -r rm -f --

  echo "$app: $old -> $new"
  updated=$((updated + 1))
  occ app:update "$app" || { echo "FAIL: $app: update failed"; rc=1; continue; }
  enabled | grep -q "^$app " || { echo "FAIL: $app is not enabled after the update"; rc=1; }
  check=$(occ integrity:check-app "$app" 2>&1) || true
  [ -z "$check" ] || { echo "FAIL: $app: integrity check reports differences"; rc=1; }
done

if [ "$updated" -gt 0 ]; then
  ready || { echo "FAIL: Nextcloud is not ready after the updates"; rc=1; }
  # opcache revalidates after 60 s: ask only once the web server runs the new files
  sleep 70
  answers /status.php || { echo "FAIL: status.php"; rc=1; }
  answers /ocs/v2.php/cloud/capabilities || { echo "FAIL: capabilities (loads all apps)"; rc=1; }
  answers /index.php/login || { echo "FAIL: login page"; rc=1; }
fi

echo "apps updated: $updated, result: $rc"
exit $rc
