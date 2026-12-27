# An application on Google Cloud Run, without an image

`app/app.py` is an application of `Pyjoyment.Lite` that Cloud Run runs from its
source, on its own base image of Python, which the OpenTofu of this directory
deploys: the archive of `generate cloud-run-source` in a bucket of Cloud
Storage, a service account without any role, and the service with its probes.
There is no `Dockerfile`, no Docker, no registry of images and no build in the
cloud, as Pyjoyment is Python alone, without dependencies.

This deployment of prebuilt source is a preview of Cloud Run, so its OpenTofu
needs the provider `google-beta`; [`cloud_run/`](../cloud_run/README.md)
deploys an image of `generate dockerfile`.

The application is the directory `app`, as the generator puts every file of the
current directory into the archive, which would take the state of OpenTofu too.
The inline metadata of the script takes Pyjoyment of the checkout.

## Running locally

```sh
uv run python examples/cloud_run_source/app/app.py daemon
```

Its test requests the application in its own process:

```sh
uv run python -m Pyjo.Prove -l t/examples/cloud_run_source/app.py
```

## Deploying to Google Cloud

The generator writes the archive to `app/dist`, which git ignores, for the
Python of the base image of the variable `base_image`,
`google-24/runtimes/python315` by default:

```sh
uv run --directory examples/cloud_run_source/app python app.py generate cloud-run-source --python 3.15
```

OpenTofu 1.13 deploys it with the Application Default Credentials of
`gcloud auth application-default login`, to the project of the variable
`project`, which `-var project=NAME` or a `terraform.tfvars` of this directory,
which git ignores, gives:

```hcl
project = "myproject"
region  = "europe-central2"
```

```sh
tofu -chdir=examples/cloud_run_source init
tofu -chdir=examples/cloud_run_source apply
```

The name of the archive in the bucket has its hash, so a new build of the same
files changes nothing, and a change of them, or of Pyjoyment, deploys a new
revision. The bucket is in the region of the service.

The other variables are those of `cloud_run/`: `enabled`, `public`, `workers`
and `max_instances`.

The output `url` is the URL of the service, which the test takes in
`TEST_CLOUD_RUN_SOURCE_URL`:

```sh
TEST_CLOUD_RUN_SOURCE_URL=$(tofu -chdir=examples/cloud_run_source output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/cloud_run_source/app.py
```

An instance stops when no request comes for a while, and the next request
starts one. To keep the resources without any instance, scale the service to
zero, where it answers 503 until an `apply` without the variable:

```sh
tofu -chdir=examples/cloud_run_source apply -var enabled=false
```

The resources go away with the command below, which leaves the APIs of the
project enabled:

```sh
tofu -chdir=examples/cloud_run_source destroy
```
