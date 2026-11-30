#!/bin/bash
# Staging only. Cross-node publish test for the VerneMQ cluster, one run per ordered node pair:
# subscribe as wgkex-worker (client id gwtest) on node A, publish as wgkex-broker on node B, expect delivery.
# Usage: WORKER_PW=... BROKER_PW=... [PORT=1884] [NET=host] ./vernemq-crossnode-test.sh <node> <node> [...]
# <node> = the address the node listens on (its nebula0 IP). Needs docker; run it from a staging node.
set -u
PORT=${PORT:-1884}
NET=${NET:-host}
IMG=eclipse-mosquitto:2
topic=wireguard/ffmuc_test/gwtest
fail=0
for a in "$@"; do
  for b in "$@"; do
    [ "$a" = "$b" ] && continue
    msg="x-$a-$b"
    out=$(mktemp)
    docker run --rm --network "$NET" "$IMG" mosquitto_sub -h "$a" -p "$PORT" -u wgkex-worker -P "$WORKER_PW" \
      -i gwtest -t "$topic" -C 1 -W 10 > "$out" &
    sleep 3
    docker run --rm --network "$NET" "$IMG" mosquitto_pub -h "$b" -p "$PORT" -u wgkex-broker -P "$BROKER_PW" \
      -t "$topic" -m "$msg"
    wait
    if [ "$(cat "$out")" = "$msg" ]; then echo "ok   sub $a <- pub $b"; else echo "FAIL sub $a <- pub $b"; fail=1; fi
    rm -f "$out"
  done
done
exit $fail
