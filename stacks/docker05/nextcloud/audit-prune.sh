#!/bin/sh
# Drops entries older than KEEP_DAYS from the audit log (Nextcloud rotates it by size only, never by age).
# data/audit.log and audit.log.1: one JSON object per line, "time" in ISO format; lines without one stay.
# Rewritten in place (same inode), PHP appends to it. DRY_RUN=1 only counts.
set -eu

KEEP_DAYS=${KEEP_DAYS:-90}
DRY_RUN=${DRY_RUN:-0}

cutoff=$(date -d "$KEEP_DAYS days ago" +%F)
for f in /var/www/html/data/audit.log /var/www/html/data/audit.log.1; do
  [ -f "$f" ] || continue
  before=$(wc -l < "$f")
  awk -v c="$cutoff" '{ if (match($0, /"time":"[0-9-]+/) && substr($0, RSTART + 8, 10) < c) next; print }' "$f" > "$f.tmp"
  after=$(wc -l < "$f.tmp")
  if [ "$DRY_RUN" = 1 ]; then
    echo "${f##*/}: $before lines, $((before - after)) older than $cutoff"
  else
    [ "$before" = "$after" ] || cat "$f.tmp" > "$f"
    echo "${f##*/}: $before lines, $after kept"
  fi
  rm -f "$f.tmp"
done
