# An application on Google Cloud Run, on the public image of Pyjoyment

`app/app.py` is an application of `Pyjoyment.Lite` that runs on the public image
of [Pyjoyment-Docker-Images](https://github.com/pyjoyment/Pyjoyment-Docker-Images),
which has Python, Pyjoyment and its distributions, as Pyjo-GCP. The OpenTofu of
this directory mounts the application as `/app` of the image, so there is no
`Dockerfile`, no Docker, no build and no registry of its own, and deploys a
service account that reads only the application, and the service with its
probes.

The packages are the ones of the image, whatever the inline metadata of the
script says. An application that needs others is an image of its own, as
[`cloud_run/`](../cloud_run/README.md) deploys it, or an archive with its
dependencies, as [`cloud_run_source/`](../cloud_run_source/README.md).

## Running locally

```sh
uv run python examples/cloud_run_image/app/app.py daemon
docker run --rm -p 3000:3000 -v ./examples/cloud_run_image/app:/app:ro docker.io/pyjoyment/pyjoyment:python3.15
```

Its test requests the application in its own process:

```sh
uv run python -m Pyjo.Prove -l t/examples/cloud_run_image/app.py
```

## Deploying to Google Cloud

OpenTofu 1.13 deploys it with the Application Default Credentials of
`gcloud auth application-default login`, to the project of the variable
`project`, which `-var project=NAME` or a `terraform.tfvars` of this directory,
which git ignores, gives:

```hcl
project = "myproject"
region  = "europe-central2"
```

```sh
tofu -chdir=examples/cloud_run_image init
tofu -chdir=examples/cloud_run_image apply
```

The variable `mount` says where the application is:

- `secret`, the default, is the script as a secret of Secret Manager, which
  holds 64 KiB,
- `bucket` is the directory `app`, with its templates and its static files, in a
  bucket of Cloud Storage, in the region of the service.

A change of the application deploys a new revision. The tag of the image does
not: Cloud Run takes the image that it names when it deploys a revision, and
keeps it. The tag `<version>-python3.15` of the variable `image` names the
version of Pyjoyment too, the one of the `pyproject.toml` of its release, and
`<version>-python3.15-<YYYYMMDD>` the day of its publication, a tag that never
moves.

A deployment of a tag that has just been published can fail with `not found`, as
Cloud Run takes the image through a cache of Docker Hub, and works a few minutes
later. The same `apply` does not try it again: the service has the new tag
already, although its revision has failed, so OpenTofu finds no changes, and the
requests still go to the revision before. Deploy another tag first, and then the
new one:

```sh
tofu -chdir=examples/cloud_run_image apply -var image=docker.io/pyjoyment/pyjoyment:python3.15
tofu -chdir=examples/cloud_run_image apply -var image=docker.io/pyjoyment/pyjoyment:<version>-python3.15-<YYYYMMDD>
```

The file of a secret passes for a terminal on Cloud Run, so `python app.py`
would run it line by line, as the interactive interpreter does, and end a
function at its first empty line. The service runs `python -m app prefork`
instead, which imports the script.

The other variables are those of `cloud_run/`: `enabled`, `public`, `workers`
and `max_instances`.

The output `url` is the URL of the service, which the test takes in
`TEST_CLOUD_RUN_IMAGE_URL`:

```sh
TEST_CLOUD_RUN_IMAGE_URL=$(tofu -chdir=examples/cloud_run_image output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/cloud_run_image/app.py
```

An instance stops when no request comes for a while, and the next request
starts one. To keep the resources without any instance, scale the service to
zero, where it answers 503 until an `apply` without the variable:

```sh
tofu -chdir=examples/cloud_run_image apply -var enabled=false
```

The resources go away with the command below, which leaves the APIs of the
project enabled:

```sh
tofu -chdir=examples/cloud_run_image destroy
```
