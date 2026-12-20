#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge and over TLS with ALPN, behind Caddy, whose transport of
# HTTP/2 of Go multiplexes the requests of many connections on its connections
# to the application, with each of them, and which passes the WebSockets on to
# a listen location of HTTP/1.1 of the application.

# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
caddy=${name}-caddy

extra_cleanup() {
  if [[ ${status} -ne 0 ]] && docker inspect "${caddy}" >/dev/null 2>&1; then
    echo "--- logs of ${caddy}"
    docker logs "${caddy}" 2>&1 || true
  fi
  docker rm -f "${caddy}" >/dev/null 2>&1 || true
  docker rmi -f "${caddy}" >/dev/null 2>&1 || true
  docker rm -f "${name}" >/dev/null 2>&1 || true
  docker network rm "${name}" >/dev/null 2>&1 || true
}

build_h2_app

# The application listens for HTTP/2 without TLS and over TLS, and for the
# WebSockets with HTTP/1.1, on the network that it shares with Caddy
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000,https://*:3443?alpn=h2&alpn=http/1.1,http://*:3001' "${name}" >/dev/null

# Caddy speaks HTTP/1.1 to curl, and HTTP/2 to the application without TLS on
# its port 8080 and over TLS on its port 8081
cp "${dir}/Dockerfile.caddy" "${work}/"
cp "${dir}/Caddyfile.h2c" "${work}/Caddyfile"
docker build --progress plain --file "${work}/Dockerfile.caddy" --tag "${caddy}" "${work}"
docker run --detach --name "${caddy}" --network "${name}" \
  --publish 127.0.0.1::8080 --publish 127.0.0.1::8081 "${caddy}" >/dev/null

# The application answers once its workers are started
port=$(docker port "${caddy}" 8080/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
for _ in $(seq 120); do
  curl --silent --fail --output /dev/null "http://127.0.0.1:${port}/" && break
  sleep 0.5
done

through h2c "${caddy}" 8080
websocket_through h2c "${caddy}" 8080 1.1
through TLS "${caddy}" 8081
websocket_through TLS "${caddy}" 8081 1.1

# Caddy keeps its connections to the application open
stop_gracefully
