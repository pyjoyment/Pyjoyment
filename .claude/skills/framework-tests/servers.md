# Tests on real servers

`t/servers/` runs `Pyjo.Server.ASGI`, `Pyjo.Server.WSGI` and
`Pyjo.Server.CGI` on real ASGI, WSGI and CGI servers, and the examples of
the quick start in `README.md`, each in a process of its own, as the ASGI server of the tests in `t/lib` and the validator of
`wsgiref` cannot show how a server differs, and mounts the applications of
other frameworks, as Flask and Starlette, with `Pyjoyment.Plugin.Mount`, and
an application of Pyjoyment on WSGI or on ASGI in one of `Pyjoyment.Lite`,
as the examples `mount_wsgi_inception.py` and `mount_asgi_inception.py` do,
on the WSGI and the ASGI servers, and PHP on php-fpm with
`Pyjo.App.FastCGI` and on php-cgi with `Pyjo.App.CGI`, which `setup-php`
installs in CI, and without which the tests are skipped, and Starlette on
Mangum as an event function of AWS Lambda with `Pyjo.App.Lambda`, and the
server of the MCP SDK of the example `mount_mcp.py`, which the client of the
SDK calls, on the daemon and without sessions on the workers of prefork, and
a minimal service of gRPC on the routes of Pyjoyment over HTTP/2, which the
client of grpcio and `Pyjo.UserAgent` call with messages of bytes, without
Protobuf, so that the core is known to give what a distribution of gRPC
needs, and
the example `aws/s3.py` with aiobotocore, the asynchronous AWS SDK, against
a mock of S3 on the daemon in the same event loop, and the project of Django
of `docs/guides/django`, the examples of Django and the code of the skill
`django`, in processes of their own, as the settings of Django are set once
in a process and the reactor is chosen before Pyjoyment is imported, on
WSGI with both reactors, with a check of the database without
`Pyjo.IOLoop.blocking`, which fails with asyncio as the skill says, and on
ASGI, and compares the schemas
of the type hints of `Pyjo.JSON.Schema` with the ones of pydantic, which the
MCP SDK gives its tools, and what `Pyjo.INI` loads of the files of AWS with what
botocore reads of them. The servers, the frameworks, aiobotocore, with
botocore, and pydantic are in the dependency group `servers`, not in
`dependencies`; without it, the tests are skipped.

CI runs the tests in `t/servers` on Python 3.12 and 3.15, the oldest and the
newest supported, of setup-python, with the dependency group `servers`
installed by uv in `.venv`, so that the servers and their libraries are tested
on both ends; locally, `.venv-3.12` keeps the other version apart:

```sh
mise exec -- uv run --python 3.15 \
  --only-group servers python -m Pyjo.Prove -l --timeout 120 -r t/servers
UV_PROJECT_ENVIRONMENT=.venv-3.12 mise exec -- uv run --python 3.12 \
  --only-group servers python -m Pyjo.Prove -l --timeout 120 -r t/servers
```

A server is a library of its own, so the known differences of a server are
expected results with a comment: a fix of the server fails the test, which
tells that the documentation of `Pyjo.Server.ASGI`, `Pyjo.Server.WSGI` or
`Pyjo.Server.CGI` can change. The server processes do not get
`PYTHONWARNINGS` or `PYTHONDEVMODE`, as the warnings of the servers and their
libraries are not ours. Renovate bumps the dependency groups in one pull
request.

uWSGI is the package `uwsgi`, built from its source with a C compiler, as the
wheels of `pyuwsgi` have no plugin `cgi`. `extra-build-variables` in
`pyproject.toml` builds the plugin into it with `UWSGI_EMBED_PLUGINS=cgi`, and
uv keeps such a build apart from one without the variable in its cache.
`http.server --cgi` runs the CGI tests too, on a Python that still has
`CGIHTTPRequestHandler`, which Python 3.15 removed, as the run of CI on
Python 3.12.
