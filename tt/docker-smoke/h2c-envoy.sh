#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge, behind Envoy with the configuration of the Cookbook, which
# multiplexes the requests of many connections on its connections of HTTP/2 to
# the application, and passes the WebSockets on over them, with the extended
# CONNECT of RFC 8441.

# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
envoy=${name}-envoy

extra_cleanup() {
  if [[ ${status} -ne 0 ]] && docker inspect "${envoy}" >/dev/null 2>&1; then
    echo "--- logs of ${envoy}"
    docker logs "${envoy}" 2>&1 || true
  fi
  docker rm -f "${envoy}" >/dev/null 2>&1 || true
  docker rmi -f "${envoy}" >/dev/null 2>&1 || true
  docker rm -f "${name}" >/dev/null 2>&1 || true
  docker network rm "${name}" >/dev/null 2>&1 || true
}

build_h2_app

# The application listens for HTTP/2 without TLS only, on the network that it
# shares with Envoy
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000' "${name}" >/dev/null

# Envoy speaks HTTP/1.1 to curl and HTTP/2 to the application
cp "${dir}/Dockerfile.envoy" "${dir}/envoy.yaml" "${work}/"
docker build --progress plain --file "${work}/Dockerfile.envoy" --tag "${envoy}" "${work}"
docker run --detach --name "${envoy}" --network "${name}" --publish 127.0.0.1::8080 "${envoy}" >/dev/null

# The application answers once its workers are started
port=$(docker port "${envoy}" 8080/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
for _ in $(seq 120); do
  curl --silent --fail --output /dev/null "http://127.0.0.1:${port}/" && break
  sleep 0.5
done

through h2c "${envoy}" 8080
websocket_through h2c "${envoy}" 8080 2

# Envoy keeps its connections to the application open
stop_gracefully
