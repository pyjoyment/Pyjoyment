#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge, behind Caddy, whose transport of HTTP/2 of Go multiplexes
# the requests of many connections on its connections to the application.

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

python -m Pyjoyment generate lite-app >/dev/null

# A response and a request larger than the window of a stream, 1 MiB, and of
# the connection, 4 MiB, of the server, in routes before app.start()
perl -ni -e 'print unless /^app\.start\(\)$/' myapp.py
cat >>myapp.py <<'EOF'
@get('/large')
def large(c):
    c.render(data=b'x' * int(c.param('size')))


@post('/echo')
def echo(c):
    c.render(data=c.req.body)


app.start()
EOF

python myapp.py generate pyproject >/dev/null
lock
# No HEALTHCHECK, whose request of HTTP/1.1 the application, which speaks
# HTTP/2 only, does not answer
python myapp.py generate dockerfile --healthcheck '' >/dev/null
build_dockerfile

# The application listens for HTTP/2 on the network that it shares with Caddy
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000' "${name}" >/dev/null

cp "${dir}/Dockerfile.caddy" "${work}/"
cp "${dir}/Caddyfile.h2c" "${work}/Caddyfile"
docker build --progress plain --file "${work}/Dockerfile.caddy" --tag "${caddy}" "${work}"
docker run --detach --name "${caddy}" --network "${name}" --publish 127.0.0.1::8080 "${caddy}" >/dev/null
port=$(docker port "${caddy}" 8080/tcp | perl -ne 'print $1 and last if /:(\d+)$/')
url=http://127.0.0.1:${port}

# The application answers once its workers are started
for _ in $(seq 120); do
  curl --silent --fail --output /dev/null "${url}/" && break
  sleep 0.5
done

# The body read whole, as grep -q that stops reading it would fail the pipe of
# curl with pipefail
body=$(curl --silent --fail "${url}/") || fail "GET /"
grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "GET /"
ok "GET /"

headers=$(curl --silent --head "${url}/") || fail "HEAD /"
grep -qi '^Server: Pyjoyment' <<<"${headers}" || fail "HEAD / served by Pyjoyment"
ok "HEAD /"

code=$(curl --silent --output /dev/null --write-out '%{http_code}' "${url}/missing")
[[ ${code} -eq 404 ]] || fail "GET /missing ${code}"
ok "GET /missing 404"

# Transfers of curl in parallel, each in a connection of its own to Caddy,
# whose status and size are counted
#
#   parallel TEST COUNT "STATUS SIZE" CURL_OPTION...
#
#   The test fails unless each of the COUNT transfers has the status and the
#   size
parallel() {
  local test=$1 count=$2 expected=$3 results
  results=$(curl --silent --parallel --parallel-max 100 --parallel-immediate \
    --write-out '%{http_code} %{size_download}\n' "${@:4}") || true
  EXPECTED=${expected} COUNT=${count} perl -e '
    my %seen;
    $seen{$_}++ for split /\n/, join "", <STDIN>;
    my $got = delete $seen{$ENV{EXPECTED}} // 0;
    print STDERR "$_: $seen{$_}\n" for sort keys %seen;
    exit($got == $ENV{COUNT} ? 0 : 1);
  ' <<<"${results}" || fail "${test}"
}

size=$(curl --silent --output /dev/null --write-out '%{size_download}' "${url}/")
parallel "500 requests in 100 connections" 500 "200 ${size}" --output /dev/null "${url}/?[1-500]"
ok "500 requests in 100 connections"

size=$((5 * 1024 * 1024))
got=$(curl --silent --fail --output /dev/null --write-out '%{size_download}' "${url}/large?size=${size}") ||
  fail "GET /large"
[[ ${got} -eq ${size} ]] || fail "GET /large of ${got} bytes"
ok "GET /large of ${size} bytes"

head -c "${size}" /dev/urandom >"${work}/upload"
curl --silent --fail --data-binary "@${work}/upload" --header 'Content-Type: application/octet-stream' \
  --output "${work}/echoed" "${url}/echo" || fail "POST /echo"
cmp -s "${work}/upload" "${work}/echoed" || fail "POST /echo of ${size} bytes"
ok "POST /echo of ${size} bytes"

size=$((2 * 1024 * 1024))
parallel "20 responses of ${size} bytes in parallel" 20 "200 ${size}" --output /dev/null \
  "${url}/large?size=${size}&[1-20]"
ok "20 responses of ${size} bytes in parallel"

head -c "${size}" /dev/urandom >"${work}/upload"
parallel "20 requests of ${size} bytes in parallel" 20 "200 ${size}" \
  --data-binary "@${work}/upload" --header 'Content-Type: application/octet-stream' --output "${work}/echo/#1" --create-dirs "${url}/echo?[1-20]"
for file in "${work}"/echo/*; do
  cmp -s "${work}/upload" "${file}" || fail "20 requests of ${size} bytes in parallel echoed"
done
ok "20 requests of ${size} bytes in parallel"

# Caddy keeps its connections to the application open
stop_gracefully
