#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge, requested by curl and checked by h2spec.

# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
h2spec=${name}-h2spec

extra_cleanup() {
  docker rmi -f "${h2spec}" >/dev/null 2>&1 || true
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

# The application listens for HTTP/2 on the network that it shares with
# h2spec, and on a port of the host for curl
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000' --publish 127.0.0.1::3000 "${name}" >/dev/null
port=$(docker port "${name}" 3000/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
url=http://127.0.0.1:${port}

docker build --progress plain --file "${dir}/Dockerfile.h2spec" --tag "${h2spec}" "${dir}"

# The application answers once its workers are started
for _ in $(seq 120); do
  curl --silent --fail --http2-prior-knowledge --output /dev/null "${url}/" && break
  sleep 0.5
done

# The body read whole, as grep -q that stops reading it would fail the pipe of
# curl with pipefail
body=$(curl --silent --fail --http2-prior-knowledge "${url}/") || fail "GET /"
grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "GET /"
ok "GET /"

version=$(curl --silent --http2-prior-knowledge --output /dev/null --write-out '%{http_version}' "${url}/")
[[ ${version} == 2 ]] || fail "HTTP/${version}"
ok "HTTP/2 with prior knowledge"

headers=$(curl --silent --http2-prior-knowledge --head "${url}/") || fail "HEAD /"
grep -qi '^server: Pyjoyment' <<<"${headers}" || fail "HEAD / served by Pyjoyment"
ok "HEAD /"

code=$(curl --silent --http2-prior-knowledge --output /dev/null --write-out '%{http_code}' "${url}/missing")
[[ ${code} -eq 404 ]] || fail "GET /missing ${code}"
ok "GET /missing 404"

code=$(curl --silent --http2-prior-knowledge --output /dev/null --write-out '%{http_code}' \
  --data 'name=Pyjoyment' "${url}/")
[[ ${code} -eq 404 ]] || fail "POST / ${code}"
ok "POST / 404"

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
