# node2shell (CVE-2026-111497): the image ships Node 26.5.1, whose bundled
# Brotli decoder is vulnerable. Swap in the fixed Node of the same major line
# (native modules stay ABI compatible). Drop this file and go back to the
# upstream image once linuxserver ships Node >= 26.12.1.
FROM node:26.14.0-alpine3.24@sha256:0b8e30cad39525bc7475b098af04fae90f37a981945a51bc129288087ec9129f AS node

FROM lscr.io/linuxserver/hedgedoc:1.12.0-ls208@sha256:0d9fe2aefb368577c44e7cc3a3c1bb6fcf79d5b05db46b9e46309a13e1831098
COPY --from=node /usr/local/bin/node /usr/bin/node
COPY --from=node /usr/lib/libatomic.so.1 /usr/lib/libatomic.so.1
