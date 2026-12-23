# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjoyment"]
#
# [tool.uv.sources]
# Pyjoyment = { path = "../../.." }
# ///
from Pyjoyment.Lite import *

import os
import platform
import ssl
import sys


# Cloud Run keeps some paths that end with "z" for itself, as "/healthz"
plugin('Health', livez='/health/live', readyz='/health/ready', healthz=None)


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on Cloud Run, from its source!')


# The Python of the base image of Cloud Run, with the certificates of the system it reads, and the revision that answers
@get('/python')
def python(c):
    c.render(
        json={
            'version': platform.python_version(),
            'executable': sys.executable,
            'certificates': ssl.create_default_context().cert_store_stats()['x509_ca'],
            'revision': os.environ.get('K_REVISION'),
        }
    )


app.start()
