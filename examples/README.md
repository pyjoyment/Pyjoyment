# Examples

Short scripts that show what Pyjoyment does, grouped by the part of it they
use. A script with a `.pl` file next to it is the port of a Mojolicious
script, which shows the same thing in Perl.

## Layout

| Directory              | What it holds                                                                                          |
| ---------------------- | ------------------------------------------------------------------------------------------------------ |
| `pyjo/`                | the toolkit: objects, events, URLs, the event loop, and TCP clients and servers on it                  |
| `pyjoyment/`           | applications of the framework, `Pyjoyment.Lite`                                                        |
| `mount/`               | applications of other frameworks, WSGI, ASGI, FastCGI, CGI and AWS Lambda, mounted in `Pyjoyment.Lite` |
| `servers/`             | applications on the servers of Pyjoyment, on ASGI, WSGI and CGI, and on AWS Lambda                     |
| `lambda/`              | an application of `Pyjoyment.Lite` as an event function of AWS Lambda, deployed with OpenTofu          |
| `lambda_stream/`       | the same, with the responses that AWS Lambda streams through a Function URL                            |
| `lambda_zip/`          | the same, on a custom runtime with the ZIP files of `generate lambda-zip`                              |
| `cloud_run/`           | an application of `Pyjoyment.Lite` in a container of Google Cloud Run, deployed with OpenTofu          |
| `cloud_run_source/`    | the same, from its source on the base image of Cloud Run, without an image of its own                  |
| `cloud_run_image/`     | the same, on the public image of Pyjoyment, with the script in a secret or in a bucket                 |
| `cloud_run_functions/` | the same, as a function of Cloud Run, on Functions Framework, which Cloud Build builds                 |
| `ua/`                  | the user agent: requests, web scraping, and a server and a user agent in one event loop                |
| `test_service/`        | a test of `Pyjo.Test` that runs again and again as a service, with its results in the log              |

## Running

Run the scripts from the root of the repository with `uv run`, which runs them
with Pyjoyment of the checkout:

```sh
uv run python examples/pyjo/url.py
uv run python examples/ua/get.py https://github.com
```

An application of `Pyjoyment.Lite` takes a command, as `daemon`, which serves
it on <http://localhost:3000>:

```sh
uv run python examples/pyjoyment/hello.py daemon
```

The reverse proxy of `api_proxy.py` passes the queries of Prometheus on to its
public demo, or to the API of `API_URL`, with the credentials of
`API_AUTHORIZATION`, the whole value of the header `Authorization`:

```sh
API_URL=https://mimir.example.com/prometheus API_AUTHORIZATION='Bearer <token>' \
  uv run python examples/pyjoyment/api_proxy.py daemon
curl 'http://localhost:3000/api/v1/query?query=up'
```

A script that needs a library which Pyjoyment does not depend on, as the
servers of `hello_world_uvicorn.py` and `hello_world_werkzeug.py` or the
`dnspython` of `resolv_dns.py`, gets it from uv:

```sh
uv run --with uvicorn python examples/servers/hello_world_uvicorn.py
```

The frameworks that the scripts of `mount/` mount, as Flask, Starlette and the
MCP SDK, and Django of the scripts of `servers/`, are in the dependency group
`servers` of the project:

```sh
uv run --group servers python examples/mount/mount_mcp.py daemon
uv run --group servers python examples/servers/django_wsgi.py prefork -c 1 -r 1
```

The application of `aws/` serves a bucket with aiobotocore, the asynchronous AWS
SDK. Its options before the command have the names of the AWS CLI, `--bucket`,
`--profile`, `--region` and `--endpoint-url`, or the environment variables
`S3_BUCKET`, `AWS_PROFILE`, `AWS_REGION` and `AWS_ENDPOINT_URL` in their place:

```sh
uv run --with aiobotocore python examples/aws/s3.py --profile myprofile --bucket mybucket daemon
```

A script that needs a program which Pyjoyment does not run, as php-fpm for
`mount_fastcgi_php.py`, says how to start it in its comment:

```sh
(cd examples/mount && php-fpm -n -y php/php-fpm.conf -F) &
uv run python examples/mount/mount_fastcgi_php.py daemon
```

The application of `lambda/` runs as an event function of AWS Lambda, which its
OpenTofu deploys, with what it mounts, as PHP on php-fpm, as
[`lambda/README.md`](lambda/README.md) says, and the one of `lambda_stream/`
as a function of its own whose responses Lambda streams, as
[`lambda_stream/README.md`](lambda_stream/README.md) says, and the one of
`lambda_zip/` on a custom runtime, with Python in a layer, as
[`lambda_zip/README.md`](lambda_zip/README.md) says. All of them have
Pyjoyment in a layer of its own, of `generate lambda-zip`, which the functions
of the same Python share, or which a layer of Pyjoyment that is published
already replaces.

The application of `cloud_run/` runs in a container of Google Cloud Run, on the
image of `generate dockerfile`, which its OpenTofu builds and deploys, as
[`cloud_run/README.md`](cloud_run/README.md) says, and the one of
`cloud_run_source/` from the archive of `generate cloud-run-source`, on the base
image of Cloud Run, as
[`cloud_run_source/README.md`](cloud_run_source/README.md) says. The one of
`cloud_run_image/` runs on the public image of Pyjoyment, without a build, as
[`cloud_run_image/README.md`](cloud_run_image/README.md) says. The one of
`cloud_run_functions/` runs as a function of Cloud Run, which returns its WSGI
application, as
[`cloud_run_functions/README.md`](cloud_run_functions/README.md) says.

The application of `test_service/` runs the scenario of `github.py`, a test
script that `pyjo-prove` runs too, every minute, and logs a line for each step
with its result and its time; `TEST_SERVICE_INTERVAL` changes the seconds
between the runs, `TEST_SERVICE_SCENARIO` the test script, and `GITHUB_TOKEN`
raises the limit of the API of GitHub of 60 requests an hour:

```sh
uv run python -m Pyjo.Prove -v examples/test_service/github.py
uv run python examples/test_service/service.py daemon
```

The tests in [`t/examples/`](../t/examples), in the same groups, check some of
the scripts, and the documentation shows them on its page of examples.
