# unified_respondd from PyPI (no upstream image). Install only the pinned package; the venv is copied
# to a slim image that runs as an unprivileged user.
FROM python:3.15-slim-trixie@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d AS build
# renovate: datasource=pypi depName=unified_respondd
ARG UNIFIED_RESPONDD_VERSION=0.2.0
RUN python -m venv /opt/unified-respondd \
    && /opt/unified-respondd/bin/pip install --no-cache-dir "unified_respondd[unifi,omada,uisp]==${UNIFIED_RESPONDD_VERSION}"

FROM python:3.15-slim-trixie@sha256:b70a7fb3e60ceaf202ec9643be7d05cfddd334840ec58c54cda64242d743e41d
COPY --from=build /opt/unified-respondd /opt/unified-respondd
USER 65532:65532
ENV UNIFIED_RESPONDD_CONFIG_FILE=/etc/unified-respondd/config.yaml
ENTRYPOINT ["/opt/unified-respondd/bin/unified-respondd"]
