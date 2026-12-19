# unified_respondd from PyPI (no upstream image). Install only the pinned package; the venv is copied
# to a slim image that runs as an unprivileged user.
FROM python:3.15-slim-trixie@sha256:edf7a1601bb0a16398470e692a3461bd80d83507b1ca2b7a2715382d867478b4 AS build
# renovate: datasource=pypi depName=unified_respondd
ARG UNIFIED_RESPONDD_VERSION=0.2.0
RUN python -m venv /opt/unified-respondd \
    && /opt/unified-respondd/bin/pip install --no-cache-dir "unified_respondd[unifi,omada,uisp]==${UNIFIED_RESPONDD_VERSION}"

FROM python:3.15-slim-trixie@sha256:edf7a1601bb0a16398470e692a3461bd80d83507b1ca2b7a2715382d867478b4
COPY --from=build /opt/unified-respondd /opt/unified-respondd
USER 65532:65532
ENV UNIFIED_RESPONDD_CONFIG_FILE=/etc/unified-respondd/config.yaml
ENTRYPOINT ["/opt/unified-respondd/bin/unified-respondd"]
