#!/bin/bash
# Managed by Salt (backup-copy): second copy of the backup repositories, pulled from the source with a read-only key.
# The files are copied as they are (encrypted), no repository password is needed. New files first, snapshots last;
# files gone from the source move to <bucket>/.trash/<day> and are deleted after TRASH_DAYS. Existing files are never overwritten.
# Env: SRC (rclone path holding the buckets, e.g. "src:"), DEST, BUCKETS (empty: all matching BUCKET_RE), REPO_DIR,
#      TRASH_DAYS (35), MAX_GONE_PCT (30), FORCE=1 (accept a large removal once), STATE (marker file)
set -uo pipefail
: "${SRC:?}" "${DEST:?}"
BUCKET_RE=${BUCKET_RE:-'^(FFMUC-Backups|ffmuc-backup-.+)$'}
REPO_DIR=${REPO_DIR:-restic-repo}
TRASH_DAYS=${TRASH_DAYS:-35}
MAX_GONE_PCT=${MAX_GONE_PCT:-30}
STATE=${STATE:-/var/lib/ffmuc-backup-copy-last-success}
[ "$TRASH_DAYS" -ge 31 ] 2>/dev/null || { echo "TRASH_DAYS must be at least 31"; exit 2; }
RC=(rclone --retries 3 --transfers 8 --checkers 16)
join() { case $1 in *:) printf '%s%s' "$1" "$2" ;; *) printf '%s/%s' "$1" "$2" ;; esac; }
tmp=$(mktemp -d) && trap 'rm -rf "$tmp"' EXIT
today=$(date +%F)

# list <dir> <out>: sorted file names; a missing directory is an empty list, every other error fails
list() {
  "${RC[@]}" lsf -R --files-only "$1" > "$2.raw" 2> "$2.err"; local r=$?
  [ "$r" = 0 ] || [ "$r" = 3 ] || { echo "cannot list $1 (rclone $r)"; return 1; }
  LC_ALL=C sort "$2.raw" > "$2"
}

copy_bucket() {
  local b=$1 s d t dir n gone all
  s=$(join "$SRC" "$b/$REPO_DIR"); d=$(join "$DEST" "$b/$REPO_DIR"); t=$(join "$DEST" "$b/.trash/$today")
  # an empty or unreadable source must never empty the copy
  "${RC[@]}" lsf "$s" 2>/dev/null | grep -qx config || { echo "$b: no repository in the source, copy left as it is"; return 1; }
  # snapshots are listed first and copied last, so every copied snapshot has its data and index
  list "$s/snapshots" "$tmp/snap" || return 1
  "${RC[@]}" copyto --immutable "$s/config" "$d/config" || return 1
  for dir in keys data index; do "${RC[@]}" copy --immutable "$s/$dir" "$d/$dir" || return 1; done
  "${RC[@]}" copy --immutable --no-traverse --files-from "$tmp/snap" "$s/snapshots" "$d/snapshots" || return 1
  # removals only after every addition worked
  for dir in snapshots index data keys; do
    list "$s/$dir" "$tmp/src" && list "$d/$dir" "$tmp/dst" || return 1
    LC_ALL=C comm -13 "$tmp/src" "$tmp/dst" > "$tmp/gone"
    gone=$(wc -l < "$tmp/gone"); all=$(wc -l < "$tmp/dst")
    [ "$gone" -gt 0 ] || continue
    if [ "${FORCE:-0}" != 1 ] && { [ ! -s "$tmp/src" ] || { [ "$gone" -gt 20 ] && [ $((gone * 100)) -gt $((all * MAX_GONE_PCT)) ]; }; }; then
      echo "$b: $gone of $all files in $dir are gone from the source, nothing removed (check, then FORCE=1)"; return 1
    fi
    "${RC[@]}" move --no-traverse --files-from "$tmp/gone" "$d/$dir" "$t/$dir" || return 1
    echo "$b: $gone files of $dir moved to .trash/$today"
  done
  n=$(wc -l < "$tmp/snap"); echo "$b: ok, $n snapshots"
}

expire_trash() {
  local b=$1 day limit
  limit=$(date -d "-$TRASH_DAYS days" +%F)
  "${RC[@]}" lsf --dirs-only "$(join "$DEST" "$b/.trash")" 2>/dev/null | tr -d / | while read -r day; do
    if [[ $day =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ && $day < $limit ]]; then
      "${RC[@]}" purge "$(join "$DEST" "$b/.trash/$day")" && echo "$b: expired .trash/$day"
    fi
  done
}

if [ -z "${BUCKETS:-}" ]; then
  BUCKETS=$("${RC[@]}" lsf --dirs-only "$SRC" | tr -d / | grep -E "$BUCKET_RE") || { echo "no bucket found in the source"; exit 1; }
fi
rc=0
for b in $BUCKETS; do
  if copy_bucket "$b"; then expire_trash "$b"; else rc=1; fi
done
[ "$rc" != 0 ] || touch "$STATE"
exit $rc
