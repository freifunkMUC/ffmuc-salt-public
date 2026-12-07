#!/bin/sh
# Run the firmware redirect tests with nginx and curl inside a pinned image without network.
# The image has to be pulled once beforehand (docker pull <image>).
set -eu
IMAGE="${NGINX_TEST_IMAGE:-nginx@sha256:755983e0e0e568e4c86297cc91485d7a6f9fb73e42d8a19cdba3eac9e8b8cfc9}" # nginx 1.30
export NGINX_TEST_IMAGE="$IMAGE"
cd "$(dirname "$0")/../.."
docker run --rm --network none --entrypoint nginx "$IMAGE" -v
exec python3 -m unittest discover -s nginx/tests -v "$@"
