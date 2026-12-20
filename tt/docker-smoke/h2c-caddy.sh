#!/usr/bin/env bash
# A script of generate lite-app, with the pyproject.toml of generate
# pyproject, in the image of generate dockerfile, which listens for HTTP/2 with
# prior knowledge and over TLS with ALPN, behind Caddy, whose transport of
# HTTP/2 of Go multiplexes the requests of many connections on its connections
# to the application, with each of them.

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

# The version of HTTP that reaches the application, and a response and a
# request larger than the window of a stream, 1 MiB, and of the connection,
# 4 MiB, of the server, in routes before app.start()
perl -ni -e 'print unless /^app\.start\(\)$/' myapp.py
cat >>myapp.py <<'EOF'
@get('/version')
def version(c):
    c.render(text=c.req.version)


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
# HTTP/2 only on its port without TLS, does not answer
python myapp.py generate dockerfile --healthcheck '' >/dev/null
build_dockerfile

# The application listens for HTTP/2 without TLS and over TLS on the network
# that it shares with Caddy
docker network create "${name}" >/dev/null
docker run --detach --name "${name}" --network "${name}" --network-alias app \
  --env 'PYJO_LISTEN=h2c://*:3000,https://*:3443?alpn=h2&alpn=http/1.1' "${name}" >/dev/null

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

# The requests through a port of Caddy, whose name prefixes the tests
#
#   through NAME PORT
through() {
  local test=$1 url body headers code version size got file
  url=http://127.0.0.1:$(docker port "${caddy}" "$2/tcp" | perl -ne 'print $1 and last if /:(\d+)$/')

  # The body read whole, as grep -q that stops reading it would fail the pipe
  # of curl with pipefail
  body=$(curl --silent --fail "${url}/") || fail "${test}: GET /"
  grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "${test}: GET /"
  ok "${test}: GET /"

  version=$(curl --silent --fail "${url}/version") || fail "${test}: GET /version"
  [[ ${version} == 2 ]] || fail "${test}: HTTP/${version} to the application"
  ok "${test}: HTTP/2 to the application"

  headers=$(curl --silent --head "${url}/") || fail "${test}: HEAD /"
  grep -qi '^Server: Pyjoyment' <<<"${headers}" || fail "${test}: HEAD / served by Pyjoyment"
  ok "${test}: HEAD /"

  code=$(curl --silent --output /dev/null --write-out '%{http_code}' "${url}/missing")
  [[ ${code} -eq 404 ]] || fail "${test}: GET /missing ${code}"
  ok "${test}: GET /missing 404"

  size=$(curl --silent --output /dev/null --write-out '%{size_download}' "${url}/")
  parallel "${test}: 500 requests in 100 connections" 500 "200 ${size}" --output /dev/null "${url}/?[1-500]"
  ok "${test}: 500 requests in 100 connections"

  size=$((5 * 1024 * 1024))
  got=$(curl --silent --fail --output /dev/null --write-out '%{size_download}' "${url}/large?size=${size}") ||
    fail "${test}: GET /large"
  [[ ${got} -eq ${size} ]] || fail "${test}: GET /large of ${got} bytes"
  ok "${test}: GET /large of ${size} bytes"

  head -c "${size}" /dev/urandom >"${work}/upload"
  curl --silent --fail --data-binary "@${work}/upload" --header 'Content-Type: application/octet-stream' \
    --output "${work}/echoed" "${url}/echo" || fail "${test}: POST /echo"
  cmp -s "${work}/upload" "${work}/echoed" || fail "${test}: POST /echo of ${size} bytes"
  ok "${test}: POST /echo of ${size} bytes"

  size=$((2 * 1024 * 1024))
  parallel "${test}: 20 responses of ${size} bytes in parallel" 20 "200 ${size}" --output /dev/null \
    "${url}/large?size=${size}&[1-20]"
  ok "${test}: 20 responses of ${size} bytes in parallel"

  head -c "${size}" /dev/urandom >"${work}/upload"
  rm -rf "${work}/echo"
  parallel "${test}: 20 requests of ${size} bytes in parallel" 20 "200 ${size}" \
    --data-binary "@${work}/upload" --header 'Content-Type: application/octet-stream' \
    --output "${work}/echo/#1" --create-dirs "${url}/echo?[1-20]"
  for file in "${work}"/echo/*; do
    cmp -s "${work}/upload" "${file}" || fail "${test}: 20 requests of ${size} bytes in parallel echoed"
  done
  ok "${test}: 20 requests of ${size} bytes in parallel"
}

through h2c 8080
through TLS 8081

# Caddy keeps its connections to the application open
stop_gracefully
