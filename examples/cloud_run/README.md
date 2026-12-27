# An application on Google Cloud Run

`app/app.py` is an application of `Pyjoyment.Lite` that runs on the pre-forking
server of Pyjoyment in a container of Cloud Run, which the OpenTofu of this
directory deploys: the image of `generate dockerfile`, a registry of Artifact
Registry for it, a service account without any role, and the service with its
probes.

The application is the directory `app`, as the image takes every file of it,
which would take the state of OpenTofu too. The inline metadata of the script
takes the latest release of Pyjoyment from PyPI for the image, where
`uv run python` runs the script with Pyjoyment of the checkout.

## Running locally

```sh
uv run python examples/cloud_run/app/app.py daemon
```

Its test requests the application in its own process:

```sh
uv run python -m Pyjo.Prove -l t/examples/cloud_run/app.py
```

## Deploying to Google Cloud

The generator writes `Dockerfile` and `.dockerignore` to the directory `app`,
which git ignores:

```sh
uv run --directory examples/cloud_run/app python app.py generate dockerfile --port 8080 --graceful-timeout 8 --user app
```

OpenTofu 1.13 deploys it with the Application Default Credentials of
`gcloud auth application-default login`, to the project of the variable
`project`, which `-var project=NAME` or a `terraform.tfvars` of this directory,
which git ignores, gives:

```hcl
project = "myproject"
region  = "europe-central2"
```

The Docker of this machine builds the image, for x86-64, the only platform of
Cloud Run, and pushes it with the same credentials:

```sh
tofu -chdir=examples/cloud_run init
tofu -chdir=examples/cloud_run apply
```

The tag of the image is the hash of the files of the application, so a change
of them, or of the `Dockerfile`, deploys a new revision, and the same files
change nothing. A newer Pyjoyment on PyPI is not such a change: a `version`
of the dependency, as `Pyjoyment==0.6.0`, or the lock file of
`uv lock --script app.py` is.

The service answers anyone, with `-var public=false` only the callers with the
role `roles/run.invoker`. Other variables are `workers`, the workers of the
server, `max_instances`, which bounds the cost, and `cpu_always`, which gives
an instance its CPU between the requests too, for timers and exporters of
metrics, and bills it for all its life.

The output `url` is the URL of the service, which the test takes in
`TEST_CLOUD_RUN_URL`:

```sh
TEST_CLOUD_RUN_URL=$(tofu -chdir=examples/cloud_run output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/cloud_run/app.py
```

The log of the application is in Cloud Logging, with the levels of its
messages:

```sh
gcloud run services logs read pyjoyment --project myproject --region europe-central2
```

An instance stops when no request comes for a while, and the next request
starts one. To keep the resources without any instance, scale the service to
zero, where it answers 503 until an `apply` without the variable:

```sh
tofu -chdir=examples/cloud_run apply -var enabled=false
```

The service costs nothing while no request comes, but its image takes space in
the registry. The resources go away with the command below, which leaves the
APIs of the project enabled:

```sh
tofu -chdir=examples/cloud_run destroy
```
