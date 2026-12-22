# Docker Smoke Test

The workflow Docker Smoke Test builds and runs the images of
`generate dockerfile`, for an application, a Lite script with
`pyproject.toml` and one with the inline metadata of PEP 723, and checks that
they serve their pages and stop gracefully on the TERM of `docker stop`: the
Lite script with `pyproject.toml` in an image of `generate dockerfile --port`,
which exposes its port, and the one with the inline metadata on the port of
`PORT` of the container, as Knative sets it, and the application in an image
of `generate dockerfile --graceful-timeout`, whose workers stop with it. Its
variant `lambda` runs a Lite script that ends with `handler = app.start()` as
an event function in the image of AWS Lambda for Python, whose emulator of the
Runtime API it invokes with the events of the payload formats 2.0 and 1.0,
its variant `lambda-stream` runs the same script with
`PYJO_LAMBDA_INVOKE_MODE=RESPONSE_STREAM` through the wrapper of
`examples/lambda_stream`, which the emulator runs in the place of the runtime
client of the image, as it has no `AWS_LAMBDA_EXEC_WRAPPER`, and checks the
format of the stream, as the emulator gives the whole stream at its end, with
the content type `application/octet-stream`, its variant `lambda-image` runs a
Lite script with `pyproject.toml` in an image of `generate dockerfile --target
lambda`, whose command is the runtime of the function itself, under the
emulator of the Runtime API, which the image has not, so the script mounts the
binary of its release as the entry point of the container, of `RIE_VERSION` of
the workflow, which Renovate bumps, or the latest one, and invokes it buffered
and streaming, its variant `lambda-zip` runs the same script in the ZIP files of
`generate lambda-zip`, extracted where Lambda extracts them, the layers in `/opt`
and the function in `/var/task`, in the image of the custom runtime
`provided.al2023`, whose emulator runs the `bootstrap` of the function, and
checks that the Python of python-build-standalone reads the certificates of
Amazon Linux, which its OpenSSL looks for in `/etc/ssl`, and finds Pyjoyment in
its layer, and in the ZIP files of `generate lambda-zip --runtime python3.14`
in the image of the runtime of Python, whose function has no Pyjoyment of its
own, so that its invocations tell that the runtime finds the layer, and its
variant
`fastcgi` runs a Lite script that listens for FastCGI, with
`PYJO_LISTEN`, behind Caddy in a container of its own on the same network,
whose image `Dockerfile.caddy` pins, so that Renovate bumps it, and checks the
pages through Caddy, its variant `h2c` runs the same script listening for
HTTP/2 with prior knowledge, with `PYJO_LISTEN=h2c://`, and over TLS, with
`https://` and `alpn`, which curl requests directly, with HTTP/2 and, over TLS,
HTTP/1.1, and checks both with h2spec, which `Dockerfile.h2spec` builds from its
source, as its image and its releases are for x86-64 only, of the version of
its `ARG`, which Renovate bumps from the comment before it, its variant
`h2c-caddy` runs it behind the same Caddy with `Caddyfile.h2c`, whose
`reverse_proxy` to `h2c://` and to `https://` with `versions 2` multiplexes
the requests of many connections of curl `--parallel` on its connections of
HTTP/2 to the application, with responses and requests larger than the windows
of a stream and of the connection, which routes of its own add to the script,
with one that tells the version of HTTP that reaches the application, and the
WebSockets, which Caddy does not pass on over HTTP/2, to a listen location of
HTTP/1.1 of the application, as the Cookbook says, its variant `h2c-envoy`
runs it behind Envoy with `envoy.yaml`, the configuration of the Cookbook,
which speaks HTTP/2 to the application also for the WebSockets, with the
extended CONNECT of RFC 8441, and passes the `Server` of the application
through, and whose image `Dockerfile.envoy` pins; the steps of these two, the
script of their application, `build_h2_app`, and its requests through the
proxy, `through` and `websocket_through`, whose WebSocket `websocket.py` opens
with `Pyjo.UserAgent`, are in `lib.sh`, and its
variant `kubernetes` runs a Lite script with the plugin Health in the manifests
of `generate kubernetes` on a cluster of kind of its own, with a kubeconfig of
its own, which the node of `KIND_NODE_IMAGE` of the workflow mounts the
temporary directory of: `dev` with the application in
a ConfigMap and a change of it in a new one, `dev` with `--host-path` reloaded
when the script changes, `prod` on the image of `generate dockerfile`,
loaded with `kind load`, rolled out again without a failed request, and `dev`
with `prefork` and `--management-port`, whose worker of management answers
the probes of `Health` on the port of management of the Service, where the
port of the application has no `/readyz`. The
script of `dev` takes the wheel of the checkout from `/wheel`, which an overlay
of the test mounts over the one of `dev`, as the ConfigMap has the
application, not its dependencies, which uv installs in the pod. CI installs
kind and kubectl with `helm/kind-action`, of the versions of the workflow,
which Renovate bumps.
The image gets the wheel of the checkout, as the version that is tested is not
on PyPI, which is the only change of the generated `Dockerfile`. The workflow
runs only `tt/docker-smoke/smoke.sh`, which runs the script of a variant, as
`app.sh`, with the steps they share in `lib.sh`, so that the logic of the test
is in files of its own, which run locally as well, with Docker:

```sh
mise exec -- tt/docker-smoke/smoke.sh app
```

`smoke.sh` runs the script under `Pyjo.Prove`, with the options that follow
the variant, as the formatters of the reports in CI. The script prints its TAP
with `ok` and `fail` of `lib.sh`, which number the test points, and the plan at
its exit. `lib.sh` moves the standard output of the script to its standard
error, which `Pyjo.Prove` passes on as it comes, so that the output of `docker
build` and of the other commands does not mix with the TAP, which goes to the
file descriptor 3; a test point of a command that runs in a subshell, as `$(...)`
or a pipe, would not count. Each variant uploads its JUnit XML, as the jobs of
the workflow Tests do, and the job Docker Smoke Test makes the summary of the
summaries with the same action, `.github/actions/test-report`, whose comment of
the pull request has a marker with the name of the workflow, so that the two
comments are apart.
