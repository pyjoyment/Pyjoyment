# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjoyment"]
# ///
from Pyjoyment.Lite import *

import os
import platform


# Cloud Run keeps some paths that end with "z" for itself, as "/healthz"
plugin('Health', livez='/health/live', readyz='/health/ready', healthz=None)


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on Cloud Run, on its public image!')


# The URL as the client requested it, behind the proxy of Cloud Run, and the revision that answers
@get('/service')
def service(c):
    url = c.req.url.to_abs()

    c.render(
        json={
            'url': url.to_str(),
            'version': platform.python_version(),
            'service': os.environ.get('K_SERVICE'),
            'revision': os.environ.get('K_REVISION'),
        }
    )


@websocket('/echo')
def echo(c):
    c.on('message', lambda c, msg: c.send(f'echo: {msg}'))


app.start()
