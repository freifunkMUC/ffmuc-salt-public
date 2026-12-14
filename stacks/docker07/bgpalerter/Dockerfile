# node2shell (CVE-2026-111497): the image ships Node 18.19.0, whose bundled
# Brotli decoder is vulnerable and which gets no fixes any more. v2.0.1 is the
# latest release; only the unreleased `dev` tag has a fixed Node.
# Swap that Node in (the image is Alpine 3.19, musl like node:*-alpine). Drop
# this file and go back to the upstream image once a release ships a fixed Node.
FROM node:22.24.0-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS node

FROM nttgin/bgpalerter:v2.1.0@sha256:e28a969a049d69c0f83f5b3f3be7e9ef4621512b3ae9556ef70298b30c118ef4
COPY --from=node /usr/local/bin/node /usr/local/bin/node
