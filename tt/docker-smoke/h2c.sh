#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge, behind Caddy, which speaks HTTP/2 to it, and checked by
# h2spec.

# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
caddy=${name}-caddy
h2spec=${name}-h2spec

extra_cleanup() {
  if [[ ${status} -ne 0 ]] && docker inspect "${caddy}" >/dev/null 2>&1; then
    echo "--- logs of ${caddy}"
    docker logs "${caddy}" 2>&1 || true
  fi
  docker rm -f "${caddy}" >/dev/null 2>&1 || true
  docker rmi -f "${caddy}" "${h2spec}" >/dev/null 2>&1 || true
  docker rm -f "${name}" >/dev/null 2>&1 || true
  docker network rm "${name}" >/dev/null 2>&1 || true
}

python -m Pyjoyment generate lite-app >/dev/null
python myapp.py generate pyproject >/dev/null
lock
# No HEALTHCHECK, whose request of HTTP/1.1 the application, which speaks
# HTTP/2 only, does not answer
python myapp.py generate dockerfile --healthcheck '' >/dev/null
build_dockerfile

# The application listens for HTTP/2 on the network that it shares with Caddy
# and h2spec, and on a port of the host for curl
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000' --publish 127.0.0.1::3000 "${name}" >/dev/null
port=$(docker port "${name}" 3000/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
direct=http://127.0.0.1:${port}

cp "${dir}/Dockerfile.caddy" "${work}/"
cp "${dir}/Caddyfile.h2c" "${work}/Caddyfile"
docker build --progress plain --file "${work}/Dockerfile.caddy" --tag "${caddy}" "${work}"
docker run --detach --name "${caddy}" --network "${name}" --publish 127.0.0.1::8080 "${caddy}" >/dev/null
port=$(docker port "${caddy}" 8080/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
url=http://127.0.0.1:${port}

docker build --progress plain --file "${dir}/Dockerfile.h2spec" --tag "${h2spec}" "${dir}"

# The application answers once its workers are started
for _ in $(seq 120); do
  curl --silent --fail --http2-prior-knowledge --output /dev/null "${direct}/" && break
  sleep 0.5
done

# The body read whole, as grep -q that stops reading it would fail the pipe of
# curl with pipefail
body=$(curl --silent --fail --http2-prior-knowledge "${direct}/") || fail "GET / with HTTP/2"
grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "GET / with HTTP/2"
ok "GET / with HTTP/2"

version=$(curl --silent --http2-prior-knowledge --output /dev/null --write-out '%{http_version}' "${direct}/")
[[ ${version} == 2 ]] || fail "HTTP/${version}"
ok "HTTP/2 with prior knowledge"

# Caddy speaks HTTP/1.1 to curl and HTTP/2 to the application
body=$(curl --silent --fail "${url}/") || fail "GET / through Caddy"
grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "GET / through Caddy"
ok "GET / through Caddy"

headers=$(curl --silent --head "${url}/") || fail "HEAD / through Caddy"
grep -qi '^Server: Pyjoyment' <<<"${headers}" || fail "HEAD / through Caddy served by Pyjoyment"
ok "HEAD / through Caddy"

code=$(curl --silent --output /dev/null --write-out '%{http_code}' "${url}/missing")
[[ ${code} -eq 404 ]] || fail "GET /missing through Caddy ${code}"
ok "GET /missing through Caddy 404"

code=$(curl --silent --output /dev/null --write-out '%{http_code}' --data 'name=Pyjoyment' "${url}/")
[[ ${code} -eq 404 ]] || fail "POST / through Caddy ${code}"
ok "POST / through Caddy 404"

# The conformance of the server to RFC 9113 and RFC 7541, whose report goes to
# the log, as its summary is the test point
report=$(docker run --rm --network "${name}" "${h2spec}" --host app --port 3000 --timeout 5) || {
  echo "${report}"
  fail "h2spec"
}
echo "${report}"
summary=$(perl -ne 'print $1 if /^(\d+ tests, \d+ passed, \d+ skipped, 0 failed)$/' <<<"${report}")
[[ -n ${summary} ]] || fail "h2spec"
ok "h2spec: ${summary}"

stop_gracefully
