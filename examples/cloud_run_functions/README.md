# A function of Google Cloud Run

`function/main.py` is an application of `Pyjoyment.Lite` that runs as an HTTP
function of Cloud Run, formerly Cloud Functions, which the OpenTofu of this
directory deploys: its source in a bucket of Cloud Storage, the build of Cloud
Build with a service account of its own, a registry for the image of the
build, and the function, with a service account without any role.

A function is a service of Cloud Run whose server is
[Functions Framework](https://github.com/GoogleCloudPlatform/functions-framework-python),
which calls a function of `main.py` with each request of Flask. Flask takes a
WSGI application as a response, so the function returns the one of Pyjoyment,
which answers with its own routes:

```python
application = app.start()


def hello(request):
    return application
```

It is for a project whose deployments are functions already. Otherwise
[`cloud_run/`](../cloud_run/README.md) and
[`cloud_run_source/`](../cloud_run_source/README.md) run the same application
on the server of Pyjoyment, without Flask, and with what WSGI does not have:
WebSockets, and actions that wait without a thread each.

## Running locally

The script runs as an application of its own:

```sh
uv run python examples/cloud_run_functions/function/main.py daemon
```

and as a function on Functions Framework, on the port 8080:

```sh
PYJO_WSGI=1 uv run --only-group servers --with-editable . \
  functions-framework --source examples/cloud_run_functions/function/main.py --target hello
```

Its test requests the application in its own process:

```sh
uv run python -m Pyjo.Prove -l t/examples/cloud_run_functions/main.py
```

## Deploying to Google Cloud

`function/requirements.txt` has the dependencies, Functions Framework and
Pyjoyment of PyPI, which the build installs.

OpenTofu 1.13 deploys the function with the Application Default Credentials of
`gcloud auth application-default login`, to the project of the variable
`project`, which `-var project=NAME` or a `terraform.tfvars` of this directory,
which git ignores, gives:

```hcl
project = "myproject"
region  = "europe-central2"
```

```sh
tofu -chdir=examples/cloud_run_functions init
tofu -chdir=examples/cloud_run_functions apply
```

The name of the source in the bucket has the hash of the files of `function`,
so a change of them is a new build and a new revision.

The other variables are:

- `runtime`, the runtime with the Python of the function, `python315` by
  default.
- `public`, whether anyone calls the function, true by default, or only who has
  the role `roles/run.invoker`. An organization can forbid giving a role to
  anyone, and the function stays private there.
- `threads`, the threads of the function and the requests that an instance gets
  at the same time, 8 by default, as each request has a thread.
- `max_instances`, the most instances, 2 by default, which bound the cost.

The output `url` is the URL of the function, which the test takes in
`TEST_CLOUD_RUN_FUNCTIONS_URL`:

```sh
TEST_CLOUD_RUN_FUNCTIONS_URL=$(tofu -chdir=examples/cloud_run_functions output -raw url) \
  uv run python -m Pyjo.Prove -l t/examples/cloud_run_functions/main.py
```

An instance stops when no request comes for a while, and the next request
starts one. The API of Cloud Functions has no manual scaling, so the function
has no variable `enabled`, as the services of the other examples have:
`-var public=false` keeps the requests of anyone away from it.

The resources go away with the command below, which leaves the APIs of the
project enabled, and the bucket `gcf-v2-sources-<project number>-<region>`,
which the API of Cloud Functions makes for the sources of all the functions of
the region:

```sh
tofu -chdir=examples/cloud_run_functions destroy
```
