# shellcheck shell=bash
# The steps that the variants of the smoke test share, which a variant
# sources: a temporary project, the wheel of the checkout, the image of
# "generate dockerfile" and its checks, and the TAP of the test, which
# Pyjo.Prove reads.

set -euo pipefail

# The TAP of the test on the standard output of the script, and the output of
# the commands, as of docker build, on its standard error, which Pyjo.Prove
# passes on as it comes
exec 3>&1 1>&2
tests=0

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
dir=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
name=pyjo-smoke-$(basename "$0" .sh)

# The containers, images and networks that a variant adds, which cleanup
# removes too
extra_cleanup() { :; }

cleanup() {
  status=$?
  if [[ ${status} -ne 0 ]] && docker inspect "${name}" >/dev/null 2>&1; then
    echo "--- logs of ${name}"
    docker logs "${name}" 2>&1 || true
  fi
  extra_cleanup
  docker rm -f "${name}" >/dev/null 2>&1 || true
  docker rmi -f "${name}" >/dev/null 2>&1 || true
  rm -rf "${work}"
  echo "1..${tests}" >&3
  exit "${status}"
}
trap cleanup EXIT

ok() {
  echo "ok $((tests += 1)) - $*" >&3
}

fail() {
  echo "not ok $((tests += 1)) - $*" >&3
  exit 1
}

# The modules of the checkout run the generators
export PYTHONPATH=${root}
unset PYJO_EXE PYJO_HOME

# The wheel of the checkout goes into the image, as the version that is tested
# is not on PyPI
uv build --wheel --quiet --out-dir "${work}/wheel" "${root}"
wheel=$(cd "${work}/wheel" && echo *.whl)
sources="[tool.uv.sources]
Pyjoyment = { path = \"${wheel}\" }"

mkdir "${work}/project"
cd "${work}/project"

# The dependencies of the project or of the script with the wheel of the
# checkout, locked
lock() {
  cp "${work}/wheel/${wheel}" .
  if [[ -f pyproject.toml ]]; then
    printf '\n%s\n' "${sources}" >>pyproject.toml
    uv lock --quiet
  else
    uv lock --quiet --script myapp.py
  fi
}

# The image of "generate dockerfile", with the wheel copied with the files of
# the dependencies, the only change of the generated Dockerfile
build_dockerfile() {
  [[ -f .dockerignore ]] || fail ".dockerignore"
  WHEEL=${wheel} perl -pi -e 's{^(COPY (?:pyproject\.toml|myapp\.py)\b.*) \./$}{$1 $ENV{WHEEL} ./}' Dockerfile
  grep -q "^COPY .*${wheel} \./$" Dockerfile || fail "wheel in Dockerfile"
  cat Dockerfile

  docker build --progress plain --tag "${name}" .
}

# The image of "generate dockerfile", with the wheel copied with the files of
# the dependencies, the only change of the generated Dockerfile, which exposes
# its port, serves the pages and stops gracefully on the TERM of docker stop
#
#   smoke_dockerfile [--user USER] [--expose PORT] [--port PORT] [--health PATH] [--compressed PATH] PAGE...
#
#   --expose PORT   the port of the image, of "generate dockerfile --port"
#   --port PORT     the port of PORT of the container, as Knative sets it
#   --health PATH   the path of the HEALTHCHECK of the image, which Docker
#                   reports healthy
#   --compressed PATH
#                   a file whose variants of brotli, zstd and gzip the image
#                   has, of "generate dockerfile --compress"
smoke_dockerfile() {
  local user='' expose=3000 listen=3000 health='' compressed=''
  local -a env=()
  while [[ ${1:-} == --* ]]; do
    case $1 in
      --user) user=$2 ;;
      --health) health=$2 ;;
      --compressed) compressed=$2 ;;
      --expose)
        expose=$2
        listen=$2
        ;;
      --port)
        listen=$2
        env=(--env "PORT=$2")
        ;;
      *) fail "unknown option $1" ;;
    esac
    shift 2
  done

  build_dockerfile
  local exposed
  exposed=$(docker inspect --format '{{range $port, $_ := .Config.ExposedPorts}}{{$port}} {{end}}' "${name}")
  [[ ${exposed} == "${expose}/tcp " ]] || fail "exposed ${exposed}"
  ok "exposed ${expose}"

  docker run --detach --name "${name}" "${env[@]}" --publish "127.0.0.1::${listen}" "${name}" >/dev/null
  local port url
  port=$(docker port "${name}" "${listen}/tcp" | perl -ne 'print $1 and last if /:(\d+)$/')
  url=http://127.0.0.1:${port}

  # The server listens once its workers are started
  for _ in $(seq 120); do
    curl --silent --fail --output /dev/null "${url}/" && break
    sleep 0.5
  done

  local page body
  for page in "$@"; do
    # The body read whole, as grep -q that stops reading it would fail the pipe
    # of curl with pipefail
    body=$(curl --silent --fail "${url}${page}") || fail "GET ${page}"
    grep -q 'Welcome to the Pyjoyment real-time web framework!' <<<"${body}" || fail "GET ${page}"
    ok "GET ${page}"
  done

  if [[ -n ${compressed} ]]; then
    local encoding headers
    for encoding in br zstd gzip; do
      headers=$(curl --silent --fail --header "Accept-Encoding: ${encoding}" --dump-header - --output /dev/null \
        "${url}${compressed}") || fail "GET ${compressed} with ${encoding}"
      grep -qi "^Content-Encoding: ${encoding}" <<<"${headers}" || fail "Content-Encoding ${encoding} of ${compressed}"
      grep -qi '^Vary: Accept-Encoding' <<<"${headers}" || fail "Vary of ${compressed}"
      ok "GET ${compressed} with ${encoding}"
    done
    body=$(curl --silent --fail --header 'Accept-Encoding: gzip' "${url}${compressed}" | gzip -d) ||
      fail "GET ${compressed} decompressed"
    [[ ${body} == "$(<"public${compressed}")" ]] || fail "body of ${compressed}"
    ok "GET ${compressed} decompressed"
  fi

  if [[ -n ${user} ]]; then
    local config
    config=$(docker inspect --format '{{.Config.User}}' "${name}")
    [[ ${config} == "${user}" ]] || fail "user ${config}"
    ok "user ${config}"
  fi

  healthy "${health}"

  stop_gracefully
}

# The HEALTHCHECK of the image requests the path, and Docker reports the
# container healthy, or the image has none
healthy() {
  local health=$1 test status
  test=$(docker inspect --format '{{if .Config.Healthcheck}}{{json .Config.Healthcheck.Test}}{{end}}' "${name}")
  if [[ -z ${health} ]]; then
    [[ -z ${test} ]] || fail "healthcheck ${test}"
    ok "no healthcheck"
    return
  fi
  grep -qF "c.request('GET', '${health}')" <<<"${test}" || fail "healthcheck ${test}"
  for _ in $(seq 60); do
    status=$(docker inspect --format '{{.State.Health.Status}}' "${name}")
    [[ ${status} == healthy ]] && break
    sleep 0.5
  done
  [[ ${status} == healthy ]] || fail "health ${status}"
  ok "healthy with ${health}"
}

# TERM of docker stop is a graceful shutdown, well before the KILL after 10
# seconds
stop_gracefully() {
  local start elapsed code
  start=${SECONDS}
  docker stop --time 10 "${name}" >/dev/null
  elapsed=$((SECONDS - start))
  [[ ${elapsed} -lt 5 ]] || fail "stopped in ${elapsed}s"
  code=$(docker inspect --format '{{.State.ExitCode}}' "${name}")
  [[ ${code} -eq 0 ]] || fail "exit code ${code}"
  ok "stopped gracefully in ${elapsed}s"
}

# The emulator of the Runtime API of AWS Lambda on the port invoked with the
# event of a file, buffered or with --stream
#
#   invoke_event PORT EVENT [--stream]
invoke_event() {
  local test="invoke with ${2##*/}${3:+ streaming}"
  python "${dir}/invoke.py" "${@:3}" "http://127.0.0.1:$1/2015-03-31/functions/function/invocations" "$2" ||
    fail "${test}"
  ok "${test}"
}

# The image of a script of generate lite-app, with the pyproject.toml of
# generate pyproject, for the variants of HTTP/2 behind a proxy: routes of its
# own tell the version of HTTP that reaches the application, also of a
# WebSocket, and take a response and a request larger than the window of a
# stream, 1 MiB, and of the connection, 4 MiB, of the server, before
# app.start(), and the image has no HEALTHCHECK, whose request of HTTP/1.1 a
# port of HTTP/2 only does not answer
build_h2_app() {
  python -m Pyjoyment generate lite-app >/dev/null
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


@websocket('/ws')
def ws(c):
    c.on('message', lambda c, msg: c.send(f'{msg} {c.req.version}'))


app.start()
EOF
  python myapp.py generate pyproject >/dev/null
  lock
  python myapp.py generate dockerfile --healthcheck '' >/dev/null
  build_dockerfile
}

# Transfers of curl in parallel, each in a connection of its own to the proxy,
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

# The requests of HTTP/1.1 of curl through a port of the container of a proxy,
# which speaks HTTP/2 to an application of build_h2_app, and whose name
# prefixes the tests
#
#   through NAME CONTAINER PORT
through() {
  local test=$1 url body headers code version size got file
  url=http://127.0.0.1:$(docker port "$2" "$3/tcp" | perl -ne 'print $1 and last if /:(\d+)$/')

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

# A WebSocket of Pyjo.UserAgent through a port of the container of a proxy, to
# the route /ws of build_h2_app, which answers with the version of HTTP that
# reaches the application
#
#   websocket_through NAME CONTAINER PORT VERSION
websocket_through() {
  local test=$1 url answer
  url=ws://127.0.0.1:$(docker port "$2" "$3/tcp" | perl -ne 'print $1 and last if /:(\d+)$/')/ws
  answer=$(python "${dir}/websocket.py" "${url}") || fail "${test}: WebSocket (${answer})"
  [[ ${answer} == "hello $4" ]] || fail "${test}: WebSocket over HTTP/${answer#hello } to the application"
  ok "${test}: WebSocket over HTTP/$4 to the application"
}
