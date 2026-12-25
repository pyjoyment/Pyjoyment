---
name: deploy
description: Run and deploy a Pyjoyment application. Use for its servers (daemon, prefork, prethread, the zero downtime of pyjo-hot, pyjo-reload in development), their options and PYJO_* variables, the options of gunicorn translated into prefork, reverse proxies and TLS, the security headers of HSTS, CSP with its reports and nonce, and Permissions-Policy, graceful stops, the Health plugin for probes, the AccessLog plugin for the access log of the requests, the metrics of app.metrics with the API of OpenTelemetry and the management port, the Cache-Control and the precompressed gzip, brotli and zstd variants of the static files, and the generators of a pyproject.toml, a Dockerfile, the manifests of Kubernetes and the ZIP files of AWS Lambda, and WSGI, ASGI and FastCGI servers in front of it.
---

# Deployment

An application of Pyjoyment serves HTTP and WebSockets with its own servers,
which its commands start, `python app.py daemon` or `python -m MyApp
prefork`. An option of a server has a variable of its own, `PYJO_` and its
name, as `PYJO_WORKERS` for `--workers`, so the environment of a container
configures it without its command line. The generators write the files of a
deployment for the application: `pyproject.toml`, a `Dockerfile`, the
manifests of Kubernetes, and the ZIP files of AWS Lambda.

## The application

```python
# app.py
from Pyjoyment.Lite import *


# The settings and the secrets of the deployment from its environment, as APP_SECRETS=s3cret and APP_DB__PORT=5433, with
# the types of the defaults, not from the code; after a plugin of a file, as TOMLConfig, over its values
app.config(secrets=['Change this secret'], db={'host': 'localhost', 'port': 5432})
config = plugin('EnvConfig')
app.secrets = config['secrets']

# /livez and /healthz while the server answers, /readyz once the checks pass, for the probes of an orchestrator
ready = {'db': True}
plugin('Health', checks={'db': lambda c: ready['db']})

# HSTS, a CSP that the browsers report the violations of before it is enforced, Permissions-Policy and the others
plugin('SecurityHeaders', csp_report_only={'default-src': ["'self'"]}, reports='/csp-reports')


@get('/')
def index(c):
    c.render(text=f'Hello from {app.mode}')


app.start()
```

## Servers

```sh
pyjo-reload app.py                                 # development, restarts when the files change
python -m MyApp reload                             # the same, as a command, watching the package too
python app.py daemon -l 'http://*:8080'            # one process
python app.py prefork -w 8 -l 'http://*:8080'      # eight worker processes, for code that blocks too
python app.py prethread -w 8                       # eight worker threads, on every core with a free-threaded Python
pyjo-hot app.py                                    # prefork, which HUP replaces with zero downtime
PYJO_MODE=production PYJO_WORKERS=8 PYJO_LISTEN='http://*:8080' python app.py prefork
python app.py prefork -p -l 'http://127.0.0.1:8080'           # behind a reverse proxy, X-Forwarded-For
python app.py daemon -l 'https://*:443?cert=./server.crt&key=./server.key'
python app.py prefork -l 'https://*:443?alpn=h2,http/1.1'   # HTTP/2 to the browsers, HTTP/1.1 to the others
python app.py prefork -l 'h2c://127.0.0.1:8080'             # HTTP/2 with prior knowledge, behind a proxy
```

- HTTP/2 is opt-in, with the listen locations `h2c://`, `h2://` (only HTTP/2
  over TLS) and `https://` with `alpn`; WebSockets go over its streams too.
  Behind a proxy: Caddy's `reverse_proxy h2c://` does not pass WebSockets on,
  so route them with a matcher to an `http://` listen location of the same
  application; Envoy needs `allow_connect: true` in the
  `http2_protocol_options` of its cluster for them; nginx speaks it to the
  clients with `http2 on` and HTTP/1.1 to the application; Cloud Run speaks
  it with `gcloud run deploy --use-http2` to `PYJO_LISTEN='h2c://*:8080'`,
  and a `HEALTHCHECK` of HTTP/1.1 does not reach such a port
  (`generate dockerfile --healthcheck ''`).
- `-m production` or `PYJO_MODE=production` hides the details of the
  exception pages, and a plugin of configuration reads `myapp.production.yml`; `PORT` of a platform, as
  Cloud Run or Knative, is the port when `-l` and `PYJO_LISTEN` are not given.
- Cloud Run keeps some paths that end with `z` for itself, so give the plugin
  others: `plugin('Health', livez='/health/live', readyz='/health/ready',
  healthz=None)`. It gives 10 seconds to stop (`generate dockerfile
  --graceful-timeout 8`), no CPU between the requests without
  `--no-cpu-throttling`, and needs `PYJO_REVERSE_PROXY=1`. `generate
  cloud-run-source` writes `dist/source.tar.gz`, which Cloud Run runs on its
  base image of Python without a build, a preview. A function of Cloud Run
  returns the WSGI application, `application = app.start()` with `PYJO_WSGI=1`,
  from `def hello(request)` of `main.py`, without WebSockets.
- INT and TERM stop gracefully, waiting for the requests in progress up to
  `--graceful-timeout` (25 seconds), and `--shutdown-delay` (`PYJO_SHUTDOWN_DELAY`)
  keeps serving with a failing `/readyz` before, so that a load balancer moves
  away first; QUIT stops at once, and HUP restarts the workers of `prefork`.
- `-c` limits the connections of a worker, `-c 1` serves one request at a
  time, for an application whose code blocks, and with `-r 1` closes the
  connection after it, as the sync workers of gunicorn.
- `-a` (`PYJO_ACCEPTS`, 10000) replaces a worker after as many connections,
  less up to half at random, so that the workers do not restart at once: it
  is the `--max-requests` of gunicorn with its jitter built in.
- A listen location with `?management=1` is a port of management for the
  probes and the metrics: `-l 'http://*:8080' -l 'http://*:9090?management=1'`,
  `plugin('Health', management=True)` and
  `r.get('/metrics').requires(management=True)`. The routes of the application
  do not answer there, and `management=True` answers on every port of a server
  without one, as `daemon` in development and `Pyjo.Test.Pyjo`, where
  `management='only'` answers 404. `prefork` serves it with one worker of its
  own, `prethread` with a thread. Its readiness fails with the check
  `workers` until a worker of the application is ready, once the hook
  `after_server_start` is fulfilled in it, but its liveness tells of that
  worker only: keep the liveness probe on the port of the application, as
  `tcpSocket`, and give the port of management a port of the Service that the
  Ingress does not route to.

## From gunicorn

An application on gunicorn, of Pyjoyment through `PYJO_WSGI=1` or of
another framework that a script mounts, moves to `prefork` with the same
worker model:

| gunicorn                                        | `prefork`                                                        |
| ----------------------------------------------- | ---------------------------------------------------------------- |
| `--bind 0.0.0.0:8080`                           | `-l 'http://*:8080'`, `PYJO_LISTEN`, or `PORT`                   |
| `--workers 8`                                   | `-w 8`, `PYJO_WORKERS`                                           |
| sync workers                                    | `-c 1 -r 1`: one connection at a time, closed after its response |
| `--workers 1 --threads 8`                       | `prethread -w 8 -c 1 -r 1`                                       |
| `--timeout 30`                                  | `-H 30`: stopped gracefully, killed after `-G`                   |
| `--graceful-timeout`                            | `-G` (25)                                                        |
| `--keep-alive`                                  | `-k`                                                             |
| `--max-requests 1000 --max-requests-jitter 100` | `-a 1400`: less up to half at random, 1050 on average            |
| `--forwarded-allow-ips`                         | `-p` with the networks of the proxies                            |
| `--access-logfile -`                            | `plugin('AccessLog')`                                            |
| `--reload`                                      | `pyjo-reload`                                                    |
| `GUNICORN_CMD_ARGS`                             | `PYJO_` and the name of each option                              |

- `-c 1` without `-r 1` keeps an idle connection of a client or a proxy on
  the worker for the keep-alive timeout, while the others wait in the
  backlog.
- A shell in the `CMD` of a container runs the server with `exec`, so that it
  gets `TERM`.
- `-S` (`PYJO_SHUTDOWN_DELAY`) and `-G` go into `terminationGracePeriodSeconds`
  of Kubernetes, 30 by default: `-S 5 -G 20` with the default, as
  `generate kubernetes --grace-period 30` sets them.
- The liveness probe of an application with `-c 1` is on `tcpSocket`, as an
  HTTP probe waits behind busy workers and restarts the pod, as
  `generate kubernetes --liveness-probe 8080` makes it; `/readyz` is the
  readiness probe.

## Access log

The servers write no access log of their own: the log of the application has
the requests only on the level `trace`. `plugin('AccessLog')` writes one line
for each response, of the routes, the static files, the mounted applications
and the `404` of the router, to the standard output, in the combined format of
Apache and nginx, which a container, Kubernetes and log analyzers take:

```text
203.0.113.7 - - [06/Nov/2026:09:42:28 +0000] "GET / HTTP/1.1" 200 39676 "-" "Mozilla/5.0 ..."
```

- `PYJO_LOG_FORMAT=json` makes the lines JSON, with the fields of the log and
  `httpRequest`, which Cloud Logging shows as a request; `format='json'` or
  `format='common'` choose one, and a format of its own has the directives of
  `LogFormat` of Apache, as `%D` for the time of the response in microseconds,
  where gunicorn has `%(D)s`, and `%{ms}T` in milliseconds:
  `plugin('AccessLog', format='%h %t "%r" %>s %b %{ms}T "%{X-Request-ID}i"')`.
  A dict of such formats is a line of JSON with fields of its own, a directive
  alone of its type, as a number or `null`:
  `plugin('AccessLog', format={'client': '%h', 'status': '%>s', 'request_id': '%{X-Request-ID}i'})`.
- The client is the remote address, of `X-Forwarded-For` behind a reverse
  proxy with `-p`; a gateway that sets a header of its own, as Istio, takes
  `plugin('AccessLog', client='X-Envoy-External-Address')`.
- The probes of the plugin Health are left out; `exclude=['/metrics']` replaces
  them with paths, regular expressions or a function of the transaction.
- `plugin('AccessLog', status=400)` logs the errors only, and
  `plugin('AccessLog', log=app.log)` writes into the log of the application,
  in its format, `log='/var/log/myapp/access.log'` into a file, and a pattern
  of strftime a file of each period, as
  `plugin('AccessLog', log='/var/log/myapp/access-%Y-%m-%d.log', tz='UTC')`;
  `tz` is the time zone of `%t`, of JSON and of the name, the local time by
  default, as `Pyjo.Log` has it. The files that have passed stay, for a job to
  remove them.
- The status `499` is a request whose client closed the connection before the
  response, `101` the handshake of a WebSocket, and the size of a chunked
  response is the one of its body as the server wrote it.

## Metrics

`app.metrics` is `Pyjo.Metrics`, with the API of OpenTelemetry, as
`opentelemetry-api` has it: `meter = app.metrics.meter('shop')`, then
`meter.create_counter('shop.orders', unit='{order}')` with `.add(1, {'status': 'paid'})`,
`meter.create_histogram('shop.payment.duration', unit='s')` with `.record(0.25)`
or `with histogram.time({'step': 'pay'}):`, and
`meter.create_observable_gauge('shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(len(queue))]])`.

- Create the instruments once, at the start of the application, not in an
  action; an attribute takes a value with a bound, never the ID of a user or
  the path of a request, as each combination of the values is a series.
- Nothing is recorded until an exporter adds a
  `Pyjo.Metrics.Export.MetricReader`. The exporters are distributions of their
  own: `plugin('Prometheus')` of Pyjo-Prometheus answers a scrape on
  `/metrics`, on the port of management when the server has one, and
  `plugin('OpenTelemetry')` of Pyjo-OpenTelemetry pushes with OTLP, as
  `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_SERVICE_NAME` configure it. The route
  of a reader of your own goes on that port with `requires(management=True)`.
- The toolkit records `http.server.request.duration`, with `http.route`, the
  pattern of the route rather than the path, `http.server.active_requests`,
  `http.client.request.duration` of `Pyjo.UserAgent`, `pyjo.eventloop.delay`,
  `pyjo.server.workers.ready`, and `pyjo.server.connection.count` and
  `pyjo.server.connection.max`, whose ratio tells how close the server is to
  `max_clients`, after which new connections wait, with the semantic conventions
  of OpenTelemetry where they have them.
- `Pyjo.Metrics.Runtime.new(app.metrics)`, once at the start of the
  application, after `import Pyjo.Metrics.Runtime`, adds the metrics of the
  process and of Python: `process.cpu.time`, `process.memory.usage`,
  `process.unix.file_descriptor.count`, `process.uptime`, `cpython.gc.collections`,
  `pyjo.gc.time`, `python.info`, `pyjo.info` with the reactor, and others. One that the platform does not give is
  left out, as the memory anywhere but on Linux.
- Each process has metrics of its own, and a scrape reaches one: with
  `prefork`, the reader of a scrape is `MetricReader.new(workers=True)`, added
  before the server starts, which sums the counters and the histograms of the
  workers and gives a gauge for each of them, with `pyjo.server.worker`. An
  exporter that pushes has a reader without it, and gives each worker with an
  instance of the service of its own.

- A test script of `Pyjo.Test` with a subtest for each step is a synthetic
  check of a live service: a timer runs it with
  `await Pyjo.Prove.run_script_p(...)`, as the skill `tests` shows, and its
  results are the gauges `pyjo.prove.script.success` and
  `pyjo.prove.test.success` of `app.metrics`. Run it with `daemon` in one
  replica, as each worker would run it, and alert also on
  `pyjo.prove.script.last_run.timestamp` that is old.

## Security headers

`plugin('SecurityHeaders')` adds to every response, of the routes, the static
files and the pages of errors, the headers that a review checks first:
`Strict-Transport-Security`, `Content-Security-Policy`, `Permissions-Policy`,
`X-Content-Type-Options: nosniff`, `Referrer-Policy` and
`Cross-Origin-Opener-Policy`. A header that an action sets is kept, and
`security_headers={...}` in the defaults of a route replaces the options for
its responses.

- HSTS, `max-age=31536000` by default, goes only with the responses of HTTPS,
  of a reverse proxy too with `-p`, never for `localhost`. A site that starts
  with it starts with `hsts={'max_age': 300}`, as browsers keep it and it
  cannot be taken back, and adds `include_subdomains` and `preload` once every
  subdomain has HTTPS.
- The default CSP, `base-uri 'self'; frame-ancestors 'self'; object-src
  'none'`, restricts no script or style. A policy of the pages goes into
  `csp_report_only` with `reports='/csp-reports'`, a route that logs the
  violations and emits the hook `csp_report`, and into `csp` once the reports
  are clean.
- An inline script or style needs the nonce of the response, which the tag
  helpers `javascript` and `stylesheet` and `csp_nonce()` give, and a response
  with a nonce gets `Cache-Control: private`: a page that a CDN keeps loads its
  scripts and styles from files, allowed by the sources of the policy, as
  `'self'`, not by a nonce, which the CDN would give to every client.
- `Permissions-Policy` turns off the camera, the geolocation and the microphone
  by default: `permissions={'geolocation': ['self']}` allows a feature to the
  pages.
- CORS, for the pages of other sites that read the application, is
  `plugin('CORS')`, of the skill `api`.

## Containers, Kubernetes and AWS Lambda

```sh
python app.py generate pyproject                   # the project of uv, with the dependencies of the script
python app.py generate dockerfile -p 8080          # Dockerfile and .dockerignore, prefork with a HEALTHCHECK of /livez
python app.py generate kubernetes -i myapp         # kubernetes/base, dev and prod for Kustomize
python app.py generate lambda-zip                  # the ZIP files of a function and of its layers
python app.py generate lambda-zip --function-only  # the function alone, for the public layers
docker build -t myapp . && docker run -p 8080:8080 myapp
kubectl apply -k kubernetes/prod
```

- The `Dockerfile` runs `prefork` on `PORT` in the mode `production`, with a
  `HEALTHCHECK` of `/livez`; `--graceful-timeout` and `--user` adjust it, and
  `--target lambda` makes an image of AWS Lambda.
- `kubernetes/dev` runs the files of the project from a ConfigMap on the image
  of uv, `kubernetes/prod` the image of `-i`, with the probes of `/livez` and
  `/readyz` and the graceful stop of the pods. `--grace-period 30` keeps the
  `terminationGracePeriodSeconds` of Kubernetes, with the graceful timeout of
  what the shutdown delay and 5 seconds leave, 20 seconds, and
  `--liveness-probe 8080` puts the liveness probe on `tcpSocket` of the port,
  for workers of `-c 1`.
  `--management-port 9090` adds a port of management to the container and the
  Service, with `PYJO_LISTEN`, and with `plugin('Health', management=True)`
  the startup and readiness probes there, both on `/readyz`, and the liveness on `tcpSocket` of
  the port of the application; an existing `base/deployment.yaml` and
  `base/service.yaml` are written once, so remove them first.
- On AWS Lambda the script ends with `handler = app.start()`: the runtime of
  Python calls `app.handler`, and a custom runtime runs the script itself.
- The public layers of
  [Pyjoyment-Lambda-Layers](https://github.com/pyjoyment/Pyjoyment-Lambda-Layers),
  as `python3_14-arm64` of Python for `provided.al2023` and
  `pyjoyment-0_3_0-python3_14` of Pyjoyment 0.3.0, also for the runtime
  `python3.14`, are taken by the ARN of a version, which the index of a
  release gives, with the aliases of the latest Pyjoyment, as
  `pyjoyment-python3_14`, in the index of the latest release:
  `python -m Pyjo 'g("https://github.com/pyjoyment/Pyjoyment-Lambda-Layers/releases/latest/download/layers.json").json("/pyjoyment-python3_14/eu-central-1")'`.
  `--function-only` tells the version of Pyjoyment of the dependencies, which
  the layer of Pyjoyment is to have: the layers of an older version are in
  the latest release whose tag has it, as `0.3.0+2026.11.05`, and those of a
  version come after its release, so a function of an unreleased checkout
  takes a layer of its own build. The public layer of Pyjoyment has
  Pyjo-AWS too: `--layer-package Pyjo-AWS` leaves it out of the function, as
  the layer of its own build does, while another distribution of the namespace
  `Pyjo`, as Pyjo-MCP, stays in the function.

## Precompressed static files

Static files are served as they are; `renderer.compress` gzips only the
content that the application generates. Compress the static files at the
build, next to the originals, and `Pyjoyment.Static` serves a variant to the
clients whose `Accept-Encoding` takes it, as nginx `gzip_static` would:

```sh
find public -type f -size +1k \( -name '*.css' -o -name '*.js' -o -name '*.svg' \) \
  -exec gzip -k -f -9 -n {} + -exec brotli -k -f -q 11 {} + -exec zstd -q -k -f -19 {} +
python app.py generate dockerfile --compress public   # gzip variants written in the image
python app.py generate dockerfile -a brotli -a zstd -c public   # and brotli and zstd of the packages of Debian
python app.py generate lambda-zip --compress public  # variants in function.zip, with the compressors of the machine
python app.py generate lambda-zip -c public -e br -e gzip   # only the encodings that CloudFront forwards
```

- `app.static.encodings`, `{'br': '.br', 'zstd': '.zst', 'gzip': '.gz'}` by
  default, gives the extensions and the order of preference; `{}` turns it
  off. The variant gets `Content-Encoding`, the `Content-Type` of the file, an
  `ETag` of its own, and every response of the file `Vary: Accept-Encoding`.
- Compress the formats of text: CSS, JavaScript (`.js`, `.mjs`), JSON, source
  maps, SVG, HTML, plain text, CSV, XML, WebAssembly, TTF and OTF fonts.
- Do not compress what is compressed already, whose variant is only larger:
  PNG, JPEG, GIF, WebP and AVIF images, video, audio, WOFF and WOFF2 fonts,
  PDF, and archives (`.zip`, `.gz`, `.br`, `.zst`). Skip files under about a
  kilobyte, and remove a variant that is not smaller than its file.
- `generate dockerfile --compress` writes the variants in the image, of the
  formats of text or of `--compress-pattern`: `.gz` always, `.br` and `.zst`
  when `--apt-package brotli --apt-package zstd` installs the tools, which the
  image of Python lacks; otherwise write them before the build, and the image
  copies them.
- `generate lambda-zip --compress` writes them into `function.zip`: `.gz`
  always, `.zst` with Python 3.14 or the command `zstd`, `.br` with the
  command `brotli` of the machine that builds it.
- `--compress-encoding` (`-e`) of both generators, repeatable, writes only the
  encodings that the clients get, as `br` and `gzip` behind CloudFront, which
  normalizes `Accept-Encoding` to them: a `.zst` there is never served. An
  encoding of the option without its compressor fails the build. The names
  are the ones of `app.static.encodings`, which the application sets to the
  same, as `{'br': '.br', 'gzip': '.gz'}`, to look for no other variant.
- `app.static.immutable`, a regular expression of the paths of names with a
  hash of their content, as `r'^assets/.+\.[0-9a-f]{8,}\.[^/]+$'`, serves
  them with `Cache-Control: public, max-age=31536000, immutable`, and
  `app.static.cache_control`, a string or a function of `(c, rel)`, the other
  files, as `'public, max-age=60'`; without them, browsers revalidate every
  file at every page view.
- A variant older than its file is ignored, so a build that changes a file
  without compressing it again serves the file; keep the mtime of the file
  (`gzip -k`, `brotli -k` and `zstd -k` copy it). A `Range` request gets the
  file.

## WSGI, ASGI and FastCGI servers

```sh
PYJO_WSGI=1 gunicorn app:application               # the script ends with application = app.start()
PYJO_ASGI=1 uvicorn app:application
PYJO_LISTEN='fcgi://127.0.0.1:9000' python app.py daemon    # FastCGI behind nginx or Caddy
```

- Through WSGI the event loop serves one request at a time of each worker of
  the server, and WebSockets need the servers of Pyjoyment or ASGI.

## Mistakes

- `daemon` in production serves with one process, without restarting a
  worker that stops; `prefork` restarts its workers.
- `app.secrets` committed with the code signs the cookies of every
  deployment: take it from the environment or the configuration.
- `plugin('EnvConfig')` takes the prefix of the moniker, `MY_APP_` of
  `my_app.py`, and `__` for a nested key; a key without a default is a string,
  unless `options=['timeout=i', 'hosts=s@']` types it. In Kubernetes, a service
  named as the application sets `MY_APP_PORT=tcp://...` in its pods, unless
  the pod has `enableServiceLinks: false`, as the generated manifests do.
- `/readyz` with the checks of a database in the liveness probe restarts the
  containers when the database is down: liveness is `/livez`.
- The `timeout` of `Health` bounds a check that returns a promise or a
  coroutine; a check that returns a value runs to its end, blocking the event
  loop, so the timeouts of its client bound it, as `connect_timeout` of a
  database.
- `plugin('Health')` answers `/healthz` before the routes, also of a mounted
  application with its own: `healthz=None` leaves it to the application.
- A blocking request handler under `daemon` blocks every connection: more
  workers of `prefork`, `-c 1`, or code that does not block.
- No `Strict-Transport-Security` behind a reverse proxy without `-p`
  (`PYJO_REVERSE_PROXY=1`): the application takes the request for one of HTTP,
  as `X-Forwarded-Proto` is ignored without it.
- A CSP in `csp` before its reports are read blocks the scripts of the pages
  in production; `'unsafe-inline'` next to a nonce is ignored by browsers, and
  a `style` or `onclick` attribute is blocked by a policy of the styles or the
  scripts with a nonce.
- The log goes to the standard error, which a container, Kubernetes and AWS
  Lambda collect as it is written; `PYJO_LOG_FORMAT=json` makes each line
  JSON for a collector of logs, and `PYJO_LOG_LEVEL` its level. `print` goes
  to the standard output, which is buffered in blocks there, without a level.

## Documentation

- Cookbook, deployment: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html
- Pyjoyment.Plugin.Health: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Plugin_Health.html
- Pyjo.Server.Prefork: https://pyjoyment.readthedocs.io/en/stable/api/Pyjo_Server_Prefork.html
- From gunicorn: https://pyjoyment.readthedocs.io/en/stable/guides/gunicorn.html
- generate dockerfile: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Command_Author_generate_dockerfile.html
- Rendering, precompressed static files: https://pyjoyment.readthedocs.io/en/stable/guides/rendering.html#precompressed-static-files
- Cookbook, metrics: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#metrics
- Pyjo.Metrics: https://pyjoyment.readthedocs.io/en/stable/api/Pyjo_Metrics.html
- Cookbook, test as a service: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#test-as-a-service
- Pyjoyment.Plugin.Prometheus: https://pyjoyment.readthedocs.io/projects/pyjo-prometheus/
- Pyjoyment.Plugin.OpenTelemetry: https://pyjoyment.readthedocs.io/projects/pyjo-opentelemetry/
- Cookbook, security headers: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#security-headers
- Pyjoyment.Plugin.SecurityHeaders: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Plugin_SecurityHeaders.html
