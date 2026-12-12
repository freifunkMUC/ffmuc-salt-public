# Traefik plus nsupdate for the DNS-01 exec hook (update-dns.sh, Salt state certs). bind-tools is
# installed at build time, so the container needs neither a writable root nor apk at run time.
# Keep the tag and digest in step with the traefik image of the stacks.
FROM traefik:v3.8.2@sha256:72627d0bb6cf903d5bf83bc5c7ed623172b1d1abc3dd750cc00fb8f6890fe531
RUN apk add --no-cache bind-tools
