---
name: hosting
description: Choose where a Pyjoyment application runs, and deploy it there. Use for the question of how to deploy an application, for its container, with the public images of Pyjoyment that run a script without a Dockerfile, or with an image of its own of generate dockerfile, for the manifests of Kubernetes of generate kubernetes, for Google Cloud Run with an image, a script in a secret or generate cloud-run-source, for AWS Lambda with the ZIP files of generate lambda-zip and the public layers, for platforms that set PORT, as Render, Koyeb, Heroku and Knative, and for a machine with systemd behind nginx or Caddy. The servers, their options, probes, metrics, logs and headers are the skill deploy.
---

# Hosting

An application of Pyjoyment is a process that listens on the port of `PORT`,
3000 by default, and stops gracefully on `TERM`, so it runs wherever a container
or a process of Python does. Its commands write the files of a deployment. Take
the first row that fits, as each one below it has more to build and to maintain:

| The application                                         | Where                                                                |
| ------------------------------------------------------- | -------------------------------------------------------------------- |
| one script, with the packages of the public image       | the public image, with the script mounted: Docker, Cloud Run         |
| any, in development on Kubernetes                       | `generate kubernetes`, its overlay `dev`, without a build            |
| many files, other packages, a platform that sets `PORT` | an image of its own, `generate dockerfile`                           |
| any, in production on Kubernetes                        | that image, with the overlay `prod` of `generate kubernetes`         |
| requests now and then, or events of AWS                 | AWS Lambda, `generate lambda-zip` with the public layers             |
| a machine of its own                                    | `prefork` or `pyjo-hot` as a unit of systemd, behind a reverse proxy |

WebSockets and recurring timers need a process that lives: a container or a
machine, not AWS Lambda, and on Cloud Run `--no-cpu-throttling` for the timers.
Server-Sent Events work on AWS Lambda only with the invoke mode
`RESPONSE_STREAM`.

## The public image

```sh
docker run --rm -p 3000:3000 -v ./app.py:/app/app.py:ro ghcr.io/pyjoyment/pyjoyment
docker run --rm -p 3000:3000 -v ./app.py:/app/app.py:ro ghcr.io/pyjoyment/pyjoyment uv run --script app.py daemon
```

- Do not write a `Dockerfile` for an application of one script. The images of
  [Pyjoyment-Docker-Images](https://github.com/pyjoyment/Pyjoyment-Docker-Images),
  `ghcr.io/pyjoyment/pyjoyment` and `docker.io/pyjoyment/pyjoyment`, for x86-64
  and ARM64, run `python -m app prefork` in `/app`, in the mode `production`.
- They have Pyjoyment, Pyjo-AWS, Pyjo-GCP, Pyjo-MCP, Pyjo-OpenTelemetry and
  Pyjo-Prometheus. The default command has only these, whatever the inline
  metadata of the script says; `uv run --script app.py daemon` installs what the
  metadata adds, from PyPI, at each start.
- The tags are `latest`, `python3.15` of a version of Python, and
  `<version>-python3.15` of a version of Pyjoyment too, which a deployment
  names: take the version that the `pyproject.toml` of the application has. All
  of them move with a new build, but for `<version>-python3.15-<YYYYMMDD>`, of
  the day of a publication. `python3.15t` is the free-threaded build, for
  `prethread`, and `pypy3.12` PyPy. The labels `dev.pyjoyment.package.*` have the versions of the
  distributions.
- An image `FROM` it, with `RUN uv pip install jinja2` and `COPY app.py ./`, adds
  the packages and the files for good.

## An image of its own

```sh
python app.py generate pyproject                   # the project of uv, with the dependencies of the script
python app.py generate dockerfile -p 8080          # Dockerfile and .dockerignore, prefork with a HEALTHCHECK of /livez
docker build -t myapp . && docker run -p 8080:8080 myapp
```

- The `Dockerfile` runs `prefork` on `PORT` in the mode `production`, with a
  `HEALTHCHECK` of `/livez` of the plugin `Health`; `--graceful-timeout` and
  `--user` adjust it, and `--compress public` writes the precompressed static
  files.
- The platforms that set `PORT` of a container, as Render, Koyeb, Heroku and
  Knative, run this image. They end TLS, so set `PYJO_REVERSE_PROXY=1`.

## Kubernetes

```sh
python app.py generate kubernetes -i myapp         # kubernetes/base, dev and prod for Kustomize
kubectl apply -k kubernetes/dev
kubectl apply -k kubernetes/prod
```

- `kubernetes/dev` runs the files of the project from a ConfigMap on the public
  image, without a build, or with `--host-path` from the directory of the
  project on a local cluster, reloaded when a file changes; `kubernetes/prod`
  runs the image of `-i`, with the probes of `/livez` and `/readyz` and the
  graceful stop of the pods.
- `--grace-period 30` keeps the
  `terminationGracePeriodSeconds` of Kubernetes, with the graceful timeout of
  what the shutdown delay and 5 seconds leave, 20 seconds, and
  `--liveness-probe 8080` puts the liveness probe on `tcpSocket` of the port,
  for workers of `-c 1`.
- `--management-port 9090` adds a port of management to the container and the
  Service, with `PYJO_LISTEN`, and with `plugin('Health', management=True)`
  the startup and readiness probes there, both on `/readyz`, and the liveness on `tcpSocket` of
  the port of the application; an existing `base/deployment.yaml` and
  `base/service.yaml` are written once, so remove them first.

## Google Cloud Run

```sh
gcloud secrets create myapp --data-file=app.py
gcloud run deploy myapp --image docker.io/pyjoyment/pyjoyment:python3.15 --command python --args=-m,app,prefork \
  --set-secrets /app/app.py=myapp:1 \
  --set-env-vars PYJO_GRACEFUL_TIMEOUT=8,PYJO_REVERSE_PROXY=1,PYJO_LOG_FORMAT=json,PYJO_WORKERS=2
gcloud run deploy myapp --source . \
  --set-env-vars PYJO_MODE=production,PYJO_REVERSE_PROXY=1,PYJO_LOG_FORMAT=json,PYJO_WORKERS=2
```

- The first way has no build: a script of 64 KiB at most is a secret, which the
  service account of the service reads with the role
  `roles/secretmanager.secretAccessor`, and a new version of the script is
  `gcloud run services update myapp --update-secrets /app/app.py=myapp:2`. The
  second one builds the `Dockerfile` of `generate dockerfile -p 8080
  --graceful-timeout 8` in the cloud.
- The file of a secret passes for a terminal on Cloud Run, so `python app.py`
  and `uv run --script app.py` run it line by line, as the interactive
  interpreter does, and end a function at its first empty line: keep
  `--command python --args=-m,app,prefork`, which imports the script.
- An application of many files, or a larger script, runs without a build too,
  from a bucket of Cloud Storage in the place of the secret:
  `--add-volume name=app,type=cloud-storage,bucket=myapp-source,readonly=true
  --add-volume-mount volume=app,mount-path=/app`, with the role
  `roles/storage.objectViewer` on the bucket. Cloud Run mounts no parameter of
  Parameter Manager.
- Only the callers with `roles/run.invoker` reach the service, unless
  `--no-invoker-iam-check` opens it to anyone. `gcloud run services update myapp
  --scaling=0` keeps the service without any instance, where it answers 503, and
  `--scaling=auto` starts it again.
- Cloud Run keeps some paths that end with `z` for itself, so give the plugin
  others: `plugin('Health', livez='/health/live', readyz='/health/ready',
  healthz=None)`. It gives 10 seconds to stop (`generate dockerfile
  --graceful-timeout 8`), no CPU between the requests without
  `--no-cpu-throttling`, and needs `PYJO_REVERSE_PROXY=1`. `generate
  cloud-run-source` writes `dist/source.tar.gz`, which Cloud Run runs on its
  base image of Python without a build, a preview. A function of Cloud Run
  returns the WSGI application, `application = app.start()` with `PYJO_WSGI=1`,
  from `def hello(request)` of `main.py`, without WebSockets.

## AWS Lambda

```sh
python app.py generate lambda-zip                  # the ZIP files of a function and of its layers
python app.py generate lambda-zip --function-only  # the function alone, for the public layers
python app.py generate dockerfile --target lambda  # an image of the function
```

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

## A machine

```ini
[Service]
Type=simple
WorkingDirectory=/srv/myapp
Environment=PYJO_MODE=production PYJO_LISTEN=http://127.0.0.1:8080 PYJO_REVERSE_PROXY=1
ExecStart=/srv/myapp/.venv/bin/python app.py prefork
Restart=always
```

- `prefork` in the foreground leaves its restart and its log to systemd. For new
  versions without a refused connection, `pyjo-hot` replaces its processes on
  HUP, with the unit of the Cookbook.
- nginx or Caddy in front of it ends TLS, and passes `X-Forwarded-For`,
  `X-Forwarded-Proto` and the upgrade of the WebSockets on, as the Cookbook has
  their configurations. Without a proxy, a listen location `https://` has the
  certificate itself.

## Mistakes

- A `Dockerfile`, a registry and a build in CI for a script that the public
  image runs.
- The tag `latest` in a deployment: it moves with each release, so a restart
  can bring another version of Pyjoyment.
- `127.0.0.1` in `PYJO_LISTEN` or `-l` of a container, which nothing outside of
  it reaches: leave them out, or listen on `http://*:3000`.
- `daemon` in production, which is one process that nothing restarts, but for
  the platform, and `pyjo-reload`, which is for development.
- Secrets in an image or in a ConfigMap: take them from the environment, with
  `plugin('EnvConfig')`, of a Secret of Kubernetes, of Secret Manager or of
  systemd.
- State in the memory or in the files of an instance: Cloud Run, Kubernetes and
  AWS Lambda run several of them, and stop them.

## Documentation

- Cookbook, containers: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#containers
- Cookbook, Google Cloud Run: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#google-cloud-run
- Cookbook, AWS Lambda: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#aws-lambda
- Cookbook, pre-forking, with systemd: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#pre-forking
- Cookbook, Nginx: https://pyjoyment.readthedocs.io/en/stable/guides/cookbook.html#nginx
- generate dockerfile: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Command_Author_generate_dockerfile.html
- generate kubernetes: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Command_Author_generate_kubernetes.html
- generate cloud-run-source: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Command_Author_generate_cloud_run_source.html
- generate lambda-zip: https://pyjoyment.readthedocs.io/en/stable/api/Pyjoyment_Command_Author_generate_lambda_zip.html
- Images, tags and manifests: https://github.com/pyjoyment/Pyjoyment-Docker-Images
