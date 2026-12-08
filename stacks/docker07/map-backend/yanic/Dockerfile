# yanic of freifunkMUC (batman fork of FreifunkBremen/yanic), the same source as the deb on the gateways.
# The upstream Containerfile runs as root and tidies modules at build time; this one pins the commit.
FROM golang:1.27-alpine@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS build
# renovate: datasource=github-tags depName=freifunkMUC/yanic
ARG YANIC_TAG=v2.1.1+batmanv5
ARG YANIC_COMMIT=34099278bb361850053bf763518706928ec045b3
ADD https://github.com/freifunkMUC/yanic.git#${YANIC_COMMIT} /src
WORKDIR /src
RUN CGO_ENABLED=0 go build -trimpath -buildvcs=false \
    -ldflags="-s -w -X codeberg.org/FreifunkBremen/yanic/cmd.VERSION=${YANIC_TAG}" -o /yanic

FROM gcr.io/distroless/static-debian12:nonroot@sha256:afa5c872c891853ca7fcf1f12c3edb23f7eeef36189728842dd51042ff57f7ab
COPY --from=build /yanic /yanic
USER nonroot
ENTRYPOINT ["/yanic"]
CMD ["serve", "--config", "/etc/yanic/yanic.conf", "--log-format", "text", "--log-level", "info"]
