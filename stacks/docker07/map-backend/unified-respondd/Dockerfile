# unified_respondd from PyPI (no upstream image). Install only the pinned package; the venv is copied
# to a slim image that runs as an unprivileged user.
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS build
# renovate: datasource=pypi depName=unified_respondd
ARG UNIFIED_RESPONDD_VERSION=0.2.0
RUN python -m venv /opt/unified-respondd \
    && /opt/unified-respondd/bin/pip install --no-cache-dir "unified_respondd[unifi,omada,uisp]==${UNIFIED_RESPONDD_VERSION}"

FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
COPY --from=build /opt/unified-respondd /opt/unified-respondd
USER 65532:65532
ENV UNIFIED_RESPONDD_CONFIG_FILE=/etc/unified-respondd/config.yaml
ENTRYPOINT ["/opt/unified-respondd/bin/unified-respondd"]
