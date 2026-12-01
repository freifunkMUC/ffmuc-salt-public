#!/bin/bash
# Cross-node publish test for the VerneMQ cluster (phase A, production nodes), one run per ordered node pair:
# subscribe as wgkex-worker (client id gwtest) on node A, publish as wgkex-broker on node B, expect delivery.
# Usage: WORKER_PW=... BROKER_PW=... [PORT=1883] [NET=host] ./vernemq-crossnode-test.sh <node> <node> [...]
# <node> = the address the node listens on (its nebula0 IP). Needs docker. The credentials go to the clients through
# 0600 mosquitto options files (-o) in a temp dir, mounted read-only and deleted on exit; never on a command line.
set -u
PORT=${PORT:-1883}
NET=${NET:-host}
IMG=eclipse-mosquitto:2@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4
topic=wireguard/ffmuc_test/gwtest
fail=0
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
(
  umask 077
  printf -- '-u wgkex-worker\n-P %s\n' "$WORKER_PW" > "$tmp/worker.opts"
  printf -- '-u wgkex-broker\n-P %s\n' "$BROKER_PW" > "$tmp/broker.opts"
)
run() { docker run --rm --network "$NET" --user "$(id -u):$(id -g)" -v "$tmp:/opts:ro" "$IMG" "$@"; }
for a in "$@"; do
  for b in "$@"; do
    [ "$a" = "$b" ] && continue
    msg="x-$a-$b"
    out=$(mktemp)
    run mosquitto_sub -o /opts/worker.opts -h "$a" -p "$PORT" -i gwtest -t "$topic" -C 1 -W 10 > "$out" &
    sleep 3
    run mosquitto_pub -o /opts/broker.opts -h "$b" -p "$PORT" -t "$topic" -m "$msg"
    wait
    if [ "$(cat "$out")" = "$msg" ]; then echo "ok   sub $a <- pub $b"; else echo "FAIL sub $a <- pub $b"; fail=1; fi
    rm -f -- "$out"
  done
done
exit $fail
